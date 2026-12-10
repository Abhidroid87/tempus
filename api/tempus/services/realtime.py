"""Phone -> PC in seconds, two ways so it can't silently stop:

- Realtime: a small Phoenix-channel client over one websocket listens for new rows in the phone's
  outbox (join, heartbeat every 25 s, reconnect with backoff).
- Watch: a tiny check of the outbox for anything pending (one indexed REST request returning at most one
  id): every 15 s while Realtime isn't connected (e.g. a secret key Realtime won't accept), every 60 s as a
  safety net while it is. Anything pending triggers the same sync.
Both start with the API when the relay is configured and stop with it, so nothing runs after `tempus down`
(owner-approved exception to the no-polling rule, 2026-12-11). TEMPUS_REALTIME=off disables both; the
10-minute n8n sync remains.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

log = logging.getLogger(__name__)
TABLE = "tempus_mobile_outbox"
HEARTBEAT_S = 25

_stop = threading.Event()
_thread: threading.Thread | None = None
_watch: threading.Thread | None = None
state = {"connected": False, "events": 0, "error": "", "watch_hits": 0, "last_check": None}
WATCH_FAST_S, WATCH_SLOW_S = 15, 60


def mode() -> str:
    """How the PC hears the phone right now (shown on the phone): realtime | watching | off."""
    if _thread is None:
        return "off"
    return "realtime" if state["connected"] else "watching"


def start() -> None:
    from tempus import relay

    global _thread, _watch
    if os.environ.get("TEMPUS_REALTIME", "on") == "off" or not relay.enabled() or _thread is not None:
        return
    _stop.clear()
    _thread = threading.Thread(target=_run, name="tempus-realtime", daemon=True)
    _thread.start()
    _watch = threading.Thread(target=_watch_outbox, name="tempus-outbox-watch", daemon=True)
    _watch.start()


def _watch_outbox() -> None:
    from datetime import datetime, timezone

    from tempus import relay
    from tempus.services import live

    rest = None
    while not _stop.is_set():
        try:
            rest = rest or relay.Rest()
            rows = rest.select("tempus_mobile_outbox", select="id", status="eq.pending", limit="1")
            state["last_check"] = datetime.now(timezone.utc).isoformat()
            if rows:
                state["watch_hits"] += 1
                live.schedule_sync(0.5)
        except Exception as e:  # noqa: BLE001 - offline: try again on the next tick
            state["error"] = f"watch: {str(e)[:150]}"
            rest = None
        _stop.wait(WATCH_SLOW_S if state["connected"] else WATCH_FAST_S)


def stop() -> None:
    _stop.set()


def _url() -> tuple[str, str]:
    from tempus.config import settings

    cfg = settings()
    base = cfg.supabase_url.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
    return f"{base}/realtime/v1/websocket?apikey={cfg.supabase_service_key}&vsn=1.0.0", cfg.supabase_service_key


def _run() -> None:
    from websockets.sync.client import connect

    from tempus.services import live

    backoff = 5
    while not _stop.is_set():
        url, key = _url()
        try:
            with connect(url, open_timeout=15, close_timeout=5) as ws:
                ws.send(json.dumps({"topic": f"realtime:{TABLE}", "event": "phx_join", "ref": "1", "payload": {
                    "config": {"postgres_changes": [{"event": "INSERT", "schema": "public", "table": TABLE}]},
                    "access_token": key}}))
                state.update(connected=True, error="")
                backoff, last, ref = 5, time.monotonic(), 1
                while not _stop.is_set():
                    try:
                        raw = ws.recv(timeout=HEARTBEAT_S)
                    except TimeoutError:
                        raw = None
                    if time.monotonic() - last >= HEARTBEAT_S:
                        ref += 1
                        ws.send(json.dumps({"topic": "phoenix", "event": "heartbeat", "payload": {}, "ref": str(ref)}))
                        last = time.monotonic()
                    if raw and '"postgres_changes"' in raw:
                        state["events"] += 1
                        live.schedule_sync(1.0)
        except Exception as e:  # noqa: BLE001 - offline, key without realtime access, ...: back off and retry
            state.update(connected=False, error=str(e)[:200])
            log.info("realtime listener: %s (retry in %ss)", e, backoff)
            _stop.wait(backoff)
            backoff = min(300, backoff * 2)
    state["connected"] = False
