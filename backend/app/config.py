"""Settings (env) and policy (policy.yaml, optionally overridden from the database)."""
from __future__ import annotations

import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = ROOT_DIR / "data"
SEED_DIR = DATA_DIR / "seed"
INVOICE_DIR = DATA_DIR / "invoices"
CACHE_DIR = DATA_DIR / "llm_cache"
POLICY_PATH = APP_DIR / "policy.yaml"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT_DIR / ".env"), extra="ignore")

    llm_provider: str = "gemini"
    llm_fallback: str = "none"
    gemini_api_key: str = ""
    llm_model: str = ""
    groq_api_key: str = ""
    groq_model: str = ""
    explain_mode: str = "llm_then_template"
    extraction_mode: str = "cache_then_live"
    llm_timeout_seconds: float = 60.0
    llm_retry_budget_seconds: float = 40.0

    database_url: str = ""
    storage_dir: str = str(DATA_DIR / "storage")

    app_passcode: str = ""
    uploads_per_hour: int = 20
    max_upload_mb: int = 10

    imap_host: str = ""
    imap_user: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    imap_poll_seconds: int = 60

    llm_price_input_per_m: float | None = None
    llm_price_output_per_m: float | None = None

    worker_concurrency: int = 1
    as_of_date: str = ""  # YYYY-MM-DD; pins "today" for date checks (tests, demos)

    @property
    def db_url(self) -> str:
        url = self.database_url.strip()
        if not url:
            return f"sqlite:///{(DATA_DIR / 'matchbook.db').as_posix()}"
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_default_policy() -> dict[str, Any]:
    with open(POLICY_PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# The active policy. Starts as policy.yaml; the policy editor can override it (persisted in the DB).
_active_policy: dict[str, Any] | None = None


def get_policy() -> dict[str, Any]:
    global _active_policy
    if _active_policy is None:
        _active_policy = load_default_policy()
    return copy.deepcopy(_active_policy)


def set_policy(policy: dict[str, Any] | None) -> None:
    global _active_policy
    _active_policy = copy.deepcopy(policy) if policy is not None else load_default_policy()


def policy_version(policy: dict[str, Any]) -> str:
    blob = json.dumps(policy, sort_keys=True, default=str).encode()
    return "p-" + hashlib.sha256(blob).hexdigest()[:8]


def merge_policy(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_policy(out[k], v)
        else:
            out[k] = v
    return out
