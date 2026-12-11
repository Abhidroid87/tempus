"""A conversation inside one task, from the PC task page or the phone. The model answers you in
context (the task, its subtasks, what it already learned, your profile, your track record) and asks
for ONE missing piece of context at a time. Schedule changes (postpone, drop, done, more urgent) come
back as a change set with a before/after preview, applied only when you press Apply. New steps and facts
it learns are added straight away and announced in its reply, so you can remove them or comment.
Every change is logged to `ai_activity`.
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
            "kind": {"type": "string", "enum": ["break_then_resume", "finish_by", "split", "lighter", "peak", "defer", "slot"]},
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
- add_subtasks: concrete next steps whenever the conversation makes them clear (they asked, agreed, or
  described the work), never ones already in the list. They are added right away and you say so.
- options: when they're stuck, tired or doubt they can finish: FIRST ask what the trouble is (time,
  energy, unclear next step, too big, blocked) with options=[]. Once you know, offer 2-3 concrete
  options using "Today" below (time left, energy, what's done), each with a plain label and the
  outcome in detail, e.g. {"kind":"break_then_resume","minutes":15,"label":"15 min walk, then finish
  by 19:00","detail":"you have 40 min left; your energy dips now but recovers after a break"}.
  Kinds: break_then_resume (minutes of break, then continue), finish_by (until = HH:MM today),
  split (a first small step now), lighter (smaller first block), peak (move to your best hours),
  defer (until = YYYY-MM-DD). pause_reason: why they stop (sleepy, lost_focus, blocked, urgent_work).
  Otherwise options=[].
- When they want to move it, do it later or at another time: offer 2-3 of the "Free slots" below as
  options {"kind":"slot","until":"<the slot's ISO start>","label":"Wed 16:00–16:50"} (they can also name
  any time; then use that ISO time as until). Don't move it yourself; they pick.
JSON only."""

HISTORY = 12


def _thread(s: Session, t: Task) -> list[TaskComment]:
    rows = list(s.scalars(select(TaskComment).where(TaskComment.task_id == t.id)
                          .order_by(TaskComment.created_at.desc(), TaskComment.id.desc()).limit(HISTORY)))
    return rows[::-1]


def _open_proposals(s: Session, t: Task) -> list[TaskComment]:
    return [c for c in _thread(s, t) if c.change_set and c.change_set.get("status") == "proposed"]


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
        "Known about this task: " + ("; ".join(f"{k}: {v}" for k, v in (t.context or {}).items() if not k.startswith("_")) or "nothing yet"),
        _past(s, t),
        f"Track record: paused {pauses}x" if pauses else "",
        _today(s, now),
        _free_slots(s, t),
        "Conversation so far:",
        *[f"{who.get(c.source, 'Them')}: {c.body}" for c in _thread(s, t)],
        # They may be answering a proposal ("good, but Thursday instead"): show what's still waiting for Apply
        *[("Your proposal still waiting for Apply/Discard: " + "; ".join(r.get("label", "") for r in c.change_set.get("rows", []))
           + ". If they ask to change it, propose the revised version (it replaces this one).")
          for c in _open_proposals(s, t)[-1:]],
        f"Them: {body}",
    ]
    return "\n".join(x for x in lines if x)


def _free_slots(s: Session, t: Task) -> str:
    from tempus.services.reschedule import slots

    free = slots(s, t)
    return ("Free slots that fit it: " + "; ".join(f"{x['label']} (until={x['start_at'][:16]})" for x in free)) if free else ""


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


def _past(s: Session, t: Task) -> str:
    from tempus.services.retention import memories

    past = memories(s, area=t.area, limit=5)
    return ("Similar work before: " + " | ".join(past)) if past else ""


def log(s: Session, kind: str, summary: str, task_id: int | None = None) -> None:
    s.add(AiActivity(kind=kind, summary=summary[:400], task_id=task_id))


def reply(s: Session, t: Task, body: str, source: str = "pc") -> dict:
    """Store your message and the model's answer. New steps and learned facts are added at once and
    announced in the reply; moving, dropping, finishing or raising the task comes back as a proposed
    change set with a before/after preview, applied only on Apply (`apply_changes`). Raises
    LlmUnavailable before anything is stored, so the phone's op can simply be retried later."""
    now = now_local()
    out = llm.complete_json("task_chat", SYSTEM, _prompt(s, t, body), SCHEMA, temperature=0.3)
    intent = out.get("intent") or "note"
    s.add(TaskComment(task_id=t.id, body=body.strip(), source=source, intent=intent))
    s.flush()
    rows: list[dict] = []
    if intent == "defer":
        try:
            day = date.fromisoformat(out.get("defer_until") or "")
        except ValueError:
            day = now.date() + timedelta(days=1)
        until = datetime.combine(max(day, now.date() + timedelta(days=1)), time(0, 0), settings().zone)
        rows.append({"field": "not_before", "from": t.not_before.isoformat() if t.not_before else None,
                     "to": until.isoformat(), "label": f"Move it to {until:%a %d %b} or later"})
    elif intent == "drop":
        rows.append({"field": "status", "from": t.status, "to": "dropped", "label": "Remove this task"})
    elif intent == "raise_priority":
        rows.append({"field": "importance", "from": t.importance, "to": min(5, t.importance + 1),
                     "label": f"Make it more urgent ({t.importance} → {min(5, t.importance + 1)})"})
    elif intent == "done":
        rows.append({"field": "status", "from": t.status, "to": "done", "label": "Mark it done"})
    steps = [x.strip()[:120] for x in out.get("add_subtasks") or [] if x and x.strip()][:8]
    have = {c.get("title") for c in t.checklist or []}
    steps = [x for x in steps if x not in have]
    if steps:
        rows.append({"field": "checklist_add", "to": steps, "label": f"Add {len(steps)} step{'s' if len(steps) > 1 else ''}: "
                     + " · ".join(steps)})
    for x in out.get("learned") or []:
        if x.get("key") and x.get("value"):
            k, v = str(x["key"]).strip()[:40], str(x["value"]).strip()[:300]
            if (t.context or {}).get(k) != v:
                rows.append({"field": "context", "key": k, "to": v, "label": f"Remember: {k.replace('_', ' ')} = {v}"})
    # Steps and facts it learns are added right away (the owner asked Tempus to keep tasks up to date on
    # its own; it says what it added and you can remove it or comment). Schedule changes stay proposals.
    auto = [r for r in rows if r["field"] in ("checklist_add", "context")]
    rows = [r for r in rows if r not in auto]
    added = _apply_rows(s, t, auto) if auto else []
    for label in added:
        log(s, "learned" if label.startswith("Remember") else "changed", f"“{t.title}”: {label}", t.id)
    for i, r in enumerate(rows):
        r["id"] = f"r{i + 1}"
    change_set = {"status": "proposed", "rows": rows, **_preview(s, t, rows)} if rows else None
    if change_set:  # a revised proposal replaces the one still waiting
        for old in _open_proposals(s, t):
            old.change_set = {**old.change_set, "status": "revised"}
    options = [{**o, "key": f"o{i + 1}"} for i, o in enumerate(out.get("options") or [])
               if o.get("label") and o.get("kind")][:3] or None
    body = (out.get("reply") or "Noted.").strip()
    if added:
        body += "\n\nI updated the task: " + "; ".join(added) + ". Remove anything that's off, or tell me."
    answer = TaskComment(task_id=t.id, body=body, source="ai", intent=intent, options=options, change_set=change_set)
    s.add(answer)
    s.flush()
    return {"intent": intent, "reply": answer.body, "change_set": change_set, "options": options or [],
            "comment_id": answer.id, "auto_applied": added}


def _apply_rows(s: Session, t: Task, rows: list[dict]) -> list[str]:
    now = now_local()
    done: list[str] = []
    for r in rows:
        f = r["field"]
        if f == "not_before":
            t.not_before = datetime.fromisoformat(r["to"])
        elif f == "status":
            t.status = r["to"]
            if r["to"] == "done":
                t.remaining_min, t.completed_at = 0, now
        elif f == "importance":
            t.importance = int(r["to"])
        elif f == "checklist_add":
            have = {c.get("title") for c in t.checklist or []}
            t.checklist = [*(t.checklist or []), *({"id": uuid.uuid4().hex[:8], "title": x, "done": False}
                                                   for x in r["to"] if x not in have)]
        elif f == "context":
            t.context = {**(t.context or {}), r["key"]: r["to"]}
        else:
            continue
        done.append(r["label"])
    s.flush()
    return done


def _preview(s: Session, t: Task, rows: list[dict]) -> dict:
    """Consequence of applying the rows: this task's next blocks before and after (dry run, rolled back)."""
    from tempus.models import Block
    from tempus.services.planner import replan

    if not any(r["field"] in ("not_before", "status", "importance") for r in rows):
        return {"consequence": "", "before": [], "after": []}
    now = now_local()
    before = [{"start_at": b.start_at.isoformat(), "end_at": b.end_at.isoformat()}
              for b in s.scalars(select(Block).where(Block.task_id == t.id, Block.status.in_(("planned", "active")),
                                                     Block.end_at > now).order_by(Block.start_at).limit(4))]
    nested = s.begin_nested()
    try:
        _apply_rows(s, t, rows)
        out = replan(s, trigger="manual", dry_run=True)
        after = [{"start_at": c.start.isoformat(), "end_at": c.end.isoformat()}
                 for c in sorted(out.chunks, key=lambda c: c.start) if c.task_id == t.id][:4]
        moved = sum(1 for c in out.chunks if c.task_id not in (None, t.id) and c.start >= now)
    except Exception:  # noqa: BLE001 - a preview must never block the conversation
        after, moved = [], 0
    finally:
        nested.rollback()
    if not after and before:
        text = "Frees its planned time" + (f" ({len(before)} block{'s' if len(before) > 1 else ''})" if before else "") + "."
    elif after and before and after[0]["start_at"] != before[0]["start_at"]:
        a, b = datetime.fromisoformat(before[0]["start_at"]), datetime.fromisoformat(after[0]["start_at"])
        text = f"Next block moves from {a:%a %H:%M} to {b:%a %H:%M}."
    elif after and not before:
        text = f"Gets a block at {datetime.fromisoformat(after[0]['start_at']):%a %H:%M}."
    else:
        text = "Its schedule stays as it is."
    return {"consequence": text, "before": before, "after": after}


def apply_changes(s: Session, t: Task, comment_id: int, row_ids: list[str] | None = None, discard: bool = False) -> dict:
    """Apply (all or some of) a proposed change set, or discard it. Logged; the caller replans."""
    c = s.get(TaskComment, comment_id)
    cs = c.change_set if c and c.task_id == t.id else None
    if not cs or cs.get("status") != "proposed":
        raise ValueError("those changes were already handled")
    if discard:
        c.change_set = {**cs, "status": "discarded"}
        return {"applied": [], "replan": False}
    rows = [r for r in cs["rows"] if row_ids is None or r["id"] in row_ids]
    applied = _apply_rows(s, t, rows)
    c.change_set = {**cs, "status": "applied", "applied": [r["id"] for r in rows]}
    for label in applied:
        log(s, "learned" if label.startswith("Remember") else "changed", f"“{t.title}”: {label} (you applied it)", t.id)
    return {"applied": applied, "replan": any(r["field"] in ("not_before", "status", "importance") for r in rows)}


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
    if kind in ("slot", "slot_confirm"):  # move it to a time you picked; ask first if something's there
        from tempus.services import reschedule

        try:
            at = datetime.fromisoformat(str(opt["until"])[:16]).replace(tzinfo=now.tzinfo)
        except (KeyError, ValueError) as e:
            raise ValueError("that time couldn't be read") from e
        info = reschedule.check(s, t, at)
        if kind == "slot" and info["needs_confirm"]:
            c.options = [{**o, "chosen": o.get("key") == key} for o in c.options]
            s.add(TaskComment(task_id=t.id, body=f"Chose: {opt['label']}", source=source, intent="adjust"))
            alts = [{"key": f"o{i + 2}", "kind": "slot", "until": a["start_at"], "label": a["label"], "detail": "free",
                     "minutes": 0, "pause_reason": "lost_focus"} for i, a in enumerate(info["alternatives"][:2])]
            confirm = [{"key": "o1", "kind": "slot_confirm", "until": at.isoformat(), "minutes": 0, "pause_reason": "lost_focus",
                        "label": f"Yes, use {at:%a %H:%M} and move the rest", "detail": "the other task moves later"}] if info["can_move"] else []
            s.add(TaskComment(task_id=t.id, source="ai", intent="note", options=confirm + alts or None,
                              body=f"Before I move it: {info['message']}" + (" Are you sure?" if confirm else " Pick another time?")))
            s.flush()
            return "needs your confirmation"
        out = reschedule.move(s, t, at)
        c.options = [{**o, "chosen": o.get("key") == key} for o in c.options]
        s.add(TaskComment(task_id=t.id, body=f"Chose: {opt['label']}", source=source, intent="adjust"))
        s.add(TaskComment(task_id=t.id, body=out["summary"], source="ai", intent="adjust"))
        s.flush()
        return out["summary"]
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
