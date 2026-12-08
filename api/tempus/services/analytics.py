"""Analytics for the dashboard: planned vs done vs real PC time, when you stall, when you're
sharp, how goal odds move, and the drift check behind the (at most once per block) nudge."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.config import preferences, settings
from tempus.models import Block, Goal, PauseLog, SessionLog, Task
from tempus.odds import goal_odds
from tempus.services import activity
from tempus.services.planner import minutes, now_local


def _distracting(app: str, title: str) -> bool:
    text = f"{app} {title}".lower()
    return any(word in text for word in preferences().planning.distracting)


def daily(s: Session, days: int = 7) -> dict:
    zone, today = settings().zone, now_local().date()
    out, apps = [], Counter()
    available = False
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        start = datetime.combine(d, time(0, 0), zone)
        end = start + timedelta(days=1)
        blocks = s.scalars(select(Block).where(Block.start_at >= start, Block.start_at < end, Block.task_id.is_not(None),
                                               Block.status.not_in(("superseded",))))
        planned = sum(minutes(b.end_at - b.start_at) for b in blocks if b.status != "preempted")
        done = sum(x.actual_min for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= start,
                                                                            SessionLog.ended_at < end)))
        aw = activity.day(d)
        available = available or aw["available"]
        pc = distracted = 0.0
        for e in aw["events"]:
            m = (datetime.fromisoformat(e["end_at"]) - datetime.fromisoformat(e["start_at"])).total_seconds() / 60
            pc += m
            apps[e["app"]] += m
            if _distracting(e["app"], e["title"]):
                distracted += m
        out.append({"date": d.isoformat(), "planned_min": planned, "done_min": done,
                    "pc_active_min": round(pc), "distracted_min": round(distracted)})
    return {"activitywatch": available, "days": out,
            "top_apps": [{"app": a, "minutes": round(m)} for a, m in apps.most_common(8)]}


def patterns(s: Session, days: int = 90) -> dict:
    """Pause heatmap (weekday x 2-hour bucket) and an energy proxy per hour from session ratings."""
    zone, since = settings().zone, now_local() - timedelta(days=days)
    heat: dict[str, list[list[int]]] = defaultdict(lambda: [[0] * 12 for _ in range(7)])
    for p in s.scalars(select(PauseLog).where(PauseLog.paused_at >= since)):
        at = p.paused_at.astimezone(zone)
        heat[p.reason][at.weekday()][at.hour // 2] += 1
        heat["all"][at.weekday()][at.hour // 2] += 1
    by_hour: dict[int, list[SessionLog]] = defaultdict(list)
    for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= since)):
        by_hour[x.started_at.astimezone(zone).hour].append(x)
    energy = []
    for h in range(24):
        xs = by_hour.get(h, [])
        if xs:
            good = sum(1 for x in xs if x.difficulty in ("easy", "balanced"))
            energy.append({"hour": h, "sessions": len(xs), "smooth_share": round(good / len(xs), 2),
                           "overrun": round(sum(x.actual_min for x in xs) / max(1, sum(x.planned_min for x in xs)), 2)})
    return {"pause_heatmap": dict(heat), "energy_by_hour": energy, "window_days": days}


def odds_trend(s: Session, goal: Goal, weeks: int = 8) -> list[dict]:
    now = now_local()
    out = []
    for w in range(weeks - 1, -1, -1):
        at = now - timedelta(weeks=w)
        o = goal_odds(s, goal, at)
        out.append({"week_end": at.date().isoformat(), "p_hit": round(o["p_hit_target"], 3), "mean": round(o["mean"], 3),
                    "lo": round(o["ci90"][0], 3), "hi": round(o["ci90"][1], 3), "n": o["n"]})
    return out


def drift(s: Session) -> dict:
    """Minutes spent in distracting apps since the running task block started."""
    block = s.scalar(select(Block).where(Block.status == "active", Block.task_id.is_not(None)))
    if block is None:
        return {"active": False}
    now = now_local()
    aw = activity.day(now.date())
    if not aw["available"]:
        return {"active": True, "available": False, "block_id": block.id}
    spent: Counter = Counter()
    for e in aw["events"]:
        a, b = datetime.fromisoformat(e["start_at"]), datetime.fromisoformat(e["end_at"])
        overlap = (min(b, now) - max(a, block.start_at)).total_seconds() / 60
        if overlap > 0 and _distracting(e["app"], e["title"]):
            spent[e["app"]] += overlap
    total = round(sum(spent.values()))
    threshold = preferences().planning.drift_nudge_min
    return {"active": True, "available": True, "block_id": block.id, "task": s.get(Task, block.task_id).title,
            "drift_min": total, "top_app": spent.most_common(1)[0][0] if spent else None,
            "nudge": total >= threshold, "threshold_min": threshold}


def day_review(s: Session, d: date) -> dict:
    zone = settings().zone
    start = datetime.combine(d, time(0, 0), zone)
    end = start + timedelta(days=1)
    blocks = list(s.scalars(select(Block).where(Block.start_at >= start, Block.start_at < end, Block.task_id.is_not(None),
                                                Block.status.not_in(("superseded",))).order_by(Block.start_at)))
    titles = dict(s.execute(select(Task.id, Task.title)).all())
    sessions = list(s.scalars(select(SessionLog).where(SessionLog.ended_at >= start, SessionLog.ended_at < end)))
    pauses = list(s.scalars(select(PauseLog).where(PauseLog.paused_at >= start, PauseLog.paused_at < end)))
    tomorrow = list(s.scalars(select(Block).where(Block.start_at >= end, Block.start_at < end + timedelta(days=1),
                                                  Block.task_id.is_not(None), Block.status == "planned")
                              .order_by(Block.start_at)))
    return {
        "date": d.isoformat(),
        "planned_min": sum(minutes(b.end_at - b.start_at) for b in blocks if b.status != "preempted"),
        "done_min": sum(x.actual_min for x in sessions),
        "done": [{"title": titles.get(x.task_id, "?"), "actual_min": x.actual_min, "difficulty": x.difficulty} for x in sessions],
        "unfinished": [{"title": titles.get(b.task_id, "?"), "status": b.status} for b in blocks
                       if b.status in ("planned", "missed", "paused", "preempted")],
        "pauses": [{"title": titles.get(p.task_id, "?"), "reason": p.reason, "minutes_done": p.minutes_done} for p in pauses],
        "goals": [{"slug": g.slug, "title": g.title} for g in s.scalars(select(Goal).where(Goal.status == "active",
                                                                                         Goal.kind == "habit"))],
        "tomorrow": [{"title": titles.get(b.task_id, "?"), "start_at": b.start_at.isoformat()} for b in tomorrow],
    }
