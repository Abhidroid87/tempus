"""Focus-for-leisure: finishing scheduled blocks earns unlock minutes the phone can spend on
distracting apps guilt-free. Skipping, pausing or abandoning a block earns nothing.

The rule lives here AND in the Android app (RewardRules.kt) and must stay identical, because the
phone grants rewards offline. Earn ids are derived from the block ("earn-block-<id>") so the
phone's offline grant and the PC's record of the same completion are the same ledger row.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import RewardEvent, SessionLog
from tempus.services.planner import now_local

EARN_SHARE, EARN_MIN, EARN_MAX = 0.2, 5, 30


def earned_minutes(actual_min: int, planned_min: int) -> int:
    """20% of the planned block (5..30 min), only if at least half of it was actually done."""
    if planned_min <= 0 or actual_min < planned_min * 0.5:
        return 0
    return max(EARN_MIN, min(EARN_MAX, round(planned_min * EARN_SHARE)))


def ledger(s: Session, days: int = 30) -> list[dict]:
    since = now_local() - timedelta(days=days)
    rows: dict[str, dict] = {}
    for x in s.scalars(select(SessionLog).where(SessionLog.ended_at >= since, SessionLog.block_id.is_not(None))):
        m = earned_minutes(x.actual_min, x.planned_min)
        if m:
            rows[f"earn-block-{x.block_id}"] = {"id": f"earn-block-{x.block_id}", "kind": "earn", "minutes": m,
                                                "reason": "Completed a scheduled block", "task_id": x.task_id,
                                                "block_id": x.block_id, "source": "pc", "created_at": x.ended_at.isoformat()}
    for e in s.scalars(select(RewardEvent).where(RewardEvent.created_at >= since)):
        rows.setdefault(e.id, {"id": e.id, "kind": e.kind, "minutes": e.minutes, "reason": e.reason, "task_id": e.task_id,
                               "block_id": e.block_id, "source": e.source, "created_at": e.created_at.isoformat()})
    return sorted(rows.values(), key=lambda r: r["created_at"])


def balance(rows: list[dict]) -> int:
    return sum(r["minutes"] if r["kind"] == "earn" else -r["minutes"] for r in rows)
