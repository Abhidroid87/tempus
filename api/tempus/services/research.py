"""Tempus keeps looking for new techniques to try, grounded in real sources, and you decide.

Weekly (n8n "strategy research", or POST /v1/playbook/research), when the private search engine runs
(`tempus up --research`, SearXNG on your PC): a few searches built from what you want (About me) and where
you struggle (the playbook's signals) -> the local model drafts up to three technique cards from the
results -> a card is kept only if its source is one of the pages actually found (no invented sources) and
it isn't already in your playbook -> it waits as "proposed" until you approve it; then it's tried like any
other technique (one small step in a free slot) and keeps its own record of what worked.
"""
from __future__ import annotations

import logging
import re

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus import llm
from tempus.config import settings
from tempus.models import Play
from tempus.services.planner import now_local

log = logging.getLogger(__name__)
SCHEMA = {"type": "object", "properties": {"cards": {"type": "array", "items": {"type": "object", "properties": {
    "name": {"type": "string"}, "area": {"type": "string", "enum": ["focus", "habits", "health", "people", "money"]},
    "what": {"type": "string"}, "why": {"type": "string"}, "try_this": {"type": "string"},
    "minutes": {"type": "integer"}, "source_url": {"type": "string"}},
    "required": ["name", "area", "what", "why", "try_this", "minutes", "source_url"]}}}, "required": ["cards"]}
SYSTEM = """You find practical, evidence-based techniques for one person, from search results only.
Return up to 3 techniques that are NOT in their playbook already. For each: a short name, what it is (1 sentence),
why it works (1 sentence that states the finding, e.g. "A 2014 study found people who ... did X% more"; only
what the source says), try_this = ONE small concrete action they can
do today in 10-60 minutes (minutes), and source_url = the exact URL of the result it comes from. Prefer
techniques backed by studies; skip anything medical, extreme or vague. JSON only."""


def queries(s: Session) -> list[str]:
    from tempus.services import playbook, profile

    sig = playbook.signals(s, now_local())
    p = s.get(profile.Profile, 1)
    doc = (p.doc or "") if p else ""
    qs = []
    if sig.get("wants_outside") or sig.get("indoors"):
        qs.append("evidence based ways to go outside more and build social confidence introvert small steps")
    if sig.get("sliding_task"):
        qs.append("research backed techniques to stop procrastinating and start tasks")
    if sig.get("overspending"):
        qs.append("behavioral economics techniques to reduce impulse spending")
    wants = re.findall(r"^- (.+)$", doc.split("## What I want")[1].split("##")[0], re.M) if "## What I want" in doc else []
    for w in wants[:1]:
        qs.append(f"evidence based habit techniques to {w[:80]}")
    # then one general area a week, in rotation: what studies say helps people be productive and well
    general = ["study shows technique improves focus and deep work", "research on energy sleep and productivity at work",
               "study motivation technique increases follow through on goals", "research habit formation how long and what helps",
               "study social confidence small steps introverts", "research on breaks and attention restoration productivity"]
    qs.append(general[now_local().isocalendar().week % len(general)])
    return qs[:3]


def search(q: str, limit: int = 5) -> list[dict]:
    r = httpx.get(f"{settings().searxng_url.rstrip('/')}/search", params={"q": q, "format": "json"}, timeout=20)
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "content": (x.get("content") or "")[:400]}
            for x in r.json().get("results", [])[:limit] if x.get("url")]


def _slug(name: str) -> str:
    return "r_" + "_".join(re.findall(r"[a-z0-9]+", name.lower()))[:40]


def discover(s: Session) -> dict:
    from tempus.services import playbook
    from tempus.services.taskchat import log as ai_log

    playbook.sync_library(s)
    found: list[dict] = []
    try:
        for q in queries(s):
            found += search(q)
    except (httpx.HTTPError, OSError) as e:
        return {"skipped": f"search engine not reachable ({e.__class__.__name__}); start it with: tempus up --research"}
    if not found:
        return {"proposed": []}
    have = [p.name.lower() for p in s.scalars(select(Play))]
    results = "\n".join(f"- {r['title']} | {r['url']} | {r['content']}" for r in found)
    out = llm.complete_json("research_strategies", SYSTEM,
                            f"Already in their playbook: {', '.join(have)}\n\nSearch results:\n{results}", SCHEMA, temperature=0.2)
    urls = {r["url"] for r in found}
    added = []
    for c in out.get("cards") or []:
        name = " ".join(str(c.get("name") or "").split())[:80]
        key = _slug(name)
        if not name or c.get("source_url") not in urls or s.get(Play, key) is not None:
            continue  # only grounded, new techniques
        if any(name.lower() in h or h in name.lower() for h in have):
            continue
        minutes = max(10, min(60, int(c.get("minutes") or 20)))
        s.add(Play(key=key, name=name, area=c.get("area") or "habits", source="research", status="proposed", card={
            "key": key, "name": name, "area": c.get("area") or "habits", "signal": "any", "apply": "small_task",
            "task": str(c.get("try_this") or name)[:160], "minutes": minutes, "what": str(c.get("what") or "")[:300],
            "why": str(c.get("why") or "")[:300], "evidence": "Found by research", "source_url": c["source_url"]}))
        added.append(name)
    if added:
        ai_log(s, "advised", "Found new techniques to try: " + "; ".join(added) + ". Approve the ones you like in your playbook.")
    s.flush()
    return {"proposed": added}
