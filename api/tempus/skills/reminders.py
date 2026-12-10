"""Reminders: which upcoming blocks will remind you (and ring), and which won't.

Policy (cognitive load): a reminder should arrive when switching is cheap, not mid-focus.
  fixed / with other people   10 min before, rings as an alarm if you asked
  deep work (40+ min)          5 min before ("finish what you're on")
  short or flexible items      at the start only (the block-start alarm on the phone)
The background check gives fixed and important blocks in the next day a reminder if they have none."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Block, ChatSession, Task
from tempus.services.planner import now_local
from tempus.skills import Skill


def default_lead(t: Task) -> int | None:
    if t.fixed or t.importance >= 4:
        return 10
    if t.estimate_min >= 40:
        return 5
    return None


def read(s: Session, cs: ChatSession) -> str:
    now = now_local()
    rows = []
    for b in s.scalars(select(Block).where(Block.task_id.is_not(None), Block.status == "planned", Block.start_at > now,
                                           Block.start_at < now + timedelta(days=1)).order_by(Block.start_at).limit(12)):
        t = s.get(Task, b.task_id)
        rows.append(f"- {b.start_at:%a %H:%M} #{t.id} {t.title}: " + (f"reminder {t.remind_min} min before" if t.remind_min else "no reminder")
                    + (", rings as alarm" if t.alarm else ""))
    return "REMINDERS (next 24h):\n" + ("\n".join(rows) if rows else "- nothing coming up")


def check(s: Session) -> dict:
    """Give fixed and important blocks in the next day a sensible reminder if they have none."""
    from tempus.services.taskchat import log

    now = now_local()
    set_for = []
    for b in s.scalars(select(Block).where(Block.task_id.is_not(None), Block.status == "planned", Block.start_at > now,
                                           Block.start_at < now + timedelta(days=1))):
        t = s.get(Task, b.task_id)
        lead = default_lead(t)
        if t.remind_min is None and lead and (t.fixed or t.importance >= 4):
            t.remind_min = lead
            set_for.append(t.title)
            log(s, "changed", f"Set a {lead}-minute reminder for “{t.title}” ({b.start_at:%a %H:%M})", t.id)
    s.flush()
    return {"reminders_set": set_for}


SKILL = Skill("reminders", "Reminders", "which upcoming blocks remind you or ring, and which don't",
              "sets a reminder or alarm on a task; gives important blocks one on its own", read,
              ops=("set_reminder",), check=check)
