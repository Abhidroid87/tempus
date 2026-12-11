"""CP-SAT translation layer: Tempus tasks/anchors -> interval variables -> plan.

OR-Tools does all of the search. This module only builds the model:
  * every task is split into chunks (optional intervals) on a 5-minute grid
  * NoOverlap over chunks + anchors + fixed blocks  -> zero overlaps
  * Tier 1 chunks are mandatory and deadline-hard; Tier 2/3 can be bumped
  * a stability term penalises moving chunks away from the previous plan,
    so inserting a task causes the minimal "domino" shift instead of a reshuffle
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ortools.sat.python import cp_model

SLOT_MIN = 5

# Objective weights. Bumping always costs more than moving; moving costs more
# than small earliness gains, so the plan only churns when it buys something.
DROP_WEIGHT = {1: 200_000, 2: 4_000, 3: 400}  # per slot left unscheduled, x importance
EARLY_WEIGHT = {1: 3, 2: 2, 3: 1}  # per slot of start time, x importance
LATE_WEIGHT = 300  # per slot past a soft deadline, x importance
FRESH_MISS_WEIGHT = 1_000  # fresh-mind chunk outside a fresh window, x importance


@dataclass(frozen=True)
class FixedBlock:
    """Something the solver must route around: a routine anchor, the running block."""

    key: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class FlexAnchor:
    """A goal anchor (e.g. piano) that may slide by +/- flex_min but is never dropped."""

    anchor_id: int
    start: datetime
    duration_min: int
    flex_min: int = 0


@dataclass(frozen=True)
class TaskSpec:
    task_id: int
    tier: int  # 1 locked, 2 flexible, 3 displaceable
    remaining_min: int
    importance: int = 3  # 1..5
    deadline: datetime | None = None
    not_before: datetime | None = None
    max_block_min: int = 90
    min_block_min: int = 25
    fresh_mind: bool = False
    depends_on: tuple[int, ...] = ()
    previous_starts: tuple[datetime, ...] = ()  # chunk starts in the current plan
    start_now: bool = False  # set when this task preempts the running block
    # Hard availability ("evenings only on weekdays"): every chunk must sit fully inside one
    # of these windows. None = any time the plan is free.
    windows: tuple[tuple[datetime, datetime], ...] | None = None
    # Exact chunk lengths in minutes (a task done at several set times: one chunk per slot). None = split evenly.
    sizes: tuple[int, ...] | None = None


@dataclass
class SolveInput:
    now: datetime
    horizon_end: datetime
    tasks: list[TaskSpec]
    fixed: list[FixedBlock] = field(default_factory=list)
    flex_anchors: list[FlexAnchor] = field(default_factory=list)
    fresh_windows: list[tuple[datetime, datetime]] = field(default_factory=list)
    workers: int = 2
    time_limit_s: float = 10.0
    stability_weight: int = 6  # per slot moved, x importance
    preserve_order: bool = True  # previously planned chunks keep their relative order (domino, no leapfrog)
    relax_tier1: bool = False  # diagnostic re-solve when Tier 1 is infeasible
    # Recovery gap between two task blocks (learned from your day reviews). Routines don't need one:
    # ending right before lunch or sleep is fine, so the gap only spaces task blocks from each other.
    break_min: int = 0


@dataclass(frozen=True)
class PlannedChunk:
    start: datetime
    end: datetime
    task_id: int | None = None
    anchor_id: int | None = None
    chunk_index: int = 0
    nominal_start: datetime | None = None  # anchors: where it would sit if nothing moved it


@dataclass
class SolveResult:
    status: str  # optimal | feasible | infeasible | conflict
    chunks: list[PlannedChunk]
    unscheduled_min: dict[int, int]  # task_id -> minutes bumped out of the horizon
    late_task_ids: list[int]
    objective: float | None = None


def split_minutes(total: int, min_block: int, max_block: int) -> list[int]:
    """Split work into near-even chunks of at most max_block, on the slot grid."""
    slots = max(1, math.ceil(total / SLOT_MIN))
    n = max(1, math.ceil(slots * SLOT_MIN / max_block))
    while n > 1 and slots * SLOT_MIN / n < min_block:
        n -= 1
    base, extra = divmod(slots, n)
    return [(base + (1 if i < extra else 0)) * SLOT_MIN for i in range(n)]


def round_up(dt: datetime) -> datetime:
    dt = dt.replace(second=0, microsecond=0)
    over = dt.minute % SLOT_MIN
    return dt + timedelta(minutes=SLOT_MIN - over) if over else dt


def solve(inp: SolveInput) -> SolveResult:
    origin = round_up(inp.now)
    horizon = max(0, int((inp.horizon_end - origin).total_seconds() // 60) // SLOT_MIN)

    def to_slot(dt: datetime) -> int:
        return int((dt - origin).total_seconds() // 60) // SLOT_MIN

    def to_slot_ceil(dt: datetime) -> int:
        return -(-int((dt - origin).total_seconds() // 60) // SLOT_MIN)

    def to_dt(slot: int) -> datetime:
        return origin + timedelta(minutes=slot * SLOT_MIN)

    m = cp_model.CpModel()
    intervals: list[cp_model.IntervalVar] = []
    objective: list = []

    for fb in inp.fixed:
        s, e = max(0, to_slot(fb.start)), min(horizon, to_slot_ceil(fb.end))
        if e > s:
            intervals.append(m.new_fixed_size_interval_var(s, e - s, f"fixed_{fb.key}"))

    anchor_vars = []
    for a in inp.flex_anchors:
        size = math.ceil(a.duration_min / SLOT_MIN)
        base = to_slot(a.start)
        flex = a.flex_min // SLOT_MIN
        lo, hi = max(0, base - flex), min(horizon - size, base + flex)
        if hi < lo:
            continue  # anchor already passed or outside the horizon
        start = m.new_int_var(lo, hi, f"anchor_{a.anchor_id}_{base}")
        intervals.append(m.new_interval_var(start, size, start + size, f"anchor_iv_{a.anchor_id}_{base}"))
        dev = m.new_int_var(0, flex, f"anchor_dev_{a.anchor_id}_{base}")
        m.add_abs_equality(dev, start - base)
        objective.append(2 * inp.stability_weight * dev)
        anchor_vars.append((a, start, size))

    fresh_domain_cache: dict[int, cp_model.Domain] = {}

    def fresh_domain(size: int) -> cp_model.Domain:
        if size not in fresh_domain_cache:
            spans = []
            for ws, we in inp.fresh_windows:
                lo, hi = max(0, to_slot(ws)), min(horizon, to_slot(we)) - size
                if hi >= lo:
                    spans.append([lo, hi])
            fresh_domain_cache[size] = cp_model.Domain.from_intervals(spans) if spans else cp_model.Domain(-1, -1)
        return fresh_domain_cache[size]

    def window_domain(windows: tuple[tuple[datetime, datetime], ...], size: int) -> cp_model.Domain:
        spans = []
        for ws, we in windows:
            lo, hi = max(0, to_slot_ceil(ws)), min(horizon, to_slot(we)) - size
            if hi >= lo:
                spans.append([lo, hi])
        return cp_model.Domain.from_intervals(spans) if spans else cp_model.Domain.from_values([])

    task_chunks: dict[int, list] = {}
    previously_planned: list[tuple[int, object, int, object]] = []  # (prev_slot, start, size, present)
    gap = -(-max(0, inp.break_min) // SLOT_MIN)  # slots, rounded up
    spaced: list = []
    for t in inp.tasks:
        sizes = [-(-s // SLOT_MIN) for s in (t.sizes or split_minutes(t.remaining_min, t.min_block_min, t.max_block_min))]
        lb = max(0, to_slot(t.not_before)) if t.not_before else 0
        dl = to_slot(t.deadline) if t.deadline else None
        hard_deadline = t.tier == 1 and not inp.relax_tier1 and dl is not None and dl <= horizon
        mandatory = hard_deadline
        prev = [to_slot(p) for p in t.previous_starts]
        chunks = []
        for k, size in enumerate(sizes):
            ub_end = min(horizon, dl) if hard_deadline else horizon
            domain = cp_model.Domain(lb, ub_end - size) if ub_end - size >= lb else cp_model.Domain.from_values([])
            if t.windows is not None:
                domain = domain.intersection_with(window_domain(t.windows, size))
            if domain.is_empty():
                # cannot possibly fit; leave it to the drop penalty (or infeasibility for Tier 1)
                if mandatory:
                    m.add_bool_or([])  # empty clause = INFEASIBLE -> solve() re-runs relaxed
                present = m.new_constant(0)
                start = m.new_constant(0)
            else:
                present = m.new_constant(1) if mandatory else m.new_bool_var(f"p_{t.task_id}_{k}")
                start = m.new_int_var_from_domain(domain, f"s_{t.task_id}_{k}")
                intervals.append(
                    m.new_optional_interval_var(start, size, start + size, present, f"iv_{t.task_id}_{k}")
                )
                if gap:
                    spaced.append(m.new_optional_interval_var(start, size + gap, start + size + gap, present,
                                                              f"sp_{t.task_id}_{k}"))
            chunks.append((start, size, present))
            imp = max(1, t.importance)
            if not mandatory:
                objective.append(DROP_WEIGHT[t.tier] * imp * size * (1 - present))
            objective.append(EARLY_WEIGHT[t.tier] * imp * start)
            if dl is not None and not hard_deadline:
                late = m.new_int_var(0, horizon, f"late_{t.task_id}_{k}")
                m.add(late >= start + size - dl).only_enforce_if(present)
                objective.append(LATE_WEIGHT * imp * late)
            if k < len(prev) and prev[k] >= 0:
                previously_planned.append((prev[k], start, size, present))
                dev = m.new_int_var(0, horizon, f"dev_{t.task_id}_{k}")
                m.add(dev >= start - prev[k]).only_enforce_if(present)
                m.add(dev >= prev[k] - start).only_enforce_if(present)
                objective.append(inp.stability_weight * imp * dev)
            if t.fresh_mind and inp.fresh_windows:
                dom = fresh_domain(size)
                in_fresh = m.new_bool_var(f"fresh_{t.task_id}_{k}")
                if dom.is_empty():
                    m.add(in_fresh == 0)
                else:
                    m.add_linear_expression_in_domain(start, dom).only_enforce_if(in_fresh)
                m.add_implication(in_fresh, present)
                objective.append(FRESH_MISS_WEIGHT * imp * (present - in_fresh))
        # chunks run in order; a later chunk only exists if the earlier one does
        for (s0, z0, p0), (s1, _, p1) in zip(chunks, chunks[1:]):
            m.add_implication(p1, p0)
            m.add(s1 >= s0 + z0).only_enforce_if(p1)
        if t.start_now and chunks:
            m.add(chunks[0][0] == lb).only_enforce_if(chunks[0][2])
        task_chunks[t.task_id] = chunks

    for t in inp.tasks:
        for dep in t.depends_on:
            if dep not in task_chunks or not task_chunks[t.task_id]:
                continue
            first_start, _, first_present = task_chunks[t.task_id][0]
            for ds, dz, dp in task_chunks[dep]:
                m.add_implication(first_present, dp)
                m.add(first_start >= ds + dz).only_enforce_if(first_present)

    if inp.preserve_order:
        previously_planned.sort(key=lambda x: x[0])
        for i, (_, s0, z0, p0) in enumerate(previously_planned):
            for _, s1, _, p1 in previously_planned[i + 1 :]:
                m.add(s1 >= s0 + z0).only_enforce_if([p0, p1])

    m.add_no_overlap(intervals)
    if len(spaced) > 1:
        m.add_no_overlap(spaced)
    m.minimize(sum(objective))

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = max(1, inp.workers)
    solver.parameters.max_time_in_seconds = inp.time_limit_s
    solver.parameters.random_seed = 7  # same input -> same plan
    code = solver.solve(m)

    if code == cp_model.INFEASIBLE and not inp.relax_tier1:
        relaxed = solve(SolveInput(**{**inp.__dict__, "relax_tier1": True}))
        relaxed.status = "conflict"
        return relaxed
    if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return SolveResult("infeasible", [], {}, [], None)

    planned: list[PlannedChunk] = []
    for a, start, size in anchor_vars:
        s = solver.value(start)
        planned.append(PlannedChunk(to_dt(s), to_dt(s + size), anchor_id=a.anchor_id, nominal_start=a.start))
    unscheduled: dict[int, int] = {}
    late: list[int] = []
    for t in inp.tasks:
        for k, (start, size, present) in enumerate(task_chunks[t.task_id]):
            if solver.value(present):
                s = solver.value(start)
                planned.append(PlannedChunk(to_dt(s), to_dt(s + size), task_id=t.task_id, chunk_index=k))
                if t.deadline and to_dt(s + size) > t.deadline and t.task_id not in late:
                    late.append(t.task_id)
            else:
                unscheduled[t.task_id] = unscheduled.get(t.task_id, 0) + size * SLOT_MIN
    if inp.relax_tier1:
        late += [t.task_id for t in inp.tasks if t.tier == 1 and t.task_id in unscheduled and t.task_id not in late]
    planned.sort(key=lambda c: c.start)
    status = "optimal" if code == cp_model.OPTIMAL else "feasible"
    return SolveResult(status, planned, unscheduled, late, solver.objective_value)
