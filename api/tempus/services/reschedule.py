"""Moving a task, negotiated instead of silent:

1. `slots()`  real free slots that fit the task (your usual hours, nothing else planned there).
2. `check()`  for a time you pick: what's already there and why it matters ("High priority, due
              tomorrow"), what can't move (fixed meetings, routines), and which goal sessions could be
              skipped once (a practice session can give way to an important task; it doesn't count as missed).
3. `move()`   only after you confirm: the task is pinned at that time, overlapping goal sessions you agreed
              to skip are marked skipped, displaced tasks domino forward, and you get where each one went.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Anchor, Block, Goal, Task
from tempus.services.planner import now_local, replan

PRIORITY = {5: "must happen", 4: "high priority", 3: "normal priority", 2: "low priority", 1: "low priority"}


def _length(t: Task) -> int:
    return max(15, min(t.remaining_min or t.estimate_min, t.max_block_min or 90))


def slots(s: Session, t: Task, days: int = 3, limit: int = 4) -> list[dict]:
    """Free slots (inside your usual hours) long enough for the task's next block, soonest first."""
    from tempus.services.freetime import gaps

    need = _length(t)
    out = []
    for a, b in gaps(s, hours=24 * days):
        if (b - a).total_seconds() / 60 >= need:
            out.append({"start_at": a.isoformat(), "end_at": (a + timedelta(minutes=need)).isoformat(),
                        "label": f"{a:%a %H:%M}–{a + timedelta(minutes=need):%H:%M}"})
        if len(out) >= limit:
            break
    return out


def _describe(s: Session, b: Block, now: datetime) -> dict:
    if b.task_id:
        o = s.get(Task, b.task_id)
        bits = [PRIORITY.get(o.importance, "normal priority")]
        if o.fixed:
            bits.append("a fixed-time meeting")
        if o.deadline:
            days = (o.deadline.date() - now.date()).days
            bits.append("due today" if days <= 0 else "due tomorrow" if days == 1 else f"due {o.deadline:%a %d %b}")
        movable = not o.fixed and o.tier != 1
        return {"block_id": b.id, "kind": "task", "task_id": o.id, "title": o.title, "start_at": b.start_at.isoformat(),
                "end_at": b.end_at.isoformat(), "why": ", ".join(bits), "movable": movable,
                "important": o.importance >= 4 or o.fixed or o.tier == 1 or (o.deadline is not None and o.deadline <= now + timedelta(days=2))}
    a = s.get(Anchor, b.anchor_id)
    g = s.get(Goal, a.goal_id) if a and a.goal_id else None
    if a and a.kind == "goal":
        return {"block_id": b.id, "kind": "goal", "goal": g.slug if g else None, "title": a.title, "start_at": b.start_at.isoformat(),
                "end_at": b.end_at.isoformat(), "why": "a long-term goal session (can be skipped once)", "movable": True, "important": False}
    return {"block_id": b.id, "kind": "routine", "title": a.title if a else "routine", "start_at": b.start_at.isoformat(),
            "end_at": b.end_at.isoformat(), "why": "a routine", "movable": False, "important": False}


def check(s: Session, t: Task, start: datetime, minutes: int | None = None) -> dict:
    """What's in the way at that time, in words, before anything changes."""
    now = now_local()
    end = start + timedelta(minutes=minutes or _length(t))
    clash = [_describe(s, b, now) for b in s.scalars(select(Block).where(
        Block.status.in_(("planned", "active")), Block.start_at < end, Block.end_at > start,
        (Block.task_id != t.id) | Block.task_id.is_(None)).order_by(Block.start_at))]
    tasks = [c for c in clash if c["kind"] == "task"]
    blocked = [c for c in clash if not c["movable"] and c["kind"] == "task"]
    lines = []
    for c in tasks:
        lines.append(f"“{c['title']}” is planned then ({c['why']})." + (" It can't move." if not c["movable"] else " It would move later."))
    for c in clash:
        if c["kind"] == "goal":
            lines.append(f"Your “{c['title']}” session is then; it can be skipped once (won't count as missed).")
        elif c["kind"] == "routine":
            lines.append(f"It overlaps your {c['title'].lower()} routine.")
    return {"start_at": start.isoformat(), "end_at": end.isoformat(), "free": not clash, "conflicts": clash,
            "needs_confirm": any(c["important"] or not c["movable"] for c in clash) or bool(tasks),
            "can_move": not blocked, "message": " ".join(lines) or "That time is free.",
            "alternatives": [] if not clash else slots(s, t)}


def move(s: Session, t: Task, start: datetime, skip_goals: bool = True) -> dict:
    """Pin the task at `start` (you confirmed), skip overlapping goal sessions, let the rest domino."""
    from tempus.services.taskchat import log

    info = check(s, t, start)
    if not info["can_move"]:
        raise ValueError("something there can't move: " + info["message"])
    if skip_goals:
        for c in info["conflicts"]:
            if c["kind"] == "goal":
                s.get(Block, c["block_id"]).status = "preempted"
    t.not_before, t.fixed = start, True
    s.flush()
    out = replan(s, trigger="manual", reason=f"moved {t.title} to {start:%a %H:%M}")
    moved = [m for m in out.moved if m.get("task_id") != t.id]
    text = f"Moved “{t.title}” to {start:%a %H:%M}."
    if moved:
        text += " To make room: " + "; ".join(f"“{m['title']}” now {datetime.fromisoformat(m['to']):%a %H:%M}" for m in moved[:4]) + "."
    unplaced = [b["title"] for b in out.bumped if b.get("task_id") != t.id]
    if unplaced:
        text += " No room left this week for " + ", ".join(f"“{x}”" for x in unplaced) + "; open it to choose."
    skipped = [c["title"] for c in info["conflicts"] if c["kind"] == "goal"] if skip_goals else []
    if skipped:
        text += f" Skipped today's {', '.join(skipped)} (not counted as missed)."
    log(s, "changed", text + " (you confirmed)", t.id)
    return {"summary": text, "moved": moved, "skipped": skipped, "conflict": out.conflict}
