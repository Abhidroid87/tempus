"""Free-time suggestions plus two detectors, on purpose only two (the owner's choice: high signal, no false-alarm nudges):

  avoidance  a task keeps sliding: postponed 3+ times, or 2+ planned blocks missed, in 14 days
  drift      mid-block drift or frequent pausing: ActivityWatch sees distracting apps during the running
             block past the threshold, or 3+ pauses today on the same task (or 4+ overall in 2 hours)

At most one nudge every 45 minutes and four a day, shown at a natural break (the dashboard/phone pick
it up; nothing pops over your work). Every nudge has Not now / That's wrong (raises that detector's
evidence bar by 20%) / Don't detect this (turns it off). Wording stays neutral: "postponed 3x".
Thresholds are starting points; they move with your "that's wrong" answers.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.models import Block, DetectorPref, Nudge, PauseLog, Task, TaskComment
from tempus.services.planner import now_local

GAP_MIN = 45
PER_DAY = 6  # free-time ideas and coaching count too; the owner asked Tempus to speak up more
SILENCE_DAYS = 3  # after "not now" / "wrong", the same task isn't nudged again for a while


def prefs(s: Session) -> dict[str, DetectorPref]:
    out = {p.kind: p for p in s.scalars(select(DetectorPref))}
    for kind in ("avoidance", "drift"):
        if kind not in out:
            out[kind] = DetectorPref(kind=kind, enabled=True, sensitivity=1.0)
            s.add(out[kind])
    s.flush()
    return out


def _avoidance(s: Session, p: DetectorPref) -> Nudge | None:
    now = now_local()
    since = now - timedelta(days=14)
    need_defers, need_missed = round(3 * p.sensitivity), round(2 * p.sensitivity)
    defers = dict(s.execute(select(TaskComment.task_id, func.count()).where(
        TaskComment.intent == "defer", TaskComment.source != "ai", TaskComment.created_at >= since).group_by(TaskComment.task_id)).all())
    missed = dict(s.execute(select(Block.task_id, func.count()).where(
        Block.status == "missed", Block.task_id.is_not(None), Block.start_at >= since).group_by(Block.task_id)).all())
    for tid in sorted(set(defers) | set(missed), key=lambda x: -(defers.get(x, 0) + missed.get(x, 0))):
        t = s.get(Task, tid)
        if t is None or t.status in ("done", "dropped"):
            continue
        d, m = defers.get(tid, 0), missed.get(tid, 0)
        if d < need_defers and m < need_missed:
            continue
        evidence = ", ".join(x for x in (f"postponed {d}×" if d else "", f"{m} planned block{'s' if m > 1 else ''} missed" if m else "") if x)
        return Nudge(kind="avoidance", task_id=t.id, evidence=f"{evidence} in 2 weeks",
                     message=f"“{t.title}” keeps sliding ({evidence}). That usually means it feels unclear, too big "
                             "or unpleasant. Want a 10-minute starter step, or to talk it through?")
    return None


def _drift(s: Session, p: DetectorPref) -> Nudge | None:
    from tempus.services import analytics

    now = now_local()
    d = analytics.drift(s)
    if d.get("active") and d.get("available") and d.get("drift_min", 0) >= d.get("threshold_min", 10) * p.sensitivity:
        b = s.get(Block, d["block_id"])
        return Nudge(kind="drift", task_id=b.task_id, block_id=b.id, evidence=f"{d['drift_min']} min in {d.get('top_app') or 'other apps'}",
                     message=f"You've spent {d['drift_min']} min in {d.get('top_app') or 'other apps'} during “{d['task']}”. "
                             "Back to it, or take a real break first?")
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    per_task = dict(s.execute(select(PauseLog.task_id, func.count()).where(PauseLog.paused_at >= day0)
                              .group_by(PauseLog.task_id)).all())
    recent = s.scalar(select(func.count()).select_from(PauseLog).where(PauseLog.paused_at >= now - timedelta(hours=2))) or 0
    for tid, n in sorted(per_task.items(), key=lambda x: -x[1]):
        if n >= round(3 * p.sensitivity):
            t = s.get(Task, tid)
            return Nudge(kind="drift", task_id=tid, evidence=f"paused {n}× today",
                         message=f"You've paused “{t.title}” {n} times today. Want to make the next step smaller, "
                                 "or move it to a fresher time?")
    if recent >= round(4 * p.sensitivity):
        return Nudge(kind="drift", evidence=f"{recent} pauses in 2 hours",
                     message=f"{recent} pauses in the last two hours. Maybe a proper break (a walk, not the phone) would help.")
    return None


def _freetime(s: Session) -> Nudge | None:
    """You're about to be free (within 30 min) for 30+ min inside your usual hours: suggest something
    worth doing, from your backlog, your goals and what you said you want to learn."""
    from datetime import datetime

    from tempus.services.freetime import free_time

    now = now_local()
    for g in free_time(s):
        start, end = datetime.fromisoformat(g["start_at"]), datetime.fromisoformat(g["end_at"])
        if start > now + timedelta(minutes=30) or end <= now + timedelta(minutes=20) or not g.get("suggestions"):
            continue
        seen = s.scalar(select(Nudge).where(Nudge.kind == "freetime", Nudge.gap_start == start).limit(1))
        if seen is not None:
            continue
        when = "now" if start <= now else f"{start:%H:%M}"
        # short enough to be a notification title on the phone and the PC
        return Nudge(kind="freetime", message=f"Free {when}–{end:%H:%M} · {g['minutes']} min",
                     evidence="", suggestions=g["suggestions"][:3], gap_start=start, gap_end=end)
    return None


def current(s: Session) -> Nudge | None:
    """The nudge to show now, if any (creates it, respecting the rate limits)."""
    now = now_local()
    last = s.scalar(select(Nudge).order_by(Nudge.id.desc()).limit(1))
    if last is not None and last.status == "shown" and last.created_at >= now - timedelta(hours=3):
        return last  # still waiting for your answer
    if last is not None and last.created_at >= now - timedelta(minutes=GAP_MIN):
        return None
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if (s.scalar(select(func.count()).select_from(Nudge).where(Nudge.created_at >= day0)) or 0) >= PER_DAY:
        return None
    quiet = {n.task_id for n in s.scalars(select(Nudge).where(Nudge.status.in_(("not_now", "wrong", "accepted")),
                                                              Nudge.created_at >= now - timedelta(days=SILENCE_DAYS)))}
    from tempus.services import coach

    def keep(n: Nudge) -> Nudge:
        n.created_at = now  # the planner's clock, like every other timestamp the rules compare
        s.add(n)
        s.flush()
        return n

    p = prefs(s)
    from tempus.services import whys

    # a task that just didn't happen: ask why while it's fresh (answers feed the plan and the insights)
    if (n := whys.ask_missed(s, now)) is not None:
        return keep(n)
    # drift is time-critical; free time is the moment to use; a task that keeps sliding is more specific
    # than general coaching; then the coach (the owner wants Tempus to keep the day planned on its own)
    if p["drift"].enabled and (n := _drift(s, p["drift"])) is not None and (n.task_id is None or n.task_id not in quiet):
        return keep(n)
    if (n := _freetime(s)) is not None:
        return keep(n)
    if p["avoidance"].enabled and (n := _avoidance(s, p["avoidance"])) is not None and (n.task_id is None or n.task_id not in quiet):
        return keep(n)
    for check in (coach.momentum, coach.open_day, coach.checkin):
        if (n := check(s)) is not None:
            return keep(n)
    return None


def answer(s: Session, nudge_id: int, action: str) -> Nudge:
    """not_now | wrong (raise the bar 20%) | muted (turn the detector off) | accepted."""
    n = s.get(Nudge, nudge_id)
    if n is None:
        raise ValueError("nudge not found")
    n.status = action
    if action in ("wrong", "muted") and n.kind in ("avoidance", "drift"):
        p = prefs(s)[n.kind]
        if action == "wrong":
            p.sensitivity = round(min(3.0, p.sensitivity * 1.2), 2)
        else:
            p.enabled = False
    s.flush()
    return n


def as_dict(n: Nudge | None) -> dict | None:
    if n is None:
        return None
    return {"id": n.id, "kind": n.kind, "task_id": n.task_id, "block_id": n.block_id, "message": n.message,
            "evidence": n.evidence, "status": n.status, "created_at": n.created_at.isoformat(),
            "suggestions": n.suggestions or [], "gap_start": n.gap_start.isoformat() if n.gap_start else None,
            "gap_end": n.gap_end.isoformat() if n.gap_end else None}
