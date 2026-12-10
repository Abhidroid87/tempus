"""The assistant pipeline (services/agent.py): route -> gather -> plan & act -> check -> repair -> apply -> learn.
The scenarios come from the owner's real conversation of 2026-12-10, where the old chat merged a day
plan into one goal and kept saying "I'll set it up" without changing anything."""
from __future__ import annotations

from datetime import timedelta

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed


def route(intent, kind="none", id_=0, name=""):
    return {"intent": intent, "about": {"kind": kind, "id": id_, "name": name}}


def act(reply="", actions=(), plan=("look at the schedule",), remember=(), title=""):
    full = []
    for a in actions:
        full.append({"task_id": 0, "goal_slug": "", "title": "", "minutes": 0, "start_at": "", **a})
    return {"plan": list(plan), "reply": reply, "actions": full, "remember": list(remember), "session_title": title}


def at(h, m=0, days=0):
    return (NOW + timedelta(days=days)).replace(hour=h, minute=m).strftime("%Y-%m-%dT%H:%M")


def new_chat(client, kind="general", fid=None):
    return client.post("/v1/chat/sessions", json={"focus_kind": kind, "focus_id": fid}).json()


def say(client, sid, text, mode="auto"):
    r = client.post(f"/v1/chat/sessions/{sid}/messages", json={"message": text, "mode": mode})
    assert r.status_code == 200, r.text
    return r.json()


def starts(client, title):
    return sorted(b["start_at"][11:16] for b in blocks(client) if b.get("title") == title)


def test_plan_my_day_makes_one_item_each_at_its_own_time(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("plan_day", "day")
    fake_llm["agent"] = act("Here's your day with breaks between.", [
        {"op": "create_task", "title": "E-commerce testing fixes", "minutes": 120, "start_at": at(10), "area": "work"},
        {"op": "create_task", "title": "AI research: pick a topic", "minutes": 120, "start_at": at(14, 30), "area": "learning"},
        {"op": "create_task", "title": "Time-management app", "minutes": 60, "start_at": at(17)},
    ], plan=["see what's free today", "one block per project", "keep breaks"], title="Today's plan")
    chat = new_chat(client)
    out = say(client, chat["id"], "plan my day from 9: ecommerce in the morning, AI research in the afternoon, my app at 5 pm")
    card = out["messages"][-1]["card"]
    assert card["kind"] == "changes" and card["status"] == "applied" and all(ln["ok"] for ln in card["lines"])
    assert starts(client, "E-commerce testing fixes")[0] == "10:00"
    assert starts(client, "AI research: pick a topic")[0] == "14:30"
    assert starts(client, "Time-management app") == ["17:00"]
    assert [p["stage"] for p in card["pipeline"]] == ["route", "gather", "plan", "check", "apply"]
    assert out["session"]["focus_kind"] == "day" and out["session"]["title"] == "Today's plan"
    assert {t["skill"] for t in card["trace"] if t["wrote"]} == {"schedule"}


def test_changing_an_existing_task_really_changes_it(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "AI research", "estimate_min": 90}).json()["task"]
    fake_llm["agent_route"] = route("change", "task", t["id"], "research")
    fake_llm["agent"] = act("Moving research to 3 pm.", [{"op": "move_task", "task_id": t["id"], "start_at": at(15)}])
    out = say(client, new_chat(client)["id"], "move the research to 3pm")
    assert out["messages"][-1]["card"]["lines"][0]["text"].startswith("Moved “AI research”: Tue 15:00")
    assert starts(client, "AI research")[0] == "15:00"
    assert out["session"]["focus_kind"] == "task" and out["session"]["focus_id"] == t["id"]  # the chat now knows

    fake_llm["agent"] = act("", [{"op": "update_task", "task_id": t["id"], "minutes": 45, "priority": "high"}])
    say(client, out["session"]["id"], "make it 45 minutes, it's important")
    task = client.get(f"/v1/tasks/{t['id']}/detail").json()
    assert task["remaining_min"] == 45 and task["importance"] == 4


def test_free_slots_are_computed_from_the_schedule_not_made_up(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("question")
    out = say(client, new_chat(client)["id"], "telm what slots I have free")
    text = out["messages"][-1]["content"]
    assert text.startswith("Free inside your usual hours. Today: 09:") and "14:00" in text  # around lunch, from code
    assert "agent" not in fake_llm  # the model was never asked to make this up


def test_it_never_claims_a_change_it_did_not_make(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("I'll set up your morning session at 09:00 and research at 15:00.", [])
    out = say(client, new_chat(client)["id"], "ok do it")
    assert out["messages"][-1]["content"].startswith("I haven't changed anything yet")
    assert client.get("/v1/tasks").json() == []


def test_when_unsure_which_task_it_asks_then_carries_on(client, tmp_path, fake_llm):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Research paper draft", "estimate_min": 60}).json()["task"]
    client.post("/v1/tasks", json={"title": "Research topic search", "estimate_min": 60})
    fake_llm["agent_route"] = route("change", "task", 0, "research")
    chat = new_chat(client)
    out = say(client, chat["id"], "push the research to tomorrow")
    q = out["messages"][-1]
    assert q["content"] == "Are you talking about one of these?" and q["card"]["kind"] == "which"
    assert {c["title"] for c in q["card"]["candidates"]} >= {"Research paper draft", "Research topic search"}
    assert client.get(f"/v1/tasks/{a['id']}/detail").json()["not_before"] is None  # nothing touched yet

    fake_llm["agent_route"] = route("change", "task", a["id"], "Research paper draft")
    fake_llm["agent"] = act("", [{"op": "defer_task", "task_id": a["id"], "until": (NOW + timedelta(days=1)).date().isoformat()}])
    out = client.post(f"/v1/chat/messages/{q['id']}/choose", json={"kind": "task", "id": a["id"]}).json()
    assert out["session"]["focus_id"] == a["id"] and out["messages"][-1]["card"]["lines"][0]["text"].startswith("Postponed")


def test_a_taken_time_is_repaired_before_anything_is_applied(client, tmp_path, fake_llm):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "Standup", "estimate_min": 30, "fixed": True, "not_before": f"{at(15)}:00+05:30"})
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Call bank", "minutes": 30, "start_at": at(15)}])  # taken
    fake_llm["agent_repair"] = act("Standup is at 15:00, so I put it right after.",
                                   [{"op": "create_task", "title": "Call bank", "minutes": 30, "start_at": at(14, 15)}])
    out = say(client, new_chat(client)["id"], "call the bank at 3")
    card = out["messages"][-1]["card"]
    assert "repair" in [p["stage"] for p in card["pipeline"]]
    assert starts(client, "Call bank") == ["14:15"] and all(ln["ok"] for ln in card["lines"])


def test_cleanup_removes_a_goal_slot_from_the_timeline_and_undo_brings_it_back(client, tmp_path, fake_llm):
    seed(tmp_path)
    assert any(b["title"] == "Piano" for b in blocks(client))
    fake_llm["agent_route"] = route("cleanup", "goal")
    fake_llm["agent"] = act("Removing the piano slot.", [{"op": "drop_goal", "goal_slug": "piano"}])
    out = say(client, new_chat(client)["id"], "clean up my timeline, drop piano for now")
    done = out["messages"][-1]
    assert done["card"]["lines"][0]["text"] == "Removed goal “Play piano” and its future slots"
    assert not any(b["title"] == "Piano" for b in blocks(client))
    client.post(f"/v1/chat/messages/{done['id']}/undo")
    assert any(b["title"] == "Piano" for b in blocks(client))


def test_ask_first_mode_waits_for_apply_and_can_be_adjusted(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("plan_day", "day")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Research", "minutes": 60, "start_at": at(15)}])
    sid = new_chat(client)["id"]
    out = say(client, sid, "research in the afternoon", mode="ask")
    assert out["messages"][-1]["card"]["status"] == "pending" and client.get("/v1/tasks").json() == []
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Research", "minutes": 60, "start_at": at(16)}])
    out = say(client, sid, "make it 4 pm instead", mode="ask")
    assert [a["start_at"][11:16] for a in out["messages"][-1]["card"]["actions"]] == ["16:00"]  # replaced, not added
    client.post(f"/v1/chat/sessions/{sid}/apply")
    assert starts(client, "Research") == ["16:00"]


def test_reminders_and_steps_are_part_of_the_conversation(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Client meeting", "estimate_min": 30}).json()["task"]
    fake_llm["agent_route"] = route("reminders", "task", t["id"])
    fake_llm["agent"] = act("", [{"op": "set_reminder", "task_id": t["id"], "remind_min": 15, "alarm": True}])
    say(client, new_chat(client, "task", t["id"])["id"], "remind me 15 minutes before and ring")
    d = client.get(f"/v1/tasks/{t['id']}/detail").json()
    assert d["remind_min"] == 15 and d["alarm"] is True


def test_the_about_me_document_learns_from_chat_and_is_editable(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("talk")
    fake_llm["agent"] = act("Nice, research it is.", remember=[{"section": "Interests", "fact": "AI research; wants to publish a paper"},
                                                               {"section": "preferences", "fact": "No phone during work blocks"}])
    out = say(client, new_chat(client)["id"], "I'm into research and want to publish a paper; keep me off my phone")
    assert "Noted in your profile" in out["messages"][-1]["content"]
    doc = client.get("/v1/profile/doc").json()["doc"]
    assert "## Interests\n- AI research; wants to publish a paper" in doc and "## Preferences and rules\n- No phone during work blocks" in doc
    say(client, out["session"]["id"], "same again")  # the same facts again are not duplicated
    assert client.get("/v1/profile/doc").json()["doc"].count("publish a paper") == 1
    client.put("/v1/profile/doc", json={"doc": doc.replace("AI research", "ML research")})
    from tempus.db import SessionLocal
    from tempus.services import profile

    with SessionLocal() as s:
        assert "ML research" in profile.context(s)


def test_each_task_has_one_chat_that_starts_with_its_details(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Portfolio site", "estimate_min": 90}).json()["task"]
    a = new_chat(client, "task", t["id"])
    b = new_chat(client, "task", t["id"])
    assert a["id"] == b["id"] and a["focus_label"] == "Task: Portfolio site"
    assert a["messages"][0]["content"].startswith("This chat is about “Portfolio site”")
    opts = client.get("/v1/chat/focus-options").json()
    assert opts["tasks"][0]["title"] == "Portfolio site" and opts["tasks"][0]["next_at"]
    assert [x["title"] for x in client.get("/v1/chat/sessions").json()] == ["Task: Portfolio site"]


def test_skills_are_listed_and_their_background_checks_run(client, tmp_path):
    seed(tmp_path)
    keys = [x["key"] for x in client.get("/v1/ai/skills").json()]
    assert keys == ["context", "schedule", "timeline", "reminders", "rewards", "cognitive", "strategies"]
    client.post("/v1/tasks", json={"title": "Dentist", "estimate_min": 30, "fixed": True,
                                   "not_before": (NOW + timedelta(hours=3)).isoformat(), "remind_min": None})
    from tempus.db import SessionLocal
    from tempus.models import Task

    with SessionLocal() as s:  # a fixed task created without a reminder
        t = s.query(Task).filter_by(title="Dentist").one()
        t.remind_min = None
        s.commit()
    assert client.post("/v1/ai/skills/reminders/check").json()["reminders_set"] == ["Dentist"]
    fb = client.post("/v1/ai/skills/cognitive/check").json()["feedback"]
    assert fb and any(a["kind"] == "advised" for a in client.get("/v1/ai/activity").json())


def test_every_change_moves_the_live_version(client, tmp_path):
    seed(tmp_path)
    from tempus.services import live

    v = live.version()
    client.post("/v1/tasks", json={"title": "Anything", "estimate_min": 30})
    assert live.version() > v
    v = live.version()
    client.get("/v1/tasks")
    assert live.version() == v  # reading changes nothing


def test_the_profile_interview_is_asked_once_and_never_in_chat(client, tmp_path):
    seed(tmp_path)
    assert client.get("/v1/profile/doc").json()["interview_done"] is False
    client.post("/v1/profile/interview/skip")
    assert client.get("/v1/profile/doc").json()["interview_done"] is True


def test_a_long_term_goal_is_flexible_sessions_fitted_around_the_schedule(client, tmp_path, fake_llm):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "Client work", "estimate_min": 180, "fixed": True, "not_before": f"{at(10)}:00+05:30"})
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("A research habit, three times a week.", [
        {"op": "create_goal", "title": "AI research practice", "minutes": 60, "per_week": 3, "area": "learning"}])
    out = say(client, new_chat(client)["id"], "I want to get into AI research long term")
    line = out["messages"][-1]["card"]["lines"][0]["text"]
    assert line.startswith("New goal “AI research practice”: 3 × 60 min a week, fitted around your schedule")
    assert "this week: Tue" in line  # real placements, read back from the schedule
    sess = [b for b in blocks(client) if (b.get("title") or "").startswith("AI research practice")]
    assert sess and all(not (at(10) <= b["start_at"][:16] < at(13)) for b in sess)  # never on top of the client work
    from tempus.db import SessionLocal
    from tempus.models import Anchor, Goal
    from tempus.services import goalsessions

    with SessionLocal() as s:
        g = s.query(Goal).filter_by(title="AI research practice").one()
        assert g.per_week == 3 and s.query(Anchor).filter_by(goal_id=g.id).count() == 0  # no fixed slot
        assert goalsessions.ensure(s) == []  # topped up already: running it again adds nothing


def test_a_task_from_chat_arrives_filled_in(client, tmp_path, fake_llm, monkeypatch):
    seed(tmp_path)
    from tempus.services import autosteps

    monkeypatch.setattr(autosteps, "ENABLED", True)
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "E-commerce testing fixes", "minutes": 120, "start_at": at(10),
                                  "notes": "Platform is in testing; fix checkout bugs and the slow product page before launch."}])
    fake_llm["auto_steps"] = {"steps": ["List open bugs", "Fix checkout", "Profile product page", "Retest"],
                              "approach": "Start with what blocks launch: checkout first, then speed.",
                              "tips": ["Write down how to reproduce each bug", "Retest on mobile too"]}
    out = say(client, new_chat(client)["id"], "morning: ecommerce testing fixes, checkout bugs and slow product page")
    tid = out["messages"][-1]["card"]["lines"][0]["task_id"]
    d = client.get(f"/v1/tasks/{tid}/detail").json()  # the background fill-in ran after the reply
    assert d["notes"] == "Platform is in testing; fix checkout bugs and the slow product page before launch."  # yours only
    assert d["ai"]["approach"].startswith("Start with what blocks launch") and "Retest on mobile too" in d["ai"]["tips"]
    assert [c["title"] for c in d["checklist"]][0] == "List open bugs"
    assert "_ai" not in d["context"]
    # change your notes: the suggestions are written again to answer them
    fake_llm["auto_steps"] = {"steps": ["Reproduce on mobile Safari"], "approach": "Since it only happens on mobile, start there.", "tips": []}
    client.patch(f"/v1/tasks/{tid}", json={"notes": d["notes"] + " The checkout bug only happens on mobile."})
    d = client.get(f"/v1/tasks/{tid}/detail").json()
    assert d["ai"]["approach"].startswith("Since it only happens on mobile") and d["ai"]["steps"] == ["Reproduce on mobile Safari"]
    assert [c["title"] for c in d["checklist"]][0] == "List open bugs"  # your steps untouched; new ones are suggestions


def test_day_plans_fill_the_parts_of_the_day_and_never_make_breaks_into_tasks():
    from tempus.services.agent import shape_day

    acts = [{"op": "create_task", "title": t, "minutes": 50, "start_at": f"2026-12-11T{h}", "label": f"Add “{t}” (50 min, Fri {h})"}
            for t, h in (("E-commerce", "09:00"), ("Break", "09:50"), ("AI research", "13:00"), ("App", "17:00"))]
    out = shape_day([dict(a) for a in acts], "ecommerce in the morning, research in the afternoon, app at 5")
    assert [(a["title"], a["minutes"]) for a in out] == [("E-commerce", 180), ("AI research", 180), ("App", 50)]
    assert out[0]["label"] == "Add “E-commerce” (180 min, Fri 09:00)"
    kept = shape_day([dict(a) for a in acts], "ecommerce for 50 minutes then research")  # lengths given: respected
    assert [a["minutes"] for a in kept] == [50, 50, 50]


def test_moving_into_a_gap_shortens_instead_of_pushing_a_fixed_item(client, tmp_path, fake_llm):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "App work", "estimate_min": 60, "fixed": True, "not_before": f"{at(17)}:00+05:30"})
    t = client.post("/v1/tasks", json={"title": "AI research", "estimate_min": 135}).json()["task"]
    fake_llm["agent_route"] = route("change", "task", t["id"])
    fake_llm["agent"] = act("", [{"op": "move_task", "task_id": t["id"], "start_at": at(16)}])
    out = say(client, new_chat(client)["id"], "move the AI research to 4 pm")
    assert "50 min, to end before “App work”" in out["messages"][-1]["card"]["actions"][0]["label"]
    assert starts(client, "App work") == ["17:00"] and starts(client, "AI research")[0] == "16:00"

    fake_llm["agent_route"] = route("reminders", "task", t["id"])
    fake_llm["agent"] = act("", [{"op": "set_reminder", "task_id": t["id"], "remind_min": 0}])
    say(client, out["session"]["id"], "remind me 15 minutes before")
    assert client.get(f"/v1/tasks/{t['id']}/detail").json()["remind_min"] == 15


def test_the_playbook_takes_you_outside_step_by_step(client, tmp_path, monkeypatch):
    seed(tmp_path)
    from tempus.db import SessionLocal
    from tempus.models import Play
    from tempus.services import planner, playbook

    monkeypatch.setattr(playbook, "ENABLED", True)
    client.put("/v1/profile/doc", json={"doc": "# About me\n\n## Who I am\n- Quite introvert, I mostly stay in my room\n"})
    with SessionLocal() as s:
        playbook.sync_library(s)
        sig = playbook.signals(s, NOW)
        assert sig["wants_outside"] and sig["indoors"]
        for p in s.query(Play).filter(Play.key != "get_outside"):
            p.status = "off"
        s.commit()
    e = client.get("/v1/day/plan").json()["experiment"]
    assert e["label"].startswith("Trying: Get outside, one small step at a time, step 1 of 5: a 10-minute walk outside")
    t = client.get(f"/v1/tasks/{e['task_id']}/detail").json()
    assert t["fixed"] and t["tier"] == 3 and t["upcoming"]  # a real, small slot today
    # three good days in a row: the ladder moves up a step; a skipped step doesn't linger
    for d in range(1, 4):
        tid = client.get("/v1/day/plan").json()["experiment"]["task_id"]
        b = next(x for x in client.get("/v1/schedule", params={"end": (NOW + timedelta(days=d + 1)).isoformat()}).json() if x["task_id"] == tid)
        client.post(f"/v1/blocks/{b['id']}/complete", json={"difficulty": "easy", "task_finished": True})
        planner.clock = lambda d=d: NOW + timedelta(days=d)
    client.get("/v1/day/plan")  # each day is scored the next morning
    with SessionLocal() as s:
        p = s.get(Play, "get_outside")
        assert p.wins == 3 and p.level == 2
    pb = client.get("/v1/playbook").json()
    card = next(c for c in pb["cards"] if c["key"] == "get_outside")
    assert card["rate"] == 1.0 and card["levels"][1].startswith("20 minutes in a park")
    # you can read the research it's based on, and see why Tempus thinks it works for you
    assert card["references"][0]["url"] == "https://doi.org/10.1016/j.cpr.2006.11.001" and card["references"][0]["year"] == 2007
    assert card["estimate"] == 0.8 and card["fit"][0] == "Worked 3 of 3 times for you so far."
    assert pb["method"]["title"] == "A tutorial on Thompson sampling"
    if_then = next(c for c in pb["cards"] if c["key"] == "if_then")
    assert if_then["references"][0]["authors"].startswith("Gollwitzer") and if_then["fit"][0].startswith("Not tried on you yet")


def test_research_proposes_only_grounded_new_techniques_for_you_to_approve(client, tmp_path, fake_llm, monkeypatch):
    seed(tmp_path)
    from tempus.services import research

    monkeypatch.setattr(research, "search", lambda q, limit=5: [
        {"title": "Walking meetings", "url": "https://example.org/walk", "content": "Study: walking boosts creativity"}])
    fake_llm["research_strategies"] = {"cards": [
        {"name": "Walking calls", "area": "health", "what": "Take calls while walking.", "why": "Walking boosts creative thinking.",
         "try_this": "Take your next call on a walk", "minutes": 20, "source_url": "https://example.org/walk"},
        {"name": "Made-up trick", "area": "focus", "what": "x", "why": "y", "try_this": "z", "minutes": 10,
         "source_url": "https://invented.example/nothing"}]}
    out = client.post("/v1/playbook/research").json()
    assert out["proposed"] == ["Walking calls"]  # the one without a real source was dropped
    pb = client.get("/v1/playbook").json()
    card = next(c for c in pb["cards"] if c["name"] == "Walking calls")
    assert card["status"] == "proposed" and card["source_url"] == "https://example.org/walk"
    client.patch(f"/v1/playbook/{card['key']}", json={"status": "active"})
    assert next(c for c in client.get("/v1/playbook").json()["cards"] if c["key"] == card["key"])["status"] == "active"



def test_the_playbook_reads_the_day_and_listens_to_you(client, tmp_path, monkeypatch):
    seed(tmp_path)
    from tempus.db import SessionLocal
    from tempus.models import Play
    from tempus.services import playbook

    monkeypatch.setattr(playbook, "ENABLED", True)
    client.put("/v1/profile/doc", json={"doc": "# About me\n\n## Who I am\n- introvert, I stay in my room a lot\n"})
    # a packed day with a deadline tomorrow: nothing that adds time to the day
    client.post("/v1/tasks", json={"title": "Client release", "estimate_min": 240, "tier": 1,
                                   "deadline": (NOW + timedelta(hours=20)).isoformat()})
    with SessionLocal() as s:
        sig = playbook.signals(s, NOW)
        assert sig["busy"]
        picks = [p.key for p in playbook.choose(s, sig, NOW.date())]
        assert "get_outside" not in picks and "fresh_start" not in picks
    # a light day: the step happens, and "Not today" takes it away without counting against it
    client.patch(f"/v1/tasks/{client.get('/v1/tasks').json()[0]['id']}", json={"status": "dropped"})
    e = client.get("/v1/day/plan").json()["experiment"]
    assert e and e["task_id"]
    out = client.post("/v1/playbook/today", json={"answer": "not_today"}).json()
    assert out["today"]["answer"] == "removed"
    assert client.get(f"/v1/tasks/{e['task_id']}/detail").json()["status"] == "dropped"
    with SessionLocal() as s:
        assert sum(p.losses for p in s.query(Play)) == 0



def test_tempus_researches_how_to_do_a_task_with_real_sources(client, tmp_path, fake_llm, monkeypatch):
    seed(tmp_path)
    from tempus.services import research

    monkeypatch.setattr(research, "search", lambda q, limit=6: [
        {"title": "How to write a paper (study of 400 writers)", "url": "https://example.edu/writing", "content": "daily short sessions"}])
    fake_llm["research_task"] = {"tips": [
        {"tip": "Write in short daily sessions; a study of 400 writers found it doubled output.", "source_url": "https://example.edu/writing"},
        {"tip": "Invented tip", "source_url": "https://nowhere.example/x"}]}
    t = client.post("/v1/tasks", json={"title": "Write the research paper draft", "estimate_min": 120}).json()["task"]
    out = client.post(f"/v1/tasks/{t['id']}/research").json()
    assert [x["url"] for x in out["tips"]] == ["https://example.edu/writing"]  # only the real page
    d = client.get(f"/v1/tasks/{t['id']}/detail").json()
    assert d["ai"]["research"][0]["title"].startswith("How to write a paper")
    fields = client.get("/v1/playbook").json()["fields"]
    assert "Behavioural economics and money" in [f["name"] for f in fields] and len(fields) == 10
