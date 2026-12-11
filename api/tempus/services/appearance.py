"""How Tempus looks, chosen on the PC and followed by the phone (mirrored as sync_state "appearance").

Always dark. The accent is one colour (a preset or any hex); text on it is picked for contrast. The sky
location places the sun and moon on the dashboard dome (and the phone's Home dome).
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from tempus.models import AppSetting

KEY = "appearance"
PRESETS = {
    "white": "#ededed", "mint": "#93fdb5", "blue": "#4daaff", "violet": "#9e8cfc", "cyan": "#8ae8ff",
    "yellow": "#ffef5c", "coral": "#f16153", "pink": "#ff639c", "orange": "#ffa55c", "lime": "#c4f042",
}
DEFAULT = {"accent": PRESETS["white"], "sky": None}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def on_accent(hex_color: str) -> str:
    """Black or white text, whichever reads better on the accent."""
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#0a0a0a" if lum > 0.45 else "#ffffff"


def get(s: Session) -> dict:
    row = s.get(AppSetting, KEY)
    v = {**DEFAULT, **(row.value if row else {})}
    return {**v, "on_accent": on_accent(v["accent"]), "presets": PRESETS}


def save(s: Session, accent: str | None = None, sky: dict | None = None, clear_sky: bool = False) -> dict:
    row = s.get(AppSetting, KEY) or AppSetting(key=KEY, value={})
    v = dict(row.value or {})
    if accent is not None:
        accent = PRESETS.get(accent, accent)
        if not _HEX.match(accent):
            raise ValueError("accent must be a preset name or #rrggbb")
        v["accent"] = accent.lower()
    if clear_sky:
        v["sky"] = None
    elif sky is not None:
        lat, lon = float(sky["lat"]), float(sky["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("lat must be -90..90 and lon -180..180")
        v["sky"] = {"lat": round(lat, 2), "lon": round(lon, 2)}
    row.value = v
    s.add(row)
    s.flush()
    return get(s)


def mirror(s: Session) -> dict:
    """What the phone needs (no preset list)."""
    a = get(s)
    return {"accent": a["accent"], "on_accent": a["on_accent"], "sky": a["sky"]}
