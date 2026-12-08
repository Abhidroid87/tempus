"""A conversation inside one task, from the PC task page or the phone. The model answers you in
context (the task, its subtasks, what it already learned, your profile, your track record), asks
for ONE missing piece of context at a time, and acts on clear requests (postpone, drop, done, more
urgent, new subtasks). What it learns is kept on the task (`tasks.context`) and every change it
makes is logged to `ai_activity`, so you see what it did without reading the whole thread.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.config import settings
from tempus.models import AiActivity, Goal, PauseLog, Task, TaskComment
from tempus.services.planner import now_local
from tempus.services.profile import context as profile_context

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "intent": {"type": "string", "enum": ["note", "defer", "drop", "raise_priority", "done", "refine"]},
        "defer_until": {"type": "string"},
        "learned": {"type": "array", "items": {"type": "object", "properties": {
            "key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}},
        "add_subtasks": {"type": "array", "items": {"type": "string"}},
        "options": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "detail": {"type": "string"},
            "kind": {"type": "string", "enum": ["break_then_resume", "finish_by", "split", "lighter", "peak", "defer"]},
            "minutes": {"type": "integer"}, "until": {"type": "string"},
            "pause_reason": {"type": "string", "enum": ["sleepy", "urgent_work", "blocked", "lost_focus"]}},
            "required": ["label", "detail", "kind", "minutes", "until", "pause_reason"]}},
    },
    "required": ["reply", "intent", "defer_until", "learned", "add_subtasks", "options"],
}

SYSTEM = """You are Tempus, a calm planning coach, talking with someone about ONE of their tasks.
Goals, in order:
1. Respond to what they said, briefly and concretely (2-4 sentences).
2. If the task lacks context needed to plan it well, ask exactly ONE question for the most important
   missing piece. Context worth having: what "done" looks like, what they need (resources, people,
   tools), what blocks them, their current skill/level, how it connects to what they care about.
   Never re-ask something in "Known about this task".
3. Suggest a better approach when their track record or words show a problem (too big -> split;
   always tired -> earlier slot; stuck -> smallest next step).
Fields:
- intent: what they ask for. "defer" (later; defer_until YYYY-MM-DD, "later" = tomorrow), "drop",
  "raise_priority", "done" (finished), "refine" (you add subtasks or learn context), else "note".
  Never invent intent; when unsure use "note".
- learned: facts they told you about the task, as short key/value pairs (e.g. done_when, needs,
  blocker, level, deadline_reason). Empty if nothing new.
- add_subtasks: concrete next steps ONLY if they asked to break it down or agreed to your suggestion.
- options: when they're stuck, tired or doubt they can finish: FIRST ask what the trouble is (time,
  energy, unclear next step, too big, blocked) with options=[]. Once you know, offer 2-3 concrete
  options using "Today" below (time left, energy, what's done), each with a plain label and the
  outcome in detail, e.g. {"kind":"break_then_resume","minutes":15,"label":"15 min walk, then finish
  by 19:00","detail":"you have 40 min left; your energy dips now but recovers after a break"}.
  Kinds: break_then_resume (minutes of break, then continue), finish_by (until = HH:MM today),
  split (a first small step now), lighter (smaller first block), peak (move to your best hours),
  defer (until = YYYY-MM-DD). pause_reason: why they stop (sleepy, lost_focus, blocked, urgent_work).
  Otherwise options=[].
JSON only."""

HISTORY = 12


def _thread(s: Session, t: Task) -> list[TaskComment]:
    rows = list(s.scalars(select(TaskComment).where(TaskComment.task_id == t.id)
                          .order_by(TaskComment.created_at.desc(), TaskComment.id.desc()).limit(HISTORY)))
    return rows[::-1]


def _prompt(s: Session, t: Task, body: str) -> str:
    now = now_local()
    goal = s.get(Goal, t.goal_id) if t.goal_id else None
    pauses = s.scalar(select(func.count()).select_from(PauseLog).where(PauseLog.task_id == t.id)) or 0
    who = {"pc": "Them", "mobile": "Them", "ai": "You"}
    lines = [
        f"Now: {now:%A %Y-%m-%d %H:%M}",
        profile_context(s) or "",
        f"Task: {t.title} (tier {t.tier}, {t.status}, {t.remaining_min} of {t.estimate_min} min left"
        + (f", due {t.deadline:%a %d %b}" if t.deadline else "") + ")",
        f"Why: {t.why or '(not given)'}",
        f"Goal: {goal.title}" if goal else "",
        f"Notes: {t.notes[:600]}" if t.notes else "",
        "Subtasks: " + "; ".join(f"[{'x' if c.get('done') else ' '}] {c.get('title')}" for c in t.checklist or []) if t.checklist else "",
        "Known about this task: " + ("; ".join(f"{k}: {v}" for k, v in (t.context or {}).items()) or "nothing yet"),
        f"Track record: paused {pauses}x" if pauses else "",
        _today(s, now),
        "Conversation so far:",
        *[f"{who.get(c.source, 'Them')}: {c.body}" for c in _thread(s, t)],
        f"Them: {body}",
    ]
    return "\n".join(x for x in lines if x)


def _today(s: Session, now: datetime) -> str:
    """Cognitive context for options: what's done, what's left, energy now, recent pauses."""
    from tempus.models import Block, Profile, SessionLog

    start = datetime.combine(now.date(), time(0, 0), now.tzinfo)
    end = start + timedelta(days=1)
    done = sum(x.actual_min for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= start)))
    left = list(s.scalars(select(Block).where(Block.status == "planned", Block.start_at >= now, Block.start_at < end)))
    paused = s.scalar(select(func.count()).select_from(PauseLog).where(PauseLog.paused_at >= start)) or 0
    sm = (p.summary or {}) if (p := s.get(Profile, 1)) else {}
    return (f"Today: {done} min of focused work done, {len(left)} blocks left before midnight "
            f"({sum(int((b.end_at - b.start_at).total_seconds() // 60) for b in left)} min), {paused} pauses so far. "
            f"Sharpest hours: {sm.get('peak_hours') or '?'}; low-energy hours: {sm.get('low_hours') or '?'}.")


def log(s: Session, kind: str, summary: str, task_id: int | None = None) -> None:
    s.add(AiActivity(kind=kind, summary=summary[:400], task_id=task_id))


def reply(s: Session, t: Task, body: str, source: str = "pc") -> dict:
    """Store your message, get the model's answer, apply what it understood. Raises LlmUnavailable
    before anything is stored, so the phone's op can simply be retried later."""
    now = now_local()
    out = llm.complete_json("task_chat", SYSTEM, _prompt(s, t, body), SCHEMA, temperature=0.3)
    intent = out.get("intent") or "note"
    s.add(TaskComment(task_id=t.id, body=body.strip(), source=source, intent=intent))
    s.flush()
    changes: list[str] = []
    if intent == "defer":
        try:
            day = date.fromisoformat(out.get("defer_until") or "")
        except ValueError:
            day = now.date() + timedelta(days=1)
        t.not_before = datetime.combine(max(day, now.date() + timedelta(days=1)), time(0, 0), settings().zone)
        changes.append(f"moved “{t.title}” to {t.not_before:%a %d %b}")
    elif intent == "drop":
        t.status = "dropped"
        changes.append(f"dropped “{t.title}”")
    elif intent == "raise_priority":
        t.importance = min(5, t.importance + 1)
        changes.append(f"raised the priority of “{t.title}”")
    elif intent == "done":
        t.remaining_min, t.status, t.completed_at = 0, "done", now
        changes.append(f"marked “{t.title}” done")
    learned = {str(x["key"]).strip()[:40]: str(x["value"]).strip()[:300]
               for x in out.get("learned") or [] if x.get("key") and x.get("value")}
    if learned:
        t.context = {**(t.context or {}), **learned}
        log(s, "learned", f"Learned about “{t.title}”: " + "; ".join(f"{k} = {v}" for k, v in learned.items()), t.id)
    steps = [x.strip()[:120] for x in out.get("add_subtasks") or [] if x and x.strip()][:8]
    if steps:
        have = {c.get("title") for c in t.checklist or []}
        t.checklist = [*(t.checklist or []), *({"id": uuid.uuid4().hex[:8], "title": x, "done": False}
                                               for x in steps if x not in have)]
        changes.append(f"added {len(steps)} subtask(s) to “{t.title}”")
    for c in changes:
        log(s, "changed", c[0].upper() + c[1:], t.id)
    options = [{**o, "key": f"o{i + 1}"} for i, o in enumerate(out.get("options") or [])
               if o.get("label") and o.get("kind")][:3] or None
    answer = TaskComment(task_id=t.id, body=(out.get("reply") or "Noted.").strip(), source="ai", intent=intent,
                         options=options)
    s.add(answer)
    s.flush()
    return {"intent": intent, "reply": answer.body, "learned": learned, "subtasks_added": steps, "changes": changes,
            "options": options or [], "comment_id": answer.id,
            "replan": intent in ("defer", "drop", "done", "raise_priority")}


def apply_option(s: Session, t: Task, comment_id: int, key: str, source: str = "pc") -> str:
    """You tapped one of the options the AI offered. Applies it, logs it, and returns a summary
    (the caller replans)."""
    from tempus.models import Block
    from tempus.services import patterns

    c = s.get(TaskComment, comment_id)
    opt = next((o for o in (c.options or []) if o.get("key") == key), None) if c and c.task_id == t.id else None
    if opt is None:
        raise ValueError("that option is no longer available")
    now = now_local()
    kind, mins = opt["kind"], max(5, min(120, int(opt.get("minutes") or 15)))
    active = s.scalar(select(Block).where(Block.task_id == t.id, Block.status == "active"))

    def stop_block(reason: str) -> None:
        if active is None:
            return
        done = max(0, int((now - active.start_at).total_seconds() // 60))
        active.status, active.end_at = "paused", max(now, active.start_at + timedelta(minutes=1))
        t.remaining_min = max(0, t.remaining_min - done)
        t.status = "paused" if t.remaining_min else "done"
        s.add(PauseLog(block_id=active.id, task_id=t.id, resume_mode="later", reason=reason, minutes_done=done,
                       paused_at=now, note=f"chose: {opt['label']}"))

    reason = opt.get("pause_reason") if opt.get("pause_reason") in ("sleepy", "urgent_work", "blocked", "lost_focus") else "lost_focus"
    if kind == "break_then_resume":
        stop_block(reason)
        t.not_before = now + timedelta(minutes=mins)
        summary = f"Break for {mins} min, then back to “{t.title}”"
    elif kind == "finish_by":
        try:
            hh, mm = (int(x) for x in str(opt.get("until") or "").split(":")[:2])
            by = datetime.combine(now.date(), time(hh, mm), now.tzinfo)
        except ValueError:
            by = now + timedelta(hours=2)
        t.deadline = max(by, now + timedelta(minutes=t.remaining_min or 15))
        t.not_before = None
        summary = f"Finish “{t.title}” by {t.deadline:%H:%M} today"
    elif kind in ("split", "lighter", "peak"):
        stop_block(reason)
        summary = patterns.apply_alternative(s, t, kind)
    elif kind == "defer":
        stop_block(reason)
        try:
            day = date.fromisoformat(str(opt.get("until") or ""))
        except ValueError:
            day = now.date() + timedelta(days=1)
        t.not_before = datetime.combine(max(day, now.date() + timedelta(days=1)), time(0, 0), settings().zone)
        summary = f"Moved “{t.title}” to {t.not_before:%a %d %b}"
    else:
        raise ValueError(f"unknown option {kind}")
    c.options = [{**o, "chosen": o.get("key") == key} for o in c.options]
    s.add(TaskComment(task_id=t.id, body=f"Chose: {opt['label']}", source=source, intent="adjust"))
    log(s, "changed", summary, t.id)
    s.flush()
    return summary
