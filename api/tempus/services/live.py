"""Live updates, so every screen and device shows the same thing without waiting for a timer.

- Any change made through the API bumps a version number (middleware in main.py). Open dashboards
  listen on /v1/events and refresh when it moves.
- The same bump pushes to the phone's mirror (Supabase) a few seconds later, debounced so a burst of
  edits is one sync. The push also pulls anything the phone queued, so it works in both directions.
- Phone -> PC without waiting: `realtime.py` listens for new phone outbox rows and triggers the same sync.
The 10-minute n8n sync stays as the safety net. Everything lives inside the API process, so nothing runs
after `tempus down`.
"""
from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)
PUSH_DELAY_S = 3.0

_version = 0
_cond = threading.Condition()
_timer: threading.Timer | None = None
_timer_lock = threading.Lock()
_sync_lock = threading.Lock()


def version() -> int:
    return _version


def bump(push: bool = True) -> int:
    """Something changed: wake the dashboards and (soon) push to the phone."""
    global _version
    with _cond:
        _version += 1
        _cond.notify_all()
    if push:
        schedule_sync()
    return _version


def wait(after: int, timeout: float) -> int:
    """Block until the version passes `after` (or the timeout); returns the current version."""
    with _cond:
        _cond.wait_for(lambda: _version > after, timeout)
        return _version


def schedule_sync(delay: float = PUSH_DELAY_S) -> None:
    from tempus import relay

    if not relay.enabled():
        return
    global _timer
    with _timer_lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(delay, sync_now)
        _timer.daemon = True
        _timer.start()


def sync_now() -> dict | None:
    """Pull phone ops, replan if needed, push the mirror; one at a time."""
    from tempus import relay
    from tempus.db import SessionLocal

    if not _sync_lock.acquire(blocking=False):
        schedule_sync()  # one is running: try again right after it
        return None
    try:
        with SessionLocal() as s:
            out = relay.sync(s, pc_state="online")
        if out.get("applied"):
            bump(push=False)  # phone changes arrived: refresh the dashboards
        return out
    except Exception as e:  # noqa: BLE001 - network trouble never breaks the local loop
        log.warning("live sync failed: %s", e)
        return None
    finally:
        _sync_lock.release()
