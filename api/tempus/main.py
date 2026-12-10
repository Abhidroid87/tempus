from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from tempus.config import settings
from tempus.routers import assistant, core, m2, ops, schedule, strategy, ui
from tempus.security import require_key
from tempus.strategy.graph import build


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = ConnectionPool(
        settings().psycopg_url, min_size=1, max_size=2, open=True,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row,
                "options": "-c search_path=langgraph"},
    )
    saver = PostgresSaver(pool)
    saver.setup()
    app.state.strategy_graph = build(saver)
    from tempus.services import realtime

    realtime.start()  # phone -> PC in seconds (no-op without the Supabase relay)
    import threading

    from tempus.services import catchup

    # settle what happened while the PC was off (phone ops, missed blocks), then plan forward
    threading.Thread(target=catchup.run, name="tempus-catchup", daemon=True).start()
    yield
    realtime.stop()
    pool.close()


app = FastAPI(title="Tempus", version="0.1.0", lifespan=lifespan)

for r in (core.router, schedule.router, strategy.router, ops.router, ui.router, m2.router, assistant.router):
    app.include_router(r, dependencies=[Depends(require_key)])

QUIET = ("/v1/events", "/v1/relay/", "/preview", "/verify/", "/draft/")  # reads that happen to be POSTs


@app.middleware("http")
async def live_updates(request: Request, call_next):
    """Every change made through the API refreshes open dashboards and is pushed to the phone (services/live.py)."""
    resp = await call_next(request)
    path = request.url.path
    if (request.method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/v1/") and resp.status_code < 400
            and not any(q in path for q in QUIET)):
        from tempus.services import live

        live.bump()
    return resp


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


# The dashboard: a static Vite build served by this same process (no extra container).
# Mounted last so /v1, /docs and /healthz always win.
if settings().web_dist.is_dir():
    app.mount("/", StaticFiles(directory=settings().web_dist, html=True), name="web")
