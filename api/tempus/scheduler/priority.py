"""Preemption rules: Earliest-Deadline-First inside a tier, priority cascade across tiers.

Deciding *whether* the running block is interrupted is a policy question, so it
lives here as a pure function. Deciding *where everything else goes* afterwards
is the solver's job (model.py), which produces the domino shift.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Candidate:
    task_id: int
    tier: int
    remaining_min: int
    importance: int = 3
    deadline: datetime | None = None
    dependencies_done: bool = True


@dataclass(frozen=True)
class Running:
    ends_at: datetime
    task_id: int | None = None  # None -> an anchor
    tier: int = 2
    importance: int = 3
    deadline: datetime | None = None
    fresh_mind: bool = False


@dataclass(frozen=True)
class Decision:
    preempt: bool
    reason: str


# A higher tier only interrupts when waiting would leave it less slack than this.
URGENT_SLACK = timedelta(hours=4)
# Deep-focus (fresh-mind) work is protected harder: flow is expensive to rebuild.
URGENT_SLACK_DEEP = timedelta(hours=1)


def slack(c: Candidate, now: datetime) -> timedelta | None:
    if c.deadline is None:
        return None
    return c.deadline - now - timedelta(minutes=c.remaining_min)


def priority_key(c: Candidate, now: datetime) -> tuple:
    """Sort key: lower tier first, then least slack (EDF), then importance."""
    s = slack(c, now)
    return (c.tier, s if s is not None else timedelta.max, -c.importance)


def should_preempt(new: Candidate, running: Running | None, now: datetime) -> Decision:
    if running is None or running.ends_at <= now:
        return Decision(False, "nothing running; the new task is placed by the solver")
    if running.task_id is None:
        return Decision(False, "anchors are never preempted")
    if not new.dependencies_done:
        return Decision(False, "new task is blocked by unfinished dependencies")

    s = slack(new, now)
    wait = running.ends_at - now
    threshold = URGENT_SLACK_DEEP if running.fresh_mind else URGENT_SLACK

    if new.tier < running.tier:
        if s is None or s - wait <= threshold:
            return Decision(True, f"Tier {new.tier} outranks running Tier {running.tier} and is urgent")
        return Decision(False, f"Tier {new.tier} outranks the running block but has slack; queued right after it")

    if new.tier == running.tier and s is not None:
        earlier = running.deadline is None or new.deadline < running.deadline
        if earlier and s < wait:
            return Decision(True, "same tier, earlier deadline, and waiting would miss it (EDF)")
    return Decision(False, "running block keeps the slot; downstream blocks shift instead")
