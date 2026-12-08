"""Draft -> Confirm -> Lock. Nothing reaches the schedule until you confirm an option."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import graph
from tempus.db import get_session
from tempus.llm import LlmUnavailable
from tempus.models import Strategy
from tempus.routers.common import project_after_plan
from tempus.schemas import AnswerIn, ConfirmIn, StrategyIn, StrategyOut

router = APIRouter(prefix="/v1/strategies", tags=["strategy"])


def _get(s: Session, sid: int) -> Strategy:
    st = s.get(Strategy, sid)
    if st is None:
        raise HTTPException(404, "strategy not found")
    return st


def _run(request: Request, s: Session, st: Strategy, payload) -> dict:
    flow = request.app.state.strategy_graph
    config = {"configurable": {"thread_id": st.thread_id, "session": s}}
    try:
        state = flow.invoke(payload, config)
    except LlmUnavailable as e:
        s.rollback()
        raise HTTPException(503, f"local model unavailable: {e}. Is `tempus up` done and Ollama running?") from e
    pending = state.get("__interrupt__")
    s.commit()
    try:
        graph.project_decision(s, st)
        s.commit()
    except OSError:
        s.rollback()
    result = state.get("result")
    if st.status == "locked":
        project_after_plan(s)
        from tempus.services import dayfill

        result = {**(result or {}), "day_fill": dayfill.propose(s)}  # proposal only; you confirm it
        s.rollback()
    return {"strategy": StrategyOut.model_validate(st), "waiting_for": pending[0].value if pending else None,
            "result": result}


@router.post("")
def create(body: StrategyIn, request: Request, s: Session = Depends(get_session)):
    st = Strategy(title=body.title, raw_input=body.raw_input, source="api", thread_id=f"api-{uuid.uuid4()}")
    s.add(st)
    s.commit()
    if not body.start:
        return {"strategy": StrategyOut.model_validate(st), "waiting_for": None, "result": None}
    return _run(request, s, st, {"strategy_id": st.id, "raw_input": st.raw_input})


@router.get("", response_model=list[StrategyOut])
def list_strategies(status: str | None = None, s: Session = Depends(get_session)):
    q = select(Strategy).order_by(Strategy.id.desc())
    q = q.where(Strategy.status == status) if status else q.where(Strategy.status.not_in(("locked", "rejected")))
    return s.scalars(q).all()


@router.get("/{sid}")
def get_strategy(sid: int, request: Request, s: Session = Depends(get_session)):
    st = _get(s, sid)
    snap = request.app.state.strategy_graph.get_state({"configurable": {"thread_id": st.thread_id}})
    waiting = snap.tasks[0].interrupts[0].value if snap.tasks and snap.tasks[0].interrupts else None
    return {"strategy": StrategyOut.model_validate(st), "waiting_for": waiting}


@router.post("/{sid}/start")
def start(sid: int, request: Request, s: Session = Depends(get_session)):
    st = _get(s, sid)
    if st.status != "pending_strategy":
        raise HTTPException(409, f"strategy is {st.status}")
    return _run(request, s, st, {"strategy_id": st.id, "raw_input": st.raw_input})


@router.post("/{sid}/answer")
def answer(sid: int, body: AnswerIn, request: Request, s: Session = Depends(get_session)):
    st = _get(s, sid)
    if st.status != "negotiating":
        raise HTTPException(409, f"strategy is {st.status}, not waiting for answers")
    return _run(request, s, st, Command(resume=body.answers))


@router.post("/{sid}/confirm")
def confirm(sid: int, body: ConfirmIn, request: Request, s: Session = Depends(get_session)):
    st = _get(s, sid)
    if st.status != "awaiting_confirmation":
        raise HTTPException(409, f"strategy is {st.status}, not waiting for confirmation")
    return _run(request, s, st, Command(resume=body.model_dump(exclude_none=True)))
