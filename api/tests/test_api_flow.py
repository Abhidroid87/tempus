"""End-to-end PC loop against a real Postgres: seed -> insert (domino) -> start ->
pause -> complete -> negotiate a strategy -> nightly review -> vault."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import yaml

from tests.conftest import NOW


def seed(tmp_path: Path) -> None:
    from tempus.seed import seed as run_seed

    f = tmp_path / "anchors.yaml"
    f.write_text(yaml.safe_dump({
        "goals": [{"slug": "piano", "title": "Play piano", "why": "Music every day", "target_rate": 0.8}],
        "anchors": [
            {"kind": "routine", "title": "Sleep", "start": "23:00", "duration_min": 480},
            {"kind": "routine", "title": "Lunch", "start": "13:00", "duration_min": 60},
            {"kind": "goal", "goal": "piano", "title": "Piano", "start": "18:30", "duration_min": 30, "flex_min": 60},
        ],
    }))
    run_seed(f)


def blocks(client, day_offset=0):
    start = (NOW + timedelta(days=day_offset)).replace(hour=0)
    return client.get("/v1/schedule", params={"start": start.isoformat(), "end": (start + timedelta(days=1)).isoformat()}).json()


def test_auth_required(client):
    assert client.get("/v1/tasks", headers={"X-Tempus-Key": "wrong"}).status_code == 401


def test_seed_projects_vault_and_plans_anchors(client, tmp_path):
    seed(tmp_path)
    from tempus.config import settings

    vault = settings().vault_path
    assert (vault / "Goals/piano/piano.md").exists()
    assert (vault / f"Goals/piano/Journal/{NOW.date()}.md").exists()
    assert "Piano" in (vault / f"Plans/{NOW.date()}.md").read_text()
    assert any(b["title"] == "Piano" for b in blocks(client))


def test_domino_insert_and_preemption(client, tmp_path):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60}).json()
    b = client.post("/v1/tasks", json={"title": "Refactor", "estimate_min": 60}).json()
    assert a["plan"]["placed"] and b["plan"]["placed"]

    # start A, then insert an urgent Tier 1 task: it must preempt A and push B later
    first = next(x for x in blocks(client) if x["task_id"] == a["task"]["id"])
    client.post(f"/v1/blocks/{first['id']}/start")
    urgent = client.post("/v1/tasks", json={
        "title": "Client fix", "estimate_min": 30, "tier": 1, "deadline": (NOW + timedelta(hours=2)).isoformat()}).json()
    plan = urgent["plan"]
    assert plan["preemption"]["preempted_block_id"] == first["id"]
    day = blocks(client)
    live = [x for x in day if x["status"] in ("planned", "active")]
    assert live[0]["title"] == "Client fix"
    spans = [(datetime.fromisoformat(x["start_at"]), datetime.fromisoformat(x["end_at"])) for x in live]
    assert all(e1 <= s2 for (_, e1), (s2, _) in zip(spans, spans[1:])), "overlap in persisted plan"


def test_pause_and_complete_feed_calibration(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Deep read", "estimate_min": 90, "max_block_min": 90}).json()
    blk = next(x for x in blocks(client) if x["task_id"] == t["task"]["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")

    from tempus.services import planner

    planner.clock = lambda: NOW + timedelta(minutes=30)
    r = client.post(f"/v1/blocks/{blk['id']}/pause", json={"resume_mode": "later", "reason": "sleepy"}).json()
    assert r["minutes_done"] == 30 and r["remaining_min"] == 60
    nxt = [x for x in blocks(client) if x["task_id"] == t["task"]["id"] and x["status"] == "planned"]
    assert nxt and datetime.fromisoformat(nxt[0]["start_at"]) >= NOW + timedelta(minutes=90)  # 60 min cooldown

    client.post(f"/v1/blocks/{nxt[0]['id']}/start")
    planner.clock = lambda: NOW + timedelta(hours=3)
    done = client.post(f"/v1/blocks/{nxt[0]['id']}/complete", json={"difficulty": "hard", "task_finished": True}).json()
    assert done["remaining_min"] == 0
    assert client.get("/v1/tasks", params={"status": "done"}).json()[0]["title"] == "Deep read"


def test_strategy_draft_confirm_lock(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["strategy_extract"] = {
        "title": "Launch landing page", "summary": "Ship a landing page", "why": "Validate demand",
        "tasks": [
            {"title": "Write copy", "estimate_min": 60, "cognitive_demand": "fresh_mind", "depends_on": [], "why": ""},
            {"title": "Build page", "estimate_min": 120, "cognitive_demand": "free_time", "depends_on": [0], "why": ""},
        ],
        "questions": ["Which audience first?"],
    }
    r = client.post("/v1/strategies", json={"raw_input": "Landing page this week"}).json()
    sid = r["strategy"]["id"]
    assert r["waiting_for"]["kind"] == "questions"
    assert client.get("/v1/tasks").json() == []  # nothing scheduled before confirmation

    r = client.post(f"/v1/strategies/{sid}/answer", json={"answers": {
        "deadline": str((NOW + timedelta(days=3)).date()), "start": "", "cognitive_demand": "mixed",
        "mode": "deep_focus", "goal": "", "q1": "indie hackers"}}).json()
    opts = r["waiting_for"]["options"]
    assert [o["key"] for o in opts] == ["A", "B"]
    assert opts[0]["recommended"] and opts[0]["metrics"]["finish_at"]
    assert opts[1]["metrics"]["anchor_shift_min"] == 0  # lenient = zero anchor disruption

    # tweak -> re-priced, still waiting
    r = client.post(f"/v1/strategies/{sid}/confirm", json={"answers": {"mode": "lenient"}}).json()
    assert r["waiting_for"]["kind"] == "options" and r["waiting_for"]["options"][1]["recommended"]

    r = client.post(f"/v1/strategies/{sid}/confirm", json={"option": "A"}).json()
    assert r["strategy"]["status"] == "locked"
    titles = {t["title"]: t for t in client.get("/v1/tasks").json()}
    assert titles["Write copy"]["tier"] == 1 and titles["Build page"]["status"] == "scheduled"
    from tempus.config import settings

    assert list(settings().vault_path.glob(f"Decisions/D-{sid:04d} *.md"))


def test_nightly_review_reads_journal_and_adds_tier3(client, tmp_path, fake_llm):
    seed(tmp_path)
    from tempus.config import settings

    journal = settings().vault_path / f"Goals/piano/Journal/{NOW.date()}.md"
    journal.write_text(journal.read_text().replace("## What I did today", "## What I did today\nScales in C, 80 bpm"))
    fake_llm["nightly_subtasks"] = {"subtasks": [{"title": "Scales in G at 80 bpm", "estimate_min": 20, "why": "next key"}],
                                    "plateau": False, "plateau_note": ""}
    from tempus.services import planner

    planner.clock = lambda: NOW.replace(hour=22, minute=30)
    report = client.post("/v1/review/nightly").json()
    assert report["ingest"]["journals_updated"] == 1
    assert report["subtasks"] == [{"goal": "piano", "title": "Scales in G at 80 bpm"}]
    ai = [t for t in client.get("/v1/tasks").json() if t["source"] == "ai"]
    assert ai and ai[0]["tier"] == 3
    goal_note = (settings().vault_path / "Goals/piano/piano.md").read_text()
    assert "P(hitting 80% target)" in goal_note


def test_generated_region_preserves_your_notes(client, tmp_path):
    seed(tmp_path)
    from tempus.config import settings

    note = settings().vault_path / "Goals/piano/piano.md"
    note.write_text(note.read_text() + "\n\nMy own thoughts: try Hanon.\n")
    client.post("/v1/schedule/solve")
    seed(tmp_path)  # re-projects the goal note
    assert "My own thoughts: try Hanon." in note.read_text()


def test_vault_inbox_becomes_pending_strategy_once(client, tmp_path):
    seed(tmp_path)
    from tempus.config import settings

    inbox = settings().vault_path / "Inbox"
    inbox.mkdir(exist_ok=True)
    (inbox / "side-project.md").write_text("---\ntitle: Side project\n---\nBuild a CLI for X by Friday.\n")
    assert len(client.post("/v1/vault/ingest").json()["strategies_created"]) == 1
    assert client.post("/v1/vault/ingest").json()["strategies_created"] == []
    assert client.get("/v1/strategies").json()[0]["status"] == "pending_strategy"


def test_strategy_respects_time_windows_from_the_plan(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["strategy_extract"] = {
        "title": "Side project", "summary": "s", "why": "w", "questions": [],
        "tasks": [{"title": "Build it", "estimate_min": 240, "cognitive_demand": "free_time", "depends_on": [], "why": ""}],
        "time_windows": [{"days": [0, 1, 2, 3, 4], "start": "18:00", "end": "21:00"}],
    }
    r = client.post("/v1/strategies", json={"raw_input": "evenings only on weekdays, tired after 9pm"}).json()
    q = next(x for x in r["waiting_for"]["questions"] if x["key"] == "time_windows")
    assert q["default"] == "Mon-Fri 18:00-21:00"
    sid = r["strategy"]["id"]
    r = client.post(f"/v1/strategies/{sid}/answer", json={"answers": {
        "deadline": "", "start": "", "cognitive_demand": "mixed", "mode": "deep_focus", "goal": "",
        "time_windows": q["default"]}}).json()
    assert all("only Mon-Fri 18:00-21:00" in o["tradeoff"] for o in r["waiting_for"]["options"])
    client.post(f"/v1/strategies/{sid}/confirm", json={"option": "A"})
    task = client.get("/v1/tasks").json()[0]
    assert task["time_windows_text"] == "Mon-Fri 18:00-21:00"
    week = client.get("/v1/schedule", params={"start": NOW.isoformat(), "end": (NOW + timedelta(days=7)).isoformat()}).json()
    mine = [b for b in week if b["task_id"] == task["id"]]
    assert mine
    for b in mine:
        s, e = datetime.fromisoformat(b["start_at"]), datetime.fromisoformat(b["end_at"])
        assert s.weekday() < 5 and s.hour >= 18 and (e.hour, e.minute) <= (21, 0)


def test_starting_a_block_mid_minute_leaves_no_phantom_remainder(client, tmp_path):
    seed(tmp_path)
    from tempus.services import planner

    planner.clock = lambda: NOW + timedelta(seconds=55)  # real clocks are rarely on the minute
    t = client.post("/v1/tasks", json={"title": "Refactor tests", "estimate_min": 60}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    for later in (timedelta(minutes=1, seconds=20), timedelta(minutes=17, seconds=5)):
        planner.clock = lambda later=later: NOW + later  # a few minutes into the block, then well into it
        client.post("/v1/schedule/solve")
    mine = [b for b in blocks(client) if b["task_id"] == t["id"] and b["status"] in ("planned", "active")]
    assert [b["status"] for b in mine] == ["active"]
