"""Draft -> Confirm -> Lock negotiation, as a LangGraph state machine.

extract --> ask (interrupt: clarifying questions) --> propose --> confirm (interrupt: options)
                         ^                                            |
                         +---------------- revise <-------------------+--> lock | reject

Checkpoints live in Postgres (schema `langgraph`), so a negotiation survives
`tempus down` and can be resumed days later. Options are priced with a dry-run
of the real solver, so trade-offs are numbers, not LLM opinions.
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus import windows as tw
from tempus.config import settings
from tempus.models import Goal, Strategy, Task, TaskDependency
from tempus.scheduler.model import TaskSpec
from tempus.services.planner import now_local, replan

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "why": {"type": "string"},
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "estimate_min": {"type": "integer"},
                    "cognitive_demand": {"type": "string", "enum": ["fresh_mind", "free_time"]},
                    "depends_on": {"type": "array", "items": {"type": "integer"}},
                    "why": {"type": "string"},
                },
                "required": ["title", "estimate_min", "cognitive_demand", "depends_on", "why"],
            },
        },
        "questions": {"type": "array", "items": {"type": "string"}},
        "time_windows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    # Day NAMES: with 0-6 indices qwen3.5 was off by one (read 0 as Sunday).
                    "days": {"type": "array", "items": {"type": "string",
                                                        "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}},
                    "start": {"type": "string"},
                    "end": {"type": "string"},
                },
                "required": ["days", "start", "end"],
            },
        },
    },
    "required": ["title", "summary", "why", "tasks", "questions", "time_windows"],
}

EXTRACT_SYSTEM = """You turn a pasted plan or goal into concrete, schedulable tasks.
Rules:
- 1 to 12 tasks, each a single sitting or a clearly splittable piece of work.
- estimate_min is realistic focused minutes (10-480). Do not pad, do not compress.
- cognitive_demand: fresh_mind for deep/novel/hard thinking, free_time for routine work.
- depends_on: zero-based indexes of EARLIER tasks in your list that must finish first.
- why: one short line tying the task to the person's long-term outcome.
- questions: at most 3 clarifying questions you genuinely need answered; none if the plan is clear.
- time_windows: ONLY when the text says when the work can happen. days use mon..sun, start/end are
  24h "HH:MM". "evenings" = 18:00-22:00, "mornings" = 07:00-12:00, "afternoons" = 12:00-17:00,
  "weekdays"/"workdays" = mon-fri, "weekends" = sat, sun. A limit like "tired after 9pm" moves the
  end to 21:00. Explicit times always win over these defaults. "next week" says WHEN the plan
  happens, not which days. Empty list if availability is not stated. Examples:
  "evenings on weekdays, tired after 9pm" -> [{"days":["mon","tue","wed","thu","fri"],"start":"18:00","end":"21:00"}]
  "sunday mornings" -> [{"days":["sun"],"start":"07:00","end":"12:00"}]
Never invent deadlines or availability. Reply with JSON only."""

STANDARD_QUESTIONS = [
    {"key": "deadline", "question": "Hard deadline for the whole plan? (YYYY-MM-DD, blank = none)", "type": "date"},
    {"key": "start", "question": "Earliest start? (YYYY-MM-DD, blank = as soon as possible)", "type": "date"},
    {"key": "cognitive_demand", "question": "Fresh Mind work, Free Time work, or mixed per task?",
     "choices": ["mixed", "fresh_mind", "free_time"]},
    {"key": "mode", "question": "Lenient (smaller blocks, steady pace) or Deep Focus (long sprints)?",
     "choices": ["lenient", "deep_focus"]},
]


class StrategyState(TypedDict, total=False):
    strategy_id: int
    raw_input: str
    draft: dict
    answers: dict
    options: list[dict]
    decision: dict
    result: dict


def _session(config: RunnableConfig) -> Session:
    return config["configurable"]["session"]


def _strategy(config: RunnableConfig, state: StrategyState) -> Strategy:
    return _session(config).get(Strategy, state["strategy_id"])


def _sanitize(draft: dict) -> dict:
    tasks = []
    for i, t in enumerate(draft.get("tasks", [])[:12]):
        tasks.append({
            "title": str(t.get("title", f"Step {i + 1}")).strip()[:200] or f"Step {i + 1}",
            "estimate_min": min(480, max(10, int(t.get("estimate_min", 30)))),
            "cognitive_demand": t.get("cognitive_demand") if t.get("cognitive_demand") in ("fresh_mind", "free_time") else "free_time",
            "depends_on": sorted({int(d) for d in t.get("depends_on", []) if 0 <= int(d) < i}),
            "why": str(t.get("why", "")).strip()[:300],
        })
    return {**draft, "tasks": tasks, "questions": [str(q) for q in draft.get("questions", [])[:3]],
            "time_windows": tw.validate(draft.get("time_windows"))}


# ------------------------------------------------------------------ nodes
def extract(state: StrategyState, config: RunnableConfig) -> dict:
    s = _session(config)
    goals = s.scalars(select(Goal).where(Goal.status == "active")).all()
    context = "\n".join(f"- {g.slug}: {g.title} ({g.why})" for g in goals) or "- none recorded yet"
    from tempus.services.profile import context as profile_context

    about = profile_context(s)
    user = (f"Today is {now_local():%A %Y-%m-%d}.\n{about + chr(10) if about else ''}Long-term goals:\n{context}"
            f"\n\nPlan to break down:\n{state['raw_input']}")
    draft = _sanitize(llm.complete_json("strategy_extract", EXTRACT_SYSTEM, user, EXTRACT_SCHEMA))
    st = _strategy(config, state)
    st.title = draft.get("title") or st.title
    goal_q = {"key": "goal", "question": "Which long-term goal does this serve? (blank = none)",
              "choices": [""] + [g.slug for g in goals]}
    from tempus.services.profile import availability as profile_availability

    # The plan's own words win; otherwise default to your usual hours from the profile.
    default_windows = tw.format(draft["time_windows"]) if draft["time_windows"] else (profile_availability(s) or "any")
    windows_q = {"key": "time_windows", "type": "windows", "default": default_windows,
                 "question": "When can you work on this? (e.g. 'Mon-Fri 18:00-21:00; Sat 10-13', or 'any')"}
    st.questions = STANDARD_QUESTIONS[:2] + [windows_q] + STANDARD_QUESTIONS[2:] + [goal_q] + [
        {"key": f"q{i + 1}", "question": q} for i, q in enumerate(draft["questions"])
    ]
    st.status = "negotiating"
    s.flush()
    return {"draft": draft}


def ask(state: StrategyState, config: RunnableConfig) -> dict:
    st = _strategy(config, state)
    answers = interrupt({"kind": "questions", "strategy_id": st.id, "draft": state["draft"], "questions": st.questions})
    return {"answers": {**state.get("answers", {}), **(answers or {})}}


def _parse_day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _option_specs(state: StrategyState, s: Session, deep: bool) -> tuple[list[dict], bool]:
    """Turn draft + answers into concrete task rows for one option."""
    a, draft, zone = state["answers"], state["draft"], settings().zone
    deadline_day, start_day = _parse_day(a.get("deadline")), _parse_day(a.get("start"))
    deadline = datetime.combine(deadline_day, time(22, 0), zone) if deadline_day else None
    start = datetime.combine(start_day, time(0, 0), zone) if start_day else None
    goal = s.scalar(select(Goal).where(Goal.slug == a.get("goal"))) if a.get("goal") else None
    cog = a.get("cognitive_demand") or "mixed"
    try:  # the answer wins; an unparseable answer falls back to what the model read from the plan
        windows = tw.parse(a["time_windows"]) if "time_windows" in a else draft.get("time_windows")
    except tw.WindowError:
        windows = draft.get("time_windows")
    n = len(draft["tasks"])
    # Steady pace: spread task start days evenly up to the deadline (or 3 days).
    first = (start or now_local()).date()
    span = max(1, ((deadline_day or first + timedelta(days=3)) - first).days)
    rows = []
    for i, t in enumerate(draft["tasks"]):
        not_before = start
        if not deep and n > 1:
            not_before = datetime.combine(first + timedelta(days=math.floor(i * span / n)), time(0, 0), zone)
        rows.append({
            "title": t["title"],
            "estimate_min": t["estimate_min"],
            "cognitive_demand": t["cognitive_demand"] if cog == "mixed" else cog,
            "tier": 1 if (deep and deadline) else 2,
            "importance": 4 if deep else 3,
            "deadline": deadline.isoformat() if deadline else None,
            "not_before": not_before.isoformat() if not_before else None,
            "min_block_min": 45 if deep else 25,
            "max_block_min": 90 if deep else 45,
            "goal_id": goal.id if goal else None,
            "why": t["why"] or draft.get("why") or (goal.why if goal else ""),
            "depends_on": t["depends_on"],
            "time_windows": windows,
        })
    return rows, not deep  # lenient freezes goal anchors (zero disruption)


def _price(s: Session, rows: list[dict], freeze: bool) -> dict:
    now, zone = now_local(), settings().zone
    specs = tuple(
        TaskSpec(
            task_id=-(i + 1), tier=r["tier"], remaining_min=r["estimate_min"], importance=r["importance"],
            deadline=datetime.fromisoformat(r["deadline"]) if r["deadline"] else None,
            not_before=datetime.fromisoformat(r["not_before"]) if r["not_before"] else None,
            min_block_min=min(r["min_block_min"], r["estimate_min"]), max_block_min=r["max_block_min"],
            fresh_mind=r["cognitive_demand"] == "fresh_mind", depends_on=tuple(-(d + 1) for d in r["depends_on"]),
            windows=tw.materialize(r.get("time_windows"), now.date(), (now + timedelta(days=8)).date(), zone),
        )
        for i, r in enumerate(rows)
    )
    titles = {-(i + 1): r["title"] for i, r in enumerate(rows)}
    out = replan(s, trigger="strategy_lock", dry_run=True, extra_tasks=specs, extra_titles=titles,
                 freeze_goal_anchors=freeze)
    new_ends = [c.end for c in out.chunks if c.task_id is not None and c.task_id < 0]
    return {
        "finish_at": max(new_ends).isoformat() if new_ends else None,
        "days_used": len({c.start.date() for c in out.chunks if c.task_id is not None and c.task_id < 0}),
        "unscheduled_min": sum(b["unscheduled_min"] for b in out.bumped if b["task_id"] < 0),
        "late_tasks": [x["title"] for x in out.late if x["task_id"] < 0],
        "existing_moved": len([m for m in out.moved if m["task_id"] > 0]),
        "existing_shift_min": sum(abs(m["shift_min"]) for m in out.moved if m["task_id"] > 0),
        "existing_bumped_min": sum(b["unscheduled_min"] for b in out.bumped if b["task_id"] > 0),
        "anchor_shift_min": out.anchor_shift_min,
        "conflict": out.conflict,
        # How the option actually plays out: the solver's real blocks for the new tasks.
        "preview": [{"title": titles[c.task_id], "start_at": c.start.isoformat(), "end_at": c.end.isoformat()}
                    for c in sorted(out.chunks, key=lambda c: c.start) if c.task_id is not None and c.task_id < 0][:20],
    }


def _tradeoff(m: dict) -> str:
    parts = [f"only {m['windows']}" if m.get("windows") and m["windows"] != "any" else ""] + [f"finishes {m['finish_at'][:16].replace('T', ' ')}" if m["finish_at"] else "does not fit in the horizon"]
    parts = [p for p in parts if p]
    parts.append(f"over {m['days_used']} day(s)")
    if m["existing_moved"]:
        parts.append(f"shifts {m['existing_moved']} existing task(s) by {m['existing_shift_min']} min total")
    if m["existing_bumped_min"]:
        parts.append(f"bumps {m['existing_bumped_min']} min of existing work past the horizon")
    parts.append(f"moves goal anchors {m['anchor_shift_min']} min" if m["anchor_shift_min"] else "no anchor disruption")
    if m["late_tasks"] or m["unscheduled_min"]:
        parts.append(f"RISK: {len(m['late_tasks'])} late, {m['unscheduled_min']} min unscheduled")
    return "; ".join(parts)


def propose(state: StrategyState, config: RunnableConfig) -> dict:
    s = _session(config)
    options = []
    for key, deep, label in (("A", True, "Deep Focus sprint"), ("B", False, "Steady pace")):
        rows, freeze = _option_specs(state, s, deep)
        metrics = {**_price(s, rows, freeze), "windows": tw.format(rows[0]["time_windows"] if rows else None)}
        preview = metrics.pop("preview")
        options.append({"key": key, "label": label, "mode": "deep_focus" if deep else "lenient",
                        "tasks": rows, "freeze_goal_anchors": freeze, "metrics": metrics,
                        "tradeoff": _tradeoff(metrics), "preview": preview})
    wanted = state["answers"].get("mode")
    for o in options:
        o["recommended"] = o["mode"] == wanted
    st = _strategy(config, state)
    st.answers, st.options, st.mode, st.status = state["answers"], options, wanted, "awaiting_confirmation"
    s.flush()
    return {"options": options}


def confirm(state: StrategyState, config: RunnableConfig) -> dict:
    decision = interrupt({"kind": "options", "strategy_id": state["strategy_id"], "options": state["options"]})
    return {"decision": decision or {}}


def route_decision(state: StrategyState) -> str:
    d = state.get("decision", {})
    if d.get("reject"):
        return "reject"
    if d.get("answers"):
        return "revise"
    return "lock"


def revise(state: StrategyState, config: RunnableConfig) -> dict:
    return {"answers": {**state["answers"], **state["decision"]["answers"]}}


def lock(state: StrategyState, config: RunnableConfig) -> dict:
    s = _session(config)
    key = state["decision"].get("option", "A")
    option = next((o for o in state["options"] if o["key"] == key), state["options"][0])
    st = _strategy(config, state)
    created: list[Task] = []
    for r in option["tasks"]:
        t = Task(
            title=r["title"], tier=r["tier"], importance=r["importance"], estimate_min=r["estimate_min"],
            remaining_min=r["estimate_min"], min_block_min=min(r["min_block_min"], r["estimate_min"]),
            max_block_min=r["max_block_min"], cognitive_demand=r["cognitive_demand"],
            deadline=datetime.fromisoformat(r["deadline"]) if r["deadline"] else None,
            not_before=datetime.fromisoformat(r["not_before"]) if r["not_before"] else None,
            goal_id=r["goal_id"], strategy_id=st.id, why=r["why"], source="imported_plan",
            time_windows=r.get("time_windows"),
        )
        s.add(t)
        created.append(t)
    s.flush()
    for t, r in zip(created, option["tasks"]):
        for d in r["depends_on"]:
            s.add(TaskDependency(task_id=t.id, depends_on_id=created[d].id))
    st.status, st.chosen_option, st.locked_at = "locked", option["key"], now_local()
    s.flush()
    out = replan(s, trigger="strategy_lock", reason=f"strategy {st.id} option {option['key']}",
                 freeze_goal_anchors=option["freeze_goal_anchors"])
    return {"result": {"task_ids": [t.id for t in created], "plan": out.summary()}}


def reject(state: StrategyState, config: RunnableConfig) -> dict:
    _strategy(config, state).status = "rejected"
    _session(config).flush()
    return {"result": {"rejected": True}}


def build(checkpointer: Any):
    g = StateGraph(StrategyState)
    for name, fn in (("extract", extract), ("ask", ask), ("propose", propose), ("confirm", confirm),
                     ("revise", revise), ("lock", lock), ("reject", reject)):
        g.add_node(name, fn)
    g.add_edge(START, "extract")
    g.add_edge("extract", "ask")
    g.add_edge("ask", "propose")
    g.add_edge("propose", "confirm")
    g.add_conditional_edges("confirm", route_decision, {"lock": "lock", "reject": "reject", "revise": "revise"})
    g.add_edge("revise", "propose")
    g.add_edge("lock", END)
    g.add_edge("reject", END)
    return g.compile(checkpointer=checkpointer)
