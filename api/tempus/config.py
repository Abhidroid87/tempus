"""Runtime settings (env) + planner preferences (config/tempus.yaml)."""
from __future__ import annotations

from datetime import time
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from pydantic import AliasChoices, BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TEMPUS_", extra="ignore")

    database_url: str
    api_key: str
    tz: str = "UTC"
    vault_path: Path = Path("/vault")
    config_path: Path = Path("/config/tempus.yaml")

    ollama_url: str = "http://172.30.0.1:11434"
    searxng_url: str = "http://searxng:8080"  # private search engine (tempus up --research); playbook research only
    ollama_model: str = "qwen3:8b"
    embed_model: str = "nomic-embed-text"
    embed_dim: int = 768
    ollama_num_thread: int = 4
    ollama_keep_alive: str = "5m"
    ollama_timeout_s: float = 600.0  # slow is fine; quality over speed
    cloud_llm: str = "off"

    solver_workers: int = 2
    solver_time_limit_s: float = 10.0

    # Optional Supabase relay (tempus supabase setup fills these). Unprefixed names, like Supabase's own.
    supabase_url: str | None = Field(None, validation_alias=AliasChoices("SUPABASE_URL", "TEMPUS_SUPABASE_URL"))
    supabase_service_key: str | None = Field(
        None, validation_alias=AliasChoices("SUPABASE_SERVICE_KEY", "TEMPUS_SUPABASE_SERVICE_KEY"))

    # ActivityWatch, reached through the host relay that `tempus up` starts on the tempus0 gateway.
    activitywatch_url: str = "http://172.30.0.1:5600"
    # Host path of the vault (from .env), only used to build obsidian://open links for the browser.
    vault_host_path: str | None = Field(None, validation_alias=AliasChoices("TEMPUS_VAULT_HOST_PATH"))
    web_dist: Path = Path("/app/web")  # the built dashboard (Docker build stage copies it here)

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.tz)

    @property
    def psycopg_url(self) -> str:
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


class Window(BaseModel):
    start: time
    end: time


class Planning(BaseModel):
    horizon_days: int = 7
    fresh_windows: list[Window] = [Window(start=time(7, 30), end=time(12, 0))]
    lenient_break_min: int = 10
    default_max_block_min: int = 90
    default_min_block_min: int = 25
    pause_later_cooldown_min: int = 60
    # Drift nudge: app names / window-title words that count as distraction during a task block.
    distracting: list[str] = ["youtube", "netflix", "instagram", "reddit", "twitter", "x.com", "facebook",
                              "whatsapp", "telegram", "discord", "prime video", "hotstar", "twitch"]
    drift_nudge_min: int = 10


class Preferences(BaseModel):
    planning: Planning = Planning()


@lru_cache
def settings() -> Settings:
    import os

    # TZ is the conventional unprefixed variable; let it fill TEMPUS_TZ.
    if "TEMPUS_TZ" not in os.environ and "TZ" in os.environ:
        os.environ["TEMPUS_TZ"] = os.environ["TZ"]
    return Settings()


def preferences() -> Preferences:
    """Re-read on every call so edits to config/tempus.yaml apply without a restart."""
    path = settings().config_path
    if not path.exists():
        return Preferences()
    return Preferences.model_validate(yaml.safe_load(path.read_text()) or {})
