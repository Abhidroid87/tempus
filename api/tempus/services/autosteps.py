"""Tempus fills in tasks on its own (the owner asked for this), so a task page is never just a title:
real work of 40+ minutes without steps gets 3-6 steps (not meetings/calls, not lessons), and anything of
20+ minutes gets Tempus's suggestions (how to approach it, tips, steps it would add), kept apart from your
notes (context._ai; your notes stay yours) and rewritten whenever your notes change, in one local-model call. Runs after a task is created
(in the background, so adding a task stays instant), after each phone sync and in the nightly review.
If the model is off, the task is simply picked up next time."""
from __future__ import annotations

import logging
import os
import re
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import Task, TaskComment
from tempus.services.planner import now_local

log = logging.getLogger(__name__)
SCHEMA = {"type": "object", "properties": {
    "steps": {"type": "array", "items": {"type": "string"}},
    "approach": {"type": "string"},
    "tips": {"type": "array", "items": {"type": "string"}}}, "required": ["steps", "approach", "tips"]}
SYSTEM = """Help someone get one task done. Return:
steps: 3-6 concrete steps, in order; the first is a starter under 10 minutes; short imperative phrases, no
numbering. If the task already has steps, only steps that are missing ([] for meetings/calls).
approach: 2-3 sentences on how to tackle it well, responding to their notes (what they said, what they're
stuck on, what they already did).
tips: 1-3 short, specific suggestions (what to prepare, a pitfall to avoid, how to know it's done).
JSON only."""
MIN_EST = 40
BRIEF_EST = 20
ENABLED = os.environ.get("TEMPUS_AUTO_STEPS", "1") != "0"  # the test suite turns it off except where tested


MEETING = re.compile(r"\b(meeting|call|interview|appointment|class|lecture|standup|sync|1:1|catch[- ]?up)\b", re.I)


def needs_steps(t: Task) -> bool:
    """Real work of 40+ min without steps (timed or not); meetings and calls are left alone."""
    return (not t.checklist and not t.practice and t.status not in ("done", "dropped") and t.estimate_min >= MIN_EST
            and not MEETING.search(t.title or "") and not (t.context or {}).get("_auto_steps_skipped"))


def notes_key(t: Task) -> str:
    import hashlib

    return hashlib.sha1((t.notes or "").strip().encode()).hexdigest()[:10]


def split_legacy(t: Task) -> bool:
    """Earlier versions wrote "## How to approach it" / "## Suggestions" into your notes; move them out."""
    notes = t.notes or ""
    if "## How to approach it" not in notes and "## Suggestions" not in notes:
        return False
    head, _, rest = notes.partition("## How to approach it") if "## How to approach it" in notes else (notes.partition("## Suggestions")[0], "", "")
    approach, _, sug = rest.partition("## Suggestions") if rest else ("", "", notes.partition("## Suggestions")[2])
    tips = [x[2:].strip() for x in sug.splitlines() if x.startswith("- ")]
    ai = dict((t.context or {}).get("_ai") or {})
    ai.update(approach=" ".join(approach.split())[:600] or ai.get("approach", ""), tips=tips or ai.get("tips", []))
    t.notes = head.rstrip()
    ai["for_notes"] = notes_key(t)
    t.context = {**(t.context or {}), "_ai": ai}
    return True


def needs_brief(t: Task) -> bool:
    """No suggestions yet, or your notes changed since they were written (anything of 20+ min)."""
    ai = (t.context or {}).get("_ai")
    return (not t.practice and t.status not in ("done", "dropped") and t.estimate_min >= BRIEF_EST
            and (not ai or ai.get("for_notes") != notes_key(t)))


def enrich(s: Session, t: Task) -> list[str]:
    """One model call: steps (only if the task has none: added for you), and Tempus's suggestions (how to
    approach it, tips, steps it would add) kept apart from your notes in context._ai; they follow your
    notes: when you change your notes, they're written again. Returns the steps it added."""
    from datetime import datetime, timezone

    from tempus.services.taskchat import log as ai_log

    split_legacy(t)
    known = "; ".join(f"{k}: {v}" for k, v in (t.context or {}).items() if not k.startswith("_"))
    have = "; ".join(c.get("title", "") + (f" (their notes: {c['notes'][:100]})" if c.get("notes") else "") for c in t.checklist or []) or "none"
    first = not (t.context or {}).get("_ai")
    out = llm.complete_json("auto_steps", SYSTEM,
                            f"Task: {t.title}\nWhy: {t.why or '-'}\nTheir notes (respond to these): {(t.notes or '-')[:1200]}\n"
                            f"Known: {known or '-'}\nExisting steps: {have}\nTime: about {t.estimate_min} min", SCHEMA, temperature=0.2)
    steps = [x.strip()[:120] for x in out.get("steps") or [] if x and x.strip()][:6]
    added: list[str] = []
    if needs_steps(t):
        if len(steps) >= 2:
            t.checklist = [{"id": uuid.uuid4().hex[:8], "title": x, "done": False} for x in steps]
            added, steps = steps, []
        else:
            t.context = {**(t.context or {}), "_auto_steps_skipped": True}
    existing = {c.get("title", "").lower() for c in t.checklist or []}
    t.context = {**(t.context or {}), "_ai": {
        "approach": " ".join(str(out.get("approach") or "").split())[:600],
        "tips": [" ".join(str(x).split())[:200] for x in out.get("tips") or [] if str(x).strip()][:3],
        "steps": [x for x in steps if x.lower() not in existing][:5],  # suggestions: you add the ones you want
        "for_notes": notes_key(t), "at": datetime.now(timezone.utc).isoformat()}}
    if added:
        s.add(TaskComment(task_id=t.id, source="ai", intent="refine",
                          body=f"I broke this into {len(added)} steps so it's easier to start, and wrote a few suggestions. Edit anything."))
        ai_log(s, "changed", f"Filled in “{t.title}”: " + "; ".join(added[:3]) + ("…" if len(added) > 3 else ""), t.id)
    elif first:
        ai_log(s, "advised", f"Suggestions for “{t.title}” are on its page.", t.id)
    s.flush()
    return added


def add_steps(s: Session, t: Task) -> list[str]:
    return enrich(s, t)


def fill_missing(s: Session, limit: int = 3, since_days: int = 14) -> int:
    """Give steps to the most recent tasks that need them (bounded: each is one model call)."""
    done = 0
    if not ENABLED:
        return 0
    since = now_local() - timedelta(days=since_days)
    for t in s.scalars(select(Task).where(Task.created_at >= since, Task.status.not_in(("done", "dropped")))
                       .order_by(Task.id.desc()).limit(40)):
        if done >= limit:
            break
        if needs_steps(t) or needs_brief(t):
            try:
                enrich(s, t)
                done += 1
            except Exception as e:  # noqa: BLE001 - model off or odd output: try again next time, never break a sync
                log.info("auto steps skipped for now: %s", e)
                break
    return done


def run_detached(task_id: int) -> None:
    """For FastAPI BackgroundTasks: its own session, after the response is sent."""
    from tempus.db import SessionLocal

    if not ENABLED:
        return
    with SessionLocal() as s:
        t = s.get(Task, task_id)
        if t is not None and (needs_steps(t) or needs_brief(t)):
            try:
                enrich(s, t)
                s.commit()
                from tempus.services import live

                live.bump()  # open screens show what was added
            except Exception as e:  # noqa: BLE001 - picked up again after the next sync / nightly
                log.info("auto steps skipped for now: %s", e)
                s.rollback()
