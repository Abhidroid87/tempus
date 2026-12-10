"""Integration fixtures. DB tests run only when TEMPUS_TEST_DATABASE_URL is set
(`tempus test` sets it to a throwaway `tempus_test` database)."""
from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

TEST_DB = os.environ.get("TEMPUS_TEST_DATABASE_URL")
ZONE = ZoneInfo("Asia/Kolkata")
os.environ.setdefault("TEMPUS_CATCHUP", "off")  # the start-up catch-up runs in a thread; tests call it directly
os.environ.setdefault("TEMPUS_PLAYBOOK", "off")  # daily experiments add tasks; on only in the tests about them
os.environ.setdefault("TEMPUS_RESEARCH", "off")  # no network searches from tests
os.environ.setdefault("TEMPUS_AUTO_STEPS", "0")  # background model calls only in the tests that check them

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=ZONE)  # a Tuesday

if TEST_DB:
    os.environ["TEMPUS_DATABASE_URL"] = TEST_DB
os.environ.setdefault("TEMPUS_DATABASE_URL", "postgresql+psycopg://unused@localhost/unused")
os.environ["TEMPUS_API_KEY"] = "test-key"
os.environ["TEMPUS_TZ"] = "Asia/Kolkata"
os.environ["TEMPUS_CONFIG_PATH"] = "/nonexistent/tempus.yaml"
os.environ["TEMPUS_SOLVER_WORKERS"] = "1"
os.environ["TEMPUS_SOLVER_TIME_LIMIT_S"] = "5"


def _ensure_database(url: str) -> None:
    import psycopg
    from sqlalchemy.engine import make_url

    u = make_url(url)
    admin = u.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (u.database,)).fetchone():
            c.execute(f'CREATE DATABASE "{u.database}"')


@pytest.fixture(scope="session")
def migrated(tmp_path_factory):
    if not TEST_DB:
        pytest.skip("set TEMPUS_TEST_DATABASE_URL to run DB integration tests")
    os.environ["TEMPUS_VAULT_PATH"] = str(tmp_path_factory.mktemp("vault"))
    _ensure_database(TEST_DB)
    from alembic import command
    from alembic.config import Config

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    # A previous run leaves rows behind; data-dependent downgrades (CHECK changes) need an empty schema.
    from sqlalchemy import create_engine, text

    eng = create_engine(TEST_DB)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public; CREATE EXTENSION IF NOT EXISTS vector;"
                       "DROP SCHEMA IF EXISTS langgraph CASCADE;"))
    eng.dispose()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture
def client(migrated, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from tempus.db import engine
    from tempus.main import app
    from tempus.services import planner

    with engine.begin() as c:
        tables = c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")).scalars().all()
        c.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    monkeypatch.setattr(planner, "clock", lambda: NOW)
    import shutil

    from tempus.config import settings

    vault = settings().vault_path  # DB and vault start empty together
    shutil.rmtree(vault)
    vault.mkdir()
    with TestClient(app, headers={"X-Tempus-Key": "test-key"}) as c:
        yield c


@pytest.fixture
def fake_llm(monkeypatch):
    """Canned structured outputs, so tests never need Ollama."""
    from tempus import llm

    replies: dict[str, dict] = {}

    def complete_json(purpose, system, user, schema, allow_cloud=False, temperature=0.0):
        return replies[purpose]

    monkeypatch.setattr(llm, "complete_json", complete_json)
    monkeypatch.setattr(llm, "embed", lambda texts, purpose="embed": [[0.0] * 768 for _ in texts])
    return replies
