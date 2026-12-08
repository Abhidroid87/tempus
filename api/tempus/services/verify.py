"""PC-model verification for manual and chat entries: nothing is saved until you press Lock.

The draft is written inside a SAVEPOINT, the real solver re-plans the horizon as a dry run,
and the savepoint is rolled back. You get the same impact the Lock would cause (what moves,
what gets bumped, what would be late, whether the running block is interrupted), the
proposed plan as "ghost" blocks for the timeline, hard checks, and an optional goal-alignment
read from the local model.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.models import Anchor, Goal, Task, TaskDependency
from tempus.schemas import TaskIn, TaskPatch
from tempus.services.planner import now_local, replan

ALIGN_SCHEMA = {
    "type": "object",
    "properties": {"goal": {"type": "string"}, "fit": {"type": "string", "enum": ["strong", "weak", "none"]},
                   "reason": {"type": "string"}},
    "required": ["goal", "fit", "reason"],
}
ALIGN_SYSTEM = """Match one task to the person's long-term goals. goal: the slug of the single best goal,
or "" if none fits. fit: strong, weak or none. reason: one short sentence. JSON only."""


def _check(level: str, code: str, message: str) -> dict:
    return {"level": level, "code": code, "message": message}


def _alignment(s: Session, title: str, why: str, goal_id: int | None) -> dict:
    goals = list(s.scalars(select(Goal).where(Goal.status == "active")))
    if goal_id or not goals:
        return {"checked": False}
    from tempus.services.profile import context as profile_context

    listing = "\n".join(f"- {g.slug}: {g.title} ({g.why})" for g in goals)
    about = profile_context(s)
    listing = f"{about}\n\n{listing}" if about else listing
    try:
        out = llm.complete_json("verify_alignment", ALIGN_SYSTEM, f"Goals:\n{listing}\n\nTask: {title}\nWhy: {why}",
                                ALIGN_SCHEMA)
    except llm.LlmUnavailable:
        return {"checked": False, "reason": "local model offline; solver checks still ran"}
    slug = out.get("goal") if out.get("goal") in {g.slug for g in goals} else ""
    return {"checked": True, "goal": slug, "fit": out.get("fit", "none") if slug else "none",
            "reason": out.get("reason", "")}


def verify_task(s: Session, *, draft: TaskIn | None = None, task_id: int | None = None,
                patch: TaskPatch | None = None, ai: bool = True) -> dict:
    now = now_local()
    checks: list[dict] = []
    nested = s.begin_nested()
    try:
        if draft is not None:
            goal = s.scalar(select(Goal).where(Goal.slug == draft.goal_slug)) if draft.goal_slug else None
            t = Task(title=draft.title, tier=draft.tier, importance=draft.importance, estimate_min=draft.estimate_min,
                     remaining_min=draft.estimate_min, deadline=draft.deadline, not_before=draft.not_before,
                     cognitive_demand=draft.cognitive_demand, min_block_min=min(draft.min_block_min, draft.estimate_min),
                     max_block_min=draft.max_block_min, goal_id=goal.id if goal else None, why=draft.why,
                     time_windows=draft.time_windows)
            s.add(t)
            s.flush()
            for dep in draft.depends_on:
                s.add(TaskDependency(task_id=t.id, depends_on_id=dep))
        else:
            t = s.get(Task, task_id)
            if t is None:
                raise ValueError("task not found")
            changes = patch.model_dump(exclude_unset=True) if patch else {}
            if "goal_slug" in changes:
                g = s.scalar(select(Goal).where(Goal.slug == changes.pop("goal_slug")))
                t.goal_id = g.id if g else None
            for k, v in changes.items():
                setattr(t, k, v)
        s.flush()
        title, why, goal_id, tier, deadline, rem = t.title, t.why, t.goal_id, t.tier, t.deadline, t.remaining_min
        has_windows = bool(t.time_windows)
        draft_id = t.id
        out = replan(s, trigger="manual", dry_run=True, new_task_id=t.id)
        anchors = {a.id: a.title for a in s.scalars(select(Anchor))}
        titles = dict(s.execute(select(Task.id, Task.title)).all())
        open_t1 = s.scalar(select(func.count()).select_from(Task).where(
            Task.tier == 1, Task.status.not_in(("done", "dropped"))))
    finally:
        nested.rollback()

    # ---- hard checks
    if deadline and deadline <= now:
        checks.append(_check("block", "deadline_past", "The deadline is already in the past."))
    elif deadline and deadline < now + timedelta(minutes=rem):
        checks.append(_check("block", "deadline_impossible",
                             f"Even starting now, {rem} min can't be done before the deadline."))
    if out.conflict:
        late = ", ".join(x["title"] for x in out.late) or "a Tier 1 task"
        checks.append(_check("block", "tier1_conflict", f"Tier 1 can't all fit: {late}. Extend a deadline, "
                                                        "drop work, or lower a tier."))
    mine = next((b for b in out.bumped if b["task_id"] == draft_id), None)
    if mine:
        checks.append(_check("block" if tier == 1 else "warn", "does_not_fit",
                             f"{mine['unscheduled_min']} min of this won't fit in the next 7 days"
                             + (" within its time windows." if has_windows else ".")))
    for b in out.bumped:
        if b["task_id"] != draft_id:
            checks.append(_check("warn", "bumps_other", f"Bumps {b['unscheduled_min']} min of “{b['title']}” out of the week."))
    for x in out.late:
        if x["task_id"] != draft_id and not out.conflict:
            checks.append(_check("warn", "makes_late", f"“{x['title']}” would finish after its deadline."))
    moved = [m for m in out.moved if m["task_id"] != draft_id]
    if moved:
        total = sum(abs(m["shift_min"]) for m in moved)
        checks.append(_check("info", "domino", f"Shifts {len(moved)} planned task(s) by {total} min in total."))
    if out.anchor_shift_min:
        checks.append(_check("info", "anchors", f"Slides goal anchors by {out.anchor_shift_min} min (within their flex)."))
    if out.preemption and out.preemption.get("preempted_block_id"):
        checks.append(_check("warn", "preempts", f"Interrupts what you're doing now: {out.preemption['reason']}."))
    if tier == 1 and (open_t1 or 0) > 5:
        checks.append(_check("info", "tier_inflation", f"{open_t1} open Tier 1 tasks: is each one really a hard deadline?"))

    alignment = _alignment(s, title, why, goal_id) if ai else {"checked": False}
    if not goal_id:
        hint = (f" Suggested: {alignment['goal']} ({alignment['reason']})" if alignment.get("goal") else "")
        checks.append(_check("warn", "no_goal", "Not linked to a long-term goal." + hint))
    if not checks:
        checks.append(_check("ok", "clean", "Fits cleanly: no conflicts, nothing bumped."))

    first = next((c for c in out.chunks if c.task_id == draft_id), None)
    ghost = [{
        "task_id": None if c.task_id == draft_id else c.task_id, "anchor_id": c.anchor_id, "draft": c.task_id == draft_id,
        "title": title if c.task_id == draft_id else (titles.get(c.task_id) or anchors.get(c.anchor_id, "")),
        "start_at": c.start.isoformat(), "end_at": c.end.isoformat(),
    } for c in out.chunks]
    return {
        "lockable": not any(c["level"] == "block" for c in checks),
        "checks": checks,
        "starts_at": first.start.isoformat() if first else None,
        "impact": {k: v for k, v in out.summary().items() if k in ("status", "moved", "bumped", "late", "anchor_shift_min",
                                                                     "preemption", "conflict")},
        "ghost": ghost,
        "alignment": alignment,
    }
