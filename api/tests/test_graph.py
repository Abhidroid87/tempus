"""Obsidian graph layer: typed notes, resolvable links, connected node types, no churn."""
from __future__ import annotations

import json
import re
from datetime import timedelta

import frontmatter

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed

LINK_RE = re.compile(r"\[\[([^\]|\\]+)(?:\\?\|[^\]]*)?\]\]")


def vault():
    from tempus.config import settings

    return settings().vault_path


def note(path: str) -> frontmatter.Post:
    return frontmatter.loads((vault() / f"{path}.md").read_text())


def one(pattern: str) -> str:
    hits = sorted(vault().glob(pattern))
    assert len(hits) == 1, (pattern, hits)
    return str(hits[0].relative_to(vault()))[:-3]


def build_history(client, tmp_path, fake_llm):
    """A realistic day: a goal-linked task with a pause and a session, plus a locked decision."""
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Learn Clair de Lune: bars 1-8", "estimate_min": 60,
                                       "goal_slug": "piano", "cognitive_demand": "fresh_mind"}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    from tempus.services import planner

    planner.clock = lambda: NOW + timedelta(minutes=20)
    client.post(f"/v1/blocks/{blk['id']}/pause", json={"resume_mode": "immediate", "reason": "sleepy", "note": "yawning"})
    nxt = next(b for b in blocks(client) if b["task_id"] == t["id"] and b["status"] == "planned")
    planner.clock = lambda: NOW + timedelta(minutes=30)
    client.post(f"/v1/blocks/{nxt['id']}/start")
    planner.clock = lambda: NOW + timedelta(minutes=75)
    client.post(f"/v1/blocks/{nxt['id']}/complete", json={"difficulty": "hard", "comment": "left hand", "task_finished": True})

    fake_llm["strategy_extract"] = {
        "title": "Piano recital prep", "summary": "Prepare a short recital", "why": "Play for friends",
        "tasks": [{"title": "Choose 3 pieces", "estimate_min": 30, "cognitive_demand": "free_time", "depends_on": [], "why": ""}],
        "questions": [],
    }
    sid = client.post("/v1/strategies", json={"raw_input": "Recital in two weeks"}).json()["strategy"]["id"]
    client.post(f"/v1/strategies/{sid}/answer", json={"answers": {
        "deadline": "", "start": "", "cognitive_demand": "mixed", "mode": "lenient", "goal": "piano"}})
    client.post(f"/v1/strategies/{sid}/confirm", json={"option": "B"})
    assert client.post("/v1/vault/project", params={"scope": "full"}).status_code == 200
    return t, sid


def test_every_link_in_the_vault_resolves(client, tmp_path, fake_llm):
    build_history(client, tmp_path, fake_llm)
    dangling = []
    for f in vault().rglob("*.md"):
        if "Templates" in f.parts:
            continue
        for target in LINK_RE.findall(f.read_text()):
            if not (vault() / f"{target}.md").exists():
                dangling.append((str(f.relative_to(vault())), target))
    assert dangling == []


def test_node_types_are_typed_and_connected(client, tmp_path, fake_llm):
    t, sid = build_history(client, tmp_path, fake_llm)
    task = one(f"Tasks/* (T{t['id']}).md")
    decision = one(f"Decisions/D-{sid:04d} *.md")
    daily, goal, friction = f"Plans/{NOW.date()}", "Goals/piano/piano", "Friction/Sleepy"

    tn = note(task)
    assert tn["type"] == "task" and tn["tier"] == 2 and tn["status"] == "done"
    assert "tier/2" in tn["tags"] and "goal/piano" in tn["tags"] and re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", tn["valid_from"])  # DB clock, not the pinned one
    assert goal in tn["goal"] and friction in tn["friction"][0]
    assert f"[[{friction}|Sleepy]]" in tn.content and f"[[{daily}|" in tn.content

    dn = note(daily)
    assert dn["type"] == "daily" and dn["pauses"] == 1 and dn["done_min"] > 0
    assert any(task in x for x in dn["tasks"]) and any(friction in x for x in dn["friction"])
    assert f"[[{decision}|" in dn.content and "Goals/piano/Journal/" in dn.content

    gn = note(goal)
    assert gn["type"] == "goal" and decision in gn["decisions"][0] and friction in gn["friction"][0]
    assert f"[[{task}|" in gn.content

    dec = note(decision)
    assert dec["type"] == "decision" and dec["status"] == "locked" and dec["chosen_option"] == "B"
    assert goal in dec["goals"][0] and dec["tasks"]

    fr = note(friction)
    assert fr["type"] == "friction" and fr["count_total"] == 1 and fr["avg_min_before_pause"] == 20
    assert goal in fr["goals"][0] and f"[[{task}|" in fr.content

    jn = frontmatter.loads((vault() / f"Goals/piano/Journal/{NOW.date()}.md").read_text())
    assert jn["type"] == "journal" and goal in jn["goal"]


def test_unchanged_notes_are_not_rewritten(client, tmp_path, fake_llm):
    build_history(client, tmp_path, fake_llm)
    before = {f: f.stat().st_mtime_ns for f in vault().rglob("*.md")}
    assert client.post("/v1/vault/project", params={"scope": "full"}).json()["written"] == 0
    assert {f: f.stat().st_mtime_ns for f in vault().rglob("*.md")} == before


def test_rename_moves_note_and_keeps_your_text(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Draft essay", "estimate_min": 30}).json()["task"]
    rel = one(f"Tasks/* (T{t['id']}).md")
    path = vault() / f"{rel}.md"
    path.write_text(path.read_text() + "\nMy outline: intro, 3 points.\n")
    client.patch(f"/v1/tasks/{t['id']}", json={"title": "Draft essay on habits"})
    new = vault() / f"Tasks/Draft essay on habits (T{t['id']}).md"
    assert new.exists() and not path.exists()
    assert "My outline: intro, 3 points." in new.read_text()


def test_user_properties_survive_and_stale_tempus_keys_go(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Taxes", "estimate_min": 60, "tier": 1,
                                       "deadline": (NOW + timedelta(days=2)).isoformat()}).json()["task"]
    rel = one(f"Tasks/* (T{t['id']}).md")
    post = note(rel)
    post["my_rating"] = 5
    (vault() / f"{rel}.md").write_text(frontmatter.dumps(post))
    client.patch(f"/v1/tasks/{t['id']}", json={"tier": 2, "deadline": None})
    after = note(rel)
    assert after["my_rating"] == 5 and after["tier"] == 2 and "deadline" not in after.metadata


def test_bitemporal_facts_supersede_and_render(client, tmp_path):
    seed(tmp_path)
    from tempus import memory
    from tempus.db import SessionLocal

    with SessionLocal() as s:
        skill = memory.entity(s, "Skill", "Sight reading")
        goal = memory.entity(s, "Goal", "piano")
        first = memory.assert_fact(s, skill, "level", "Can read single-line melodies", value={"level": 1},
                                   at=NOW - timedelta(days=10), source_kind="journal")
        assert memory.assert_fact(s, skill, "level", "same", value={"level": 1}, at=NOW, source_kind="journal") is None
        second = memory.assert_fact(s, skill, "level", "Reads both hands slowly", value={"level": 2},
                                    at=NOW, source_kind="journal")
        memory.assert_fact(s, skill, "supports", "Sight reading speeds up learning pieces", obj=goal,
                           at=NOW, source_kind="journal")
        s.commit()
        assert first.valid_to == NOW and first.superseded_by == second.id and second.valid_to is None
    client.post("/v1/vault/project", params={"scope": "full"})
    m = note("Memory/Skill/Sight reading")
    assert m["type"] == "entity" and m["kind"] == "Skill" and m["valid_from"].startswith(str((NOW - timedelta(days=10)).date()))
    assert "*(no longer true)*" in m.content and "[[Goals/piano/piano]]" in m.content
    assert "Memory/Skill/Sight reading" in note("Goals/piano/piano").content  # incoming edge shows on the goal


def test_nightly_turns_recurring_pauses_into_friction_facts(client, tmp_path):
    seed(tmp_path)
    from tempus.db import SessionLocal
    from tempus.models import Goal, PauseLog, Task
    from tempus.services.review import assert_friction_patterns

    with SessionLocal() as s:
        goal = s.query(Goal).filter_by(slug="piano").one()
        task = Task(title="Scales", tier=2, estimate_min=30, remaining_min=30, goal_id=goal.id)
        s.add(task)
        s.flush()
        for d in range(4):
            s.add(PauseLog(task_id=task.id, resume_mode="later", reason="sleepy",
                           paused_at=NOW.replace(hour=14, minute=10) - timedelta(days=d)))
        s.flush()
        assert_friction_patterns(s, NOW)
        s.commit()
    client.post("/v1/vault/project", params={"scope": "full"})
    fr = note("Friction/Sleepy")
    assert fr["peak_window"] == "14:00–16:00"
    assert "**peak window**" in fr.content and "**mostly affects** [[Goals/piano/piano]]" in fr.content


def test_graph_colour_groups_merge_without_clobbering(tmp_path):
    from tempus.obsidian_graph import GROUPS, install

    cfg = tmp_path / ".obsidian" / "graph.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"search": "mine", "scale": 0.7,
                               "colorGroups": [{"query": "path:Books", "color": {"a": 1, "rgb": 1}}]}))
    install(tmp_path)
    install(tmp_path)  # idempotent
    data = json.loads(cfg.read_text())
    assert data["search"] == "mine" and data["scale"] == 0.7
    assert [g["query"] for g in data["colorGroups"]] == [q for q, _ in GROUPS] + ["path:Books"]
