"""Who you are: a one-time interview plus an "About me" document the assistant keeps up to date.

- The interview (asked once, on the Profile page, never in chat) is condensed by the model into a
  structured summary; its availability is the default window for new work.
- The "About me" document (`profile.doc`, Markdown, fixed sections) is what every prompt reads. It starts
  from the interview; afterwards the assistant adds what it learns in conversations (interests, what you
  want, preferences and rules, people) via `remember()`, one short line per fact, skipping near-duplicates.
  You can edit it freely on the Profile page; the nightly review compacts it when it grows too long.
  It is projected to the vault as Profile.md so you can also read it in Obsidian.
"""
from __future__ import annotations

from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from tempus import llm, vault
from tempus import windows as tw
from tempus.models import Profile  # noqa: F401  (re-exported for routes)

QUESTIONS = [
    {"key": "doing", "question": "What are you doing these days? Work, study, side projects: whatever takes your time."},
    {"key": "want", "question": "What do you want to achieve in the next 6-12 months? Name 1-3 things."},
    {"key": "why", "question": "Why do those matter to you? What changes in your life if you get there?"},
    {"key": "work_style", "question": "How do you like to work? Long deep sessions or short sprints? Strict plans or flexible?"},
    {"key": "energy", "question": "When are you sharpest, and when do you usually run out of steam?"},
    {"key": "availability", "question": "When can Tempus schedule your own work? (e.g. 'weekdays after 6pm, weekends mornings')"},
    {"key": "pitfalls", "question": "What usually derails you? (phone, tiredness, over-planning, unclear next step, ...)"},
]

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "identity": {"type": "string"},
        "current_focus": {"type": "array", "items": {"type": "string"}},
        "aspirations": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "why": {"type": "string"}}, "required": ["title", "why"]}},
        "work_style": {"type": "string", "enum": ["deep_focus", "lenient", "mixed"]},
        "preferred_block_min": {"type": "integer"},
        "peak_hours": {"type": "string"},
        "low_hours": {"type": "string"},
        "availability": {"type": "array", "items": {"type": "object", "properties": {
            "days": {"type": "array", "items": {"type": "string", "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}},
            "start": {"type": "string"}, "end": {"type": "string"}}, "required": ["days", "start", "end"]}},
        "pitfalls": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["identity", "current_focus", "aspirations", "work_style", "preferred_block_min", "peak_hours",
                 "low_hours", "availability", "pitfalls"],
}
SUMMARY_SYSTEM = """Condense a person's answers about themselves into a planning profile. Use only what they said;
leave a field empty ("" or []) rather than guess. identity: one sentence in second person ("You are ...").
aspirations: their 1-3 goals with their own reason. preferred_block_min: minutes per focused session they
prefer (25-120; 50 if unstated). peak_hours/low_hours: short phrases like "07:00-11:00". availability uses
mon..sun and 24h HH:MM ("evenings" = 18:00-22:00, "mornings" = 07:00-12:00, "weekdays" = mon-fri). JSON only."""


SECTIONS = ["Who I am", "What I'm working on", "What I want", "Interests", "How I work",
            "Preferences and rules", "What derails me", "People and commitments", "Notes"]
CONTEXT_CHARS = 2400   # what goes into each prompt
COMPACT_CHARS = 4000   # nightly review condenses the document above this


def get(s: Session) -> Profile:
    p = s.get(Profile, 1)
    if p is None:
        p = Profile(id=1, answers={}, summary={})
        s.add(p)
        s.flush()
    if not (p.doc or "").strip() and p.summary and not p.summary.get("pending"):
        p.doc = merge_summary("", p.summary, p.answers or {})  # profiles from before the document existed
        s.flush()
    return p


def save_answers(s: Session, answers: dict[str, str]) -> Profile:
    p = get(s)
    p.answers = {**(p.answers or {}), **{k: v.strip() for k, v in answers.items() if v and v.strip()}}
    fixed = {q["key"] for q in QUESTIONS}
    if any(k not in fixed for k in p.answers):  # adaptive interview transcript ("question → answer")
        text = "\n".join(f"Q/A: {v}" for v in p.answers.values())
    else:
        text = "\n".join(f"Q: {q['question']}\nA: {p.answers.get(q['key'], '(no answer)')}" for q in QUESTIONS)
    try:
        summary = llm.complete_json("profile_summary", SUMMARY_SYSTEM, text, SUMMARY_SCHEMA)
        summary["availability"] = tw.validate(summary.get("availability")) or []
        summary["availability_text"] = tw.format(summary["availability"] or None)
        summary["preferred_block_min"] = min(120, max(25, int(summary.get("preferred_block_min") or 50)))
    except llm.LlmUnavailable:
        summary = {**(p.summary or {}), "pending": True}  # answers are kept; summarised on the next save
    p.summary = summary
    p.interview_done = p.interview_done or not summary.get("pending")
    if not summary.get("pending"):
        p.doc = merge_summary(p.doc or "", summary, p.answers or {})
    s.flush()
    project(s, p)
    return p


def availability(s: Session) -> str | None:
    """Your usual hours as window text ("Mon-Fri 18:30-21:30"), the default for new work."""
    p = s.get(Profile, 1)
    text = (p.summary or {}).get("availability_text") if p else None
    return text if text and text != "any" else None


def context(s: Session) -> str:
    """Profile block for prompts ('' when there is nothing yet): the About me document when there is one."""
    p = get(s) if s.get(Profile, 1) is not None else None
    if p is not None and (p.doc or "").strip():
        body = "\n".join(line for line in _nonempty(p.doc).splitlines() if not line.startswith("# "))
        if len(body) > CONTEXT_CHARS:
            body = body[:CONTEXT_CHARS].rsplit("\n", 1)[0] + "\n(…)"
        return "About the person (their profile, in their own terms):\n" + body
    if p is None or not p.summary or p.summary.get("pending"):
        return ""
    sm = p.summary
    lines = [f"About the person: {sm.get('identity', '')}"]
    if sm.get("aspirations"):
        lines.append("They want: " + "; ".join(f"{a['title']} (because {a['why']})" for a in sm["aspirations"]))
    if sm.get("work_style"):
        lines.append(f"Work style: {sm['work_style'].replace('_', ' ')}, sessions of ~{sm.get('preferred_block_min', 50)} min;"
                     f" sharpest {sm.get('peak_hours') or 'unknown'}, low {sm.get('low_hours') or 'unknown'}.")
    if sm.get("availability_text") and sm["availability_text"] != "any":
        lines.append(f"Usually available for own work: {sm['availability_text']}.")
    if sm.get("pitfalls"):
        lines.append("What derails them: " + ", ".join(sm["pitfalls"]) + ".")
    return "\n".join(lines)


# ---------------------------------------------------------------- the About me document
def _sections(doc: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k in SECTIONS}
    cur = None
    for line in (doc or "").splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            out.setdefault(cur, [])
        elif cur and line.strip():
            out[cur].append(line.rstrip())
    return out


def _render(sec: dict[str, list[str]]) -> str:
    parts = ["# About me", ""]
    for k, lines in sec.items():
        parts += [f"## {k}", *(lines or []), ""]
    return "\n".join(parts).rstrip() + "\n"


def _nonempty(doc: str) -> str:
    """The document without empty sections (for prompts)."""
    return _render({k: v for k, v in _sections(doc).items() if v})


def _section_for(name: str) -> str:
    """Map whatever section name the model used onto ours."""
    name = (name or "").strip().lower()
    best = max(SECTIONS, key=lambda k: SequenceMatcher(None, name, k.lower()).ratio())
    return best if SequenceMatcher(None, name, best.lower()).ratio() >= 0.5 else "Notes"


def _seen(lines: list[str], fact: str) -> bool:
    f = fact.lower().strip(" .-")
    return any(SequenceMatcher(None, f, x.lower().strip(" .-*")).ratio() >= 0.8 or f in x.lower() for x in lines)


def remember(s: Session, facts: list[dict], source: str = "chat") -> list[str]:
    """Add facts ({section, fact}) to the About me document; returns the ones that were new."""
    p = get(s)
    sec = _sections(p.doc or "")
    added = []
    for f in facts or []:
        text = " ".join(str(f.get("fact") or "").split())[:200]
        if len(text) < 4:
            continue
        k = _section_for(str(f.get("section") or ""))
        if _seen(sum(sec.values(), []), text):
            continue
        sec.setdefault(k, []).append(f"- {text}")
        added.append(f"{k}: {text}")
    if added:
        p.doc = _render(sec)
        from tempus.services.taskchat import log

        for a in added:
            log(s, "learned", f"About you ({source}): {a}")
        s.flush()
        project(s, p)
    return added


def set_doc(s: Session, text: str) -> Profile:
    """Your own edit of the document wins as-is (headings you add are kept)."""
    p = get(s)
    p.doc = text.strip() + "\n"
    s.flush()
    project(s, p)
    return p


def merge_summary(doc: str, sm: dict, answers: dict) -> str:
    """Fold the interview's summary into the document (new lines only; your edits stay)."""
    sec = _sections(doc)
    adds = {
        "Who I am": [sm.get("identity", "")],
        "What I'm working on": list(sm.get("current_focus") or []),
        "What I want": [f"{a['title']} (because {a['why']})" if a.get("why") else a["title"] for a in sm.get("aspirations") or []],
        "How I work": [x for x in (
            f"Prefers {sm['work_style'].replace('_', ' ')} work in sessions of about {sm.get('preferred_block_min', 50)} min" if sm.get("work_style") else "",
            f"Sharpest {sm['peak_hours']}" if sm.get("peak_hours") and sm["peak_hours"] != "anytime" else "",
            f"Low energy {sm['low_hours']}" if sm.get("low_hours") and sm["low_hours"] != "anytime" else "",
            f"Free for own work {sm['availability_text']}" if sm.get("availability_text") not in (None, "", "any") else "")],
        "What derails me": list(sm.get("pitfalls") or []),
    }
    for k, items in adds.items():
        for x in items:
            x = " ".join(str(x).split())
            if x and not _seen(sum(sec.values(), []), x):
                sec.setdefault(k, []).append(f"- {x}")
    return _render(sec)


COMPACT_SCHEMA = {"type": "object", "properties": {"doc": {"type": "string"}}, "required": ["doc"]}
COMPACT_SYSTEM = """Condense a person's profile document. Keep the same Markdown headings (## ...) and
bullet style. Merge duplicates, drop outdated or contradicted lines (the later line wins), keep every
distinct fact, preference, rule and goal. Never invent anything. Under 3000 characters. JSON only."""


def compact(s: Session) -> bool:
    """Nightly: condense the document when it has grown too long (model rewrite; headings kept)."""
    p = s.get(Profile, 1)
    if p is None or len(p.doc or "") <= COMPACT_CHARS:
        return False
    out = llm.complete_json("profile_compact", COMPACT_SYSTEM, p.doc, COMPACT_SCHEMA, temperature=0.1)
    new = (out.get("doc") or "").strip()
    if len(new) < 200 or "## " not in new:  # a bad rewrite never replaces your document
        return False
    p.doc = _render(_sections(new))
    s.flush()
    project(s, p)
    return True


def project(s: Session, p: Profile) -> None:
    if (p.doc or "").strip():
        try:
            vault.write_generated(s, "Profile.md", "profile", "1", {"type": "profile", "tags": ["tempus/profile"]},
                                  _nonempty(p.doc))
        except OSError:
            pass
        return
    sm = p.summary or {}
    body = ["# Profile", "", sm.get("identity", "_Not summarised yet._"), ""]
    if sm.get("aspirations"):
        body += ["## What you want", *[f"- **{a['title']}**: {a['why']}" for a in sm["aspirations"]], ""]
    if sm.get("work_style"):
        body += ["## How you work", f"- Style: {sm['work_style'].replace('_', ' ')} · sessions ~{sm.get('preferred_block_min')} min",
                 f"- Sharpest: {sm.get('peak_hours') or '—'} · Low: {sm.get('low_hours') or '—'}",
                 f"- Available: {sm.get('availability_text', 'any')}", ""]
    if sm.get("pitfalls"):
        body += ["## What derails you", *[f"- {x}" for x in sm["pitfalls"]], ""]
    body += ["## In your words", *[f"- {v}" for v in (p.answers or {}).values()]]
    try:
        vault.write_generated(s, "Profile.md", "profile", "1", {"type": "profile", "tags": ["tempus/profile"]}, "\n".join(body))
    except OSError:
        pass


def reset(s: Session) -> None:
    """Forget the profile (answers + summary); Profile.md is rewritten as empty."""
    p = s.get(Profile, 1)
    if p is not None:
        s.delete(p)
        s.flush()
    try:
        vault.write_generated(s, "Profile.md", "profile", "1", {"type": "profile", "tags": ["tempus/profile"]},
                              "# Profile\n\n_Reset. Tell Tempus about yourself again in Chat._")
    except OSError:
        pass


NEXT_SCHEMA = {"type": "object", "properties": {"done": {"type": "boolean"}, "question": {"type": "string"}},
               "required": ["done", "question"]}
NEXT_SYSTEM = """You are getting to know someone so you can plan their days well. Ask ONE short, natural,
friendly question at a time, building on what they just said (follow up when an answer is vague or
interesting). Over the conversation, learn: what they do, what they want to achieve and why it matters,
how and when they work best (energy), when they are free for their own work, and what derails them.
Never ask about something they already told you. When you know enough to plan for them (usually 5-8
questions), set done=true and question="". JSON only."""
MAX_TURNS = 10


def next_question(s: Session, transcript: list[dict]) -> dict:
    """The model decides the next interview question from the conversation so far."""
    if len(transcript) >= MAX_TURNS:
        return {"done": True, "question": ""}
    convo = "\n".join(f"Q: {t['q']}\nA: {t['a']}" for t in transcript) or "(no answers yet)"
    try:
        out = llm.complete_json("profile_next", NEXT_SYSTEM, f"Conversation so far:\n{convo}", NEXT_SCHEMA, temperature=0.3)
    except llm.LlmUnavailable:  # offline: fall back to the fixed questions, in order
        asked = {t["q"] for t in transcript}
        q = next((x["question"] for x in QUESTIONS if x["question"] not in asked), None)
        return {"done": q is None, "question": q or "", "offline": True}
    return {"done": bool(out.get("done")) or not out.get("question"), "question": (out.get("question") or "").strip()}


def save_transcript(s: Session, transcript: list[dict]) -> Profile:
    """Store the conversation (in your words) and summarise it for the planner."""
    return save_answers(s, {f"q{i + 1}": f"{t['q']} → {t['a']}" for i, t in enumerate(transcript)})
