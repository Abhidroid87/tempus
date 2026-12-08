"""Finance: transactions, month summaries, and Monte Carlo odds for finance goals.

Odds are a bootstrap of YOUR monthly net savings (income - spending), resampled over the
months left until the goal's date, so the spread is your real month-to-month variance,
not an assumed distribution. "What if I cut X/month" just shifts every simulated month by X.
Goal-linked transactions are treated as money moved into the goal, not as spending.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Goal, Transaction

PATHS = 4000
MIN_MONTHS = 2


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _months_between(a: date, b: date) -> int:
    return max(0, (b.year - a.year) * 12 + (b.month - a.month))


def monthly_history(s: Session, today: date, months: int = 12) -> dict[str, dict]:
    """Complete months only (the current month is still moving), oldest first."""
    y, m = today.year, today.month - months
    while m <= 0:
        y, m = y - 1, m + 12
    start = date(y, m, 1)
    rows = s.scalars(select(Transaction).where(Transaction.occurred_on >= start,
                                               Transaction.occurred_on < date(today.year, today.month, 1)))
    out: dict[str, dict] = defaultdict(lambda: {"income": 0.0, "spend": 0.0, "waste": 0.0, "to_goals": 0.0})
    for t in rows:
        m, amt = out[_month(t.occurred_on)], float(t.amount)
        if t.goal_id:
            m["to_goals"] += amt
        elif t.direction == "income":
            m["income"] += amt
        else:
            m["spend"] += amt
            if t.necessity == "waste":
                m["waste"] += amt
    for m in out.values():
        m["net"] = m["income"] - m["spend"]
    return dict(sorted(out.items()))


def progress(s: Session, goal: Goal) -> float:
    linked = sum(float(t.amount) for t in s.scalars(select(Transaction).where(Transaction.goal_id == goal.id)))
    return float(goal.saved_amount or 0) + linked


def goal_odds(s: Session, goal: Goal, today: date, cut: float = 0.0, extra_spend: float = 0.0) -> dict:
    hist = monthly_history(s, today)
    nets = np.array([m["net"] for m in hist.values()], dtype=float)
    finance_goals = s.scalar(select(Goal.id).where(Goal.kind == "finance", Goal.status == "active",
                                                   Goal.id != goal.id).limit(1)) is not None
    share = 0.5 if finance_goals else 1.0  # two or more finance goals split your savings evenly
    saved = progress(s, goal) - extra_spend
    target = float(goal.target_amount or 0)
    months_left = _months_between(today, goal.target_date) if goal.target_date else 0
    base = {
        "goal": goal.slug, "target": target, "saved": round(saved, 2), "remaining": round(max(0.0, target - saved), 2),
        "months_left": months_left, "history_months": len(nets),
        "monthly_net_mean": round(float(nets.mean()), 2) if len(nets) else None,
        "waste_monthly_avg": round(float(np.mean([m["waste"] for m in hist.values()])), 2) if hist else 0.0,
        "cut": cut, "assumption": f"{int(share * 100)}% of your monthly net savings go to this goal",
    }
    if saved >= target:
        return {**base, "enough_data": True, "p_hit": 1.0, "p_hit_with_cut": 1.0, "fan": [], "fan_with_cut": []}
    if len(nets) < MIN_MONTHS or months_left == 0:
        why = "goal date has passed" if months_left == 0 else f"need {MIN_MONTHS} full months of transactions"
        return {**base, "enough_data": False, "reason": why, "p_hit": None, "p_hit_with_cut": None,
                "fan": [], "fan_with_cut": []}

    rng = np.random.default_rng(7)  # same data -> same odds; no flicker between refreshes
    draws = rng.choice(nets, size=(PATHS, months_left), replace=True) * share

    def run(add: float) -> tuple[float, list[dict]]:
        paths = saved + np.cumsum(draws + add * share, axis=1)
        p = float((paths[:, -1] >= target).mean())
        q = np.percentile(paths, [10, 50, 90], axis=0)
        fan = [{"month": i + 1, "p10": round(float(q[0, i]), 2), "p50": round(float(q[1, i]), 2),
                "p90": round(float(q[2, i]), 2)} for i in range(months_left)]
        return p, fan

    p, fan = run(0.0)
    p_cut, fan_cut = run(cut) if cut else (p, fan)
    return {**base, "enough_data": True, "p_hit": p, "p_hit_with_cut": p_cut, "fan": fan, "fan_with_cut": fan_cut}


def summary(s: Session, month: str) -> dict:
    y, m = (int(x) for x in month.split("-"))
    start, end = date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1)
    rows = list(s.scalars(select(Transaction).where(Transaction.occurred_on >= start, Transaction.occurred_on < end)
                          .order_by(Transaction.occurred_on.desc(), Transaction.id.desc())))
    income = sum(float(t.amount) for t in rows if t.direction == "income" and not t.goal_id)
    spend = sum(float(t.amount) for t in rows if t.direction == "expense" and not t.goal_id)
    by_cat: dict[str, float] = defaultdict(float)
    by_need: dict[str, float] = defaultdict(float)
    for t in rows:
        if t.direction == "expense" and not t.goal_id:
            by_cat[t.category] += float(t.amount)
            by_need[t.necessity] += float(t.amount)
    return {
        "month": month, "income": round(income, 2), "spend": round(spend, 2), "net": round(income - spend, 2),
        "savings_rate": round((income - spend) / income, 3) if income else None,
        "to_goals": round(sum(float(t.amount) for t in rows if t.goal_id), 2),
        "by_category": dict(sorted(by_cat.items(), key=lambda kv: -kv[1])),
        "by_necessity": {k: round(by_need.get(k, 0.0), 2) for k in ("essential", "useful", "waste")},
        "transactions": [{"id": t.id, "occurred_on": t.occurred_on.isoformat(), "amount": float(t.amount),
                          "direction": t.direction, "category": t.category, "necessity": t.necessity, "note": t.note,
                          "goal_id": t.goal_id} for t in rows],
    }


def verify_transaction(s: Session, t: dict, today: date) -> dict:
    """Same idea as task verification: what would this entry do, before it is saved."""
    checks: list[dict] = []
    amount = float(t["amount"])
    dup = s.scalar(select(Transaction.id).where(
        Transaction.occurred_on == t["occurred_on"], Transaction.amount == Decimal(str(amount)),
        Transaction.direction == t["direction"], Transaction.category == t["category"]).limit(1))
    if dup:
        checks.append({"level": "warn", "code": "duplicate", "message": "Looks like a duplicate of an entry on the same day."})
    if t["direction"] == "expense" and not t.get("goal_id"):
        past = [float(x.amount) for x in s.scalars(select(Transaction).where(
            Transaction.direction == "expense", Transaction.goal_id.is_(None)).limit(500))]
        if len(past) >= 10 and amount >= 3 * float(np.median(past)):
            checks.append({"level": "info", "code": "large", "message": f"About {amount / float(np.median(past)):.0f}× your typical expense."})
        for g in s.scalars(select(Goal).where(Goal.kind == "finance", Goal.status == "active")):
            before = goal_odds(s, g, today)
            if not before["enough_data"]:
                continue
            after = goal_odds(s, g, today, extra_spend=amount)
            if after["p_hit"] is not None and before["p_hit"] is not None and before["p_hit"] - after["p_hit"] >= 0.005:
                checks.append({"level": "warn" if t.get("necessity") == "waste" else "info", "code": "goal_impact",
                               "message": f"Moves P(hit “{g.title}”) {before['p_hit']:.0%} → {after['p_hit']:.0%}."})
    if t.get("necessity") == "waste":
        checks.append({"level": "info", "code": "waste", "message": "Marked as waste: it will count toward your “cut” suggestion."})
    if not checks:
        checks.append({"level": "ok", "code": "clean", "message": "Looks fine."})
    return {"lockable": True, "checks": checks}
