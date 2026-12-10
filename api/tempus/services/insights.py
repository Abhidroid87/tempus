"""Tempus's read of how you're doing, from your own records (no model call, so it's instant and exact):
today's numbers against yesterday, this week against last, your streak, your best focus hour, why you
pause most, where your time goes by life area, how your day ratings trend, and what experiments showed.
The Dashboard's stat counters and its "Insights & feedback" card both come from here."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Block, Checkin, Experiment, PauseLog, SessionLog, Task
from tempus.services.planner import now_local

REASON = {"sleepy": "feeling sleepy", "lost_focus": "losing focus", "urgent_work": "urgent work", "blocked": "being blocked", "break": "a break", "other": "something else"}


def _span(day, zone):
    a = datetime.combine(day, time(0, 0), zone)
    return a, a + timedelta(days=1)


def _focus(s: Session, a, b) -> int:
    return sum(x.actual_min for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= a, SessionLog.ended_at < b)))


def _blocks(s: Session, a, b) -> tuple[int, int]:
    rows = list(s.scalars(select(Block).where(Block.task_id.is_not(None), Block.start_at >= a, Block.start_at < b,
                                              Block.status.in_(("planned", "active", "done", "paused", "missed")))))
    return sum(1 for x in rows if x.status == "done"), len(rows)


def build(s: Session) -> dict:
    from tempus.services import rewards

    now = now_local()
    zone, today = now.tzinfo, now.date()
    t0, t1 = _span(today, zone)
    y0, _ = _span(today - timedelta(days=1), zone)
    w0 = t0 - timedelta(days=6)
    pw0 = w0 - timedelta(days=7)
    focus_today, focus_yday = _focus(s, t0, t1), _focus(s, y0, t0)
    week, last_week = _focus(s, w0, t1), _focus(s, pw0, w0)
    done, planned = _blocks(s, t0, t1)
    wdone, wplanned = _blocks(s, w0, t1)
    streak = 0
    for i in range(0, 60):
        a, b = _span(today - timedelta(days=i), zone)
        if _focus(s, a, b) > 0:
            streak += 1
        elif i > 0:
            break
    earned_today = sum(r["minutes"] for r in rewards.ledger(s, days=2)
                       if r["kind"] == "earn" and t0 <= datetime.fromisoformat(str(r["created_at"])) < t1)
    sessions = list(s.scalars(select(SessionLog).where(SessionLog.ended_at >= now - timedelta(days=28))))
    by_hour: Counter = Counter()
    by_area: Counter = Counter()
    for x in sessions:
        by_hour[x.started_at.astimezone(zone).hour] += x.actual_min
        t = s.get(Task, x.task_id)
        if t is not None and x.ended_at >= w0:
            by_area[t.area or "other"] += x.actual_min
    pauses = Counter(p.reason for p in s.scalars(select(PauseLog).where(PauseLog.paused_at >= now - timedelta(days=14))))
    reviews = list(s.scalars(select(Checkin).where(Checkin.kind == "shutdown", Checkin.day >= today - timedelta(days=13))
                             .order_by(Checkin.day)))
    exps = list(s.scalars(select(Experiment).where(Experiment.outcome.is_not(None)).order_by(Experiment.day.desc()).limit(3)))

    points: list[dict] = []
    if last_week or week:
        change = round((week - last_week) / last_week * 100) if last_week else None
        points.append({"kind": "trend", "text": f"{week // 60}h {week % 60:02d}m of focus in the last 7 days"
                       + (f", {abs(change)}% {'more' if change >= 0 else 'less'} than the week before." if change is not None else ".")})
    if wplanned:
        points.append({"kind": "plan", "text": f"You finished {wdone} of {wplanned} planned blocks this week ({round(wdone / wplanned * 100)}%)."})
    if by_hour:
        h = by_hour.most_common(1)[0][0]
        points.append({"kind": "energy", "text": f"You get the most done starting around {h:02d}:00. Hard work goes best there."})
    if pauses:
        r, n = pauses.most_common(1)[0]
        points.append({"kind": "friction", "text": f"Your most common pause reason lately is {REASON.get(r, r)} ({n}×)."
                       + (" A short walk before the block may help." if r in ("sleepy", "lost_focus") else "")})
    if by_area:
        a, m = by_area.most_common(1)[0]
        points.append({"kind": "balance", "text": f"Most of this week went to {a} ({m // 60}h {m % 60:02d}m)."
                       + ("" if len(by_area) > 1 else " Nothing else got focused time yet.")})
    for e in exps:
        points.append({"kind": "experiment", "text": f"Experiment {e.day:%a}: {e.label.split(':', 1)[-1].strip()[:90]} "
                       f"→ {'it worked' if e.outcome == 'worked' else 'it did not help' if e.outcome == 'did_not' else 'unclear'}."})
    last = reviews[-1] if reviews else None
    headline = ("A strong start today." if focus_today > focus_yday and focus_today >= 60 else
                "Quiet so far today; the next block is a good place to start." if focus_today == 0 else
                "Steady progress today.")
    return {
        "stats": {"focus_today_min": focus_today, "focus_yesterday_min": focus_yday, "blocks_done": done, "blocks_planned": planned,
                  "streak_days": streak, "earned_today_min": earned_today, "week_focus_min": week, "last_week_focus_min": last_week},
        "headline": headline, "points": points[:6],
        "areas": dict(by_area.most_common()),
        "ratings": [{"day": c.day.isoformat(), "rating": c.rating, "helpful": c.helpful} for c in reviews],
        "last_review": {"day": last.day.isoformat(), "rating": last.rating, "tags": last.tags,
                        "reply": (last.adjustments or {}).get("reply"), "changes": (last.adjustments or {}).get("changes", [])} if last else None,
    }


def days(s: Session, n: int = 7) -> list[dict]:
    """Planned vs. done focus minutes per day (no ActivityWatch calls: cheap enough for every sync)."""
    now = now_local()
    out = []
    for i in range(n - 1, -1, -1):
        d = now.date() - timedelta(days=i)
        a, b = _span(d, now.tzinfo)
        planned = sum(int((x.end_at - x.start_at).total_seconds() // 60) for x in s.scalars(select(Block).where(
            Block.task_id.is_not(None), Block.start_at >= a, Block.start_at < b,
            Block.status.in_(("planned", "active", "done", "paused", "missed")))))
        out.append({"date": d.isoformat(), "planned_min": planned, "done_min": _focus(s, a, b)})
    return out
