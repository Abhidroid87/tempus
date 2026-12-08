"""Obsidian vault I/O with single ownership per region (projection lives in graph.py).

Tempus OWNS (projects into):   the TEMPUS:BEGIN/END region and Tempus-managed properties of
                               Plans/, Tasks/, Decisions/, Friction/, Memory/ and goal notes
You OWN (Tempus only reads):   Goals/<slug>/Journal/*.md, Inbox/*.md, everything else
Tempus never edits a file you own, except creating a day's journal from the template when
it does not exist yet, and the journal endpoint writing what *you* typed in the web UI.
"""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from datetime import date, datetime
from pathlib import Path

import frontmatter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tempus.config import settings
from tempus.models import Goal, GoalJournal, Strategy, VaultNote

BEGIN, END = "<!-- TEMPUS:BEGIN (generated, edits here are overwritten) -->", "<!-- TEMPUS:END -->"
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.M)
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
DID, NEXT = "what i did today", "thinking of adding next"


def root() -> Path:
    return settings().vault_path


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tempus-", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def _record(s: Session, rel: str, kind: str, direction: str, ref: str | None, digest: str) -> None:
    stmt = insert(VaultNote).values(path=rel, kind=kind, direction=direction, tempus_ref=ref, content_hash=digest)
    s.execute(stmt.on_conflict_do_update(
        index_elements=["path"], set_={"content_hash": digest, "direction": direction, "synced_at": datetime.now()}
    ))


def write_generated(s: Session, rel: str, kind: str, ref: str, meta: dict, body: str,
                    managed: set[str] = frozenset()) -> bool:
    """Replace only the TEMPUS region and the Tempus-managed frontmatter keys; anything you
    wrote outside the region, and any property you added yourself, survives. Returns False
    (and touches nothing) when the note is already up to date."""
    path = root() / rel
    region = f"{BEGIN}\n{body.rstrip()}\n{END}"
    old_text = path.read_text() if path.exists() else None
    if old_text is not None:
        post = frontmatter.loads(old_text)
        content = post.content
        if BEGIN in content and END in content:
            pre, rest = content.split(BEGIN, 1)
            content = pre + region + rest.split(END, 1)[1]
        else:
            content = region + "\n\n" + content
        post.content = content
        user_meta = {k: v for k, v in post.metadata.items() if k not in managed and k not in meta}
        post.metadata = {**meta, **user_meta}
    else:
        post = frontmatter.Post(region + "\n", **meta)
    text = frontmatter.dumps(post, sort_keys=False, width=10_000) + "\n"
    if text == old_text:
        return False
    _atomic_write(path, text)
    _record(s, rel, kind, "projected", ref, _hash(text))
    return True


def ensure_journal(goal: Goal, day: date) -> Path:
    """Create the day's journal from the template once. After that the file is yours."""
    path = root() / f"Goals/{goal.slug}/Journal/{day:%Y-%m-%d}.md"
    if not path.exists():
        template = root() / "Templates/Journal.md"
        text = template.read_text() if template.exists() else "## What I did today\n\n## Thinking of adding next\n"
        post = frontmatter.loads(text)
        goal_link = f"[[Goals/{goal.slug}/{goal.slug}|{goal.title}]]"
        post.metadata.update({
            "type": "journal", "tempus_goal": goal.slug, "date": day.isoformat(), "goal": goal_link,
            "daily": f"[[Plans/{day:%Y-%m-%d}]]", "tags": ["tempus/journal", f"goal/{goal.slug}"],
        })
        post.content = post.content.replace("{{goal}}", goal_link)
        _atomic_write(path, frontmatter.dumps(post, sort_keys=False) + "\n")
    return path


# ------------------------------------------------------------------ ingestion
def _sections(content: str) -> dict[str, str]:
    parts = SECTION_RE.split(content)
    return {parts[i].strip().lower(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def ingest(s: Session) -> dict:
    goals = {g.slug: g for g in s.scalars(select(Goal))}
    seen = {n.path: n.content_hash for n in s.scalars(select(VaultNote).where(VaultNote.direction == "ingested"))}
    journals, inbox = 0, []
    for path in sorted(root().glob("Goals/*/Journal/*.md")):
        rel = str(path.relative_to(root()))
        text = path.read_text()
        digest = _hash(text)
        if seen.get(rel) == digest:
            continue
        post = frontmatter.loads(text)
        goal = goals.get(post.metadata.get("tempus_goal") or path.parent.parent.name)
        day = date.fromisoformat(str(post.metadata.get("date") or path.stem))
        if goal is None:
            continue
        sec = _sections(post.content)
        stmt = insert(GoalJournal).values(goal_id=goal.id, entry_date=day, did_today=sec.get(DID, ""),
                                          next_ideas=sec.get(NEXT, ""), source_path=rel, content_hash=digest)
        s.execute(stmt.on_conflict_do_update(
            index_elements=["goal_id", "entry_date"],
            set_={"did_today": stmt.excluded.did_today, "next_ideas": stmt.excluded.next_ideas,
                  "content_hash": digest, "embedding": None},
        ))
        _record(s, rel, "journal", "ingested", goal.slug, digest)
        journals += 1
    for path in sorted(root().glob("Inbox/*.md")):
        rel = str(path.relative_to(root()))
        text = path.read_text()
        digest = _hash(text)
        if rel in seen:  # an inbox note becomes one strategy, once
            continue
        post = frontmatter.loads(text)
        body = COMMENT_RE.sub("", post.content).strip()
        if not body:
            continue  # still empty (e.g. fresh from the template); look again next time
        st = Strategy(title=post.metadata.get("title") or path.stem, raw_input=body,
                      source="vault_inbox", source_ref=rel, thread_id=f"vault-{digest}")
        s.add(st)
        s.flush()
        _record(s, rel, "inbox", "ingested", str(st.id), digest)
        inbox.append(st.id)
    return {"journals_updated": journals, "strategies_created": inbox}
