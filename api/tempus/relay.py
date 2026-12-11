"""Supabase async relay: PC <-> cloud mirror <-> phone, so the phone works while the PC is off.

Local Postgres stays the brain. On every sync (tempus up, every 10 min via n8n, tempus down):
  1. pull  pending rows from tempus_mobile_outbox, apply each exactly once (relay_ops),
           interpreting free-text comments with the local model ("do this later" -> defer)
  2. plan  one domino replan for everything that changed, then the vault graph
  3. push  the refreshed mirror (tasks, blocks, goals, pending strategies, comments, PC state)

Optional by design: without SUPABASE_URL + SUPABASE_SERVICE_KEY every call is a no-op.
Talks to Supabase's REST API (PostgREST) with httpx; no SDK needed for upsert/select/delete.
"""
from __future__ import annotations

import logging
import re
import sys
from datetime import date, datetime, time, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, delete
from sqlalchemy.orm import Session

from tempus import graph, llm
from tempus import windows as tw
from tempus.config import settings
from tempus.models import (AiActivity, Anchor, Block, ChatMessage, Checkin, Goal, GoalComment, Nudge, PauseLog, RelayOp, RewardEvent,
                           SessionLog, Strategy, Task, TaskComment)
from tempus.odds import goal_odds
from tempus.services import rewards
from tempus.services.freetime import free_time
from tempus.services.planner import now_local, replan

log = logging.getLogger(__name__)
OPEN = ("pending", "scheduled", "in_progress", "paused")


class RelayError(RuntimeError):
    pass


class Deferred(Exception):
    """Op needs something unavailable right now (e.g. the local model); retry next sync."""


def enabled() -> bool:
    cfg = settings()
    return bool(cfg.supabase_url and cfg.supabase_service_key)


class SchemaBehind(RelayError):
    """The Supabase project is missing a table or column this PC sends (its migrations weren't pushed)."""


_MISSING_COL = re.compile(r"Could not find the '([^']+)' column of '([^']+)'")
_MISSING_TABLE = re.compile(r"(PGRST205|42P01|Could not find the table|relation .* does not exist)")


class Rest:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        cfg = settings()
        key = cfg.supabase_service_key
        if not (key.isascii() and key.isprintable()):
            # e.g. a masked "sb_secret_abcde••••" copied from the CLI/dashboard preview
            raise RelayError("SUPABASE_SERVICE_KEY is masked or garbled (non-ASCII characters). "
                             "Fix it with: tempus supabase key")
        headers = {"apikey": key, "Content-Type": "application/json"}
        if key.startswith("eyJ"):  # legacy service_role JWT; new sb_secret_ keys go in apikey only
            headers["Authorization"] = f"Bearer {key}"
        self.http = httpx.Client(base_url=f"{cfg.supabase_url.rstrip('/')}/rest/v1", headers=headers, timeout=30)

    def _check(self, r: httpx.Response) -> httpx.Response:
        if r.status_code >= 400:
            raise RelayError(f"{r.request.method} {r.request.url.path}: {r.status_code} {r.text[:300]}")
        return r

    def select(self, table: str, **params: str) -> list[dict]:
        return self._check(self.http.get(f"/{table}", params=params)).json()

    def upsert(self, table: str, rows: list[dict], key: str) -> None:
        """Upsert in chunks. If Supabase lacks a column we send (migrations not pushed yet), that column is left
        out and the rest still syncs; a missing table raises SchemaBehind so the caller can skip it."""
        dropped: list[str] = []
        for i in range(0, len(rows), 500):
            chunk = rows[i:i + 500]
            for _ in range(8):
                r = self.http.post(f"/{table}", params={"on_conflict": key}, json=chunk,
                                   headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
                m = _MISSING_COL.search(r.text) if r.status_code >= 400 else None
                if m is None:
                    break
                dropped.append(m.group(1))
                chunk = [{k: v for k, v in row.items() if k != m.group(1)} for row in chunk]
            if r.status_code >= 400 and _MISSING_TABLE.search(r.text):
                raise SchemaBehind(f"Supabase has no table {table}")
            self._check(r)
        if dropped:
            self.warnings.append(f"Supabase table {table} is missing {', '.join(sorted(set(dropped)))}")

    def update(self, table: str, match: dict[str, str], values: dict) -> None:
        self._check(self.http.patch(f"/{table}", params=match, json=values, headers={"Prefer": "return=minimal"}))

    def delete_except(self, table: str, key: str, keep: list[Any], **extra: str) -> None:
        """Remove mirror rows that no longer exist locally (PostgREST needs an explicit filter)."""
        params = {key: f"not.in.({','.join(str(k) for k in keep)})"} if keep else {key: "not.is.null"}
        self._check(self.http.delete(f"/{table}", params={**params, **extra}))


# ------------------------------------------------------------------ apply phone ops
PAUSE_REASONS = {"sleepy", "urgent_work", "blocked", "lost_focus", "break", "other"}


def _pause_reason(r: Any) -> str:
    """Whatever the phone sends ("break" from the notification, a newer app's reason) becomes one the DB keeps."""
    return r if r in PAUSE_REASONS else ("lost_focus" if r is None else "other")


def _at(payload: dict, key: str, default: datetime) -> datetime:
    raw = payload.get(key)
    if not raw:
        return default
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=settings().zone)


def _task(s: Session, payload: dict) -> Task:
    t = s.get(Task, int(payload["task_id"]))
    if t is None:
        raise ValueError(f"task {payload['task_id']} not found")
    return t


def _strategy_runner(s: Session):
    """Same as the PC chat: draft the plan, then answer its form with what the conversation settled."""
    from langgraph.types import Command

    from tempus.main import app

    def run(st: Strategy, answers: dict | None = None) -> dict:
        flow = app.state.strategy_graph
        cfg = {"configurable": {"thread_id": st.thread_id, "session": s}}
        state = flow.invoke({"strategy_id": st.id, "raw_input": st.raw_input}, cfg)
        waiting = state.get("__interrupt__")
        if answers is not None and waiting:
            qs = waiting[0].value.get("questions") or []
            state = flow.invoke(Command(resume={q["key"]: answers.get(q["key"], q.get("default") or "") for q in qs}), cfg)
            waiting = state.get("__interrupt__")
        return {"waiting_for": waiting[0].value if waiting else None}
    return run


def apply_op(s: Session, op: str, p: dict, now: datetime, op_id: str) -> dict:
    if op == "task.session":  # worked offline: from-to, with calibration
        t = _task(s, p)
        start, end = _at(p, "started_at", now), _at(p, "ended_at", now)
        actual = max(0, int((end - start).total_seconds() // 60))
        if p.get("block_id") and (b := s.get(Block, int(p["block_id"]))) and b.status in ("planned", "missed"):
            b.status = "done"
        t.remaining_min = 0 if p.get("finished") else max(0, t.remaining_min - actual)
        t.status = "done" if t.remaining_min == 0 else "scheduled"
        t.completed_at = end if t.status == "done" else None
        s.add(SessionLog(task_id=t.id, block_id=p.get("block_id"), started_at=start, ended_at=end, actual_min=actual,
                         planned_min=int(p.get("planned_min", actual)), cognitive_demand=t.cognitive_demand,
                         difficulty=p.get("difficulty", "balanced"), comment=p.get("comment", "")))
        return {"task_id": t.id, "actual_min": actual, "remaining_min": t.remaining_min}
    if op == "task.pause":
        t = _task(s, p)
        done = int(p.get("minutes_done", 0))
        t.remaining_min = max(0, t.remaining_min - done)
        if p.get("resume_mode", "later") == "later":
            t.not_before = _at(p, "at", now) + timedelta(minutes=60)
        s.add(PauseLog(task_id=t.id, block_id=p.get("block_id"), paused_at=_at(p, "at", now), minutes_done=done,
                       resume_mode=p.get("resume_mode", "later"), reason=_pause_reason(p.get("reason")),
                       note=p.get("note", "")))
        return {"task_id": t.id, "remaining_min": t.remaining_min}
    if op == "task.complete":
        t = _task(s, p)
        t.remaining_min, t.status, t.completed_at = 0, "done", _at(p, "at", now)
        return {"task_id": t.id}
    if op == "task.comment":  # a message in the task's conversation: the AI answers there
        from tempus.services import taskchat

        t = _task(s, p)
        try:
            out = taskchat.reply(s, t, str(p["body"])[:4000], source="mobile")
        except llm.LlmUnavailable as e:
            raise Deferred(str(e)) from e
        return {"task_id": t.id, "intent": out["intent"], "reply": out["reply"], "proposed": bool(out["change_set"])}
    if op == "task.apply":  # you pressed Apply (or Discard) on the side bot's proposed changes
        from tempus.services import taskchat

        t = _task(s, p)
        try:
            return taskchat.apply_changes(s, t, int(p["comment_id"]), p.get("rows"), bool(p.get("discard")))
        except ValueError as e:
            return {"ignored": str(e)}
    if op == "task.create":
        deadline = _at(p, "deadline", now) if p.get("deadline") else None
        tier = 1 if deadline and p.get("hard_deadline") else int(p.get("tier", 2 if not deadline else 2))
        est = max(5, int(p.get("estimate_min", 30)))
        start = _at(p, "start_at", now) if p.get("start_at") else None  # a time you set on the phone's Add task
        fixed = bool(p.get("fixed")) and start is not None
        t = Task(title=str(p["title"])[:200], tier=tier, importance=max(1, min(5, int(p.get("importance", 3)))), estimate_min=est,
                 remaining_min=est, deadline=deadline, notes=p.get("notes", ""), min_block_min=min(25, est),
                 max_block_min=max(est, 25) if start else 90, not_before=start, fixed=fixed,
                 area=p.get("area") or "other", remind_min=p.get("remind_min") if p.get("remind_min") is not None else (10 if fixed else None),
                 alarm=bool(p.get("alarm")), why=str(p.get("why") or "")[:300],
                 time_windows=None if start else (tw.parse(p["time_windows"]) if p.get("time_windows") else None))
        s.add(t)
        s.flush()
        return {"task_id": t.id}
    if op == "checkin" and p.get("kind") == "accept_day":  # "I'm in" on the morning plan
        from tempus.services.taskchat import log

        log(s, "planned", "You accepted today's plan" + (f": {p['summary']}" if p.get("summary") else ""))
        return {"accepted": True}
    if op == "plan.submit":
        st = Strategy(title=p.get("title") or "Plan from phone", raw_input=str(p["text"]), source="mobile",
                      thread_id=f"mobile-{op_id}")
        s.add(st)
        s.flush()
        return {"strategy_id": st.id, "status": st.status}
    if op == "block.skip":  # "Not ready" (alarm / reminder) or the answer to "why didn't it happen?", with the reason
        from tempus.services import whys

        return whys.record_reason(s, block_id=int(p["block_id"]) if p.get("block_id") else None,
                                  task_id=int(p["task_id"]) if p.get("task_id") else None, reason=str(p.get("reason", "other")),
                                  note=str(p.get("note", ""))[:1000], source="mobile", at=_at(p, "at", now))
    if op == "block.extend":  # "+10 min" from the phone's notification
        from tempus.services.planner import PlanError, extend_active

        try:
            extend_active(s, int(p["block_id"]), int(p.get("minutes") or 10), reason="extended from phone")
        except PlanError as e:
            return {"ignored": str(e)}
        return {"block_id": int(p["block_id"]), "minutes": int(p.get("minutes") or 10)}
    if op == "task.update":  # from the phone's task screen: your own time, priority and reminder settings
        t = _task(s, p)
        if "not_before" in p:
            t.not_before = _at(p, "not_before", now) if p["not_before"] else None
        if "fixed" in p:
            t.fixed = bool(p["fixed"]) and t.not_before is not None
        if "importance" in p:
            t.importance = max(1, min(5, int(p["importance"])))
        if "remind_min" in p:
            t.remind_min = int(p["remind_min"]) if p["remind_min"] is not None else None
        if "alarm" in p:
            t.alarm = bool(p["alarm"])
        if isinstance(p.get("checklist"), list):  # steps ticked or annotated on the phone
            t.checklist = [{"id": str(c.get("id") or "")[:16], "title": str(c.get("title") or "")[:120], "done": bool(c.get("done")),
                            **({"notes": str(c["notes"])[:2000]} if c.get("notes") else {})}
                           for c in p["checklist"] if isinstance(c, dict) and c.get("title")]
        return {"task_id": t.id, "fixed": t.fixed, "not_before": t.not_before.isoformat() if t.not_before else None}
    if op == "goal.update":  # slot time / length / days / pause, set on the phone's goal screen
        from tempus.services import goalchat

        g = s.scalar(select(Goal).where(Goal.slug == p["goal_slug"]))
        if g is None:
            raise ValueError("goal not found")
        return {"goal": g.slug, "changed": goalchat.update(s, g, {k: p[k] for k in ("start", "minutes", "days", "status") if k in p})}
    if op in ("goal.comment", "goal.apply"):  # the goal's own conversation, from the phone
        from tempus.services import goalchat

        g = s.scalar(select(Goal).where(Goal.slug == p["goal_slug"]))
        if g is None:
            raise ValueError("goal not found")
        if op == "goal.comment":
            try:
                out = goalchat.reply(s, g, str(p["body"])[:4000], source="mobile")
            except llm.LlmUnavailable as e:
                raise Deferred(str(e)) from e
            return {"goal": g.slug, "reply": out["reply"], "proposed": bool(out["change_set"])}
        try:
            return goalchat.apply_changes(s, g, int(p["comment_id"]), p.get("rows"), bool(p.get("discard")))
        except ValueError as e:
            return {"ignored": str(e)}
    if op == "nudge.answer":  # Not now / That's wrong / Don't detect this / accepted, from the phone
        from tempus.services import detectors

        try:
            return detectors.as_dict(detectors.answer(s, int(p["nudge_id"]), str(p["action"])))
        except ValueError as e:
            return {"ignored": str(e)}
    if op == "task.option":  # you tapped one of the options the AI offered in a task's chat
        from tempus.services import taskchat

        t = _task(s, p)
        return {"task_id": t.id, "summary": taskchat.apply_option(s, t, int(p["comment_id"]), str(p["key"]), source="mobile")}
    if op == "money.add":  # an expense or income logged on the phone (owner: finance may use the relay)
        from decimal import Decimal

        from tempus.models import Transaction
        from tempus.services import moneycoach
        from tempus.services.taskchat import log as ai_log

        amount = Decimal(str(p["amount"]))
        if amount <= 0:
            raise ValueError("amount must be positive")
        cid = str(p.get("client_id") or op_id)[:64]
        if (t := s.scalar(select(Transaction).where(Transaction.source == "mobile", Transaction.note.like(f"%[{cid}]")))) is not None:
            return {"transaction_id": t.id, "duplicate": True}
        goal = s.scalar(select(Goal).where(Goal.slug == p["goal_slug"])) if p.get("goal_slug") else None
        t = Transaction(occurred_on=date.fromisoformat(str(p.get("occurred_on") or now.date().isoformat())[:10]), amount=amount,
                        direction="income" if p.get("direction") == "income" else "expense",
                        category=str(p.get("category") or "other").lower()[:40],
                        necessity=p.get("necessity") if p.get("necessity") in ("essential", "useful", "waste") else "useful",
                        note=(str(p.get("note") or "")[:200] + f" [{cid}]").strip(), goal_id=goal.id if goal else None, source="mobile")
        s.add(t)
        s.flush()
        note = moneycoach.after_expense(s, t)
        if note:
            ai_log(s, "advised", note)
        return {"transaction_id": t.id, "advice": note}
    if op == "task.research":  # "Research this task" on the phone
        from tempus.services import research

        return research.for_task(s, _task(s, p))
    if op == "playbook.today":  # your answer to today's experiment, from the phone or its notification
        from tempus.services import playbook

        return playbook.answer_today(s, str(p["answer"]))
    if op == "playbook.set":  # approve / switch off / decline a technique from the phone
        from tempus.services import playbook

        return {"key": playbook.set_status(s, str(p["key"]), str(p["status"])).key}
    if op == "money.delete":
        from tempus.models import Transaction

        t = s.get(Transaction, int(str(p["id"]).removeprefix("tx-")))
        if t is not None:
            s.delete(t)
        return {"deleted": bool(t)}
    if op.startswith("assistant."):  # the same assistant as the PC chat (services/agent.py)
        return _assistant(s, op, p)
    if op == "chat.message":  # (legacy phone app) planning chat: the PC's model answers (one question at a time)
        from tempus.services import chat

        before = s.scalar(select(func.max(ChatMessage.id))) or 0
        replies = chat.handle(s, str(p["text"])[:4000], _strategy_runner(s))
        if any(m.content.startswith("The local model isn't running") for m in replies):
            s.rollback()
            raise Deferred("local model unavailable")
        return {"replies": [m.id for m in replies if m.id > before]}
    if op == "chat.proposal":
        from tempus.services import chat

        m = s.get(ChatMessage, int(p["message_id"]))
        if m is None or not m.card or m.card.get("kind") != "proposal":
            raise ValueError("proposal not found")
        try:
            edited = p.get("proposal") if isinstance(p.get("proposal"), dict) else None  # your edits on the phone's draft card
            out = chat.apply_proposal(s, {**m.card["proposal"], **(edited or {})}, bool(p.get("accept", True)),
                                      _strategy_runner(s))
        except llm.LlmUnavailable as e:
            raise Deferred(str(e)) from e
        m.card = {**m.card, "answered": True}
        return {"message": out.content}
    if op in ("strategy.answer", "strategy.confirm"):
        from langgraph.types import Command

        from tempus.main import app  # the compiled LangGraph lives on the app

        st = s.get(Strategy, int(p["strategy_id"]))
        if st is None:
            raise ValueError("strategy not found")
        flow = app.state.strategy_graph
        cfg = {"configurable": {"thread_id": st.thread_id, "session": s}}
        try:
            if st.status == "pending_strategy":
                flow.invoke({"strategy_id": st.id, "raw_input": st.raw_input}, cfg)
            if op == "strategy.answer" and st.status == "negotiating":
                flow.invoke(Command(resume=p.get("answers", {})), cfg)
            elif op == "strategy.confirm" and st.status == "awaiting_confirmation":
                flow.invoke(Command(resume={k: v for k, v in p.items() if k in ("option", "reject", "answers")}), cfg)
        except llm.LlmUnavailable as e:
            raise Deferred(str(e)) from e
        return {"strategy_id": st.id, "status": st.status}
    if op == "block.start":  # phone started a block while the PC was on (or the start is still current)
        b = s.get(Block, int(p["block_id"]))
        at = _at(p, "at", now)
        if b is None or b.status != "planned" or b.end_at <= now:
            return {"ignored": "block is not startable any more"}
        if s.scalar(select(Block).where(Block.status == "active")) is not None:
            return {"ignored": "another block is active"}
        length = b.end_at - b.start_at
        b.status, b.start_at, b.end_at = "active", at, at + length
        if b.task_id:
            s.get(Task, b.task_id).status = "in_progress"
        return {"block_id": b.id, "status": "active"}
    if op == "freetime.accept":  # a free-time suggestion accepted on the phone
        from tempus.services.freetime import accept

        if p.get("nudge_id") and (n := s.get(Nudge, int(p["nudge_id"]))) is not None:
            n.status = "accepted"
        return accept(s, _at(p, "start_at", now), p)
    if op == "reward.event":  # spends (earns are derived from completed blocks on the PC)
        if p.get("kind") not in ("earn", "spend") or int(p.get("minutes", 0)) <= 0:
            raise ValueError("bad reward event")
        rid = str(p.get("id") or f"{p['kind']}-{op_id}")
        if s.get(RewardEvent, rid) is None:
            s.add(RewardEvent(id=rid, kind=p["kind"], minutes=int(p["minutes"]), reason=p.get("reason", ""),
                              task_id=p.get("task_id"), block_id=p.get("block_id"), source="phone",
                              created_at=_at(p, "at", now)))
        return {"id": rid}
    if op == "checkin" and p.get("kind") == "review":  # end-of-day review from the phone
        from tempus.services import daystyle

        out = daystyle.review(s, date.fromisoformat(p.get("day") or now.date().isoformat()), int(p.get("rating") or 3),
                              p.get("helpful"), list(p.get("tags") or []), str(p.get("note") or ""), p.get("energy"),
                              source="mobile")
        from tempus.services.planner import replan

        replan(s, trigger="relay", reason="day review from phone")
        return out
    if op == "checkin" and p.get("kind") == "repeat":  # "same again tomorrow" from the phone
        from tempus.services import daystyle

        return {"created": daystyle.repeat(s, list(p.get("items") or []))}
    if op == "checkin":
        s.add(Checkin(day=date.fromisoformat(p.get("day") or now.date().isoformat()), kind="checkin",
                      energy=p.get("energy"), rating=p.get("rating"), note=p.get("note", ""), source="mobile"))
        return {"ok": True}
    if op == "journal.append":
        from tempus.services.journal import append_journal

        path = append_journal(s, p["goal_slug"], date.fromisoformat(p.get("date") or now.date().isoformat()),
                              p.get("did_today", ""), p.get("next_ideas", ""))
        return {"path": path}
    raise ValueError(f"unknown op {op}")


# ------------------------------------------------------------------ mirror
def _assistant(s: Session, op: str, p: dict) -> dict:
    """Phone ops for the assistant. A new chat arrives with a client_key (and its focus); the PC opens
    the session once and reuses it for every later op with that key."""
    from tempus.models import ChatSession
    from tempus.services import agent

    mode = "ask" if p.get("mode") == "ask" else "auto"
    cs = s.get(ChatSession, int(p["session_id"])) if p.get("session_id") else None
    if cs is None and p.get("client_key"):
        cs = s.scalar(select(ChatSession).where(ChatSession.client_key == str(p["client_key"])))
    if cs is None and op == "assistant.message":
        kind = p.get("focus_kind") if p.get("focus_kind") in ("general", "task", "goal", "plan", "day", "new_task") else "general"
        cs = agent.open_session(s, kind, int(p["focus_id"]) if p.get("focus_id") else None)
        if p.get("client_key") and cs.client_key is None:
            cs.client_key = str(p["client_key"])[:64]
    if cs is None:
        if op == "assistant.delete":  # already gone (deleted on the PC too)
            return {"deleted": None}
        raise ValueError("chat not found")
    if op == "assistant.delete":  # a chat you don't need any more (feedback, a side question)
        sid = cs.id
        s.delete(cs)
        s.flush()
        return {"deleted": sid}
    try:
        if op == "assistant.message":
            out = agent.turn(s, cs, str(p["text"])[:4000], mode)
        elif op == "assistant.apply":
            actions = (cs.draft or {}).get("actions") or []
            if not actions:
                return {"session_id": cs.id, "ignored": "nothing pending"}
            for m in s.scalars(select(ChatMessage).where(ChatMessage.session_id == cs.id)):
                if m.card and m.card.get("kind") == "changes" and m.card.get("status") == "pending":
                    m.card = {**m.card, "status": "superseded"}
            out = [agent.apply(s, cs, actions)]
        elif op == "assistant.discard":
            cs.draft = None
            out = [agent._say(s, cs, "Okay, nothing changed.")]
        elif op == "assistant.pending.remove":
            actions = [a for a in (cs.draft or {}).get("actions") or [] if a.get("id") != p.get("action_id")]
            cs.draft = {"actions": actions} if actions else None
            out = [agent._say(s, cs, "Updated the pending changes." if actions else "Nothing pending now.",
                              {"kind": "changes", "status": "pending", "lines": agent.preview(s, actions), "actions": actions} if actions else None)]
        elif op == "assistant.undo":
            out = [agent.undo(s, cs, s.get(ChatMessage, int(p["message_id"])))]
        elif op == "assistant.choose":
            out = agent.choose(s, cs, s.get(ChatMessage, int(p["message_id"])), str(p.get("kind") or "new"),
                               int(p["id"]) if p.get("id") else None, mode)
        else:
            raise ValueError(f"unknown assistant op {op}")
    except llm.LlmUnavailable as e:
        s.rollback()
        raise Deferred(str(e)) from e
    if any(m.content.startswith("The local model isn't running") for m in out):
        s.rollback()
        raise Deferred("local model unavailable")
    return {"session_id": cs.id, "replies": [m.id for m in out]}


def _money_mirror(s: Session, now: datetime) -> list[dict]:
    """The last 60 days of transactions (the note without its phone de-duplication tag)."""
    import re

    from tempus.models import Transaction

    slugs = {g.id: g.slug for g in s.scalars(select(Goal))}
    return [{"id": f"tx-{t.id}", "occurred_on": t.occurred_on.isoformat(), "amount": float(t.amount), "direction": t.direction,
             "category": t.category, "necessity": t.necessity, "note": re.sub(r"\s*\[[^\]]+\]$", "", t.note),
             "goal_slug": slugs.get(t.goal_id), "updated_at": now.isoformat()}
            for t in s.scalars(select(Transaction).where(Transaction.occurred_on >= now.date() - timedelta(days=60))
                               .order_by(Transaction.occurred_on.desc(), Transaction.id.desc()))]


def money_state(s: Session, now: datetime) -> dict:
    """This month at a glance, insights, and savings goals (for the phone's Money section)."""
    from tempus.models import Transaction
    from tempus.services import finance, moneycoach

    month = finance.summary(s, f"{now:%Y-%m}")
    month.pop("transactions", None)
    goals = [{"slug": g.slug, "title": g.title, "target": float(g.target_amount or 0), "saved": round(finance.progress(s, g), 2),
              "target_date": g.target_date.isoformat() if g.target_date else None}
             for g in s.scalars(select(Goal).where(Goal.kind == "finance", Goal.status == "active"))]
    cats = sorted(set(s.scalars(select(Transaction.category).distinct())) | {"food", "shopping", "transport", "bills", "fun", "health"})
    return {"month": month, "insights": moneycoach.insights(s, now.date()), "goals": goals, "categories": cats,
            "currency": moneycoach.CUR}


def _chat_card(card: dict | None) -> dict | None:
    return {k: v for k, v in card.items() if k != "undo"} if card else None


def _sessions_for_phone(s: Session) -> list:
    from tempus.models import ChatSession

    return list(s.scalars(select(ChatSession).where(ChatSession.status == "open").order_by(ChatSession.updated_at.desc()).limit(15)))


def _session_mirror(s: Session) -> list[dict]:
    from tempus.services import agent

    return [{"id": cs.id, "client_key": cs.client_key, "title": cs.title, "focus_kind": cs.focus_kind, "focus_id": cs.focus_id,
             "focus_label": agent.focus_label(s, cs), "focus_slug": agent.focus_slug(s, cs), "pending": len((cs.draft or {}).get("actions") or []), "status": cs.status,
             "updated_at": cs.updated_at.isoformat()} for cs in _sessions_for_phone(s)]


def _chat_mirror(s: Session) -> list[dict]:
    """The last 30 messages of the 15 most recent chats (plus the old single-thread chat's last 20)."""
    rows = []
    for cs in _sessions_for_phone(s):
        msgs = list(s.scalars(select(ChatMessage).where(ChatMessage.session_id == cs.id).order_by(ChatMessage.id.desc()).limit(30)))[::-1]
        rows += [{"id": f"chat-{m.id}", "session_id": cs.id, "client_key": cs.client_key, "role": m.role, "content": m.content,
                  "card": _chat_card(m.card), "created_at": m.created_at.isoformat()} for m in msgs]
    legacy = list(s.scalars(select(ChatMessage).where(ChatMessage.session_id.is_(None)).order_by(ChatMessage.id.desc()).limit(20)))[::-1]
    rows += [{"id": f"chat-{m.id}", "session_id": None, "client_key": None, "role": m.role, "content": m.content,
              "card": _chat_card(m.card), "created_at": m.created_at.isoformat()} for m in legacy]
    return rows


def mirror_rows(s: Session, now: datetime) -> dict[str, list[dict]]:
    goals = {g.id: g for g in s.scalars(select(Goal))}
    tasks = list(s.scalars(select(Task).where(
        (Task.status.in_(OPEN)) | (Task.updated_at >= now - timedelta(days=7)))))
    task_by_id = {t.id: t for t in tasks}
    anchors = {a.id: a for a in s.scalars(select(Anchor))}
    blocks = s.scalars(select(Block).where(
        Block.start_at >= now - timedelta(days=1), Block.start_at < now + timedelta(days=8),
        Block.status != "superseded").order_by(Block.start_at))
    block_rows = []
    for b in blocks:
        if b.task_id:
            t = task_by_id.get(b.task_id) or s.get(Task, b.task_id)
            title, kind, tier, goal_id, area = t.title, "task", t.tier, t.goal_id, t.area
        else:
            a = anchors[b.anchor_id]
            title, kind, tier, goal_id = a.title, "goal" if a.kind == "goal" else "routine", None, a.goal_id
            area = goals[goal_id].area if goal_id in goals else "other"
        block_rows.append({"id": b.id, "task_id": b.task_id, "title": title, "kind": kind, "tier": tier,
                           "start_at": b.start_at.isoformat(), "end_at": b.end_at.isoformat(), "status": b.status,
                           "why": b.why, "goal_slug": goals[goal_id].slug if goal_id in goals else None, "area": area,
                           "updated_at": now.isoformat()})
    goal_rows = []
    for g in goals.values():
        o = goal_odds(s, g, now)
        from tempus.services import goalchat

        goal_rows.append({"slug": g.slug, "title": g.title, "why": g.why, "kind": g.kind, "area": g.area,
                          "status": g.status, "slot": goalchat._slot_dict(goalchat.slot(s, g)),
                          "p_hit_target": o["p_hit_target"], "ci_lo": o["ci90"][0], "ci_hi": o["ci90"][1],
                          "n": o["n"], "updated_at": now.isoformat()})
    strategies = s.scalars(select(Strategy).where(
        Strategy.status.in_(("pending_strategy", "negotiating", "awaiting_confirmation"))))
    comments = s.scalars(select(TaskComment).where(TaskComment.created_at >= now - timedelta(days=14)))
    return {
        "tempus_tasks": [{
            "id": t.id, "title": t.title, "tier": t.tier, "status": t.status, "importance": t.importance,
            "estimate_min": t.estimate_min, "remaining_min": t.remaining_min, "cognitive_demand": t.cognitive_demand,
            "deadline": t.deadline.isoformat() if t.deadline else None,
            "goal_slug": goals[t.goal_id].slug if t.goal_id in goals else None, "why": t.why, "notes": t.notes,
            "checklist": t.checklist or [], "time_windows_text": tw.format(t.time_windows), "practice": t.practice,
            "context": {k: str(v) for k, v in (t.context or {}).items() if not k.startswith("_")},
            "ai": (t.context or {}).get("_ai"), "area": t.area, "fixed": t.fixed, "remind_min": t.remind_min, "alarm": t.alarm,
            "not_before": t.not_before.isoformat() if t.not_before else None,
            "updated_at": now.isoformat(),
        } for t in tasks],
        "tempus_blocks": block_rows,
        "tempus_goals": goal_rows,
        "tempus_pending_strategies": [{"id": st.id, "title": st.title, "status": st.status, "questions": st.questions,
                                       "options": st.options, "updated_at": now.isoformat()} for st in strategies],
        "tempus_comments": [{"id": f"pc-{c.id}", "task_id": c.task_id, "body": c.body, "source": c.source,
                             "intent": c.intent, "options": c.options, "change_set": c.change_set,
                             "created_at": c.created_at.isoformat()}
                            for c in comments],
        "tempus_goal_comments": [{"id": f"g-{c.id}", "goal_slug": goals[c.goal_id].slug, "body": c.body, "source": c.source,
                                  "change_set": c.change_set, "created_at": c.created_at.isoformat()}
                                 for c in s.scalars(select(GoalComment).where(GoalComment.created_at >= now - timedelta(days=30)))
                                 if c.goal_id in goals],
        "tempus_chat": _chat_mirror(s),
        "tempus_money": _money_mirror(s, now),
        "tempus_chat_sessions": _session_mirror(s),
        "tempus_free_time": [{"id": g["start_at"], **g, "updated_at": now.isoformat()} for g in free_time(s)],
        "tempus_reward_ledger": rewards.ledger(s),
        "tempus_ai_activity": [{"id": f"ai-{a.id}", "kind": a.kind, "summary": a.summary, "task_id": a.task_id,
                                "created_at": a.created_at.isoformat()}
                               for a in s.scalars(select(AiActivity).where(AiActivity.created_at >= now - timedelta(days=7)))],
    }


KEYS = {"tempus_tasks": "id", "tempus_blocks": "id", "tempus_goals": "slug", "tempus_pending_strategies": "id",
        "tempus_comments": "id", "tempus_free_time": "id", "tempus_reward_ledger": "id", "tempus_ai_activity": "id",
        "tempus_chat": "id", "tempus_goal_comments": "id", "tempus_chat_sessions": "id", "tempus_money": "id"}
HISTORY = {"tempus_comments", "tempus_reward_ledger", "tempus_ai_activity", "tempus_goal_comments"}  # append-only on the phone side


HISTORY_DAYS = 7  # finished phone actions are kept this long (Supabase outbox, relay_ops), then deleted on sync


def prune_history(s: Session, rest: Rest, now: datetime) -> None:
    """Sync history older than a week goes, so the queue and the logs stay small. Pending actions always stay.
    relay_ops (which stop a phone action from applying twice) are kept a day longer than the Supabase rows."""
    cutoff = now - timedelta(days=HISTORY_DAYS)
    try:
        rest.http.delete("/tempus_mobile_outbox", params={"status": "neq.pending", "created_at": f"lt.{cutoff.isoformat()}"})
    except Exception as e:  # noqa: BLE001  housekeeping never blocks a sync
        log.warning("pruning the Supabase outbox failed: %s", e)
    s.execute(delete(RelayOp).where(RelayOp.processed_at < cutoff - timedelta(days=1)))


def push(s: Session, rest: Rest, now: datetime, pc_state: str) -> dict:
    """Mirror everything to Supabase. Each table on its own: one failing (e.g. migrations not pushed yet)
    never stops the others, and what's behind is reported (rest.warnings, sync_state "pc".schema_behind)."""
    rows = mirror_rows(s, now)
    for table, data in rows.items():
        try:
            rest.upsert(table, data, KEYS[table])
            if table not in HISTORY:  # history tables only grow; everything else mirrors current state
                rest.delete_except(table, KEYS[table], [r[KEYS[table]] for r in data])
        except SchemaBehind as e:
            rest.warnings.append(str(e))
        except RelayError as e:
            rest.warnings.append(f"{table}: {str(e)[:200]}")
            log.warning("relay push %s failed: %s", table, e)
    from tempus.services import appearance, daystyle, detectors, experiments, playbook
    from tempus.services import insights as ins

    from tempus.services import realtime

    rest.upsert("tempus_sync_state", [{"key": "pc", "value": {
        "state": pc_state, "last_push": now.isoformat(), "tz": settings().tz,
        "listening": realtime.mode() if pc_state == "online" else "off",
        # Supabase is behind this PC (tables/columns missing): the phone says "run tempus supabase push"
        "schema_behind": rest.warnings[:5]}, "updated_at": now.isoformat()},
        {"key": "day", "value": {**(daystyle.day_plan(s) or {}), "experiment": experiments.today(s)}, "updated_at": now.isoformat()},
        # {} when there's nothing (a fresh start has no nudge): the column is NOT NULL, and the phone reads {} as "none"
        {"key": "nudge", "value": detectors.as_dict(detectors.current(s)) or {}, "updated_at": now.isoformat()},
        # the phone's Stats screen: today's numbers, the last 7 days, and Tempus's read of how it's going
        {"key": "stats", "value": {**ins.build(s), "days": ins.days(s, 7)}, "updated_at": now.isoformat()},
        # the phone's Money section: this month, insights (services/moneycoach.py) and savings goals
        {"key": "money", "value": money_state(s, now), "updated_at": now.isoformat()},
        {"key": "playbook", "value": playbook.overview(s), "updated_at": now.isoformat()},
        # accent colour and sky location chosen on the PC (services/appearance.py)
        {"key": "appearance", "value": appearance.mirror(s), "updated_at": now.isoformat()}], "key")
    return {t: len(d) for t, d in rows.items()}


def sync(s: Session, *, pc_state: str = "online", rest: Rest | None = None) -> dict:
    if not enabled():
        return {"enabled": False, "hint": "set SUPABASE_URL and SUPABASE_SERVICE_KEY (tempus supabase setup)"}
    rest = rest or Rest()
    now = now_local()
    applied, rejected, deferred = [], [], []
    pending = rest.select("tempus_mobile_outbox", status="eq.pending", order="created_at.asc", limit="200")
    for item in pending:
        op_id, op = str(item["id"]), item["op"]
        done = s.get(RelayOp, op_id)
        if done is None:  # never applied: apply now (inside a savepoint so one bad op can't poison the rest)
            try:
                with s.begin_nested():
                    result = apply_op(s, op, item.get("payload") or {}, now, op_id)
                done = RelayOp(outbox_id=op_id, op=op, status="applied", result=result)
            except Deferred as e:
                deferred.append({"id": op_id, "op": op, "why": str(e)[:200]})
                continue
            except (ValueError, KeyError, TypeError) as e:
                done = RelayOp(outbox_id=op_id, op=op, status="rejected", result={"error": str(e)[:300]})
            except Exception as e:  # noqa: BLE001  anything else (a DB rule, a bug) rejects this one op, never the sync
                log.exception("relay op %s (%s) failed", op_id, op)
                done = RelayOp(outbox_id=op_id, op=op, status="rejected",
                               result={"error": f"{type(e).__name__}: {str(e).splitlines()[0][:280]}"})
            s.add(done)
            s.flush()
        (applied if done.status == "applied" else rejected).append({"id": op_id, "op": op, "result": done.result})
    s.commit()  # local state is safe before we acknowledge anything remotely
    for item in applied + rejected:
        row = s.get(RelayOp, item["id"])
        rest.update("tempus_mobile_outbox", {"id": f"eq.{item['id']}"},
                    {"status": row.status, "result": row.result, "processed_at": row.processed_at.isoformat()})
    plan = None
    if applied:
        plan = replan(s, trigger="relay", reason=f"{len(applied)} phone op(s)").summary()
        graph.project(s, now, scope="live")
        s.commit()
    from tempus.services import autosteps

    if autosteps.fill_missing(s, limit=2):  # tasks added on the phone get their steps too
        s.commit()
    prune_history(s, rest, now)
    counts = push(s, rest, now, pc_state)
    return {"enabled": True, "applied": applied, "rejected": rejected, "deferred": deferred, "warnings": rest.warnings,
            "plan": plan, "pushed": counts}


def _auth(rest: Rest) -> httpx.Client:
    """Supabase Auth admin API, with the service key this PC already holds (never leaves the PC)."""
    return httpx.Client(base_url=f"{settings().supabase_url.rstrip('/')}/auth/v1", headers=rest.http.headers, timeout=30)


def _users(auth: httpx.Client) -> list[dict]:
    out, page = [], 1
    while True:
        r = auth.get("/admin/users", params={"page": page, "per_page": 200})
        if r.status_code >= 400:
            raise RelayError(f"Supabase Auth: {r.status_code} {r.text[:200]}")
        users = r.json().get("users", [])
        if not users:
            return out
        out += users
        page += 1


def make_owner(email: str) -> str:
    """Allow one signed-in Supabase user (your phone login) to read the mirror and use the outbox."""
    rest = Rest()
    user_id = next((u["id"] for u in _users(_auth(rest)) if (u.get("email") or "").lower() == email.lower()), None)
    if user_id is None:
        raise RelayError(f"no Supabase auth user with email {email}; create it with: tempus phone password {email}")
    rest.upsert("tempus_owner", [{"user_id": user_id}], "user_id")
    return user_id


def phone_logins() -> list[str]:
    """The email(s) of the phone login(s) allowed to use the relay (tempus phone who)."""
    rest = Rest()
    owners = {o["user_id"] for o in rest.select("tempus_owner", select="user_id")}
    return [u.get("email") or u["id"] for u in _users(_auth(rest)) if u["id"] in owners]


def set_phone_password(password: str, email: str | None = None) -> str:
    """Recovery from the PC (tempus phone password): give the phone login a new password. With no email, the
    one phone login is used; an email that has no login yet is created (confirmed) and allowed as owner.
    Nothing is emailed: the service key on this PC is the proof it's you."""
    if len(password) < 8:
        raise RelayError("use at least 8 characters")
    rest = Rest()
    auth = _auth(rest)
    users = _users(auth)
    owners = {o["user_id"] for o in rest.select("tempus_owner", select="user_id")}
    if email is None:
        mine = [u for u in users if u["id"] in owners]
        if len(mine) != 1:
            raise RelayError("say which login: tempus phone password EMAIL" if mine else
                             "no phone login yet: tempus phone password YOUR_EMAIL creates one")
        user = mine[0]
    else:
        user = next((u for u in users if (u.get("email") or "").lower() == email.lower()), None)
    if user is None:  # first time (or after deleting it in the dashboard): create it, confirmed
        r = auth.post("/admin/users", json={"email": email, "password": password, "email_confirm": True})
        if r.status_code >= 400:
            raise RelayError(f"could not create the login: {r.status_code} {r.text[:200]}")
        user = r.json()
    else:
        r = auth.put(f"/admin/users/{user['id']}", json={"password": password, "email_confirm": True, "ban_duration": "none"})
        if r.status_code >= 400:
            raise RelayError(f"could not set the password: {r.status_code} {r.text[:200]}")
    rest.upsert("tempus_owner", [{"user_id": user["id"]}], "user_id")
    return user.get("email") or user["id"]


if __name__ == "__main__":  # python -m tempus.relay sync|owner EMAIL
    from tempus.db import SessionLocal

    try:
        if sys.argv[1:2] == ["owner"]:
            print(f"owner set: {make_owner(sys.argv[2])}")
        elif sys.argv[1:2] == ["who"]:
            print("\n".join(phone_logins()) or "no phone login yet: tempus phone password YOUR_EMAIL")
        elif sys.argv[1:2] == ["password"]:  # the new password comes on stdin, never on the command line
            who = set_phone_password(sys.stdin.readline().rstrip("\n"), sys.argv[2] if len(sys.argv) > 2 else None)
            print(f"New password set for {who}. Sign in on the phone with it.")
        else:
            with SessionLocal() as session:
                out = sync(session, pc_state=sys.argv[2] if len(sys.argv) > 2 else "online")
                print({k: (len(v) if isinstance(v, list) else v) for k, v in out.items() if k != "plan"})
    except RelayError as e:
        sys.exit(f"relay: {e}")
