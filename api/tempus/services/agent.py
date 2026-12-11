"""The planning assistant (main Chat and every task's own chat): it reads your real schedule, decides what
to do, does it, and tells you what actually happened.

Why it's built this way: a small local model is good at understanding what you mean, but it will happily
*say* "I've set that up" without anything happening (that is exactly what went wrong before). So the
model never talks about results. Each turn:

  1. context   the app gives the model facts with ids: now, your About me document, what this chat is
               about (a task, a goal, today's plan or a new task), the next two days' schedule, free
               slots inside your hours, open tasks, goals and their slots, and the conversation so far
  2. decide    the model returns structured JSON: what you're talking about, a short reply, and a list
               of actions from a closed set (create/update/move/drop/defer tasks, add steps, create/
               update/drop goal slots, fill free time, start a multi-step plan) plus facts to remember
  3. check     the app validates every action (ids exist, times parse, nothing in the past) and drops
               what doesn't hold, saying so
  4. act       by default it applies them at once, re-plans once, and keeps an undo record; in "ask
               first" mode it previews them in a rolled-back transaction and waits for Apply
  5. report    the confirmation is written from the schedule *after* the change (where each thing
               really landed, what moved, what didn't fit), never from the model's words

When a message seems to be about a different task than the one this chat is about, or the name matches
several things, it asks "Are you talking about …?" before touching anything.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus import windows as tw
from tempus.models import Anchor, Block, ChatMessage, ChatSession, Goal, Strategy, Task, TaskComment
from tempus.services.planner import now_local, replan, task_slots

OPS = ["create_task", "update_task", "move_task", "add_steps", "drop_task", "defer_task", "set_reminder",
       "create_goal", "update_goal", "drop_goal", "fill_free", "start_plan", "block_time", "unblock_time", "add_slot"]
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
AREAS = ["", "work", "learning", "health", "home", "money", "people", "other"]

ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["question", "change", "plan_day", "cleanup", "reminders", "talk"]},
        "about": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["none", "task", "goal", "new", "day"]},
            "id": {"type": "integer"}, "name": {"type": "string"}}, "required": ["kind", "id", "name"]},
    },
    "required": ["intent", "about"],
}
ROUTE_SYSTEM = """Classify one message to a personal planning assistant. intent:
"question" = asks about their schedule, free time, progress or anything to answer (no change);
"change" = add, move, resize, rename, remove or postpone specific tasks, or set up a goal;
"plan_day" = lay out a day (or the rest of it) with several items; "cleanup" = tidy or reorganise the
timeline or goal slots (merge, split, remove clutter); "reminders" = reminders or alarms; "talk" = anything else,
including telling you about themselves or their interests without wanting anything set up, and short
confirmations ("ok", "do it") when nothing was proposed earlier. Wanting to start, learn or do something
regularly or at a time ("I want to learn piano 3 times a week") is "change".
about: the existing task or goal they mean (id from the lists; name as they said it), "new" for new work,
"day" for their day as a whole, else "none". JSON only."""
# which skills each kind of request needs (fewer facts = fewer mistakes for a small model)
NEEDS = {"question": ["context", "schedule", "timeline", "reminders", "rewards", "cognitive", "strategies"],
         "change": ["context", "schedule", "timeline", "reminders"],
         "plan_day": ["context", "schedule", "timeline", "cognitive"],
         "cleanup": ["context", "schedule", "timeline"],
         "reminders": ["context", "schedule", "reminders"],
         "talk": ["context", "cognitive", "rewards", "strategies"]}

SCHEMA = {
    "type": "object",
    "properties": {
        "plan": {"type": "array", "items": {"type": "string"}},
        "reply": {"type": "string"},
        "actions": {"type": "array", "items": {"type": "object", "properties": {
            "op": {"type": "string", "enum": OPS},
            "task_id": {"type": "integer"},
            "goal_slug": {"type": "string"},
            "title": {"type": "string"},
            "minutes": {"type": "integer"},
            "start_at": {"type": "string"},
            "fixed": {"type": "boolean"},
            "priority": {"type": "string", "enum": ["", "normal", "high", "critical"]},
            "area": {"type": "string", "enum": AREAS},
            "deadline": {"type": "string"},
            "steps": {"type": "array", "items": {"type": "string"}},
            "until": {"type": "string"},
            "days": {"type": "array", "items": {"type": "string", "enum": DAYS}},
            "start": {"type": "string"},
            "why": {"type": "string"},
            "notes": {"type": "string"},
            "remind_min": {"type": "integer"},
            "per_week": {"type": "integer"},
            "alarm": {"type": "boolean"},
        }, "required": ["op", "task_id", "goal_slug", "title", "minutes", "start_at"]}},
        "remember": {"type": "array", "items": {"type": "object", "properties": {
            "section": {"type": "string"}, "fact": {"type": "string"}}, "required": ["section", "fact"]}},
        "session_title": {"type": "string"},
    },
    "required": ["plan", "reply", "actions", "remember", "session_title"],
}
REPAIR = """Your previous actions had problems when checked against the real schedule (listed below).
Return the full corrected JSON: fix times that were taken (choose from FREE), use ids that exist, drop
what can't work and say why in reply. Same format."""

SYSTEM = """You are Tempus, the person's planning assistant. You see their real schedule below. You change it by
returning ACTIONS; the app carries them out and reports the result itself. So in `reply` never claim you did,
set, scheduled, added, moved or checked anything, and never say "let me check": everything you need is below.
Keep `reply` to 1-3 short sentences: what you're changing and why, or ONE question when something essential
is missing. Answer questions about their schedule or free time directly from SCHEDULE and FREE.

Actions (use ids from the lists; task_id 0 / goal_slug "" when not about an existing one):
- create_task: one per separate piece of work. title, minutes, start_at "YYYY-MM-DDTHH:MM" (24h local) when
  a time is known or you choose one from FREE; fixed=true pins it exactly there. priority, area, steps
  (3-6 short steps, first one under 10 minutes) when useful, deadline YYYY-MM-DD if stated.
- update_task: change an existing task (task_id + only what changes: title, minutes, priority, fixed, deadline,
  notes to add).
notes (create_task / update_task): what they told you about this piece of work (what they'll do, details,
state, links), in their words, 1-3 sentences, so the task page keeps it. "" if nothing.
- move_task: put an existing task at start_at (it stays pinned there; its old time is gone).
- add_slot: the SAME work again at another time (later today, tomorrow, Saturday...): task_id, start_at,
  minutes. It stays ONE task (one chat, one history) with several times. Use it instead of create_task
  whenever the work is already in OPEN TASKS or DONE RECENTLY.
- add_steps: add steps to an existing task. drop_task / defer_task (until YYYY-MM-DD): remove / postpone one.
- set_reminder: remind_min before an existing task (alarm=true to ring like an alarm); see REMINDERS.
- create_goal: ONLY for a habit or skill they'll keep up for months (an instrument, a language, fitness,
  research practice). Projects with an end are tasks or start_plan, not goals. By default a goal is
  flexible: per_week sessions of minutes, fitted around their schedule each week; give days + start
  ("HH:MM") only if they named a fixed time that should repeat.
- update_goal / drop_goal: change or remove an existing goal (goal_slug + per_week/minutes, or days/start).
  Use these to clean up the timeline, e.g. a goal that mixes two things becomes drop_goal + two new items.
- block_time: a time they're busy or away that repeats ("I walk 6:30-7:30 every evening", "dinner till 9:30",
  "gym Mon/Wed 7 am", "college 9-4 weekdays"): title, start "HH:MM", minutes, days (all days if every day).
  Nothing gets planned there from then on. Use it whenever they tell you when they're NOT available, even if
  they also say "no need to change today": it keeps every future plan out of that time.
- unblock_time: they're free again at a time they blocked (title as listed in BUSY).
- fill_free: they want the rest of their free time filled with worthwhile things.
- start_plan: a big multi-step project to break down over weeks (title, deadline).

When they share an interest or a wish without asking to schedule it ("I'm into research, I want to publish
a paper"), remember it and ask whether to plan it; don't create tasks yet.
Never create a task that is already in OPEN TASKS or DONE RECENTLY (same work, even if they add details):
use update_task (notes, minutes), move_task (a new time instead of the old) or add_slot (another time as well).
A long-term goal made from an existing task keeps that task as today's session (create_goal with the same title).
In reply, never mention ids ("#31"); name things by title. Say the times you chose in words. Never put anything inside BUSY times or on top of a fixed item;
if the time they want is taken, say what's there and offer the nearest FREE time (the app asks before applying).
Only act on what they asked in this conversation. Never create work they didn't ask for, and never turn
their profile into tasks on your own. Dates: use DATES ("tomorrow" is the date shown for tomorrow).
A part of the day without a length ("in the morning") means a 2-3 hour block; otherwise use what they said.
Planning a day: one action per item, never two things at the same time, leave 10-15 minute breaks
between items, respect times they state ("morning" 09:00-12:00, "afternoon" 13:00-17:00, "evening"
17:00-21:00), keep within FREE unless they say otherwise, and if they say "any time" pick good times
yourself instead of asking. If something was already planned in this chat and they adjust it ("make it
3 pm"), output the action again with the same title or id and the new values.
plan: first, 1-4 short steps you will take to handle this message (what to look at, what to change).

Example. Them: "plan tomorrow: client work in the morning, gym at 6 pm for an hour, study in the afternoon"
(DATES says tomorrow is 2026-12-11) ->
actions: [{"op":"create_task","title":"Client work","minutes":180,"start_at":"2026-12-11T09:00"},
 {"op":"create_task","title":"Study","minutes":150,"start_at":"2026-12-11T14:00"},
 {"op":"create_task","title":"Gym","minutes":60,"start_at":"2026-12-11T18:00","fixed":true}]
Example. Them: "I want to get back to guitar, maybe 4 times a week" ->
actions: [{"op":"create_goal","title":"Guitar practice","minutes":45,"per_week":4}]
remember: lasting facts about the person (interests, goals and why, preferences, rules
like "no phone during work", routines like waking at 9), with a section: Who I am, What I'm working on,
What I want, Interests, How I work, Preferences and rules, What derails me, People and commitments.
Only facts that are NEW in their latest message and not already in PROFILE. Usually []. session_title: 2-6 words naming this conversation. JSON only."""

CLAIM = re.compile(r"\b(i've|i have|i'll|i will|let me|i'm going to)\b[^.?!]{0,40}\b(set|schedul|add|creat|mov|updat|chang|"
                   r"check|put|book|remind|plan|block|remov|drop)", re.I)
HISTORY = 14
HUMAN = {"create_task": "Add", "update_task": "Change", "move_task": "Move", "add_steps": "Add steps to",
         "drop_task": "Remove", "defer_task": "Postpone", "set_reminder": "Remind", "create_goal": "New goal", "update_goal": "Change goal",
         "drop_goal": "Remove goal", "fill_free": "Fill free time", "start_plan": "Plan", "block_time": "Keep busy time",
         "unblock_time": "Free up", "add_slot": "Add a time for"}


# ------------------------------------------------------------------------------------------- sessions
def focus_slug(s: Session, cs: ChatSession) -> str | None:
    """A goal chat links to its goal page by slug (task chats link by focus_id)."""
    if cs.focus_kind == "goal" and cs.focus_id:
        g = s.get(Goal, cs.focus_id)
        return g.slug if g else None
    return None


def focus_label(s: Session, cs: ChatSession) -> str:
    if cs.focus_kind == "task" and (t := s.get(Task, cs.focus_id or 0)):
        return f"Task: {t.title}"
    if cs.focus_kind == "goal" and (g := s.get(Goal, cs.focus_id or 0)):
        return f"Goal: {g.title}"
    if cs.focus_kind == "plan" and (st := s.get(Strategy, cs.focus_id or 0)):
        return f"Plan: {st.title}"
    return {"day": "Plan my day", "new_task": "New task", "general": "Chat"}.get(cs.focus_kind, "Chat")


def open_session(s: Session, focus_kind: str = "general", focus_id: int | None = None, title: str | None = None) -> ChatSession:
    """A new conversation about something; tasks and goals keep one session each (reused). The same work under
    another task row (an old copy, the same task done before) keeps the same chat too."""
    if focus_kind in ("task", "goal", "plan") and focus_id:
        cs = s.scalar(select(ChatSession).where(ChatSession.focus_kind == focus_kind, ChatSession.focus_id == focus_id)
                      .order_by(ChatSession.id.desc()).limit(1))
        if cs is None and focus_kind == "task" and (t := s.get(Task, focus_id)) is not None:
            same = [x.id for x in s.scalars(select(Task).where(Task.id != t.id)) if norm_title(x.title) == norm_title(t.title)]
            cs = s.scalar(select(ChatSession).where(ChatSession.focus_kind == "task", ChatSession.focus_id.in_(same))
                          .order_by(ChatSession.updated_at.desc()).limit(1)) if same else None
            if cs is not None:
                cs.focus_id = t.id  # the chat follows the work to its current task
        if cs is not None:
            cs.status = "open"
            return cs
    cs = ChatSession(focus_kind=focus_kind, focus_id=focus_id, title=title or "New chat")
    s.add(cs)
    s.flush()
    cs.title = title or (focus_label(s, cs) if focus_kind != "general" else "New chat")
    opener = _opener(s, cs)
    if opener:
        _say(s, cs, opener)
    return cs


def _opener(s: Session, cs: ChatSession) -> str | None:
    now = now_local()
    if cs.focus_kind == "task" and (t := s.get(Task, cs.focus_id or 0)):
        nxt = next_block(s, t.id, now)
        when = f"next planned {nxt.start_at:%a %H:%M}–{nxt.end_at:%H:%M}" if nxt else "not on the schedule yet"
        return f"This chat is about “{t.title}” ({t.remaining_min} min left, {when}). What would you like to change or talk through?"
    if cs.focus_kind == "goal" and (g := s.get(Goal, cs.focus_id or 0)):
        return f"This chat is about your goal “{g.title}”. Want to change its slot, add something to practise, or talk it through?"
    if cs.focus_kind == "day":
        return "Let's plan your day. Tell me what you want to get done and any fixed times; I'll lay it out with breaks."
    if cs.focus_kind == "new_task":
        return "What's the new task? Say roughly how long it takes and when (or “any time”)."
    return None


def _say(s: Session, cs: ChatSession, content: str, card: dict | None = None, role: str = "assistant") -> ChatMessage:
    m = ChatMessage(session_id=cs.id, role=role, content=content, card=card)
    s.add(m)
    cs.updated_at = now_local()
    s.flush()
    return m


def messages(s: Session, cs: ChatSession, limit: int = 200) -> list[ChatMessage]:
    return list(s.scalars(select(ChatMessage).where(ChatMessage.session_id == cs.id).order_by(ChatMessage.id.desc()).limit(limit)))[::-1]


# ------------------------------------------------------------------------------------------- context
def next_block(s: Session, task_id: int, now: datetime) -> Block | None:
    return s.scalar(select(Block).where(Block.task_id == task_id, Block.status.in_(("planned", "active")),
                                        Block.end_at > now).order_by(Block.start_at).limit(1))


def block_title(s: Session, b: Block) -> str:
    if b.task_id and (t := s.get(Task, b.task_id)):
        return f"task #{t.id} {t.title}"
    if b.anchor_id and (a := s.get(Anchor, b.anchor_id)):
        g = s.get(Goal, a.goal_id) if a.goal_id else None
        return f"goal {g.slug} slot: {a.title}" if g else f"routine: {a.title}"
    return "block"


def days_text(days: list[int]) -> str:
    return tw.format([{"days": list(days), "start": "00:00", "end": "00:00"}]).rsplit(" ", 1)[0]


def when_days(days: list[int]) -> str:
    t = days_text(days)
    return "every day" if t.lower() == "daily" else f"on {t}"


def dates(now: datetime) -> str:
    """Explicit calendar for the model (small models get "tomorrow" and weekdays wrong otherwise)."""
    names = ["today", "tomorrow"] + [""] * 5
    return "DATES: " + ", ".join(f"{(n + ' ') if n else ''}{d:%a %Y-%m-%d}" for n, d in
                                 zip(names, (now.date() + timedelta(days=i) for i in range(7))))


def brief(s: Session, cs: ChatSession) -> str:
    """Just enough for the router: now, what the chat is about, task and goal names with ids."""
    from tempus.skills import context as ctx_skill

    now = now_local()
    tasks = s.scalars(select(Task).where(Task.status.not_in(("done", "dropped")), Task.practice.is_(False))
                      .order_by(Task.id.desc()).limit(30))
    goals = s.scalars(select(Goal).where(Goal.status == "active", Goal.kind == "habit"))
    return "\n".join([f"NOW: {now:%A %H:%M}", dates(now), ctx_skill.read(s, cs).split("\n")[0],
                      "TASKS: " + (", ".join(f"#{t.id} {t.title}" for t in tasks) or "none"),
                      "GOALS: " + (", ".join(f"id {g.id} {g.title}" for g in goals) or "none")])


def context(s: Session, cs: ChatSession, keys: list[str] | None = None) -> tuple[str, list[str]]:
    """The model's view: now, your profile, then the needed skills' facts. Returns (text, skills read)."""
    from tempus import skills
    from tempus.services import profile

    now = now_local()
    parts = [f"NOW: {now:%A %Y-%m-%d %H:%M}" + (" (after midnight: 'today' means this coming day)" if now.hour < 5 else ""),
             dates(now), profile.context(s) or "PROFILE: nothing yet."]
    used = []
    for sk in skills.registry():
        if keys is not None and sk.key not in keys:
            continue
        try:
            text = sk.read(s, cs)
        except Exception as e:  # noqa: BLE001 - one skill failing must not silence the others
            text = f"{sk.name.upper()}: unavailable ({e})"
        if text:
            parts.append(text)
            used.append(sk.key)
    if cs.draft and cs.draft.get("actions"):
        parts.append("PENDING CHANGES in this chat (not applied yet): " + "; ".join(a["label"] for a in cs.draft["actions"]))
    return "\n".join(parts), used


def trace(read: list[str], actions: list[dict]) -> list[dict]:
    """Which skills were read and which wrote, for the "How Tempus did this" line."""
    from tempus import skills

    owner = skills.by_op()
    wrote: dict[str, list[str]] = {}
    for a in actions:
        wrote.setdefault(owner.get(a["op"], "schedule"), []).append(HUMAN.get(a["op"], a["op"]))
    return [{"skill": k, "read": k in read, "wrote": wrote.get(k, [])} for k in dict.fromkeys([*read, *wrote])]


def _conversation(s: Session, cs: ChatSession, text: str) -> str:
    past = [m for m in messages(s, cs, HISTORY + 1) if m.role in ("user", "assistant")][:-1][-HISTORY:]
    convo = "\n".join(f"{'Them' if m.role == 'user' else 'You'}: {m.content}" for m in past)
    return f"Conversation so far:\n{convo or '(new)'}\nThem: {text}"


# ------------------------------------------------------------------------------------------- validation
def _when(raw: str | None, now: datetime) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).strip().replace(" ", "T")[:16])
    except ValueError:
        return None
    dt = dt.replace(tzinfo=now.tzinfo)
    if dt < now - timedelta(minutes=10):  # a time already past today means the next day
        dt += timedelta(days=1)
    return dt.replace(minute=dt.minute - dt.minute % 5, second=0, microsecond=0)


def _day(raw: str | None) -> date | None:
    try:
        return date.fromisoformat(str(raw)[:10]) if raw else None
    except ValueError:
        return None


def _find_task(s: Session, a: dict, focus: Task | None) -> Task | None:
    t = s.get(Task, int(a.get("task_id") or 0)) if a.get("task_id") else None
    if t is not None and t.status not in ("done", "dropped"):
        return t
    if a.get("title"):
        from tempus.services.chat import match_targets

        best = [c for c in match_targets(s, a["title"]) if c["kind"] == "task"]
        if best and best[0]["score"] >= 1.0:
            return s.get(Task, best[0]["id"])
    return focus


def _find_goal(s: Session, a: dict, focus: Goal | None) -> Goal | None:
    if a.get("goal_slug"):
        g = s.scalar(select(Goal).where(Goal.slug == a["goal_slug"]))
        if g is not None:
            return g
    return focus


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def same_task(s: Session, title: str) -> Task | None:
    """The task that is this same work (same name, ignoring case and punctuation): open, or finished in the last
    30 days (doing it again reopens it). Never make it twice: one task, one chat, many times."""
    key = norm_title(title)
    if not key:
        return None
    since = now_local() - timedelta(days=30)
    rows = s.scalars(select(Task).where(Task.practice.is_(False), Task.status != "dropped").order_by(Task.id.desc()))
    found = [t for t in rows if norm_title(t.title) == key and (t.status != "done" or (t.completed_at or since) >= since)]
    return next((t for t in found if t.status != "done"), None) or (found[0] if found else None)


def when_words(dt: datetime, now: datetime | None = None) -> str:
    """"today 4:30 PM", "tomorrow 3:00 PM", "Sat 13 Dec 3:00 PM" (12-hour, like the apps)."""
    now = now or now_local()
    d = (dt.date() - now.date()).days
    day = "today" if d == 0 else "tomorrow" if d == 1 else f"{dt:%a %d %b}"
    return f"{day} {dt:%I:%M %p}".replace(" 0", " ")


def span_words(a: datetime, b: datetime, now: datetime | None = None) -> str:
    end = f"{b:%I:%M %p}".lstrip("0")
    return f"{when_words(a, now)}–{end}" if a.strftime("%p") != b.strftime("%p") else f"{when_words(a, now)[:-3]}–{end}"


def busy_anchor(s: Session, title: str) -> Anchor | None:
    key = title.lower().strip()
    rows = list(s.scalars(select(Anchor).where(Anchor.kind == "routine", Anchor.active.is_(True))))
    return next((a for a in rows if a.title.lower() == key), None) or next((a for a in rows if key and key in a.title.lower()), None)


def validate(s: Session, cs: ChatSession, raw: list[dict]) -> tuple[list[dict], list[str]]:
    """Normalise the model's actions; returns (valid actions with labels, reasons for anything dropped)."""
    now = now_local()
    focus_t = s.get(Task, cs.focus_id or 0) if cs.focus_kind == "task" else None
    focus_g = s.get(Goal, cs.focus_id or 0) if cs.focus_kind == "goal" else None
    out, skipped = [], []
    queue = list(raw or [])
    while queue:
        a = queue.pop(0)
        op = a.get("op")
        title = " ".join(str(a.get("title") or "").split())[:200]
        start = _when(a.get("start_at"), now)
        minutes = int(a.get("minutes") or 0)
        x: dict = {"op": op, "id": uuid.uuid4().hex[:8]}
        if op == "create_task" and title and (dup := same_task(s, title)) is not None:
            # the same work (made a minute ago in this chat, or done before): never a copy. A new time is
            # another slot of that task; the same time just adds what's new (notes, minutes).
            nb = next_block(s, dup.id, now)
            at_same = start is not None and any(abs((a0 - start).total_seconds()) <= 5 * 60 for a0, _ in task_slots(dup)) or \
                (start is not None and nb is not None and abs((nb.start_at - start).total_seconds()) <= 5 * 60)
            if start and not at_same:
                queue.insert(0, {"op": "add_slot", "task_id": dup.id, "start_at": a.get("start_at"), "minutes": minutes or dup.estimate_min})
            if (a.get("notes") or "").strip() or (minutes and not start):
                queue.insert(0, {"op": "update_task", "task_id": dup.id, "notes": a.get("notes") or "",
                                 "minutes": 0 if start else minutes, "priority": a.get("priority") or ""})
            if not start and dup.status == "done":
                skipped.append(f"“{dup.title}” is already done; tell me when to do it again")
            continue
        if op == "add_slot":
            t = s.get(Task, int(a.get("task_id") or 0)) if a.get("task_id") else None  # a finished task may be done again
            if t is None or t.status == "dropped":
                t = _find_task(s, a, focus_t) or (same_task(s, title) if title else None)
            if t is None or start is None:
                skipped.append(f"couldn't add a time for “{title or a.get('task_id')}”")
                continue
            mins = max(5, min(480, minutes or t.estimate_min or 30))
            x.update(task_id=t.id, title=t.title, start_at=start.isoformat(), minutes=mins,
                     label=f"Also do “{t.title}” {span_words(start, start + timedelta(minutes=mins), now)}")
            out.append(x)
            continue
        if op == "block_time":
            try:
                st = clock(a["start"]) if a.get("start") else (f"{start:%H:%M}" if start else None)
            except ValueError:
                st = None
            if not st:
                skipped.append(f"a busy time without a start (“{title or 'busy'}”)")
                continue
            days = sorted({DAYS.index(d) for d in a.get("days") or [] if d in DAYS}) or list(range(7))
            mins = max(5, min(720, minutes or 60))
            name = title or "Busy"
            old = busy_anchor(s, name)
            end = (datetime.combine(now.date(), time.fromisoformat(st)) + timedelta(minutes=mins)).time()
            x.update(title=name, start=st, minutes=mins, days=days, anchor_id=old.id if old else None,
                     label=f"Keep {st}–{end:%H:%M} free {when_days(days)} for “{name}” (nothing gets planned then)")
            out.append(x)
            continue
        if op == "unblock_time":
            an = busy_anchor(s, title)
            if an is None:
                skipped.append(f"couldn't find the busy time “{title}”")
                continue
            x.update(anchor_id=an.id, title=an.title, label=f"Free up “{an.title}” ({an.start_time:%H:%M} {when_days(an.days)})")
            out.append(x)
            continue
        if op == "create_task":
            if not title:
                skipped.append("a new task without a name")
                continue
            x.update(title=title, minutes=max(5, min(480, minutes or 30)), start_at=start.isoformat() if start else None,
                     fixed=bool(start) and a.get("fixed", True) is not False, priority=a.get("priority") or "normal",
                     area=a.get("area") or "", why=str(a.get("why") or "")[:300], deadline=str(_day(a.get("deadline")) or "") or None,
                     notes=str(a.get("notes") or "").strip()[:2000],
                     steps=[str(z).strip()[:120] for z in a.get("steps") or [] if str(z).strip()][:7])
            x["label"] = f"Add “{title}” ({x['minutes']} min" + (f", {start:%a %H:%M}" if start else "") + ")"
        elif op in ("update_task", "move_task", "add_steps", "drop_task", "defer_task", "set_reminder"):
            t = _find_task(s, a, focus_t)
            if t is None:
                skipped.append(f"couldn't find the task “{title or a.get('task_id')}”")
                continue
            x["task_id"], x["title"] = t.id, t.title
            if op == "move_task" or (op == "update_task" and start):
                if start is None:
                    skipped.append(f"no time given to move “{t.title}”")
                    continue
                nb = next_block(s, t.id, now)
                if nb is not None and abs((nb.start_at - start).total_seconds()) <= 5 * 60 and (not minutes or minutes == t.remaining_min):
                    continue  # it's already there: not a change (the model sometimes restates the plan)
                x["op"], x["start_at"] = "move_task", start.isoformat()
                x["label"] = f"Move “{t.title}” to {start:%a %H:%M}"
                if minutes:
                    x["minutes"] = max(5, min(480, minutes))
                    x["label"] += f" ({x['minutes']} min)"
            elif op == "update_task":
                ch = {}
                if minutes and minutes != t.remaining_min:
                    ch["minutes"] = max(5, min(480, minutes))
                if title and title.lower() != t.title.lower() and int(a.get("task_id") or 0) == t.id:
                    ch["title"] = title
                if a.get("priority") in ("normal", "high", "critical"):
                    ch["priority"] = a["priority"]
                if "fixed" in a and isinstance(a.get("fixed"), bool) and a["fixed"] != t.fixed and t.not_before:
                    ch["fixed"] = a["fixed"]
                if _day(a.get("deadline")):
                    ch["deadline"] = str(_day(a.get("deadline")))
                if str(a.get("notes") or "").strip() and str(a["notes"]).strip() not in (t.notes or ""):
                    ch["notes"] = str(a["notes"]).strip()[:2000]
                if not ch:
                    continue  # nothing actually changes
                x.update(ch)
                x["label"] = f"Change “{t.title}”: " + ", ".join(
                    {"minutes": f"{ch.get('minutes')} min", "title": f"rename to “{ch.get('title')}”",
                     "priority": f"{ch.get('priority')} priority", "fixed": "fixed time" if ch.get("fixed") else "flexible time",
                     "deadline": f"due {ch.get('deadline')}", "notes": "add your notes"}[k] for k in ch)
            elif op == "set_reminder":
                lead = max(0, min(240, int(a.get("remind_min") or 10)))
                x["remind_min"], x["alarm"] = lead, bool(a.get("alarm"))
                x["label"] = f"Remind {lead} min before “{t.title}”" + (" (alarm)" if x["alarm"] else "")
            elif op == "add_steps":
                steps = [str(z).strip()[:120] for z in a.get("steps") or [] if str(z).strip()][:7]
                if not steps:
                    continue
                x["steps"], x["label"] = steps, f"Add {len(steps)} steps to “{t.title}”"
            elif op == "drop_task":
                x["reason"], x["label"] = str(a.get("why") or "via chat")[:200], f"Remove “{t.title}”"
            else:
                d = _day(a.get("until")) or now.date() + timedelta(days=1)
                d = max(d, now.date() + timedelta(days=1))
                x["until"], x["label"] = d.isoformat(), f"Postpone “{t.title}” to {d:%a %d %b}"
        elif op in ("create_goal", "update_goal", "drop_goal"):
            g = _find_goal(s, a, focus_g) if op != "create_goal" else None
            if op != "create_goal" and g is None:
                skipped.append(f"couldn't find the goal “{a.get('goal_slug') or title}”")
                continue
            days = sorted({DAYS.index(d) for d in a.get("days") or [] if d in DAYS})
            try:
                st = clock(a["start"]) if a.get("start") else None
            except ValueError:
                st = None
            per_week = int(a.get("per_week") or 0)
            if op == "create_goal":
                if not title:
                    continue
                x.update(title=title, minutes=max(10, min(240, minutes or 45)), why=str(a.get("why") or "")[:300], area=a.get("area") or "")
                if st:  # a time they named: a fixed recurring slot
                    x.update(days=days or list(range(7)), start=st)
                    x["label"] = f"New goal “{title}”: {days_text(x['days'])} {x['start']}, {x['minutes']} min"
                else:  # flexible: N sessions a week wherever they fit
                    x["per_week"] = max(1, min(14, per_week or 3))
                    x["label"] = f"New goal “{title}”: {x['per_week']} × {x['minutes']} min a week, fitted around your schedule"
            elif op == "update_goal":
                x.update(goal_id=g.id, title=g.title)
                if days:
                    x["days"] = days
                if st:
                    x["start"] = st
                if minutes:
                    x["minutes"] = max(10, min(240, minutes))
                if per_week:
                    x["per_week"] = max(1, min(14, per_week))
                if not ({"days", "start", "minutes", "per_week"} & set(x)):
                    continue
                x["label"] = f"Change goal “{g.title}”: " + ", ".join(filter(None, [
                    f"{x['per_week']} sessions a week, flexible" if "per_week" in x else "",
                    days_text(x["days"]) if "days" in x else "", x.get("start", ""), f"{x['minutes']} min" if "minutes" in x else ""]))
            else:
                x.update(goal_id=g.id, title=g.title, label=f"Remove goal “{g.title}” and its slot")
        elif op == "fill_free":
            x["label"] = "Fill the rest of today's free time"
        elif op == "start_plan":
            if not title:
                continue
            x.update(title=title, deadline=str(_day(a.get("deadline")) or "") or None, why=str(a.get("why") or "")[:300],
                     label=f"Break down “{title}” into a plan")
        else:
            continue
        out.append(x)
    return out, skipped


def clock(text: str) -> str:
    from tempus.services.converse import clock as _clock

    return _clock(text)


def _key(a: dict) -> str:
    """What an action is about: a later action on the same thing replaces the earlier one."""
    if a.get("task_id"):
        return f"t{a['task_id']}:{'drop' if a['op'] == 'drop_task' else 'edit'}"
    if a.get("goal_id"):
        return f"g{a['goal_id']}"
    return f"{a['op']}:{(a.get('title') or '').lower()}"


def merge(draft: list[dict], new: list[dict]) -> list[dict]:
    """A later action on the same thing replaces the pending one ("make it 3 pm instead")."""
    out = {_key(a): a for a in draft}
    for a in new:
        out[_key(a)] = a
    return list(out.values())


# ------------------------------------------------------------------------------------------- executing
def _snap(obj, fields: list[str]) -> dict:
    """Field values as JSON (for the undo record kept on the message card)."""
    out = {}
    for f in fields:
        v = getattr(obj, f)
        out[f] = v.isoformat() if isinstance(v, (datetime, date, time)) else v
    return out


TASK_FIELDS = ["title", "estimate_min", "remaining_min", "importance", "fixed", "not_before", "deadline", "status", "checklist",
               "max_block_min", "remind_min", "alarm", "notes"]
ANCHOR_FIELDS = ["start_time", "duration_min", "days", "active"]


def usual_hours(s: Session) -> list[dict]:
    """Where untimed work may go: your usual hours, or 09:00-21:00 every day (never the middle of the night)."""
    from tempus.services.freetime import DEFAULT_HOURS
    from tempus.services.profile import availability

    text = availability(s)
    return (tw.parse(text) if text else None) or DEFAULT_HOURS


def execute(s: Session, actions: list[dict]) -> dict:
    """Carry out validated actions (no replan); returns an undo record."""
    from tempus.services import converse

    now = now_local()
    zone = now.tzinfo
    undo: dict = {"created_tasks": [], "created_goals": [], "created_anchors": [], "tasks": {}, "anchors": {}, "goals": {}}

    def keep_task(t: Task) -> None:
        undo["tasks"].setdefault(str(t.id), _snap(t, TASK_FIELDS))

    for a in actions:
        op = a["op"]
        if op == "block_time":  # a routine anchor: the planner routes everything around it, every listed day
            an = s.get(Anchor, a["anchor_id"]) if a.get("anchor_id") else None
            if an is not None:
                undo["anchors"].setdefault(str(an.id), _snap(an, ANCHOR_FIELDS))
                an.start_time, an.duration_min, an.days, an.active = time.fromisoformat(a["start"]), a["minutes"], a["days"], True
            else:
                an = Anchor(kind="routine", title=a["title"], start_time=time.fromisoformat(a["start"]), duration_min=a["minutes"],
                            days=a["days"], why="you said you're busy then")
                s.add(an)
                s.flush()
                undo["created_anchors"].append(an.id)
            a["anchor_id"] = an.id
            continue
        if op == "add_slot":  # one task, several exact times (planner.task_slots)
            t = s.get(Task, a["task_id"])
            if t is None:
                continue
            keep_task(t)
            undo["tasks"][str(t.id)]["context"] = dict(t.context or {})
            now_ = now_local()
            slots = [{"start": a0.isoformat(), "minutes": int((b0 - a0).total_seconds() // 60)} for a0, b0 in task_slots(t) if b0 > now_]
            slots.append({"start": a["start_at"], "minutes": a["minutes"]})
            slots.sort(key=lambda z: z["start"])
            t.context = {**(t.context or {}), "_slots": slots}
            t.fixed = True
            t.not_before = datetime.fromisoformat(slots[0]["start"])
            t.remaining_min = sum(z["minutes"] for z in slots)
            t.estimate_min = max(t.estimate_min, t.remaining_min)
            t.max_block_min = max(z["minutes"] for z in slots)
            if t.status == "done":  # doing it again: same task, reopened
                t.status, t.completed_at = "pending", None
            continue
        if op == "unblock_time":
            if (an := s.get(Anchor, a["anchor_id"])) is not None:
                undo["anchors"].setdefault(str(an.id), _snap(an, ANCHOR_FIELDS))
                an.active = False
            continue
        if op == "create_task":
            start = datetime.fromisoformat(a["start_at"]) if a.get("start_at") else None
            deadline = datetime.combine(date.fromisoformat(a["deadline"]), time(22, 0), zone) if a.get("deadline") else None
            from tempus.areas import guess

            t = Task(title=a["title"], tier=2, estimate_min=a["minutes"], remaining_min=a["minutes"],
                     min_block_min=min(25, a["minutes"]), importance={"critical": 5, "high": 4}.get(a.get("priority") or "", 3),
                     fixed=bool(a.get("fixed")) and start is not None, not_before=start, deadline=deadline,
                     max_block_min=max(a["minutes"], 25) if start else 90, area=a.get("area") or guess(a["title"]),
                     why=a.get("why") or "", source="user", time_windows=None if start else usual_hours(s), notes=a.get("notes") or "",
                     checklist=[{"id": uuid.uuid4().hex[:8], "title": x, "done": False} for x in a.get("steps") or []],
                     remind_min=10 if start else None)
            s.add(t)
            s.flush()
            a["task_id"] = t.id
            undo["created_tasks"].append(t.id)
        elif op in ("update_task", "move_task", "add_steps", "drop_task", "defer_task", "set_reminder"):
            t = s.get(Task, a["task_id"])
            if t is None:
                continue
            keep_task(t)
            if op == "set_reminder":
                t.remind_min, t.alarm = a["remind_min"], a["alarm"]
            elif op == "move_task":
                t.not_before = datetime.fromisoformat(a["start_at"])
                t.fixed = True
                if a.get("minutes"):
                    t.remaining_min = a["minutes"]
                    t.estimate_min = max(t.estimate_min, a["minutes"])
                t.max_block_min = max(t.max_block_min or 25, min(t.remaining_min, 240))
                if t.status in ("pending", "paused"):
                    t.status = "scheduled"
            elif op == "update_task":
                if "minutes" in a:
                    done = max(0, t.estimate_min - t.remaining_min)
                    t.estimate_min, t.remaining_min = a["minutes"], max(5, a["minutes"] - done)
                if "title" in a:
                    t.title = a["title"]
                if "priority" in a:
                    t.importance = {"critical": 5, "high": 4, "normal": 3}[a["priority"]]
                if "fixed" in a:
                    t.fixed = a["fixed"]
                if "deadline" in a:
                    t.deadline = datetime.combine(date.fromisoformat(a["deadline"]), time(22, 0), zone)
                if a.get("notes"):
                    t.notes = (t.notes.rstrip() + "\n\n" if (t.notes or "").strip() else "") + f"From chat ({now:%d %b}): {a['notes']}"
            elif op == "add_steps":
                have = {c.get("title") for c in t.checklist or []}
                t.checklist = [*(t.checklist or []), *({"id": uuid.uuid4().hex[:8], "title": x, "done": False}
                                                       for x in a["steps"] if x not in have)]
            elif op == "drop_task":
                t.status = "dropped"
                s.add(TaskComment(task_id=t.id, body=f"Removed in chat: {a.get('reason') or 'via chat'}", source="ai", intent="drop"))
            else:
                t.not_before = datetime.combine(date.fromisoformat(a["until"]), time(0, 0), zone)
                t.fixed = False
                s.add(TaskComment(task_id=t.id, body=f"Postponed in chat to {a['until']}", source="ai", intent="defer"))
        elif op == "create_goal" and a.get("per_week"):
            from tempus.areas import guess
            from tempus.services import goalsessions

            slug = "".join(c if c.isalnum() else "-" for c in a["title"].lower()).strip("-")[:40] or "goal"
            base, n = slug, 2
            while s.scalar(select(Goal).where(Goal.slug == slug)):
                slug, n = f"{base}-{n}", n + 1
            g = Goal(slug=slug, title=a["title"], why=a.get("why", ""), kind="habit", area=a.get("area") or guess(a["title"]),
                     per_week=a["per_week"], session_min=a["minutes"])
            s.add(g)
            s.flush()
            a["goal_id"] = g.id
            undo["created_goals"].append(g.id)
            if (t := same_task(s, a["title"])) is not None and t.goal_id is None:
                keep_task(t)
                undo["tasks"][str(t.id)]["goal_id"] = None
                t.goal_id = g.id
            undo["created_tasks"] += goalsessions.ensure(s, g)
        elif op == "create_goal":
            p = {"kind": "goal", "title": a["title"], "why": a.get("why", ""), "days": a["days"], "start": a["start"],
                 "minutes": a["minutes"], "area": a.get("area") or "other",
                 "schedule_text": f"{days_text(a['days'])} at {a['start']}, {a['minutes']} min"}
            converse.apply(s, p)
            g = s.scalar(select(Goal).order_by(Goal.id.desc()).limit(1))
            a["goal_id"] = g.id
            undo["created_goals"].append(g.id)
            if (t := same_task(s, a["title"])) is not None and t.goal_id is None:
                keep_task(t)  # the task you already have is this goal's session on its day (no double)
                undo["tasks"][str(t.id)]["goal_id"] = None
                t.goal_id = g.id
        elif op in ("update_goal", "drop_goal"):
            g = s.get(Goal, a["goal_id"])
            if g is None:
                continue
            undo["goals"].setdefault(str(g.id), {"status": g.status, "per_week": g.per_week, "session_min": g.session_min})
            for an in s.scalars(select(Anchor).where(Anchor.goal_id == g.id, Anchor.active.is_(True))):
                undo["anchors"].setdefault(str(an.id), _snap(an, ANCHOR_FIELDS))
                if op == "drop_goal" or (a.get("per_week") and "start" not in a):  # dropped, or now flexible
                    an.active = False
                else:
                    if "start" in a:
                        an.start_time = time.fromisoformat(a["start"])
                    if "minutes" in a:
                        an.duration_min = a["minutes"]
                    if "days" in a:
                        an.days = list(a["days"])
            if op == "update_goal" and (a.get("per_week") or (g.per_week and "minutes" in a)):
                from tempus.services import goalsessions

                g.per_week = a.get("per_week") or g.per_week
                g.session_min = a.get("minutes") or g.session_min or 45
                for b in s.scalars(select(Block).join(Anchor, Anchor.id == Block.anchor_id).where(
                        Anchor.goal_id == g.id, Anchor.active.is_(False), Block.status == "planned", Block.start_at > now)):
                    b.status = "superseded"  # the old fixed slot leaves the timeline
                undo["created_tasks"] += goalsessions.ensure(s, g)
            if op == "drop_goal":
                g.status = "dropped"
                from tempus.services import goalsessions

                for t in goalsessions.sessions(s, g):
                    if t.status not in ("done", "dropped"):
                        keep_task(t)
                        t.status = "dropped"
                # its future slots disappear from the timeline right away
                for b in s.scalars(select(Block).join(Anchor, Anchor.id == Block.anchor_id).where(
                        Anchor.goal_id == g.id, Block.status == "planned", Block.start_at > now)):
                    b.status = "superseded"
        elif op == "start_plan":
            st = Strategy(title=a["title"], raw_input=a["title"] + (f"\nWhy: {a['why']}" if a.get("why") else ""),
                          source="chat", thread_id=f"chat-{uuid.uuid4()}")
            s.add(st)
            s.flush()
            a["strategy_id"] = st.id
    s.flush()
    return undo


def _expand_fill(s: Session, actions: list[dict]) -> list[dict]:
    """fill_free becomes concrete create_task items from the day-filler (your backlog and goals first)."""
    if not any(a["op"] == "fill_free" for a in actions):
        return actions
    from tempus.services import dayfill

    items = dayfill.propose(s).get("items") or []
    out = [a for a in actions if a["op"] != "fill_free"]
    for i in items:
        if i.get("task_id"):
            continue  # existing work: the solver already places it
        st = datetime.fromisoformat(i["start_at"])
        out.append({"op": "create_task", "id": uuid.uuid4().hex[:8], "title": i["title"], "minutes": i["minutes"],
                    "start_at": st.isoformat(), "fixed": False, "priority": "normal", "area": i.get("area") or "",
                    "why": i.get("why") or "", "deadline": None, "steps": [],
                    "label": f"Add “{i['title']}” ({i['minutes']} min, {st:%a %H:%M})"})
    return out


def report(s: Session, actions: list[dict], out) -> list[dict]:
    """What each action really did, read back from the schedule after the replan."""
    now = now_local()
    lines = []
    for a in actions:
        op, ok, text = a["op"], True, a["label"]
        if op in ("create_task", "move_task", "update_task", "add_steps", "add_slot") and a.get("task_id"):
            t = s.get(Task, a["task_id"])
            nb = next_block(s, t.id, now) if t else None
            want = datetime.fromisoformat(a["start_at"]) if a.get("start_at") else None
            if nb is None and op in ("create_task", "move_task"):
                ok, op, text = False, "taken", f"“{t.title}”: no room for it in the next 7 days; tell me what should give way"
            elif op == "add_slot":

                times = [span_words(a0, b0, now) for a0, b0 in task_slots(t) if b0 > now] if t else []
                text = f"“{t.title}” is one task at {len(times)} times: " + "; ".join(times)
            elif nb is not None and want and abs((nb.start_at - want).total_seconds()) > 5 * 60:
                there = what_is_at(s, want, want + timedelta(minutes=t.remaining_min), t.id)
                ok, op, text = False, "taken", (f"“{t.title}”: {when_words(want, now)} is taken" + (f" by {there}" if there else " by something that can't move")
                                                + f". Nearest free: {span_words(nb.start_at, nb.end_at, now)}. Apply to put it there, or tell me what to change")
            elif nb is not None and op == "create_task" and want is None and nb.start_at.date() > now.date() + timedelta(days=1):
                ok, op, text = False, "taken", (f"“{t.title}”: the first time it fits is {span_words(nb.start_at, nb.end_at, now)} "
                                                "(today and tomorrow are full). Apply to put it there, or tell me a time")
            elif nb is not None and op in ("create_task", "move_task") and (busy := busy_overlap(s, nb.start_at, nb.end_at)):
                ok, op, text = False, "taken", (f"“{t.title}” at {span_words(nb.start_at, nb.end_at, now)} is during “{busy}”, when you said you're busy. "
                                                "Apply anyway, or tell me another time")
            elif nb is not None and op in ("create_task", "move_task", "update_task"):
                verb = {"create_task": "Added", "move_task": "Moved", "update_task": "Updated"}[op]
                text = f"{verb} “{t.title}”: {span_words(nb.start_at, nb.end_at, now)}"
            elif op == "add_steps":
                text = f"Added {len(a['steps'])} steps to “{t.title}”"
        elif op == "set_reminder":
            text = a["label"].replace("Remind", "Reminder set:", 1)
        elif op == "drop_task":
            text = f"Removed “{a['title']}”"
        elif op == "defer_task":
            text = f"Postponed “{a['title']}” to {date.fromisoformat(a['until']):%a %d %b}"
        elif op in ("create_goal", "update_goal") and (g := s.get(Goal, a.get("goal_id") or 0)) is not None and g.per_week:
            from tempus.services import goalsessions

            when = sorted(b.start_at for t in goalsessions.sessions(s, g) if t.status not in ("done", "dropped")
                          if (b := next_block(s, t.id, now)) is not None)
            text = (f"{'New goal' if op == 'create_goal' else 'Goal'} “{g.title}”: {goalsessions.describe(s, g)}"
                    + (f"; this week: {', '.join(when_words(w, now) for w in when)}" if when else "; no room left this week"))
        elif op in ("create_goal", "update_goal"):
            g = s.get(Goal, a.get("goal_id") or 0)
            an = s.scalar(select(Anchor).where(Anchor.goal_id == g.id, Anchor.active.is_(True)).limit(1)) if g else None
            nxt = s.scalar(select(Block).where(Block.anchor_id == an.id, Block.status == "planned", Block.start_at > now)
                           .order_by(Block.start_at).limit(1)) if an else None
            text = (f"{'New goal' if op == 'create_goal' else 'Goal'} “{g.title}”: {days_text(an.days).lower()} at "
                    f"{an.start_time:%I:%M %p}".replace(" at 0", " at ") + f", {an.duration_min} min"
                    + (f"; next session {when_words(nxt.start_at, now)}" if nxt else "")
                    + ". Any day's time can be changed: just tell me") if an else a["label"]
        elif op == "drop_goal":
            text = f"Removed goal “{a['title']}” and its future slots"
        elif op == "start_plan":
            text = f"Started a plan for “{a['title']}”: open Plans to pick how to do it"
        elif op == "block_time":
            text = a["label"].replace("Keep", "Kept", 1).replace(" (nothing gets planned then)", ": nothing gets planned then")
        elif op == "unblock_time":
            text = a["label"].replace("Free up", "Freed up", 1)
        lines.append({"text": text, "ok": ok, "op": op, "task_id": a.get("task_id"), "goal_id": a.get("goal_id")})
    touched = {a.get("task_id") for a in actions}
    moved = [m for m in (getattr(out, "moved", None) or []) if m.get("task_id") not in touched]
    for m in moved:  # something fixed (a meeting, a pinned time) must never be pushed aside by a new item
        other = s.get(Task, m["task_id"]) if m.get("task_id") else None
        if other is not None and other.fixed:
            lines.append({"text": f"“{other.title}” is fixed at {datetime.fromisoformat(m['from']):%a %H:%M} but would be pushed to "
                                  f"{datetime.fromisoformat(m['to']):%H:%M}", "ok": False, "op": "clash", "task_id": other.id})
    moved = [m for m in moved if not (m.get("task_id") and (o := s.get(Task, m["task_id"])) is not None and o.fixed)][:4]
    if moved:
        lines.append({"text": "To make room: " + "; ".join(f"“{m['title']}” now {datetime.fromisoformat(m['to']):%a %H:%M}"
                                                         for m in moved), "ok": True, "op": "moved"})
    return lines


def in_words(lines: list[dict]) -> str:
    """The result lines as one sentence for the message itself (the card lists them too)."""
    parts = [ln["text"].rstrip(".") for ln in lines if ln.get("text")][:4]
    return (". ".join(parts) + ".") if parts else ""


IDS = re.compile(r"\b(?:task\s*)?#(\d+)\b", re.I)


def name_ids(s: Session, text: str) -> str:
    """"task #31" → "“Ecommerce platform work”": ids mean nothing to a person."""
    def sub(m: re.Match) -> str:
        t = s.get(Task, int(m.group(1)))
        return f"“{t.title}”" if t else "it"
    return IDS.sub(sub, text or "")


def merge_duplicate_chats(s: Session, prefer: int | None = None) -> int:
    """One chat per piece of work: chats about the same task (by name, including old copies) or the same goal are
    merged into the newest one, messages kept in order. Returns how many chats were folded in."""
    groups: dict[str, list[ChatSession]] = {}
    for cs in s.scalars(select(ChatSession).where(ChatSession.focus_kind.in_(("task", "goal"))).order_by(ChatSession.id)):
        if cs.focus_kind == "task":
            t = s.get(Task, cs.focus_id or 0)
            key = f"task:{norm_title(t.title)}" if t else f"task#{cs.focus_id}"
        else:
            key = f"goal:{cs.focus_id}"
        groups.setdefault(key, []).append(cs)
    folded = 0
    for rows in groups.values():
        if len(rows) < 2:
            continue
        def alive(c: ChatSession) -> bool:
            t = s.get(Task, c.focus_id or 0) if c.focus_kind == "task" else None
            return c.focus_kind != "task" or (t is not None and t.status != "dropped")
        best = max(rows, key=lambda c: (alive(c), c.updated_at or c.created_at, c.id))
        keep = next((c for c in rows if c.id == prefer), best)  # the chat you're in stays (it follows the live task)
        if keep is not best and best.focus_kind == "task" and alive(best):
            keep.focus_id = best.focus_id
        for c in rows:
            if c.id == keep.id:
                continue
            for m in s.scalars(select(ChatMessage).where(ChatMessage.session_id == c.id)):
                m.session_id = keep.id
            if c.draft and not keep.draft:
                keep.draft = c.draft
            s.flush()
            s.delete(c)
            folded += 1
    s.flush()
    return folded


def what_is_at(s: Session, a: datetime, b: datetime, skip_task: int | None = None) -> str:
    """The planned thing(s) in [a, b), by name ("“Walk & dinner”")."""
    rows = [x for x in s.scalars(select(Block).where(Block.status.in_(("planned", "active")), Block.start_at < b, Block.end_at > a))
            if x.task_id != skip_task]
    names = list(dict.fromkeys(f"“{block_title(s, x)}” ({x.start_at:%H:%M}–{x.end_at:%H:%M})" for x in rows))
    return ", ".join(names[:2])


def busy_overlap(s: Session, a: datetime, b: datetime) -> str | None:
    """A busy time (routine) that overlaps [a, b) on that day, even if the planner let a pinned task win."""
    for an in s.scalars(select(Anchor).where(Anchor.kind == "routine", Anchor.active.is_(True))):
        if a.weekday() not in (an.days or []):
            continue
        st = datetime.combine(a.date(), an.start_time, a.tzinfo)
        if st < b and st + timedelta(minutes=an.duration_min) > a:
            return an.title
    return None


def _run(s: Session, actions: list[dict]):
    actions = _expand_fill(s, actions)
    undo = execute(s, actions)
    out = replan(s, trigger="manual", reason="chat: " + "; ".join(a["label"] for a in actions)[:200])
    return actions, undo, out


def preview(s: Session, actions: list[dict]) -> list[dict]:
    """What applying would do, computed in a transaction that is rolled back."""
    nested = s.begin_nested()
    try:
        acts, _, out = _run(s, [dict(a) for a in actions])
        return report(s, acts, out)
    except Exception as e:  # noqa: BLE001 - a preview must never break the conversation
        return [{"text": f"Couldn't preview this: {e}", "ok": False, "op": "error"}]
    finally:
        nested.rollback()


def apply(s: Session, cs: ChatSession, actions: list[dict], read: list[str] | None = None) -> ChatMessage:
    from tempus.services.taskchat import log

    acts, undo, out = _run(s, actions)
    if any(a["op"] in ("drop_task", "add_slot") for a in acts):
        merge_duplicate_chats(s, prefer=cs.id)
    lines = report(s, acts, out)
    for ln in lines:
        log(s, "changed", ln["text"] + " (from chat)", ln.get("task_id"))
    cs.draft = None
    words = in_words(lines)
    head = (f"Done: {words}" if words else "Done.") if all(ln["ok"] for ln in lines) else \
        (f"Done, with one thing to check: {words}" if words else "Done, with one thing to check:")
    return _say(s, cs, head, {"kind": "changes", "status": "applied", "lines": lines, "actions": acts, "undo": undo,
                              "trace": trace(read or [], acts)})


def undo(s: Session, cs: ChatSession, msg: ChatMessage) -> ChatMessage:
    """Put back what an applied change set touched, then re-plan."""
    card = msg.card or {}
    if card.get("kind") != "changes" or card.get("status") != "applied":
        raise ValueError("nothing to undo here")
    u = card.get("undo") or {}
    for tid in u.get("created_tasks", []):
        if (t := s.get(Task, tid)) is not None:
            t.status = "dropped"
    for aid in u.get("created_anchors", []):
        if (an := s.get(Anchor, aid)) is not None:
            an.active = False
    for gid in u.get("created_goals", []):
        if (g := s.get(Goal, gid)) is not None:
            g.status = "dropped"
            for an in s.scalars(select(Anchor).where(Anchor.goal_id == g.id)):
                an.active = False
    for tid, old in (u.get("tasks") or {}).items():
        if (t := s.get(Task, int(tid))) is not None:
            for f, v in old.items():
                if f in ("not_before", "deadline") and v:
                    v = datetime.fromisoformat(v)
                setattr(t, f, v)
    for aid, old in (u.get("anchors") or {}).items():
        if (an := s.get(Anchor, int(aid))) is not None:
            for f, v in old.items():
                setattr(an, f, time.fromisoformat(v) if f == "start_time" else v)
    for gid, old in (u.get("goals") or {}).items():
        if (g := s.get(Goal, int(gid))) is not None:
            for f, v in old.items():
                setattr(g, f, v)
    s.flush()
    replan(s, trigger="manual", reason="chat: undo")
    msg.card = {**card, "status": "undone"}
    from tempus.services.taskchat import log

    log(s, "changed", "Undid a change from chat")
    return _say(s, cs, "Undone: everything is back as it was before that change.")


# ------------------------------------------------------------------------------------------- one turn
def _which_card(s: Session, cands: list[dict], actions: list[dict]) -> dict:
    return {"kind": "which", "candidates": [{"kind": c["kind"], "id": c["id"], "title": c["title"], "detail": c.get("detail", "")}
                                            for c in cands], "actions": actions}


FREE_Q = re.compile(r"\b(free|slots?|available|empty|gaps?|spare)\b", re.I)


def free_answer(s: Session) -> str:
    """Your free slots today and tomorrow (inside your usual hours), straight from the schedule."""
    from tempus.services.freetime import gaps

    now = now_local()
    end = (now + timedelta(days=1)).replace(hour=23, minute=59)
    free = gaps(s, int((end - now).total_seconds() // 3600) + 1)
    if not free:
        return "You have no free time left inside your usual hours today or tomorrow."
    by_day: dict[date, list[str]] = {}
    for a, b in free:
        by_day.setdefault(a.date(), []).append(f"{a:%H:%M}–{b:%H:%M} ({int((b - a).total_seconds() // 60)} min)")
    parts = [("Today" if d == now.date() else "Tomorrow" if d == now.date() + timedelta(days=1) else f"{d:%a %d}")
             + ": " + ", ".join(x) for d, x in by_day.items()]
    total = sum(int((b - a).total_seconds() // 60) for a, b in free)
    return ("Free inside your usual hours. " + "; ".join(parts) + f". That's {total // 60}h {total % 60:02d}m in all. "
            "Want me to fill some of it?")


def same_day(actions: list[dict]) -> list[dict]:
    """A day plan stays on one day: if some of its times already passed today and rolled to tomorrow,
    the whole plan moves to tomorrow (only when the plan spans at most two days)."""
    timed = [a for a in actions if a["op"] == "create_task" and a.get("start_at")]
    days = sorted({datetime.fromisoformat(a["start_at"]).date() for a in timed})
    if len(days) != 2 or (days[1] - days[0]).days != 1:
        return actions
    for a in timed:
        st = datetime.fromisoformat(a["start_at"])
        if st.date() != days[1]:
            st = st.replace(year=days[1].year, month=days[1].month, day=days[1].day)
            a["start_at"] = st.isoformat()
            a["label"] = re.sub(r"\w{3} \d{2}:\d{2}\)$", f"{st:%a %H:%M})", a["label"])
    return actions


MINUTES_SAID = re.compile(r"\b(\d{1,3})\s*(?:min|mins|minutes)\b", re.I)


def fit_move(s: Session, a: dict) -> dict:
    """Moving a task into a gap: if it would run into something fixed that day, shorten it to end a
    break before that (never push a fixed item aside)."""
    t = s.get(Task, a["task_id"])
    start = datetime.fromisoformat(a["start_at"])
    minutes = a.get("minutes") or (t.remaining_min if t else 30)
    end = start + timedelta(minutes=minutes)
    nxt = s.scalar(select(Block).join(Task, Task.id == Block.task_id).where(
        Task.fixed.is_(True), Task.id != a["task_id"], Block.status == "planned",
        Block.start_at > start, Block.start_at < end).order_by(Block.start_at).limit(1))
    if nxt is not None:
        room = int((nxt.start_at - start).total_seconds() // 60) - 10
        if room >= 15:
            a = {**a, "minutes": room, "label": a["label"].split(" (")[0] + f" ({room} min, to end before “{s.get(Task, nxt.task_id).title}”)"}
    return a


BREAK = re.compile(r"^\s*((short|lunch|coffee|tea|quick)\s+)?(break|rest|breather)\b", re.I)
DURATION = re.compile(r"\b\d+\s*(min|mins|minutes|h|hr|hrs|hours?)\b|\b(an|one|half an?)\s+hour\b", re.I)


def shape_day(actions: list[dict], text: str) -> list[dict]:
    """Day plans, made reliable in code: breaks are the planner's job (never tasks), and when no lengths
    were given each item runs until shortly before the next one (a real morning, not 50 minutes)."""
    actions = [a for a in actions if not (a["op"] == "create_task" and BREAK.search(a.get("title") or ""))]
    if DURATION.search(text):
        return actions
    timed = sorted((a for a in actions if a["op"] == "create_task" and a.get("start_at")), key=lambda a: a["start_at"])
    for a, nxt in zip(timed, timed[1:]):
        st, nst = datetime.fromisoformat(a["start_at"]), datetime.fromisoformat(nxt["start_at"])
        room = int((nst - st).total_seconds() // 60) - 15
        if room > a["minutes"]:
            a["minutes"] = min(180, room)
            a["label"] = re.sub(r"\(\d+ min", f"({a['minutes']} min", a["label"], count=1)
    return actions


class _Stages:
    """Records each pipeline stage (what it decided, how long it took) for the "How Tempus did this" view."""

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self._t = _clock()

    def add(self, stage: str, detail: str) -> None:
        now = _clock()
        self.rows.append({"stage": stage, "detail": detail[:300], "ms": int((now - self._t) * 1000)})
        self._t = now


def _clock() -> float:
    import time as _t

    return _t.monotonic()


def _problems(skipped: list[str], lines: list[dict]) -> list[str]:
    return [f"skipped: {x}" for x in skipped] + [ln["text"] for ln in lines if not ln.get("ok")]


def turn(s: Session, cs: ChatSession, text: str, mode: str = "auto") -> list[ChatMessage]:
    """One message through the pipeline: route -> gather -> plan & act -> check -> repair -> apply -> learn.
    mode "auto" applies changes at once (with undo); "ask" previews them and waits for Apply."""
    from tempus.services import profile
    from tempus.services.chat import match_targets

    _say(s, cs, text, role="user")
    st = _Stages()
    convo = _conversation(s, cs, text)
    offline = "The local model isn't running, so I can't read that right now. Start Tempus (tempus up) and send it again; nothing was changed."
    # 1 route: what kind of request, about what (small, fast call)
    try:
        route = llm.complete_json("agent_route", ROUTE_SYSTEM, brief(s, cs) + "\n\n" + convo, ROUTE_SCHEMA, temperature=0.0)
    except llm.LlmUnavailable:
        return [_say(s, cs, offline)]
    intent = route.get("intent") if route.get("intent") in NEEDS else "change"
    about = route.get("about") or {}
    st.add("route", f"{intent}; about {about.get('kind', 'none')}" + (f" “{about.get('name')}”" if about.get("name") else ""))

    # which thing? ask before touching anything if it's ambiguous or another task than this chat's
    target = None
    if about.get("kind") == "task":
        tid = int(about.get("id") or 0)
        target = s.get(Task, tid) if tid else None
        if target is not None and target.status in ("done", "dropped"):
            target = None
        if target is None and about.get("name"):
            cands = [c for c in match_targets(s, about["name"]) if c["kind"] == "task"]
            if len(cands) == 1 or (cands and cands[0]["score"] >= 1.2 and (len(cands) < 2 or cands[1]["score"] < 0.9)):
                target = s.get(Task, cands[0]["id"])
            elif cands and intent in ("change", "reminders"):
                st.add("context", f"“{about['name']}” matches {len(cands)} tasks: asking")
                return [_say(s, cs, "Are you talking about one of these?", {**_which_card(s, cands, []), "retry": text,
                                                                             "pipeline": st.rows})]
        if target is not None and cs.focus_kind == "task" and cs.focus_id != target.id and intent in ("change", "reminders"):
            here = s.get(Task, cs.focus_id)
            st.add("context", f"message is about another task than this chat's: asking")
            return [_say(s, cs, f"This chat is about “{here.title if here else 'another task'}”. Are you talking about “{target.title}”?",
                         {**_which_card(s, [{"kind": "task", "id": target.id, "title": target.title},
                                            {"kind": "task", "id": cs.focus_id, "title": here.title if here else "this task"}], []),
                          "retry": text, "pipeline": st.rows})]
        if target is not None and cs.focus_kind in ("general", "new_task"):
            cs.focus_kind, cs.focus_id = "task", target.id  # the chat now knows what it's about
    elif about.get("kind") == "goal" and cs.focus_kind == "general" and about.get("id") and s.get(Goal, int(about["id"])):
        cs.focus_kind, cs.focus_id = "goal", int(about["id"])
    elif (about.get("kind") == "day" or intent == "plan_day") and cs.focus_kind == "general":
        cs.focus_kind = "day"

    # free time is a fact, not an opinion: answered from the schedule by code, never by the model
    if intent == "question" and FREE_Q.search(text):
        st.add("answer", "free slots computed from the schedule")
        return [_say(s, cs, free_answer(s), {"kind": "info", "trace": trace(["schedule"], []), "pipeline": st.rows})]

    # 2 gather: only the skills this kind of request needs
    ctx, used = context(s, cs, NEEDS[intent])
    st.add("gather", "read " + ", ".join(used))

    # 3 plan & act
    prompt = ctx + f"\n\nREQUEST TYPE: {intent}" + (f" (about task #{target.id} “{target.title}”)" if target else "") + "\n\n" + convo
    try:
        r = llm.complete_json("agent", SYSTEM, prompt, SCHEMA, temperature=0.2)
    except llm.LlmUnavailable:
        return [_say(s, cs, offline)]
    st.add("plan", " → ".join(r.get("plan") or []) or "(no steps)")
    if intent in ("question", "talk") and (r.get("actions") or CLAIM.search(r.get("reply") or "")):
        # it wants to set something up after all: handle it as a change (one more call, no guessing)
        intent = "change"
        ctx, used = context(s, cs, NEEDS[intent])
        prompt = ctx + f"\n\nREQUEST TYPE: {intent}" + (f" (about task #{target.id} “{target.title}”)" if target else "") + "\n\n" + convo
        try:
            r = llm.complete_json("agent", SYSTEM, prompt, SCHEMA, temperature=0.2)
        except llm.LlmUnavailable:
            return [_say(s, cs, offline)]
        st.add("re-route", "the reply wanted to change something: handled as a change")
    if intent in ("question", "talk"):
        r["actions"] = [a for a in r.get("actions") or [] if False]  # questions never change anything
    if target is not None:  # the router resolved the task: fill in ids the model left out
        for a in r.get("actions") or []:
            if a.get("op") in ("update_task", "move_task", "add_steps", "drop_task", "defer_task", "set_reminder") and not a.get("task_id"):
                a["task_id"] = target.id

    # 4 check (validate + test-run on a copy of the schedule) and 5 repair once if something doesn't hold
    actions, skipped = validate(s, cs, r.get("actions") or [])
    if intent == "plan_day":
        actions = shape_day(same_day(actions), text)
    actions = [fit_move(s, a) if a["op"] == "move_task" else a for a in actions]
    said = MINUTES_SAID.search(text)
    for a in actions:  # "remind me 15 minutes before": their number, not a default
        if a["op"] == "set_reminder" and said:
            a["remind_min"] = int(said.group(1))
            a["label"] = re.sub(r"Remind \d+ min", f"Remind {a['remind_min']} min", a["label"])
    lines = preview(s, actions) if actions else []
    problems = _problems(skipped, lines)
    st.add("check", f"{len(actions)} action(s) valid" + (f"; problems: {'; '.join(problems)}" if problems else "; all fit"))
    if problems and intent not in ("question", "talk"):
        try:
            r2 = llm.complete_json("agent_repair", SYSTEM + "\n\n" + REPAIR, prompt + "\n\nYOUR ACTIONS: "
                                   + "; ".join(a["label"] for a in actions) + "\nPROBLEMS:\n- " + "\n- ".join(problems),
                                   SCHEMA, temperature=0.1)
            a2, s2 = validate(s, cs, r2.get("actions") or [])
            l2 = preview(s, a2) if a2 else []
            if len(_problems(s2, l2)) < len(problems):
                r, actions, skipped, lines = {**r, "reply": r2.get("reply") or r.get("reply")}, a2, s2, l2
                st.add("repair", f"fixed: {len(problems) - len(_problems(s2, l2))} of {len(problems)} problem(s)")
            else:
                st.add("repair", "couldn't improve it; keeping the first version")
        except llm.LlmUnavailable:
            st.add("repair", "model unavailable")

    if cs.title in ("New chat", "Chat") and (r.get("session_title") or "").strip():
        cs.title = r["session_title"].strip()[:60]
    # 7 learn
    learned = profile.remember(s, r.get("remember") or [], source="chat")
    if learned:
        st.add("learn", "; ".join(learned))
    reply = name_ids(s, (r.get("reply") or "").strip())
    note = (" (I skipped " + "; ".join(skipped) + ".)") if skipped else ""
    tail = (" Noted in your profile: " + "; ".join(x.split(": ", 1)[1] for x in learned) + ".") if learned else ""
    if not actions:
        if CLAIM.search(reply) and intent not in ("question", "talk"):  # never pretend something was done
            reply = "I haven't changed anything yet. Tell me what to set (e.g. “research 3–5 pm today”) or say “plan it for me”."
        return [_say(s, cs, (reply or "Tell me a bit more?") + note + tail,
                     {"kind": "info", "trace": trace(used, []), "pipeline": st.rows})]
    if CLAIM.search(reply):
        reply = ""
    # touching a task they didn't mention (the model restating or "tidying" the plan) never happens on its own
    said_words = set(norm_title(text).split())
    focus_ids = {cs.focus_id if cs.focus_kind == "task" else None, target.id if target else None}
    stray = [a for a in actions if a["op"] in ("move_task", "drop_task", "defer_task", "update_task", "add_slot")
             and a.get("task_id") not in focus_ids and not (set(norm_title(a.get("title") or "").split()) & said_words)]
    if stray:
        mode = "ask"
        st.add("hold", "changes to tasks you didn't mention: " + "; ".join(a["title"] for a in stray)[:200])
    if any(ln.get("op") in ("clash", "taken") for ln in lines):
        # the time they wanted is taken (or busy, or something fixed would move): never decide that alone
        mode = "ask"
        st.add("hold", "the asked-for time isn't free: asking first")
        if not reply:
            reply = "That time isn't free."
    # 6 apply (or wait for Apply) and report from the real schedule
    if mode == "ask":
        cs.draft = {"actions": merge((cs.draft or {}).get("actions") or [], actions)}
        lines = preview(s, cs.draft["actions"])
        st.add("preview", f"{len(cs.draft['actions'])} change(s) waiting for Apply")
        words = in_words(lines)
        text_out = (reply + "\n\n" if reply else "") + (f"Here's what I'd do: {words}\n" if words else "")
        return [_say(s, cs, text_out + "Press Apply to do it, or tell me what to change." + note + tail,
                     {"kind": "changes", "status": "pending", "lines": lines, "actions": cs.draft["actions"],
                      "trace": trace(used, cs.draft["actions"]), "pipeline": st.rows})]
    out = [_say(s, cs, reply + note + tail)] if (reply or note or tail) else []
    # only what this message asked for is applied; anything else still waiting keeps waiting for Apply
    new_keys = {_key(a) for a in actions}
    waiting = [a for a in (cs.draft or {}).get("actions") or [] if _key(a) not in new_keys]
    done = apply(s, cs, actions, read=used)
    if waiting:
        cs.draft = {"actions": waiting}
    st.add("apply", f"{len(done.card['lines'])} result(s) read back from the schedule")
    done.card = {**done.card, "pipeline": st.rows}
    out.append(done)
    return out


def choose(s: Session, cs: ChatSession, msg: ChatMessage, kind: str, item_id: int | None, mode: str = "auto") -> list[ChatMessage]:
    """Your answer to "Are you talking about…?": focus the chat on it, then handle what you asked."""
    card = msg.card or {}
    if card.get("kind") != "which" or card.get("answered"):
        raise ValueError("not an open question")
    msg.card = {**card, "answered": True}
    retry = card.get("retry") or ""
    if kind == "task" and item_id:
        t = s.get(Task, item_id)
        if t is None:
            raise ValueError("task not found")
        cs.focus_kind, cs.focus_id = "task", t.id
        if cs.title in ("New chat", "Chat"):
            cs.title = t.title[:60]
        follow = f"{retry} (I mean “{t.title}”)"
    else:
        cs.focus_kind, cs.focus_id = "new_task", None
        follow = f"{retry} (this is something new)"
    if not retry:
        return [_say(s, cs, "Got it. What would you like to do with it?")]
    return turn(s, cs, follow, mode)  # your request again, now that the chat knows what it's about
