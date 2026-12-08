"""History that fades but lessons that stay.

  done/dropped > 3 months: compacted. Notes, subtasks, chat and per-task facts go; what's kept is the
                           outcome (title, area, estimate vs actual, sessions, when it finished).
  done/dropped > 6 months: deleted entirely (blocks, sessions, pauses, comments cascade). Before that,
                           the approach is written to `memories`, e.g. "Work: 'Quarterly report' took
                           150 of 120 planned min over 3 sessions of ~50 min" so planning still learns from it.
Runs in the nightly review. Nothing here touches open tasks.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from tempus.models import Memory, SessionLog, Task, TaskComment
from tempus.services.planner import now_local

COMPACT_DAYS = 90
DELETE_DAYS = 180


def _finished_at(t: Task):
    return t.completed_at or t.updated_at


def _outcome(s: Session, t: Task) -> dict:
    n, actual = s.execute(select(func.count(), func.coalesce(func.sum(SessionLog.actual_min), 0))
                          .where(SessionLog.task_id == t.id)).one()
    return {"status": t.status, "estimate_min": t.estimate_min, "actual_min": int(actual), "sessions": int(n),
            "finished": _finished_at(t).date().isoformat() if _finished_at(t) else None}


def lesson(t: Task, o: dict) -> str:
    area = (t.area or "other").title()
    if o["status"] == "dropped":
        return f"{area}: dropped “{t.title}” after {o['actual_min']} min of work."
    per = round(o["actual_min"] / o["sessions"]) if o["sessions"] else 0
    pace = f" over {o['sessions']} session{'s' if o['sessions'] != 1 else ''} of ~{per} min" if o["sessions"] else ""
    return f"{area}: “{t.title}” took {o['actual_min']} of {o['estimate_min']} planned min{pace}."


def run(s: Session) -> dict:
    now = now_local()
    compacted = deleted = 0
    closed = list(s.scalars(select(Task).where(Task.status.in_(("done", "dropped")))))
    for t in closed:
        when = _finished_at(t)
        if when is None:
            continue
        age = now - when
        if age >= timedelta(days=DELETE_DAYS):
            o = (t.context or {}).get("_outcome") or _outcome(s, t)
            s.add(Memory(area=t.area or "other", kind="approach", text=lesson(t, o), source=f"task {t.id}"))
            s.delete(t)
            deleted += 1
        elif age >= timedelta(days=COMPACT_DAYS) and "_outcome" not in (t.context or {}):
            t.context = {"_outcome": _outcome(s, t)}
            t.notes, t.checklist, t.why = "", [], ""
            s.execute(delete(TaskComment).where(TaskComment.task_id == t.id))
            compacted += 1
    s.flush()
    return {"compacted": compacted, "deleted": deleted}


def memories(s: Session, area: str | None = None, limit: int = 12) -> list[str]:
    q = select(Memory).order_by(Memory.id.desc()).limit(limit)
    if area:
        q = q.where(Memory.area == area)
    return [m.text for m in s.scalars(q)]
