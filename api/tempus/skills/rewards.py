"""Rewards: unlock minutes you've earned and spent (read-only in chat; earning happens by finishing blocks)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from tempus.models import ChatSession
from tempus.skills import Skill


def read(s: Session, cs: ChatSession) -> str:
    from tempus.services import rewards

    from tempus.services.planner import now_local

    try:
        rows = rewards.ledger(s, days=30)
    except Exception:  # noqa: BLE001 - rewards are context, never a reason to fail a turn
        return "REWARDS: unknown."
    today = now_local().date().isoformat()
    earned = sum(r["minutes"] for r in rows if r["kind"] == "earn" and str(r["created_at"])[:10] == today)
    return f"REWARDS: {rewards.balance(rows)} unlock minutes available ({earned} earned today)."


SKILL = Skill("rewards", "Rewards", "unlock minutes earned and spent", "nothing (read-only in chat)", read)
