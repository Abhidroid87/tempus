"""Endpoints the dashboard needs beyond the core API: one-call dashboard state, task detail,
comments, PC-model verification, chat, and the ActivityWatch Actual lane."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import graph
from tempus.config import settings
from tempus.routers.common import project_after_plan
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
        title, kind, area = t.title, "task", t.area
    else:
        a = s.get(Anchor, b.anchor_id)
        g = s.get(Goal, a.goal_id) if a.goal_id else None
        title, kind, area = a.title, "goal" if a.kind == "goal" else "routine", g.area if g else "other"
        return {**BlockOut.model_validate(b).model_dump(mode="json"), "title": title, "kind": kind, "area": area,
                "goal_slug": g.slug if g else None}
    return {**BlockOut.model_validate(b).model_dump(mode="json"), "title": title, "kind": kind, "area": area}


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
    from tempus.services import autosteps

    autosteps.split_legacy(t)  # older AI text out of your notes, into the suggestions
    goal = s.get(Goal, t.goal_id) if t.goal_id else None
    comments = s.scalars(select(TaskComment).where(TaskComment.task_id == t.id).order_by(TaskComment.created_at))
    upcoming = s.scalars(select(Block).where(Block.task_id == t.id, Block.status.in_(("planned", "active")))
                         .order_by(Block.start_at).limit(5))
    strategy = s.get(Strategy, t.strategy_id) if t.strategy_id else None
    return {
        **TaskOut.model_validate(t).model_dump(mode="json"),
        "goal": {"slug": goal.slug, "title": goal.title, "why": goal.why} if goal else None,
        "strategy": {"id": strategy.id, "title": strategy.title} if strategy else None,
        "comments": [{"id": c.id, "body": c.body, "source": c.source, "intent": c.intent, "options": c.options,
                      "change_set": c.change_set, "created_at": c.created_at.isoformat()} for c in comments],
        "context": {kk: vv for kk, vv in (t.context or {}).items() if not kk.startswith("_")},
        "ai": (t.context or {}).get("_ai"),
        "upcoming": [_block_out(s, b) for b in upcoming],
        "evidence": evidence(s, t),
        "vault_note": f"Tasks/{graph.safe(t.title)} (T{t.id})",
    }


class SkipIn(BaseModel):
    reason: str = "other"  # tired | busy | not_now | blocked | forgot | other
    note: str = ""
    task_id: int | None = None


@router.post("/blocks/{block_id}/skip")
def skip_block(block_id: int, body: SkipIn, s: Session = Depends(get_session)):
    """Not doing this block now, and why: the model answers in the task's conversation and the plan moves it."""
    from tempus.services import whys

    from tempus.services.planner import replan

    try:
        out = whys.record_reason(s, block_id=block_id or None, task_id=body.task_id, reason=body.reason, note=body.note)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    replan(s, trigger="manual", reason=f"not started now: {whys.label(body.reason)}")
    s.commit()
    project_after_plan(s)
    return out


class AppearanceIn(BaseModel):
    accent: str | None = None  # a preset name ("white", "mint", ...) or #rrggbb
    sky: dict | None = None  # {"lat": .., "lon": ..}
    clear_sky: bool = False


@router.get("/appearance")
def get_appearance(s: Session = Depends(get_session)):
    from tempus.services import appearance

    return appearance.get(s)


@router.put("/appearance")
def put_appearance(body: AppearanceIn, s: Session = Depends(get_session)):
    """Accent colour and sky location; the phone follows on its next sync."""
    from tempus.services import appearance

    try:
        out = appearance.save(s, body.accent, body.sky, body.clear_sky)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, str(e)) from e
    s.commit()
    return out


@router.get("/dashboard")
def dashboard(s: Session = Depends(get_session)):
    now = now_local()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    today = list(s.scalars(select(Block).where(Block.start_at < end, Block.end_at > start, Block.task_id.is_not(None),
                                               Block.status.not_in(("superseded",)))))
    planned_min = sum(minutes(b.end_at - b.start_at) for b in today if b.status != "preempted")
    done_min = sum(x.actual_min for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= start)))
    # a block started and never finished stops being "current" an hour after its end (it's over)
    active = s.scalar(select(Block).where(Block.status == "active", Block.end_at > now - timedelta(hours=1)).order_by(Block.start_at.desc()).limit(1))
    current = active or s.scalar(select(Block).where(Block.status == "planned", Block.start_at <= now, Block.end_at > now))
    # up next: the next distinct tasks and goal sessions (no routines; one entry per task, the soonest)
    routine_ids = set(s.scalars(select(Anchor.id).where(Anchor.kind == "routine")))
    nxt, seen = [], set()
    for b in s.scalars(select(Block).where(Block.status == "planned", Block.start_at > now,
                                           Block.start_at < now + timedelta(days=2)).order_by(Block.start_at)):
        key = ("t", b.task_id) if b.task_id else ("a", b.anchor_id)
        if b.anchor_id in routine_ids or key in seen or (current is not None and b.task_id and b.task_id == current.task_id):
            continue
        seen.add(key)
        nxt.append(b)
        if len(nxt) == 4:
            break
    focus = None
    if current and current.task_id:
        focus = task_detail(s, s.get(Task, current.task_id))
    elif current and current.anchor_id:
        a = s.get(Anchor, current.anchor_id)
        g = s.get(Goal, a.goal_id) if a.goal_id else None
        from tempus.services.converse import practice_for_goal

        focus = {"anchor": {"id": a.id, "title": a.title, "why": a.why, "kind": a.kind},
                 "goal": {"slug": g.slug, "title": g.title, "why": g.why} if g else None,
                 "practice": practice_for_goal(s, a.goal_id)}  # lessons you're working on, as subtasks
    goals = [{"slug": g.slug, "title": g.title, "kind": g.kind, "why": g.why, "area": g.area, "odds": goal_odds(s, g, now)}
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
        "vault_name": Path(settings().vault_host_path).name if settings().vault_host_path else "Tempus",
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


@router.post("/tasks/{task_id}/chat")
def task_chat(task_id: int, body: CommentIn, s: Session = Depends(get_session)):
    """Talk with the AI inside one task. It answers in context and asks for missing context one question
    at a time; any edit it suggests comes back as a change set to Apply (nothing changes silently)."""
    from tempus.services import taskchat

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    try:
        out = taskchat.reply(s, t, body.body, source="pc")
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return {**out, "task": task_detail(s, s.get(Task, task_id))}


class ApplyIn(BaseModel):
    comment_id: int
    rows: list[str] | None = None  # None = all rows
    discard: bool = False


@router.post("/tasks/{task_id}/chat/apply")
def task_chat_apply(task_id: int, body: ApplyIn, s: Session = Depends(get_session)):
    """Apply (or discard) the change set the AI proposed in the task chat, then replan if needed."""
    from tempus.services import taskchat
    from tempus.services.planner import replan

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    try:
        out = taskchat.apply_changes(s, t, body.comment_id, body.rows, body.discard)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    if out["replan"]:
        replan(s, trigger="manual", reason=f"task chat changes applied: {t.title}")
    s.commit()
    project_after_plan(s)
    return {**out, "task": task_detail(s, s.get(Task, task_id))}


class OptionIn(BaseModel):
    comment_id: int
    key: str


@router.post("/tasks/{task_id}/chat/option")
def task_chat_option(task_id: int, body: OptionIn, s: Session = Depends(get_session)):
    """Apply one of the options the AI offered in the task chat, then replan around it."""
    from tempus.services import taskchat
    from tempus.services.planner import replan

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    try:
        summary = taskchat.apply_option(s, t, body.comment_id, body.key)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    out = replan(s, trigger="manual", reason=f"task chat option: {summary}")
    nxt = next((c for c in sorted(out.chunks, key=lambda c: c.start) if c.task_id == t.id), None)
    s.commit()
    project_after_plan(s)
    return {"summary": summary, "next_block": nxt.start.isoformat() if nxt else None, "task": task_detail(s, s.get(Task, task_id))}


@router.get("/tasks/{task_id}/slots")
def task_slots(task_id: int, s: Session = Depends(get_session)):
    """Free slots that fit this task's next block (your usual hours, nothing planned there)."""
    from tempus.services import reschedule

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    return reschedule.slots(s, t, limit=6)


class RescheduleIn(BaseModel):
    start: datetime
    skip_goals: bool = True
    confirm: bool = False


@router.post("/tasks/{task_id}/reschedule")
def task_reschedule(task_id: int, body: RescheduleIn, s: Session = Depends(get_session)):
    """Move a task to a time you chose. Without confirm: only says what's in the way (nothing changes).
    With confirm: pins it there, skips overlapping goal sessions, and dominoes the rest."""
    from tempus.services import reschedule

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    start = body.start if body.start.tzinfo else body.start.replace(tzinfo=now_local().tzinfo)
    info = reschedule.check(s, t, start)
    if not body.confirm:
        return info
    try:
        out = reschedule.move(s, t, start, body.skip_goals)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    s.commit()
    project_after_plan(s)
    return {**info, **out}


@router.get("/ai/activity")
def ai_activity(limit: int = 30, s: Session = Depends(get_session)):
    """What the AI did on its own, newest first; unseen ones are its notifications."""
    from tempus.models import AiActivity

    rows = s.scalars(select(AiActivity).order_by(AiActivity.id.desc()).limit(max(1, min(limit, 200))))
    return [{"id": a.id, "kind": a.kind, "summary": a.summary, "task_id": a.task_id, "seen": a.seen,
             "created_at": a.created_at.isoformat()} for a in rows]


@router.post("/ai/activity/seen")
def ai_activity_seen(s: Session = Depends(get_session)):
    from sqlalchemy import update

    from tempus.models import AiActivity

    s.execute(update(AiActivity).where(AiActivity.seen.is_(False)).values(seen=True))
    s.commit()
    return {"ok": True}


@router.get("/ai/memory")
def ai_memory(s: Session = Depends(get_session)):
    """Everything the AI keeps about you, in one place: your profile summary and, per open task,
    what it learned in conversation."""
    from tempus.services import profile

    p = s.get(profile.Profile, 1)
    tasks = s.scalars(select(Task).where(Task.status.not_in(("done", "dropped"))).order_by(Task.id))
    from tempus.models import Memory
    from tempus.services import experiments

    return {"profile": p.summary if p else {},
            "tasks": [{"id": t.id, "title": t.title, "context": {k: v for k, v in t.context.items() if not k.startswith("_")}}
                      for t in tasks if any(not k.startswith("_") for k in (t.context or {}))],
            "experiments": experiments.history(s),
            "memories": [m.text for m in s.scalars(select(Memory).order_by(Memory.id.desc()).limit(30))]}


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

    try:
        replies = chat.handle(s, body.message.strip(), _strategy_runner(request, s))
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return [{"id": m.id, "role": m.role, "content": m.content, "card": m.card, "created_at": m.created_at.isoformat()}
            for m in replies]


def _strategy_runner(request: Request, s: Session):
    """Draft a plan, then answer its standard questions with what the conversation already settled,
    so you go straight to the priced options instead of a form."""
    from langgraph.types import Command

    from tempus.routers.strategy import _run

    def run(st: Strategy, answers: dict | None = None) -> dict:
        out = _run(request, s, st, {"strategy_id": st.id, "raw_input": st.raw_input})
        if answers is not None and out["waiting_for"]:
            qs = out["waiting_for"].get("questions") or []
            full = {q["key"]: answers.get(q["key"], q.get("default") or "") for q in qs}
            out = _run(request, s, st, Command(resume=full))
        return {"waiting_for": out["waiting_for"]}
    return run


class ProposalIn(BaseModel):
    proposal: dict
    accept: bool = True


@router.post("/chat/proposal")
def chat_proposal(body: ProposalIn, request: Request, s: Session = Depends(get_session)):
    """Confirm (or decline) what the conversation proposed: a goal + slot, a lesson, a task or a plan."""
    try:
        msg = chat.apply_proposal(s, body.proposal, body.accept, _strategy_runner(request, s))
    except (KeyError, ValueError) as e:
        raise HTTPException(422, f"bad proposal: {e}") from e
    s.commit()
    project_after_plan(s)
    return [{"id": msg.id, "role": msg.role, "content": msg.content, "card": msg.card, "created_at": msg.created_at.isoformat()}]


class DraftIn(BaseModel):
    proposal: dict
    granularity: Literal["coarse", "normal", "fine"] = "normal"


@router.post("/chat/draft/steps")
def draft_steps(body: DraftIn, s: Session = Depends(get_session)):
    """Re-cut a draft's steps coarser or finer (nothing is saved)."""
    from tempus.services import converse

    try:
        return {"steps": converse.regenerate_steps(s, body.proposal, body.granularity)}
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e


@router.post("/chat/draft/preview")
def draft_preview(body: DraftIn, s: Session = Depends(get_session)):
    """Where an edited draft would land (dry-run solver, nothing saved)."""
    from tempus.services import converse

    out = converse.preview(s, body.proposal)
    s.rollback()
    return {"preview": out}


@router.get("/nudges/current")
def nudge_current(s: Session = Depends(get_session)):
    from tempus.services import detectors

    out = detectors.as_dict(detectors.current(s))
    s.commit()
    return {"nudge": out}


class NudgeIn(BaseModel):
    action: Literal["accepted", "not_now", "wrong", "muted"]


@router.post("/nudges/{nudge_id}")
def nudge_answer(nudge_id: int, body: NudgeIn, s: Session = Depends(get_session)):
    from tempus.services import detectors

    try:
        n = detectors.answer(s, nudge_id, body.action)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    s.commit()
    return detectors.as_dict(n)


class UseIn(BaseModel):
    index: int = Field(ge=0, le=5)


@router.post("/nudges/{nudge_id}/use")
def nudge_use(nudge_id: int, body: UseIn, s: Session = Depends(get_session)):
    """Take one of a free-time nudge's ideas: it lands in that gap, then the plan follows."""
    from tempus.models import Nudge
    from tempus.services.freetime import accept
    from tempus.services.planner import replan
    from tempus.services.taskchat import log

    n = s.get(Nudge, nudge_id)
    if n is None or n.kind not in ("freetime", "coach", "checkin") or body.index >= len(n.suggestions or []):
        raise HTTPException(404, "suggestion not found")
    pick = n.suggestions[body.index]
    out = accept(s, max(n.gap_start, now_local()), pick)
    n.status = "accepted"
    log(s, "planned", f"Using your free time {n.gap_start:%H:%M}–{n.gap_end:%H:%M} for “{pick['title']}” (you chose it)",
        out.get("task_id"))
    replan(s, trigger="manual", reason="free-time suggestion accepted")
    s.commit()
    project_after_plan(s)
    return out


@router.get("/detectors")
def detector_settings(s: Session = Depends(get_session)):
    from tempus.services import detectors

    out = [{"kind": p.kind, "enabled": p.enabled, "sensitivity": p.sensitivity} for p in detectors.prefs(s).values()]
    s.commit()
    return out


class DetectorIn(BaseModel):
    enabled: bool | None = None
    sensitivity: float | None = Field(None, ge=0.5, le=3.0)


@router.put("/detectors/{kind}")
def detector_update(kind: Literal["avoidance", "drift"], body: DetectorIn, s: Session = Depends(get_session)):
    from tempus.services import detectors

    p = detectors.prefs(s)[kind]
    if body.enabled is not None:
        p.enabled = body.enabled
    if body.sensitivity is not None:
        p.sensitivity = body.sensitivity
    s.commit()
    return {"kind": p.kind, "enabled": p.enabled, "sensitivity": p.sensitivity}


@router.get("/tasks/board")
def task_board(s: Session = Depends(get_session)):
    """All tasks as tiles, by lane: now (running/scheduled today), next (scheduled later), later (no slot
    yet), waiting (something blocks it), done (this week). Each tile: progress, next block, one flag."""
    from sqlalchemy import func

    now = now_local()
    end_today = now.replace(hour=23, minute=59)
    nxt = {}
    for b in s.scalars(select(Block).where(Block.task_id.is_not(None), Block.status.in_(("planned", "active")))
                       .order_by(Block.start_at)):
        nxt.setdefault(b.task_id, b)
    defers = dict(s.execute(select(TaskComment.task_id, func.count()).where(TaskComment.intent == "defer",
                                                                             TaskComment.source != "ai")
                            .group_by(TaskComment.task_id)).all())
    from tempus.services import goalchat
    from tempus.services.converse import practice_for_goal

    lanes: dict[str, list] = {"now": [], "next": [], "later": [], "waiting": [], "done": [], "goals": []}
    for g in s.scalars(select(Goal).where(Goal.kind == "habit").order_by(Goal.status, Goal.id)):
        sl = goalchat._slot_dict(goalchat.slot(s, g))
        lanes["goals"].append({"slug": g.slug, "title": g.title, "why": g.why, "area": g.area, "status": g.status,
                               "slot": sl, "next_slot": goalchat.next_slot_text(s, g), "lessons": len(practice_for_goal(s, g.id)),
                               "odds": goal_odds(s, g, now)["p_hit_target"]})
    week = now - timedelta(days=7)
    for t in s.scalars(select(Task).where(Task.practice.is_(False)).order_by(Task.tier, Task.importance.desc(), Task.id)):
        b = nxt.get(t.id)
        steps = t.checklist or []
        tile = {**TaskOut.model_validate(t).model_dump(mode="json"),
                "steps_done": sum(1 for c in steps if c.get("done")), "steps": len(steps),
                "next_block": _block_out(s, b) if b else None,
                "flag": (f"Postponed {defers[t.id]}×" if defers.get(t.id, 0) >= 2 else
                         (f"Waiting: {t.context['blocker']}" if (t.context or {}).get("blocker") else
                          ("Overdue" if t.deadline and t.deadline < now and t.status not in ("done", "dropped") else None)))}
        if t.status == "done":
            if (t.completed_at or now) >= week:
                lanes["done"].append(tile)
        elif t.status == "dropped":
            continue
        elif (t.context or {}).get("blocker"):
            lanes["waiting"].append(tile)
        elif b is not None and (b.status == "active" or b.start_at <= end_today):
            lanes["now"].append(tile)
        elif b is not None:
            lanes["next"].append(tile)
        else:
            lanes["later"].append(tile)
    return lanes


@router.get("/tasks/history")
def task_history(s: Session = Depends(get_session)):
    """Finished and dropped tasks, newest first (older than 3 months they're compacted, 6 months removed;
    what Tempus learned from them stays in its memory)."""
    from tempus.models import Memory

    rows = s.scalars(select(Task).where(Task.status.in_(("done", "dropped"))).order_by(Task.completed_at.desc().nulls_last()).limit(200))
    return {"tasks": [{**TaskOut.model_validate(t).model_dump(mode="json"), "completed_at": t.completed_at.isoformat() if t.completed_at else None,
                       "outcome": (t.context or {}).get("_outcome")} for t in rows],
            "memories": [{"text": m.text, "area": m.area, "created_at": m.created_at.isoformat()}
                         for m in s.scalars(select(Memory).order_by(Memory.id.desc()).limit(50))]}


class InterviewIn(BaseModel):
    transcript: list[dict] = []
    finish: bool = False


@router.post("/profile/reset")
def reset_profile(s: Session = Depends(get_session)):
    from tempus.services import profile

    profile.reset(s)
    s.commit()
    return {"reset": True}


@router.post("/profile/interview")
def profile_interview(body: InterviewIn, s: Session = Depends(get_session)):
    """Adaptive profile interview: the model picks the next question from your answers so far.
    `finish` (or the model deciding it knows enough) saves and summarises the conversation."""
    from tempus.services import profile

    turns = [{"q": str(t.get("q", ""))[:500], "a": str(t.get("a", ""))[:2000]} for t in body.transcript if t.get("a")]
    nxt = {"done": True, "question": ""} if body.finish else profile.next_question(s, turns)
    out: dict = {"question": nxt["question"], "done": nxt["done"], "offline": nxt.get("offline", False)}
    if nxt["done"] and turns:
        p = profile.save_transcript(s, turns)
        s.commit()
        out["summary"] = p.summary
    return out


def _goal(s: Session, slug: str) -> Goal:
    g = s.scalar(select(Goal).where(Goal.slug == slug))
    if g is None:
        raise HTTPException(404, "goal not found")
    return g


@router.get("/goals/{slug}/detail")
def goal_detail(slug: str, s: Session = Depends(get_session)):
    from tempus.services import goalchat

    return goalchat.detail(s, _goal(s, slug))


class GoalPatch(BaseModel):
    title: str | None = None
    why: str | None = None
    area: Literal["work", "learning", "health", "home", "money", "people", "other"] | None = None
    start: str | None = None  # "06:00", "6 am"
    minutes: int | None = Field(None, ge=10, le=240)
    days: list[str] | None = None
    status: Literal["active", "paused"] | None = None


@router.patch("/goals/{slug}")
def goal_update(slug: str, body: GoalPatch, s: Session = Depends(get_session)):
    """Edit a goal and its recurring slot directly from its page; the plan follows."""
    from tempus.services import goalchat
    from tempus.services.planner import replan

    g = _goal(s, slug)
    try:
        changed = goalchat.update(s, g, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if changed:
        replan(s, trigger="manual", reason=f"goal {slug} edited")
    s.commit()
    project_after_plan(s)
    return goalchat.detail(s, g)


@router.post("/goals/{slug}/chat")
def goal_chat(slug: str, body: CommentIn, s: Session = Depends(get_session)):
    """Talk with the AI about this goal only; slot or lesson changes come back as a change set to Apply."""
    from tempus.services import goalchat

    g = _goal(s, slug)
    try:
        out = goalchat.reply(s, g, body.body)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return {**out, "goal": goalchat.detail(s, g)}


@router.post("/goals/{slug}/chat/apply")
def goal_chat_apply(slug: str, body: ApplyIn, s: Session = Depends(get_session)):
    from tempus.services import goalchat
    from tempus.services.planner import replan

    g = _goal(s, slug)
    try:
        out = goalchat.apply_changes(s, g, body.comment_id, body.rows, body.discard)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    if out["applied"]:
        replan(s, trigger="manual", reason=f"goal chat changes applied: {g.title}")
    s.commit()
    project_after_plan(s)
    return {**out, "goal": goalchat.detail(s, g)}


@router.get("/goals/{slug}/practice")
def goal_practice(slug: str, s: Session = Depends(get_session)):
    from tempus.services.converse import practice_for_goal

    g = s.scalar(select(Goal).where(Goal.slug == slug))
    if g is None:
        raise HTTPException(404, "goal not found")
    return practice_for_goal(s, g.id)


class PracticeNoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)
    done: bool = False


@router.post("/practice/{task_id}/note")
def practice_note(task_id: int, body: PracticeNoteIn, s: Session = Depends(get_session)):
    """After a goal slot: how the lesson went. Kept on the item (and in the goal's journal); done closes it."""
    from tempus.models import TaskComment
    from tempus.services import journal

    t = s.get(Task, task_id)
    if t is None or not t.practice:
        raise HTTPException(404, "practice item not found")
    today = now_local().date()
    if body.note.strip():
        s.add(TaskComment(task_id=t.id, body=body.note.strip(), source="pc", intent="practice"))
        t.notes = (t.notes + "\n" if t.notes else "") + f"{today:%d %b}: {body.note.strip()}"
    if body.done:
        t.status, t.remaining_min = "done", 0
    s.flush()
    g = s.get(Goal, t.goal_id)
    try:
        did = f"{t.title}: {body.note.strip() or 'practised'}" + (" (done)" if body.done else "")
        journal.append_journal(s, g.slug, today, did, "" if body.done else f"Keep working on {t.title}")
    except OSError:
        pass
    s.commit()
    return {"id": t.id, "status": t.status, "notes": t.notes}


@router.get("/activity/day")
def activity_day(day: date | None = None):
    return activity.day(day or now_local().date())


@router.post("/chat/task")
def chat_task(body: dict, s: Session = Depends(get_session)):
    """Answers from a task_questions card -> verification card (nothing is scheduled yet)."""
    msg = chat.answer_task(s, body.get("draft") or {})
    s.commit()
    return [{"id": msg.id, "role": msg.role, "content": msg.content, "card": msg.card, "created_at": msg.created_at.isoformat()}]


class ProfileIn(BaseModel):
    answers: dict[str, str]


@router.get("/profile")
def get_profile(s: Session = Depends(get_session)):
    from tempus.services import profile

    p = s.get(profile.Profile, 1)
    return {"questions": profile.QUESTIONS, "answers": p.answers if p else {}, "summary": p.summary if p else {},
            "complete": bool(p and p.summary and not p.summary.get("pending"))}


@router.put("/profile")
def put_profile(body: ProfileIn, s: Session = Depends(get_session)):
    from tempus.services import profile

    p = profile.save_answers(s, body.answers)
    s.commit()
    return {"questions": profile.QUESTIONS, "answers": p.answers, "summary": p.summary,
            "complete": not p.summary.get("pending")}


class ChangeIn(BaseModel):
    action: Literal["drop", "defer"]
    kind: Literal["task", "plan"]
    id: int
    reason: str = Field(min_length=1, max_length=200)
    note: str = ""
    until: str = ""


@router.post("/chat/change")
def chat_change(body: ChangeIn, s: Session = Depends(get_session)):
    """Confirmed drop/postpone from a change_confirm card: applies it, keeps your reason, replans."""
    try:
        msg = chat.apply_change(s, body.action, body.kind, body.id, body.reason, body.note, body.until)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    s.commit()
    project_after_plan(s)
    return [{"id": msg.id, "role": msg.role, "content": msg.content, "card": msg.card, "created_at": msg.created_at.isoformat()}]


@router.get("/suggestions/free-time")
def free_time(s: Session = Depends(get_session)):
    from tempus.services.freetime import free_time as find

    return find(s)


class AlternativeIn(BaseModel):
    action: Literal["drop", "defer"]
    task_id: int
    key: Literal["split", "peak", "lighter"]
    reason: str = ""


@router.post("/chat/alternative")
def chat_alternative(body: AlternativeIn, s: Session = Depends(get_session)):
    try:
        msg = chat.apply_alternative(s, body.action, body.task_id, body.key, body.reason)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    s.commit()
    project_after_plan(s)
    return [{"id": msg.id, "role": msg.role, "content": msg.content, "card": msg.card, "created_at": msg.created_at.isoformat()}]


@router.get("/tasks/{task_id}/patterns")
def task_patterns(task_id: int, action: str = "pause", coach: bool = False, s: Session = Depends(get_session)):
    """Track record shown before pausing (instant, no model call unless coach=true)."""
    from tempus.services import patterns

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    return patterns.check(s, t, action, coach=coach)
