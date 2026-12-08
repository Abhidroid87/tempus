from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from tempus.config import settings
from tempus.routers import core, m2, ops, schedule, strategy, ui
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
    yield
    pool.close()


app = FastAPI(title="Tempus", version="0.1.0", lifespan=lifespan)

for r in (core.router, schedule.router, strategy.router, ops.router, ui.router, m2.router):
    app.include_router(r, dependencies=[Depends(require_key)])


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


# The dashboard: a static Vite build served by this same process (no extra container).
# Mounted last so /v1, /docs and /healthz always win.
if settings().web_dist.is_dir():
    app.mount("/", StaticFiles(directory=settings().web_dist, html=True), name="web")
