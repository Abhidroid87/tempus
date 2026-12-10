"""Tempus keeps looking for new techniques to try, grounded in real sources, and you decide. It also
researches how to do a specific task well (for_task: tips with their sources, on the task page).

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


# What Tempus researches: your own topics first each week, then one of these fields in rotation.
FIELDS = [
    {"key": "habits", "name": "Behavioural science and habits", "query": "study habit formation cues routines rewards what works"},
    {"key": "procrastination", "name": "Procrastination and starting tasks", "query": "meta-analysis procrastination interventions that work"},
    {"key": "focus", "name": "Focus and attention", "query": "research deep work interruptions attention focus technique study"},
    {"key": "energy", "name": "Energy, sleep and daily rhythm", "query": "study chronotype energy time of day productivity sleep"},
    {"key": "motivation", "name": "Motivation and goal setting", "query": "research goal setting motivation follow through study"},
    {"key": "money", "name": "Behavioural economics and money", "query": "behavioral economics present bias mental accounting saving study"},
    {"key": "social", "name": "Social confidence and connection", "query": "study building social confidence small steps loneliness intervention"},
    {"key": "stress", "name": "Stress and recovery", "query": "research recovery from work stress rumination detachment study"},
    {"key": "learning", "name": "Learning and skill building", "query": "study spaced repetition deliberate practice learning faster"},
    {"key": "movement", "name": "Movement and the outdoors", "query": "study short walks nature exercise mood productivity"},
]
TASK_DAILY_LIMIT = 4
TASK_SCHEMA = {"type": "object", "properties": {"tips": {"type": "array", "items": {"type": "object", "properties": {
    "tip": {"type": "string"}, "source_url": {"type": "string"}}, "required": ["tip", "source_url"]}}}, "required": ["tips"]}
TASK_SYSTEM = """From search results only, give 1-3 practical tips for doing this specific task well, each backed by the
result it comes from (source_url = that exact URL). A tip is one sentence the person can act on today, and says
what the source found when it's a study. Skip anything vague, medical or unrelated. JSON only."""


def for_task(s: Session, t) -> dict:
    """Research how to do one task well (e.g. writing a paper, preparing a talk): tips with their sources, added
    to the task's suggestions. Needs the search engine; at most TASK_DAILY_LIMIT tasks a day."""
    from datetime import datetime, timezone

    from tempus.models import Task

    today = now_local().date().isoformat()
    done_today = sum(1 for x in s.scalars(select(Task).where(Task.status.not_in(("dropped",))))
                     if ((x.context or {}).get("_ai") or {}).get("research_on") == today)
    if done_today >= TASK_DAILY_LIMIT:
        return {"skipped": f"already researched {TASK_DAILY_LIMIT} tasks today"}
    q = f"evidence based tips how to {t.title[:100]}" + (f" ({t.notes[:80]})" if t.notes else "")
    try:
        found = search(q, limit=6)
    except (httpx.HTTPError, OSError) as e:
        return {"skipped": f"search engine not reachable ({e.__class__.__name__}); start it with: tempus up --research"}
    if not found:
        return {"tips": []}
    out = llm.complete_json("research_task", TASK_SYSTEM, f"Task: {t.title}\nTheir notes: {(t.notes or '-')[:400]}\n\nSearch results:\n"
                            + "\n".join(f"- {r['title']} | {r['url']} | {r['content']}" for r in found), TASK_SCHEMA, temperature=0.2)
    by_url = {r["url"]: r for r in found}
    tips = [{"tip": " ".join(str(x.get("tip") or "").split())[:300], "title": by_url[x["source_url"]]["title"], "url": x["source_url"]}
            for x in out.get("tips") or [] if x.get("source_url") in by_url and x.get("tip")][:3]  # only real pages
    ai = dict((t.context or {}).get("_ai") or {})
    ai.update(research=tips, research_on=today, research_at=datetime.now(timezone.utc).isoformat())
    t.context = {**(t.context or {}), "_ai": ai}
    s.flush()
    return {"tips": tips}


def task_detached(task_id: int) -> None:
    """Background research for a new long task (after the response; quietly skipped without the search engine)."""
    import os

    from tempus.db import SessionLocal
    from tempus.models import Task

    if os.environ.get("TEMPUS_RESEARCH", "on") == "off":
        return
    with SessionLocal() as s:
        t = s.get(Task, task_id)
        if t is None or t.estimate_min < 60 or ((t.context or {}).get("_ai") or {}).get("research") is not None:
            return
        try:
            if for_task(s, t).get("tips") is not None:
                s.commit()
                from tempus.services import live

                live.bump()
        except Exception as e:  # noqa: BLE001 - research is a bonus; never break anything
            log.info("task research skipped: %s", e)
            s.rollback()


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
    # then one field a week, in rotation (FIELDS): what studies say helps people work, live and spend well
    f = FIELDS[now_local().isocalendar().week % len(FIELDS)]
    qs.append(f["query"])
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
            "why": str(c.get("why") or "")[:300], "evidence": "Found by research", "source_url": c["source_url"],
            # the page itself (title and link from the search engine, not from the model)
            "references": [{"title": next(r["title"] for r in found if r["url"] == c["source_url"]), "url": c["source_url"],
                            "authors": "", "year": None, "venue": "web page found by search", "finding": str(c.get("why") or "")[:300]}]}))
        added.append(name)
    if added:
        ai_log(s, "advised", "Found new techniques to try: " + "; ".join(added) + ". Approve the ones you like in your playbook.")
    s.flush()
    return {"proposed": added}
