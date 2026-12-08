"""Knowledge graph for the web view: the same nodes and edges the Obsidian projection writes,
straight from Postgres, plus the note path so each node can open in Obsidian."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from tempus import graph as proj
from tempus.memory import facts_touching
from tempus.models import Entity, Goal, PauseLog, Strategy, Task, TaskDependency
from tempus.services.planner import now_local

MAX_TASKS = 250


def build(s: Session) -> dict:
    now = now_local()
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid: str, label: str, group: str, path: str | None, title: str = "") -> str:
        nodes.setdefault(nid, {"id": nid, "label": label[:40], "group": group, "path": path, "title": title or label})
        return nid

    def edge(a: str, b: str, label: str = "") -> None:
        if a in nodes and b in nodes:
            edges.append({"from": a, "to": b, "label": label})

    goals = {g.id: g for g in s.scalars(select(Goal).where(Goal.status == "active"))}
    for g in goals.values():
        node(f"goal:{g.slug}", g.title, "goal", proj.goal_path(g), g.why)
    tasks = list(s.scalars(select(Task).where(or_(Task.status.not_in(("done", "dropped")),
                                                  Task.updated_at >= now - timedelta(days=30)))
                           .order_by(Task.updated_at.desc()).limit(MAX_TASKS)))
    strategies = {st.id: st for st in s.scalars(select(Strategy))}
    for t in tasks:
        node(f"task:{t.id}", t.title, f"task{t.tier}" if t.status not in ("done", "dropped") else "task_done",
             proj.task_path(t), f"T{t.tier} · {t.status}")
        if t.goal_id in goals:
            edge(f"task:{t.id}", f"goal:{goals[t.goal_id].slug}", "serves")
        if t.strategy_id in strategies:
            st = strategies[t.strategy_id]
            node(f"decision:{st.id}", st.title, "decision", proj.decision_path(st), st.status)
            edge(f"decision:{st.id}", f"task:{t.id}", "created")
    ids = [t.id for t in tasks]
    for d in s.scalars(select(TaskDependency).where(TaskDependency.task_id.in_(ids))):
        edge(f"task:{d.depends_on_id}", f"task:{d.task_id}", "before")
    for p in s.scalars(select(PauseLog).where(PauseLog.task_id.in_(ids))):
        fid = node(f"friction:{p.reason}", proj.FRICTION_LABEL.get(p.reason, p.reason), "friction",
                   proj.friction_path(p.reason))
        if not any(e["from"] == f"task:{p.task_id}" and e["to"] == fid for e in edges):
            edge(f"task:{p.task_id}", fid, "paused")
    entities = {e.id: e for e in s.scalars(select(Entity))}

    def ent_node(e: Entity) -> str:
        if e.kind == "Goal":
            return f"goal:{e.name}"
        if e.kind == "Friction":
            return node(f"friction:{e.name}", proj.FRICTION_LABEL.get(e.name, e.name), "friction", proj.friction_path(e.name))
        return node(f"entity:{e.id}", e.name, "memory", f"Memory/{proj.safe(e.kind)}/{proj.safe(e.name)}", e.kind)

    for f in facts_touching(s, list(entities)):
        if f.object_id and f.valid_to is None:
            edge(ent_node(entities[f.subject_id]), ent_node(entities[f.object_id]), f.predicate.replace("_", " "))
    return {"nodes": list(nodes.values()), "edges": edges}
