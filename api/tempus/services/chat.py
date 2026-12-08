"""Chat entry point: one message in, a typed card out. The model only routes and extracts;
the solver and the Draft -> Confirm -> Lock graph make every decision you then confirm."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import ChatMessage, Goal, Strategy
from tempus.schemas import TaskIn
from tempus.services.planner import now_local
from tempus.services.verify import verify_task

ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["plan", "task", "question"]},
        "title": {"type": "string"},
        "estimate_min": {"type": "integer"},
        "deadline": {"type": "string"},
        "hard_deadline": {"type": "boolean"},
        "cognitive_demand": {"type": "string", "enum": ["fresh_mind", "free_time"]},
        "time_windows": {"type": "string"},
        "goal": {"type": "string"},
        "answer": {"type": "string"},
    },
    "required": ["intent", "title", "estimate_min", "deadline", "hard_deadline", "cognitive_demand",
                 "time_windows", "goal", "answer"],
}
ROUTE_SYSTEM = """You route one chat message in a personal planner.
intent: "plan" = a goal or project with several steps (it will be negotiated step by step);
"task" = one concrete thing to schedule; "question" = anything else (answer it briefly in `answer`,
using only the context given; say so if the context does not contain it).
For a task fill: title, estimate_min (realistic focused minutes), deadline (ISO 8601 local time or ""),
hard_deadline (true only if missing it has real consequences), cognitive_demand, time_windows
(e.g. "Mon-Fri 18:00-21:00" only if stated, else ""), goal (a slug from the list or "").
Never invent deadlines or availability. JSON only."""


def _say(s: Session, content: str, card: dict | None = None) -> ChatMessage:
    msg = ChatMessage(role="assistant", content=content, card=card)
    s.add(msg)
    s.flush()
    return msg


def handle(s: Session, text: str, run_strategy) -> list[ChatMessage]:
    """run_strategy(strategy) -> dict starts the negotiation graph (injected by the router)."""
    s.add(ChatMessage(role="user", content=text))
    now = now_local()
    goals = list(s.scalars(select(Goal).where(Goal.status == "active")))
    context = "\n".join(f"- {g.slug}: {g.title}" for g in goals) or "- none yet"
    try:
        r = llm.complete_json("chat_route", ROUTE_SYSTEM, f"Now: {now:%A %Y-%m-%d %H:%M}\nGoals:\n{context}\n\nMessage: {text}",
                              ROUTE_SCHEMA)
    except llm.LlmUnavailable:
        return [_say(s, "The local model isn't running, so I can't read that right now. You can still add the "
                        "task with the form; the solver checks work without the model.")]

    if r["intent"] == "plan":
        st = Strategy(title=r["title"] or "Plan from chat", raw_input=text, source="chat", thread_id=f"chat-{uuid.uuid4()}")
        s.add(st)
        s.flush()
        state = run_strategy(st)
        return [_say(s, "Here's my draft. A few questions before I price the options:",
                     {"kind": "strategy", "strategy_id": st.id, "waiting_for": state.get("waiting_for")})]

    if r["intent"] == "task":
        deadline = None
        if r.get("deadline"):
            try:
                deadline = datetime.fromisoformat(r["deadline"])
                deadline = deadline if deadline.tzinfo else deadline.replace(tzinfo=now.tzinfo)
            except ValueError:
                deadline = None
        draft = {
            "title": r["title"] or text[:80], "estimate_min": max(5, min(600, int(r.get("estimate_min") or 30))),
            "tier": 1 if (deadline and r.get("hard_deadline")) else 2, "deadline": deadline.isoformat() if deadline else None,
            "cognitive_demand": r.get("cognitive_demand") or "free_time",
            "time_windows": r.get("time_windows") or None,
            "goal_slug": r["goal"] if r.get("goal") in {g.slug for g in goals} else None,
        }
        try:
            verification = verify_task(s, draft=TaskIn.model_validate(draft))
        except ValidationError as e:
            return [_say(s, f"I couldn't turn that into a valid task ({e.errors()[0]['msg']}). Try the form?")]
        return [_say(s, f"Draft task: {draft['title']}. Here's what locking it would do:",
                     {"kind": "task_verification", "draft": draft, "verification": verification})]

    return [_say(s, r.get("answer") or "I don't have enough context to answer that.")]
