from datetime import datetime, timedelta

from tempus.scheduler.priority import Candidate, Running, priority_key, should_preempt

NOW = datetime(2026, 12, 8, 9, 0)


def test_anchors_are_never_preempted():
    new = Candidate(1, tier=1, remaining_min=30, deadline=NOW + timedelta(minutes=40))
    d = should_preempt(new, Running(ends_at=NOW + timedelta(minutes=30), task_id=None), NOW)
    assert not d.preempt


def test_urgent_higher_tier_preempts():
    new = Candidate(1, tier=1, remaining_min=60, deadline=NOW + timedelta(hours=2))
    running = Running(ends_at=NOW + timedelta(minutes=50), task_id=2, tier=2)
    assert should_preempt(new, running, NOW).preempt


def test_higher_tier_with_slack_queues_instead():
    new = Candidate(1, tier=1, remaining_min=60, deadline=NOW + timedelta(days=3))
    running = Running(ends_at=NOW + timedelta(minutes=50), task_id=2, tier=2)
    assert not should_preempt(new, running, NOW).preempt


def test_deep_focus_block_is_protected_harder():
    new = Candidate(1, tier=1, remaining_min=60, deadline=NOW + timedelta(hours=4))
    shallow = Running(ends_at=NOW + timedelta(minutes=30), task_id=2, tier=2)
    deep = Running(ends_at=NOW + timedelta(minutes=30), task_id=2, tier=2, fresh_mind=True)
    assert should_preempt(new, shallow, NOW).preempt
    assert not should_preempt(new, deep, NOW).preempt


def test_same_tier_edf_preempts_only_when_waiting_misses_deadline():
    running = Running(ends_at=NOW + timedelta(minutes=90), task_id=2, tier=2, deadline=NOW + timedelta(days=1))
    tight = Candidate(1, tier=2, remaining_min=30, deadline=NOW + timedelta(minutes=60))
    loose = Candidate(3, tier=2, remaining_min=30, deadline=NOW + timedelta(hours=5))
    assert should_preempt(tight, running, NOW).preempt
    assert not should_preempt(loose, running, NOW).preempt


def test_blocked_task_never_preempts():
    new = Candidate(1, tier=1, remaining_min=10, deadline=NOW + timedelta(minutes=20), dependencies_done=False)
    assert not should_preempt(new, Running(ends_at=NOW + timedelta(hours=1), task_id=2, tier=3), NOW).preempt


def test_priority_key_orders_tier_then_edf():
    a = Candidate(1, tier=2, remaining_min=30, deadline=NOW + timedelta(hours=5))
    b = Candidate(2, tier=2, remaining_min=30, deadline=NOW + timedelta(hours=2))
    c = Candidate(3, tier=1, remaining_min=30)
    assert [x.task_id for x in sorted([a, b, c], key=lambda x: priority_key(x, NOW))] == [3, 2, 1]
