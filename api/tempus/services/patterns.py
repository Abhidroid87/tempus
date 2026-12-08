"""Your track record, read back before you change something.

Before a drop, postpone or pause, Tempus looks at what already happened: how often this task
slipped, why you paused it, how many of its blocks passed unstarted, how much you've cancelled
lately and for what reasons, and whether one goal keeps getting changed. Facts are counted
deterministically; the local model only turns them into one sentence of advice (optional).
It then offers better alternatives than giving up: a small first step, your sharp hours, or
keeping the task as optional.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus import llm
from tempus import windows as tw
from tempus.models import Block, Goal, PauseLog, Profile, Task, TaskComment, TaskDependency
from tempus.services.planner import now_local

REASON_RE = re.compile(r"^(?:Dropped|Postponed to [^:]+): (.+?)(?:\. |$)")
REASON_LABEL = {"sleepy": "sleepy", "lost_focus": "lost focus", "urgent_work": "urgent work", "blocked": "blocked"}


def _reason(body: str) -> str | None:
    m = REASON_RE.match(body)
    return m.group(1).strip() if m else None


def task_record(s: Session, t: Task) -> dict:
    changes = list(s.scalars(select(TaskComment).where(TaskComment.task_id == t.id, TaskComment.intent.in_(("defer", "drop")))))
    pauses = list(s.scalars(select(PauseLog).where(PauseLog.task_id == t.id)))
    missed = s.scalar(select(func.count()).select_from(Block).where(Block.task_id == t.id, Block.status == "missed")) or 0
    return {
        "defers": sum(1 for c in changes if c.intent == "defer"),
        "last_defer_reason": next((_reason(c.body) for c in sorted(changes, key=lambda c: c.created_at, reverse=True)
                                   if c.intent == "defer"), None),
        "pauses": len(pauses), "pause_reasons": Counter(REASON_LABEL.get(p.reason, p.reason) for p in pauses),
        "missed_blocks": missed, "age_days": (now_local() - t.created_at).days if t.created_at else 0,
    }


def recent_record(s: Session, days: int = 14) -> dict:
    since = now_local() - timedelta(days=days)
    changes = list(s.scalars(select(TaskComment).where(TaskComment.intent.in_(("defer", "drop")), TaskComment.created_at >= since)))
    pauses = list(s.scalars(select(PauseLog).where(PauseLog.paused_at >= since, ~PauseLog.note.like("auto-preempted%"))))
    reasons = Counter(r for c in changes if (r := _reason(c.body))) + Counter(REASON_LABEL.get(p.reason, p.reason) for p in pauses)
    return {"days": days, "drops": sum(1 for c in changes if c.intent == "drop"),
            "defers": sum(1 for c in changes if c.intent == "defer"), "pauses": len(pauses), "reasons": reasons}


def goal_churn(s: Session, goal_id: int | None, days: int = 30) -> int:
    if not goal_id:
        return 0
    since = now_local() - timedelta(days=days)
    return s.scalar(select(func.count()).select_from(TaskComment).join(Task, Task.id == TaskComment.task_id).where(
        Task.goal_id == goal_id, TaskComment.intent.in_(("defer", "drop")), TaskComment.created_at >= since)) or 0


def check(s: Session, t: Task, action: str, coach: bool = True) -> dict:
    """Insights + alternatives for dropping / deferring / pausing task `t`."""
    rec, recent = task_record(s, t), recent_record(s)
    prof = s.get(Profile, 1)
    summary = (prof.summary or {}) if prof else {}
    insights: list[str] = []
    pattern = False
    if rec["defers"]:
        last = f" (last time: {rec['last_defer_reason'].lower()})" if rec["last_defer_reason"] else ""
        insights.append(f"You've already postponed this {rec['defers']}×{last}.")
        if rec["defers"] >= 2:
            pattern = True
            insights.append("Tasks that keep slipping are usually too big, too vague, or in the wrong hours.")
    if rec["pauses"]:
        top, n = rec["pause_reasons"].most_common(1)[0]
        insights.append(f"You've paused it {rec['pauses']}×, mostly “{top}” ({n}).")
        pattern = pattern or rec["pauses"] >= 3
    if rec["missed_blocks"] >= 2:
        insights.append(f"{rec['missed_blocks']} of its planned blocks passed without you starting.")
        pattern = True
    churn = recent["drops"] + recent["defers"]
    if churn >= 5:
        insights.append(f"In the last {recent['days']} days you cancelled {recent['drops']} and postponed {recent['defers']} things: "
                        "the plan may be fuller than your real capacity.")
        pattern = True
    if recent["reasons"]:
        reason, n = recent["reasons"].most_common(1)[0]
        if n >= 3:
            low = summary.get("low_hours")
            insights.append(f"“{reason}” is your most common reason lately ({n}×)" +
                            (f"; your profile says you run low {low}." if low and re.search("tired|sleepy|energy", reason, re.I) else "."))
    goal_n = goal_churn(s, t.goal_id)
    if goal_n >= 3:
        g = s.get(Goal, t.goal_id)
        insights.append(f"That's {goal_n} changes to “{g.title}” tasks this month. Is the goal itself still right, or the way it's planned?")
        pattern = True

    alternatives = []
    if t.remaining_min >= 40:
        alternatives.append({"key": "split", "label": f"Start smaller: a {min(25, t.remaining_min)}-min first step",
                             "detail": "A first step goes in today's plan; the rest follows it."})
    peak = summary.get("peak_hours")
    if peak and t.cognitive_demand != "fresh_mind":
        alternatives.append({"key": "peak", "label": f"Do it in your sharp hours ({peak})",
                             "detail": "Marks it as fresh-mind work so it lands where you have energy."})
    if t.tier == 2:
        alternatives.append({"key": "lighter", "label": "Keep it, but as optional (Tier 3)",
                             "detail": "It only fills free time and never pushes other work."})

    advice = None
    if coach and pattern and insights:
        from tempus.services.profile import context as profile_context

        try:
            advice = llm.complete_json("change_coach", COACH_SYSTEM,
                                       f"{profile_context(s)}\nThey want to {action} the task “{t.title}”.\nFacts:\n- " + "\n- ".join(insights) +
                                       "\nOptions they could take instead: " + ("; ".join(a["label"] for a in alternatives) or "none"),
                                       COACH_SCHEMA).get("advice")
        except llm.LlmUnavailable:
            advice = None
    return {"task_id": t.id, "pattern": pattern, "insights": insights, "alternatives": alternatives, "advice": advice}


COACH_SCHEMA = {"type": "object", "properties": {"advice": {"type": "string"}}, "required": ["advice"]}
COACH_SYSTEM = """You are a calm, honest coach. In at most two short sentences, using ONLY the facts given, help the person
decide whether to go ahead or try one of the listed options instead. No guilt, no pep talk, no new facts. JSON only."""


def apply_alternative(s: Session, t: Task, key: str) -> str:
    """Make the task easier to actually do instead of dropping/deferring it."""
    if key == "split":
        step = Task(title=f"First step: {t.title}"[:200], tier=2, importance=t.importance, estimate_min=min(25, t.remaining_min),
                    remaining_min=min(25, t.remaining_min), min_block_min=min(25, t.remaining_min), max_block_min=30,
                    cognitive_demand=t.cognitive_demand, goal_id=t.goal_id, why=t.why or "Getting started is the hard part.",
                    time_windows=t.time_windows, notes="Just begin: define the next concrete action, then do 25 minutes.")
        s.add(step)
        s.flush()
        s.add(TaskDependency(task_id=t.id, depends_on_id=step.id))
        t.remaining_min = max(5, t.remaining_min - step.remaining_min)
        t.not_before = None
        return f"Added “{step.title}” ({step.estimate_min} min); the rest of the task follows it."
    if key == "peak":
        prof = s.get(Profile, 1)
        peak = ((prof.summary or {}).get("peak_hours") if prof else None) or ""
        t.cognitive_demand = "fresh_mind"
        try:
            t.time_windows = tw.parse(f"daily {peak}") if re.match(r"^\s*\d{1,2}(:\d{2})?\s*-\s*\d{1,2}(:\d{2})?\s*$", peak) else t.time_windows
        except tw.WindowError:
            pass
        t.not_before = None
        return f"Moved “{t.title}” to your sharp hours ({peak})."
    if key == "lighter":
        t.tier, t.importance = 3, max(1, t.importance - 1)
        return f"Kept “{t.title}” as optional: it only fills free time now."
    raise ValueError(f"unknown alternative {key}")
