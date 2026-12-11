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
    assert out["messages"][-1]["card"]["lines"][0]["text"].startswith("Moved “AI research”: today 3:00–4:30 PM")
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
    assert "this week: today" in line  # real placements, read back from the schedule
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
    assert e["label"].startswith("Idea for today: Get outside, one small step at a time, step 1 of 5: a 10-minute walk outside")
    assert e["task_id"] is None and not any("walk" in t["title"] for t in client.get("/v1/tasks").json())  # only offered
    tid = client.post("/v1/playbook/today", json={"answer": "ok"}).json()["today"]["task_id"]
    t = client.get(f"/v1/tasks/{tid}/detail").json()
    assert t["fixed"] and t["tier"] == 3 and t["upcoming"]  # "Sounds good": a real, small slot today
    # three good days in a row: the ladder moves up a step; a skipped step doesn't linger
    for d in range(1, 4):
        if client.get("/v1/day/plan").json()["experiment"]["task_id"] is None:
            client.post("/v1/playbook/today", json={"answer": "ok"})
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
    assert e and e["task_id"] is None  # offered, not added
    tid = client.post("/v1/playbook/today", json={"answer": "ok"}).json()["today"]["task_id"]
    assert tid
    out = client.post("/v1/playbook/today", json={"answer": "not_today"}).json()
    assert out["today"]["answer"] == "removed"
    assert client.get(f"/v1/tasks/{tid}/detail").json()["status"] == "dropped"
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


def routines(client, day_offset=0):
    start = (NOW + timedelta(days=day_offset)).replace(hour=0)
    return client.get("/v1/schedule", params={"start": start.isoformat(), "end": (start + timedelta(days=1)).isoformat(),
                                              "include_routine": "true"}).json()


# The owner's conversation of 2026-12-11: "outside 6:30-7:30, free till 8, dinner till 9:30" was not kept,
# a task asked for again with more details was created twice, and the copy landed at 18:40 in that time.
def test_busy_times_are_kept_free_from_then_on(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("change", "day")
    fake_llm["agent"] = act("I'll keep your evenings free.", [
        {"op": "block_time", "title": "Walk & dinner", "start": "18:30", "minutes": 180},
    ], remember=[{"section": "People and commitments", "fact": "walks 18:30-19:30 and makes dinner until 21:30 every day"}])
    chat = new_chat(client)
    out = say(client, chat["id"], "each day I go outside 6:30 to 7:30, keep free till 8, and dinner till 9:30")
    card = out["messages"][-1]["card"]
    assert card["status"] == "applied" and "Kept 18:30–21:30 free every day for “Walk & dinner”" in card["lines"][0]["text"], card["lines"]
    for day in (0, 1, 4):  # today and the days after: a routine the planner routes around
        assert any(b["title"] == "Walk & dinner" and b["start_at"][11:16] == "18:30" for b in routines(client, day))
    assert all(not ("18:30" <= b["start_at"][11:16] < "21:30") for b in blocks(client, 1))  # nothing else in there

    # later: a task asked for at 18:40 is not slipped in; Tempus says what's there and waits
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Ecommerce platform work", "minutes": 120, "start_at": at(18, 40)}])
    fake_llm["agent_repair"] = fake_llm["agent"]  # the model insists on 18:40: still not applied alone
    out = say(client, chat["id"], "add ecommerce work at 6:40 pm")
    card = out["messages"][-1]["card"]
    assert card["status"] == "pending", card  # not applied on its own
    assert "during “Walk & dinner”, when you said you're busy" in card["lines"][0]["text"]
    assert not any(b["title"] == "Ecommerce platform work" for b in blocks(client))

    # and the model can free it again
    fake_llm["agent_route"] = route("change", "day")
    fake_llm["agent"] = act("", [{"op": "unblock_time", "title": "walk"}])
    card = say(client, chat["id"], "I'm not walking any more")["messages"][-1]["card"]
    assert "Freed up “Walk & dinner”" in card["lines"][0]["text"]
    assert not any(b["title"] == "Walk & dinner" for b in routines(client, 1))


def test_asking_for_a_task_again_with_details_updates_it_instead_of_a_copy(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Ecommerce platform work", "minutes": 120, "start_at": at(16, 30)}])
    chat = new_chat(client)
    say(client, chat["id"], "start ecommerce platform work at 4:30 pm today")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Ecommerce platform work", "minutes": 120, "start_at": at(16, 30),
                                  "notes": "UI fixes and some UX checks"}])
    card = say(client, chat["id"], "in it I'll do UI work and some UX")["messages"][-1]["card"]
    tasks = [t for t in client.get("/v1/tasks").json() if t["title"] == "Ecommerce platform work"]
    assert len(tasks) == 1 and "UI fixes and some UX checks" in tasks[0]["notes"], card["lines"]
    assert starts(client, "Ecommerce platform work") == ["16:30"]


# 2026-12-11, later: "same task, different slots" became copies, the model "moved" things to where they already
# were, made the task a goal that doubled today, and answered with "task #31".
def test_the_same_work_at_another_time_is_one_task_with_two_slots(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Ecommerce platform work", "minutes": 120, "start_at": at(16, 30)}])
    chat = new_chat(client)
    say(client, chat["id"], "ecommerce work at 4:30 pm today")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Ecommerce platform work", "minutes": 60, "start_at": at(15, days=1)}])
    out = say(client, chat["id"], "and ecommerce platform work tomorrow at 3 for an hour")
    tasks = [t for t in client.get("/v1/tasks").json() if t["title"] == "Ecommerce platform work"]
    assert len(tasks) == 1, tasks  # one task (one chat, one history)
    assert starts(client, "Ecommerce platform work") == ["16:30"]
    assert [b["start_at"][11:16] for b in blocks(client, 1) if b["title"] == "Ecommerce platform work"] == ["15:00"]
    msg = out["messages"][-1]
    assert "one task at 2 times" in msg["content"] and "tomorrow 3:00–4:00 PM" in msg["content"]  # said in words


def test_restating_the_plan_changes_nothing_and_ids_are_names(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Ecommerce platform work", "estimate_min": 120, "fixed": True,
                                       "not_before": f"{at(16, 30)}:00+05:30"}).json()["task"]
    fake_llm["agent_route"] = route("change", "task", t["id"], "ecommerce")
    fake_llm["agent"] = act(f"Task #{t['id']} is set for 16:30.", [{"op": "move_task", "task_id": t["id"], "start_at": at(16, 30)}])
    out = say(client, new_chat(client, "task", t["id"])["id"], "it should be only at 4:30")
    msg = out["messages"][-1]
    assert msg["card"]["kind"] == "info" and "#" not in msg["content"] and "“Ecommerce platform work”" in msg["content"]


def test_a_goal_made_from_todays_task_starts_after_it(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Ecommerce platform work", "estimate_min": 120, "fixed": True,
                                       "not_before": f"{at(16, 30)}:00+05:30"}).json()["task"]
    fake_llm["agent_route"] = route("change", "task", t["id"], "ecommerce")
    fake_llm["agent"] = act("", [{"op": "create_goal", "title": "Ecommerce platform work", "minutes": 90,
                                  "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": "15:00"}])
    out = say(client, new_chat(client, "task", t["id"])["id"], "make this a long-term goal, every day at 3 from tomorrow")
    line = out["messages"][-1]["card"]["lines"][0]["text"]
    assert "next session tomorrow 3:00 PM" in line and "can be changed" in line, line
    today = [b for b in routines(client) if b["title"] == "Ecommerce platform work"]
    assert [b["start_at"][11:16] for b in today] == ["16:30"]  # today: the task, not a second goal session
    assert any(b["start_at"][11:16] == "15:00" and b["kind"] == "goal" for b in routines(client, 1))


def test_tasks_they_did_not_mention_are_not_changed_on_their_own(client, tmp_path, fake_llm):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60}).json()["task"]
    b = client.post("/v1/tasks", json={"title": "Gym session", "estimate_min": 60}).json()["task"]
    fake_llm["agent_route"] = route("change", "task", a["id"], "report")
    fake_llm["agent"] = act("", [{"op": "move_task", "task_id": a["id"], "start_at": at(15)},
                                 {"op": "move_task", "task_id": b["id"], "start_at": at(17)}])
    out = say(client, new_chat(client)["id"], "move the report to 3 pm")
    card = out["messages"][-1]["card"]
    assert card["status"] == "pending"  # the gym move waits for Apply
    assert any(p["stage"] == "hold" for p in card["pipeline"])


def test_doing_finished_work_again_reopens_the_same_task(client, tmp_path, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Ecommerce platform work", "estimate_min": 60}).json()["task"]
    from tempus.db import SessionLocal
    from tempus.models import Task

    with SessionLocal() as ses:
        done = ses.get(Task, t["id"])
        done.status, done.remaining_min, done.completed_at = "done", 0, NOW
        ses.commit()
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Ecommerce platform work", "minutes": 60, "start_at": at(10, days=1)}])
    say(client, new_chat(client)["id"], "ecommerce platform work again tomorrow at 10")
    same = [x for x in client.get("/v1/tasks").json() if x["title"] == "Ecommerce platform work"]
    assert [x["id"] for x in same] == [t["id"]] and same[0]["status"] != "done"


def test_chats_about_the_same_work_become_one(client, tmp_path, fake_llm):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Ecommerce platform work", "estimate_min": 60}).json()["task"]
    from tempus.db import SessionLocal
    from tempus.models import ChatMessage, ChatSession, Task
    from tempus.services import agent

    with SessionLocal() as s:  # what an older build left behind: a copy of the task with its own chat
        b = Task(title="Ecommerce platform work", tier=2, estimate_min=60, remaining_min=60, status="dropped")
        s.add(b)
        s.flush()
        c1 = ChatSession(focus_kind="task", focus_id=a["id"], title="Task: Ecommerce platform work")
        c2 = ChatSession(focus_kind="task", focus_id=b.id, title="Task: Ecommerce platform work")
        s.add_all([c1, c2])
        s.flush()
        s.add(ChatMessage(session_id=c2.id, role="user", content="delete this task"))
        assert agent.merge_duplicate_chats(s) == 1
        left = s.query(ChatSession).filter_by(focus_kind="task").all()
        assert [(x.focus_id) for x in left] == [a["id"]]  # the chat of the live task stays
        assert [m.content for m in s.query(ChatMessage).filter_by(session_id=left[0].id)] == ["delete this task"]
        s.commit()
    # a new chat for the same work opens that one
    assert new_chat(client, "task", a["id"])["id"] == left[0].id


def test_untimed_work_that_only_fits_days_away_is_asked_first(client, tmp_path, fake_llm):
    seed(tmp_path)
    from datetime import time

    from tempus.db import SessionLocal
    from tempus.models import Anchor

    with SessionLocal() as ses:  # busy all day today (Tue) and tomorrow (Wed)
        ses.add(Anchor(kind="routine", title="Conference", start_time=time(8, 0), duration_min=780, days=[1, 2]))
        for an in ses.query(Anchor).filter(Anchor.kind == "goal"):
            an.active = False  # (the seed's piano slot would sit inside the conference)
        ses.commit()
    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Read a paper", "minutes": 120}])
    fake_llm["agent_repair"] = fake_llm["agent"]
    card = say(client, new_chat(client)["id"], "add reading a paper")["messages"][-1]["card"]
    assert card["status"] == "pending" and "the first time it fits is" in card["lines"][0]["text"], card["lines"]
