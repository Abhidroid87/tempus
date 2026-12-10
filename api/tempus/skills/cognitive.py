"""Cognitive: how you actually work (energy by hour, pauses, focus pattern, ratings) and the plan style
it tunes (breaks, block length, daily focus cap). Its background check turns the day's insight into one
feedback note in your notifications, so feedback arrives in one place."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from tempus.models import AiActivity, ChatSession
from tempus.services.planner import now_local
from tempus.skills import Skill


def read(s: Session, cs: ChatSession) -> str:
    from tempus.services import daystyle, insights

    st = daystyle.get(s)
    lines = [f"HOW THEY WORK: breaks of {st.break_min} min between blocks, blocks up to {st.max_block_min} min, "
             f"daily focus target {st.focus_cap_min} min."]
    try:
        ins = insights.build(s)
        lines.append("Lately: " + ins["headline"])
        lines += [f"- {p['text']}" for p in ins["points"][:4]]
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lines)


def check(s: Session) -> dict:
    """Once a day: the most useful insight, as a feedback notification."""
    from tempus.services import insights
    from tempus.services.taskchat import log

    now = now_local()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if s.scalar(select(AiActivity).where(AiActivity.kind == "advised", AiActivity.created_at >= day0).limit(1)):
        return {"feedback": None}
    ins = insights.build(s)
    point = next((p for p in ins["points"] if p.get("kind") in ("friction", "energy", "plan", "trend")), None)
    text = ins["headline"] + (f" {point['text']}" if point else "")
    log(s, "advised", text)
    s.flush()
    return {"feedback": text}


SKILL = Skill("cognitive", "Cognitive", "energy by hour, pauses, focus pattern, ratings, plan style",
              "a daily feedback note in your notifications (plan-style changes come from your evening review)",
              read, check=check)
