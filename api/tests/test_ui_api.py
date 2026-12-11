"""Dashboard API: one-call state, verification that never persists, chat routing, Actual lane."""
from __future__ import annotations

from datetime import timedelta

import httpx

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed


def test_dashboard_shows_focus_progress_and_odds(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60, "goal_slug": "piano",
                                       "why": "Ships the client deliverable"}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    d = client.get("/v1/dashboard").json()
    assert d["current"]["title"] == "Write report" and d["current"]["kind"] == "task"
    assert d["focus"]["why"] == "Ships the client deliverable" and d["focus"]["goal"]["slug"] == "piano"
    assert d["today"]["planned_min"] >= 60 and d["goals"][0]["odds"]["n"] == 0
    assert d["next"] and all(b["start_at"] > d["now"] for b in d["next"])


def test_verify_previews_impact_without_saving(client, tmp_path):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "A", "estimate_min": 60})
    before = client.get("/v1/tasks").json()
    r = client.post("/v1/verify/task", json={"ai": False, "draft": {
        "title": "Urgent fix", "estimate_min": 30, "tier": 1, "deadline": (NOW + timedelta(hours=3)).isoformat()}}).json()
    assert r["lockable"] and r["starts_at"]
    assert any(g["draft"] and g["title"] == "Urgent fix" for g in r["ghost"])
    assert {c["code"] for c in r["checks"]} >= {"no_goal"}
    assert client.get("/v1/tasks").json() == before  # nothing persisted


def test_verify_blocks_impossible_and_conflicting_entries(client, tmp_path):
    seed(tmp_path)
    past = client.post("/v1/verify/task", json={"ai": False, "draft": {
        "title": "Too late", "estimate_min": 30, "tier": 1, "deadline": (NOW - timedelta(hours=1)).isoformat()}}).json()
    assert not past["lockable"] and past["checks"][0]["code"] == "deadline_past"
    tight = client.post("/v1/verify/task", json={"ai": False, "draft": {
        "title": "Huge", "estimate_min": 300, "tier": 1, "deadline": (NOW + timedelta(hours=2)).isoformat()}}).json()
    assert not tight["lockable"] and "deadline_impossible" in {c["code"] for c in tight["checks"]}


def test_verify_edit_shows_domino_and_rolls_back(client, tmp_path):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "A", "estimate_min": 60}).json()["task"]
    client.post("/v1/tasks", json={"title": "B", "estimate_min": 60})
    r = client.post("/v1/verify/task", json={"ai": False, "task_id": a["id"], "patch": {"estimate_min": 180,
                                                                                       "remaining_min": 180}}).json()
    assert r["lockable"]
    assert client.get(f"/v1/tasks/{a['id']}/detail").json()["estimate_min"] == 60


def test_alignment_suggests_a_goal(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["verify_alignment"] = {"goal": "piano", "fit": "strong", "reason": "practice"}
    r = client.post("/v1/verify/task", json={"draft": {"title": "Hanon exercises", "estimate_min": 20}}).json()
    assert r["alignment"]["goal"] == "piano"
    assert any("Suggested: piano" in c["message"] for c in r["checks"])


def test_comments_and_task_detail(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Draft essay", "estimate_min": 45}).json()["task"]
    d = client.post(f"/v1/tasks/{t['id']}/comments", json={"body": "Outline first"}).json()
    assert d["comments"][0]["body"] == "Outline first" and d["upcoming"]
    p = client.patch(f"/v1/tasks/{t['id']}", json={"checklist": [{"id": "1", "title": "Outline", "done": True}]}).json()
    assert p["plan"] is None and p["task"]["checklist"][0]["done"] is True  # checklist edits never replan


def test_chat_asks_one_question_at_a_time_then_proposes_and_locks_on_confirm(client, tmp_path, fake_llm):
    seed(tmp_path)
    base = {"reply": "", "ready": False, "kind": "task", "title": "", "why": "", "goal_slug": "", "days": [], "start": "",
            "minutes": 0, "deadline": "", "time_windows": "", "target": "", "until": ""}
    fake_llm["converse"] = {**base, "reply": "Sure. Roughly how long will the call take?", "title": "Call bank"}
    r = client.post("/v1/chat", json={"message": "remind me to call the bank"}).json()
    assert r[0]["card"] is None and r[0]["content"].endswith("?")  # one question, no form
    fake_llm["converse"] = {**base, "ready": True, "reply": "I'll put a 15 min call in your weekday hours. OK?",
                            "title": "Call bank", "minutes": 15, "time_windows": "Mon-Fri 10:00-17:00", "why": "Card limit"}
    card = client.post("/v1/chat", json={"message": "15 min, during work hours"}).json()[0]["card"]
    assert card["kind"] == "proposal" and card["proposal"]["minutes"] == 15
    assert card["proposal"]["area"] == "money"  # "bank" -> money (guessed when the model gives none)
    assert any(x["new"] for x in card["preview"]["after"])  # before/after strip of the day it lands on
    assert client.get("/v1/tasks").json() == []  # nothing until you confirm
    done = client.post("/v1/chat/proposal", json={"proposal": card["proposal"]}).json()[0]
    assert done["content"].startswith("Scheduled “Call bank”") and done["card"]["kind"] == "thread_end"
    assert [t["title"] for t in client.get("/v1/tasks").json()] == ["Call bank"]

    fake_llm["converse"] = {**base, "ready": True, "kind": "plan", "title": "Learn Rust", "deadline": "2026-12-31",
                            "time_windows": "Mon-Fri 19:00-21:00", "reply": "I'll break it down and price two ways. OK?"}
    fake_llm["strategy_extract"] = {"title": "Learn Rust", "summary": "s", "why": "w", "questions": ["Prior experience?"],
                                    "tasks": [{"title": "Read the book", "estimate_min": 60,
                                               "cognitive_demand": "fresh_mind", "depends_on": [], "why": ""}],
                                    "time_windows": []}
    card = client.post("/v1/chat", json={"message": "I want to learn Rust this month"}).json()[0]["card"]
    out = client.post("/v1/chat/proposal", json={"proposal": card["proposal"]}).json()[0]["card"]
    st = client.get(f"/v1/strategies/{out['strategy_id']}").json()["strategy"]
    assert st["status"] == "awaiting_confirmation"  # what you said in chat answered the form for you
    history = client.get("/v1/chat").json()
    assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant", "assistant", "user", "assistant", "assistant"]


def test_piano_goal_then_a_song_becomes_a_subtask_in_every_piano_slot(client, tmp_path, fake_llm):
    base = {"reply": "", "ready": False, "kind": "goal", "title": "", "why": "", "goal_slug": "", "days": [], "start": "",
            "minutes": 0, "deadline": "", "time_windows": "", "target": "", "until": ""}
    # "learn piano" is obviously long-term: it proposes a recurring slot instead of asking long vs short term
    fake_llm["converse"] = {**base, "ready": True, "title": "Piano", "why": "Play for family", "days": ["mon", "tue", "wed", "thu", "fri"],
                            "start": "09:00", "minutes": 30, "reply": "Piano is a long game, so: weekdays 09:00, 30 min?"}
    card = client.post("/v1/chat", json={"message": "I want to learn piano"}).json()[0]["card"]
    assert card["proposal"]["schedule_text"] == "Mon-Fri at 09:00, 30 min"
    client.post("/v1/chat/proposal", json={"proposal": card["proposal"]})
    goal = next(g for g in client.get("/v1/dashboard").json()["goals"] if g["title"] == "Piano")

    # a specific song is a goal_item: practised inside piano slots, so it only asks by when
    fake_llm["converse"] = {**base, "ready": True, "kind": "goal_item", "title": "Clair de Lune", "goal_slug": goal["slug"],
                            "deadline": "2026-12-31", "reply": "I'll add it to your piano practice until the 31st. OK?"}
    card = client.post("/v1/chat", json={"message": "I want to learn Clair de Lune on piano"}).json()[0]["card"]
    msg = client.post("/v1/chat/proposal", json={"proposal": card["proposal"]}).json()[0]["content"]
    assert "subtask in every Piano slot" in msg
    song = next(t for t in client.get("/v1/tasks").json() if t["title"] == "Clair de Lune")
    assert song["practice"] is True
    sched = client.get("/v1/schedule", params={"include_routine": "true"}).json()
    assert not any(b["task_id"] == song["id"] for b in sched)  # never scheduled on its own
    focus = client.get("/v1/dashboard").json()["focus"]  # 09:00 Tuesday = inside the piano slot
    assert focus["goal"]["slug"] == goal["slug"] and [p["title"] for p in focus["practice"]] == ["Clair de Lune"]

    client.post(f"/v1/practice/{song['id']}/note", json={"note": "Bars 1-8 fine, left hand still shaky"})
    detail = client.get(f"/v1/tasks/{song['id']}/detail").json()
    assert "left hand still shaky" in detail["notes"] and detail["status"] != "done"
    client.post(f"/v1/practice/{song['id']}/note", json={"note": "Can play it through", "done": True})
    assert client.get("/v1/dashboard").json()["focus"]["practice"] == []


def test_profile_reset_and_adaptive_interview(client, fake_llm):
    fake_llm["profile_summary"] = {"identity": "x", "current_focus": [], "aspirations": [], "work_style": "mixed",
                                   "preferred_block_min": 50, "peak_hours": "", "low_hours": "", "pitfalls": [], "availability": []}
    client.put("/v1/profile", json={"answers": {"doing": "dev"}})
    assert client.get("/v1/profile").json()["complete"]
    client.post("/v1/profile/reset")
    assert client.get("/v1/profile").json()["answers"] == {}

    fake_llm["profile_next"] = {"done": False, "question": "What are you working on these days?"}
    q = client.post("/v1/profile/interview", json={"transcript": []}).json()
    assert q["question"] == "What are you working on these days?" and not q["done"]
    fake_llm["profile_next"] = {"done": False, "question": "Nice. Which part of the backend work drains you most?"}
    t = [{"q": q["question"], "a": "Backend work at a fintech, and learning piano"}]
    assert "backend" in client.post("/v1/profile/interview", json={"transcript": t}).json()["question"]
    fake_llm["profile_next"] = {"done": True, "question": ""}
    out = client.post("/v1/profile/interview", json={"transcript": t}).json()
    assert out["done"] and out["summary"]["identity"] == "x"
    assert "learning piano" in next(iter(client.get("/v1/profile").json()["answers"].values()))


def test_actual_lane_merges_and_handles_missing_activitywatch(client, monkeypatch):
    from tempus.services import activity

    def fake_post(url, json, headers, timeout):
        assert url.endswith("/api/0/query/") and headers["Host"] == "localhost:5600"
        ev = lambda t, d, app: {"timestamp": t, "duration": d, "data": {"app": app, "title": app + " doc"}}  # noqa: E731
        body = [{"window": [ev("2026-12-08T03:30:00+00:00", 600, "code"), ev("2026-12-08T03:40:20+00:00", 300, "code"),
                            ev("2026-12-08T03:46:00+00:00", 20, "firefox")],
                 "afk": [{"timestamp": "2026-12-08T05:00:00+00:00", "duration": 900, "data": {"status": "afk"}}]}]
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(activity.httpx, "post", fake_post)
    r = client.get("/v1/activity/day").json()
    assert r["available"] and len(r["events"]) == 1 and r["events"][0]["app"] == "code"  # merged, blip dropped
    assert len(r["afk"]) == 1

    monkeypatch.setattr(activity.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("no")))
    r = client.get("/v1/activity/day").json()
    assert r["available"] is False and r["events"] == []


def test_profile_interview_feeds_planning(client, tmp_path, fake_llm):
    seed(tmp_path)
    p = client.get("/v1/profile").json()
    assert not p["complete"] and len(p["questions"]) == 7
    fake_llm["profile_summary"] = {
        "identity": "You are a backend developer learning piano.", "current_focus": ["job", "piano"],
        "aspirations": [{"title": "Ship a side project", "why": "independence"}], "work_style": "deep_focus",
        "preferred_block_min": 300, "peak_hours": "07:00-11:00", "low_hours": "after 21:00",
        "availability": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "18:00", "end": "21:00"}], "pitfalls": ["phone"]}
    r = client.put("/v1/profile", json={"answers": {"doing": "backend dev job", "want": "ship a side project"}}).json()
    assert r["complete"] and r["summary"]["availability_text"] == "Mon-Fri 18:00-21:00"
    assert r["summary"]["preferred_block_min"] == 120  # clamped to a sane session length
    from tempus.config import settings
    from tempus.db import SessionLocal
    from tempus.services.profile import context

    note = (settings().vault_path / "Profile.md").read_text()
    assert "# About me" in note and "## What derails me\n- phone" in note  # the About me document, in the vault
    with SessionLocal() as s:
        ctx = context(s)
    assert "backend developer" in ctx and "Ship a side project" in ctx and "phone" in ctx


def test_strategy_options_show_real_blocks(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["strategy_extract"] = {"title": "Essay", "summary": "s", "why": "w", "questions": [], "time_windows": [],
                                    "tasks": [{"title": "Outline", "estimate_min": 30, "cognitive_demand": "fresh_mind", "depends_on": [], "why": ""}]}
    sid = client.post("/v1/strategies", json={"raw_input": "essay"}).json()["strategy"]["id"]
    r = client.post(f"/v1/strategies/{sid}/answer", json={"answers": {"deadline": "", "start": "", "cognitive_demand": "mixed",
                                                                     "mode": "lenient", "goal": ""}}).json()
    for o in r["waiting_for"]["options"]:
        assert o["preview"] and o["preview"][0]["title"] == "Outline" and o["preview"][0]["start_at"]


ROUTE = {"reply": "", "ready": False, "kind": "question", "title": "", "why": "", "goal_slug": "", "days": [], "start": "",
         "minutes": 0, "deadline": "", "time_windows": "", "target": "", "until": ""}


def test_chat_drop_asks_why_then_removes_and_keeps_reason(client, tmp_path, fake_llm):
    seed(tmp_path)
    keep = client.post("/v1/tasks", json={"title": "Write client report", "estimate_min": 60}).json()["task"]
    gone = client.post("/v1/tasks", json={"title": "Learn Blender basics", "estimate_min": 90}).json()["task"]
    fake_llm["converse"] = {**ROUTE, "kind": "drop", "target": "the blender thing"}
    card = client.post("/v1/chat", json={"message": "remove the blender thing, not doing it"}).json()[0]["card"]
    assert card["kind"] == "change_confirm" and card["action"] == "drop"
    top = card["candidates"][0]
    assert (top["kind"], top["id"], top["title"]) == ("task", gone["id"], "Learn Blender basics")
    assert top["check"]["pattern"] is False  # first time: no lecture, just the question
    assert "Not worth the time" in card["reasons"]
    assert {t["id"] for t in client.get("/v1/tasks").json()} == {keep["id"], gone["id"]}  # nothing changed yet

    r = client.post("/v1/chat/change", json={"action": "drop", "kind": "task", "id": gone["id"],
                                             "reason": "Not worth the time", "note": "prefer Figma"}).json()
    assert "Removed" in r[0]["content"] and "not worth the time" in r[0]["content"]
    assert {t["id"] for t in client.get("/v1/tasks").json()} == {keep["id"]}
    c = client.get(f"/v1/tasks/{gone['id']}/detail").json()["comments"]
    assert c[-1]["intent"] == "drop" and "prefer Figma" in c[-1]["body"]


def test_chat_defer_and_drop_whole_plan(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["strategy_extract"] = {"title": "Portfolio site", "summary": "s", "why": "w", "questions": [], "time_windows": [],
                                    "tasks": [{"title": "Pick template", "estimate_min": 30, "cognitive_demand": "free_time", "depends_on": [], "why": ""},
                                              {"title": "Write about page", "estimate_min": 60, "cognitive_demand": "fresh_mind", "depends_on": [], "why": ""}]}
    sid = client.post("/v1/strategies", json={"raw_input": "portfolio"}).json()["strategy"]["id"]
    client.post(f"/v1/strategies/{sid}/answer", json={"answers": {"deadline": "", "start": "", "cognitive_demand": "mixed", "mode": "lenient", "goal": ""}})
    client.post(f"/v1/strategies/{sid}/confirm", json={"option": "B"})
    fake_llm["converse"] = {**ROUTE, "kind": "defer", "target": "portfolio site", "until": ""}
    card = client.post("/v1/chat", json={"message": "push the portfolio site, I'm exhausted"}).json()[0]["card"]
    plan = next(c for c in card["candidates"] if c["kind"] == "plan")
    assert plan["id"] == sid and "2 open task" in plan["detail"]
    client.post("/v1/chat/change", json={"action": "defer", "kind": "plan", "id": sid, "reason": "Too tired / low energy"})
    tasks = [t for t in client.get("/v1/tasks").json() if t["strategy_id"] == sid]
    assert len(tasks) == 2 and all(t["not_before"] >= (NOW + timedelta(days=1)).date().isoformat() for t in tasks)
    client.post("/v1/chat/change", json={"action": "drop", "kind": "plan", "id": sid, "reason": "No longer relevant"})
    assert [t for t in client.get("/v1/tasks").json() if t["strategy_id"] == sid] == []


def test_free_time_gaps_offer_profile_aware_uses(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["profile_summary"] = {
        "identity": "You are a developer.", "current_focus": [], "aspirations": [{"title": "Learn Rust", "why": "systems work"}],
        "work_style": "mixed", "preferred_block_min": 50, "peak_hours": "", "low_hours": "",
        "availability": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "12:00"}], "pitfalls": []}
    client.put("/v1/profile", json={"answers": {"doing": "dev"}})
    client.put(f"/v1/goals/piano/journal/{NOW.date().isoformat()}", json={"did_today": "scales", "next_ideas": "Clair de Lune bars 9-16"})
    backlog = client.post("/v1/tasks", json={"title": "Read paper", "estimate_min": 600, "time_windows": "Sat 08:00-09:00"},
                          params={"replan_now": "false"}).json()["task"]
    gaps = client.get("/v1/suggestions/free-time").json()
    assert gaps and all(g["minutes"] >= 30 for g in gaps)
    assert gaps[0]["start_at"] >= (NOW + timedelta(minutes=5)).isoformat()[:16] and gaps[-1]["end_at"][11:16] <= "12:00"
    sources = {x["source"]: x for x in gaps[0]["suggestions"]}
    assert "Clair de Lune bars 9-16" in sources["journal"]["title"]
    assert sources["backlog"]["task_id"] == backlog["id"]
    assert sources["profile"]["title"] == "Work on: Learn Rust"


def test_profile_hours_become_the_default_for_new_work(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["profile_summary"] = {"identity": "x", "current_focus": [], "aspirations": [], "work_style": "mixed",
                                   "preferred_block_min": 50, "peak_hours": "", "low_hours": "", "pitfalls": [],
                                   "availability": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "18:30", "end": "21:30"}]}
    client.put("/v1/profile", json={"answers": {"availability": "weekday evenings"}})
    fake_llm["converse"] = {**ROUTE, "ready": True, "kind": "task", "title": "Email landlord", "minutes": 15}
    card = client.post("/v1/chat", json={"message": "email the landlord, any time"}).json()[0]["card"]
    assert card["proposal"]["time_windows"] == "Mon-Fri 18:30-21:30"
    fake_llm["converse"] = {**ROUTE, "ready": True, "kind": "task", "title": "Gym", "minutes": 60, "time_windows": "Sat 07:00-09:00"}
    assert client.post("/v1/chat", json={"message": "gym on saturday morning"}).json()[0]["card"]["proposal"]["time_windows"] == "Sat 07:00-09:00"
    fake_llm["strategy_extract"] = {"title": "P", "summary": "s", "why": "w", "questions": [], "time_windows": [],
                                    "tasks": [{"title": "A", "estimate_min": 30, "cognitive_demand": "free_time", "depends_on": [], "why": ""}]}
    q = client.post("/v1/strategies", json={"raw_input": "plan"}).json()["waiting_for"]["questions"]
    assert next(x for x in q if x["key"] == "time_windows")["default"] == "Mon-Fri 18:30-21:30"


def test_repeated_postponing_triggers_a_pattern_check_and_better_options(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["profile_summary"] = {"identity": "x", "current_focus": [], "aspirations": [], "work_style": "mixed",
                                   "preferred_block_min": 50, "peak_hours": "08:00-11:00", "low_hours": "after 21:00",
                                   "pitfalls": [], "availability": []}
    client.put("/v1/profile", json={"answers": {"energy": "mornings"}})
    t = client.post("/v1/tasks", json={"title": "Write thesis chapter", "estimate_min": 120}).json()["task"]
    for _ in range(2):  # two earlier postpones, both "too tired"
        client.post("/v1/chat/change", json={"action": "defer", "kind": "task", "id": t["id"], "reason": "Too tired / low energy"})
    fake_llm["converse"] = {**ROUTE, "kind": "defer", "target": "thesis chapter"}
    fake_llm["change_coach"] = {"advice": "You've pushed this twice for tiredness; try a short morning start."}
    card = client.post("/v1/chat", json={"message": "push the thesis chapter again"}).json()[0]
    assert card["content"].startswith("Before I change anything")
    chk = card["card"]["candidates"][0]["check"]
    assert chk["pattern"] and any("postponed this 2×" in i for i in chk["insights"])
    assert any("Too tired / low energy" in i and "after 21:00" in i for i in chk["insights"]) is False  # needs 3+ to call it a habit
    assert chk["advice"].startswith("You've pushed this twice")
    assert [a["key"] for a in chk["alternatives"]] == ["split", "peak", "lighter"]

    r = client.post("/v1/chat/alternative", json={"action": "defer", "task_id": t["id"], "key": "split", "reason": "too big"}).json()
    assert "First step: Write thesis chapter" in r[0]["content"]
    tasks = {x["title"]: x for x in client.get("/v1/tasks").json()}
    assert tasks["First step: Write thesis chapter"]["estimate_min"] == 25
    assert tasks["Write thesis chapter"]["remaining_min"] == 95 and tasks["Write thesis chapter"]["not_before"] is None
    client.post("/v1/chat/alternative", json={"action": "defer", "task_id": t["id"], "key": "peak"})
    moved = client.get(f"/v1/tasks/{t['id']}/detail").json()
    assert moved["cognitive_demand"] == "fresh_mind" and moved["time_windows_text"] == "Daily 08:00-11:00"


def test_pause_dialog_sees_the_track_record(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Taxes", "estimate_min": 60}).json()["task"]
    from tempus.db import SessionLocal
    from tempus.models import PauseLog

    with SessionLocal() as s:
        for _ in range(3):
            s.add(PauseLog(task_id=t["id"], resume_mode="later", reason="lost_focus", minutes_done=10))
        s.commit()
    p = client.get(f"/v1/tasks/{t['id']}/patterns").json()
    assert p["pattern"] and "paused it 3×, mostly “lost focus”" in p["insights"][0] and p["advice"] is None


def test_task_chat_adds_steps_and_facts_itself_but_proposes_schedule_changes(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Portfolio site", "estimate_min": 180}).json()["task"]
    fake_llm["task_chat"] = {"reply": "Good. What does done look like: live on a domain, or just a draft?", "intent": "note",
                             "defer_until": "", "learned": [{"key": "needs", "value": "3 case studies"}], "add_subtasks": [], "options": []}
    r = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "I need to show 3 case studies"}).json()
    assert r["task"]["context"] == {"needs": "3 case studies"} and r["change_set"] is None  # learned, said so
    assert "I updated the task: Remember: needs = 3 case studies" in r["reply"]
    assert [c["source"] for c in r["task"]["comments"]] == ["pc", "ai"]

    fake_llm["task_chat"] = {"reply": "Split into three steps.", "intent": "refine", "defer_until": "", "options": [],
                             "learned": [{"key": "done_when", "value": "live on my domain"}],
                             "add_subtasks": ["Pick template", "Write case study 1", "Deploy"]}
    r = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "live on my domain. break it down please"}).json()
    assert [c["title"] for c in r["task"]["checklist"]] == ["Pick template", "Write case study 1", "Deploy"]
    assert r["task"]["context"] == {"needs": "3 case studies", "done_when": "live on my domain"}
    acts = client.get("/v1/ai/activity").json()
    assert any("Add 3 steps" in a["summary"] for a in acts) and any(a["kind"] == "learned" for a in acts)
    # you can remove what it added: it's an ordinary edit
    client.patch(f"/v1/tasks/{t['id']}", json={"checklist": r["task"]["checklist"][:2]})
    assert len(client.get(f"/v1/tasks/{t['id']}/detail").json()["checklist"]) == 2
    client.post("/v1/ai/activity/seen")
    assert all(a["seen"] for a in client.get("/v1/ai/activity").json())

    fake_llm["task_chat"] = {"reply": "Want me to move it to tomorrow?", "intent": "defer", "defer_until": "", "learned": [],
                             "add_subtasks": [], "options": []}
    r = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "not today, too tired"}).json()
    assert r["task"]["not_before"] is None  # schedule changes are still only proposed
    cs = r["change_set"]
    assert cs["rows"][0]["field"] == "not_before" and cs["consequence"]  # with a before/after preview
    r = client.post(f"/v1/tasks/{t['id']}/chat/apply", json={"comment_id": r["comment_id"]}).json()
    assert r["task"]["not_before"] >= (NOW + timedelta(days=1)).date().isoformat()


def test_tempus_breaks_new_tasks_into_steps_on_its_own(client, tmp_path, fake_llm, monkeypatch):
    seed(tmp_path)
    from tempus.services import autosteps

    monkeypatch.setattr(autosteps, "ENABLED", True)
    fake_llm["auto_steps"] = {"steps": ["Open last year's report", "Collect the numbers", "Write the summary", "Send it"]}
    t = client.post("/v1/tasks", json={"title": "Quarterly report", "estimate_min": 120}).json()["task"]
    d = client.get(f"/v1/tasks/{t['id']}/detail").json()  # the background job ran after the response
    assert [c["title"] for c in d["checklist"]][0] == "Open last year's report"
    assert d["comments"][-1]["source"] == "ai" and "I broke this into 4 steps" in d["comments"][-1]["body"]
    short = client.post("/v1/tasks", json={"title": "Call the bank", "estimate_min": 15}).json()["task"]
    assert client.get(f"/v1/tasks/{short['id']}/detail").json()["checklist"] == []  # too small to break down


def test_the_coach_speaks_up_about_momentum_and_open_days(client, tmp_path, fake_llm):
    seed(tmp_path)
    from tempus.db import SessionLocal
    from tempus.services import coach

    fake_llm["profile_summary"] = {"identity": "x", "current_focus": [], "aspirations": [{"title": "Learn Spanish", "why": "travel"}],
                                   "work_style": "mixed", "preferred_block_min": 50, "peak_hours": "", "low_hours": "", "pitfalls": [],
                                   "availability": [{"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": "09:00", "end": "18:00"}]}
    client.put("/v1/profile", json={"answers": {"doing": "dev"}})
    with SessionLocal() as s:
        n = coach.open_day(s)
        assert n is not None and n.message.startswith("You have ") and "unplanned today" in n.message and n.suggestions
    t = client.post("/v1/tasks", json={"title": "Portfolio site", "estimate_min": 300, "max_block_min": 60}).json()["task"]
    b = min((x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"]), key=lambda x: x["start_at"])
    client.post(f"/v1/blocks/{b['id']}/complete", json={"difficulty": "balanced", "task_finished": False})  # 60 min, as planned
    client.patch(f"/v1/tasks/{t['id']}", json={"not_before": (NOW + timedelta(days=3)).isoformat()})  # nothing planned soon
    with SessionLocal() as s:
        m = coach.momentum(s)
        assert m is not None and m.task_id == t["id"] and "Want" in m.message and m.suggestions[0]["task_id"] == t["id"]
def test_stuck_on_a_task_gets_asked_why_then_concrete_options_that_apply_on_tap(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 90}).json()["task"]
    base = {"intent": "note", "defer_until": "", "learned": [], "add_subtasks": []}
    fake_llm["task_chat"] = {**base, "reply": "What's getting in the way: time, energy, or not sure what's next?", "options": []}
    r = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "I don't think I can finish this"}).json()
    assert r["options"] == [] and r["reply"].endswith("?")  # asks first
    fake_llm["task_chat"] = {**base, "reply": "Then rest first; you'll still make it.", "learned": [{"key": "blocker", "value": "tired"}],
                             "options": [
        {"label": "15 min walk, then finish by 19:00", "detail": "60 min left fits after a break", "kind": "break_then_resume",
         "minutes": 15, "until": "", "pause_reason": "sleepy"},
        {"label": "Do a 25 min first step now", "detail": "smaller start", "kind": "split", "minutes": 25, "until": "", "pause_reason": "sleepy"}]}
    r = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "I'm just tired"}).json()
    assert [o["key"] for o in r["options"]] == ["o1", "o2"]
    out = client.post(f"/v1/tasks/{t['id']}/chat/option", json={"comment_id": r["comment_id"], "key": "o1"}).json()
    assert out["summary"].startswith("Break for 15 min")
    assert out["next_block"] >= (NOW + timedelta(minutes=15)).isoformat()[:16]  # placed after the break
    ai = [c for c in out["task"]["comments"] if c["source"] == "ai"][-1]
    assert [o.get("chosen") for o in ai["options"]] == [True, False]
    assert client.post(f"/v1/tasks/{t['id']}/chat/option", json={"comment_id": r["comment_id"], "key": "zz"}).status_code == 409


def test_day_plan_explains_itself_and_reviews_reshape_tomorrow(client, tmp_path, fake_llm):
    seed(tmp_path)
    for title in ("Write report", "Read paper"):
        client.post("/v1/tasks", json={"title": title, "estimate_min": 120})
    plan = client.get("/v1/day/plan").json()
    assert plan["focus_min"] > 0 and "breaks between them" in plan["summary"] and plan["style"]["break_min"] == 10
    blocks = sorted((b for b in client.get("/v1/schedule").json() if b["task_id"]), key=lambda b: b["start_at"])
    assert all(b2["start_at"] >= b1["end_at"] for b1, b2 in zip(blocks, blocks[1:]))  # no overlap; gaps from style

    fake_llm["day_review"] = {"tags": ["few_breaks"], "about_me": "I think better after a short walk.",
                              "reply": "A stressful day with too few pauses; let's give you more air tomorrow."}
    fake_llm["nightly_subtasks"] = {"subtasks": [], "plateau": False, "plateau_note": ""}
    r = client.post("/v1/review/shutdown", json={"rating": 2, "energy": 2, "helpful": "somewhat",
                                                 "tags": ["stressed"], "note": "felt rushed, barely any breaks"}).json()
    learned = r["learned"]
    assert set(learned["tags"]) == {"stressed", "few_breaks"}
    assert learned["style"]["break_min"] == 20 and learned["style"]["focus_cap_min"] == 270
    assert any("breaks between blocks 10 → 20" in c for c in learned["changes"])
    assert learned["saved_about_you"] == "I think better after a short walk."
    acts = client.get("/v1/ai/activity").json()
    assert any(a["summary"].startswith("Adjusted your days") for a in acts)
    assert any("Saved to your profile" in a["summary"] for a in acts)
    assert client.get("/v1/ai/memory").json()["profile"]["in_your_words"] == ["I think better after a short walk."]

    blocks = sorted((b for b in client.get("/v1/schedule").json() if b["task_id"]), key=lambda b: b["start_at"])
    from datetime import datetime as dt
    gaps = [(dt.fromisoformat(b2["start_at"]) - dt.fromisoformat(b1["end_at"])).total_seconds() / 60
            for b1, b2 in zip(blocks, blocks[1:]) if b1["start_at"][:10] == b2["start_at"][:10]]
    assert all(g >= 20 for g in gaps)  # the next replan honours the new breaks

    tomorrow = client.get("/v1/day/plan", params={"day": (NOW + timedelta(days=1)).date().isoformat()}).json()
    assert tomorrow["since_review"] and tomorrow["last_review"]["rating"] == 2

    s = client.put("/v1/day/style", json={"focus_cap_min": 240}).json()
    assert s["focus_cap_min"] == 240 and s["history"][-1]["because"] == "you changed it"


def test_life_areas_are_guessed_shown_on_blocks_and_editable(client, tmp_path, fake_llm):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Pay electricity bill", "estimate_min": 15}).json()["task"]
    b = client.post("/v1/tasks", json={"title": "Spanish lesson 4", "estimate_min": 30, "area": "people"}).json()["task"]
    assert a["area"] == "money" and b["area"] == "people"  # guessed, unless you chose
    sched = {x["task_id"]: x for x in client.get("/v1/schedule").json() if x["task_id"]}
    assert sched[a["id"]]["area"] == "money"
    assert client.patch(f"/v1/tasks/{b['id']}", json={"area": "learning"}).json()["task"]["area"] == "learning"


def test_plus_ten_minutes_extends_the_running_block_and_dominoes_the_rest(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 50, "max_block_min": 50}).json()["task"]
    nxt = client.post("/v1/tasks", json={"title": "Email", "estimate_min": 25}).json()["task"]
    blk = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    before = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == nxt["id"])["start_at"]
    out = client.post(f"/v1/blocks/{blk['id']}/extend", json={"minutes": 10}).json()
    assert out["block"]["end_at"] > blk["end_at"]
    after = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == nxt["id"])["start_at"]
    assert after >= before
    assert client.get(f"/v1/tasks/{t['id']}/detail").json()["estimate_min"] == 60
    assert client.post(f"/v1/blocks/{blk['id'] + 999}/extend", json={"minutes": 10}).status_code in (404, 409)


def test_draft_card_steps_become_subtasks_and_can_be_recut(client, tmp_path, fake_llm):
    seed(tmp_path)
    base = {"reply": "", "ready": True, "kind": "task", "title": "Write grant intro", "why": "Funding", "goal_slug": "",
            "days": [], "start": "", "minutes": 100, "deadline": "2026-12-10", "time_windows": "", "target": "", "until": "",
            "area": "work", "steps": ["Open last year's intro (10 min)", "Outline 3 points", "Write the draft", "Send to Ana"]}
    fake_llm["converse"] = base
    card = client.post("/v1/chat", json={"message": "write the grant intro before Thursday"}).json()[0]["card"]
    p = card["proposal"]
    assert p["steps"][0].startswith("Open last year's") and p["area"] == "work"
    fake_llm["draft_steps"] = {"steps": ["Open the call text", "Write it", "Send it"]}
    assert client.post("/v1/chat/draft/steps", json={"proposal": p, "granularity": "coarse"}).json()["steps"] == [
        "Open the call text", "Write it", "Send it"]
    edited = {**p, "minutes": 120, "steps": [*p["steps"][:3], "Email it to Ana"]}
    assert client.post("/v1/chat/draft/preview", json={"proposal": edited}).json()["preview"]["after"]
    client.post("/v1/chat/proposal", json={"proposal": edited})
    t = next(x for x in client.get("/v1/tasks").json() if x["title"] == "Write grant intro")
    assert t["estimate_min"] == 120 and [c["title"] for c in t["checklist"]][-1] == "Email it to Ana"


def test_detectors_nudge_rarely_and_listen_to_that_is_wrong(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Do taxes", "estimate_min": 60}).json()["task"]
    assert client.get("/v1/nudges/current").json()["nudge"] is None
    for _ in range(3):
        client.post("/v1/chat/change", json={"action": "defer", "kind": "task", "id": t["id"], "reason": "Not the right time"})
    n = client.get("/v1/nudges/current").json()["nudge"]
    assert n["kind"] == "avoidance" and n["task_id"] == t["id"] and "postponed 3×" in n["evidence"]
    assert client.get("/v1/nudges/current").json()["nudge"]["id"] == n["id"]  # the same one until you answer
    client.post(f"/v1/nudges/{n['id']}", json={"action": "wrong"})
    assert client.get("/v1/nudges/current").json()["nudge"] is None  # 45-min gap + that task is quiet now
    d = {x["kind"]: x for x in client.get("/v1/detectors").json()}
    assert d["avoidance"]["sensitivity"] == 1.2 and d["drift"]["enabled"]
    client.put("/v1/detectors/drift", json={"enabled": False})
    assert not {x["kind"]: x for x in client.get("/v1/detectors").json()}["drift"]["enabled"]


def test_one_labelled_experiment_a_day_never_on_hard_deadlines(client, tmp_path, fake_llm, monkeypatch):
    seed(tmp_path)
    from tempus.services import playbook

    monkeypatch.setattr(playbook, "ENABLED", True)
    hard = client.post("/v1/tasks", json={"title": "File tax return", "estimate_min": 90, "tier": 1,
                                          "deadline": (NOW + timedelta(days=1)).isoformat()}).json()["task"]
    soft = client.post("/v1/tasks", json={"title": "Write essay", "estimate_min": 120}).json()["task"]
    for tid in (hard["id"], soft["id"]):
        for _ in range(2):
            client.post("/v1/chat/change", json={"action": "defer", "kind": "task", "id": tid, "reason": "Too tired / low energy"})
    for tid in (hard["id"], soft["id"]):
        client.patch(f"/v1/tasks/{tid}", json={"not_before": None})
    for c in client.get("/v1/playbook").json()["cards"]:  # only the starter technique, to test it in isolation
        if c["key"] != "short_starter":
            client.patch(f"/v1/playbook/{c['key']}", json={"status": "off"})
    e = client.get("/v1/day/plan").json()["experiment"]
    assert e and e["task_id"] is None and e["label"].startswith("Idea for today: Two-minute start")
    assert client.get("/v1/day/plan").json()["experiment"]["id"] == e["id"]  # still one
    assert client.post("/v1/playbook/today", json={"answer": "ok"}).json()["today"]["task_id"] == soft["id"]  # applied on yes
    window = {"end": (NOW + timedelta(days=3)).isoformat()}  # the earlier postpones placed it from tomorrow on
    blocks = [b for b in client.get("/v1/schedule", params=window).json() if b["task_id"] == soft["id"]]
    from datetime import datetime as dt
    assert blocks and all((dt.fromisoformat(b["end_at"]) - dt.fromisoformat(b["start_at"])).total_seconds() <= 25 * 60 for b in blocks)
    assert client.get("/v1/ai/memory").json()["experiments"][0]["label"] == e["label"]


def test_old_history_is_compacted_then_removed_but_the_lesson_stays(client, tmp_path):
    seed(tmp_path)
    from sqlalchemy import update

    from tempus.db import SessionLocal
    from tempus.models import Task
    from tempus.services import retention

    old = client.post("/v1/tasks", json={"title": "Quarterly report", "estimate_min": 120, "notes": "draft in docs"}).json()["task"]
    older = client.post("/v1/tasks", json={"title": "Old essay", "estimate_min": 60}).json()["task"]
    client.post(f"/v1/tasks/{old['id']}/comments", json={"body": "half way"})
    with SessionLocal() as s:
        s.execute(update(Task).where(Task.id == old["id"]).values(status="done", completed_at=NOW - timedelta(days=100)))
        s.execute(update(Task).where(Task.id == older["id"]).values(status="done", completed_at=NOW - timedelta(days=200)))
        s.commit()
        out = retention.run(s)
        s.commit()
    assert out == {"compacted": 1, "deleted": 1}
    hist = client.get("/v1/tasks/history").json()
    kept = next(t for t in hist["tasks"] if t["title"] == "Quarterly report")
    assert kept["notes"] == "" and kept["outcome"]["estimate_min"] == 120
    assert not any(t["title"] == "Old essay" for t in hist["tasks"])
    assert any("Old essay" in m["text"] for m in hist["memories"])
    assert client.get(f"/v1/tasks/{old['id']}/detail").json()["comments"] == []


def test_task_board_lanes(client, tmp_path):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 50}).json()["task"]
    b = client.post("/v1/tasks", json={"title": "Read paper", "estimate_min": 600, "time_windows": "Sat 08:00-09:00"},
                    params={"replan_now": "false"}).json()["task"]
    board = client.get("/v1/tasks/board").json()
    assert any(x["id"] == a["id"] and x["next_block"] for x in board["now"] + board["next"])
    assert any(x["id"] == b["id"] for x in board["later"] + board["next"])


CONV = {"reply": "", "ready": True, "kind": "task", "title": "", "why": "", "goal_slug": "", "days": [], "start": "",
        "minutes": 0, "deadline": "", "time_windows": "", "target": "", "until": "", "area": "", "steps": [],
        "start_at": "", "fixed": False, "priority": "normal", "remind_min": 0}


def test_a_stated_time_is_kept_and_a_missing_time_is_asked_for(client, tmp_path, fake_llm):
    seed(tmp_path)
    from tempus.services.converse import clock

    assert [clock(x) for x in ("6", "6am", "6:30 pm", "18:00", "12am", "0715")] == ["06:00", "06:00", "18:30", "18:00", "00:00", "07:15"]
    fake_llm["converse"] = {**CONV, "title": "Call the bank", "minutes": 20}
    r = client.post("/v1/chat", json={"message": "remind me to call the bank"}).json()[0]
    assert r["card"] is None and r["content"].startswith("When would you like to do it?")  # asks, never guesses
    fake_llm["converse"] = {**CONV, "title": "Call the bank", "minutes": 20, "start_at": "2026-12-08T18:00"}
    card = client.post("/v1/chat", json={"message": "today at 6 pm"}).json()[0]["card"]
    assert card["proposal"]["start_at"] == "2026-12-08T18:00" and card["proposal"]["time_windows"] == "any"
    out = client.post("/v1/chat/proposal", json={"proposal": card["proposal"]}).json()[0]["content"]
    assert "18:00" in out
    t = next(x for x in client.get("/v1/tasks").json() if x["title"] == "Call the bank")
    b = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"])
    assert b["start_at"].startswith("2026-12-08T18:00")


def test_a_fixed_meeting_is_pinned_high_priority_and_moves_the_rest(client, tmp_path, fake_llm):
    seed(tmp_path)
    work = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 120}).json()["task"]
    first = min(x["start_at"] for x in client.get("/v1/schedule").json() if x["task_id"] == work["id"])
    fake_llm["converse"] = {**CONV, "title": "Team meeting", "minutes": 60, "start_at": first[:16], "fixed": True}
    card = client.post("/v1/chat", json={"message": f"team meeting at {first[11:16]} for an hour"}).json()[0]["card"]
    p = card["proposal"]
    assert p["fixed"] and p["priority"] == "high" and p["remind_min"] == 10
    msg = client.post("/v1/chat/proposal", json={"proposal": p}).json()[0]["content"]
    assert msg.startswith("Pinned “Team meeting”") and "moved “Write report”" in msg
    meeting = next(x for x in client.get("/v1/tasks").json() if x["title"] == "Team meeting")
    assert meeting["fixed"] and meeting["importance"] == 4 and meeting["remind_min"] == 10
    sched = client.get("/v1/schedule").json()
    mb = next(x for x in sched if x["task_id"] == meeting["id"])
    assert mb["start_at"][:16] == first[:16]
    assert all(x["end_at"] <= mb["start_at"] or x["start_at"] >= mb["end_at"] for x in sched if x["task_id"] == work["id"])
    # set a time yourself from the task page: pinned there
    t = client.post("/v1/tasks", json={"title": "Dentist", "estimate_min": 30}).json()["task"]
    at = (NOW + timedelta(days=1)).replace(hour=13, minute=15).isoformat()  # over lunch: lunch gives way
    r = client.patch(f"/v1/tasks/{t['id']}", json={"fixed": True, "not_before": at, "importance": 4, "remind_min": 30, "alarm": True}).json()
    assert r["task"]["fixed"] and r["task"]["alarm"]
    tomorrow = client.get("/v1/schedule", params={"start": (NOW + timedelta(days=1)).replace(hour=0).isoformat()}).json()
    assert next(x for x in tomorrow if x["task_id"] == t["id"])["start_at"][:16] == at[:16]


def test_goal_page_edits_the_slot_and_its_chat_proposes_then_applies(client, tmp_path, fake_llm):
    seed(tmp_path)
    d = client.get("/v1/goals/piano/detail").json()
    assert d["slot"]["start"] == "18:30" and d["upcoming"]
    d = client.patch("/v1/goals/piano", json={"start": "6 am", "minutes": 45}).json()
    assert d["slot"]["start"] == "06:00" and d["slot"]["minutes"] == 45
    fake_llm["goal_chat"] = {"reply": "Sure: weekdays only at 7, and let's work on scales.", "start": "7am", "minutes": 0,
                             "days": ["mon", "tue", "wed", "thu", "fri"], "add_lessons": ["C major scale"], "pause": False}
    r = client.post("/v1/goals/piano/chat", json={"body": "make it weekdays at 7 and add scales"}).json()
    assert r["goal"]["slot"]["start"] == "06:00"  # proposed only
    assert [x["field"] for x in r["change_set"]["rows"]] == ["start", "days", "lessons"]
    r = client.post("/v1/goals/piano/chat/apply", json={"comment_id": r["comment_id"]}).json()
    g = r["goal"]
    assert g["slot"]["start"] == "07:00" and g["slot"]["days"] == ["mon", "tue", "wed", "thu", "fri"]
    assert [x["title"] for x in g["lessons"]] == ["C major scale"]
    board = client.get("/v1/tasks/board").json()
    assert board["goals"][0]["slug"] == "piano" and board["goals"][0]["slot"]["start"] == "07:00"


def test_free_time_becomes_a_one_tap_suggestion(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["profile_summary"] = {"identity": "x", "current_focus": [], "aspirations": [{"title": "Learn Spanish", "why": "travel"}],
                                   "work_style": "mixed", "preferred_block_min": 50, "peak_hours": "", "low_hours": "", "pitfalls": [],
                                   "availability": [{"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": "09:00", "end": "12:00"}]}
    client.put("/v1/profile", json={"answers": {"doing": "dev"}})
    n = client.get("/v1/nudges/current").json()["nudge"]
    assert n["kind"] == "freetime" and n["message"].startswith("Free ") and "min" in n["message"] and n["suggestions"]
    pick = next(i for i, x in enumerate(n["suggestions"]) if x["source"] == "profile")
    out = client.post(f"/v1/nudges/{n['id']}/use", json={"index": pick}).json()
    t = next(x for x in client.get("/v1/tasks").json() if x["id"] == out["task_id"])
    assert t["title"] == "Work on: Learn Spanish" and t["tier"] == 3


def test_moving_a_task_offers_free_slots_and_asks_before_displacing_important_work(client, tmp_path, fake_llm):
    seed(tmp_path)
    report = client.post("/v1/tasks", json={"title": "Client report", "estimate_min": 60, "importance": 4,
                                            "deadline": (NOW + timedelta(days=1)).isoformat()}).json()["task"]
    essay = client.post("/v1/tasks", json={"title": "Essay", "estimate_min": 50}).json()["task"]
    rb = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == report["id"])
    slots = client.get(f"/v1/tasks/{essay['id']}/slots").json()
    assert slots and all(x["label"] for x in slots)
    # you pick the report's time: Tempus explains what's there and changes nothing yet
    chk = client.post(f"/v1/tasks/{essay['id']}/reschedule", json={"start": rb["start_at"]}).json()
    assert chk["needs_confirm"] and "“Client report” is planned then (high priority, due tomorrow)" in chk["message"]
    assert next(x for x in client.get("/v1/schedule").json() if x["task_id"] == report["id"])["start_at"] == rb["start_at"]
    done = client.post(f"/v1/tasks/{essay['id']}/reschedule", json={"start": rb["start_at"], "confirm": True}).json()
    assert done["summary"].startswith("Moved “Essay”") and "“Client report” now" in done["summary"]
    sched = client.get("/v1/schedule", params={"end": (NOW + timedelta(days=2)).isoformat()}).json()
    eb = next(x for x in sched if x["task_id"] == essay["id"])
    assert eb["start_at"] == rb["start_at"]
    assert all(x["end_at"] <= eb["start_at"] or x["start_at"] >= eb["end_at"] for x in sched if x["task_id"] == report["id"])


def test_a_goal_session_can_give_way_once_without_counting_as_missed(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Urgent fix", "estimate_min": 30}).json()["task"]
    piano = next(x for x in client.get("/v1/schedule").json() if x["kind"] == "goal")
    chk = client.post(f"/v1/tasks/{t['id']}/reschedule", json={"start": piano["start_at"]}).json()
    assert any(c["kind"] == "goal" for c in chk["conflicts"]) and "can be skipped once" in chk["message"]
    out = client.post(f"/v1/tasks/{t['id']}/reschedule", json={"start": piano["start_at"], "confirm": True}).json()
    assert out["skipped"] and "not counted as missed" in out["summary"]
    odds = client.get("/v1/goals/piano/odds").json()
    assert odds["missed"] == 0


def test_task_chat_slot_option_asks_for_confirmation_when_taken(client, tmp_path, fake_llm):
    seed(tmp_path)
    keep = client.post("/v1/tasks", json={"title": "Board meeting prep", "estimate_min": 60, "importance": 5}).json()["task"]
    t = client.post("/v1/tasks", json={"title": "Read paper", "estimate_min": 50}).json()["task"]
    kb = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == keep["id"])
    fake_llm["task_chat"] = {"reply": "Here are times that work:", "intent": "note", "defer_until": "", "learned": [], "add_subtasks": [],
                             "options": [{"label": f"{kb['start_at'][11:16]}", "detail": "", "kind": "slot", "minutes": 0,
                                          "until": kb["start_at"][:16], "pause_reason": "lost_focus"}]}
    r = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "can I do this later?"}).json()
    out = client.post(f"/v1/tasks/{t['id']}/chat/option", json={"comment_id": r["comment_id"], "key": "o1"}).json()
    assert out["summary"] == "needs your confirmation"
    ask = [c for c in out["task"]["comments"] if c["source"] == "ai"][-1]
    assert "“Board meeting prep” is planned then (must happen)" in ask["body"] and ask["options"][0]["kind"] == "slot_confirm"
    done = client.post(f"/v1/tasks/{t['id']}/chat/option", json={"comment_id": ask["id"], "key": "o1"}).json()
    assert done["summary"].startswith("Moved “Read paper”")


def test_money_talk_asks_then_logs_and_advises_with_odds(client, tmp_path, fake_llm):
    seed(tmp_path)
    empty = {"reply": "", "log": [], "cut": {"category": "", "monthly_amount": 0}, "goal": {"title": "", "target_amount": 0, "months": 0}, "tips": []}
    fake_llm["finance_chat"] = {**empty, "reply": "How much roughly, per week?"}
    r = client.post("/v1/finance/chat", json={"body": "I eat outside a lot these days"}).json()
    assert r["body"].endswith("?") and r["change_set"] is None  # asks first, logs nothing
    fake_llm["finance_chat"] = {**empty, "reply": "That's about 12k a month. Here's a plan.",
                                "log": [{"amount": 3000, "category": "food_out", "necessity": "waste", "note": "eating out", "period": "week"}],
                                "cut": {"category": "food_out", "monthly_amount": 6000},
                                "goal": {"title": "Model tokens", "target_amount": 18000, "months": 6},
                                "tips": ["Cook on weekdays; eat out Fridays only."]}
    r = client.post("/v1/finance/chat", json={"body": "about 3000 a week. I want to save for model tokens"}).json()
    assert [x["field"] for x in r["change_set"]["rows"]] == ["log", "goal"]
    assert r["advice"][0] == "Cut food_out by 6000 a month." and any("Model tokens" in a and "covers" in a for a in r["advice"])
    assert client.get("/v1/finance/summary").json()["spend"] == 0  # nothing logged before Apply
    client.post("/v1/finance/chat/apply", json={"message_id": r["id"]})
    summ = client.get("/v1/finance/summary").json()
    assert summ["by_category"]["food_out"] == 3000 and summ["by_necessity"]["waste"] == 3000
    assert any(g["title"] == "Model tokens" for g in client.get("/v1/finance/goals").json())
    assert [m["role"] for m in client.get("/v1/finance/chat").json()] == ["user", "assistant", "user", "assistant"]


def test_evening_offers_to_repeat_today_and_free_time_ideas_say_why(client, tmp_path, fake_llm):
    seed(tmp_path)
    from tempus.services import planner

    t = client.post("/v1/tasks", json={"title": "Evening run", "estimate_min": 30}).json()["task"]
    b = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"])
    client.post(f"/v1/blocks/{b['id']}/start")
    client.post(f"/v1/blocks/{b['id']}/complete", json={"difficulty": "easy", "task_finished": True})
    evening = NOW.replace(hour=19)
    planner.clock = lambda: evening
    try:
        offer = client.get("/v1/day/plan").json()["repeat_offer"]
        assert [o["title"] for o in offer] == ["Evening run"] and offer[0]["start_at"].startswith((NOW + timedelta(days=1)).date().isoformat())
        made = client.post("/v1/day/repeat", json={"items": offer}).json()["created"]
        nt = client.get(f"/v1/tasks/{made[0]}/detail").json()
        assert nt["title"] == "Evening run" and nt["not_before"].startswith((NOW + timedelta(days=1)).date().isoformat())
    finally:
        planner.clock = lambda: NOW
    fake_llm["profile_summary"] = {"identity": "x", "current_focus": [], "aspirations": [{"title": "Learn Spanish", "why": "travel"}],
                                   "work_style": "mixed", "preferred_block_min": 50, "peak_hours": "", "low_hours": "", "pitfalls": [],
                                   "availability": [{"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": "09:00", "end": "12:00"}]}
    client.put("/v1/profile", json={"answers": {"doing": "dev"}})
    ideas = client.get("/v1/suggestions/free-time").json()[0]["suggestions"]
    assert any(i["why"] == "you said you want to learn Spanish (travel)" for i in ideas)


def test_up_next_lists_distinct_work_and_a_finished_block_stops_being_current(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Long report", "estimate_min": 240, "max_block_min": 60}).json()["task"]
    nxt = client.get("/v1/dashboard").json()["next"]
    titles = [b["title"] for b in nxt]
    assert "Lunch" not in titles and "Sleep" not in titles  # routines are not "work up next"
    assert titles.count("Long report") <= 1  # one entry per task, not every chunk
    b = min((x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"]), key=lambda x: x["start_at"])
    client.post(f"/v1/blocks/{b['id']}/start")
    assert client.get("/v1/dashboard").json()["current"]["id"] == b["id"]
    from tempus.services import planner

    planner.clock = lambda: NOW + timedelta(hours=8)  # started, never finished, long over
    cur = client.get("/v1/dashboard").json()["current"]
    assert cur is None or cur["id"] != b["id"]


def test_replying_to_a_proposal_revises_it(client, tmp_path, fake_llm, monkeypatch):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Dentist call", "estimate_min": 15}).json()["task"]
    fake_llm["task_chat"] = {"reply": "Move it to tomorrow?", "intent": "defer", "defer_until": "", "learned": [],
                             "add_subtasks": [], "options": []}
    first = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "not today"}).json()
    seen = {}

    def answer(purpose, system, user, schema, allow_cloud=False, temperature=0.0):
        seen["prompt"] = user
        return {"reply": "Thursday then.", "intent": "defer", "defer_until": (NOW + timedelta(days=3)).date().isoformat(),
                "learned": [], "add_subtasks": [], "options": []}

    from tempus import llm

    monkeypatch.setattr(llm, "complete_json", answer)
    second = client.post(f"/v1/tasks/{t['id']}/chat", json={"body": "I like it, but make it Thursday"}).json()
    assert "still waiting for Apply/Discard" in seen["prompt"]  # the model sees what it proposed
    statuses = {c["id"]: (c.get("change_set") or {}).get("status") for c in second["task"]["comments"]}
    assert statuses[first["comment_id"]] == "revised" and statuses[second["comment_id"]] == "proposed"
    # the old one can no longer be applied
    assert client.post(f"/v1/tasks/{t['id']}/chat/apply", json={"comment_id": first["comment_id"]}).status_code >= 400


def test_appearance_is_chosen_on_the_pc_and_mirrored(client):
    a = client.get("/v1/appearance").json()
    assert a["accent"] == "#ededed" and a["on_accent"] == "#0a0a0a" and "mint" in a["presets"]
    a = client.put("/v1/appearance", json={"accent": "blue", "sky": {"lat": 17.39, "lon": 78.49}}).json()
    assert a["accent"] == "#4daaff" and a["sky"] == {"lat": 17.39, "lon": 78.49}
    a = client.put("/v1/appearance", json={"accent": "#1a1a6e"}).json()
    assert a["on_accent"] == "#ffffff" and a["sky"]  # dark accent gets white text; sky kept
    assert client.put("/v1/appearance", json={"accent": "nope"}).status_code == 422
    assert client.put("/v1/appearance", json={"clear_sky": True}).json()["sky"] is None
