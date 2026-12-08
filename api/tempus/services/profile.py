"""Who you are, in your words: a short onboarding interview the planner reads before it plans.

The questions are fixed (so they're always the same, honest prompts); the local model only
condenses your answers into a structured summary. That summary is prepended to every planning
prompt (plan drafts, chat routing, goal alignment, nightly practice) and projected to the
vault as Profile.md so you can read and correct what Tempus believes about you.
"""
from __future__ import annotations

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


def get(s: Session) -> Profile:
    p = s.get(Profile, 1)
    if p is None:
        p = Profile(id=1, answers={}, summary={})
        s.add(p)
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
    s.flush()
    project(s, p)
    return p


def availability(s: Session) -> str | None:
    """Your usual hours as window text ("Mon-Fri 18:30-21:30"), the default for new work."""
    p = s.get(Profile, 1)
    text = (p.summary or {}).get("availability_text") if p else None
    return text if text and text != "any" else None


def context(s: Session) -> str:
    """Short profile block for prompts ('' when there is no profile yet)."""
    p = s.get(Profile, 1)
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


def project(s: Session, p: Profile) -> None:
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
