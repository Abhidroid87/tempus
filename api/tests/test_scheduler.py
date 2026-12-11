from datetime import datetime, timedelta

import pytest

from tempus.scheduler.model import FixedBlock, FlexAnchor, SolveInput, TaskSpec, solve, split_minutes

NOW = datetime(2026, 12, 8, 9, 0)


def at(h: int, m: int = 0, day: int = 0) -> datetime:
    return NOW.replace(hour=h, minute=m) + timedelta(days=day)


def no_overlaps(chunks):
    ordered = sorted(chunks, key=lambda c: c.start)
    return all(a.end <= b.start for a, b in zip(ordered, ordered[1:]))


def task_chunks(res, task_id):
    return [c for c in res.chunks if c.task_id == task_id]


def base_input(tasks, **kw):
    kw.setdefault("fixed", [FixedBlock("lunch", at(13), at(14)), FixedBlock("sleep", at(23), at(7, day=1))])
    return SolveInput(now=NOW, horizon_end=at(23), tasks=tasks, workers=1, time_limit_s=5, **kw)


def test_split_minutes_respects_bounds():
    assert split_minutes(200, 25, 90) == [70, 65, 65]
    assert split_minutes(30, 25, 90) == [30]
    assert all(s <= 90 for s in split_minutes(500, 25, 90))


def test_plan_has_no_overlaps_and_routes_around_anchors():
    tasks = [TaskSpec(i, tier=2, remaining_min=90) for i in range(1, 5)]
    res = solve(base_input(tasks))
    assert res.status in ("optimal", "feasible")
    assert no_overlaps(res.chunks)
    for c in res.chunks:
        assert c.end <= at(13) or c.start >= at(14)


def test_domino_insert_urgent_task_shifts_lower_tiers_with_minimal_churn():
    a = TaskSpec(1, tier=2, remaining_min=60, previous_starts=(at(9),))
    b = TaskSpec(2, tier=2, remaining_min=60, previous_starts=(at(10),))
    c = TaskSpec(3, tier=3, remaining_min=60, previous_starts=(at(11),))
    urgent = TaskSpec(9, tier=1, remaining_min=60, deadline=at(10, 30))
    res = solve(base_input([a, b, c, urgent]))

    assert res.status in ("optimal", "feasible")
    assert no_overlaps(res.chunks)
    assert task_chunks(res, 9)[0].end <= at(10, 30)
    # everyone still fits today; order of the existing plan is preserved
    assert res.unscheduled_min == {}
    starts = [task_chunks(res, i)[0].start for i in (1, 2, 3)]
    assert starts == sorted(starts)
    # nothing was pulled *earlier* than its previous slot: the shift is a push, not a reshuffle
    assert starts[0] >= at(9) and starts[1] >= at(10) and starts[2] >= at(11)


def test_tier3_is_displaced_before_tier2_when_day_is_full():
    big = [TaskSpec(i, tier=2, remaining_min=120, max_block_min=120) for i in range(1, 7)]  # 12h of 13h free
    optional = TaskSpec(30, tier=3, remaining_min=120, max_block_min=120)
    res = solve(base_input(big + [optional]))
    assert res.unscheduled_min == {30: 120}


def test_infeasible_tier1_returns_conflict_not_crash():
    t1 = TaskSpec(1, tier=1, remaining_min=180, max_block_min=180, deadline=at(10))
    res = solve(base_input([t1]))
    assert res.status == "conflict"
    assert 1 in res.late_task_ids


def test_dependencies_are_respected():
    first = TaskSpec(1, tier=2, remaining_min=60)
    second = TaskSpec(2, tier=2, remaining_min=60, importance=5, depends_on=(1,))
    res = solve(base_input([second, first]))
    assert task_chunks(res, 2)[0].start >= task_chunks(res, 1)[-1].end


def test_fresh_mind_prefers_fresh_window():
    deep = TaskSpec(1, tier=2, remaining_min=60, fresh_mind=True, not_before=at(9))
    filler = TaskSpec(2, tier=2, remaining_min=60, importance=5)
    res = solve(base_input([deep, filler], fresh_windows=[(at(15), at(17))]))
    c = task_chunks(res, 1)[0]
    assert at(15) <= c.start and c.end <= at(17)


def test_flex_anchor_slides_within_window_but_is_never_dropped():
    piano = FlexAnchor(anchor_id=7, start=at(18), duration_min=30, flex_min=60)
    t1 = TaskSpec(1, tier=1, remaining_min=60, max_block_min=60, deadline=at(18, 30), not_before=at(17, 30))
    res = solve(base_input([t1], flex_anchors=[piano]))
    anchor = [c for c in res.chunks if c.anchor_id == 7]
    assert len(anchor) == 1
    assert at(17) <= anchor[0].start <= at(19)
    assert no_overlaps(res.chunks)


def test_start_now_pins_preempting_task_to_the_current_slot():
    t = TaskSpec(1, tier=1, remaining_min=30, deadline=at(12), start_now=True)
    other = TaskSpec(2, tier=2, remaining_min=60, previous_starts=(at(9),))
    res = solve(base_input([t, other]))
    assert task_chunks(res, 1)[0].start == NOW


@pytest.mark.parametrize("seed_tasks", [8, 16])
def test_scales_to_a_realistic_week_quickly(seed_tasks):
    tasks = [TaskSpec(i, tier=1 + i % 3, remaining_min=45 + 15 * (i % 5)) for i in range(seed_tasks)]
    inp = SolveInput(now=NOW, horizon_end=NOW + timedelta(days=7), tasks=tasks, workers=1, time_limit_s=10)
    res = solve(inp)
    assert res.status in ("optimal", "feasible")
    assert no_overlaps(res.chunks)


def test_time_windows_are_hard_evenings_only_on_weekdays():
    # Tue 9:00 now; "weekday evenings 18:00-21:00" over two days
    windows = ((at(18), at(21)), (at(18, day=1), at(21, day=1)))
    t = TaskSpec(1, tier=2, remaining_min=240, max_block_min=90, windows=windows)
    res = SolveInput(now=NOW, horizon_end=at(23, day=1), tasks=[t], workers=1, time_limit_s=5)
    out = solve(res)
    chunks = task_chunks(out, 1)
    assert chunks and all(any(ws <= c.start and c.end <= we for ws, we in windows) for c in chunks)
    assert sum((c.end - c.start).seconds for c in chunks) // 60 == 240  # 4h fits in 2 x 3h evenings


def test_time_window_too_small_for_tier1_reports_conflict():
    t = TaskSpec(1, tier=1, remaining_min=120, max_block_min=120, deadline=at(22), windows=((at(18), at(19)),))
    out = solve(base_input([t]))
    assert out.status == "conflict"


def test_break_gap_spaces_task_blocks_but_not_routines():
    tasks = [TaskSpec(i, tier=2, remaining_min=60, max_block_min=60) for i in range(1, 4)]
    res = solve(base_input(tasks, break_min=15))
    ordered = sorted((c for c in res.chunks if c.task_id), key=lambda c: c.start)
    assert len(ordered) == 3
    assert all((b.start - a.end) >= timedelta(minutes=15) for a, b in zip(ordered, ordered[1:]))
    # a block may still end right at lunch (lunch is already a break)
    tight = solve(base_input([TaskSpec(9, tier=2, remaining_min=240, max_block_min=60)], break_min=15,
                             fixed=[FixedBlock("lunch", at(10), at(11)), FixedBlock("sleep", at(23), at(7, day=1))]))
    assert any(c.end == at(10) for c in tight.chunks)


def test_one_task_at_several_set_times_fills_each_slot_exactly():
    # "4:30-6:30 today and 3-4 pm tomorrow, same work": unequal chunks, one per slot (not split evenly)
    t = TaskSpec(task_id=1, tier=1, remaining_min=180, importance=5, deadline=at(16, day=1), not_before=at(16, 30),
                 max_block_min=120, min_block_min=60, sizes=(120, 60),
                 windows=((at(16, 30), at(18, 30)), (at(15, day=1), at(16, day=1))))
    res = solve(SolveInput(now=NOW, horizon_end=at(23, day=1), tasks=[t], workers=1, time_limit_s=5))
    got = sorted((c.start, c.end) for c in task_chunks(res, 1))
    assert got == [(at(16, 30), at(18, 30)), (at(15, day=1), at(16, day=1))]
