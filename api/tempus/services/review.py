"""Nightly review (triggered by n8n): close out the day, read journals, plan tomorrow."""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from collections import Counter

from tempus import graph, llm, memory, vault
from tempus.models import Anchor, Block, Goal, GoalJournal, PauseLog, Task
from tempus.odds import goal_odds
from tempus.services.planner import now_local, replan

log = logging.getLogger(__name__)

SUBTASK_SCHEMA = {
    "type": "object",
    "properties": {
        "subtasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "estimate_min": {"type": "integer"}, "why": {"type": "string"}},
                "required": ["title", "estimate_min", "why"],
            },
        },
        "plateau": {"type": "boolean"},
        "plateau_note": {"type": "string"},
    },
    "required": ["subtasks", "plateau", "plateau_note"],
}

SUBTASK_SYSTEM = """You are a coach reviewing a practice journal for one long-term goal.
Propose at most 2 small, concrete subtasks for tomorrow (15-60 minutes each) that build directly
on what was done and what the person said they want to add next. Use only evidence in the journal.
plateau = true only if the last entries show repetition without visible progress; explain briefly in
plateau_note (empty string otherwise). Reply with JSON only."""


def close_out_past(s: Session, now: datetime) -> dict:
    """Planned blocks that ended without being started: routine anchors count as done
    (silent), goal anchors and tasks as missed. Tasks keep their remaining minutes."""
    past = select(Block.id).where(Block.status == "planned", Block.end_at <= now)
    routine = select(Anchor.id).where(Anchor.kind == "routine")
    r1 = s.execute(update(Block).where(Block.id.in_(past), Block.anchor_id.in_(routine)).values(status="done"))
    r2 = s.execute(update(Block).where(Block.id.in_(past)).values(status="missed"))
    return {"routine_done": r1.rowcount, "missed": r2.rowcount}


def nightly(s: Session, now: datetime | None = None, use_llm: bool = True) -> dict:
    now = now or now_local()
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    report: dict = {"closed": close_out_past(s, now), "ingest": vault.ingest(s), "subtasks": [], "plateaus": []}

    for goal in s.scalars(select(Goal).where(Goal.status == "active")):
        entries = s.scalars(select(GoalJournal).where(GoalJournal.goal_id == goal.id)
                            .order_by(GoalJournal.entry_date.desc()).limit(7)).all()
        goal_entity = memory.entity(s, "Goal", goal.slug)
        if use_llm and entries and entries[0].entry_date == today:
            journal = "\n\n".join(f"{e.entry_date}:\nDid: {e.did_today}\nNext: {e.next_ideas}" for e in reversed(entries))
            try:
                from tempus.services.profile import context as profile_context

                out = llm.complete_json("nightly_subtasks", SUBTASK_SYSTEM,
                                        f"{profile_context(s)}\nGoal: {goal.title}\nWhy: {goal.why}\n\nJournal:\n{journal}",
                                        SUBTASK_SCHEMA)
            except llm.LlmUnavailable as e:
                log.warning("nightly review skipped LLM for %s: %s", goal.slug, e)
                out = {"subtasks": [], "plateau": False, "plateau_note": ""}
            for st in out["subtasks"][:2]:
                t = Task(title=st["title"][:200], tier=3, importance=3, source="ai", goal_id=goal.id,
                         estimate_min=min(60, max(15, int(st["estimate_min"]))),
                         remaining_min=min(60, max(15, int(st["estimate_min"]))), min_block_min=15,
                         why=st["why"][:300] or goal.why,
                         not_before=datetime.combine(tomorrow, time(0, 0), now.tzinfo))
                s.add(t)
                report["subtasks"].append({"goal": goal.slug, "title": t.title})
                from tempus.services.taskchat import log as ai_log

                ai_log(s, "planned", f"Added practice for tomorrow ({goal.title}): {t.title}")
            if out["plateau"]:
                report["plateaus"].append({"goal": goal.slug, "note": out["plateau_note"]})
            memory.assert_fact(
                s, goal_entity, "plateau", out["plateau_note"] if out["plateau"] else "Journal shows visible progress.",
                value={"plateau": bool(out["plateau"])}, at=now, source_kind="journal", source_id=str(entries[0].id))
        s.flush()
        assert_adherence(s, goal, goal_entity, now)
        vault.ensure_journal(goal, tomorrow)

    assert_friction_patterns(s, now)
    from tempus.services import retention

    report["retention"] = retention.run(s)  # compact > 3 months, delete > 6 months (lessons kept)
    from tempus.services import goalsessions

    report["goal_sessions"] = len(goalsessions.ensure(s))  # a new week: this week's flexible-goal sessions
    if use_llm:
        from tempus.services import autosteps, profile

        report["auto_steps"] = autosteps.fill_missing(s, limit=5)
        try:
            report["profile_compacted"] = profile.compact(s)
        except llm.LlmUnavailable:
            report["profile_compacted"] = False
    report["plan"] = replan(s, trigger="nightly", reason="nightly review", now=now).summary()
    report["projected"] = len(graph.project(s, now, scope="full"))
    if use_llm:
        report["embedded"] = embed_missing(s)
    return report


BANDS = ((0.6, "on_track", "on track"), (0.3, "at_risk", "at risk"), (0.0, "off_track", "off track"))


def assert_adherence(s: Session, goal: Goal, goal_entity, now: datetime) -> None:
    """A fact only when the band changes, so the timeline reads like a story, not a log."""
    odds = goal_odds(s, goal, now)
    if odds["n"] < 5:
        return
    key, label = next((k, lbl) for floor, k, lbl in BANDS if odds["p_hit_target"] >= floor)
    memory.assert_fact(
        s, goal_entity, "adherence", f"{goal.title} is {label}: P(hit {goal.target_rate:.0%}) = "
        f"{odds['p_hit_target']:.0%} over {odds['n']} anchors", value={"band": key}, at=now, source_kind="odds")


def assert_friction_patterns(s: Session, now: datetime, window_days: int = 30, min_count: int = 3) -> None:
    """Recurring pause patterns become facts: when they cluster, and which goal they hit most."""
    since = now - timedelta(days=window_days)
    rows = s.execute(select(PauseLog.reason, PauseLog.paused_at, Task.goal_id)
                     .join(Task, Task.id == PauseLog.task_id).where(PauseLog.paused_at >= since)).all()
    by_reason: dict[str, list] = {}
    for reason, at, goal_id in rows:
        by_reason.setdefault(reason, []).append((at.astimezone(now.tzinfo), goal_id))
    goals = {g.id: g for g in s.scalars(select(Goal))}
    for reason in ("sleepy", "lost_focus", "urgent_work", "blocked"):
        friction = memory.entity(s, "Friction", reason)
        items = by_reason.get(reason, [])
        if len(items) < min_count:
            memory.retract(s, friction, "peak_window", now)
            memory.retract(s, friction, "mostly_affects", now)
            continue
        bucket, n = Counter(at.hour // 2 * 2 for at, _ in items).most_common(1)[0]
        window = f"{bucket:02d}:00–{bucket + 2:02d}:00"
        memory.assert_fact(s, friction, "peak_window", f"{n} of {len(items)} pauses fall {window} (last {window_days} days)",
                           value={"window": window}, at=now, source_kind="pause")
        goal_id, gn = Counter(g for _, g in items if g).most_common(1)[0] if any(g for _, g in items) else (None, 0)
        if goal_id in goals and gn * 2 >= len(items):
            memory.assert_fact(s, friction, "mostly_affects", f"{gn} of {len(items)} pauses hit {goals[goal_id].title} tasks",
                               obj=memory.entity(s, "Goal", goals[goal_id].slug), at=now, source_kind="pause")
        else:
            memory.retract(s, friction, "mostly_affects", now)


def embed_missing(s: Session, limit: int = 64) -> int:
    """Batch-embed rows without vectors. Runs at night only, so the embedder is never warm by day."""
    tasks = s.scalars(select(Task).where(Task.embedding.is_(None)).limit(limit)).all()
    journals = s.scalars(select(GoalJournal).where(GoalJournal.embedding.is_(None)).limit(limit)).all()
    rows = [(t, f"{t.title}\n{t.notes}") for t in tasks] + [(j, f"{j.did_today}\n{j.next_ideas}") for j in journals]
    if not rows:
        return 0
    try:
        vectors = llm.embed([text for _, text in rows], purpose="nightly_embed")
    except llm.LlmUnavailable as e:
        log.warning("embedding skipped: %s", e)
        return 0
    for (row, _), vec in zip(rows, vectors):
        row.embedding = vec
    return len(rows)
