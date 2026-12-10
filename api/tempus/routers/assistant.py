"""The assistant's API: chat sessions, the About me document, the skills (and their background checks)
and the live event stream. Contract for the web UI: web/AGENTS.md."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.db import get_session
from tempus.llm import LlmUnavailable
from tempus.models import Block, ChatMessage, ChatSession, Goal, Strategy, Task
from tempus.routers.common import project_after_plan
from tempus.services import agent
from tempus.services import profile as prof
from tempus.services.planner import now_local

router = APIRouter(prefix="/v1", tags=["assistant"])
Mode = Literal["auto", "ask"]


def _msg(m: ChatMessage) -> dict:
    card = dict(m.card) if m.card else None
    if card:
        card.pop("undo", None)  # server-side bookkeeping
    return {"id": m.id, "session_id": m.session_id, "role": m.role, "content": m.content, "card": card,
            "created_at": m.created_at.isoformat() if m.created_at else None}


def _session(s: Session, cs: ChatSession, with_messages: bool = False) -> dict:
    out = {"id": cs.id, "title": cs.title, "focus_kind": cs.focus_kind, "focus_id": cs.focus_id,
           "focus_label": agent.focus_label(s, cs), "focus_slug": agent.focus_slug(s, cs), "status": cs.status, "summary": cs.summary,
           "pending": len((cs.draft or {}).get("actions") or []),
           "updated_at": cs.updated_at.isoformat() if cs.updated_at else None}
    if with_messages:
        out["messages"] = [_msg(m) for m in agent.messages(s, cs)]
    return out


def _get(s: Session, sid: int) -> ChatSession:
    cs = s.get(ChatSession, sid)
    if cs is None:
        raise HTTPException(404, "chat not found")
    return cs


# ------------------------------------------------------------------ sessions
@router.get("/chat/sessions")
def list_sessions(status: str = "open", limit: int = 50, s: Session = Depends(get_session)):
    q = select(ChatSession).order_by(ChatSession.updated_at.desc()).limit(limit)
    if status != "all":
        q = q.where(ChatSession.status == status)
    return [_session(s, cs) for cs in s.scalars(q)]


class SessionIn(BaseModel):
    focus_kind: Literal["general", "task", "goal", "plan", "day", "new_task"] = "general"
    focus_id: int | None = None
    title: str | None = Field(None, max_length=80)


@router.post("/chat/sessions")
def create_session(body: SessionIn, s: Session = Depends(get_session)):
    """Start a conversation about something. Tasks, goals and plans reuse their one session."""
    if body.focus_kind in ("task", "goal", "plan") and not body.focus_id:
        raise HTTPException(422, f"{body.focus_kind} needs focus_id")
    model = {"task": Task, "goal": Goal, "plan": Strategy}.get(body.focus_kind)
    if model and s.get(model, body.focus_id) is None:
        raise HTTPException(404, f"{body.focus_kind} not found")
    cs = agent.open_session(s, body.focus_kind, body.focus_id, body.title)
    s.commit()
    return _session(s, cs, with_messages=True)


@router.get("/chat/sessions/{sid}")
def get_session_(sid: int, s: Session = Depends(get_session)):
    return _session(s, _get(s, sid), with_messages=True)


class SessionPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=80)
    status: Literal["open", "archived"] | None = None


@router.patch("/chat/sessions/{sid}")
def patch_session(sid: int, body: SessionPatch, s: Session = Depends(get_session)):
    cs = _get(s, sid)
    if body.title:
        cs.title = body.title
    if body.status:
        cs.status = body.status
    s.commit()
    return _session(s, cs)


@router.delete("/chat/sessions/{sid}")
def delete_session(sid: int, s: Session = Depends(get_session)):
    s.delete(_get(s, sid))
    s.commit()
    return {"deleted": sid}


class SendIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    mode: Mode = "auto"


def _steps_later(bg: BackgroundTasks, msgs: list[ChatMessage]) -> None:
    """Tasks the chat created or changed get steps on their own, after the reply (services/autosteps.py)."""
    from tempus.services import autosteps

    for m in msgs:
        card = m.card or {}
        for a in card.get("actions") or [] if card.get("status") == "applied" else []:
            if a.get("task_id") and a["op"] in ("create_task", "move_task", "update_task"):
                bg.add_task(autosteps.run_detached, a["task_id"])


@router.post("/chat/sessions/{sid}/messages")
def send(sid: int, body: SendIn, bg: BackgroundTasks, s: Session = Depends(get_session)):
    cs = _get(s, sid)
    try:
        out = agent.turn(s, cs, body.message.strip(), body.mode)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    project_after_plan(s)
    _steps_later(bg, out)
    return {"session": _session(s, cs), "messages": [_msg(m) for m in out]}


@router.post("/chat/sessions/{sid}/apply")
def apply_draft(sid: int, bg: BackgroundTasks, s: Session = Depends(get_session)):
    """"Ask first" mode: carry out the pending changes of this chat."""
    cs = _get(s, sid)
    actions = (cs.draft or {}).get("actions") or []
    if not actions:
        raise HTTPException(409, "nothing pending")
    for m in s.scalars(select(ChatMessage).where(ChatMessage.session_id == cs.id)):
        if m.card and m.card.get("kind") == "changes" and m.card.get("status") == "pending":
            m.card = {**m.card, "status": "superseded"}
    msg = agent.apply(s, cs, actions)
    s.commit()
    project_after_plan(s)
    _steps_later(bg, [msg])
    return {"session": _session(s, cs), "messages": [_msg(msg)]}


@router.post("/chat/sessions/{sid}/discard")
def discard_draft(sid: int, s: Session = Depends(get_session)):
    cs = _get(s, sid)
    cs.draft = None
    msg = agent._say(s, cs, "Okay, nothing changed.")
    s.commit()
    return {"session": _session(s, cs), "messages": [_msg(msg)]}


class RemoveIn(BaseModel):
    action_id: str


@router.post("/chat/sessions/{sid}/pending/remove")
def remove_pending(sid: int, body: RemoveIn, s: Session = Depends(get_session)):
    """Take one item out of the pending changes (the × on a change card)."""
    cs = _get(s, sid)
    actions = [a for a in (cs.draft or {}).get("actions") or [] if a.get("id") != body.action_id]
    cs.draft = {"actions": actions} if actions else None
    lines = agent.preview(s, actions) if actions else []
    msg = agent._say(s, cs, "Updated the pending changes." if actions else "Nothing pending now.",
                     {"kind": "changes", "status": "pending", "lines": lines, "actions": actions} if actions else None)
    s.commit()
    return {"session": _session(s, cs), "messages": [_msg(msg)]}


@router.post("/chat/messages/{mid}/undo")
def undo(mid: int, s: Session = Depends(get_session)):
    m = s.get(ChatMessage, mid)
    if m is None or m.session_id is None:
        raise HTTPException(404, "message not found")
    cs = _get(s, m.session_id)
    try:
        out = agent.undo(s, cs, m)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    s.commit()
    project_after_plan(s)
    return {"session": _session(s, cs), "messages": [_msg(m), _msg(out)]}


class ChooseIn(BaseModel):
    kind: Literal["task", "new"]
    id: int | None = None
    mode: Mode = "auto"


@router.post("/chat/messages/{mid}/choose")
def choose(mid: int, body: ChooseIn, s: Session = Depends(get_session)):
    """Answer to "Are you talking about…?"."""
    m = s.get(ChatMessage, mid)
    if m is None or m.session_id is None:
        raise HTTPException(404, "message not found")
    cs = _get(s, m.session_id)
    try:
        out = agent.choose(s, cs, m, body.kind, body.id, body.mode)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    project_after_plan(s)
    return {"session": _session(s, cs), "messages": [_msg(x) for x in out]}


@router.get("/chat/focus-options")
def focus_options(s: Session = Depends(get_session)):
    """What a new chat can be about: scheduled tasks (soonest first), other open tasks, goals, plans."""
    now = now_local()
    nxt = dict(s.execute(select(Block.task_id, func.min(Block.start_at)).where(
        Block.task_id.is_not(None), Block.status.in_(("planned", "active")), Block.end_at > now).group_by(Block.task_id)).all())
    tasks = list(s.scalars(select(Task).where(Task.status.not_in(("done", "dropped")), Task.practice.is_(False))))
    tasks.sort(key=lambda t: (nxt.get(t.id) is None, nxt.get(t.id) or now))
    return {
        "tasks": [{"id": t.id, "title": t.title, "area": t.area, "next_at": nxt[t.id].isoformat() if t.id in nxt else None,
                   "minutes": t.remaining_min} for t in tasks[:40]],
        "goals": [{"id": g.id, "title": g.title, "area": g.area}
                  for g in s.scalars(select(Goal).where(Goal.status == "active", Goal.kind == "habit"))],
        "plans": [{"id": st.id, "title": st.title, "status": st.status}
                  for st in s.scalars(select(Strategy).where(Strategy.status.not_in(("rejected",))).order_by(Strategy.id.desc()).limit(10))],
    }


# ------------------------------------------------------------------ About me
@router.get("/profile/doc")
def get_doc(s: Session = Depends(get_session)):
    p = prof.get(s)
    s.commit()
    return {"doc": p.doc or "", "sections": prof.SECTIONS, "interview_done": p.interview_done,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


class DocIn(BaseModel):
    doc: str = Field(max_length=20000)


@router.put("/profile/doc")
def put_doc(body: DocIn, s: Session = Depends(get_session)):
    p = prof.set_doc(s, body.doc)
    s.commit()
    return {"doc": p.doc, "sections": prof.SECTIONS, "interview_done": p.interview_done}


@router.post("/profile/interview/skip")
def skip_interview(s: Session = Depends(get_session)):
    """Asked once: skipping counts as asked (you can still run it from the Profile page)."""
    p = prof.get(s)
    p.interview_done = True
    s.commit()
    return {"interview_done": True}


# ------------------------------------------------------------------ skills
@router.get("/ai/skills")
def skills_list():
    from tempus import skills

    return [{"key": k.key, "name": k.name, "reads": k.reads, "writes": k.writes, "ops": list(k.ops),
             "background_check": k.check is not None} for k in skills.registry()]


@router.get("/ai/skills/{key}/read")
def skill_read(key: str, s: Session = Depends(get_session)):
    """What one skill sees right now (the same text the assistant gets), for n8n and debugging."""
    from tempus import skills

    sk = skills.get(key)
    if sk is None:
        raise HTTPException(404, "no such skill")
    return {"skill": key, "reads": sk.reads, "facts": sk.read(s, ChatSession(focus_kind="general"))}


@router.post("/ai/skills/{key}/check")
def skill_check(key: str, s: Session = Depends(get_session)):
    """Run one skill's background check (n8n calls these on a schedule)."""
    from tempus import skills

    sk = skills.get(key)
    if sk is None or sk.check is None:
        raise HTTPException(404, "no such background check")
    try:
        out = sk.check(s)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return {"skill": key, **out}


# ------------------------------------------------------------------ live
@router.get("/events")
def events(after: int = 0):
    """Server-sent events: `data: <version>` whenever anything changes (a comment line every 20 s
    keeps the connection open). Read it with fetch() so the X-Tempus-Key header can be sent."""
    from tempus.services import live

    def stream():
        seen = after
        yield f"data: {live.version()}\n\n"
        while True:
            v = live.wait(seen, 20.0)
            if v > seen:
                seen = v
                yield f"data: {v}\n\n"
            else:
                yield ": ping\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ playbook
@router.get("/playbook")
def playbook_get(s: Session = Depends(get_session)):
    from tempus.services import playbook

    out = playbook.overview(s)
    s.commit()
    return out


class PlayIn(BaseModel):
    status: Literal["active", "off", "declined"]


@router.patch("/playbook/{key}")
def playbook_set(key: str, body: PlayIn, s: Session = Depends(get_session)):
    """Approve a proposed technique (active), switch one off, or decline a proposal."""
    from tempus.services import playbook

    try:
        playbook.set_status(s, key, body.status)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    s.commit()
    return playbook.overview(s)


class TodayIn(BaseModel):
    answer: Literal["ok", "not_today", "not_for_me"]


@router.post("/playbook/today")
def playbook_today(body: TodayIn, s: Session = Depends(get_session)):
    """Your answer to today's experiment: Sounds good / Not today (no score) / Not for me."""
    from tempus.services import playbook

    try:
        playbook.answer_today(s, body.answer)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    s.commit()
    project_after_plan(s)
    return playbook.overview(s)


@router.post("/playbook/research")
def playbook_research(s: Session = Depends(get_session)):
    """Look for new techniques (needs the private search engine: tempus up --research)."""
    from tempus.services import research

    try:
        out = research.discover(s)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return out


@router.post("/tasks/{task_id}/research")
def research_task(task_id: int, s: Session = Depends(get_session)):
    """Look up evidence-based ways to do this task well (tips with sources, shown in "Tempus suggests")."""
    from tempus.services import research

    t = s.get(Task, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    try:
        out = research.for_task(s, t)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return out


@router.post("/catchup")
def catchup_now():
    """Settle what happened while the PC was off and re-plan (also runs at start-up)."""
    from tempus.services import catchup

    return catchup.run()


@router.get("/live/status")
def live_status():
    from tempus import relay
    from tempus.services import live, realtime

    return {"version": live.version(), "relay": relay.enabled(), "listening": realtime.mode(), "realtime": realtime.state}
