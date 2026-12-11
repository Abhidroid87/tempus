"""Why a task didn't happen. Two ways in:

1. You said "Not ready" (the block-start alarm, the reminder, the PC): record_reason() closes the block, notes
   the reason where the insights read pause reasons, and puts it in the task's conversation so the model answers
   there (it may propose a better time, which you Apply or talk about).
2. A planned task passed and nothing was started: ask_missed() makes a "why" nudge (the phone notification has
   one-tap reasons) and asks the same question in the task's conversation, so you can also answer in words.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import Block, Nudge, PauseLog, SessionLog, Task, TaskComment
from tempus.services.planner import now_local

REASONS = {
    "tired": ("Too tired", "sleepy"),
    "busy": ("Something else came up", "urgent_work"),
    "not_now": ("Not important right now", "other"),
    "blocked": ("I'm stuck / blocked", "blocked"),
    "forgot": ("I forgot", "lost_focus"),
    "other": ("Something else", "other"),
}
ASK_AFTER = timedelta(minutes=10)  # a block that ended this long ago with nothing started
LOOK_BACK = timedelta(hours=8)


def label(reason: str) -> str:
    return REASONS.get(reason, REASONS["other"])[0]


def record_reason(s: Session, *, block_id: int | None, task_id: int | None, reason: str, note: str = "",
                  source: str = "pc", at: datetime | None = None, answer: bool = True) -> dict:
    now = at or now_local()
    b = s.get(Block, block_id) if block_id else None
    t = s.get(Task, task_id or (b.task_id if b else None) or 0)
    if t is None:
        raise ValueError("no task for this block")
    if b is not None and b.status in ("planned", "active"):
        b.status = "missed"  # its minutes stay on the task; the replan finds a new slot
    reason = reason if reason in REASONS else "other"
    s.add(PauseLog(task_id=t.id, block_id=b.id if b else None, paused_at=now, minutes_done=0, resume_mode="later",
                   reason=REASONS[reason][1], note=(f"not started: {label(reason)}" + (f" — {note.strip()}" if note.strip() else ""))[:500]))
    for n in s.scalars(select(Nudge).where(Nudge.kind == "why", Nudge.task_id == t.id, Nudge.status == "shown")):
        n.status = "accepted"
    when = f" ({b.start_at:%H:%M}–{b.end_at:%H:%M})" if b else ""
    body = f"Not doing “{t.title}”{when} now: {label(reason)}." + (f" {note.strip()}" if note.strip() else "")
    out: dict = {"task_id": t.id, "reason": reason}
    if answer:
        from tempus.services import taskchat

        try:  # the model reads it with the task's history and answers (maybe a better time to Apply)
            r = taskchat.reply(s, t, body, source=source)
            out.update(reply=r["reply"], proposed=bool(r["change_set"]))
        except llm.LlmUnavailable:
            s.add(TaskComment(task_id=t.id, body=body, source=source, intent="note"))
            out["reply"] = None
    else:
        s.add(TaskComment(task_id=t.id, body=body, source=source, intent="note"))
    s.flush()
    return out


def ask_missed(s: Session, now: datetime | None = None) -> Nudge | None:
    """The most recent task block that passed with nothing started and no answer yet: ask why."""
    now = now or now_local()
    rows = s.scalars(select(Block).where(
        Block.task_id.is_not(None), Block.status.in_(("planned", "missed")),
        Block.end_at <= now - ASK_AFTER, Block.end_at >= now - LOOK_BACK).order_by(Block.end_at.desc()))
    for b in rows:
        t = s.get(Task, b.task_id)
        if t is None or t.status in ("done", "dropped"):
            continue
        if s.scalar(select(SessionLog.id).where(SessionLog.block_id == b.id).limit(1)) or \
                s.scalar(select(PauseLog.id).where(PauseLog.block_id == b.id).limit(1)) or \
                s.scalar(select(Nudge.id).where(Nudge.kind == "why", Nudge.block_id == b.id).limit(1)):
            continue
        question = (f"“{t.title}” was planned for {b.start_at:%H:%M}–{b.end_at:%H:%M} and didn't start. What happened? "
                    "Tell me and I'll plan around it (too tired, something came up, not important now, stuck…).")
        s.add(TaskComment(task_id=t.id, body=question, source="ai", intent="why"))
        return Nudge(kind="why", task_id=t.id, block_id=b.id, message=f"Why didn't “{t.title}” happen?",
                     evidence=f"planned {b.start_at:%H:%M}–{b.end_at:%H:%M}")
    return None
