"""Goals, anchors and tasks. Adding a task triggers the domino replan immediately."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.db import get_session
from tempus.models import Anchor, Goal, Task, TaskDependency
from tempus.odds import goal_odds
from tempus.routers.common import project_after_plan
from tempus.schemas import AnchorIn, AnchorOut, GoalIn, GoalOut, TaskIn, TaskOut, TaskPatch
from tempus.services.planner import now_local, replan

router = APIRouter(prefix="/v1", tags=["core"])


def goal_by_slug(s: Session, slug: str | None) -> Goal | None:
    if not slug:
        return None
    goal = s.scalar(select(Goal).where(Goal.slug == slug))
    if goal is None:
        raise HTTPException(404, f"unknown goal '{slug}'")
    return goal


@router.post("/goals", response_model=GoalOut)
def upsert_goal(body: GoalIn, s: Session = Depends(get_session)):
    goal = s.scalar(select(Goal).where(Goal.slug == body.slug)) or Goal(slug=body.slug)
    goal.title, goal.why, goal.target_rate, goal.target_date = body.title, body.why, body.target_rate, body.target_date
    s.add(goal)
    s.commit()
    return goal


@router.get("/goals", response_model=list[GoalOut])
def list_goals(s: Session = Depends(get_session)):
    return s.scalars(select(Goal).order_by(Goal.id)).all()


@router.get("/goals/{slug}/odds")
def odds(slug: str, s: Session = Depends(get_session)):
    return goal_odds(s, goal_by_slug(s, slug), now_local())


@router.post("/anchors", response_model=AnchorOut)
def upsert_anchor(body: AnchorIn, s: Session = Depends(get_session)):
    goal = goal_by_slug(s, body.goal_slug)
    a = s.scalar(select(Anchor).where(Anchor.kind == body.kind, Anchor.title == body.title)) or Anchor(kind=body.kind, title=body.title)
    a.goal_id, a.start_time, a.duration_min = (goal.id if goal else None), body.start, body.duration_min
    a.flex_min, a.days, a.why, a.active = (body.flex_min if body.kind == "goal" else 0), body.days, body.why, True
    s.add(a)
    s.commit()
    return a


@router.get("/anchors", response_model=list[AnchorOut])
def list_anchors(s: Session = Depends(get_session)):
    return s.scalars(select(Anchor).where(Anchor.active).order_by(Anchor.start_time)).all()


@router.post("/tasks")
def create_task(body: TaskIn, bg: BackgroundTasks, replan_now: bool = True, propose_fill: bool = False,
                s: Session = Depends(get_session)):
    goal = goal_by_slug(s, body.goal_slug)
    t = Task(
        title=body.title, tier=body.tier, importance=body.importance, estimate_min=body.estimate_min,
        remaining_min=body.estimate_min, deadline=body.deadline, not_before=body.not_before,
        cognitive_demand=body.cognitive_demand, min_block_min=min(body.min_block_min, body.estimate_min),
        max_block_min=body.max_block_min, goal_id=goal.id if goal else None,
        why=body.why or (goal.why if goal else ""), notes=body.notes, time_windows=body.time_windows,
        area=body.area or "other", fixed=body.fixed and body.not_before is not None,
        remind_min=body.remind_min if body.remind_min is not None else (10 if body.fixed else None), alarm=body.alarm,
    )
    s.add(t)
    s.flush()
    for dep in body.depends_on:
        if s.get(Task, dep) is None:
            raise HTTPException(404, f"dependency task {dep} not found")
        s.add(TaskDependency(task_id=t.id, depends_on_id=dep))
    plan = replan(s, trigger="insert", reason=f"new task {t.id}", new_task_id=t.id).summary() if replan_now else None
    s.commit()
    project_after_plan(s)
    out = {"task": TaskOut.model_validate(t), "plan": plan}
    from tempus.services import autosteps

    bg.add_task(autosteps.run_detached, t.id)  # Tempus breaks it into steps on its own, after responding
    if t.estimate_min >= 60:
        from tempus.services import research

        bg.add_task(research.task_detached, t.id)  # and looks up how to do it well (if the search engine runs)
    if propose_fill:  # anti-idle: offer to use the rest of the day too (proposal only, nothing locked)
        from tempus.services import dayfill

        out["day_fill"] = dayfill.propose(s)
        s.rollback()
    return out


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(status: str | None = None, s: Session = Depends(get_session)):
    q = select(Task).order_by(Task.tier, Task.deadline.nulls_last(), Task.id)
    q = q.where(Task.status == status) if status else q.where(Task.status.not_in(("done", "dropped")))
    return s.scalars(q).all()


@router.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskPatch, bg: BackgroundTasks, s: Session = Depends(get_session)):
    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    changes = body.model_dump(exclude_unset=True)
    if "goal_slug" in changes:
        goal = goal_by_slug(s, changes.pop("goal_slug"))
        t.goal_id = goal.id if goal else None
    if "context" in changes:  # your edits of "what Tempus knows" keep Tempus's own bookkeeping (keys with _)
        changes["context"] = {**{k: v for k, v in (t.context or {}).items() if k.startswith("_")},
                              **{k: v for k, v in (changes["context"] or {}).items() if not k.startswith("_")}}
    for k, v in changes.items():
        setattr(t, k, v)
    if "notes" in changes:
        from tempus.services import autosteps

        bg.add_task(autosteps.run_detached, t.id)  # suggestions follow your notes
    if t.tier == 1 and t.deadline is None:
        raise HTTPException(422, "Tier 1 needs a deadline")
    if t.status == "done":
        t.remaining_min = 0
    if not set(changes) & TaskPatch.SCHEDULE_FIELDS:
        s.commit()
        project_after_plan(s)
        return {"task": TaskOut.model_validate(t), "plan": None}
    plan = replan(s, trigger="manual", reason=f"task {t.id} edited").summary()
    s.commit()
    project_after_plan(s)
    return {"task": TaskOut.model_validate(t), "plan": plan}
