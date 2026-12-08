"""Install Tempus colour groups into the vault's .obsidian/graph.json (run by `tempus graph`).

.obsidian is your Obsidian config, so this merges instead of overwriting: your own colour
groups and graph settings are kept, Tempus groups are put first (first match wins in
Obsidian), and running it twice changes nothing. Close and reopen Graph View afterwards;
Obsidian rewrites graph.json while the graph pane is open.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from tempus.config import settings

# Order matters: journals live under Goals/, Tier 1 tasks under Tasks/.
GROUPS = [
    ("path:Journal", "57B05E"),             # green   - your progress journals
    ("path:Goals", "E8A33D"),               # amber   - long-term goals
    ("path:Tasks tag:#tier/1", "F0703C"),   # orange  - Tier 1, hard deadline
    ("path:Tasks", "4C8BF5"),               # blue    - tasks
    ("path:Decisions", "A05EF0"),           # purple  - decisions / strategies
    ("path:Friction", "E5534B"),            # red     - recurring pause patterns
    ("path:Memory", "2BB5A0"),              # teal    - bi-temporal facts / entities
    ("path:Plans", "9AA0A6"),               # grey    - daily notes
]
DEFAULT_SEARCH = "-path:Templates -path:Inbox -file:README"
DEFAULTS = {
    "collapse-filter": False, "showTags": False, "showAttachments": False, "hideUnresolved": True,
    "showOrphans": False, "collapse-color-groups": False, "collapse-display": True, "showArrow": True,
    "textFadeMultiplier": 0, "nodeSizeMultiplier": 1.1, "lineSizeMultiplier": 1,
    "collapse-forces": True, "centerStrength": 0.5, "repelStrength": 12, "linkStrength": 1, "linkDistance": 180,
}


def merge(existing: dict) -> dict:
    ours = [{"query": q, "color": {"a": 1, "rgb": int(hex_, 16)}} for q, hex_ in GROUPS]
    managed = {q for q, _ in GROUPS}
    theirs = [g for g in existing.get("colorGroups", []) if g.get("query") not in managed]
    merged = {**DEFAULTS, **existing, "colorGroups": ours + theirs}
    if not existing.get("search"):
        merged["search"] = DEFAULT_SEARCH
    return merged


def install(vault: Path) -> Path:
    path = vault / ".obsidian" / "graph.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(path.read_text()) if path.exists() else {}
    path.write_text(json.dumps(merge(existing), indent=2) + "\n")
    return path


if __name__ == "__main__":
    target = install(Path(sys.argv[1]) if len(sys.argv) > 1 else settings().vault_path)
    print(f"Colour groups installed in {target}")
    for q, hex_ in GROUPS:
        print(f"  #{hex_}  {q}")
