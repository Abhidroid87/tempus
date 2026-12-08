"""Goal odds from your own track record: conjugate Beta-Binomial, updated instantly.

Each goal-anchor occurrence is a Bernoulli trial (done / missed). With a flat
Beta(1, 1) prior, the posterior over your true adherence rate is
Beta(1 + done, 1 + missed). We report P(rate >= target) with the 90% credible
interval and n, so a 3-day streak never reads as certainty.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from scipy.stats import beta
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus.models import Anchor, Block, Goal


def posterior(done: int, missed: int, target: float, prior: tuple[float, float] = (1.0, 1.0)) -> dict:
    a, b = prior[0] + done, prior[1] + missed
    dist = beta(a, b)
    lo, hi = dist.ppf([0.05, 0.95])
    return {"done": done, "missed": missed, "n": done + missed, "mean": float(dist.mean()),
            "ci90": [float(lo), float(hi)], "p_hit_target": float(dist.sf(target))}


def goal_odds(s: Session, goal: Goal, now: datetime, window_days: int = 28) -> dict:
    counts = dict(s.execute(
        select(Block.status, func.count())
        .join(Anchor, Anchor.id == Block.anchor_id)
        .where(Anchor.goal_id == goal.id, Block.status.in_(("done", "missed")),
               Block.start_at >= now - timedelta(days=window_days), Block.start_at < now)
        .group_by(Block.status)
    ).all())
    return {**posterior(counts.get("done", 0), counts.get("missed", 0), goal.target_rate), "window_days": window_days}
