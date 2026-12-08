"""Chat entry point: one message in, a typed card out. The model only routes and extracts;
the solver and the Draft -> Confirm -> Lock graph make every decision you then confirm."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import ChatMessage, Goal, Strategy, Task, TaskComment
from tempus.schemas import TaskIn
from tempus.services.planner import now_local
from tempus.services.profile import availability as profile_availability
from tempus.services.profile import context as profile_context
from tempus.services.verify import verify_task

ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["plan", "task", "drop", "defer", "question"]},
        "target": {"type": "string"},
        "until": {"type": "string"},
        "title": {"type": "string"},
        "estimate_min": {"type": "integer"},
        "deadline": {"type": "string"},
        "hard_deadline": {"type": "boolean"},
        "cognitive_demand": {"type": "string", "enum": ["fresh_mind", "free_time"]},
        "time_windows": {"type": "string"},
        "goal": {"type": "string"},
        "why": {"type": "string"},
        "answer": {"type": "string"},
    },
    "required": ["intent", "target", "until", "title", "estimate_min", "deadline", "hard_deadline", "cognitive_demand",
                 "time_windows", "goal", "why", "answer"],
}
ROUTE_SYSTEM = """You route one chat message in a personal planner.
intent: "plan" = a goal or project with several steps (it will be negotiated step by step);
"task" = one concrete thing to schedule; "drop" = they want to remove, cancel or stop an existing task or plan
(put its name in `target`); "defer" = postpone an existing task or plan (name in `target`, `until` = YYYY-MM-DD if a
day is given, else ""); "question" = anything else (answer it briefly in `answer`,
using only the context given; say so if the context does not contain it).
For a task fill: title, estimate_min (realistic focused minutes), deadline (ISO 8601 local time or ""),
hard_deadline (true only if missing it has real consequences), cognitive_demand, time_windows
(e.g. "Mon-Fri 18:00-21:00" only if stated, else ""), goal (a slug from the list or ""), why (one short line
tying it to what the person wants, using the profile if given, else "").
Never invent deadlines or availability. JSON only."""


def _say(s: Session, content: str, card: dict | None = None) -> ChatMessage:
    msg = ChatMessage(role="assistant", content=content, card=card)
    s.add(msg)
    s.flush()
    return msg


def handle(s: Session, text: str, run_strategy) -> list[ChatMessage]:
    """One turn of a conversation. The model asks one question at a time, decides itself whether this
    is a long-term goal, a lesson inside a goal, a task or a plan, and only then proposes something
    concrete for you to confirm (services/converse.py). run_strategy(strategy, answers) runs a plan."""
    from tempus.services import converse

    now = now_local()
    try:
        r = converse.turn(s, text)
    except llm.LlmUnavailable:
        s.add(ChatMessage(role="user", content=text))
        return [_say(s, "The local model isn't running, so I can't read that right now. You can still add the "
                        "task with the form; the solver checks work without the model.")]
    s.add(ChatMessage(role="user", content=text))
    if r.get("kind") in ("drop", "defer") and r.get("target"):
        return [_change_card(s, r["kind"], r["target"], r.get("until") or "", now)]
    if r.get("ready"):  # never guess the time: ask, with your usual hours as a suggestion
        convo = " ".join(m.content for m in converse._history(s)) + " " + text
        ask = converse.missing_when(r, convo)
        if ask:
            avail = profile_availability(s)
            return [_say(s, ask + (f" You're usually free {avail}." if avail else ""))]
    proposal = converse.proposal_from(s, r) if r.get("ready") else None
    if proposal is None:
        return [_say(s, r.get("reply") or "Tell me a bit more?")]
    shown = converse.preview(s, proposal)  # before/after strip of the day it lands on
    return [_say(s, r.get("reply") or "Here's what I'd set up:", {"kind": "proposal", "proposal": proposal, "preview": shown})]


def apply_proposal(s: Session, proposal: dict, accept: bool, run_strategy) -> ChatMessage:
    """Your answer to a proposal card. Either way the conversation thread ends here."""
    from tempus.services import converse

    if not accept:
        return _say(s, "Okay, nothing set up. Tell me what you'd change.", {"kind": "thread_end"})
    summary = converse.apply(s, proposal, run_strategy)
    from tempus.services.taskchat import log

    log(s, "created", summary)
    card: dict = {"kind": "thread_end"}
    if proposal["kind"] == "plan":
        st = s.scalar(select(Strategy).order_by(Strategy.id.desc()).limit(1))
        card = {"kind": "strategy", "strategy_id": st.id, "waiting_for": None, "thread_end": True}
    return _say(s, summary, card)


DROP_REASONS = ["No longer relevant", "Not worth the time", "Too hard right now", "Doing it another way", "Someone else is doing it"]
DEFER_REASONS = ["Too tired / low energy", "Something urgent came up", "Blocked, waiting on something", "Not the right time", "Lost interest for now"]


def match_targets(s: Session, target: str) -> list[dict]:
    """Open tasks and plans whose title best matches what you typed (fuzzy, top 3)."""
    from difflib import SequenceMatcher

    want = target.lower().strip()
    rows: list[dict] = []
    for t in s.scalars(select(Task).where(Task.status.not_in(("done", "dropped")))):
        rows.append({"kind": "task", "id": t.id, "title": t.title, "detail": f"T{t.tier} · {t.status} · {t.remaining_min} min left"})
    for st in s.scalars(select(Strategy).where(Strategy.status.not_in(("rejected",)))):
        open_n = s.scalar(select(func.count()).select_from(Task).where(Task.strategy_id == st.id,
                                                                       Task.status.not_in(("done", "dropped"))))
        if st.status != "locked" or open_n:
            rows.append({"kind": "plan", "id": st.id, "title": st.title,
                         "detail": f"plan · {st.status.replace('_', ' ')}" + (f" · {open_n} open task(s)" if open_n else "")})
    for r in rows:
        title = r["title"].lower()
        r["score"] = SequenceMatcher(None, want, title).ratio() + (0.5 if want and (want in title or title in want) else 0)
    best = sorted(rows, key=lambda r: -r["score"])[:3]
    return [r for r in best if r["score"] >= 0.35] or best[:3]


def _change_card(s: Session, action: str, target: str, until: str, now: datetime) -> ChatMessage:
    cands = match_targets(s, target)
    if not cands:
        return _say(s, "I couldn't find any open task or plan to change.")
    from tempus.services import patterns

    verb = "remove" if action == "drop" else "postpone"
    q = ("Why don't you want to do it anymore? Your reason is kept on the task, so the planner learns what you drop."
         if action == "drop" else "Why push it back? It helps the planner learn when things slip.")
    out = []
    for i, c in enumerate(cands):
        c = {k: v for k, v in c.items() if k != "score"}
        if c["kind"] == "task":  # your track record with this task, read back before anything changes
            c["check"] = patterns.check(s, s.get(Task, c["id"]), "remove" if action == "drop" else "postpone", coach=i == 0)
        out.append(c)
    lead = ("Before I change anything, look at your track record with this one. " if out[0].get("check", {}).get("pattern") else "")
    return _say(s, f"{lead}Which one should I {verb}? {q}", {
        "kind": "change_confirm", "action": action, "candidates": out,
        "until": until, "reasons": DROP_REASONS if action == "drop" else DEFER_REASONS})


def apply_change(s: Session, action: str, kind: str, item_id: int, reason: str, note: str, until: str) -> ChatMessage:
    """Drop or defer a task, or every open task of a plan, keeping your reason; then replan once."""
    from tempus.services.planner import replan

    now = now_local()
    if kind == "plan":
        st = s.get(Strategy, item_id)
        if st is None:
            raise ValueError("plan not found")
        tasks = list(s.scalars(select(Task).where(Task.strategy_id == st.id, Task.status.not_in(("done", "dropped")))))
        if action == "drop" and st.status != "locked":
            st.status = "rejected"
        label = f"plan “{st.title}”"
    else:
        t = s.get(Task, item_id)
        if t is None:
            raise ValueError("task not found")
        tasks, label = [t], f"“{t.title}”"
    day = None
    if action == "defer":
        try:
            day = date.fromisoformat(until) if until else now.date() + timedelta(days=1)
        except ValueError:
            day = now.date() + timedelta(days=1)
        day = max(day, now.date() + timedelta(days=1))
    body = f"{'Dropped' if action == 'drop' else f'Postponed to {day:%a %d %b}'}: {reason}" + (f". {note}" if note else "")
    for t in tasks:
        if action == "drop":
            t.status = "dropped"
        else:
            t.not_before = datetime.combine(day, time(0, 0), now.tzinfo)
        s.add(TaskComment(task_id=t.id, body=body, source="pc", intent=action))
    s.flush()
    replan(s, trigger="manual", reason=f"chat {action}: {label}")
    what = f"Removed {label}" if action == "drop" else f"Moved {label} to {day:%A %d %b} or later"
    extra = f" ({len(tasks)} task(s))" if kind == "plan" else ""
    return _say(s, f"{what}{extra} and re-planned the rest. Noted why: {reason.lower()}.")


def answer_task(s: Session, draft: dict) -> ChatMessage:
    """Your confirmed answers -> PC-model verification -> a draft you can lock."""
    try:
        verification = verify_task(s, draft=TaskIn.model_validate(draft))
    except ValidationError as e:
        return _say(s, f"That doesn't make a valid task yet: {e.errors()[0]['msg'].replace('Value error, ', '')}.")
    return _say(s, f"Here's what locking “{draft['title']}” would do:",
                {"kind": "task_verification", "draft": draft, "verification": verification})


def apply_alternative(s: Session, action: str, task_id: int, key: str, reason: str) -> ChatMessage:
    """You chose a better way instead of dropping/deferring: change the task, note why, replan."""
    from tempus.services import patterns
    from tempus.services.planner import replan

    t = s.get(Task, task_id)
    if t is None:
        raise ValueError("task not found")
    done = patterns.apply_alternative(s, t, key)
    s.add(TaskComment(task_id=t.id, body=f"Instead of {'removing' if action == 'drop' else 'postponing'}: {done}"
                                        + (f" Reason: {reason}" if reason else ""), source="pc", intent="adjust"))
    s.flush()
    replan(s, trigger="manual", reason=f"chat adjust ({key}): {t.title}")
    return _say(s, f"{done} Re-planned around it. Let's see if this version sticks.")
