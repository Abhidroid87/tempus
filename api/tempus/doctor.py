"""In-container half of `tempus doctor`: the API's own view of Ollama, Postgres and the vault.

Makes one tiny live structured-output call and one embedding, so a passing doctor
means the real negotiation path works, not just that ports are open.
"""
from __future__ import annotations

import os
import sys
import time
import uuid

import httpx
from sqlalchemy import text

from tempus import llm
from tempus.config import settings
from tempus.db import engine

PROBE_SCHEMA = {
    "type": "object",
    "properties": {"tasks": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "estimate_min": {"type": "integer"}}, "required": ["title", "estimate_min"]}}},
    "required": ["tasks"],
}


def main() -> int:
    cfg, failures = settings(), 0

    def check(label: str, fn) -> None:
        nonlocal failures
        try:
            detail = fn()
            print(f"  ok   {label}{': ' + detail if detail else ''}")
        except Exception as e:  # noqa: BLE001 - doctor reports every failure, never crashes
            failures += 1
            print(f"  FAIL {label}: {e}")

    def ollama_models() -> str:
        tags = httpx.get(f"{cfg.ollama_url}/api/tags", timeout=10).json()
        names = {m["name"] for m in tags["models"]}
        missing = [m for m in (cfg.ollama_model, cfg.embed_model) if m not in names and f"{m}:latest" not in names]
        if missing:
            raise RuntimeError(f"not pulled: {', '.join(missing)} (ollama pull ...)")
        version = httpx.get(f"{cfg.ollama_url}/api/version", timeout=10).json()["version"]
        return f"Ollama {version} at {cfg.ollama_url}; {cfg.ollama_model} + {cfg.embed_model} present"

    def structured() -> str:
        t = time.monotonic()
        out = llm.complete_json("doctor_probe", "Split the plan into 2-3 tasks. JSON only.",
                                "Write a one-page project README by Friday.", PROBE_SCHEMA)
        if not out.get("tasks") or not all(isinstance(x.get("estimate_min"), int) for x in out["tasks"]):
            raise RuntimeError(f"unexpected shape: {out}")
        return f"{len(out['tasks'])} tasks in {time.monotonic() - t:.0f}s (num_thread={cfg.ollama_num_thread})"

    def embedding() -> str:
        vec = llm.embed(["doctor probe"], purpose="doctor_probe")[0]
        if len(vec) != cfg.embed_dim:
            raise RuntimeError(f"{len(vec)} dims but the schema expects {cfg.embed_dim}")
        return f"{len(vec)} dims"

    def database() -> str:
        with engine.connect() as c:
            rev = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
            vec = c.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar()
            lg = c.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'langgraph'")).scalar()
        if not lg:
            raise RuntimeError("LangGraph checkpoint tables missing (restart tempus-api)")
        return f"migration {rev}, pgvector {vec}, {lg} LangGraph tables"

    def vault() -> str:
        probe = cfg.vault_path / f".tempus-doctor-{uuid.uuid4().hex}.tmp"
        probe.write_text("ok")
        probe.unlink()
        git = (cfg.vault_path / ".git").is_dir()
        return f"{cfg.vault_path} writable as uid {os.getuid()}; git {'yes' if git else 'NO (run tempus install)'}"

    check("Ollama models", ollama_models)
    check("structured output (live qwen call)", structured)
    check("embedding", embedding)
    check("database", database)
    check("vault", vault)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
