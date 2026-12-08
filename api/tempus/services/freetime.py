"""Free-time prompts: find unplanned gaps inside your available hours and offer concrete,
profile-aware uses for them, so free time is a choice ("keep it free") rather than drift.

Candidates, in order: the next step you wrote in a goal journal, backlog tasks that fit the gap,
then aspirations from your profile that have no task yet. Nothing is scheduled here; accepting a
suggestion goes through the usual verify -> lock path in the UI.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import windows as tw
from tempus.config import settings
from tempus.models import Block, Goal, GoalJournal, Profile, Task
from tempus.services.planner import now_local

MIN_GAP = 30
DEFAULT_HOURS = [{"days": list(range(7)), "start": "09:00", "end": "21:00"}]


def gaps(s: Session, hours: int = 12) -> list[tuple[datetime, datetime]]:
    now = now_local()
    end = now + timedelta(hours=hours)
    prof = s.get(Profile, 1)
    windows = (prof.summary.get("availability") if prof and prof.summary else None) or DEFAULT_HOURS
    spans = tw.materialize(windows, now.date(), end.date(), settings().zone) or ()
    busy = sorted((b.start_at, b.end_at) for b in s.scalars(select(Block).where(
        Block.status.in_(("planned", "active")), Block.end_at > now, Block.start_at < end)))
    out = []
    for ws, we in spans:
        cur, stop = max(ws, now + timedelta(minutes=5)), min(we, end)
        for bs, be in busy:
            if be <= cur or bs >= stop:
                continue
            if (bs - cur).total_seconds() >= MIN_GAP * 60:
                out.append((cur, bs))
            cur = max(cur, be)
        if (stop - cur).total_seconds() >= MIN_GAP * 60:
            out.append((cur, stop))
    return out


def suggestions(s: Session, minutes: int) -> list[dict]:
    out: list[dict] = []
    week_ago = now_local().date() - timedelta(days=7)
    for g in s.scalars(select(Goal).where(Goal.status == "active", Goal.kind == "habit")):
        j = s.scalar(select(GoalJournal).where(GoalJournal.goal_id == g.id, GoalJournal.entry_date >= week_ago,
                                                GoalJournal.next_ideas != "").order_by(GoalJournal.entry_date.desc()).limit(1))
        if j:
            step = j.next_ideas.strip().splitlines()[0].lstrip("-• ").strip()[:120]
            out.append({"title": f"{g.title}: {step}", "minutes": min(minutes, 45),
                        "why": f"the next step you wrote for “{g.title}”", "source": "journal", "goal_slug": g.slug})
    for t in s.scalars(select(Task).where(Task.status == "pending", Task.remaining_min > 0)
                       .order_by(Task.tier, Task.importance.desc()).limit(3)):
        from tempus.models import Strategy

        plan = s.get(Strategy, t.strategy_id) if t.strategy_id else None
        goal = s.get(Goal, t.goal_id) if t.goal_id else None
        why = (f"the next step of your plan “{plan.title}”" if plan else f"moves “{goal.title}” forward" if goal
               else (t.why or "it's waiting in your backlog with no slot yet"))
        out.append({"title": t.title, "minutes": min(minutes, t.remaining_min), "why": why, "source": "backlog", "task_id": t.id})
    prof = s.get(Profile, 1)
    titles = {t.lower() for t in s.scalars(select(Task.title).where(Task.status.not_in(("done", "dropped"))))}
    for a in (prof.summary.get("aspirations", []) if prof and prof.summary else []):
        if not any(a["title"].lower() in t for t in titles):
            out.append({"title": f"Work on: {a['title']}", "minutes": min(minutes, 60), "source": "profile",
                        "why": f"you said you want to {a['title'][0].lower() + a['title'][1:]}" + (f" ({a['why']})" if a.get("why") else "")})
    return out[:4]


def free_time(s: Session) -> list[dict]:
    return [{"start_at": a.isoformat(), "end_at": b.isoformat(), "minutes": int((b - a).total_seconds() // 60),
             "suggestions": suggestions(s, int((b - a).total_seconds() // 60))} for a, b in gaps(s)]


def accept(s: Session, start, suggestion: dict) -> dict:
    """Use a free gap for one suggestion: an existing task moves there, anything else becomes a Tier 3
    task starting then (never pushes real work). Shared by the PC nudge and the phone."""
    from tempus.models import Goal, Task

    if suggestion.get("task_id") and (t := s.get(Task, int(suggestion["task_id"]))) is not None:
        t.not_before = start
        return {"task_id": t.id, "moved": True}
    goal = s.scalar(select(Goal).where(Goal.slug == suggestion["goal_slug"])) if suggestion.get("goal_slug") else None
    minutes = max(10, int(suggestion.get("minutes", 30)))
    t = Task(title=str(suggestion["title"])[:200], tier=3, importance=3, estimate_min=minutes, remaining_min=minutes,
             min_block_min=min(25, minutes), not_before=start, why=suggestion.get("why", ""), source="ai",
             goal_id=goal.id if goal else None)
    s.add(t)
    s.flush()
    return {"task_id": t.id}
