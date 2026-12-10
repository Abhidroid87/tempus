"""Context: what this chat is about, so the assistant talks about the right thing."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import ChatSession, Goal, Task, TaskComment
from tempus.services.planner import now_local
from tempus.skills import Skill


def read(s: Session, cs: ChatSession) -> str:
    from tempus.services.agent import next_block

    if cs.focus_kind == "task" and (t := s.get(Task, cs.focus_id or 0)):
        nb = next_block(s, t.id, now_local())
        lines = [f"THIS CHAT IS ABOUT task #{t.id} “{t.title}”: {t.remaining_min} of {t.estimate_min} min left, "
                 f"priority {t.importance}/5, {'fixed time' if t.fixed else 'flexible'}"
                 + (f", due {t.deadline:%a %d %b %H:%M}" if t.deadline else "") + f", status {t.status}, "
                 + (f"next block {nb.start_at:%a %d %H:%M}-{nb.end_at:%H:%M}." if nb else "not scheduled.")]
        if t.why:
            lines.append(f"Why: {t.why}")
        if t.checklist:
            lines.append("Steps: " + "; ".join(("[x] " if c.get("done") else "[ ] ") + c.get("title", "")
                                               + (f" (their notes: {c['notes'][:160]})" if (c.get("notes") or "").strip() else "")
                                               for c in t.checklist))
        if known := "; ".join(f"{k}: {v}" for k, v in (t.context or {}).items() if not k.startswith("_")):
            lines.append(f"Known: {known}")
        if t.notes:
            lines.append(f"Notes: {t.notes[:400]}")
        notes = list(s.scalars(select(TaskComment).where(TaskComment.task_id == t.id).order_by(TaskComment.id.desc()).limit(4)))
        if notes:
            lines.append("Recent comments: " + " | ".join(c.body[:120] for c in reversed(notes)))
        return "\n".join(lines)
    if cs.focus_kind == "goal" and (g := s.get(Goal, cs.focus_id or 0)):
        return f"THIS CHAT IS ABOUT goal {g.slug} “{g.title}” (why: {g.why or '-'})."
    return {"day": "THIS CHAT IS ABOUT planning their day.", "new_task": "THIS CHAT IS ABOUT adding new work."}.get(
        cs.focus_kind, "THIS CHAT IS ABOUT: nothing specific yet (work out what they mean from the lists below).")


SKILL = Skill("context", "Context", "what this chat is about; the task's details, steps and notes",
              "focuses the chat; asks “are you talking about…?” when unsure", read)
