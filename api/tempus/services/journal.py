"""Write what you typed (web UI or phone) into your own journal file, then ingest it.

The journal stays your file: only the two section bodies are replaced, everything else in
the note (extra headings, links, properties you added) is kept.
"""
from __future__ import annotations

import re
from datetime import date

import frontmatter
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import vault
from tempus.models import Goal, GoalJournal

HEADINGS = {"did_today": "What I did today", "next_ideas": "Thinking of adding next"}


def _goal(s: Session, slug: str) -> Goal:
    goal = s.scalar(select(Goal).where(Goal.slug == slug))
    if goal is None:
        raise ValueError(f"unknown goal '{slug}'")
    return goal


def read_journal(s: Session, slug: str, day: date) -> dict:
    goal = _goal(s, slug)
    path = vault.root() / f"Goals/{slug}/Journal/{day:%Y-%m-%d}.md"
    if not path.exists():
        return {"goal": slug, "date": day.isoformat(), "exists": False, "did_today": "", "next_ideas": ""}
    sec = vault._sections(frontmatter.loads(path.read_text()).content)
    return {"goal": goal.slug, "date": day.isoformat(), "exists": True,
            "did_today": sec.get(HEADINGS["did_today"].lower(), ""), "next_ideas": sec.get(HEADINGS["next_ideas"].lower(), "")}


def _replace_section(content: str, heading: str, body: str) -> str:
    pattern = re.compile(rf"(^##\s+{re.escape(heading)}\s*$)(.*?)(?=^##\s|\Z)", re.M | re.S | re.I)
    if pattern.search(content):
        return pattern.sub(lambda m: f"{m.group(1)}\n{body.strip()}\n\n", content, count=1)
    return content.rstrip() + f"\n\n## {heading}\n{body.strip()}\n"


def write_journal(s: Session, slug: str, day: date, did_today: str, next_ideas: str) -> str:
    goal = _goal(s, slug)
    path = vault.ensure_journal(goal, day)
    post = frontmatter.loads(path.read_text())
    post.content = _replace_section(_replace_section(post.content, HEADINGS["did_today"], did_today),
                                    HEADINGS["next_ideas"], next_ideas)
    vault._atomic_write(path, frontmatter.dumps(post, sort_keys=False, width=10_000) + "\n")
    vault.ingest(s)
    return str(path.relative_to(vault.root()))


def append_journal(s: Session, slug: str, day: date, did_today: str, next_ideas: str) -> str:
    """Phone entries add to what is already there instead of replacing it."""
    cur = read_journal(s, slug, day)
    join = lambda a, b: "\n".join(x for x in (a.strip(), b.strip()) if x)  # noqa: E731
    return write_journal(s, slug, day, join(cur["did_today"], did_today), join(cur["next_ideas"], next_ideas))


def journal_rows(s: Session, goal_id: int, limit: int = 7) -> list[GoalJournal]:
    return list(s.scalars(select(GoalJournal).where(GoalJournal.goal_id == goal_id)
                          .order_by(GoalJournal.entry_date.desc()).limit(limit)))
