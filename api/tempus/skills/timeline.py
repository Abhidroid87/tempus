"""Timeline: long-term goal slots and the shape of the week (what recurs, what overlaps)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Anchor, ChatSession, Goal
from tempus.skills import Skill


def read(s: Session, cs: ChatSession | None = None) -> str:
    from tempus.services.agent import days_text

    goals = list(s.scalars(select(Goal).where(Goal.status == "active", Goal.kind == "habit")))
    if not goals:
        return "GOALS: none yet."
    lines = ["GOALS (slug: title · recurring slot):"]
    slots = []
    for g in goals:
        a = s.scalar(select(Anchor).where(Anchor.goal_id == g.id, Anchor.active.is_(True)).limit(1))
        if g.per_week:
            from tempus.services.goalsessions import describe

            lines.append(f"- {g.slug}: {g.title} · flexible, {describe(s, g)}")
            continue
        lines.append(f"- {g.slug}: {g.title} · " + (f"fixed slot {days_text(a.days)} {a.start_time:%H:%M}, {a.duration_min} min" if a else "no slot"))
        if a:
            slots.append((g, a))
    for i, (g1, a1) in enumerate(slots):  # two goals in the same slot can't both happen
        for g2, a2 in slots[i + 1:]:
            if set(a1.days) & set(a2.days) and a1.start_time == a2.start_time:
                lines.append(f"  ! {g1.slug} and {g2.slug} share the same slot")
    return "\n".join(lines)


def check(s: Session) -> dict:
    """Morning: top up this week's sessions of flexible goals, re-plan, and report slot overlaps."""
    from tempus.services import goalsessions
    from tempus.services.planner import replan

    created = goalsessions.ensure(s)
    if created:
        replan(s, trigger="manual", reason=f"{len(created)} goal session(s) for this week")
    return {"overlaps": read(s).count("share the same slot"), "sessions_added": len(created)}


SKILL = Skill("timeline", "Timeline", "goal slots and how the week is shaped; overlapping slots",
              "changes or removes goals (flexible weekly sessions or fixed slots), fills free time, starts a plan", read,
              ops=("create_goal", "update_goal", "drop_goal", "fill_free", "start_plan"), check=check)
