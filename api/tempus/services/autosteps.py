"""Tempus fills in tasks on its own (the owner asked for this), so a task page is never just a title:
real work of 40+ minutes without steps gets 3-6 steps (not meetings/calls, not lessons), and anything of
20+ minutes gets "How to approach it" and "Suggestions" added under what you said about it in the
notes, all from one local-model call, with a comment saying what was added ("remove or edit anything"). Runs after a task is created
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
steps: 3-6 concrete steps they can tick off, in order; the first is a starter under 10 minutes; short
imperative phrases, no numbering ([] if the task already has steps or is a meeting/call).
approach: 2-3 sentences on how to tackle it well, using what they said about it.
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


def needs_brief(t: Task) -> bool:
    """No approach/suggestions written yet (anything of 20+ min, meetings included)."""
    return (not t.practice and t.status not in ("done", "dropped") and t.estimate_min >= BRIEF_EST
            and not (t.context or {}).get("_brief"))


def enrich(s: Session, t: Task) -> list[str]:
    """One model call: steps (if missing), how to approach it and suggestions, added to the task page.
    Returns the steps it added."""
    from tempus.services.taskchat import log as ai_log

    known = "; ".join(f"{k}: {v}" for k, v in (t.context or {}).items() if not k.startswith("_"))
    have = "; ".join(c.get("title", "") for c in t.checklist or []) or "none"
    out = llm.complete_json("auto_steps", SYSTEM,
                            f"Task: {t.title}\nWhy: {t.why or '-'}\nWhat they said about it: {(t.notes or '-')[:800]}\n"
                            f"Known: {known or '-'}\nExisting steps: {have}\nTime: about {t.estimate_min} min", SCHEMA, temperature=0.2)
    added: list[str] = []
    if needs_steps(t):
        steps = [x.strip()[:120] for x in out.get("steps") or [] if x and x.strip()][:6]
        if len(steps) >= 2:
            t.checklist = [{"id": uuid.uuid4().hex[:8], "title": x, "done": False} for x in steps]
            added = steps
        else:
            t.context = {**(t.context or {}), "_auto_steps_skipped": True}
    approach = " ".join(str(out.get("approach") or "").split())[:600]
    tips = [" ".join(str(x).split())[:200] for x in out.get("tips") or [] if str(x).strip()][:3]
    if approach or tips:
        brief = ("## How to approach it\n" + approach + "\n" if approach else "") + \
                ("\n## Suggestions\n" + "\n".join(f"- {x}" for x in tips) + "\n" if tips else "")
        t.notes = (t.notes.rstrip() + "\n\n" if t.notes and t.notes.strip() else "") + brief
    t.context = {**(t.context or {}), "_brief": True}
    parts = []
    if added:
        parts.append(f"broke this into {len(added)} steps so it's easier to start")
    if approach or tips:
        parts.append("added how to approach it and a few suggestions to the notes")
    if parts:
        s.add(TaskComment(task_id=t.id, source="ai", intent="refine",
                          body=f"I {' and '.join(parts)}. Remove or edit anything, or tell me what to change."))
        ai_log(s, "changed", f"Filled in “{t.title}”: " + ("; ".join(added[:3]) + ("…" if len(added) > 3 else "") if added else "approach and suggestions"), t.id)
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
