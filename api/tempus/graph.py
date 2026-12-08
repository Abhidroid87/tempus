"""Obsidian knowledge-graph projection: Postgres -> typed, interlinked Markdown notes.

Node types (folder -> frontmatter `type`):
  Plans/YYYY-MM-DD            daily     what was planned, done, paused, decided that day
  Tasks/<title> (T<id>)       task      tier, status, goal, decision, friction, sessions
  Goals/<slug>/<slug>         goal      odds, tasks, decisions, friction, journals, fact timeline
  Decisions/D-<id> <title>    decision  options, trade-offs, chosen option, tasks it created
  Friction/<reason>           friction  recurring pause patterns: when, which tasks/goals
  Memory/<Kind>/<name>        entity    other bi-temporal entities and their facts
  Goals/<slug>/Journal/*      journal   yours; Tempus only creates the file and links to it

Every edge is a [[wikilink]] (in the body and, for the main relations, in frontmatter
properties), so Graph View shows Daily <-> Task <-> Goal <-> Decision <-> Friction.
A link is only rendered when its target note exists or is written in the same pass,
so the graph never grows dangling "unresolved" nodes. Unchanged notes are not rewritten.
"""
from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from tempus import vault
from tempus.config import settings
from tempus.memory import facts_touching
from tempus.models import (Anchor, Block, Entity, Fact, Goal, GoalJournal, PauseLog, SessionLog, Strategy, Task,
                           TaskDependency, VaultNote)
from tempus.odds import goal_odds
from tempus import windows as tw

FRICTION_LABEL = {"sleepy": "Sleepy", "lost_focus": "Lost focus", "urgent_work": "Urgent work", "blocked": "Blocked"}
# Every frontmatter key Tempus may write; stale ones are removed before each write.
MANAGED_KEYS = {
    "type", "tempus_id", "tier", "status", "importance", "cognitive_demand", "estimate_min", "remaining_min",
    "deadline", "goal", "goals", "decision", "decisions", "tasks", "friction", "source", "valid_from", "valid_to",
    "tags", "date", "planned_min", "done_min", "pauses", "target_rate", "p_hit_target", "adherence_n",
    "chosen_option", "mode", "locked", "reason", "count_30d", "count_total", "avg_min_before_pause",
    "peak_window", "kind", "slug", "time_windows",
    "tempus_kind", "tempus_goal", "tempus_strategy",  # legacy keys from the first projection format
}
UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]]+')


def safe(name: str) -> str:
    return re.sub(r"\s+", " ", UNSAFE.sub(" ", name)).strip()[:80] or "untitled"


def daily_path(d: date) -> str:
    return f"Plans/{d:%Y-%m-%d}"


def task_path(t: Task) -> str:
    return f"Tasks/{safe(t.title)} (T{t.id})"


def goal_path(g: Goal) -> str:
    return f"Goals/{g.slug}/{g.slug}"


def journal_path(slug: str, d: date) -> str:
    return f"Goals/{slug}/Journal/{d:%Y-%m-%d}"


def decision_path(st: Strategy) -> str:
    return f"Decisions/D-{st.id:04d} {safe(st.title)}"


def friction_path(reason: str) -> str:
    return f"Friction/{FRICTION_LABEL.get(reason, safe(reason))}"


def fmt_min(m: int) -> str:
    h, mm = divmod(int(m), 60)
    return f"{h}h{mm:02d}" if h else f"{mm}m"


class Projector:
    def __init__(self, s: Session, now: datetime, scope: str = "live"):
        self.s, self.now, self.full = s, now, scope == "full"
        self.zone = settings().zone
        self.today = now.astimezone(self.zone).date()
        self.planned: set[str] = set()
        self.written: list[str] = []

    # ------------------------------------------------------------------ helpers
    def local(self, dt: datetime) -> datetime:
        return dt.astimezone(self.zone)

    def stamp(self, dt: datetime | None) -> str | None:
        return self.local(dt).strftime("%Y-%m-%dT%H:%M") if dt else None

    def exists(self, path: str) -> bool:
        return path in self.planned or (vault.root() / f"{path}.md").exists()

    def link(self, path: str, alias: str | None = None, table: bool = False) -> str:
        if not self.exists(path):
            return alias or path.rsplit("/", 1)[-1]
        if not alias:
            return f"[[{path}]]"
        sep = "\\|" if table else "|"  # a bare | inside a table cell would split the cell
        return f"[[{path}{sep}{alias}]]"

    def links(self, pairs) -> list[str]:
        return [self.link(p, a) for p, a in dict.fromkeys(pairs) if self.exists(p)]

    def entity_path(self, e: Entity) -> str:
        if e.kind == "Goal" and e.name in self.goals_by_slug:
            return goal_path(self.goals_by_slug[e.name])
        if e.kind == "Friction":
            return friction_path(e.name)
        if e.kind == "Task" and e.name.isdigit() and int(e.name) in self.tasks:
            return task_path(self.tasks[int(e.name)])
        return f"Memory/{safe(e.kind)}/{safe(e.name)}"

    def write(self, rel: str, kind: str, ref: str, meta: dict, lines: list[str], legacy: tuple[str, ...] = ()) -> None:
        # A renamed task/decision keeps its note (and anything you wrote in it): move, then rewrite.
        for row in self.s.scalars(select(VaultNote).where(
                VaultNote.kind.in_((kind, *legacy)), VaultNote.tempus_ref == ref, VaultNote.path != f"{rel}.md")):
            old, new = vault.root() / row.path, vault.root() / f"{rel}.md"
            if old.exists() and not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                os.replace(old, new)
            self.s.delete(row)
        meta = {k: v for k, v in meta.items() if v not in (None, [], "")}
        if vault.write_generated(self.s, f"{rel}.md", kind, ref, meta, "\n".join(lines), managed=MANAGED_KEYS):
            self.written.append(rel)

    def timeline(self, entity_ids: set[int]) -> list[str]:
        out = []
        for f in self.facts:
            if f.subject_id not in entity_ids and f.object_id not in entity_ids:
                continue
            span = f"{self.local(f.valid_from):%Y-%m-%d} → {self.local(f.valid_to):%Y-%m-%d}" if f.valid_to else \
                f"{self.local(f.valid_from):%Y-%m-%d} → now"
            obj = f" {self.link(self.entity_path(self.entities[f.object_id]))}" if f.object_id in self.entities else ""
            if f.subject_id not in entity_ids and f.subject_id in self.entities:
                obj = f" ← {self.link(self.entity_path(self.entities[f.subject_id]))}"
            ended = "" if f.valid_to is None else " *(no longer true)*"
            out.append(f"- {span} · **{f.predicate.replace('_', ' ')}**{obj} — {f.statement}{ended}")
        return out

    # ------------------------------------------------------------------ load
    def load(self, extra_strategies: list[Strategy] = ()) -> None:
        s, now = self.s, self.now
        recent = now - timedelta(days=90 if self.full else 2)
        self.goals = {g.id: g for g in s.scalars(select(Goal))}
        self.goals_by_slug = {g.slug: g for g in self.goals.values()}
        self.tasks = {t.id: t for t in s.scalars(select(Task).where(
            or_(Task.status.not_in(("done", "dropped")), Task.updated_at >= recent)))}
        self.anchors = {a.id: a for a in s.scalars(select(Anchor))}
        self.strategies = {st.id: st for st in s.scalars(select(Strategy))}
        since = now - timedelta(days=180)
        self.pauses = list(s.scalars(select(PauseLog).where(PauseLog.paused_at >= since).order_by(PauseLog.paused_at)))
        self.sessions = list(s.scalars(select(SessionLog).where(SessionLog.ended_at >= since).order_by(SessionLog.ended_at)))
        touched = {p.task_id for p in self.pauses} | {x.task_id for x in self.sessions}
        self.task_goal = dict(s.execute(select(Task.id, Task.goal_id).where(Task.id.in_(touched | set(self.tasks)))).all())
        self.task_title = dict(s.execute(select(Task.id, Task.title).where(Task.id.in_(touched))).all())
        self.deps: dict[int, list[int]] = defaultdict(list)
        for d in s.scalars(select(TaskDependency).where(TaskDependency.task_id.in_(list(self.tasks)))):
            self.deps[d.task_id].append(d.depends_on_id)

        first = self.today - timedelta(days=14 if self.full else 0)
        start = datetime.combine(first, datetime.min.time(), self.zone)
        end = datetime.combine(self.today + timedelta(days=8), datetime.min.time(), self.zone)  # whole horizon
        self.blocks = list(s.scalars(select(Block).where(
            Block.start_at < end, Block.end_at > start, Block.status != "superseded").order_by(Block.start_at)))
        self.task_blocks: dict[int, list[Block]] = defaultdict(list)
        for b in s.scalars(select(Block).where(Block.task_id.in_(list(self.tasks)), Block.status != "superseded",
                                                Block.start_at >= now - timedelta(days=30)).order_by(Block.start_at)):
            self.task_blocks[b.task_id].append(b)

        days = {self.today, self.today + timedelta(days=1)}
        days |= {self.local(b.start_at).date() for b in self.blocks
                 if b.start_at >= self.now - timedelta(hours=12) and (b.task_id or self._goal_anchor(b))}
        if self.full:
            days |= {self.local(b.start_at).date() for b in self.blocks if b.task_id or self._goal_anchor(b)}
            days |= {self.local(p.paused_at).date() for p in self.pauses if self.local(p.paused_at).date() >= first}
            days |= {self.local(x.ended_at).date() for x in self.sessions if self.local(x.ended_at).date() >= first}
        self.days = sorted(d for d in days if d >= first)

        entity_q = select(Entity) if self.full else select(Entity).where(Entity.kind.in_(("Goal", "Friction")))
        self.entities = {e.id: e for e in s.scalars(entity_q)}
        self.facts: list[Fact] = facts_touching(s, list(self.entities))
        for f in self.facts:  # pull in the other end of every edge so it can be linked
            for eid in (f.subject_id, f.object_id):
                if eid and eid not in self.entities:
                    self.entities[eid] = s.get(Entity, eid)
        self.journals = list(s.scalars(select(GoalJournal).where(GoalJournal.entry_date >= self.today - timedelta(days=30))))

        self.friction_reasons = sorted({p.reason for p in self.pauses})
        self.decisions = list(self.strategies.values()) if self.full else list(extra_strategies)
        self.memory = [e for e in self.entities.values() if e.kind not in ("Goal", "Friction", "Task")] if self.full else []

        self.planned = (
            {daily_path(d) for d in self.days} | {task_path(t) for t in self.tasks.values()}
            | {goal_path(g) for g in self.goals.values()} | {decision_path(st) for st in self.decisions}
            | {friction_path(r) for r in self.friction_reasons} | {self.entity_path(e) for e in self.memory}
        )

    def _goal_anchor(self, b: Block) -> bool:
        return b.anchor_id in self.anchors and self.anchors[b.anchor_id].kind == "goal"

    def task_link(self, task_id: int, table: bool = False) -> str:
        if task_id in self.tasks:
            t = self.tasks[task_id]
            return self.link(task_path(t), t.title, table)
        return self.task_title.get(task_id, f"task {task_id}")

    def goal_link(self, goal_id: int | None, table: bool = False) -> str | None:
        g = self.goals.get(goal_id)
        return self.link(goal_path(g), g.title, table) if g else None

    # ------------------------------------------------------------------ notes
    def daily(self, d: date) -> None:
        blocks = [b for b in self.blocks if self.local(b.start_at).date() == d]
        pauses = [p for p in self.pauses if self.local(p.paused_at).date() == d]
        sessions = [x for x in self.sessions if self.local(x.ended_at).date() == d]
        rows, task_ids, goal_ids = [], [], []
        for b in blocks:
            span = f"{self.local(b.start_at):%H:%M}–{self.local(b.end_at):%H:%M}"
            if b.task_id:
                t = self.tasks.get(b.task_id)
                name, tier = self.task_link(b.task_id, table=True), f"T{t.tier}" if t else ""
                task_ids.append(b.task_id)
                if t and t.goal_id:
                    goal_ids.append(t.goal_id)
            else:
                a = self.anchors[b.anchor_id]
                if a.kind == "routine":
                    continue  # silent anchors stay silent
                gl = self.goal_link(a.goal_id, table=True)
                name, tier = f"{a.title} ({gl})" if gl else a.title, "anchor"
                goal_ids.append(a.goal_id)
            rows.append(f"| {span} | {name} | {tier} | {b.status} | {b.why.replace('|', '/')} |")
        planned_min = sum(int((b.end_at - b.start_at).total_seconds() // 60) for b in blocks if b.task_id)
        prev_, next_ = daily_path(d - timedelta(days=1)), daily_path(d + timedelta(days=1))
        nav = " · ".join(x for x in (
            f"← {self.link(prev_, f'{d - timedelta(days=1):%a %d %b}')}" if self.exists(prev_) else "",
            f"{self.link(next_, f'{d + timedelta(days=1):%a %d %b}')} →" if self.exists(next_) else "") if x)
        lines = [f"# {d:%A %d %b %Y}", nav, "", "## Schedule"]
        lines += (["| Time | Block | Tier | Status | Why |", "|---|---|---|---|---|", *rows] if rows else ["_Nothing scheduled._"])
        if pauses:
            lines += ["", "## Pauses"]
            for p in pauses:
                lines.append(f"- {self.local(p.paused_at):%H:%M} {self.task_link(p.task_id)} — "
                             f"{self.link(friction_path(p.reason), FRICTION_LABEL.get(p.reason))}, resume {p.resume_mode}, "
                             f"{p.minutes_done} min in" + (f" — {p.note}" if p.note else ""))
        if sessions:
            lines += ["", "## Sessions"]
            for x in sessions:
                lines.append(f"- {self.task_link(x.task_id)} — {x.difficulty} · {x.actual_min}/{x.planned_min} min"
                             + (f" — {x.comment}" if x.comment else ""))
        journals = [(journal_path(g.slug, d), f"{g.title} journal") for g in self.goals.values()
                    if (vault.root() / f"{journal_path(g.slug, d)}.md").exists()]
        if journals:
            lines += ["", "## Journal", *[f"- {self.link(p, a)}" for p, a in journals]]
        decided = [st for st in self.strategies.values()
                   if self.local(st.created_at).date() == d or (st.locked_at and self.local(st.locked_at).date() == d)]
        if decided:
            lines += ["", "## Decisions", *[f"- {self.link(decision_path(st), st.title)} ({st.status})" for st in decided]]
        meta = {
            "type": "daily", "date": d.isoformat(), "tags": ["tempus/daily"],
            "goals": self.links((goal_path(self.goals[g]), self.goals[g].title) for g in goal_ids if g in self.goals),
            "tasks": self.links((task_path(self.tasks[t]), self.tasks[t].title) for t in task_ids if t in self.tasks),
            "friction": self.links((friction_path(p.reason), FRICTION_LABEL.get(p.reason)) for p in pauses),
            "planned_min": planned_min, "done_min": sum(x.actual_min for x in sessions), "pauses": len(pauses),
        }
        self.write(daily_path(d), "plan", d.isoformat(), meta, lines)

    def task(self, t: Task) -> None:
        goal, st = self.goals.get(t.goal_id), self.strategies.get(t.strategy_id)
        blocks = self.task_blocks.get(t.id, [])
        ps = [p for p in self.pauses if p.task_id == t.id]
        ss = [x for x in self.sessions if x.task_id == t.id]
        nxt = next((b for b in blocks if b.status in ("planned", "active") and b.end_at > self.now), None)
        lines = [f"# {t.title}"]
        if t.why:
            lines += ["", f"> **Why it matters:** {t.why}"]
        facts = [f"Tier {t.tier}", t.status, f"{fmt_min(t.remaining_min)} left of {fmt_min(t.estimate_min)}",
                 t.cognitive_demand.replace("_", " ")]
        if t.deadline:
            facts.append(f"due {self.local(t.deadline):%a %d %b %H:%M}")
        if t.time_windows:
            facts.append(f"only {tw.format(t.time_windows)}")
        lines += ["", " · ".join(facts)]
        rel = [x for x in (f"Goal: {self.goal_link(t.goal_id)}" if goal else "",
                           f"Decision: {self.link(decision_path(st), st.title)}" if st else "") if x]
        if rel:
            lines.append(" · ".join(rel))
        if nxt:
            day = self.local(nxt.start_at).date()
            lines.append(f"**Next:** {self.link(daily_path(day), f'{day:%a %d %b}')} {self.local(nxt.start_at):%H:%M}")
        if t.notes:
            lines += ["", "## Notes", t.notes]
        if self.deps.get(t.id):
            lines += ["", "## Depends on", *[f"- {self.task_link(d)}" for d in self.deps[t.id]]]
        days = sorted({self.local(b.start_at).date() for b in blocks})
        if days:
            lines += ["", "## Scheduled on", " · ".join(self.link(daily_path(d), f"{d:%a %d %b}") for d in days)]
        if ss:
            lines += ["", "## Sessions", *[
                f"- {self.link(daily_path(self.local(x.ended_at).date()), f'{self.local(x.ended_at):%d %b}')} — "
                f"{x.difficulty} · {x.actual_min}/{x.planned_min} min" + (f" — {x.comment}" if x.comment else "")
                for x in ss]]
        if ps:
            lines += ["", "## Pauses", *[
                f"- {self.link(daily_path(self.local(p.paused_at).date()), f'{self.local(p.paused_at):%d %b %H:%M}')} — "
                f"{self.link(friction_path(p.reason), FRICTION_LABEL.get(p.reason))} after {p.minutes_done} min"
                + (f" — {p.note}" if p.note else "") for p in ps]]
        meta = {
            "type": "task", "tempus_id": t.id, "tier": t.tier, "status": t.status, "importance": t.importance,
            "cognitive_demand": t.cognitive_demand, "estimate_min": t.estimate_min, "remaining_min": t.remaining_min,
            "deadline": self.stamp(t.deadline), "goal": self.goal_link(t.goal_id),
            "time_windows": tw.format(t.time_windows) if t.time_windows else None,
            "decision": self.link(decision_path(st), st.title) if st and self.exists(decision_path(st)) else None,
            "friction": self.links((friction_path(p.reason), FRICTION_LABEL.get(p.reason)) for p in ps),
            "source": t.source, "valid_from": self.stamp(t.created_at), "valid_to": self.stamp(t.completed_at),
            "tags": ["tempus/task", f"tier/{t.tier}", f"status/{t.status}"] + ([f"goal/{goal.slug}"] if goal else []),
        }
        self.write(task_path(t), "task", str(t.id), meta, lines)

    def goal(self, g: Goal) -> None:
        odds = goal_odds(self.s, g, self.now)
        tasks = [t for t in self.tasks.values() if t.goal_id == g.id]
        open_ = [t for t in tasks if t.status not in ("done", "dropped")]
        done = [t for t in tasks if t.status == "done"]
        decisions = {self.strategies[t.strategy_id] for t in tasks if t.strategy_id in self.strategies}
        friction = Counter(p.reason for p in self.pauses if self.task_goal.get(p.task_id) == g.id)
        journals = sorted((j for j in self.journals if j.goal_id == g.id), key=lambda j: j.entry_date, reverse=True)[:7]
        lines = [f"# {g.title}"]
        if g.why:
            lines += ["", f"> {g.why}"]
        lines += [
            "", f"**Anchor adherence (last {odds['window_days']} days):** {odds['done']} done / {odds['missed']} missed",
            f"**P(hitting {int(g.target_rate * 100)}% target):** {odds['p_hit_target']:.0%} "
            f"(rate {odds['mean']:.0%}, 90% CI {odds['ci90'][0]:.0%}–{odds['ci90'][1]:.0%}, n={odds['n']})",
        ]
        ent = {e.id for e in self.entities.values() if e.kind == "Goal" and e.name == g.slug}
        if tl := self.timeline(ent):
            lines += ["", "## Timeline", *tl]
        if open_:
            lines += ["", "## Open tasks", *[f"- {self.task_link(t.id)} · T{t.tier} · {t.status}" for t in open_]]
        if done:
            lines += ["", "## Recently done", *[f"- {self.task_link(t.id)}" for t in done[-10:]]]
        if decisions:
            lines += ["", "## Decisions", *[f"- {self.link(decision_path(st), st.title)} ({st.status})"
                                            for st in sorted(decisions, key=lambda x: x.id)]]
        if friction:
            lines += ["", "## Friction", *[f"- {self.link(friction_path(r), FRICTION_LABEL.get(r))} × {n}"
                                           for r, n in friction.most_common()]]
        if journals:
            lines += ["", "## Journal", *[f"- {self.link(journal_path(g.slug, j.entry_date), f'{j.entry_date:%a %d %b}')}"
                                          + (f" — {j.did_today.splitlines()[0][:80]}" if j.did_today else "") for j in journals]]
        meta = {
            "type": "goal", "slug": g.slug, "status": g.status, "target_rate": g.target_rate,
            "p_hit_target": round(odds["p_hit_target"], 2), "adherence_n": odds["n"],
            "decisions": self.links((decision_path(st), st.title) for st in decisions),
            "friction": self.links((friction_path(r), FRICTION_LABEL.get(r)) for r in friction),
            "valid_from": self.stamp(g.created_at), "tags": ["tempus/goal", f"goal/{g.slug}"],
        }
        self.write(goal_path(g), "goal", g.slug, meta, lines)

    def decision(self, st: Strategy) -> None:
        tasks = list(self.s.scalars(select(Task).where(Task.strategy_id == st.id)))
        goals = {t.goal_id for t in tasks if t.goal_id in self.goals}
        lines = [f"# {st.title}", "", f"Status: **{st.status}**" + (f" · chose option {st.chosen_option}" if st.chosen_option else "")]
        for o in st.options or []:
            mark = " ✓ chosen" if o["key"] == st.chosen_option else (" (recommended)" if o.get("recommended") else "")
            lines += ["", f"## Option {o['key']}: {o['label']}{mark}", o["tradeoff"], ""]
            lines += [f"- {x['title']} · {x['estimate_min']} min · {x['cognitive_demand'].replace('_', ' ')}" for x in o["tasks"]]
        if tasks:
            lines += ["", "## Tasks created", *[f"- {self.task_link(t.id) if t.id in self.tasks else t.title} · {t.status}"
                                                for t in tasks]]
        lines += ["", "## Input", "", st.raw_input]
        meta = {
            "type": "decision", "status": st.status, "chosen_option": st.chosen_option, "mode": st.mode,
            "goals": self.links((goal_path(self.goals[g]), self.goals[g].title) for g in goals),
            "tasks": self.links((task_path(t), t.title) for t in tasks if t.id in self.tasks),
            "valid_from": self.stamp(st.created_at), "locked": self.stamp(st.locked_at),
            "tags": ["tempus/decision", f"status/{st.status}"],
        }
        self.write(decision_path(st), "decision", str(st.id), meta, lines, legacy=("strategy",))

    def friction(self, reason: str) -> None:
        ps = [p for p in self.pauses if p.reason == reason]
        last30 = [p for p in ps if p.paused_at >= self.now - timedelta(days=30)]
        hours = Counter(self.local(p.paused_at).hour // 2 * 2 for p in ps)
        goals = Counter(self.task_goal.get(p.task_id) for p in ps if self.task_goal.get(p.task_id) in self.goals)
        tasks = Counter(p.task_id for p in ps)
        label = FRICTION_LABEL.get(reason, reason)
        avg = round(sum(p.minutes_done for p in ps) / len(ps)) if ps else 0
        peak = f"{hours.most_common(1)[0][0]:02d}:00–{hours.most_common(1)[0][0] + 2:02d}:00" if hours else None
        lines = [f"# {label}", "", f"{len(last30)} pauses in the last 30 days ({len(ps)} in 6 months) · "
                 f"on average {avg} min of work before pausing" + (f" · most often {peak}" if peak else "")]
        if hours:
            top = max(hours.values())
            lines += ["", "## When", "```", *[f"{h:02d}–{h + 2:02d}h {'█' * round(8 * n / top):<8} {n}"
                                               for h, n in sorted(hours.items())], "```"]
        if goals:
            lines += ["", "## Goals affected", *[f"- {self.goal_link(g)} × {n}" for g, n in goals.most_common()]]
        lines += ["", "## Tasks affected", *[f"- {self.task_link(t)} × {n}" for t, n in tasks.most_common(15)]]
        lines += ["", "## Recent", *[
            f"- {self.link(daily_path(self.local(p.paused_at).date()), f'{self.local(p.paused_at):%d %b %H:%M}')} · "
            f"{self.task_link(p.task_id)} · {p.minutes_done} min in · resume {p.resume_mode}" + (f" — {p.note}" if p.note else "")
            for p in ps[-15:][::-1]]]
        ent = {e.id for e in self.entities.values() if e.kind == "Friction" and e.name == reason}
        if tl := self.timeline(ent):
            lines += ["", "## Timeline", *tl]
        meta = {
            "type": "friction", "reason": reason, "count_30d": len(last30), "count_total": len(ps),
            "avg_min_before_pause": avg, "peak_window": peak,
            "goals": self.links((goal_path(self.goals[g]), self.goals[g].title) for g in goals),
            "valid_from": self.stamp(ps[0].paused_at) if ps else None, "tags": ["tempus/friction"],
        }
        self.write(friction_path(reason), "friction", reason, meta, lines)

    def memory_note(self, e: Entity) -> None:
        own = [f for f in self.facts if f.subject_id == e.id]
        lines = [f"# {e.name}", "", f"_{e.kind}_"]
        if tl := self.timeline({e.id}):
            lines += ["", "## Timeline", *tl]
        meta = {
            "type": "entity", "kind": e.kind,
            "valid_from": self.stamp(min((f.valid_from for f in own), default=e.created_at)),
            "tags": ["tempus/memory", f"kind/{safe(e.kind).lower().replace(' ', '-')}"],
        }
        self.write(self.entity_path(e), "entity", str(e.id), meta, lines)

    # ------------------------------------------------------------------ run
    def run(self, extra_strategies: list[Strategy] = ()) -> list[str]:
        self.load(extra_strategies)
        for d in self.days:
            self.daily(d)
        for t in self.tasks.values():
            self.task(t)
        for g in self.goals.values():
            self.goal(g)
        for st in self.decisions:
            self.decision(st)
        for r in self.friction_reasons:
            self.friction(r)
        for e in self.memory:
            self.memory_note(e)
        return self.written


def project(s: Session, now: datetime | None = None, scope: str = "live") -> list[str]:
    """live: today/tomorrow, open + recently closed tasks, goals, friction (after every replan).
    full: also 14 days of history, every decision and memory entity (nightly, `tempus graph`)."""
    from tempus.services.planner import now_local

    return Projector(s, now or now_local(), scope).run()


def project_decision(s: Session, st: Strategy, now: datetime | None = None) -> list[str]:
    from tempus.services.planner import now_local

    return Projector(s, now or now_local(), "live").run([st])
