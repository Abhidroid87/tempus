"""Talking about money. You say what's going on ("I've been eating out a lot"); the AI asks the one thing
it needs (how much, how often), then proposes what to log, a cut, and a savings goal for what you want
("model tokens", "a GPU"). The advice is grounded in your own numbers: this month's spending by category
and, per savings goal, the Monte Carlo odds now vs. with the cut. Nothing is logged until you Apply."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import FinanceMessage, Goal, Transaction
from tempus.services import finance
from tempus.services.planner import now_local
from tempus.services.profile import context as profile_context

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "log": {"type": "array", "items": {"type": "object", "properties": {
            "amount": {"type": "number"}, "category": {"type": "string"},
            "necessity": {"type": "string", "enum": ["essential", "useful", "waste"]},
            "note": {"type": "string"}, "period": {"type": "string", "enum": ["once", "week", "month"]}},
            "required": ["amount", "category", "necessity", "note", "period"]}},
        "cut": {"type": "object", "properties": {"category": {"type": "string"}, "monthly_amount": {"type": "number"}},
                "required": ["category", "monthly_amount"]},
        "goal": {"type": "object", "properties": {"title": {"type": "string"}, "target_amount": {"type": "number"},
                                                   "months": {"type": "integer"}},
                 "required": ["title", "target_amount", "months"]},
        "tips": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["reply", "log", "cut", "goal", "tips"],
}
SYSTEM = """You are Tempus, a practical money coach in a personal planner. Talk like a friend who is good with
money: short, concrete, no lectures. Use their numbers below.
- If they mention spending without an amount or how often, ASK (one question) before logging anything.
- log: spending they described with a known amount (period once / week / month). category: one short word
  (food_out, groceries, transport, subscriptions, shopping, fun, bills, rent, health, other). necessity:
  essential / useful / waste (eating out often or impulse buys = waste or useful, be honest but kind).
- cut: a realistic monthly reduction for one category when they want to improve (e.g. food_out 3000).
- goal: when they want to save for something specific (e.g. model tokens, a GPU, a trip): title, amount,
  months. Otherwise amount 0.
- tips: 2-3 specific, doable actions (e.g. "cook on weekdays, eat out Fri only", "set a weekly cash cap").
Leave fields empty / 0 when not applicable. JSON only."""


def _context(s: Session) -> str:
    today = now_local().date()
    m = finance.summary(s, f"{today.year:04d}-{today.month:02d}")
    goals = list(s.scalars(select(Goal).where(Goal.kind == "finance", Goal.status == "active")))
    lines = [f"Today {today:%A %Y-%m-%d}.", profile_context(s) or "",
             f"This month so far: income {m['income']:.0f}, spent {m['spend']:.0f}, waste {m['by_necessity']['waste']:.0f}.",
             "By category: " + (", ".join(f"{k} {v:.0f}" for k, v in list(m["by_category"].items())[:8]) or "nothing logged")]
    for g in goals:
        lines.append(f"Savings goal: {g.title}, {float(g.saved_amount):.0f} of {float(g.target_amount):.0f} by {g.target_date}")
    thread = list(s.scalars(select(FinanceMessage).order_by(FinanceMessage.id.desc()).limit(10)))[::-1]
    lines += ["Conversation so far:", *[f"{'You' if x.role == 'assistant' else 'Them'}: {x.body}" for x in thread]]
    return "\n".join(x for x in lines if x)


def impact(s: Session, cut: float, extra_goal: dict | None = None) -> list[str]:
    """What a monthly cut does to each savings goal's odds, from your own history (Monte Carlo)."""
    today = now_local().date()
    out = []
    for g in s.scalars(select(Goal).where(Goal.kind == "finance", Goal.status == "active")):
        o = finance.goal_odds(s, g, today, cut=cut)
        if o.get("enough_data") and o.get("p_hit") is not None:
            out.append(f"“{g.title}”: {round(o['p_hit'] * 100)}% chance now → {round(o['p_hit_with_cut'] * 100)}% with that cut.")
        else:
            out.append(f"“{g.title}”: log a couple of months of income and spending and I can show your odds.")
    if extra_goal and extra_goal.get("target_amount") and cut > 0:
        months = max(1, int(extra_goal.get("months") or 6))
        need = float(extra_goal["target_amount"]) / months
        out.append(f"Saving {cut:.0f}/month covers {min(100, round(cut / need * 100))}% of what “{extra_goal['title']}` needs "
                   f"({need:.0f}/month for {months} months).".replace("`", "”"))
    return out


def reply(s: Session, body: str, source: str = "pc") -> dict:
    out = llm.complete_json("finance_chat", SYSTEM, _context(s) + f"\nThem: {body}", SCHEMA, temperature=0.3)
    s.add(FinanceMessage(role="user", body=body.strip(), source=source))
    s.flush()
    today = now_local().date()
    rows: list[dict] = []
    for x in out.get("log") or []:
        amt = float(x.get("amount") or 0)
        if amt <= 0:
            continue
        per = x.get("period") or "once"
        rows.append({"field": "log", "amount": amt, "category": (x.get("category") or "other").strip().lower()[:40],
                     "necessity": x.get("necessity") or "useful", "note": (x.get("note") or "")[:200], "period": per,
                     "label": f"Log {amt:.0f} on {x.get('category') or 'other'}" + ("" if per == "once" else f" (this {per})")})
    cut = out.get("cut") or {}
    cut_amt = float(cut.get("monthly_amount") or 0)
    g = out.get("goal") or {}
    goal = g if float(g.get("target_amount") or 0) > 0 and g.get("title") else None
    if goal:
        months = max(1, int(goal.get("months") or 6))
        rows.append({"field": "goal", "title": goal["title"][:120], "target_amount": float(goal["target_amount"]), "months": months,
                     "label": f"New savings goal: {goal['title']} ({float(goal['target_amount']):.0f} in {months} months)"})
    for i, r in enumerate(rows):
        r["id"] = f"r{i + 1}"
    advice = [*(out.get("tips") or [])][:3]
    if cut_amt > 0:
        advice = [f"Cut {cut.get('category') or 'spending'} by {cut_amt:.0f} a month.", *advice, *impact(s, cut_amt, goal)]
    msg = FinanceMessage(role="assistant", body=(out.get("reply") or "Noted.").strip(), source=source,
                         change_set={"status": "proposed", "rows": rows} if rows else None, advice=advice or None)
    s.add(msg)
    s.flush()
    return as_dict(msg)


def apply_changes(s: Session, message_id: int, row_ids: list[str] | None = None, discard: bool = False) -> dict:
    from tempus.services.taskchat import log

    m = s.get(FinanceMessage, message_id)
    cs = m.change_set if m else None
    if not cs or cs.get("status") != "proposed":
        raise ValueError("those changes were already handled")
    if discard:
        m.change_set = {**cs, "status": "discarded"}
        return {"applied": []}
    today = now_local().date()
    rows = [r for r in cs["rows"] if row_ids is None or r["id"] in row_ids]
    for r in rows:
        if r["field"] == "log":
            s.add(Transaction(occurred_on=today, amount=Decimal(str(r["amount"])), direction="expense", category=r["category"],
                              necessity=r["necessity"], note=(r["note"] + (f" (per {r['period']})" if r["period"] != "once" else ""))[:200],
                              source="chat"))
        elif r["field"] == "goal":
            base = "".join(c if c.isalnum() else "-" for c in r["title"].lower()).strip("-")[:40] or "savings"
            slug, n = base, 2
            while s.scalar(select(Goal).where(Goal.slug == slug)):
                slug, n = f"{base}-{n}", n + 1
            s.add(Goal(slug=slug, title=r["title"], kind="finance", area="money", target_amount=Decimal(str(r["target_amount"])),
                       target_date=today + timedelta(days=30 * r["months"]), saved_amount=Decimal("0"),
                       why="Saving for something you want"))
        log(s, "changed", f"Money: {r['label']} (you applied it)")
    m.change_set = {**cs, "status": "applied", "applied": [r["id"] for r in rows]}
    s.flush()
    return {"applied": [r["label"] for r in rows]}


def as_dict(m: FinanceMessage) -> dict:
    return {"id": m.id, "role": m.role, "body": m.body, "change_set": m.change_set, "advice": m.advice or [],
            "created_at": m.created_at.isoformat()}


def thread(s: Session, limit: int = 40) -> list[dict]:
    return [as_dict(m) for m in list(s.scalars(select(FinanceMessage).order_by(FinanceMessage.id.desc()).limit(limit)))[::-1]]
