"""The proactive coach: Tempus speaking up on its own so your day gets planned, not just reacted to.

  momentum   "You've put 2h into “Portfolio site” this week. Want 45 more minutes at 16:00?" (an open task you
             keep working on that has nothing planned in the next day)
  open day   "You have 3h 20m unplanned today. Want me to fill some of it?" with reasoned ideas (once a day)
  check-in   inside a free gap in your hours: "Nothing's planned right now. What are you doing?" (once a gap)

Each is a nudge with one-tap ideas (accepting puts the idea in that gap), shares the detectors' rate limits,
and never fires during a block. Reasons always say why ("because you're working on …").
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.models import Block, Nudge, SessionLog, Task
from tempus.services.planner import now_local

OPEN_DAY_MIN = 120


def _gaps(s: Session, hours: int = 14) -> list[tuple[datetime, datetime]]:
    from tempus.services.freetime import gaps

    return [(a, b) for a, b in gaps(s, hours) if (b - a).total_seconds() >= 30 * 60]


def _seen(s: Session, kind: str, since: datetime, task_id: int | None = None, gap_start: datetime | None = None) -> bool:
    q = select(Nudge).where(Nudge.kind == kind, Nudge.created_at >= since)
    if task_id is not None:
        q = q.where(Nudge.task_id == task_id)
    if gap_start is not None:
        q = q.where(Nudge.gap_start == gap_start)
    return s.scalar(q.limit(1)) is not None


def momentum(s: Session) -> Nudge | None:
    now = now_local()
    worked = dict(s.execute(select(SessionLog.task_id, func.sum(SessionLog.actual_min))
                            .where(SessionLog.ended_at >= now - timedelta(days=7)).group_by(SessionLog.task_id)).all())
    for tid, m in sorted(worked.items(), key=lambda x: -x[1]):
        t = s.get(Task, tid)
        if t is None or t.status in ("done", "dropped") or t.remaining_min <= 0 or t.fixed or m < 30:
            continue
        soon = s.scalar(select(Block).where(Block.task_id == t.id, Block.status == "planned",
                                            Block.start_at < now + timedelta(days=1)).limit(1))
        if soon is not None or _seen(s, "coach", now - timedelta(days=2), task_id=t.id):
            continue
        gap = next(((a, b) for a, b in _gaps(s, 30) if (b - a).total_seconds() >= 45 * 60), None)
        if gap is None:
            return None
        mins = min(45, t.remaining_min)
        return Nudge(kind="coach", task_id=t.id, gap_start=gap[0], gap_end=gap[1],
                     message=f"You've put {m // 60}h {m % 60:02d}m into “{t.title}” this week. Want {mins} more minutes at {gap[0]:%a %H:%M}?",
                     evidence=f"{m} min worked in 7 days, nothing planned for it in the next day",
                     suggestions=[{"title": t.title, "minutes": mins, "task_id": t.id, "source": "momentum",
                                   "why": "keeps the momentum you built this week"}])
    return None


def open_day(s: Session) -> Nudge | None:
    from tempus.services.freetime import suggestions

    now = now_local()
    if not 7 <= now.hour < 20:
        return None
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if _seen(s, "coach", day0) and s.scalar(select(Nudge).where(Nudge.kind == "coach", Nudge.task_id.is_(None),
                                                                 Nudge.created_at >= day0).limit(1)) is not None:
        return None
    end = (day0 + timedelta(days=1)) - now
    gaps = _gaps(s, int(end.total_seconds() // 3600) + 1)
    free = sum(int((b - a).total_seconds() // 60) for a, b in gaps)
    if free < OPEN_DAY_MIN or not gaps:
        return None
    ideas = suggestions(s, int((gaps[0][1] - gaps[0][0]).total_seconds() // 60))[:3]
    if not ideas:
        return None
    return Nudge(kind="coach", gap_start=gaps[0][0], gap_end=gaps[0][1], suggestions=ideas,
                 message=f"You have {free // 60}h {free % 60:02d}m unplanned today. Want me to fill some of it?",
                 evidence=f"{len(gaps)} free stretch{'es' if len(gaps) > 1 else ''} inside your hours")


def checkin(s: Session) -> Nudge | None:
    from tempus.services.freetime import suggestions

    now = now_local()
    if s.scalar(select(Block).where(Block.status == "active").limit(1)) is not None:
        return None
    gap = next(((a, b) for a, b in _gaps(s, 4) if a <= now + timedelta(minutes=5) and (b - now).total_seconds() >= 25 * 60), None)
    if gap is None or _seen(s, "checkin", now - timedelta(hours=12), gap_start=gap[0]) or _seen(s, "freetime", now - timedelta(hours=12), gap_start=gap[0]):
        return None
    left = int((gap[1] - now).total_seconds() // 60)
    return Nudge(kind="checkin", gap_start=gap[0], gap_end=gap[1], suggestions=suggestions(s, left)[:3],
                 message=f"Nothing's planned until {gap[1]:%H:%M}. What are you doing right now?",
                 evidence=f"{left} free minutes inside your hours")
