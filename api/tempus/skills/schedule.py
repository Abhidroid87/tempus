"""Schedule: everything that's planned, the free time around it, and how today is going against the plan."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Anchor, Block, ChatSession, Task
from tempus.services.planner import now_local
from tempus.skills import Skill


def read(s: Session, cs: ChatSession) -> str:
    from tempus.services.agent import block_title, next_block
    from tempus.services.freetime import gaps

    now = now_local()
    end = (now + timedelta(days=2)).replace(hour=23, minute=59)
    blocks = list(s.scalars(select(Block).where(Block.status.in_(("planned", "active")), Block.end_at > now,
                                                Block.start_at < end).order_by(Block.start_at)))
    lines = ["SCHEDULE (planned, next 2 days):"]
    lines += [f"- {b.start_at:%a %d %H:%M}-{b.end_at:%H:%M} {block_title(s, b)}" + (" (running now)" if b.status == "active" else "")
              for b in blocks[:40]] or ["- nothing planned"]
    from tempus.services.agent import days_text

    busy = list(s.scalars(select(Anchor).where(Anchor.kind == "routine", Anchor.active.is_(True)).order_by(Anchor.start_time)))
    lines.append("BUSY (they're not available then; never plan anything there):")
    lines += [f"- {days_text(a.days)} {a.start_time:%H:%M}-{(datetime.combine(now.date(), a.start_time) + timedelta(minutes=a.duration_min)):%H:%M} {a.title}"
              for a in busy] or ["- nothing set (ask when they mention times they're away)"]
    free = gaps(s, int((end - now).total_seconds() // 3600))
    lines.append("FREE (inside their usual hours): " + (", ".join(f"{a:%a %H:%M}-{b:%H:%M}" for a, b in free[:12]) or "none"))
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = list(s.scalars(select(Block).where(Block.task_id.is_not(None), Block.start_at >= day0, Block.start_at < now,
                                               Block.status.in_(("done", "missed", "planned", "paused", "active")))))
    if today:
        done = sum(b.status == "done" for b in today)
        lines.append(f"TODAY SO FAR vs PLAN: {done} of {len(today)} blocks that should have happened are done"
                     + (f"; missed: {', '.join(block_title(s, b) for b in today if b.status in ('missed', 'planned'))[:200]}"
                        if done < len(today) else "."))
    tasks = list(s.scalars(select(Task).where(Task.status.not_in(("done", "dropped")), Task.practice.is_(False))
                           .order_by(Task.importance.desc(), Task.id.desc()).limit(25)))
    lines.append("OPEN TASKS (id: title · minutes left · next block):")
    for t in tasks:
        nb = next_block(s, t.id, now)
        lines.append(f"- #{t.id}: {t.title} · {t.remaining_min} min · " + (f"{nb.start_at:%a %d %H:%M}" if nb else "not scheduled")
                     + (" · fixed" if t.fixed else "") + (f" · due {t.deadline:%a %d}" if t.deadline else ""))
    if not tasks:
        lines.append("- none")
    return "\n".join(lines)


SKILL = Skill("schedule", "Schedule", "all planned blocks, your busy times, free slots, today vs the plan, open tasks",
              "adds, moves, changes, removes and postpones tasks; adds steps; keeps busy times free", read,
              ops=("create_task", "update_task", "move_task", "add_steps", "drop_task", "defer_task", "block_time", "unblock_time"))
