"""Actual lane: ActivityWatch's own query language, de-noised for a day ribbon.

Same pattern as aw-webui's canonical events: window events are intersected with not-AFK
time, so only time you were really at the PC counts. Adjacent events of the same app are
merged and blips under a minute dropped, so a whole day is a few dozen bars, not thousands.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import httpx

from tempus.config import settings

QUERY = [
    'afk = flood(query_bucket(find_bucket("aw-watcher-afk_")));',
    'win = flood(query_bucket(find_bucket("aw-watcher-window_")));',
    'win = filter_period_intersect(win, filter_keyvals(afk, "status", ["not-afk"]));',
    'RETURN = {"window": win, "afk": filter_keyvals(afk, "status", ["afk"])};',
]
MERGE_GAP_S, MIN_EVENT_S, MIN_AFK_S = 60, 60, 300


def _events(raw: list[dict], label: str) -> list[dict]:
    out = []
    for e in raw:
        start = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00"))
        out.append({"start": start, "end": start + timedelta(seconds=float(e["duration"])),
                    "app": e["data"].get(label) or e["data"].get("app") or "?", "title": e["data"].get("title", "")})
    return sorted(out, key=lambda x: x["start"])


def merge(events: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for e in events:
        if merged and merged[-1]["app"] == e["app"] and (e["start"] - merged[-1]["end"]).total_seconds() <= MERGE_GAP_S:
            last = merged[-1]
            last["end"] = max(last["end"], e["end"])
            last["titles"][e["title"]] = last["titles"].get(e["title"], 0) + (e["end"] - e["start"]).total_seconds()
        else:
            merged.append({**e, "titles": {e["title"]: (e["end"] - e["start"]).total_seconds()}})
    return [{"start_at": m["start"].isoformat(), "end_at": m["end"].isoformat(), "app": m["app"],
             "title": max(m["titles"], key=m["titles"].get)[:120]}
            for m in merged if (m["end"] - m["start"]).total_seconds() >= MIN_EVENT_S]


def day(d: date) -> dict:
    zone = settings().zone
    start = datetime.combine(d, time(0, 0), zone)
    period = f"{start.isoformat()}/{(start + timedelta(days=1)).isoformat()}"
    try:
        r = httpx.post(f"{settings().activitywatch_url}/api/0/query/", json={"query": QUERY, "timeperiods": [period]},
                       headers={"Host": "localhost:5600"}, timeout=15)
        r.raise_for_status()
        result = r.json()[0]
    except (httpx.HTTPError, IndexError, KeyError, ValueError) as e:
        return {"available": False, "reason": f"ActivityWatch not reachable ({type(e).__name__}); "
                "it is started by `tempus up` when installed", "events": [], "afk": []}
    afk = [{"start_at": a["start"].isoformat(), "end_at": a["end"].isoformat()}
           for a in _events(result.get("afk", []), "status") if (a["end"] - a["start"]).total_seconds() >= MIN_AFK_S]
    return {"available": True, "events": merge(_events(result.get("window", []), "app")), "afk": afk}
