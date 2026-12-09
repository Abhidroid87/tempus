"""Tempus fills in tasks on its own (the owner asked for this): a task worth breaking down (40+ minutes,
not a meeting, not a lesson) that has no steps gets 3-6 from the local model, with a note in the task's
conversation ("I broke this into 4 steps; remove or edit any, or tell me"). Runs after a task is created
(in the background, so adding a task stays instant), after each phone sync and in the nightly review.
If the model is off, the task is simply picked up next time."""
from __future__ import annotations

import logging
import os
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import Task, TaskComment
from tempus.services.planner import now_local

log = logging.getLogger(__name__)
SCHEMA = {"type": "object", "properties": {"steps": {"type": "array", "items": {"type": "string"}}}, "required": ["steps"]}
SYSTEM = """Break one task into 3-6 concrete steps a person can tick off, in order. The first is a starter that
takes under 10 minutes. Short imperative phrases, no numbering. Use what is known about the task. JSON only."""
MIN_EST = 40
ENABLED = os.environ.get("TEMPUS_AUTO_STEPS", "1") != "0"  # the test suite turns it off except where tested


def needs_steps(t: Task) -> bool:
    return (not t.checklist and not t.practice and not t.fixed and t.status not in ("done", "dropped")
            and t.estimate_min >= MIN_EST and not (t.context or {}).get("_auto_steps_skipped"))


def add_steps(s: Session, t: Task) -> list[str]:
    known = "; ".join(f"{k}: {v}" for k, v in (t.context or {}).items() if not k.startswith("_"))
    out = llm.complete_json("auto_steps", SYSTEM,
                            f"Task: {t.title}\nWhy: {t.why or '-'}\nNotes: {(t.notes or '-')[:400]}\nKnown: {known or '-'}\n"
                            f"Time: about {t.estimate_min} min", SCHEMA, temperature=0.2)
    steps = [x.strip()[:120] for x in out.get("steps") or [] if x and x.strip()][:6]
    if len(steps) < 2:
        t.context = {**(t.context or {}), "_auto_steps_skipped": True}
        return []
    from tempus.services.taskchat import log as ai_log

    t.checklist = [{"id": uuid.uuid4().hex[:8], "title": x, "done": False} for x in steps]
    s.add(TaskComment(task_id=t.id, source="ai", intent="refine",
                      body=f"I broke this into {len(steps)} steps so it's easier to start. Remove or edit any, or tell me what to change."))
    ai_log(s, "changed", f"Added {len(steps)} steps to “{t.title}”: " + " · ".join(steps[:3]) + ("…" if len(steps) > 3 else ""), t.id)
    s.flush()
    return steps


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
        if needs_steps(t):
            try:
                if add_steps(s, t):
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
        if t is not None and needs_steps(t):
            try:
                add_steps(s, t)
                s.commit()
            except Exception as e:  # noqa: BLE001 - picked up again after the next sync / nightly
                log.info("auto steps skipped for now: %s", e)
                s.rollback()
