"""Endpoints the dashboard needs beyond the core API: one-call dashboard state, task detail,
comments, PC-model verification, chat, and the ActivityWatch Actual lane."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import graph
from tempus.config import settings
from tempus.db import get_session
from tempus.llm import LlmUnavailable
from tempus.models import (Anchor, Block, ChatMessage, Goal, PauseLog, SessionLog, Strategy, Task, TaskComment)
from tempus.odds import goal_odds
from tempus.schemas import BlockOut, StrategyOut, TaskIn, TaskOut, TaskPatch
from tempus.services import activity, chat
from tempus.services.planner import minutes, now_local
from tempus.services.verify import verify_task

router = APIRouter(prefix="/v1", tags=["ui"])


def _block_out(s: Session, b: Block | None) -> dict | None:
    if b is None:
        return None
    if b.task_id:
        t = s.get(Task, b.task_id)
        title, kind = t.title, "task"
    else:
        a = s.get(Anchor, b.anchor_id)
        title, kind = a.title, "goal" if a.kind == "goal" else "routine"
    return {**BlockOut.model_validate(b).model_dump(mode="json"), "title": title, "kind": kind}


def evidence(s: Session, t: Task) -> list[str]:
    """Evidence chips: what your own history says about tasks like this one."""
    similar = select(Task.id).where(Task.id != t.id, (Task.goal_id == t.goal_id) if t.goal_id
                                    else (Task.cognitive_demand == t.cognitive_demand))
    sessions = list(s.scalars(select(SessionLog).where(SessionLog.task_id.in_(similar)).limit(200)))
    chips = []
    if len(sessions) >= 3:
        ratio = sum(x.actual_min for x in sessions) / max(1, sum(x.planned_min for x in sessions))
        chips.append(f"Similar tasks ran {ratio:.1f}× their planned time (n={len(sessions)})")
        hard = [x for x in sessions if x.difficulty in ("hard", "unexpected")]
        if hard:
            short = [x for x in sessions if x.planned_min <= 30]
            if short and sum(1 for x in short if x.difficulty in ("easy", "balanced")) / len(short) >= 0.6:
                chips.append("Short blocks (≤30 min) went better for you on these")
    pauses = list(s.scalars(select(PauseLog).where(PauseLog.task_id.in_(similar)).limit(200)))
    if len(pauses) >= 3:
        reason, n = Counter(p.reason for p in pauses).most_common(1)[0]
        chips.append(f"Most common stall here: {reason.replace('_', ' ')} ({n} of {len(pauses)} pauses)")
    return chips


def task_detail(s: Session, t: Task) -> dict:
    goal = s.get(Goal, t.goal_id) if t.goal_id else None
    comments = s.scalars(select(TaskComment).where(TaskComment.task_id == t.id).order_by(TaskComment.created_at))
    upcoming = s.scalars(select(Block).where(Block.task_id == t.id, Block.status.in_(("planned", "active")))
                         .order_by(Block.start_at).limit(5))
    strategy = s.get(Strategy, t.strategy_id) if t.strategy_id else None
    return {
        **TaskOut.model_validate(t).model_dump(mode="json"),
        "goal": {"slug": goal.slug, "title": goal.title, "why": goal.why} if goal else None,
        "strategy": {"id": strategy.id, "title": strategy.title} if strategy else None,
        "comments": [{"id": c.id, "body": c.body, "source": c.source, "intent": c.intent,
                      "created_at": c.created_at.isoformat()} for c in comments],
        "upcoming": [_block_out(s, b) for b in upcoming],
        "evidence": evidence(s, t),
        "vault_note": f"Tasks/{graph.safe(t.title)} (T{t.id})",
    }


@router.get("/dashboard")
def dashboard(s: Session = Depends(get_session)):
    now = now_local()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    today = list(s.scalars(select(Block).where(Block.start_at < end, Block.end_at > start, Block.task_id.is_not(None),
                                               Block.status.not_in(("superseded",)))))
    planned_min = sum(minutes(b.end_at - b.start_at) for b in today if b.status != "preempted")
    done_min = sum(x.actual_min for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= start)))
    active = s.scalar(select(Block).where(Block.status == "active"))
    current = active or s.scalar(select(Block).where(Block.status == "planned", Block.start_at <= now, Block.end_at > now))
    nxt = s.scalars(select(Block).where(Block.status == "planned", Block.start_at > now).order_by(Block.start_at).limit(4))
    focus = None
    if current and current.task_id:
        focus = task_detail(s, s.get(Task, current.task_id))
    elif current and current.anchor_id:
        a = s.get(Anchor, current.anchor_id)
        g = s.get(Goal, a.goal_id) if a.goal_id else None
        focus = {"anchor": {"id": a.id, "title": a.title, "why": a.why, "kind": a.kind},
                 "goal": {"slug": g.slug, "title": g.title, "why": g.why} if g else None}
    goals = [{"slug": g.slug, "title": g.title, "kind": g.kind, "why": g.why, "odds": goal_odds(s, g, now)}
             for g in s.scalars(select(Goal).where(Goal.status == "active").order_by(Goal.id))]
    pending = s.scalars(select(Strategy).where(Strategy.status.in_(("pending_strategy", "negotiating",
                                                                     "awaiting_confirmation"))).order_by(Strategy.id))
    return {
        "now": now.isoformat(),
        "today": {"planned_min": planned_min, "done_min": done_min,
                  "progress": round(min(1.0, done_min / planned_min), 3) if planned_min else 0.0},
        "current": _block_out(s, current), "focus": focus,
        "next": [_block_out(s, b) for b in nxt],
        "goals": goals,
        "pending_strategies": [StrategyOut.model_validate(st).model_dump(mode="json") for st in pending],
        "model": settings().ollama_model,
    }


@router.get("/tasks/{task_id}/detail")
def get_task_detail(task_id: int, s: Session = Depends(get_session)):
    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    return task_detail(s, t)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.post("/tasks/{task_id}/comments")
def add_comment(task_id: int, body: CommentIn, s: Session = Depends(get_session)):
    if s.get(Task, task_id) is None:
        raise HTTPException(404, "task not found")
    s.add(TaskComment(task_id=task_id, body=body.body.strip(), source="pc", intent="note"))
    s.commit()
    return task_detail(s, s.get(Task, task_id))


class VerifyIn(BaseModel):
    draft: TaskIn | None = None
    task_id: int | None = None
    patch: TaskPatch | None = None
    ai: bool = True


@router.post("/verify/task")
def verify(body: VerifyIn, s: Session = Depends(get_session)):
    if (body.draft is None) == (body.task_id is None):
        raise HTTPException(422, "send either `draft` (new task) or `task_id` + `patch` (edit)")
    try:
        out = verify_task(s, draft=body.draft, task_id=body.task_id, patch=body.patch, ai=body.ai)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    s.rollback()  # belt and braces: verification never leaves anything behind
    return out


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


@router.get("/chat")
def chat_history(limit: int = 60, s: Session = Depends(get_session)):
    rows = list(s.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(limit)))[::-1]
    return [{"id": m.id, "role": m.role, "content": m.content, "card": m.card, "created_at": m.created_at.isoformat()}
            for m in rows]


@router.post("/chat")
def chat_send(body: ChatIn, request: Request, s: Session = Depends(get_session)):
    from tempus.routers.strategy import _run

    def run_strategy(st: Strategy) -> dict:
        out = _run(request, s, st, {"strategy_id": st.id, "raw_input": st.raw_input})
        return {"waiting_for": out["waiting_for"]}

    try:
        replies = chat.handle(s, body.message.strip(), run_strategy)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return [{"id": m.id, "role": m.role, "content": m.content, "card": m.card, "created_at": m.created_at.isoformat()}
            for m in replies]


@router.get("/activity/day")
def activity_day(day: date | None = None):
    return activity.day(day or now_local().date())
