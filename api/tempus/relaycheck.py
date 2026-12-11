"""`tempus relay check`: walk the phone <-> PC chain link by link and say exactly which one is broken.

Each step is {name, ok, detail, fix}. Nothing here changes your data (the one probe row in the outbox is
written as already rejected and deleted straight away).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

EXPECTED = {  # table -> columns this PC sends or the phone reads (newest first)
    "tempus_tasks": ["id", "ai"], "tempus_chat": ["id", "session_id", "client_key"], "tempus_chat_sessions": ["id", "client_key", "focus_slug"],
    "tempus_money": ["id"], "tempus_sync_state": ["key"], "tempus_mobile_outbox": ["id", "op", "status", "result"],
}


def run() -> dict:
    from tempus import relay
    from tempus.config import settings
    from tempus.db import SessionLocal
    from tempus.models import RelayOp
    from tempus.services import realtime

    steps: list[dict] = []

    def step(name: str, ok: bool, detail: str = "", fix: str = "") -> bool:
        steps.append({"name": name, "ok": ok, "detail": detail, "fix": "" if ok else fix})
        return ok

    if not step("Relay configured", relay.enabled(), "", "Run: tempus supabase setup"):
        return {"ok": False, "steps": steps}
    key = settings().supabase_service_key or ""
    try:
        rest = relay.Rest()
        rest.select("tempus_sync_state", select="key", limit="1")
        step("Supabase reachable", True, f"{settings().supabase_url} (key type: {'legacy JWT' if key.startswith('eyJ') else 'sb_secret'})")
    except Exception as e:  # noqa: BLE001
        step("Supabase reachable", False, str(e)[:300], "Check SUPABASE_URL / SUPABASE_SERVICE_KEY in .env (tempus supabase key), and the internet")
        return {"ok": False, "steps": steps}
    behind = []
    for table, cols in EXPECTED.items():
        try:
            rest.select(table, select=",".join(cols), limit="1")
        except Exception as e:  # noqa: BLE001
            behind.append(f"{table}: {str(e)[:160]}")
    step("Supabase has this version's tables", not behind, "; ".join(behind) or "all present", "Run: tempus supabase push")
    try:
        owners = rest.select("tempus_owner", select="user_id")
        try:
            who = ", ".join(relay.phone_logins())
        except Exception:  # noqa: BLE001
            who = f"{len(owners)} owner(s)"
        step("Phone login allowed (owner)", bool(owners), who, "Run: tempus phone password YOUR_EMAIL (creates the login and allows it)")
    except Exception as e:  # noqa: BLE001
        step("Phone login allowed (owner)", False, str(e)[:200], "Run: tempus supabase push, then tempus supabase owner YOUR_PHONE_EMAIL")
    probe = str(uuid.uuid4())
    try:  # does the outbox accept the assistant's ops? (written as already rejected, then deleted)
        rest.upsert("tempus_mobile_outbox", [{"id": probe, "op": "assistant.message", "payload": {"check": True}, "device": "relay-check",
                                              "status": "rejected", "result": {"error": "relay check probe"}}], "id")
        rest.http.delete("/tempus_mobile_outbox", params={"id": f"eq.{probe}"})
        step("Outbox accepts chat from the phone", True)
    except Exception as e:  # noqa: BLE001
        step("Outbox accepts chat from the phone", False, str(e)[:240], "Run: tempus supabase push (the outbox doesn't know the new ops)")
    try:
        rows = rest.select("tempus_mobile_outbox", select="id,op,status,created_at,result,device", order="created_at.desc", limit="8")
        rows = [r for r in rows if r.get("device") != "relay-check"]
        pending = [r for r in rows if r["status"] == "pending"]
        last = rows[0] if rows else None
        detail = (f"last from phone: {last['op']} at {last['created_at'][:19]} → {last['status']}"
                  + (f" ({(last.get('result') or {}).get('error', '')[:120]})" if last and last["status"] == "rejected" else "")) if last else \
            "nothing has ever arrived from the phone"
        step("Phone messages reach Supabase", bool(rows), detail,
             "On the phone: Settings → Connection check (is it signed in? does it show a sync error?)")
        if pending:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(pending[-1]["created_at"].replace("Z", "+00:00"))).total_seconds()
            step("PC picks them up", age < 120, f"{len(pending)} waiting, oldest {int(age // 60)} min",
                 "The PC isn't processing them: is tempus up running? See 'PC listening' below")
    except Exception as e:  # noqa: BLE001
        step("Phone messages reach Supabase", False, str(e)[:200], "Run: tempus supabase push")
    with SessionLocal() as s:
        done = list(s.scalars(select(RelayOp).order_by(RelayOp.processed_at.desc()).limit(5)))
        step("PC processed phone messages", bool(done), "; ".join(
            f"{o.op} → {o.status}" + (f" ({(o.result or {}).get('error', '')[:100]})" if o.status == "rejected" else "") for o in done)
            or "none yet", "Run: tempus sync, then this check again")
    step("PC listening for the phone", realtime.mode() != "off",
         f"{realtime.mode()} · {realtime.state.get('error') or 'no errors'}", "Restart Tempus (tempus down && tempus up)")
    try:
        r = httpx.get(f"{settings().ollama_url}/api/tags", timeout=5)
        names = [m["name"] for m in r.json().get("models", [])]
        step("Local model answers", settings().ollama_model in names or any(n.startswith(settings().ollama_model) for n in names),
             f"{settings().ollama_model} {'found' if names else 'not found'}", f"Run: tempus model {settings().ollama_model}")
    except Exception as e:  # noqa: BLE001
        step("Local model answers", False, str(e)[:160], "Ollama isn't running: tempus up starts it")
    return {"ok": all(x["ok"] for x in steps), "steps": steps}
