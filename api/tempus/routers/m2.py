"""Milestone 2 endpoints: finance (+ Monte Carlo odds), analytics, drift, knowledge graph,
guided end-of-day review."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.db import get_session
from tempus.models import Goal, Transaction
from tempus.services import analytics, finance, kgraph, journal
from tempus.services.planner import now_local
from tempus.services.review import nightly

router = APIRouter(prefix="/v1", tags=["m2"])


# ------------------------------------------------------------------ finance
class TransactionIn(BaseModel):
    occurred_on: date
    amount: float = Field(gt=0, le=100_000_000)
    direction: Literal["expense", "income"] = "expense"
    category: str = Field("other", min_length=1, max_length=40)
    necessity: Literal["essential", "useful", "waste"] = "useful"
    note: str = ""
    goal_slug: str | None = None  # money moved into a finance goal


def _goal_id(s: Session, slug: str | None) -> int | None:
    if not slug:
        return None
    g = s.scalar(select(Goal).where(Goal.slug == slug))
    if g is None:
        raise HTTPException(404, f"unknown goal '{slug}'")
    return g.id


@router.post("/verify/transaction")
def verify_transaction(body: TransactionIn, s: Session = Depends(get_session)):
    data = {**body.model_dump(), "category": body.category.strip().lower(), "goal_id": _goal_id(s, body.goal_slug)}
    return finance.verify_transaction(s, data, now_local().date())


@router.post("/finance/transactions")
def add_transaction(body: TransactionIn, s: Session = Depends(get_session)):
    t = Transaction(occurred_on=body.occurred_on, amount=body.amount, direction=body.direction,
                    category=body.category.strip().lower(), necessity=body.necessity, note=body.note,
                    goal_id=_goal_id(s, body.goal_slug))
    s.add(t)
    s.commit()
    return {"id": t.id}


@router.delete("/finance/transactions/{tid}")
def delete_transaction(tid: int, s: Session = Depends(get_session)):
    t = s.get(Transaction, tid)
    if t is None:
        raise HTTPException(404, "transaction not found")
    s.delete(t)
    s.commit()
    return {"deleted": tid}


@router.get("/finance/summary")
def finance_summary(month: str | None = None, s: Session = Depends(get_session)):
    today = now_local().date()
    return finance.summary(s, month or f"{today.year:04d}-{today.month:02d}")


class FinanceGoalIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str
    why: str = ""
    target_amount: float = Field(gt=0)
    target_date: date
    saved_amount: float = Field(0, ge=0)


@router.post("/finance/goals")
def upsert_finance_goal(body: FinanceGoalIn, s: Session = Depends(get_session)):
    g = s.scalar(select(Goal).where(Goal.slug == body.slug)) or Goal(slug=body.slug)
    g.title, g.why, g.kind = body.title, body.why, "finance"
    g.target_amount, g.target_date, g.saved_amount = body.target_amount, body.target_date, body.saved_amount
    s.add(g)
    s.commit()
    return {"slug": g.slug}


@router.get("/finance/goals")
def finance_goals(cut: float = 0.0, s: Session = Depends(get_session)):
    today = now_local().date()
    out = []
    for g in s.scalars(select(Goal).where(Goal.kind == "finance", Goal.status == "active").order_by(Goal.id)):
        odds = finance.goal_odds(s, g, today, cut=cut)
        out.append({"slug": g.slug, "title": g.title, "why": g.why, "target_date": g.target_date.isoformat(),
                    **odds})
    return out


class MoneyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.get("/finance/chat")
def finance_chat_thread(s: Session = Depends(get_session)):
    from tempus.services import financechat

    return financechat.thread(s)


@router.post("/finance/chat")
def finance_chat(body: MoneyIn, s: Session = Depends(get_session)):
    """Talk about money: it asks what it needs, then proposes what to log, a cut and a savings goal."""
    from tempus.llm import LlmUnavailable
    from tempus.services import financechat

    try:
        out = financechat.reply(s, body.body)
    except LlmUnavailable as e:
        raise HTTPException(503, f"local model unavailable: {e}") from e
    s.commit()
    return out


class MoneyApplyIn(BaseModel):
    message_id: int
    rows: list[str] | None = None
    discard: bool = False


@router.post("/finance/chat/apply")
def finance_chat_apply(body: MoneyApplyIn, s: Session = Depends(get_session)):
    from tempus.services import financechat

    try:
        out = financechat.apply_changes(s, body.message_id, body.rows, body.discard)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    s.commit()
    return out


# ------------------------------------------------------------------ analytics
@router.get("/analytics/daily")
def analytics_daily(days: int = 7, s: Session = Depends(get_session)):
    return analytics.daily(s, max(1, min(days, 31)))


@router.get("/analytics/patterns")
def analytics_patterns(days: int = 90, s: Session = Depends(get_session)):
    return analytics.patterns(s, max(7, min(days, 365)))


@router.get("/analytics/odds-trend")
def analytics_odds_trend(weeks: int = 8, s: Session = Depends(get_session)):
    goals = s.scalars(select(Goal).where(Goal.status == "active", Goal.kind == "habit").order_by(Goal.id))
    return [{"slug": g.slug, "title": g.title, "points": analytics.odds_trend(s, g, max(2, min(weeks, 26)))} for g in goals]


@router.get("/insights")
def insights(s: Session = Depends(get_session)):
    from tempus.services import insights as ins

    return ins.build(s)


@router.get("/activity/drift")
def activity_drift(s: Session = Depends(get_session)):
    return analytics.drift(s)


@router.get("/graph")
def knowledge_graph(s: Session = Depends(get_session)):
    return kgraph.build(s)


# ------------------------------------------------------------------ end-of-day review
@router.get("/review/day")
def review_day(day: date | None = None, s: Session = Depends(get_session)):
    return analytics.day_review(s, day or now_local().date())


class JournalEntry(BaseModel):
    slug: str
    did_today: str = ""
    next_ideas: str = ""


class ShutdownIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    energy: int = Field(ge=1, le=5)
    note: str = ""
    helpful: Literal["yes", "somewhat", "no"] | None = None
    tags: list[str] = []
    journals: list[JournalEntry] = []
    use_llm: bool = True


@router.post("/review/shutdown")
def shutdown(body: ShutdownIn, s: Session = Depends(get_session)):
    """The guided shutdown: rate the day, write journals, then run the nightly review now
    (close out the day, plan tomorrow) instead of waiting for 22:30."""
    from tempus.services import daystyle

    today = now_local().date()
    learned = daystyle.review(s, today, body.rating, body.helpful, body.tags, body.note, body.energy, use_llm=body.use_llm)
    for j in body.journals:
        if j.did_today.strip() or j.next_ideas.strip():
            journal.write_journal(s, j.slug, today, j.did_today, j.next_ideas)
    s.flush()
    report = nightly(s, use_llm=body.use_llm)
    s.commit()
    return {"tomorrow": analytics.day_review(s, date.fromordinal(today.toordinal() + 1))["tomorrow"],
            "subtasks": report["subtasks"], "plateaus": report["plateaus"], "learned": learned}


# ------------------------------------------------------------------ your day: plan + how it should feel
@router.get("/day/plan")
def day_plan(day: date | None = None, s: Session = Depends(get_session)):
    from tempus.routers.common import project_after_plan
    from tempus.services import daystyle, experiments
    from tempus.services.planner import replan

    if day is None or day == now_local().date():
        had = experiments.today(s)
        e = experiments.run(s)  # at most one a day; restores yesterday's
        if e is not None and had is None:
            replan(s, trigger="manual", reason="today's experiment")
    out = daystyle.day_plan(s, day)
    out["experiment"] = experiments.today(s)
    s.commit()
    project_after_plan(s)
    return out


class RepeatIn(BaseModel):
    items: list[dict]


@router.post("/day/repeat")
def day_repeat(body: RepeatIn, s: Session = Depends(get_session)):
    """"Same again tomorrow": copy what you kept from today's offer to tomorrow."""
    from tempus.routers.common import project_after_plan
    from tempus.services import daystyle
    from tempus.services.planner import replan

    ids = daystyle.repeat(s, body.items)
    replan(s, trigger="manual", reason="repeat today tomorrow")
    s.commit()
    project_after_plan(s)
    return {"created": ids}


class StyleIn(BaseModel):
    break_min: int | None = Field(None, ge=0, le=30)
    max_block_min: int | None = Field(None, ge=25, le=120)
    focus_cap_min: int | None = Field(None, ge=60, le=600)


@router.put("/day/style")
def day_style(body: StyleIn, s: Session = Depends(get_session)):
    from tempus.routers.common import project_after_plan
    from tempus.services import daystyle
    from tempus.services.planner import replan

    st = daystyle.update_style(s, body.model_dump(exclude_none=True))
    replan(s, trigger="manual", reason="day style changed")
    s.commit()
    project_after_plan(s)
    return daystyle.style_dict(st)


# ------------------------------------------------------------------ anti-idle day strategy
@router.post("/day-fill/propose")
def day_fill_propose(hours: int | None = None, s: Session = Depends(get_session)):
    from tempus.services import dayfill

    out = dayfill.propose(s, hours)
    s.rollback()
    return out


class DayFillIn(BaseModel):
    items: list[dict]


@router.post("/day-fill/confirm")
def day_fill_confirm(body: DayFillIn, s: Session = Depends(get_session)):
    from tempus.routers.common import project_after_plan
    from tempus.services import dayfill

    out = dayfill.confirm(s, body.items)
    s.commit()
    project_after_plan(s)
    return out
