"""Flexible goals: "3 sessions a week, about 50 minutes" instead of a fixed daily slot.

Long-term goals rarely fit the same time every day, so a flexible goal keeps a weekly count. `ensure()`
tops up this week's sessions as ordinary tasks (source "ai", tied to the goal) spread over the days that
are left, each in one piece and inside your usual hours; the solver then fits them around whatever else
is planned, like any other work. Sessions from a finished week that never happened are closed (not
counted as done). Runs when a flexible goal is created or changed, in the morning timeline check and
in the nightly review.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Goal, Task, TaskComment
from tempus.services.planner import now_local


def _week(now: datetime) -> tuple[datetime, datetime, str]:
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday, monday + timedelta(days=7), f"{monday:%G-W%V}"


def sessions(s: Session, g: Goal, week: str | None = None) -> list[Task]:
    rows = s.scalars(select(Task).where(Task.goal_id == g.id, Task.source == "ai", Task.practice.is_(False)))
    return [t for t in rows if (t.context or {}).get("_goal_session") and (week is None or t.context.get("_week") == week)]


def ensure(s: Session, goal: Goal | None = None) -> list[int]:
    """Create this week's missing sessions for flexible goals; returns the new task ids."""
    now = now_local()
    monday, next_monday, wk = _week(now)
    goals = [goal] if goal is not None else list(s.scalars(select(Goal).where(Goal.status == "active", Goal.per_week.is_not(None))))
    created: list[int] = []
    from tempus.services.agent import usual_hours

    windows = usual_hours(s)  # sessions stay inside your hours (09:00-21:00 if none are set)
    for g in goals:
        if g.status != "active" or not g.per_week:
            continue
        for old in sessions(s, g):  # last week's leftovers: closed, not counted
            if old.context.get("_week") != wk and old.status not in ("done", "dropped"):
                old.status = "dropped"
                s.add(TaskComment(task_id=old.id, body="The week ended before this session happened.", source="ai", intent="note"))
        mine = [t for t in sessions(s, g, wk) if t.status != "dropped"]
        missing = g.per_week - len(mine)
        days_left = max(1, (next_monday.date() - now.date()).days)
        minutes = int(g.session_min or 45)
        for i in range(max(0, missing)):
            day = now.date() + timedelta(days=(i * days_left) // max(1, missing))
            start = max(now, datetime.combine(day, time(0, 0), now.tzinfo))
            n = len(mine) + i + 1
            t = Task(title=f"{g.title}" + (f" (session {n} of {g.per_week})" if g.per_week > 1 else ""), tier=2, importance=3,
                     estimate_min=minutes, remaining_min=minutes, min_block_min=minutes, max_block_min=minutes,
                     goal_id=g.id, area=g.area or "other", why=g.why or "", source="ai", not_before=start,
                     deadline=next_monday - timedelta(hours=2), time_windows=windows,
                     context={"_goal_session": True, "_week": wk})
            s.add(t)
            s.flush()
            created.append(t.id)
    return created


def describe(s: Session, g: Goal) -> str:
    _, _, wk = _week(now_local())
    mine = [t for t in sessions(s, g, wk) if t.status != "dropped"]
    done = sum(t.status == "done" for t in mine)
    return f"{g.per_week} × {g.session_min or 45} min a week, fitted around your schedule ({done} done this week)"
