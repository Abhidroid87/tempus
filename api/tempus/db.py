from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from tempus.config import settings

# Small pool: one uvicorn worker, a handful of concurrent requests at most.
# Timestamps come back in your local zone, so API/CLI/vault never show UTC.
engine = create_engine(
    settings().database_url, pool_size=3, max_overflow=2, pool_pre_ping=True,
    connect_args={"options": f"-c timezone={settings().tz}"},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
