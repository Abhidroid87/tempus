"""Life areas give every task and goal a colour and a generated cover in the UI. The model suggests
one when it drafts something; otherwise `guess()` reads the title, and you can always change it."""
from __future__ import annotations

import re

AREAS = ("work", "learning", "health", "home", "money", "people", "other")

_WORDS = {
    "learning": r"learn|course|study|lesson|practi[cs]e|read(ing)? (a |the )?book|chapter|language|spanish|french|"
                r"german|japanese|guitar|piano|violin|drawing|exam|tutorial|class\b|lecture",
    "health": r"gym|run\b|running|walk|yoga|workout|exercise|stretch|swim|cycl|sleep|doctor|dentist|meditat|"
              r"physio|steps|diet|meal prep",
    "money": r"bill|bank|tax|invoice|budget|rent|pay\b|payment|salary|savings?|invest|loan|insurance|expense",
    "home": r"clean|laundry|groceries|grocery|cook|dishes|repair|fix the|plumber|garden|chores?|errand|tidy|"
            r"passport|renew|vacuum|shopping",
    "people": r"call (mom|dad|mum|grand)|mom\b|dad\b|mum\b|friend|family|birthday|wedding|date night|visit|"
              r"catch up|dinner with|meet (up )?with",
    "work": r"report|client|meeting|email|deploy|code|coding|refactor|review|deck|proposal|project|ship|release|"
            r"pr\b|bug|design|spec|presentation|interview|standup|sprint|portfolio",
}


def guess(title: str, fallback: str | None = None) -> str:
    t = (title or "").lower()
    for area, pattern in _WORDS.items():
        if re.search(pattern, t):
            return area
    return fallback if fallback in AREAS else "other"
