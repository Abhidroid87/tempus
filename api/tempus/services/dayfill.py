"""Anti-idle day strategy: fill the empty parts of your available hours with things that matter
to you, proposed first and locked only after you confirm.

Gaps come from your profile's hours minus everything already planned. Each gap gets at most
a few clear things, in this order: backlog work (highest priority first), the next step you
wrote in a goal journal, then your profile aspirations. Fresh-mind work is kept out of your
low-energy hours, blocks follow your preferred session length, long blocks get a short buffer,
and some time is left as real rest. New fillers are Tier 3, so they never push real work.
The proposal is dry-run through the real solver so you see where each piece would land.
"""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Goal, GoalJournal, Profile, Task
from tempus.services.freetime import gaps
from tempus.services.planner import now_local, replan

MIN_GAP = 30
MAX_FILLS = 6
BUFFER_AFTER = 45  # a block this long or longer gets a short breather after it
BUFFER_MIN = 10
REST_SHARE = 0.2   # keep roughly a fifth of free time genuinely free
MAX_SESSIONS = 2   # a goal or aspiration can take up to two sessions a day (backlog tasks: once)
MAX_FILLS = 8


def _hour_range(text: str | None) -> tuple[int, int] | None:
    """'07:00-11:00' -> (7, 11); 'after 21:00' / 'after 9pm' -> (21, 24)."""
    if not text:
        return None
    t = text.lower()
    m = re.search(r"(\d{1,2})(?::\d{2})?\s*(am|pm)?\s*[-–to]+\s*(\d{1,2})(?::\d{2})?\s*(am|pm)?", t)
    if m:
        a, b = int(m.group(1)) % 24, int(m.group(3)) % 24
        a += 12 if m.group(2) == "pm" and a < 12 else 0
        b += 12 if m.group(4) == "pm" and b < 12 else 0
        return (a, b or 24)
    m = re.search(r"after\s*(\d{1,2})(?::\d{2})?\s*(am|pm)?", t)
    if m:
        h = int(m.group(1)) + (12 if m.group(2) == "pm" and int(m.group(1)) < 12 else 0)
        return (h % 24, 24)
    return None


def _in(rng: tuple[int, int] | None, at: datetime) -> bool:
    return bool(rng) and rng[0] <= at.hour < rng[1]


def candidates(s: Session, summary: dict) -> list[dict]:
    pool: list[dict] = []
    for t in s.scalars(select(Task).where(Task.status == "pending", Task.remaining_min > 0, Task.practice.is_(False))
                       .order_by(Task.tier, Task.importance.desc(), Task.created_at)):
        pool.append({"key": f"task:{t.id}", "task_id": t.id, "title": t.title, "minutes": t.remaining_min,
                     "fresh": t.cognitive_demand == "fresh_mind", "source": "backlog", "goal_id": t.goal_id,
                     "why": t.why or "In your backlog with no slot yet."})
    week_ago = now_local().date() - timedelta(days=7)
    for g in s.scalars(select(Goal).where(Goal.status == "active", Goal.kind == "habit")):
        j = s.scalar(select(GoalJournal).where(GoalJournal.goal_id == g.id, GoalJournal.entry_date >= week_ago,
                                                GoalJournal.next_ideas != "").order_by(GoalJournal.entry_date.desc()).limit(1))
        if j:
            step = j.next_ideas.strip().splitlines()[0].lstrip("-• ").strip()[:120]
            pool.append({"key": f"goal:{g.slug}", "title": f"{g.title}: {step}", "minutes": 40, "fresh": True,
                         "source": "journal", "goal_id": g.id, "why": f"Your own next step from the journal. {g.why}".strip()})
        else:  # no recent journal: still give the goal a practice slot
            pool.append({"key": f"goal:{g.slug}", "title": f"Practice: {g.title}", "minutes": 30, "fresh": False,
                         "source": "goal", "goal_id": g.id, "why": g.why or "A long-term goal you set."})
    open_titles = " ".join(t.lower() for t in s.scalars(select(Task.title).where(Task.status.not_in(("done", "dropped")))))
    for a in summary.get("aspirations", []) or []:
        if a.get("title") and a["title"].lower() not in open_titles:
            pool.append({"key": f"aspiration:{a['title']}", "title": f"Work on: {a['title']}", "minutes": 60, "fresh": True,
                         "source": "profile", "goal_id": None, "why": a.get("why") or "One of the things you said you want."})
    return pool


def propose(s: Session, hours: int | None = None) -> dict:
    now = now_local()
    prof = s.get(Profile, 1)
    sm = (prof.summary or {}) if prof else {}
    if hours is None:  # the rest of today
        midnight = datetime.combine(now.date() + timedelta(days=1), time(0, 0), now.tzinfo)
        hours = max(1, int((midnight - now).total_seconds() // 3600) + 1)
    from tempus.models import Block
    from tempus.services import daystyle

    style = daystyle.get(s)
    cap, rest_gap = style.focus_cap_min, style.break_min  # leave your break length between items
    # a gap that touches a task block starts/ends a break's length away from it (the solver insists)
    task_edges = list(s.scalars(select(Block).where(Block.task_id.is_not(None), Block.status.in_(("planned", "active")),
                                                    Block.end_at >= now - timedelta(days=1))))
    ends = {b.end_at for b in task_edges}
    starts = {b.start_at for b in task_edges}
    free = []
    for a, b in gaps(s, hours):
        a = a + timedelta(minutes=rest_gap) if a in ends else a
        b = b - timedelta(minutes=rest_gap) if b in starts else b
        if (b - a).total_seconds() >= MIN_GAP * 60:
            free.append((a, b))
    total_free = sum(int((b - a).total_seconds() // 60) for a, b in free)
    block = int(sm.get("preferred_block_min") or 50)
    peak, low = _hour_range(sm.get("peak_hours")), _hour_range(sm.get("low_hours"))
    room = max(0, cap - daystyle.focus_minutes(s, now.date()))
    budget = min(total_free * (1 - REST_SHARE), room)
    pool, uses, items = candidates(s, sm), {}, []

    for a, b in free:
        cur = a
        while (b - cur).total_seconds() >= MIN_GAP * 60 and len(items) < MAX_FILLS and budget >= MIN_GAP:
            room = int((b - cur).total_seconds() // 60)
            limit = lambda c: 1 if c["source"] == "backlog" else MAX_SESSIONS  # noqa: E731
            last = items[-1]["key"] if items else None
            fits = [c for c in pool if uses.get(c["key"], 0) < limit(c) and not (c["fresh"] and _in(low, cur))
                    and c["key"] != last]  # never the same thing twice in a row
            if not fits:
                break
            # unplaced backlog first, then variety (least used), fresh-mind work preferred in peak hours
            fits.sort(key=lambda c: (c["source"] != "backlog", uses.get(c["key"], 0), not (c["fresh"] and _in(peak, cur))))
            c = fits[0]
            m = max(MIN_GAP, min(c["minutes"], room, block, style.max_block_min, int(budget)))
            m -= m % 5
            n = uses[c["key"]] = uses.get(c["key"], 0) + 1
            items.append({**{k: v for k, v in c.items() if k != "fresh"}, "key": f"{c['key']}#{n}",
                          "title": c["title"] + (f" (session {n})" if n > 1 else ""), "fresh_mind": c["fresh"], "minutes": m,
                          "gap_start": a.isoformat(), "gap_end": b.isoformat(), "start_at": cur.isoformat()})
            budget -= m
            cur += timedelta(minutes=m + max(rest_gap, BUFFER_MIN if m >= BUFFER_AFTER else 0))

    filled = sum(i["minutes"] for i in items)
    reasons = []
    if items:
        reasons.append(f"You have {total_free} min free inside your hours; this uses {filled} min and keeps "
                       f"{total_free - filled} min as real rest.")
        reasons.append(f"It stays within your daily focus target of {cap} min, which your reviews adjust.")
        if sm.get("pitfalls"):
            reasons.append(f"Unstructured stretches are where {', '.join(sm['pitfalls'][:2])} tend to win, "
                           "so each gap gets one clear thing to do.")
        if sm.get("aspirations"):
            reasons.append("It favours what you said you want: " + "; ".join(a["title"] for a in sm["aspirations"][:2]) + ".")
        if low:
            reasons.append(f"Deep work stays out of your low-energy hours ({sm.get('low_hours')}).")
        reasons.append("New items are optional (Tier 3): they only use free time and never push your real work.")
    preview = _dry_run(s, items) if items else {}
    for i in items:
        i["planned_start"] = preview.get(i["key"])
    return {"free_min": total_free, "fill_min": filled, "items": items, "reasons": reasons,
            "gaps": [{"start_at": a.isoformat(), "end_at": b.isoformat()} for a, b in free]}


def _new_task(i: dict) -> Task:
    return Task(title=i["title"][:200], tier=3, importance=3, estimate_min=i["minutes"], remaining_min=i["minutes"],
                min_block_min=min(25, i["minutes"]), max_block_min=max(i["minutes"], 25),
                cognitive_demand="fresh_mind" if i.get("fresh_mind") else "free_time", goal_id=i.get("goal_id"),
                why=i.get("why", ""), source="ai", not_before=datetime.fromisoformat(i["start_at"]),
                deadline=datetime.fromisoformat(i["gap_end"]))


def _apply(s: Session, items: list[dict]) -> dict[str, int]:
    ids: dict[str, int] = {}
    for i in items:
        if i.get("task_id"):
            t = s.get(Task, i["task_id"])
            if t is None:
                continue
            t.not_before = datetime.fromisoformat(i["start_at"])
            ids[i["key"]] = t.id
        else:
            t = _new_task(i)
            s.add(t)
            s.flush()
            ids[i["key"]] = t.id
    s.flush()
    return ids


def _dry_run(s: Session, items: list[dict]) -> dict[str, str | None]:
    nested = s.begin_nested()
    try:
        ids = _apply(s, items)
        out = replan(s, trigger="manual", dry_run=True)
        first: dict[int, str] = {}
        for c in sorted(out.chunks, key=lambda c: c.start):
            if c.task_id is not None and c.task_id not in first:
                first[c.task_id] = c.start.isoformat()
        return {k: first.get(v) for k, v in ids.items()}
    finally:
        nested.rollback()


def confirm(s: Session, items: list[dict]) -> dict:
    """Lock what you kept (possibly edited minutes) and replan once."""
    kept = [i for i in items if i.get("accepted", True) and int(i.get("minutes", 0)) >= 5]
    ids = _apply(s, kept)
    out = replan(s, trigger="manual", reason=f"day fill: {len(kept)} item(s)")
    if kept:
        from tempus.services.taskchat import log

        log(s, "planned", "Filled free time with " + ", ".join(i["title"] for i in kept[:4]) + ("…" if len(kept) > 4 else ""))
    return {"locked": len(kept), "task_ids": list(ids.values()), "plan": out.summary()}
