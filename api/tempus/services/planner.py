"""Replan orchestration: DB state -> preemption decision -> CP-SAT -> new plan version.

Every schedule change goes through replan(). It is the only writer of
schedule_blocks with status 'planned', so the plan is always one coherent
solver output; the EXCLUDE constraint in the DB backs up the no-overlap rule.
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tempus.config import preferences, settings
from tempus.models import Anchor, Block, Goal, PauseLog, PlanVersion, Task, TaskDependency
from tempus.scheduler.model import FixedBlock, FlexAnchor, PlannedChunk, SolveInput, TaskSpec, solve
from tempus.scheduler.priority import Candidate, Running, should_preempt
from tempus import windows as tw

OPEN = ("pending", "scheduled", "in_progress", "paused")


class PlanError(RuntimeError):
    pass


@dataclass
class ReplanOutcome:
    status: str
    plan_version_id: int | None = None
    preemption: dict | None = None
    placed: list[dict] = field(default_factory=list)
    moved: list[dict] = field(default_factory=list)
    bumped: list[dict] = field(default_factory=list)
    late: list[dict] = field(default_factory=list)
    anchor_shift_min: int = 0
    chunks: list[PlannedChunk] = field(default_factory=list)

    @property
    def conflict(self) -> bool:
        return self.status == "conflict"

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("chunks")
        d["conflict"] = self.conflict
        return d


clock: Callable[[], datetime] | None = None  # tests pin time here



def task_slots(t: Task) -> list[tuple[datetime, datetime]]:
    """The exact times a task is pinned to: its fixed time, plus any extra slots ("_slots" in its context) you
    asked for the same work. One task, one chat, however many times you do it."""
    out = []
    if t.fixed and t.not_before is not None and not (t.context or {}).get("_slots"):
        out.append((t.not_before, t.not_before + timedelta(minutes=t.remaining_min)))
    for x in (t.context or {}).get("_slots") or []:
        try:
            a = datetime.fromisoformat(x["start"])
            out.append((a, a + timedelta(minutes=int(x["minutes"]))))
        except (KeyError, ValueError, TypeError):
            continue
    return sorted(out)

def now_local() -> datetime:
    return clock() if clock else datetime.now(settings().zone)


def minutes(td: timedelta) -> int:
    return max(0, int(td.total_seconds() // 60))


def anchor_occurrences(anchors: list[Anchor], first: date, days: int) -> list[tuple[Anchor, datetime, datetime]]:
    zone = settings().zone
    out = []
    for offset in range(-1, days + 1):  # include yesterday: sleep crosses midnight
        day = first + timedelta(days=offset)
        for a in anchors:
            if day.weekday() in a.days:
                start = datetime.combine(day, a.start_time, zone)
                out.append((a, start, start + timedelta(minutes=a.duration_min)))
    return sorted(out, key=lambda x: x[1])


def merge(blocks: list[FixedBlock]) -> list[FixedBlock]:
    merged: list[FixedBlock] = []
    for b in sorted(blocks, key=lambda b: b.start):
        if merged and b.start <= merged[-1].end:
            last = merged[-1]
            merged[-1] = FixedBlock(last.key + "+" + b.key, last.start, max(last.end, b.end))
        else:
            merged.append(b)
    return merged


def replan(
    s: Session,
    *,
    trigger: str,
    reason: str = "",
    now: datetime | None = None,
    new_task_id: int | None = None,
    pin_task_id: int | None = None,
    extra_tasks: tuple[TaskSpec, ...] = (),
    extra_titles: dict[int, str] | None = None,
    freeze_goal_anchors: bool = False,
    dry_run: bool = False,
) -> ReplanOutcome:
    """Re-solve the horizon. dry_run computes the outcome without touching the DB
    (used by strategy negotiation to price each option)."""
    prefs = preferences().planning
    cfg = settings()
    now = now or now_local()
    horizon_end = now + timedelta(days=prefs.horizon_days)

    tasks = {t.id: t for t in s.scalars(select(Task).where(Task.status.in_(OPEN), Task.remaining_min > 0,
                                                       Task.practice.is_(False)))}  # practice rides goal slots
    goals = {g.id: g for g in s.scalars(select(Goal))}
    anchors = list(s.scalars(select(Anchor).where(Anchor.active)))
    active = s.scalar(select(Block).where(Block.status == "active"))
    planned = list(s.scalars(select(Block).where(Block.status == "planned", Block.end_at > now).order_by(Block.start_at)))
    deps: dict[int, list[int]] = defaultdict(list)
    for d in s.scalars(select(TaskDependency)):
        deps[d.task_id].append(d.depends_on_id)

    # ---- preemption (OS-style): does the new task take the running slot?
    fixed: list[FixedBlock] = []
    preemption = None
    running_left = 0
    preempt = False
    if active is not None:
        running = Running(ends_at=active.end_at)
        if active.task_id is not None and active.task_id in tasks:
            rt = tasks[active.task_id]
            running = Running(active.end_at, rt.id, rt.tier, rt.importance, rt.deadline, rt.cognitive_demand == "fresh_mind")
        if new_task_id is not None and new_task_id in tasks:
            nt = tasks[new_task_id]
            cand = Candidate(nt.id, nt.tier, nt.remaining_min, nt.importance, nt.deadline,
                             dependencies_done=all(d not in tasks for d in deps.get(nt.id, [])))
            decision = should_preempt(cand, running, now)
            preempt = decision.preempt
            preemption = {"preempted_block_id": active.id if preempt else None, "reason": decision.reason}
        if preempt:
            if not dry_run:
                done = minutes(now - active.start_at)
                active.status = "preempted"
                active.end_at = max(now, active.start_at + timedelta(minutes=1))
                rt = tasks[active.task_id]
                rt.remaining_min = max(0, rt.remaining_min - done)
                rt.status = "scheduled"
                s.add(PauseLog(block_id=active.id, task_id=rt.id, resume_mode="later", reason="urgent_work",
                               minutes_done=done, paused_at=now, note=f"auto-preempted by task {new_task_id}"))
        else:
            fixed.append(FixedBlock(f"active{active.id}", now, active.end_at))
            if active.task_id is not None:
                # The running block covers its WHOLE length of the task's remaining work: minutes
                # already worked in it are only deducted on pause/complete, so subtracting just the
                # minutes left used to plan a phantom chunk for the part already done.
                running_left = math.ceil((active.end_at - active.start_at).total_seconds() / 60)

    # ---- anchors: routine = fixed, goal = may slide by flex_min
    handled = {(b.anchor_id, b.start_at.astimezone(cfg.zone).date())
               for b in s.scalars(select(Block).where(Block.anchor_id.is_not(None),
                                                       # preempted = a session you agreed to skip for something more important
                                                       Block.status.in_(("active", "done", "missed", "paused", "preempted")),
                                                       Block.start_at >= now - timedelta(days=1)))}
    flex: list[FlexAnchor] = []
    routine_occ: list[tuple[Anchor, datetime, datetime]] = []
    # fixed-time tasks (meetings) win over routines that overlap them: lunch moves, not the meeting
    pinned = [slot for t in tasks.values() for slot in task_slots(t)]
    # a goal's own task pinned on a day (e.g. "today at 4:30, then daily from tomorrow") is that day's session
    goal_days = {(t.goal_id, ts.astimezone(cfg.zone).date()) for t in tasks.values() if t.goal_id
                 for ts, _ in task_slots(t)}
    for a, start, end in anchor_occurrences(anchors, now.date(), prefs.horizon_days):
        if end <= now or start >= horizon_end or (a.id, start.date()) in handled:
            continue
        if a.kind == "goal" and (a.goal_id, start.astimezone(cfg.zone).date()) in goal_days:
            continue
        if a.kind != "goal" and any(start < pe and end > ps for ps, pe in pinned):
            continue
        if a.kind == "goal" and start > now:
            flex.append(FlexAnchor(a.id, start, a.duration_min, 0 if freeze_goal_anchors else a.flex_min))
        else:
            fixed.append(FixedBlock(f"anchor{a.id}@{start:%m%d}", start, end))
            routine_occ.append((a, start, end))

    # ---- tasks
    prev_starts: dict[int, list[datetime]] = defaultdict(list)
    for b in planned:
        if b.task_id is not None:
            prev_starts[b.task_id].append(b.start_at)
    from tempus.models import PlanStyle

    style = s.get(PlanStyle, 1)  # learned from your day reviews (services/daystyle.py)
    block_cap = style.max_block_min if style else 10_000
    specs: list[TaskSpec] = []
    for t in tasks.values():
        rem = t.remaining_min - (running_left if active is not None and active.task_id == t.id and not preempt else 0)
        if rem <= 0:
            continue
        not_before = t.not_before if t.not_before and t.not_before > now else None
        if t.id == pin_task_id:
            not_before = now + timedelta(minutes=5)
        slots = [(a, b) for a, b in task_slots(t) if b > now]
        if len(slots) > 1:  # one task at several exact times ("4:30 today and 3 pm tomorrow"): each slot is a window it fills
            fill = min(rem, sum(int((b - max(a, now)).total_seconds() // 60) for a, b in slots))
            if fill <= 0:
                continue
            lens = [int((b - max(a, now)).total_seconds() // 60) for a, b in slots]
            specs.append(TaskSpec(task_id=t.id, tier=1, remaining_min=fill, importance=5, deadline=slots[-1][1],
                                  not_before=max(slots[0][0], now), max_block_min=max(lens), min_block_min=max(5, min(lens)),
                                  windows=tuple((max(a, now), b) for a, b in slots), sizes=tuple(lens) if fill == sum(lens) else None))
            continue
        if t.fixed and t.not_before is not None:  # meeting/appointment: exactly there, in one piece
            if t.not_before + timedelta(minutes=rem) <= now:
                continue
            start = max(t.not_before, now)
            # no previous_starts: a task you pinned may jump the queue (the domino order would otherwise
            # force what used to come before it to fit before it, and drop it when it can't)
            specs.append(TaskSpec(task_id=t.id, tier=1, remaining_min=rem, importance=5, deadline=start + timedelta(minutes=rem),
                                  not_before=start, max_block_min=rem, min_block_min=rem))
            continue
        specs.append(TaskSpec(
            task_id=t.id, tier=t.tier, remaining_min=rem, importance=t.importance, deadline=t.deadline,
            not_before=not_before, max_block_min=max(t.min_block_min, min(t.max_block_min, block_cap)),
            min_block_min=t.min_block_min,
            fresh_mind=t.cognitive_demand == "fresh_mind",
            depends_on=tuple(d for d in deps.get(t.id, []) if d in tasks),
            previous_starts=tuple(prev_starts.get(t.id, ())),
            start_now=(preempt and t.id == new_task_id) or t.id == pin_task_id,
            windows=tw.materialize(t.time_windows, now.date(), horizon_end.date(), cfg.zone),
        ))
    specs.extend(extra_tasks)

    fresh = []
    for offset in range(prefs.horizon_days + 1):
        day = now.date() + timedelta(days=offset)
        for w in prefs.fresh_windows:
            fresh.append((datetime.combine(day, w.start, cfg.zone), datetime.combine(day, w.end, cfg.zone)))

    result = solve(SolveInput(
        now=now, horizon_end=horizon_end, tasks=specs, fixed=merge(fixed), flex_anchors=flex,
        fresh_windows=fresh, workers=cfg.solver_workers, time_limit_s=cfg.solver_time_limit_s,
        break_min=style.break_min if style else 0,
    ))
    if result.status == "infeasible":
        raise PlanError("solver found no plan; check anchors for overlaps or an impossible pinned block")

    # ---- diff against the current plan
    names = {**(extra_titles or {}), **{tid: t.title for tid, t in tasks.items()}}
    title = names.get
    new_first: dict[int, datetime] = {}
    for c in result.chunks:
        if c.task_id is not None and c.task_id not in new_first:
            new_first[c.task_id] = c.start
    out = ReplanOutcome(status=result.status, preemption=preemption, chunks=result.chunks)
    for tid, start in new_first.items():
        if tid in prev_starts:
            shift = int((start - prev_starts[tid][0]).total_seconds() // 60)
            if shift:
                out.moved.append({"task_id": tid, "title": title(tid), "from": prev_starts[tid][0].isoformat(),
                                  "to": start.isoformat(), "shift_min": shift})
        else:
            out.placed.append({"task_id": tid, "title": title(tid), "start": start.isoformat()})
    out.bumped = [{"task_id": tid, "title": title(tid), "unscheduled_min": m} for tid, m in result.unscheduled_min.items()]
    out.late = [{"task_id": tid, "title": title(tid)} for tid in result.late_task_ids]
    out.anchor_shift_min = sum(minutes(abs(c.start - c.nominal_start)) for c in result.chunks if c.nominal_start)
    if dry_run:
        return out

    # ---- persist as a new plan version
    s.execute(update(Block).where(Block.status == "planned", Block.end_at > now).values(status="superseded"))
    pv = PlanVersion(created_at=now, trigger=trigger, reason=reason, solver_status=result.status, objective=result.objective,
                     preemption=preemption)
    s.add(pv)
    s.flush()
    anchor_by_id = {a.id: a for a in anchors}
    rows: list[Block] = []
    for c in result.chunks:
        if c.task_id is not None:
            t = tasks[c.task_id]
            why = t.why or (goals[t.goal_id].why if t.goal_id in goals else "")
            rows.append(Block(plan_version_id=pv.id, task_id=t.id, chunk_index=c.chunk_index,
                              start_at=c.start, end_at=c.end, why=why))
        else:
            a = anchor_by_id[c.anchor_id]
            rows.append(Block(plan_version_id=pv.id, anchor_id=a.id, start_at=c.start, end_at=c.end, why=a.why))
    # Routine anchors are written too (silently) so the DB holds the whole day.
    taken = [(r.start_at, r.end_at) for r in rows] + ([(active.start_at, active.end_at)] if active and not preempt else [])
    for a, start, end in routine_occ:
        if all(end <= ts or start >= te for ts, te in taken):
            rows.append(Block(plan_version_id=pv.id, anchor_id=a.id, start_at=start, end_at=end, why=a.why))
            taken.append((start, end))
    s.add_all(rows)

    scheduled = set(new_first)
    for t in tasks.values():
        if t.status == "pending" and t.id in scheduled:
            t.status = "scheduled"
        elif t.status == "scheduled" and t.id not in scheduled and not (active and active.task_id == t.id):
            t.status = "pending"

    out.plan_version_id = pv.id
    pv.diff = out.summary()
    s.flush()
    return out


def extend_active(s: Session, block_id: int, minutes: int, reason: str = "extended") -> ReplanOutcome:
    """"+10 min" on a running block: it ends later, the task gets those minutes, and the rest of the
    day dominoes forward (same no-leapfrog rules as any insert)."""
    from tempus.models import Task

    b = s.get(Block, block_id)
    if b is None or b.status != "active":
        raise PlanError("only the running block can be extended")
    minutes = max(5, min(60, int(minutes)))
    new_end = b.end_at + timedelta(minutes=minutes)
    # planned blocks in the way are re-placed by the replan below (the DB forbids any overlap meanwhile)
    for other in s.scalars(select(Block).where(Block.id != b.id, Block.status == "planned",
                                               Block.start_at < new_end, Block.end_at > b.end_at)):
        other.status = "superseded"
    s.flush()
    b.end_at = new_end
    if b.task_id:
        t = s.get(Task, b.task_id)
        t.remaining_min += minutes
        t.estimate_min += minutes
    s.flush()
    return replan(s, trigger="manual", reason=f"{reason}: block {b.id} +{minutes} min")
