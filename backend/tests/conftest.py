"""Test environment: throwaway SQLite + storage, cache-only extraction, template explanations, pinned date.
Tests never call a live API: provider keys are blanked and live paths use mock providers."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="matchbook-tests-"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "STORAGE_DIR": str(_TMP / "storage"),
    "EXTRACTION_MODE": "cache",
    "EXPLAIN_MODE": "template",
    "AS_OF_DATE": "2026-12-03",
    "GEMINI_API_KEY": "",
    "GROQ_API_KEY": "",
    "LLM_MODEL": "",
    "GROQ_MODEL": "",
    "LLM_FALLBACK": "none",
    "APP_PASSCODE": "",
    "UPLOADS_PER_HOUR": "1000",
    "IMAP_HOST": "",
})

import json  # noqa: E402

import pytest  # noqa: E402
from sqlmodel import select  # noqa: E402

from app.config import INVOICE_DIR, get_settings  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.llm import router as llm_router  # noqa: E402
from app.models import Draft, Run, RuleResult  # noqa: E402
from app.pipeline.runner import create_run, execute_run  # noqa: E402
from app.seed import reset_demo  # noqa: E402

MANIFEST = json.loads((INVOICE_DIR / "MANIFEST.json").read_text(encoding="utf-8"))["scenarios"]


@pytest.fixture
def fresh():
    reset_demo()
    llm_router.set_test_providers(None)
    yield
    llm_router.set_test_providers(None)


@pytest.fixture
def settings():
    s = get_settings()
    saved = s.model_dump()
    yield s
    for k, v in saved.items():
        setattr(s, k, v)


def run_bytes(data: bytes, name: str = "invoice.pdf", source: str = "upload", scenario: str | None = None) -> dict:
    with session_scope() as s:
        run = create_run(s, data, name, source, scenario)
    execute_run(run.id)
    return load(run.id)


def run_scenario(scenario: str) -> dict:
    item = next(m for m in MANIFEST if m["scenario"] == scenario)
    return run_bytes((INVOICE_DIR / item["file"]).read_bytes(), item["file"], "demo", scenario)


def load(run_id: int) -> dict:
    with session_scope() as s:
        run = s.get(Run, run_id)
        rules = s.exec(select(RuleResult).where(RuleResult.run_id == run_id)).all()
        drafts = s.exec(select(Draft).where(Draft.run_id == run_id)).all()
        return {"run": run, "rules": {r.rule_id: r for r in rules}, "rule_list": rules, "drafts": drafts}


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
