"""The live loop: what's now, start, pause (with honest reason), complete (with calibration)."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tempus.config import preferences
from tempus.db import get_session
from tempus.models import Anchor, Block, Goal, PauseLog, SessionLog, Task
from tempus.routers.common import project_after_plan
from tempus.schemas import BlockOut, CompleteIn, PauseIn
from tempus.services.planner import minutes, now_local, replan

router = APIRouter(prefix="/v1", tags=["schedule"])
LIVE = ("planned", "active")


def _titled(s: Session, blocks: list[Block]) -> list[BlockOut]:
    tasks = {t.id: t for t in s.scalars(select(Task).where(Task.id.in_([b.task_id for b in blocks if b.task_id])))}
    anchors = {a.id: a for a in s.scalars(select(Anchor))}
    goals = {g.id: g for g in s.scalars(select(Goal))}
    out = []
    for b in blocks:
        a = anchors.get(b.anchor_id)
        t = tasks.get(b.task_id)
        kind = "task" if b.task_id else ("goal" if a and a.kind == "goal" else "routine")
        g = goals.get(a.goal_id) if a and a.goal_id else None
        area = t.area if t else (g.area if g else "other")
        out.append(BlockOut.model_validate(b).model_copy(update={
            "title": t.title if t else (a.title if a else ""), "kind": kind, "area": area, "goal_slug": g.slug if g else None}))
    return out


def _block(s: Session, block_id: int) -> Block:
    b = s.get(Block, block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    return b


@router.post("/schedule/solve")
def solve_now(s: Session = Depends(get_session)):
    out = replan(s, trigger="solve", reason="manual solve")
    s.commit()
    project_after_plan(s)
    return out.summary()


@router.get("/schedule", response_model=list[BlockOut])
def schedule(start: datetime | None = None, end: datetime | None = None, include_routine: bool = False,
             s: Session = Depends(get_session)):
    start = start or now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    end = end or start + timedelta(days=1)
    q = select(Block).where(Block.start_at < end, Block.end_at > start, Block.status.not_in(("superseded",)))
    if not include_routine:
        q = q.where(Block.anchor_id.is_(None) | Block.anchor_id.in_(select(Anchor.id).where(Anchor.kind == "goal")))
    return _titled(s, s.scalars(q.order_by(Block.start_at)).all())


@router.get("/schedule/now")
def now_and_next(s: Session = Depends(get_session)):
    now = now_local()
    current = s.scalar(select(Block).where(Block.status == "active"))
    current = current or s.scalar(select(Block).where(Block.status == "planned", Block.start_at <= now, Block.end_at > now))
    nxt = s.scalars(select(Block).where(Block.status == "planned", Block.start_at > now).order_by(Block.start_at).limit(3)).all()
    return {"now": _titled(s, [current])[0] if current else None, "next": _titled(s, list(nxt))}


@router.post("/blocks/{block_id}/start")
def start_block(block_id: int, s: Session = Depends(get_session)):
    b, now = _block(s, block_id), now_local()
    if b.status != "planned":
        raise HTTPException(409, f"block is {b.status}")
    if s.scalar(select(Block).where(Block.status == "active")):
        raise HTTPException(409, "another block is active; pause or complete it first")
    length = b.end_at - b.start_at
    # Starting early or late moves the block to now; the rest of the plan is re-solved around it.
    s.execute(update(Block).where(Block.status == "planned", Block.end_at > now, Block.id != b.id).values(status="superseded"))
    b.start_at, b.end_at, b.status = now, now + length, "active"
    if b.task_id:
        s.get(Task, b.task_id).status = "in_progress"
    s.flush()
    plan = replan(s, trigger="manual", reason=f"started block {b.id}").summary()
    s.commit()
    project_after_plan(s)
    return {"block": _titled(s, [b])[0], "plan": plan}


class ExtendIn(BaseModel):
    minutes: int = Field(10, ge=5, le=60)


@router.post("/blocks/{block_id}/extend")
def extend_block(block_id: int, body: ExtendIn, s: Session = Depends(get_session)):
    from tempus.services.planner import PlanError, extend_active

    try:
        plan = extend_active(s, block_id, body.minutes).summary()
    except PlanError as e:
        raise HTTPException(409, str(e)) from e
    s.commit()
    project_after_plan(s)
    return {"block": _titled(s, [_block(s, block_id)])[0], "plan": plan}


@router.post("/blocks/{block_id}/pause")
def pause_block(block_id: int, body: PauseIn, s: Session = Depends(get_session)):
    b, now = _block(s, block_id), now_local()
    if b.status != "active" or b.task_id is None:
        raise HTTPException(409, "only an active task block can be paused")
    done = minutes(now - b.start_at)
    t = s.get(Task, b.task_id)
    b.status, b.end_at = "paused", max(now, b.start_at + timedelta(minutes=1))
    t.remaining_min = max(0, t.remaining_min - done)
    t.status = "paused" if t.remaining_min else "done"
    s.add(PauseLog(block_id=b.id, task_id=t.id, resume_mode=body.resume_mode, reason=body.reason,
                   note=body.note, minutes_done=done, paused_at=now))
    pin = None
    if body.resume_mode == "later":
        t.not_before = now + timedelta(minutes=preferences().planning.pause_later_cooldown_min)
    else:
        pin = t.id  # resume right after a 5-minute break
    s.flush()
    plan = replan(s, trigger="pause", reason=f"paused ({body.reason})", pin_task_id=pin).summary()
    s.commit()
    project_after_plan(s)
    return {"minutes_done": done, "remaining_min": t.remaining_min, "plan": plan}


@router.post("/blocks/{block_id}/complete")
def complete_block(block_id: int, body: CompleteIn, s: Session = Depends(get_session)):
    b, now = _block(s, block_id), now_local()
    if b.status not in LIVE:
        raise HTTPException(409, f"block is {b.status}")
    planned_min = minutes(b.end_at - b.start_at)
    started = b.start_at
    if b.status == "active":
        actual = minutes(now - started)
        b.end_at = max(now, started + timedelta(minutes=1))
    else:  # ticking off a planned block after the fact: it went as planned
        actual = planned_min
    b.status = "done"
    result: dict = {"actual_min": actual}
    if b.task_id:
        t = s.get(Task, b.task_id)
        t.remaining_min = 0 if body.task_finished else max(0, t.remaining_min - actual)
        t.status = "done" if t.remaining_min == 0 else "scheduled"
        if t.status == "done":
            t.completed_at = now
        s.add(SessionLog(block_id=b.id, task_id=t.id, started_at=started, ended_at=b.end_at, actual_min=actual,
                         planned_min=planned_min, cognitive_demand=t.cognitive_demand,
                         difficulty=body.difficulty, comment=body.comment))
        result["remaining_min"] = t.remaining_min
    s.flush()
    result["plan"] = replan(s, trigger="complete", reason=f"completed block {b.id}").summary()
    s.commit()
    project_after_plan(s)
    return result
