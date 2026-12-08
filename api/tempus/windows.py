"""Time windows ("evenings only on weekdays"): stored as JSON, typed as text, solved as datetimes.

Stored:  [{"days": [0, 1, 2, 3, 4], "start": "18:00", "end": "21:00"}]   (0 = Monday)
Typed:   "Mon-Fri 18:00-21:00; Sat 10:00-13:00"   or "any"
A window whose end is before its start runs past midnight (22:00-01:00).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ALIASES = {"weekdays": "mon-fri", "weekday": "mon-fri", "weekends": "sat-sun", "weekend": "sat-sun",
           "daily": "mon-sun", "every day": "mon-sun", "everyday": "mon-sun"}
PART_RE = re.compile(r"^\s*(?:(?P<days>[a-z ,\-]+?)\s+)?(?P<start>\d{1,2}(?::\d{2})?)\s*-\s*(?P<end>\d{1,2}(?::\d{2})?)\s*$")


class WindowError(ValueError):
    pass


def _hhmm(raw: str) -> str:
    h, _, m = raw.partition(":")
    hh, mm = int(h), int(m or 0)
    if not (0 <= hh <= 24 and 0 <= mm < 60) or (hh == 24 and mm):
        raise WindowError(f"bad time '{raw}'")
    return f"{hh:02d}:{mm:02d}"


def _days(raw: str | None) -> list[int]:
    if not raw:
        return list(range(7))
    raw = ALIASES.get(raw.strip(), raw.strip())
    out: set[int] = set()
    for piece in re.split(r"[,\s]+", raw):
        if not piece:
            continue
        a, _, b = piece.partition("-")
        try:
            i = DAYS.index(a[:3])
            j = DAYS.index(b[:3]) if b else i
        except ValueError as e:
            raise WindowError(f"unknown day '{piece}'") from e
        out.update(range(i, j + 1) if i <= j else [*range(i, 7), *range(0, j + 1)])
    return sorted(out)


def parse(text: str | None) -> list[dict] | None:
    """'Mon-Fri 18:00-21:00; Sat 10-13' -> stored form. Blank or 'any' -> None (no restriction)."""
    text = (text or "").strip().lower()
    if text in ("", "any", "anytime", "any time", "none"):
        return None
    out = []
    for part in re.split(r"[;\n]+", text):
        if not part.strip():
            continue
        m = PART_RE.match(part)
        if not m:
            raise WindowError(f"can't read '{part.strip()}'; use e.g. 'Mon-Fri 18:00-21:00'")
        out.append({"days": _days(m["days"]), "start": _hhmm(m["start"]), "end": _hhmm(m["end"])})
    return validate(out)


def _day(d: object) -> int:
    """Day as 0-6 or a name ("mon", "Tuesday"); the model is far more accurate with names."""
    if isinstance(d, str) and not d.strip().isdigit():
        return DAYS.index(d.strip().lower()[:3])
    i = int(d)
    if not 0 <= i <= 6:
        raise ValueError(d)
    return i


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def validate(windows: list[dict] | None) -> list[dict] | None:
    """Normalise model or client output; drop anything malformed rather than guess."""
    if not windows:
        return None
    clean = []
    for w in windows:
        try:
            days = sorted({_day(d) for d in w.get("days", range(7))})
            start, end = _hhmm(str(w["start"])), _hhmm(str(w["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if days and start != end:
            clean.append({"days": days, "start": start, "end": end})
    # "Daily 00:00-23:59" is the model's way of saying "any time": no restriction at all.
    def length(w: dict) -> int:  # minutes; an end at/before the start runs past midnight
        n = _minutes(w["end"]) - _minutes(w["start"])
        return n if n > 0 else n + 1440

    covered = {d for w in clean for d in w["days"] if length(w) >= 23 * 60}
    if covered == set(range(7)):
        return None
    return clean or None


def format(windows: list[dict] | None) -> str:  # noqa: A001 - mirrors parse()
    if not windows:
        return "any"
    parts = []
    for w in windows:
        d = w["days"]
        if d == list(range(7)):
            label = "Daily"
        elif d == list(range(5)):
            label = "Mon-Fri"
        elif d == [5, 6]:
            label = "Sat-Sun"
        elif len(d) > 1 and d == list(range(d[0], d[-1] + 1)):
            label = f"{DAYS[d[0]].title()}-{DAYS[d[-1]].title()}"
        else:
            label = ",".join(DAYS[i].title() for i in d)
        parts.append(f"{label} {w['start']}-{w['end']}")
    return "; ".join(parts)


def materialize(windows: list[dict] | None, first: date, last: date, zone: ZoneInfo) -> tuple | None:
    """Concrete (start, end) datetimes for every day in [first, last], for the solver."""
    if not windows:
        return None
    spans = []
    day = first - timedelta(days=1)  # a window from yesterday may run past midnight
    while day <= last:
        for w in windows:
            if day.weekday() in w["days"]:
                start = datetime.combine(day, time.fromisoformat(w["start"]), zone)
                end_t = w["end"]
                end = datetime.combine(day, time(0, 0) if end_t == "24:00" else time.fromisoformat(end_t), zone)
                if end <= start:
                    end += timedelta(days=1)
                spans.append((start, end))
        day += timedelta(days=1)
    return tuple(sorted(spans))
