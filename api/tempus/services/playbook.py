"""The playbook: Tempus keeps looking for what helps you, one small experiment a day.

Each technique is a card (LIBRARY below, or one found by research and approved by you): what it is, why it
works and where that comes from, when it fits (a signal computed from your own data), what Tempus actually
does, and how it knows whether it worked. Every morning (day plan, or the n8n "strategy" skill check):

  1. evaluate yesterday's experiment: did the linked block happen? (wins/losses per technique; ladders move
     up after three wins in a row and down after two misses; anything temporary is put back)
  2. read the day you're in (the human touch): a packed day or a deadline within 24 h only gets light
     touches that add no time (plus a short reset); after a hard day it's gentler (a ladder drops a step for
     today); social steps lean to evenings and weekends; then collect the techniques whose signal fires today (e.g. "hasn't been outside for 2 days", "a task keeps
     sliding", "spending above usual")
  3. pick one by Thompson sampling over each technique's Beta(wins+1, losses+1) record, weighted towards
     what your About me says you want (e.g. going outside more): what works gets tried more, new things still
     get a chance
  4. apply it: usually one small, clearly labelled task in a free slot of today, or a temporary tweak to a
     task; never touches hard deadlines, meetings or your routines
  5. you answer it: Sounds good / Not today (removed, no score) / Not for me (counted against it)

Nothing here diagnoses anything; the ladder is gentle behavioural activation: small steps you choose to keep.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.models import Block, Experiment, PauseLog, Play, SessionLog, Task, TaskComment
from tempus.services.planner import now_local
from tempus.services.references import cite

# ---------------------------------------------------------------- the library
LIBRARY: list[dict] = [
    {"key": "get_outside", "refs": ["cuijpers2007","lally2010"], "name": "Get outside, one small step at a time", "area": "people", "signal": "outside_goal",
     "apply": "ladder", "what": "Step by step from a short walk to being around people: you move up after three steps in a row.",
     "why": "Behavioural activation: doing small rewarding things outside builds mood and confidence more reliably than "
            "waiting to feel like it; graded steps keep each one easy enough to actually do.",
     "evidence": "Behavioural activation (Jacobson et al.; Cuijpers et al. meta-analyses); graded exposure.",
     "ladder": [
         {"title": "A 10-minute walk outside (no phone)", "minutes": 10},
         {"title": "20 minutes in a park or café (take a book)", "minutes": 25},
         {"title": "Work for an hour from a library or café", "minutes": 60},
         {"title": "An errand where you talk to someone (order at the counter, ask a question)", "minutes": 30},
         {"title": "Join a class, meetup or group activity", "minutes": 90},
     ]},
    {"key": "reach_out", "refs": ["holtlunstad2010"], "name": "Reach out to one person", "area": "people", "signal": "no_people",
     "apply": "small_task", "task": "Message or call someone you like (just to say hi)", "minutes": 10,
     "what": "One small, low-pressure contact a day.", "why": "Small regular contact keeps relationships alive and lowers the "
     "barrier to bigger plans.", "evidence": "Social connection research (Holt-Lunstad et al.)."},
    {"key": "short_starter", "refs": ["steel2007"], "name": "Two-minute start (short first block)", "area": "focus", "signal": "sliding_task",
     "apply": "starter", "what": "A task that keeps sliding gets a 25-minute first block instead of a long one.",
     "why": "Starting is the hard part; a short, defined start lowers the cost of beginning.",
     "evidence": "Implementation research on task initiation; the 'two-minute rule' (Allen, Clear)."},
    {"key": "if_then", "refs": ["gollwitzer2006"], "name": "If-then plan", "area": "focus", "signal": "sliding_task",
     "apply": "if_then", "what": "The task's first step is written as “If it's 16:00, then I open the report”, with a reminder.",
     "why": "Deciding when and where in advance makes you far more likely to act when the moment comes.",
     "evidence": "Implementation intentions (Gollwitzer & Sheeran 2006 meta-analysis, d≈0.65)."},
    {"key": "pair_it", "refs": ["milkman2014"], "name": "Pair it with something you enjoy", "area": "focus", "signal": "sliding_task",
     "apply": "note", "note": "Only while working on this: your favourite playlist, a good coffee, or your best spot.",
     "what": "Something you like happens only together with the task you avoid.",
     "why": "Bundling a treat with a dreaded task makes starting it more attractive.",
     "evidence": "Temptation bundling (Milkman et al. 2014)."},
    {"key": "movement_break", "refs": ["berman2008","albulescu2022"], "name": "Walk between focus blocks", "area": "health", "signal": "long_focus",
     "apply": "small_task", "task": "Walk outside for 10 minutes (no phone)", "minutes": 10, "outside": True, "restorative": True,
     "what": "A short walk between long focus blocks.", "why": "Brief movement restores attention and mood better than "
     "scrolling.", "evidence": "Attention restoration (Kaplan); micro-break studies."},
    {"key": "shutdown", "refs": ["masicampo2011"], "name": "10-minute shutdown ritual", "area": "focus", "signal": "low_rating",
     "apply": "small_task", "task": "Shutdown: look at today, write tomorrow's first step", "minutes": 10, "evening": True, "restorative": True,
     "what": "End the work day on purpose: review and decide tomorrow's first step.",
     "why": "Closing open loops reduces evening rumination and makes tomorrow's start easier.",
     "evidence": "Zeigarnik effect; planning to close loops (Masicampo & Baumeister 2011)."},
    {"key": "fresh_start", "refs": ["dai2014"], "name": "Fresh start: this week's one big thing", "area": "focus", "signal": "monday",
     "apply": "small_task", "task": "Pick this week's one big thing and its first step", "minutes": 15, "morning": True,
     "what": "Mondays (and the 1st) are used to restart with one clear priority.",
     "why": "People act on goals more after temporal landmarks.", "evidence": "Fresh-start effect (Dai, Milkman & Riis 2014)."},
    {"key": "wait_24h", "refs": ["thaler1981","frederick2009"], "name": "24-hour rule for non-essential buys", "area": "money", "signal": "overspending",
     "apply": "advice", "what": "Before buying anything non-essential today, put it on a wish list and decide tomorrow.",
     "why": "Most impulse wants fade within a day; waiting turns impulse into choice.",
     "evidence": "Cooling-off / pre-commitment research in behavioural economics (Thaler; Ariely)."},
]
LIBRARY_BY_KEY = {c["key"]: c for c in LIBRARY}
WANTS_OUTSIDE = re.compile(r"introvert|stay(s|ing)? (in|at) (my )?(room|home)|go(ing)? out(side)?|alone|isolat|lonely|social", re.I)
OUTSIDE_TASK = re.compile(r"\b(walk|outside|park|café|cafe|library|meetup|class|gym|errand|run)\b", re.I)


def sync_library(s: Session) -> None:
    """Make sure every library card exists (new cards appear for existing users; your records are kept)."""
    have = set(s.scalars(select(Play.key)))
    for c in LIBRARY:
        if c["key"] not in have:
            s.add(Play(key=c["key"], name=c["name"], area=c["area"], source="library", status="active", card=c))
    s.flush()


def card(p: Play) -> dict:
    return LIBRARY_BY_KEY.get(p.key) or p.card or {}


# ---------------------------------------------------------------- signals from your data
def signals(s: Session, now: datetime) -> dict:
    from tempus.models import Profile

    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    since = now - timedelta(days=14)
    slid = dict(s.execute(select(TaskComment.task_id, func.count()).where(
        TaskComment.intent == "defer", TaskComment.source != "ai", TaskComment.created_at >= since).group_by(TaskComment.task_id)).all())
    paused = dict(s.execute(select(PauseLog.task_id, func.count()).where(PauseLog.paused_at >= since).group_by(PauseLog.task_id)).all())
    sliding = [tid for tid in sorted(set(slid) | set(paused), key=lambda x: -(slid.get(x, 0) + paused.get(x, 0)))
               if slid.get(tid, 0) + paused.get(tid, 0) >= 2]
    sliding = [t for t in (s.get(Task, i) for i in sliding) if t is not None and t.status not in ("done", "dropped") and t.tier != 1
               and not t.practice and not t.fixed and not (t.deadline and t.deadline <= now + timedelta(days=2))]
    # when did you last do something outside (a done block of an outdoor-ish task)?
    last_out = None
    for b in s.scalars(select(Block).where(Block.status == "done", Block.task_id.is_not(None), Block.end_at >= now - timedelta(days=30))
                       .order_by(Block.end_at.desc()).limit(200)):
        t = s.get(Task, b.task_id)
        if t and ((t.context or {}).get("_outside") or OUTSIDE_TASK.search(t.title or "")):
            last_out = b.end_at
            break
    days_in = (now - last_out).days if last_out else 99
    people = s.scalar(select(func.count()).select_from(Block).join(Task, Task.id == Block.task_id).where(
        Block.status == "done", Task.area == "people", Block.end_at >= now - timedelta(days=7))) or 0
    focus_today = sum((b.end_at - b.start_at).total_seconds() / 60 for b in s.scalars(select(Block).where(
        Block.task_id.is_not(None), Block.status.in_(("planned", "active", "done")), Block.start_at >= day0,
        Block.start_at < day0 + timedelta(days=1))))
    from tempus.models import Checkin

    reviews = list(s.scalars(select(Checkin).where(Checkin.kind == "review", Checkin.rating.is_not(None)).order_by(Checkin.day.desc()).limit(3)))
    ratings = [c.rating for c in reviews]
    from tempus.services import daystyle
    from tempus.services.freetime import gaps

    cap = daystyle.get(s).focus_cap_min
    end = now.replace(hour=21, minute=0, second=0, microsecond=0)
    free_today = sum(int((b - a).total_seconds() // 60) for a, b in gaps(s, max(1, int((end - now).total_seconds() // 3600) + 1))) if end > now else 0
    deadline_soon = s.scalar(select(func.count()).select_from(Task).where(Task.tier == 1, Task.status.not_in(("done", "dropped")),
                                                                           Task.deadline <= now + timedelta(hours=24))) or 0
    prof = s.get(Profile, 1)
    doc = (prof.doc or "") if prof else ""
    over = False
    try:
        from tempus.services import moneycoach

        over = any(i["kind"] in ("over", "waste") for i in moneycoach.insights(s, now.date()))
    except Exception:  # noqa: BLE001 - no money data yet
        pass
    return {
        "sliding_task": sliding[0] if sliding else None,
        "indoors": days_in >= 2,
        # practice daily when you said you want to get out more; otherwise only after two days in
        "outside_goal": days_in >= 2 or bool(WANTS_OUTSIDE.search(doc)),
        "days_indoors": days_in,
        "wants_outside": bool(WANTS_OUTSIDE.search(doc)),
        "no_people": people == 0,
        "long_focus": focus_today >= 150,
        # the day you're in (the human touch): what a coach would notice before suggesting anything
        "busy": focus_today >= cap * 0.85 or deadline_soon > 0 or free_today < 45,
        "rough": (bool(ratings) and ratings[0] <= 2) or any("stressed" in (c.tags or []) for c in reviews[:1]),
        "light_day": free_today >= 240 and focus_today < cap * 0.6,
        "evening_or_weekend": now.weekday() >= 5 or now.hour >= 16,
        "focus_min": int(focus_today), "free_min": free_today, "cap": cap,
        "low_rating": bool(ratings) and sum(ratings) / len(ratings) <= 2.5,
        "monday": now.weekday() == 0 or now.day == 1,
        "overspending": over,
        "any": True,  # techniques you approved from research: try them when there's room
    }


# ---------------------------------------------------------------- why it might work for you (your own data)
def estimate(p: Play) -> float:
    """Tempus's current estimate that this works for you: the mean of Beta(wins+1, losses+1)."""
    return (p.wins + 1) / (p.wins + p.losses + 2)


def _completion(s: Session, now: datetime, short: bool) -> tuple[int, int]:
    """Your last 30 days: blocks that ended (done or missed), short (<=30 min) or long (>=60 min)."""
    rows = s.scalars(select(Block).where(Block.task_id.is_not(None), Block.status.in_(("done", "missed")),
                                         Block.end_at >= now - timedelta(days=30), Block.end_at <= now))
    done = total = 0
    for b in rows:
        m = (b.end_at - b.start_at).total_seconds() / 60
        if (short and m <= 30) or (not short and m >= 60):
            total += 1
            done += b.status == "done"
    return done, total


def fit(s: Session, p: Play, sig: dict | None = None, now: datetime | None = None) -> list[str]:
    """Plain lines on why this might work for you, from your record and your data (never invented)."""
    now = now or now_local()
    out = []
    tries = p.wins + p.losses
    out.append(f"Worked {p.wins} of {tries} times for you so far." if tries else "Not tried on you yet: Tempus starts at 50% and learns.")
    c = card(p)
    t = (sig or {}).get("sliding_task")
    if p.key in ("short_starter", "if_then", "pair_it") and t is not None:
        n = s.scalar(select(func.count()).select_from(TaskComment).where(TaskComment.task_id == t.id, TaskComment.intent == "defer")) or 0
        out.append(f"“{t.title}” keeps sliding" + (f" (postponed {n} times)" if n else "") + ".")
    if p.key == "short_starter":
        sd, st = _completion(s, now, True)
        ld, lt = _completion(s, now, False)
        if st >= 3 and lt >= 3:
            out.append(f"You finish {round(sd / st * 100)}% of short blocks and {round(ld / lt * 100)}% of long ones (last 30 days).")
    if c.get("ladder") and sig:
        if sig.get("wants_outside"):
            out.append("Your About me says you want to get out more.")
        if 2 <= sig.get("days_indoors", 0) < 99:
            out.append(f"You haven't been out for {sig['days_indoors']} days.")
    if p.key == "movement_break" and sig and sig.get("focus_min"):
        out.append(f"{sig['focus_min']} minutes of focus are planned today.")
    same = [q for q in s.scalars(select(Play).where(Play.area == p.area, Play.key != p.key)) if q.wins + q.losses]
    if same:
        w, n = sum(q.wins for q in same), sum(q.wins + q.losses for q in same)
        out.append(f"Similar {p.area} techniques worked {w} of {n} times for you.")
    return out


# ---------------------------------------------------------------- applying a technique
def _slot(s: Session, minutes: int, now: datetime, lo: int = 9, hi: int = 19, prefer_late: bool = False) -> datetime | None:
    """A free start time today between lo:00 and hi:00 with room for the step (+ a margin)."""
    from tempus.services.freetime import gaps

    end = now.replace(hour=21, minute=0, second=0, microsecond=0)
    if end <= now:
        return None
    ok = []
    for a, b in gaps(s, max(1, int((end - now).total_seconds() // 3600) + 1)):
        a = max(a, now + timedelta(minutes=30), a.replace(hour=lo, minute=0, second=0, microsecond=0))
        b = min(b, a.replace(hour=hi, minute=0, second=0, microsecond=0))
        if (b - a).total_seconds() >= (minutes + 10) * 60:
            start = a + timedelta(minutes=(5 - a.minute % 5) % 5)
            ok.append(start)
    if not ok:
        return None
    return ok[-1] if prefer_late else ok[0]


def _new_task(s: Session, key: str, title: str, minutes: int, start: datetime, area: str, outside: bool, why: str) -> Task:
    t = Task(title=title[:200], tier=3, importance=3, estimate_min=minutes, remaining_min=minutes, min_block_min=minutes,
             max_block_min=max(minutes, 15), not_before=start, fixed=True, remind_min=10, area=area, source="ai", why=why[:300],
             context={"_strategy": key, **({"_outside": True} if outside else {})})
    s.add(t)
    s.flush()
    return t


def apply(s: Session, p: Play, sig: dict, now: datetime) -> Experiment | None:
    """Today's idea, as a SUGGESTION: nothing is added or changed until you say "Sounds good" (accept()).
    (2026-12-11: a walk mentioned as an example became a task on its own; habits are offered, never imposed.)"""
    c = card(p)
    kind = c.get("apply") or "small_task"
    today = now.date()
    label = None
    plan: dict = {}
    if kind == "ladder":
        level = max(1, p.level - 1) if sig.get("rough") else p.level  # a hard day: one step easier, just for today
        if sig.get("light_day") is False and level >= 3 and sig.get("free_min", 999) < 120:
            level = 2  # not much room today: keep it short
        step = c["ladder"][min(level, len(c["ladder"])) - 1]
        start = _slot(s, step["minutes"], now, prefer_late=True)
        if start is None:
            return None
        plan = {"make": {"key": p.key, "title": step["title"], "minutes": step["minutes"], "start": start.isoformat(),
                         "area": "people" if p.level >= 4 else "health", "outside": True, "why": c["why"], "late": True}}
        reason = (f"you haven't been out for {sig['days_indoors']} days" if 2 <= sig.get("days_indoors", 0) < 99
                  else "today's small step out")
        label = (f"Idea for today: {c['name']}, step {level} of {len(c['ladder'])}: {step['title'].lower()} at {start:%I:%M %p} ({reason}"
                 + ("; an easier step after a hard day" if level < p.level else "") + ").")
    elif kind == "small_task":
        lo, hi = (9, 12) if c.get("morning") else (16, 20) if c.get("evening") else (9, 19)
        start = _slot(s, c["minutes"], now, lo, hi, prefer_late=bool(c.get("evening")))
        if start is None:
            return None
        plan = {"make": {"key": p.key, "title": c["task"], "minutes": c["minutes"], "start": start.isoformat(), "area": p.area,
                         "outside": bool(c.get("outside")), "why": c["why"], "late": bool(c.get("evening")), "lo": lo, "hi": hi}}
        label = (f"Idea for today: {c['name']}: {c['task'].lower()} at {start:%I:%M %p}"
                 + (" (a busy day, so just this short reset)" if sig.get("busy") else "") + ".")
    elif kind in ("starter", "if_then", "note"):
        t = sig.get("sliding_task")
        if t is None:
            return None
        if kind == "starter":
            plan = {"tweak": t.id, "set": {"max_block_min": 25, "min_block_min": min(t.min_block_min, 15)}}
            label = f"Idea for today: {c['name']}: a 25-minute first block for “{t.title}” (it keeps sliding)."
        elif kind == "if_then":
            first = next((x["title"] for x in t.checklist or [] if not x.get("done")), f"open “{t.title}”")
            nb = s.scalar(select(Block).where(Block.task_id == t.id, Block.status == "planned", Block.start_at > now)
                          .order_by(Block.start_at).limit(1))
            when = f"{nb.start_at:%H:%M}" if nb else "the time it's planned"
            plan = {"tweak": t.id, "set": {"remind_min": t.remind_min or 5},
                    "notes_append": f"If it's {when}, then I {first[0].lower() + first[1:]}."}
            label = f"Idea for today: {c['name']} for “{t.title}”: if it's {when}, then you {first[0].lower() + first[1:]}."
        else:
            plan = {"tweak": t.id, "set": {}, "notes_append": c["note"]}
            label = f"Idea for today: {c['name']} for “{t.title}”. {c['note']}"
    elif kind == "advice":
        label = f"Idea for today: {c['name']}. {c['what']}"
    if label is None:
        return None
    if plan:
        label += " Say “Sounds good” to add it."
    e = Experiment(day=today, task_id=None, kind=p.key, label=label, original={"_plan": plan, "_why": fit(s, p, sig, now)})
    s.add(e)
    p.last_tried = today
    from tempus.services.taskchat import log

    log(s, "advised", label)
    s.flush()
    return e


def accept(s: Session, e: Experiment, now: datetime) -> None:
    """"Sounds good": now the idea becomes real (a small task in a free slot, or the tweak on your task)."""
    plan = (e.original or {}).get("_plan") or {}
    extra = {k: v for k, v in (e.original or {}).items() if k != "_plan"}
    if "make" in plan:
        m = plan["make"]
        start = datetime.fromisoformat(m["start"])
        taken = s.scalar(select(Block).where(Block.status.in_(("planned", "active")), Block.start_at < start + timedelta(minutes=m["minutes"]),
                                             Block.end_at > start).limit(1))
        if start <= now + timedelta(minutes=5) or taken is not None:  # its time passed or filled up: the next free one
            start = _slot(s, m["minutes"], now, m.get("lo", 9), m.get("hi", 19), prefer_late=bool(m.get("late")))
            if start is None:
                raise ValueError("no free time left today for it")
        t = _new_task(s, m["key"], m["title"], m["minutes"], start, m["area"], bool(m.get("outside")), m["why"])
        e.task_id, e.original = t.id, extra
    elif "tweak" in plan and (t := s.get(Task, plan["tweak"])) is not None:
        original = {k: getattr(t, k) for k in plan["set"]}
        for k, v in plan["set"].items():
            setattr(t, k, v)
        if plan.get("notes_append"):
            original["notes"] = t.notes
            t.notes = (t.notes or "").rstrip() + "\n\n" + plan["notes_append"]
        e.task_id, e.original = t.id, {**original, **extra}
    else:
        e.original = extra
    from tempus.services.taskchat import log

    log(s, "planned", e.label.replace("Idea for today:", "Added today's idea:").replace(" Say “Sounds good” to add it.", ""), e.task_id)
    s.flush()


# ---------------------------------------------------------------- evaluating and choosing
def evaluate(s: Session, today: date) -> list[dict]:
    """Close earlier experiments: did it happen? Update the technique's record and ladder; put things back."""
    out = []
    for e in s.scalars(select(Experiment).where(Experiment.day < today, Experiment.reverted.is_(False))):  # answered "not today" = reverted already
        p = s.get(Play, e.kind)
        t = s.get(Task, e.task_id) if e.task_id else None
        start = datetime.combine(e.day, time(0, 0), now_local().tzinfo)
        if t is not None:
            did = s.scalar(select(func.count()).select_from(SessionLog).where(
                SessionLog.task_id == t.id, SessionLog.ended_at >= start, SessionLog.ended_at < start + timedelta(days=1))) or 0
            did = did or s.scalar(select(func.count()).select_from(Block).where(
                Block.task_id == t.id, Block.status == "done", Block.start_at >= start, Block.start_at < start + timedelta(days=1))) or 0
            e.outcome = "worked" if did else "did_not"
            for k, v in (e.original or {}).items():  # temporary tweaks go back
                if not k.startswith("_"):
                    setattr(t, k, v)
            if (t.context or {}).get("_strategy") and t.status not in ("done", "dropped"):
                t.status = "dropped"  # an experiment's own step doesn't linger once its day is over
        else:
            e.outcome = "unclear"
        e.reverted = True
        if p is not None and e.outcome in ("worked", "did_not"):
            if e.outcome == "worked":
                p.wins += 1
                p.streak = max(1, p.streak + 1) if p.streak >= 0 else 1
            else:
                p.losses += 1
                p.streak = min(-1, p.streak - 1) if p.streak <= 0 else -1
            steps = len(card(p).get("ladder") or [])
            if steps:
                if p.streak >= 3 and p.level < steps:
                    p.level, p.streak = p.level + 1, 0
                elif p.streak <= -2 and p.level > 1:
                    p.level, p.streak = p.level - 1, 0
        out.append({"kind": e.kind, "outcome": e.outcome})
    s.flush()
    return out


def choose(s: Session, sig: dict, today: date) -> list[Play]:
    """Candidates whose signal fires, best first by Thompson sampling (seeded by the day: stable within a day)."""
    rng = np.random.default_rng(today.toordinal())
    scored = []
    for p in s.scalars(select(Play).where(Play.status == "active")):
        c = card(p)
        if not sig.get(c.get("signal") or "never"):
            continue
        if not c.get("ladder") and p.last_tried and (today - p.last_tried).days < 2:
            continue  # variety: the same one-off technique not two days running
        adds_time = c.get("apply") in ("ladder", "small_task")
        if sig.get("busy") and adds_time and not c.get("restorative"):
            continue  # a packed day: nothing that adds work, only light touches (and a short reset)
        weight = 1.6 if sig.get("wants_outside") and p.area in ("people", "health") else 1.0
        if sig.get("rough"):
            weight *= 1.5 if c.get("restorative") else 0.8  # after a hard day, gentle first
        if p.area == "people" and not sig.get("evening_or_weekend"):
            weight *= 0.8  # social steps fit evenings and weekends better
        scored.append((rng.beta(p.wins + 1, p.losses + 1) * weight, p))
    return [p for _, p in sorted(scored, key=lambda x: -x[0])]


ENABLED = __import__("os").environ.get("TEMPUS_PLAYBOOK", "on") != "off"  # tests turn it on where they test it


def run(s: Session) -> Experiment | None:
    """Today's experiment (at most one a day): evaluate the past, then pick and apply the best fit."""
    if not ENABLED:
        return None
    now = now_local()
    today = now.date()
    sync_library(s)
    evaluate(s, today)
    existing = s.scalar(select(Experiment).where(Experiment.day == today))
    if existing is not None:
        return existing
    sig = signals(s, now)
    for p in choose(s, sig, today):
        e = apply(s, p, sig, now)
        if e is not None:
            return e
    return None


def overview(s: Session) -> dict:
    """The playbook for the UI and the phone: today's experiment, what works for you, research proposals."""
    sync_library(s)
    today = s.scalar(select(Experiment).where(Experiment.day == now_local().date()))
    cards = []
    for p in s.scalars(select(Play).where(Play.status != "declined").order_by(Play.source, Play.key)):
        c = card(p)
        tries = p.wins + p.losses
        refs = [cite(k) for k in c.get("refs") or []] + list(c.get("references") or [])
        cards.append({"key": p.key, "name": p.name, "area": p.area, "source": p.source, "status": p.status,
                      "references": refs, "estimate": round(estimate(p), 2), "fit": fit(s, p),
                      "what": c.get("what", ""), "why": c.get("why", ""), "evidence": c.get("evidence", ""),
                      "source_url": c.get("source_url"), "wins": p.wins, "losses": p.losses,
                      "rate": round(p.wins / tries, 2) if tries else None, "level": p.level,
                      "levels": [x["title"] for x in c.get("ladder") or []]})
    recent = [{"day": e.day.isoformat(), "kind": e.kind, "label": e.label, "outcome": e.outcome}
              for e in s.scalars(select(Experiment).order_by(Experiment.day.desc()).limit(14))]
    from tempus.services.research import FIELDS

    return {"method": cite("russo2018"), "fields": [{"key": f["key"], "name": f["name"]} for f in FIELDS], "today": {"kind": today.kind, "label": today.label, "task_id": today.task_id,
                      "why": (today.original or {}).get("_why") or [],
                      "answer": (today.original or {}).get("_answer") or ("removed" if today.reverted else None)} if today else None,
            "cards": cards, "recent": recent}


def answer_today(s: Session, answer: str) -> dict:
    """Your answer to today's experiment: "ok" (keep it), "not_today" (removed, no score: life happens),
    "not_for_me" (removed and counted against it, so it comes up less)."""
    e = s.scalar(select(Experiment).where(Experiment.day == now_local().date()))
    if e is None or e.reverted:
        raise ValueError("no experiment today")
    if answer == "ok":
        accept(s, e, now_local())
        e.original = {**(e.original or {}), "_answer": "ok"}
        s.flush()
        from tempus.services.planner import replan

        replan(s, trigger="manual", reason="today's idea accepted")
        return {"answer": "ok", "task_id": e.task_id}
    t = s.get(Task, e.task_id) if e.task_id else None
    if t is not None:
        for k, v in (e.original or {}).items():
            if not k.startswith("_"):
                setattr(t, k, v)
        if (t.context or {}).get("_strategy") and t.status not in ("done", "dropped"):
            t.status = "dropped"
    e.reverted = True
    e.original = {k: v for k, v in (e.original or {}).items() if k != "_answer"}  # changed your mind after "Sounds good"
    e.outcome = "unclear" if answer == "not_today" else "did_not"
    p = s.get(Play, e.kind)
    if p is not None and answer == "not_for_me":
        p.losses += 1
        p.streak = min(-1, p.streak - 1) if p.streak <= 0 else -1
    s.flush()
    from tempus.services.planner import replan

    replan(s, trigger="manual", reason=f"experiment {answer.replace('_', ' ')}")
    return {"answer": answer}


def set_status(s: Session, key: str, status: str) -> Play:
    p = s.get(Play, key)
    if p is None:
        raise ValueError("no such technique")
    if status not in ("active", "off", "declined"):
        raise ValueError("status must be active, off or declined")
    p.status = status
    s.flush()
    return p
