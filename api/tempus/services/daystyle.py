"""Your day, planned by Tempus and reshaped by how it felt.

Morning: `day_plan()` describes today's plan in plain words (how much focus, how many blocks, breaks,
what changed since your last review) and proposes how to use free time, within your focus target.
Evening: `review()` takes how the day felt, whether the plan helped, quick tags ("too much",
"not enough breaks") and your own words. It nudges three knobs that the solver and day-fill use:
  break_min      recovery gap between task blocks (solver constraint)
  max_block_min  longest single block (caps every task's block size)
  focus_cap_min  how much focused work a day should hold (day-fill budget + overload warning)
Changes are small, bounded, explained, logged to `ai_activity` and kept in `plan_style.history`, so
one bad day can't swing your plan and you can always see why it changed. What you say about
yourself in a review is saved to your profile as your own words (no inference, no confirmation needed).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import Block, Checkin, PlanStyle, Task
from tempus.services.planner import now_local

BOUNDS = {"break_min": (0, 30), "max_block_min": (25, 120), "focus_cap_min": (60, 600)}
# tag -> {knob: delta}. Steps are deliberately small; repeated reviews move further.
RULES: dict[str, dict[str, int]] = {
    "too_much": {"focus_cap_min": -30},
    "stressed": {"focus_cap_min": -30, "break_min": +5},
    "too_little": {"focus_cap_min": +30},
    "few_breaks": {"break_min": +5},
    "many_breaks": {"break_min": -5},
    "blocks_too_long": {"max_block_min": -15},
    "blocks_too_short": {"max_block_min": +15},
    "good_pace": {},
}
TAGS = list(RULES)
LABELS = {
    "too_much": "too much work", "stressed": "stressful", "too_little": "could do more", "few_breaks": "not enough breaks",
    "many_breaks": "too many breaks", "blocks_too_long": "blocks too long", "blocks_too_short": "blocks too short",
    "good_pace": "good pace",
}
KNOB_NAMES = {"break_min": "breaks between blocks", "max_block_min": "longest block", "focus_cap_min": "daily focus target"}

READ_SCHEMA = {
    "type": "object",
    "properties": {
        "tags": {"type": "array", "items": {"type": "string", "enum": TAGS}},
        "about_me": {"type": "string"},
        "reply": {"type": "string"},
    },
    "required": ["tags", "about_me", "reply"],
}
READ_SYSTEM = """Someone reviewed how their planned day went. Read their words.
tags: which of these their words clearly say (none if unclear): too_much, stressed, too_little,
few_breaks, many_breaks, blocks_too_long, blocks_too_short, good_pace.
about_me: one short sentence in their voice ONLY if they state a lasting preference about how they work
(e.g. "I focus better after a walk"), else "".
reply: one warm, specific sentence acknowledging what they said (no advice lists). JSON only."""


def get(s: Session) -> PlanStyle:
    st = s.get(PlanStyle, 1)
    if st is None:
        st = PlanStyle(id=1, break_min=10, max_block_min=90, focus_cap_min=300, history=[])
        s.add(st)
        s.flush()
    return st


def style_dict(st: PlanStyle) -> dict:
    return {"break_min": st.break_min, "max_block_min": st.max_block_min, "focus_cap_min": st.focus_cap_min,
            "history": (st.history or [])[-10:]}


def _day_bounds(day: date, zone) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0, 0), zone)
    return start, start + timedelta(days=1)


def focus_minutes(s: Session, day: date) -> int:
    """Task-block minutes planned (or done) on a day."""
    a, b = _day_bounds(day, now_local().tzinfo)
    blocks = s.scalars(select(Block).where(Block.task_id.is_not(None), Block.start_at >= a, Block.start_at < b,
                                           Block.status.in_(("planned", "active", "done", "paused"))))
    return sum(int((x.end_at - x.start_at).total_seconds() // 60) for x in blocks)


def day_plan(s: Session, day: date | None = None) -> dict:
    """Today's plan in plain words, plus what changed after your last review."""
    now = now_local()
    day = day or now.date()
    st = get(s)
    a, b = _day_bounds(day, now.tzinfo)
    blocks = list(s.scalars(select(Block).where(Block.start_at >= a, Block.start_at < b, Block.task_id.is_not(None),
                                                Block.status.in_(("planned", "active", "done", "paused")))
                            .order_by(Block.start_at)))
    titles = {t.id: t.title for t in s.scalars(select(Task).where(Task.id.in_([x.task_id for x in blocks])))}
    focus = sum(int((x.end_at - x.start_at).total_seconds() // 60) for x in blocks)
    distinct = list(dict.fromkeys(titles[x.task_id] for x in blocks))
    last = s.scalar(select(Checkin).where(Checkin.kind == "shutdown", Checkin.day < day)
                    .order_by(Checkin.day.desc(), Checkin.id.desc()).limit(1))
    reviewed = s.scalar(select(Checkin).where(Checkin.kind == "shutdown", Checkin.day == day).limit(1)) is not None
    h = lambda m: f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"  # noqa: E731
    lines = []
    if blocks:
        lines.append(f"{h(focus)} of focused work in {len(blocks)} blocks across {len(distinct)} "
                     f"task{'s' if len(distinct) != 1 else ''}, with {st.break_min}-minute breaks between them"
                     + (f" and no block longer than {st.max_block_min} min." if st.max_block_min < 120 else "."))
        if focus > st.focus_cap_min:
            lines.append(f"That's more than your {h(st.focus_cap_min)} target. Consider moving something.")
        elif focus < st.focus_cap_min - 30:
            lines.append(f"There's room for about {h(st.focus_cap_min - focus)} more if you want it.")
    else:
        lines.append(f"Nothing is scheduled yet. Your target is {h(st.focus_cap_min)} of focused work.")
    changed = (last.adjustments or {}).get("changes") if last else None
    # the evening recap: what actually happened today (shown as a card after the review)
    from tempus.models import SessionLog
    from tempus.services import rewards

    done_min = sum(x.actual_min for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= a, SessionLog.ended_at < b)))
    earned = sum(r["minutes"] for r in rewards.ledger(s, days=2)
                 if r["kind"] == "earn" and a <= datetime.fromisoformat(str(r["created_at"])) < b)
    return {
        "date": day.isoformat(), "focus_min": focus, "blocks": len(blocks), "tasks": distinct,
        "style": style_dict(st), "overloaded": focus > st.focus_cap_min, "summary": " ".join(lines),
        "since_review": changed or [], "last_review": {"day": last.day.isoformat(), "rating": last.rating,
                                                        "tags": last.tags} if last else None,
        "recap": {"done_min": done_min, "blocks_done": sum(1 for x in blocks if x.status == "done"),
                  "blocks_planned": len(blocks), "earned_min": earned},
        "repeat_offer": repeat_offer(s, day) if (now.hour >= 17 and day == now.date()) else [],
        "reviewed_today": reviewed, "review_due": not reviewed and (now.hour >= 18 or not any(x.end_at > now for x in blocks)),
    }


def review(s: Session, day: date, rating: int, helpful: str | None, tags: list[str], comment: str,
           energy: int | None = None, source: str = "pc", use_llm: bool = True) -> dict:
    """Store the review, read the comment, adjust tomorrow's shape a little, and say what changed."""
    from tempus.services.taskchat import log

    tags = [t for t in dict.fromkeys(tags) if t in RULES]
    reply, about = "", ""
    if comment.strip() and use_llm:
        try:
            out = llm.complete_json("day_review", READ_SYSTEM,
                                    f"Rating {rating}/5, plan helpful: {helpful or '?'}. Their words: {comment}", READ_SCHEMA)
            tags = list(dict.fromkeys([*tags, *[t for t in out.get("tags") or [] if t in RULES]]))
            reply, about = (out.get("reply") or "").strip(), (out.get("about_me") or "").strip()
        except llm.LlmUnavailable:
            pass  # the tags you tapped still count
    if rating <= 2 and not tags:
        tags = ["too_much"]  # a hard day with no reason given: ease off slightly
    st = get(s)
    deltas: dict[str, int] = {}
    for t in tags:
        for k, d in RULES[t].items():
            deltas[k] = deltas.get(k, 0) + d
    changes = []
    for k, d in deltas.items():
        lo, hi = BOUNDS[k]
        old = getattr(st, k)
        new = max(lo, min(hi, old + max(-45, min(45, d))))  # one review moves a knob at most 45 min
        if new != old:
            setattr(st, k, new)
            changes.append({"knob": k, "from": old, "to": new,
                            "text": f"{KNOB_NAMES[k]} {old} → {new} min"})
    because = ", ".join(LABELS[t] for t in tags)
    if changes:
        st.history = [*(st.history or []), {"day": day.isoformat(), "because": because, "changes": changes}][-60:]
        log(s, "changed", "Adjusted your days after the review" + (f" ({because})" if because else "") + ": "
            + "; ".join(c["text"] for c in changes))
    if about:
        from tempus.services.profile import get as get_profile

        p = get_profile(s)
        p.summary = {**(p.summary or {}), "in_your_words": [*(p.summary or {}).get("in_your_words", []), about][-20:]}
        log(s, "learned", f"Saved to your profile: “{about}”")
    c = Checkin(day=day, kind="shutdown", rating=rating, energy=energy, note=comment.strip(), source=source,
                helpful=helpful, tags=tags, adjustments={"changes": [x["text"] for x in changes], "reply": reply})
    s.add(c)
    s.flush()
    if not reply:
        reply = ("Thanks. I'll shape tomorrow around that." if changes else
                 "Thanks. Keeping tomorrow the same, since this pace seems to work.")
    return {"tags": tags, "changes": [x["text"] for x in changes], "reply": reply, "style": style_dict(st),
            "saved_about_you": about}


def update_style(s: Session, values: dict) -> PlanStyle:
    """Manual edit from Settings; kept in the history like review changes."""
    st = get(s)
    changes = []
    for k, (lo, hi) in BOUNDS.items():
        if k in values and values[k] is not None:
            new, old = max(lo, min(hi, int(values[k]))), getattr(st, k)
            if new != old:
                setattr(st, k, new)
                changes.append({"knob": k, "from": old, "to": new, "text": f"{KNOB_NAMES[k]} {old} → {new} min"})
    if changes:
        st.history = [*(st.history or []), {"day": now_local().date().isoformat(), "because": "you changed it",
                                            "changes": changes}][-60:]
    s.flush()
    return st


def repeat_offer(s: Session, day: date | None = None) -> list[dict]:
    """"Same again tomorrow?": what you chose and finished today (your free-time picks and your own
    one-off tasks), at the same times tomorrow. Only an offer; nothing is created until you say yes."""
    from tempus.models import SessionLog

    now = now_local()
    day = day or now.date()
    a, b = _day_bounds(day, now.tzinfo)
    seen, out = set(), []
    for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= a, SessionLog.ended_at < b).order_by(SessionLog.started_at)):
        t = s.get(Task, x.task_id)
        if t is None or t.id in seen or t.practice or t.strategy_id or t.fixed:
            continue  # plan steps and meetings aren't routines
        seen.add(t.id)
        start = x.started_at.astimezone(now.tzinfo) + timedelta(days=1)
        out.append({"title": t.title, "minutes": max(15, int(x.actual_min or t.estimate_min)), "area": t.area,
                    "start_at": start.isoformat(), "label": f"{start:%H:%M} {t.title}"})
    return out[:8]


def repeat(s: Session, items: list[dict]) -> list[int]:
    """Create tomorrow's copies you kept (flexible Tier 3, starting at the same time)."""
    from tempus.services.taskchat import log

    ids = []
    for it in items:
        start = datetime.fromisoformat(it["start_at"])
        m = max(10, int(it.get("minutes") or 30))
        t = Task(title=str(it["title"])[:200], tier=3, importance=3, estimate_min=m, remaining_min=m, min_block_min=min(25, m),
                 not_before=start, area=it.get("area") or "other", source="ai", why="Same as yesterday (you chose to repeat it)")
        s.add(t)
        s.flush()
        ids.append(t.id)
    if items:
        log(s, "planned", f"Repeating {len(items)} thing(s) from today tomorrow: " + ", ".join(i["title"] for i in items[:4]))
    return ids
