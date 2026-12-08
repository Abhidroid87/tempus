"""Conversational planning: the model talks with you one question at a time, decides for itself
what you're describing, and proposes something concrete only when it has what it needs.

What it can set up (it decides, you confirm):
  goal       a long-term skill/habit (learning piano, a language, fitness): needs a recurring slot
  goal_item  a specific lesson/piece/chapter inside an existing goal ("learn Clair de Lune"): it
             appears as a subtask in every slot of that goal until you say it's done
  task       a one-off thing with a time and duration
  plan       a multi-step project: goes through Draft -> options -> Lock with what you already said
  drop/defer change something existing (handled by the "why?" change card)
Your profile (hours, energy, goals) is in the prompt, so it proposes times instead of asking for them.
Nothing is created until you press Confirm on the proposal.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus import windows as tw
from tempus.models import Anchor, ChatMessage, Goal, Strategy, Task
from tempus.services.planner import now_local, replan
from tempus.services.profile import availability as profile_availability
from tempus.services.profile import context as profile_context

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "ready": {"type": "boolean"},
        "kind": {"type": "string", "enum": ["goal", "goal_item", "task", "plan", "drop", "defer", "question"]},
        "title": {"type": "string"},
        "why": {"type": "string"},
        "goal_slug": {"type": "string"},
        "days": {"type": "array", "items": {"type": "string", "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}},
        "start": {"type": "string"},
        "minutes": {"type": "integer"},
        "deadline": {"type": "string"},
        "time_windows": {"type": "string"},
        "target": {"type": "string"},
        "until": {"type": "string"},
        "area": {"type": "string", "enum": ["work", "learning", "health", "home", "money", "people", "other"]},
        "steps": {"type": "array", "items": {"type": "string"}},
        "start_at": {"type": "string"},
        "fixed": {"type": "boolean"},
        "priority": {"type": "string", "enum": ["normal", "high", "critical"]},
        "remind_min": {"type": "integer"},
    },
    "required": ["reply", "ready", "kind", "title", "why", "goal_slug", "days", "start", "minutes", "deadline",
                 "time_windows", "target", "until"],
}

SYSTEM = """You are Tempus, a calm personal planner having a conversation. Each reply asks at most ONE
short question, or (when ready) briefly says what you will set up and asks them to confirm.

Decide yourself what they are describing; never ask them to classify it:
- "goal": a skill or habit that takes months (learning an instrument or language, fitness, a degree).
  It needs a recurring practice slot: days, start time (HH:MM, 24-hour: "6 am" = 06:00, "7 pm" = 19:00) and
  minutes per session. Use the time they said; if they didn't say one, propose one from their profile
  (free hours, energy) and ask them to confirm instead of asking open questions.
- "goal_item": something specific inside one of their EXISTING goals (a song for piano, a chapter, a
  technique). Set goal_slug. It is practised inside that goal's slots, so do not ask for a time slot;
  ask by when they want it done if they haven't said (deadline YYYY-MM-DD).
- "task": a one-off thing. Needs a rough duration (minutes) and WHEN. If they name a time ("at 6 am",
  "tomorrow 18:30") put it in start_at as YYYY-MM-DDTHH:MM (24-hour, local; "6 am" = 06:00, "6 pm" = 18:00).
  Otherwise use deadline (YYYY-MM-DD) and/or time_windows like "Mon-Fri 18:00-21:00". If they haven't said
  when, ASK (suggest a concrete time from their free hours) instead of guessing.
- "plan": a multi-step project. Needs a deadline (or none) and when they can work on it.
- "drop" / "defer": they want to remove or postpone something existing (put its name in target; until for defer).
- "question": anything else; answer it in reply with ready=false.
area: the life area it belongs to (work, learning, health, home, money, people, other).
fixed: true for meetings, appointments, calls, classes or anything with other people or a set start
(it is pinned exactly at start_at and everything else moves around it); such things are priority "high".
priority: "critical" only when missing it has serious consequences, "high" for important or time-bound
things, else "normal". remind_min: minutes before to remind them if they ask (meetings default 10), else 0.
steps: for a task or goal_item, 3-7 short concrete steps you both can agree on; the first is a starter
that takes under 10 minutes (e.g. "Open last year's report"). [] for other kinds.
Only ask about what is missing AND matters. If something is obvious, assume it and mention it.
Set ready=true only when you have enough to set it up. Leave unknown fields "" / 0 / []. JSON only."""

HISTORY = 12


def _history(s: Session) -> list[ChatMessage]:
    """Messages of the current conversation: everything after the last finished proposal."""
    rows = list(s.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(40)))
    out: list[ChatMessage] = []
    for m in rows:
        if m.card and (m.card.get("kind") == "thread_end" or m.card.get("thread_end")):
            break
        out.append(m)
    return list(reversed(out))[-HISTORY:]


def _context(s: Session) -> str:
    now = now_local()
    goals = list(s.scalars(select(Goal).where(Goal.status == "active")))
    from tempus.services.retention import memories

    lines = [f"Now: {now:%A %Y-%m-%d %H:%M}", profile_context(s) or "No profile yet."]
    past = memories(s, limit=8)
    if past:
        lines.append("What happened with similar work before (use it for estimates and approach):\n- " + "\n- ".join(past))
    if goals:
        lines.append("Their existing goals:")
        for g in goals:
            items = [t.title for t in s.scalars(select(Task).where(Task.goal_id == g.id, Task.practice.is_(True),
                                                                   Task.status.not_in(("done", "dropped"))))]
            lines.append(f"- {g.slug}: {g.title}" + (f" (practising now: {'; '.join(items)})" if items else ""))
    return "\n".join(lines)


def missing_when(r: dict, convo_text: str) -> str | None:
    """A question to ask instead of guessing, when a task or goal has no "when" at all.
    Returns None when the time is known (or they said any time is fine)."""
    said_any = any(w in convo_text.lower() for w in ("any time", "anytime", "whenever", "doesn't matter", "dont care", "don't care"))
    if said_any:
        return None
    if r.get("kind") == "task" and not (r.get("start_at") or r.get("deadline") or r.get("time_windows")):
        return "When would you like to do it? Give me a time (like “tomorrow 6 am”) or a window, or say “any time”."
    if r.get("kind") == "goal" and not r.get("start"):
        return "What time of day suits this best, and on which days? (e.g. “weekdays 6 am, 30 minutes”)"
    return None


def turn(s: Session, text: str) -> dict:
    """One conversational turn: returns the model's structured reading of the conversation so far."""
    convo = "\n".join(f"{'Them' if m.role == 'user' else 'You'}: {m.content}" for m in _history(s))
    return llm.complete_json("converse", SYSTEM, f"{_context(s)}\n\nConversation:\n{convo}\nThem: {text}", SCHEMA,
                             temperature=0.3)


def clock(text: str) -> str:
    """'6', '6am', '6:30 pm', '18:00', '0630' -> 'HH:MM' (24-hour). Raises ValueError if unreadable."""
    import re

    m = re.fullmatch(r"\s*(\d{1,2})(?::?(\d{2}))?\s*([ap]\.?m\.?)?\s*", str(text).lower())
    if not m:
        raise ValueError(f"can't read time {text!r}")
    h, mm, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return tw._hhmm(f"{h}:{mm:02d}")


def _start_at(raw: str | None) -> str | None:
    """Normalise the model's start_at to 'YYYY-MM-DDTHH:MM' in the future, or None."""
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).strip().replace(" ", "T")[:16])
    except ValueError:
        return None
    now = now_local()
    dt = dt.replace(tzinfo=now.tzinfo)
    if dt < now - timedelta(minutes=10):  # "6 am" said after 6 am means tomorrow
        dt += timedelta(days=1)
    return dt.strftime("%Y-%m-%dT%H:%M")


def proposal_from(s: Session, r: dict) -> dict | None:
    """Turn a ready reading into a concrete proposal card (validated; nothing written)."""
    out = _proposal(s, r)
    if out is not None:
        from tempus.areas import AREAS, guess

        out["area"] = r.get("area") if r.get("area") in AREAS and r.get("area") != "other" else guess(out["title"])
        if out["kind"] in ("task", "goal_item"):
            out["steps"] = [x.strip()[:120] for x in r.get("steps") or [] if x and x.strip()][:7]
            out["estimate_hint"] = estimate_hint(s, out["area"])
    return out


def estimate_hint(s: Session, area: str) -> str | None:
    """How your estimates usually go in this area (finished tasks with sessions), as a plain sentence."""
    from sqlalchemy import func

    from tempus.models import SessionLog

    rows = s.execute(select(Task.estimate_min, func.sum(SessionLog.actual_min)).join(SessionLog, SessionLog.task_id == Task.id)
                     .where(Task.area == area, Task.status == "done").group_by(Task.id, Task.estimate_min)
                     .order_by(Task.id.desc()).limit(8)).all()
    if len(rows) < 3:
        return None
    ratio = sum(a for _, a in rows) / max(1, sum(e for e, _ in rows))
    if abs(ratio - 1) < 0.1:
        return f"Your last {len(rows)} {area} tasks took about as long as planned."
    return (f"Your last {len(rows)} {area} tasks took about {round(abs(ratio - 1) * 100)}% "
            f"{'longer' if ratio > 1 else 'less'} than planned.")


STEPS_SCHEMA = {"type": "object", "properties": {"steps": {"type": "array", "items": {"type": "string"}}},
                "required": ["steps"]}
GRANULARITY = {"coarse": "2-3 big steps", "normal": "4-6 steps", "fine": "6-9 small steps of 10-20 minutes"}


def regenerate_steps(s: Session, p: dict, granularity: str) -> list[str]:
    """Re-cut the draft's steps coarser or finer (the Coarse / Normal / Fine control)."""
    out = llm.complete_json(
        "draft_steps",
        "Break one task into concrete steps a person can tick off. The first step is a starter that takes "
        "under 10 minutes. Short imperative phrases. JSON only.",
        f"Task: {p['title']}\nWhy: {p.get('why') or '-'}\nTime: about {p.get('minutes') or '?'} min\n"
        f"Granularity: {GRANULARITY.get(granularity, GRANULARITY['normal'])}",
        STEPS_SCHEMA, temperature=0.3)
    return [x.strip()[:120] for x in out.get("steps") or [] if x and x.strip()][:9]


def _proposal(s: Session, r: dict) -> dict | None:
    kind = r.get("kind")
    if kind == "goal":
        try:
            days = sorted({tw._day(d) for d in r.get("days") or []}) or list(range(7))
            start = clock(r.get("start") or "18:30")
            if start == "24:00":
                return None
        except (TypeError, ValueError):
            return None
        minutes = max(10, min(240, int(r.get("minutes") or 30)))
        label = tw.format([{"days": days, "start": start, "end": start}]).rsplit(" ", 1)[0]
        return {"kind": "goal", "title": r["title"], "why": r.get("why", ""), "days": days, "start": start,
                "minutes": minutes, "schedule_text": f"{label} at {start}, {minutes} min"}
    if kind == "goal_item":
        goal = s.scalar(select(Goal).where(Goal.slug == r.get("goal_slug")))
        if goal is None:
            return None
        return {"kind": "goal_item", "title": r["title"], "why": r.get("why", ""), "goal_slug": goal.slug,
                "goal_title": goal.title, "deadline": r.get("deadline") or None}
    if kind == "task":
        start_at = _start_at(r.get("start_at"))
        fixed = bool(r.get("fixed")) and start_at is not None
        return {"kind": "task", "title": r["title"], "why": r.get("why", ""), "minutes": max(5, int(r.get("minutes") or 30)),
                "deadline": r.get("deadline") or None, "start_at": start_at, "fixed": fixed,
                # fixed-time things (meetings) are at least high priority
                "priority": ("critical" if r.get("priority") == "critical" else "high") if fixed
                else (r.get("priority") if r.get("priority") in ("normal", "high", "critical") else "normal"),
                "remind_min": int(r.get("remind_min") or 0) or (10 if fixed else None),
                # a stated time wins; otherwise what you said, else your usual hours
                "time_windows": r.get("time_windows") or ("any" if start_at else (profile_availability(s) or "any"))}
    if kind == "plan":
        return {"kind": "plan", "title": r["title"], "why": r.get("why", ""), "deadline": r.get("deadline") or None,
                "time_windows": r.get("time_windows") or profile_availability(s) or "any"}
    return None


def _checklist(p: dict) -> list[dict]:
    """The steps you agreed on in the draft become the task's subtasks."""
    from uuid import uuid4 as _id

    return [{"id": _id().hex[:8], "title": x.strip()[:120], "done": False} for x in p.get("steps") or [] if x and x.strip()][:12]


def apply(s: Session, p: dict, run_strategy=None) -> str:
    """Create what the confirmed proposal describes; returns a one-line summary."""
    now = now_local()
    zone = now.tzinfo
    kind = p["kind"]
    if kind == "goal":
        slug = "".join(c if c.isalnum() else "-" for c in p["title"].lower()).strip("-")[:40] or "goal"
        base, n = slug, 2
        while s.scalar(select(Goal).where(Goal.slug == slug)):
            slug, n = f"{base}-{n}", n + 1
        g = Goal(slug=slug, title=p["title"], why=p.get("why", ""), kind="habit", area=p.get("area") or "other")
        s.add(g)
        s.flush()
        s.add(Anchor(kind="goal", title=p["title"], goal_id=g.id, start_time=time.fromisoformat(p["start"]),
                     duration_min=int(p["minutes"]), flex_min=60, days=[int(d) for d in p["days"]], why=p.get("why", "")))
        s.flush()
        replan(s, trigger="manual", reason=f"new goal {slug}")
        return f"Set up “{p['title']}” as a long-term goal: {p['schedule_text']}, with a little flexibility to fit your day."
    if kind == "goal_item":
        g = s.scalar(select(Goal).where(Goal.slug == p["goal_slug"]))
        deadline = datetime.combine(date.fromisoformat(p["deadline"]), time(22, 0), zone) if p.get("deadline") else None
        s.add(Task(title=p["title"][:200], tier=3, importance=3, estimate_min=60, remaining_min=60, goal_id=g.id,
                   checklist=_checklist(p), area=p.get("area") or g.area,
                   practice=True, deadline=deadline, why=p.get("why") or g.why, source="user"))
        s.flush()
        when = f" by {deadline:%a %d %b}" if deadline else ""
        return (f"Added “{p['title']}” to {g.title}{when}. It will show up as a subtask in every {g.title} slot "
                "until you mark it done; tell your journal how it's going and I'll keep it updated.")
    if kind == "task":
        deadline = datetime.combine(date.fromisoformat(p["deadline"]), time(22, 0), zone) if p.get("deadline") else None
        minutes = int(p["minutes"])
        start_at = datetime.fromisoformat(p["start_at"]).replace(tzinfo=zone) if p.get("start_at") else None
        windows = tw.parse(p["time_windows"]) if p.get("time_windows") and p["time_windows"] != "any" else None
        fixed = bool(p.get("fixed")) and start_at is not None
        t = Task(title=p["title"][:200], tier=2, estimate_min=minutes, remaining_min=minutes, min_block_min=min(25, minutes),
                 importance={"critical": 5, "high": 4}.get(p.get("priority") or "", 3), fixed=fixed,
                 remind_min=p.get("remind_min"), alarm=bool(p.get("alarm")),
                 area=p.get("area") or "other", checklist=_checklist(p), not_before=start_at,
                 max_block_min=max(minutes, 25) if start_at else 90,  # an appointment-like task stays in one piece
                 deadline=deadline, why=p.get("why", ""), time_windows=None if start_at else windows)
        s.add(t)
        s.flush()
        out = replan(s, trigger="insert", reason=f"chat task {p['title']}", new_task_id=t.id)
        first = next((c for c in sorted(out.chunks, key=lambda c: c.start) if c.task_id == t.id), None)
        moved = [m for m in out.moved if m.get("task_id") != t.id]
        shifted = (" To make room I moved " + ", ".join(f"“{m.get('title')}”" for m in moved[:3])
                   + (f" and {len(moved) - 3} more" if len(moved) > 3 else "") + ".") if moved else ""
        if out.conflict and fixed:
            return (f"Pinned “{p['title']}” at {start_at:%a %H:%M}, but it clashes with something that can't move. "
                    "Open it to choose what gives way.")
        if start_at and first and first.start > start_at + timedelta(minutes=5):
            return (f"Added “{p['title']}” ({minutes} min). {start_at:%a %H:%M} was already taken, so it starts at "
                    f"{first.start:%a %H:%M}. Make it a fixed time to keep {start_at:%H:%M} and move the rest.")
        return (f"{'Pinned' if fixed else 'Scheduled'} “{p['title']}” ({minutes} min)"
                + (f" at {first.start:%a %H:%M}." if first else ".") + shifted)
    if kind == "plan" and run_strategy is not None:
        import uuid

        st = Strategy(title=p["title"], raw_input=p.get("raw", p["title"]) + (f"\nWhy: {p['why']}" if p.get("why") else ""),
                      source="chat", thread_id=f"chat-{uuid.uuid4()}")
        s.add(st)
        s.flush()
        run_strategy(st, {"deadline": p.get("deadline") or "", "start": "", "cognitive_demand": "mixed",
                          "mode": "lenient", "goal": "", "time_windows": p.get("time_windows") or "any"})
        return f"Drafted “{p['title']}” into steps and priced two ways to do it: pick one below."
    if kind == "plan":  # no strategy runner available: leave it for the PC to draft
        st = Strategy(title=p["title"], raw_input=p.get("raw", p["title"]), source="chat", thread_id=f"chat-{uuid4()}")
        s.add(st)
        s.flush()
        return f"Saved “{p['title']}”; I'll draft it and ask you to pick an option."
        raise ValueError(f"cannot apply {kind}")


def practice_for_goal(s: Session, goal_id: int | None) -> list[dict]:
    """Open practice items of a goal, shown as subtasks in each of its slots."""
    if not goal_id:
        return []
    return [{"id": t.id, "title": t.title, "deadline": t.deadline.isoformat() if t.deadline else None, "notes": t.notes}
            for t in s.scalars(select(Task).where(Task.goal_id == goal_id, Task.practice.is_(True),
                                                  Task.status.not_in(("done", "dropped"))).order_by(Task.deadline.nulls_last()))]


def preview(s: Session, p: dict) -> dict | None:
    """Where a proposal would land, as a before/after strip of that day (dry-run solver, nothing saved)."""
    from tempus.models import Block
    from tempus.scheduler.model import TaskSpec

    now = now_local()
    if p["kind"] == "task":
        windows = None if p.get("start_at") else (tw.parse(p["time_windows"]) if p.get("time_windows") and p["time_windows"] != "any" else None)
        deadline = datetime.combine(date.fromisoformat(p["deadline"]), time(22, 0), now.tzinfo) if p.get("deadline") else None
        start_at = datetime.fromisoformat(p["start_at"]).replace(tzinfo=now.tzinfo) if p.get("start_at") else None
        spec = TaskSpec(-1, tier=2, remaining_min=int(p["minutes"]), deadline=deadline, not_before=start_at,
                        max_block_min=max(int(p["minutes"]), 25) if start_at else 90,
                        min_block_min=min(25, int(p["minutes"])),
                        windows=tw.materialize(windows, now.date(), (now + timedelta(days=7)).date(), now.tzinfo) if windows else None)
        try:
            out = replan(s, trigger="manual", dry_run=True, extra_tasks=(spec,), extra_titles={-1: p["title"]})
        except Exception:  # noqa: BLE001 - a preview must never break the conversation
            return None
        new = sorted((c for c in out.chunks if c.task_id == -1), key=lambda c: c.start)
        if not new:
            return None
        day = new[0].start.date()
        after_new = [{"start_at": c.start.isoformat(), "end_at": c.end.isoformat(), "title": p["title"], "new": True}
                     for c in new if c.start.date() == day]
    elif p["kind"] == "goal":
        nxt = next((now.date() + timedelta(days=i) for i in range(8)
                    if (now.date() + timedelta(days=i)).weekday() in p["days"]
                    and datetime.combine(now.date() + timedelta(days=i), time.fromisoformat(p["start"]), now.tzinfo) > now), None)
        if nxt is None:
            return None
        day = nxt
        st = datetime.combine(day, time.fromisoformat(p["start"]), now.tzinfo)
        after_new = [{"start_at": st.isoformat(), "end_at": (st + timedelta(minutes=int(p["minutes"]))).isoformat(),
                      "title": p["title"], "new": True}]
    else:
        return None
    a = datetime.combine(day, time(0, 0), now.tzinfo)
    existing = [{"start_at": b.start_at.isoformat(), "end_at": b.end_at.isoformat(), "title": "", "new": False}
                for b in s.scalars(select(Block).where(Block.status.in_(("planned", "active")), Block.task_id.is_not(None),
                                                       Block.start_at >= a, Block.start_at < a + timedelta(days=1)))]
    return {"day": day.isoformat(), "before": existing, "after": existing + after_new}
