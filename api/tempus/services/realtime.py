"""Phone -> PC in seconds: listen on Supabase Realtime for new rows in the phone's outbox and sync.

A small Phoenix-channel client over one websocket (join, heartbeat every 25 s, reconnect with backoff).
It waits for events instead of polling, starts with the API when the relay is configured and stops with
it, so nothing runs after `tempus down`. Off with TEMPUS_REALTIME=off; the 10-minute sync remains.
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
state = {"connected": False, "events": 0, "error": ""}


def start() -> None:
    from tempus import relay

    global _thread
    if os.environ.get("TEMPUS_REALTIME", "on") == "off" or not relay.enabled() or _thread is not None:
        return
    _stop.clear()
    _thread = threading.Thread(target=_run, name="tempus-realtime", daemon=True)
    _thread.start()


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
