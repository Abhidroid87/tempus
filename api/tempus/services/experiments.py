"""At most one small, clearly labelled experiment a day, so Tempus learns what works for you instead
of guessing. Today's only kind: "short_starter": a task that keeps sliding or getting paused gets a
25-minute first block today instead of a long one. Never touches hard deadlines (Tier 1), tasks due
within two days, goal/routine anchors, or anything you locked. The original settings come back the
next day, and the outcome (finished the block / didn't) is kept for the "what works" view."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.models import Experiment, PauseLog, SessionLog, Task, TaskComment
from tempus.services.planner import now_local

STARTER_MIN = 25


def _close_previous(s: Session, today) -> None:
    """Restore yesterday's (or older) experiment and record how it went."""
    for e in s.scalars(select(Experiment).where(Experiment.day < today, Experiment.reverted.is_(False))):
        t = s.get(Task, e.task_id) if e.task_id else None
        if t is not None:
            for k, v in (e.original or {}).items():
                setattr(t, k, v)
            start = now_local().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=(today - e.day).days)
            finished = s.scalar(select(func.count()).select_from(SessionLog).where(
                SessionLog.task_id == t.id, SessionLog.ended_at >= start, SessionLog.ended_at < start + timedelta(days=1))) or 0
            e.outcome = "worked" if finished else "did_not"
        else:
            e.outcome = "unclear"
        e.reverted = True


def run(s: Session) -> Experiment | None:
    """Pick today's experiment (if none yet). Called when the day is planned (morning or nightly)."""
    from tempus.services.taskchat import log

    now = now_local()
    today = now.date()
    _close_previous(s, today)
    existing = s.scalar(select(Experiment).where(Experiment.day == today))
    if existing is not None:
        return existing
    since = now - timedelta(days=14)
    slid = dict(s.execute(select(TaskComment.task_id, func.count()).where(
        TaskComment.intent == "defer", TaskComment.source != "ai", TaskComment.created_at >= since).group_by(TaskComment.task_id)).all())
    paused = dict(s.execute(select(PauseLog.task_id, func.count()).where(PauseLog.paused_at >= since)
                            .group_by(PauseLog.task_id)).all())
    for tid in sorted(set(slid) | set(paused), key=lambda x: -(slid.get(x, 0) + paused.get(x, 0))):
        t = s.get(Task, tid)
        if (t is None or t.status in ("done", "dropped") or t.tier == 1 or t.practice
                or (t.deadline and t.deadline <= now + timedelta(days=2)) or t.max_block_min <= STARTER_MIN):
            continue
        if slid.get(tid, 0) + paused.get(tid, 0) < 2:
            break
        e = Experiment(day=today, task_id=t.id, kind="short_starter",
                       label=f"Experiment: a {STARTER_MIN}-minute starter block for “{t.title}” today (it keeps sliding). "
                             "Tell me how it goes; it's back to normal tomorrow.",
                       original={"max_block_min": t.max_block_min, "min_block_min": t.min_block_min})
        # lower the minimum too, so the work splits into short blocks instead of rounding back up
        t.max_block_min, t.min_block_min = STARTER_MIN, min(t.min_block_min, 15)
        s.add(e)
        log(s, "planned", e.label, t.id)
        s.flush()
        return e
    return None


def today(s: Session) -> dict | None:
    e = s.scalar(select(Experiment).where(Experiment.day == now_local().date()))
    return {"id": e.id, "task_id": e.task_id, "kind": e.kind, "label": e.label} if e else None


def history(s: Session, limit: int = 30) -> list[dict]:
    return [{"day": e.day.isoformat(), "kind": e.kind, "label": e.label, "outcome": e.outcome}
            for e in s.scalars(select(Experiment).order_by(Experiment.day.desc()).limit(limit))]
