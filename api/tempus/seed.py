"""Load goals + anchors from YAML (config/anchors.yaml). Anchors missing from the file are deactivated."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml
from sqlalchemy import select

from tempus import graph, vault
from tempus.db import SessionLocal
from tempus.models import Anchor, Goal
from tempus.schemas import AnchorIn, GoalIn
from tempus.services.planner import now_local, replan


def seed(path: Path) -> dict:
    data = yaml.safe_load(path.read_text()) or {}
    with SessionLocal() as s:
        goals = {}
        for raw in data.get("goals", []):
            g = GoalIn.model_validate(raw)
            goal = s.scalar(select(Goal).where(Goal.slug == g.slug)) or Goal(slug=g.slug)
            goal.title, goal.why, goal.target_rate = g.title, g.why, g.target_rate
            s.add(goal)
            goals[g.slug] = goal
        s.flush()
        keep = set()
        for raw in data.get("anchors", []):
            a = AnchorIn.model_validate({**raw, "goal_slug": raw.get("goal")})
            row = s.scalar(select(Anchor).where(Anchor.kind == a.kind, Anchor.title == a.title)) or Anchor(kind=a.kind, title=a.title)
            row.goal_id = goals[a.goal_slug].id if a.goal_slug else None
            row.start_time, row.duration_min, row.days, row.why, row.active = a.start, a.duration_min, a.days, a.why, True
            row.flex_min = a.flex_min if a.kind == "goal" else 0
            s.add(row)
            s.flush()
            keep.add(row.id)
        for row in s.scalars(select(Anchor).where(Anchor.id.not_in(keep))):
            row.active = False
        plan = replan(s, trigger="seed", reason=f"seeded from {path.name}")
        now = now_local()
        for goal in goals.values():
            vault.ensure_journal(goal, now.date())
        graph.project(s, now, scope="full")
        s.commit()
        return {"goals": len(goals), "anchors": len(keep), "plan_status": plan.status}


if __name__ == "__main__":
    print(seed(Path(sys.argv[1] if len(sys.argv) > 1 else "/config/anchors.yaml")))
