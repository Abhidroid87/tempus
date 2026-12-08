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
    """run_strategy(strategy) -> dict starts the negotiation graph (injected by the router)."""
    s.add(ChatMessage(role="user", content=text))
    now = now_local()
    goals = list(s.scalars(select(Goal).where(Goal.status == "active")))
    context = "\n".join(f"- {g.slug}: {g.title}" for g in goals) or "- none yet"
    about = profile_context(s)
    try:
        r = llm.complete_json("chat_route", ROUTE_SYSTEM, f"Now: {now:%A %Y-%m-%d %H:%M}\n{about}\nGoals:\n{context}\n\nMessage: {text}",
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
            # What you said wins; otherwise your usual hours from the profile; otherwise any time.
            "time_windows": r.get("time_windows") or profile_availability(s),
            "goal_slug": r["goal"] if r.get("goal") in {g.slug for g in goals} else None,
        }
        draft["why"] = r.get("why") or ""
        return [_say(s, f"Before I place “{draft['title']}”, a few quick questions. I've filled in my guesses; "
                        "change anything that's off.", {"kind": "task_questions", "draft": draft,
                                                        "goals": [g.slug for g in goals]})]

    if r["intent"] in ("drop", "defer"):
        return [_change_card(s, r["intent"], r.get("target") or text, r.get("until") or "", now)]

    return [_say(s, r.get("answer") or "I don't have enough context to answer that.")]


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
