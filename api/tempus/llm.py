"""Thin Ollama client. Every call is CPU-capped (num_thread), unloads after keep_alive,
and is logged to llm_calls. Cloud fallback is a guarded hook that is off by default."""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import httpx

from tempus.config import settings
from tempus.db import SessionLocal
from tempus.models import LlmCall


class LlmUnavailable(RuntimeError):
    pass


def _log(purpose: str, model: str, prompt: str, started: float, ok: bool, resp: dict | None, error: str | None) -> None:
    with SessionLocal() as s:
        s.add(LlmCall(
            model=model, purpose=purpose, prompt_hash=hashlib.sha256(prompt.encode()).hexdigest()[:16],
            prompt_tokens=(resp or {}).get("prompt_eval_count"), completion_tokens=(resp or {}).get("eval_count"),
            duration_ms=int((time.monotonic() - started) * 1000), ok=ok, error=error,
        ))
        s.commit()


def _options(**extra: Any) -> dict:
    cfg = settings()
    return {"num_thread": cfg.ollama_num_thread, "num_ctx": 8192, **extra}


def complete_json(purpose: str, system: str, user: str, schema: dict, *, allow_cloud: bool = False,
                  temperature: float = 0.0) -> dict:
    """Structured output: Ollama constrains decoding to `schema`, so the reply always parses."""
    if allow_cloud and settings().cloud_llm == "on":
        return _cloud_complete_json(purpose, system, user, schema)
    cfg = settings()
    body = {
        "model": cfg.ollama_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": schema,
        "stream": False,
        "think": False,  # structured extraction does not need a reasoning trace; saves tokens and heat
        "keep_alive": cfg.ollama_keep_alive,
        "options": _options(temperature=temperature),  # extraction wants the same answer every time
    }
    started = time.monotonic()
    try:
        r = httpx.post(f"{cfg.ollama_url}/api/chat", json=body, timeout=cfg.ollama_timeout_s)
        r.raise_for_status()
        resp = r.json()
        data = json.loads(resp["message"]["content"])
    except (httpx.HTTPError, KeyError, json.JSONDecodeError) as e:
        _log(purpose, cfg.ollama_model, system + user, started, False, None, str(e)[:500])
        raise LlmUnavailable(f"Ollama call failed ({purpose}): {e}") from e
    _log(purpose, cfg.ollama_model, system + user, started, True, resp, None)
    return data


def embed(texts: list[str], purpose: str = "embed") -> list[list[float]]:
    cfg = settings()
    started = time.monotonic()
    try:
        r = httpx.post(
            f"{cfg.ollama_url}/api/embed",
            json={"model": cfg.embed_model, "input": texts, "keep_alive": cfg.ollama_keep_alive, "options": _options()},
            timeout=cfg.ollama_timeout_s,
        )
        r.raise_for_status()
        vectors = r.json()["embeddings"]
    except (httpx.HTTPError, KeyError) as e:
        _log(purpose, cfg.embed_model, "\n".join(texts), started, False, None, str(e)[:500])
        raise LlmUnavailable(f"Ollama embed failed: {e}") from e
    _log(purpose, cfg.embed_model, "\n".join(texts), started, True, None, None)
    return vectors


def _cloud_complete_json(purpose: str, system: str, user: str, schema: dict) -> dict:
    """Opt-in hook (TEMPUS_CLOUD_LLM=on). Deliberately unimplemented until you choose a
    provider: add the adapter here, redact personal data first, and log with remote=True."""
    raise LlmUnavailable("cloud LLM fallback is enabled but no provider adapter is configured")
