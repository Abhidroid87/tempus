"""Strategies: the playbook of techniques Tempus tries on you, one small experiment a day, and what has worked.
Its background check is the daily pick (n8n "strategy pick"); research for new techniques runs weekly."""
from __future__ import annotations

from sqlalchemy.orm import Session

from tempus.models import ChatSession
from tempus.skills import Skill


def read(s: Session, cs: ChatSession | None = None) -> str:
    from tempus.services import playbook

    o = playbook.overview(s)
    lines = ["STRATEGIES (what Tempus is trying with them, and what works):"]
    if o["today"]:
        lines.append(f"- today's experiment: {o['today']['label']}")
    tried = [c for c in o["cards"] if c["rate"] is not None]
    for c in sorted(tried, key=lambda c: -(c["rate"] or 0))[:5]:
        lines.append(f"- {c['name']}: worked {c['wins']} of {c['wins'] + c['losses']}" + (f" (at step {c['level']})" if c["levels"] else ""))
    lines.append("When you mention a technique, name its study so they can read it: "
                 + "; ".join(f"{c['name']}: {r['authors']} ({r['year']}), {r['url']}" for c in o["cards"] if c["status"] == "active"
                             for r in c["references"][:1] if r.get("year")))
    if len(lines) == 1:
        lines.append("- nothing tried yet")
    return "\n".join(lines)


def check(s: Session) -> dict:
    from tempus.services import experiments
    from tempus.services.planner import replan

    had = experiments.today(s)
    e = experiments.run(s)
    if e is not None and had is None:
        replan(s, trigger="manual", reason="today's experiment")
    return {"experiment": e.label if e else None}


SKILL = Skill("strategies", "Strategies", "the playbook: today's experiment and which techniques work for you",
              "one small labelled experiment a day; research proposes new techniques for you to approve", read, check=check)
