"""Money, thought about like an economist, from your own numbers (no model guesses amounts).

- insights(): what this month looks like against your own 3-month averages (by category), where the
  month is heading at today's pace, and for each savings goal how long it takes at your real saving rate,
  and how much sooner if you cut your biggest non-essential category by half (the opportunity cost).
- after_expense(): one note in your notifications when you log a non-essential expense: how the category
  stands this month vs usual, and what skipping one purchase like it a week would do for your goal.
Amounts are shown without a currency symbol (TEMPUS_CURRENCY sets one, e.g. "₹").
"""
from __future__ import annotations

import os
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import Goal, Transaction
from tempus.services import finance

CUR = os.environ.get("TEMPUS_CURRENCY", "")


def money(x: float) -> str:
    return f"{CUR}{x:,.0f}"


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def category_averages(s: Session, today: date, months: int = 3) -> dict[str, float]:
    """Average monthly spend per category over the last complete months."""
    end = _month_start(today)
    start = end
    for _ in range(months):
        start = _month_start(start - timedelta(days=1))
    rows = s.scalars(select(Transaction).where(Transaction.direction == "expense", Transaction.goal_id.is_(None),
                                              Transaction.occurred_on >= start, Transaction.occurred_on < end))
    tot: dict[str, float] = defaultdict(float)
    seen: set[str] = set()
    for t in rows:
        tot[t.category] += float(t.amount)
        seen.add(f"{t.occurred_on:%Y-%m}")
    n = max(1, len(seen))
    return {k: v / n for k, v in tot.items()}


def _goal_eta(s: Session, g: Goal, today: date, extra: float = 0.0) -> float | None:
    """Months to the target at your average monthly saving rate (+extra a month); None if you don't save."""
    hist = finance.monthly_history(s, today)
    nets = [m["net"] for m in hist.values()]
    rate = (sum(nets) / len(nets) if nets else 0.0) + extra
    left = max(0.0, float(g.target_amount or 0) - finance.progress(s, g))
    if left == 0:
        return 0.0
    return left / rate if rate > 0 else None


def _ref(key: str) -> dict:
    from tempus.services.references import cite

    return cite(key)


def insights(s: Session, today: date) -> list[dict]:
    month = finance.summary(s, f"{today:%Y-%m}")
    avg = category_averages(s, today)
    out: list[dict] = []
    days = today.day
    dim = (_month_start(today + timedelta(days=32)) - timedelta(days=1)).day
    if month["spend"]:
        pace = month["spend"] / days * dim
        out.append({"kind": "pace", "text": f"{money(month['spend'])} spent so far this month; at this pace about "
                                            f"{money(pace)} by the end of it."})
    for cat, spent in list(month["by_category"].items())[:3]:
        usual = avg.get(cat)
        if usual and spent > usual * 1.15 and spent - usual > 200:
            out.append({"kind": "over", "category": cat,
                        "text": f"{cat.capitalize()}: {money(spent)} this month, {round((spent / usual - 1) * 100)}% above your usual {money(usual)}."})
    waste = month["by_necessity"].get("waste", 0)
    if waste:
        out.append({"kind": "waste", "text": f"{money(waste)} this month went on things you marked as not needed."})
    disc = {k: v for k, v in avg.items() if k not in ("rent", "bills", "groceries", "health", "transport", "education")}
    biggest = max(disc.items(), key=lambda kv: kv[1]) if disc else None
    for g in s.scalars(select(Goal).where(Goal.kind == "finance", Goal.status == "active")):
        eta = _goal_eta(s, g, today)
        if biggest and biggest[1] > 0:
            faster = _goal_eta(s, g, today, extra=biggest[1] / 2)
            if eta and faster is not None:
                out.append({"kind": "goal", "goal": g.slug, "reference": _ref("frederick2009"), "text": (
                    f"“{g.title}”: about {eta:.0f} months at your current saving rate. Halving {biggest[0]} "
                    f"(about {money(biggest[1] / 2)} a month) gets you there in {faster:.0f}, {eta - faster:.0f} months sooner.")})
                continue
        if eta is None:
            out.append({"kind": "goal", "goal": g.slug, "text": f"“{g.title}”: you're not saving on average yet, so it won't come closer on its own."})
        elif eta:
            out.append({"kind": "goal", "goal": g.slug, "text": f"“{g.title}”: about {eta:.0f} months at your current saving rate."})
    return out


def after_expense(s: Session, t: Transaction) -> str | None:
    """The note for one non-essential expense (None for essentials and income)."""
    if t.direction != "expense" or t.necessity == "essential":
        return None
    today = t.occurred_on
    month = finance.summary(s, f"{today:%Y-%m}")
    spent = month["by_category"].get(t.category, float(t.amount))
    usual = category_averages(s, today).get(t.category)
    text = f"{money(float(t.amount))} on {t.category}; {money(spent)} this month"
    if usual:
        diff = round((spent / usual - 1) * 100)
        text += f" ({abs(diff)}% {'above' if diff >= 0 else 'below'} your usual {money(usual)})"
    text += "."
    goal = s.scalar(select(Goal).where(Goal.kind == "finance", Goal.status == "active").order_by(Goal.target_date.nulls_last()).limit(1))
    if goal is not None:
        monthly = float(t.amount) * 52 / 12  # one purchase like this a week
        eta, faster = _goal_eta(s, goal, today), _goal_eta(s, goal, today, extra=monthly)
        if eta and faster is not None and eta - faster >= 0.25:
            text += (f" Skipping one purchase like this a week is about {money(monthly)} a month: “{goal.title}” "
                     f"{round((eta - faster) * 4.3)} weeks sooner. (Thinking of what else the money buys is opportunity "
                     f"cost: Frederick et al. 2009, doi.org/10.1086/599764)")
        else:
            text += f" Skipping one like this a week saves about {money(monthly)} a month toward “{goal.title}”."
    return text
