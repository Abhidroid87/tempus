"""A long-term goal as its own page: its recurring slot (time, days, length), the lessons you work on
inside it, how it's going, and a conversation with the AI about THIS goal only. Same rule as tasks:
the AI proposes (move the slot, change days or length, add a lesson, pause the goal), you Apply."""
from __future__ import annotations

from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus import windows as tw
from tempus.models import Anchor, Block, Goal, GoalComment, Task
from tempus.odds import goal_odds
from tempus.services.planner import now_local
from tempus.services.profile import context as profile_context

DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "start": {"type": "string"},
        "minutes": {"type": "integer"},
        "days": {"type": "array", "items": {"type": "string", "enum": DAY_NAMES}},
        "add_lessons": {"type": "array", "items": {"type": "string"}},
        "pause": {"type": "boolean"},
    },
    "required": ["reply", "start", "minutes", "days", "add_lessons", "pause"],
}
SYSTEM = """You are Tempus, talking with someone about ONE of their long-term goals and its recurring slot.
Answer briefly (2-4 sentences). Ask ONE question if something important is unclear (what level they're
at, what they want to work on next, what gets in the way). Only fill a change field when they ask for it
or agree to your suggestion: start = new slot time HH:MM 24-hour ("6 am" = 06:00), minutes = new session
length, days = new days, add_lessons = specific things to work on inside this goal's sessions, pause =
true only if they want to stop it for now. Otherwise "" / 0 / [] / false. JSON only."""


def slot(s: Session, g: Goal) -> Anchor | None:
    return s.scalar(select(Anchor).where(Anchor.goal_id == g.id, Anchor.kind == "goal").order_by(Anchor.id).limit(1))


def _slot_dict(a: Anchor | None) -> dict | None:
    if a is None:
        return None
    days = sorted(a.days or [])
    return {"start": a.start_time.strftime("%H:%M"), "minutes": a.duration_min, "days": [DAY_NAMES[d] for d in days],
            "days_text": tw.format([{"days": days, "start": "00:00", "end": "00:01"}]).rsplit(" ", 1)[0],
            "flex_min": a.flex_min, "active": a.active}


def detail(s: Session, g: Goal) -> dict:
    from tempus.services.converse import practice_for_goal

    now = now_local()
    a = slot(s, g)
    upcoming = list(s.scalars(select(Block).where(Block.anchor_id == a.id, Block.status.in_(("planned", "active")),
                                                  Block.end_at > now).order_by(Block.start_at).limit(5))) if a else []
    comments = s.scalars(select(GoalComment).where(GoalComment.goal_id == g.id).order_by(GoalComment.created_at, GoalComment.id))
    return {
        "slug": g.slug, "title": g.title, "why": g.why, "area": g.area, "kind": g.kind, "status": g.status,
        "slot": _slot_dict(a), "odds": goal_odds(s, g, now),
        "upcoming": [{"id": b.id, "start_at": b.start_at.isoformat(), "end_at": b.end_at.isoformat(), "status": b.status} for b in upcoming],
        "lessons": practice_for_goal(s, g.id),
        "comments": [{"id": c.id, "body": c.body, "source": c.source, "change_set": c.change_set,
                      "created_at": c.created_at.isoformat()} for c in comments],
    }


def update(s: Session, g: Goal, values: dict) -> list[str]:
    """Direct edits from the goal page (you made them, so no proposal step). Returns what changed."""
    from tempus.services.converse import clock

    changed = []
    for k in ("title", "why", "area"):
        if values.get(k) is not None and getattr(g, k) != values[k]:
            setattr(g, k, values[k])
            changed.append(k)
    a = slot(s, g)
    if a is None and values.get("start"):
        a = Anchor(kind="goal", title=g.title, goal_id=g.id, start_time=time.fromisoformat(clock(values["start"])),
                   duration_min=int(values.get("minutes") or 30), flex_min=60, days=list(range(7)), why=g.why)
        s.add(a)
        changed.append("slot")
    elif a is not None:
        if values.get("start"):
            a.start_time = time.fromisoformat(clock(values["start"]))
            changed.append("start")
        if values.get("minutes"):
            a.duration_min = max(10, min(240, int(values["minutes"])))
            changed.append("minutes")
        if values.get("days"):
            a.days = sorted({tw._day(d) for d in values["days"]})
            changed.append("days")
        if values.get("title"):
            a.title = values["title"]
    if values.get("status") in ("active", "paused"):
        g.status = values["status"]
        if a is not None:
            a.active = values["status"] == "active"
        changed.append("status")
    s.flush()
    return changed


def _prompt(s: Session, g: Goal, body: str) -> str:
    from tempus.services.converse import practice_for_goal

    a = slot(s, g)
    sl = _slot_dict(a)
    thread = list(s.scalars(select(GoalComment).where(GoalComment.goal_id == g.id).order_by(GoalComment.id.desc()).limit(12)))[::-1]
    lines = [f"Now: {now_local():%A %Y-%m-%d %H:%M}", profile_context(s) or "",
             f"Goal: {g.title}. Why: {g.why or '(not given)'}",
             f"Slot: {sl['days_text']} at {sl['start']}, {sl['minutes']} min" if sl else "Slot: none yet",
             "Working on: " + ("; ".join(x["title"] for x in practice_for_goal(s, g.id)) or "nothing specific"),
             "Conversation so far:", *[f"{'You' if c.source == 'ai' else 'Them'}: {c.body}" for c in thread],
             *[("Your proposal still waiting for Apply/Discard: " + "; ".join(r.get("label", "") for r in c.change_set.get("rows", []))
                + ". If they ask to change it, propose the revised version (it replaces this one).")
               for c in [c for c in thread if c.change_set and c.change_set.get("status") == "proposed"][-1:]],
             f"Them: {body}"]
    return "\n".join(x for x in lines if x)


def reply(s: Session, g: Goal, body: str, source: str = "pc") -> dict:
    out = llm.complete_json("goal_chat", SYSTEM, _prompt(s, g, body), SCHEMA, temperature=0.3)
    s.add(GoalComment(goal_id=g.id, body=body.strip(), source=source))
    s.flush()
    from tempus.services.converse import clock

    sl = _slot_dict(slot(s, g)) or {}
    rows: list[dict] = []
    try:
        start = clock(out["start"]) if out.get("start") else None
    except ValueError:
        start = None
    if start and start != sl.get("start"):
        rows.append({"field": "start", "to": start, "label": f"Move the slot to {start}" + (f" (was {sl['start']})" if sl else "")})
    if out.get("minutes") and int(out["minutes"]) != sl.get("minutes"):
        rows.append({"field": "minutes", "to": int(out["minutes"]), "label": f"Sessions of {int(out['minutes'])} min"
                     + (f" (was {sl['minutes']})" if sl else "")})
    if out.get("days") and out["days"] != sl.get("days"):
        rows.append({"field": "days", "to": out["days"], "label": "Days: " + ", ".join(d.title() for d in out["days"])})
    lessons = [x.strip()[:120] for x in out.get("add_lessons") or [] if x and x.strip()][:5]
    if lessons:
        rows.append({"field": "lessons", "to": lessons, "label": "Work on: " + " · ".join(lessons)})
    if out.get("pause"):
        rows.append({"field": "status", "to": "paused", "label": "Pause this goal for now"})
    for i, r in enumerate(rows):
        r["id"] = f"r{i + 1}"
    cs = {"status": "proposed", "rows": rows} if rows else None
    if cs:  # a revised proposal replaces the one still waiting
        for old in s.scalars(select(GoalComment).where(GoalComment.goal_id == g.id, GoalComment.change_set.isnot(None))):
            if (old.change_set or {}).get("status") == "proposed":
                old.change_set = {**old.change_set, "status": "revised"}
    answer = GoalComment(goal_id=g.id, body=(out.get("reply") or "Noted.").strip(), source="ai", change_set=cs)
    s.add(answer)
    s.flush()
    return {"reply": answer.body, "change_set": cs, "comment_id": answer.id}


def apply_changes(s: Session, g: Goal, comment_id: int, row_ids: list[str] | None = None, discard: bool = False) -> dict:
    from tempus.services.taskchat import log

    c = s.get(GoalComment, comment_id)
    cs = c.change_set if c and c.goal_id == g.id else None
    if not cs or cs.get("status") != "proposed":
        raise ValueError("those changes were already handled")
    if discard:
        c.change_set = {**cs, "status": "discarded"}
        return {"applied": []}
    rows = [r for r in cs["rows"] if row_ids is None or r["id"] in row_ids]
    values: dict = {}
    for r in rows:
        if r["field"] == "lessons":
            for title in r["to"]:
                s.add(Task(title=title, tier=3, importance=3, estimate_min=60, remaining_min=60, goal_id=g.id, practice=True,
                           why=g.why, area=g.area, checklist=[], source="ai"))
        else:
            values[r["field"]] = r["to"]
    update(s, g, values)
    c.change_set = {**cs, "status": "applied", "applied": [r["id"] for r in rows]}
    for r in rows:
        log(s, "changed", f"{g.title}: {r['label']} (you applied it)")
    s.flush()
    return {"applied": [r["label"] for r in rows]}


def next_slot_text(s: Session, g: Goal) -> str | None:
    a = slot(s, g)
    if a is None:
        return None
    now = now_local()
    for i in range(8):
        d = now.date() + timedelta(days=i)
        st = datetime.combine(d, a.start_time, now.tzinfo)
        if d.weekday() in (a.days or []) and st > now:
            return f"{st:%a %H:%M}"
    return None

