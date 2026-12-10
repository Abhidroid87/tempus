"""At most one small, clearly labelled experiment a day, so Tempus learns what works for you instead of
guessing. Which technique is tried, and how it's judged, lives in the playbook (services/playbook.py);
this module keeps the day's record for the UI and the phone. Never touches hard deadlines (Tier 1), tasks
due within two days, meetings or routines; temporary tweaks are put back the next day."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.models import Experiment, PauseLog, SessionLog, Task, TaskComment
from tempus.services.planner import now_local

STARTER_MIN = 25


def run(s: Session) -> Experiment | None:
    """Pick today's experiment (if none yet) from the playbook, which also evaluates earlier ones."""
    from tempus.services import playbook

    return playbook.run(s)


def today(s: Session) -> dict | None:
    e = s.scalar(select(Experiment).where(Experiment.day == now_local().date()))
    return {"id": e.id, "task_id": e.task_id, "kind": e.kind, "label": e.label} if e else None


def history(s: Session, limit: int = 30) -> list[dict]:
    return [{"day": e.day.isoformat(), "kind": e.kind, "label": e.label, "outcome": e.outcome}
            for e in s.scalars(select(Experiment).order_by(Experiment.day.desc()).limit(limit))]
