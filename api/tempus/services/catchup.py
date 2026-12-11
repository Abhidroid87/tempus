"""When the PC comes back after being off: settle what happened in between, then plan forward.

1. pull everything the phone recorded meanwhile (starts, pauses, completions, chat, new tasks): they carry
   their real times, so work you did on the phone counts
2. close out what passed: unfinished task blocks become "missed" (their minutes stay on the task),
   routines count as done
3. re-plan from now, and push the result to the phone
4. one note in your notifications: "While your PC was off (since …): 3 done on the phone, 2 missed; re-planned."
Runs at API start-up (in the background) and on POST /v1/catchup.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select

log = logging.getLogger(__name__)
QUIET_GAP = timedelta(minutes=20)  # shorter than this isn't "being away"


def run() -> dict:
    import os

    if os.environ.get("TEMPUS_CATCHUP", "on") == "off":
        return {"skipped": True}
    from tempus import relay
    from tempus.db import SessionLocal
    from tempus.models import Block, PlanVersion
    from tempus.services.planner import now_local, replan
    from tempus.services.review import close_out_past
    from tempus.services.taskchat import log as ai_log

    out: dict = {}
    with SessionLocal() as s:  # when the PC last planned = when it was last on (read before syncing re-plans)
        since = s.scalar(select(func.max(PlanVersion.created_at)))
    if relay.enabled():
        from tempus.services import live

        out["sync"] = bool(live.sync_now())  # phone ops recorded while the PC was off
    with SessionLocal() as s:  # one chat per piece of work (older builds could make two)
        from tempus.services.agent import merge_duplicate_chats

        if (n := merge_duplicate_chats(s)):
            out["merged_chats"] = n
            s.commit()
    with SessionLocal() as s:
        now = now_local()
        if since is None or now - since < QUIET_GAP:
            return {**out, "away": False}
        done = s.scalar(select(func.count()).select_from(Block).where(
            Block.status == "done", Block.task_id.is_not(None), Block.end_at > since, Block.end_at <= now)) or 0
        closed = close_out_past(s, now)
        replan(s, trigger="manual", reason=f"catch-up after being off since {since:%a %H:%M}")
        hours = int((now - since).total_seconds() // 3600)
        if done or closed["missed"]:
            ai_log(s, "planned", f"While your PC was off ({hours} h, since {since:%a %H:%M}): {done} block(s) done on your phone, "
                                 f"{closed['missed']} missed. Re-planned the rest from now.")
        s.commit()
        out.update(away=True, since=since.isoformat(), done=done, **closed)
    from tempus.services import live

    live.bump()  # dashboards refresh and the phone gets the new plan
    log.info("catch-up: %s", out)
    return out
