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


def test_chat_routes_task_and_plan(client, tmp_path, fake_llm):
    seed(tmp_path)
    base = {"title": "", "estimate_min": 0, "deadline": "", "hard_deadline": False, "cognitive_demand": "free_time",
            "time_windows": "", "goal": "", "why": "", "answer": ""}
    fake_llm["chat_route"] = {**base, "intent": "task", "title": "Call bank", "estimate_min": 15}
    fake_llm["verify_alignment"] = {"goal": "", "fit": "none", "reason": "errand"}
    r = client.post("/v1/chat", json={"message": "remind me to call the bank, 15 min"}).json()
    card = r[0]["card"]
    assert card["kind"] == "task_questions" and card["draft"]["title"] == "Call bank"  # asks before drafting
    draft = {**card["draft"], "time_windows": "Mon-Fri 10:00-17:00", "why": "Fix the card limit"}
    v = client.post("/v1/chat/task", json={"draft": draft}).json()[0]["card"]
    assert v["kind"] == "task_verification" and v["verification"]["lockable"]
    assert client.get("/v1/tasks").json() == []  # still only a draft

    fake_llm["chat_route"] = {**base, "intent": "plan", "title": "Learn Rust"}
    fake_llm["strategy_extract"] = {"title": "Learn Rust", "summary": "s", "why": "w", "questions": [],
                                    "tasks": [{"title": "Read the book", "estimate_min": 60,
                                               "cognitive_demand": "fresh_mind", "depends_on": [], "why": ""}],
                                    "time_windows": []}
    r = client.post("/v1/chat", json={"message": "I want to learn Rust this month"}).json()
    assert r[0]["card"]["kind"] == "strategy" and r[0]["card"]["waiting_for"]["kind"] == "questions"
    history = client.get("/v1/chat").json()
    assert [m["role"] for m in history] == ["user", "assistant", "assistant", "user", "assistant"]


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

    assert "Profile" in (settings().vault_path / "Profile.md").read_text()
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


ROUTE = {"title": "", "estimate_min": 0, "deadline": "", "hard_deadline": False, "cognitive_demand": "free_time",
         "time_windows": "", "goal": "", "why": "", "answer": "", "target": "", "until": ""}


def test_chat_drop_asks_why_then_removes_and_keeps_reason(client, tmp_path, fake_llm):
    seed(tmp_path)
    keep = client.post("/v1/tasks", json={"title": "Write client report", "estimate_min": 60}).json()["task"]
    gone = client.post("/v1/tasks", json={"title": "Learn Blender basics", "estimate_min": 90}).json()["task"]
    fake_llm["chat_route"] = {**ROUTE, "intent": "drop", "target": "the blender thing"}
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
    fake_llm["chat_route"] = {**ROUTE, "intent": "defer", "target": "portfolio site", "until": ""}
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
    fake_llm["chat_route"] = {**ROUTE, "intent": "task", "title": "Email landlord", "estimate_min": 15}
    card = client.post("/v1/chat", json={"message": "email the landlord"}).json()[0]["card"]
    assert card["draft"]["time_windows"] == "Mon-Fri 18:30-21:30"
    fake_llm["chat_route"] = {**ROUTE, "intent": "task", "title": "Gym", "estimate_min": 60, "time_windows": "Sat 07:00-09:00"}
    assert client.post("/v1/chat", json={"message": "gym on saturday morning"}).json()[0]["card"]["draft"]["time_windows"] == "Sat 07:00-09:00"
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
    fake_llm["chat_route"] = {**ROUTE, "intent": "defer", "target": "thesis chapter"}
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
