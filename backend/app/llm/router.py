"""Retry, backoff and provider fallback for free-tier limits, plus call accounting for the quota-health panel.

Order: primary provider, retried on 429/5xx/timeout with exponential backoff that honours the API's retry delay
(max 3 tries, ~40 s total) -> fallback provider (same policy) -> LLMError("busy").
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Callable

from sqlmodel import Session, func, select

from ..config import Settings, get_settings
from ..db import get_engine
from ..models import LLMCall, utcnow
from ..timeutil import iso
from .providers import LLMError, LLMProvider, LLMResult, build_provider, short_error

log = logging.getLogger("matchbook.llm")

BUSY_MESSAGE = "Extraction service busy, try again in a minute"

# Injectable for tests (mock providers / no real sleeping).
_provider_override: dict[str, LLMProvider] = {}
_sleep: Callable[[float], None] = time.sleep


def set_test_providers(providers: dict[str, LLMProvider] | None, sleep: Callable[[float], None] | None = None) -> None:
    global _provider_override, _sleep
    _provider_override = dict(providers or {})
    _sleep = sleep or time.sleep


def providers_in_order(settings: Settings | None = None) -> list[LLMProvider]:
    s = settings or get_settings()
    names = [s.llm_provider]
    if s.llm_fallback and s.llm_fallback not in ("none", s.llm_provider):
        names.append(s.llm_fallback)
    out = []
    for n in names:
        p = _provider_override.get(n) or build_provider(n, s)
        if p is not None:
            out.append(p)
    return out


def record_call(run_id: int | None, provider: str, model: str, purpose: str, status: str, tokens_in: int = 0,
                tokens_out: int = 0, latency_ms: int = 0, error: str | None = None) -> None:
    try:
        with Session(get_engine()) as s:
            s.add(LLMCall(run_id=run_id, provider=provider, model=model, purpose=purpose, status=status,
                          tokens_in=tokens_in, tokens_out=tokens_out, latency_ms=latency_ms,
                          error=(error or "")[:1000] or None))
            s.commit()
    except Exception:  # accounting must never break a run
        pass


def call_llm(purpose: str, fn: Callable[[LLMProvider], LLMResult], run_id: int | None = None,
             settings: Settings | None = None, attempts_log: list | None = None) -> LLMResult:
    """Run `fn(provider)` with retries and fallback. Raises LLMError with a user-friendly message on failure."""
    s = settings or get_settings()
    providers = providers_in_order(s)
    last: LLMError | None = None
    last_model = ""
    configured_any = False
    for provider in providers:
        if not provider.configured():
            continue
        configured_any = True
        budget = s.llm_retry_budget_seconds
        delay = 2.0
        for attempt in range(1, 4):
            try:
                res = fn(provider)
                record_call(run_id, provider.name, provider.model, purpose, "ok", res.tokens_in, res.tokens_out,
                            res.latency_ms)
                if attempts_log is not None:
                    attempts_log.append({"provider": provider.name, "attempt": attempt, "status": "ok"})
                return res
            except LLMError as exc:
                last = exc
                last_model = provider.model
                status = "rate_limited" if exc.kind == "rate_limited" else "error"
                record_call(run_id, provider.name, provider.model, purpose, status, error=f"{exc.kind}: {exc}")
                log.warning("event=llm_error provider=%s model=%s purpose=%s attempt=%d kind=%s detail=%s",
                            provider.name, provider.model, purpose, attempt, exc.kind, short_error(str(exc)))
                if attempts_log is not None:
                    attempts_log.append({"provider": provider.name, "attempt": attempt, "status": exc.kind,
                                         "retry_after": exc.retry_after})
                if not exc.retryable or attempt == 3:
                    break
                wait = max(delay, exc.retry_after or 0)
                if wait > budget:
                    break
                _sleep(wait)
                budget -= wait
                delay *= 2
    if not configured_any:
        raise LLMError("not_configured", "No language model is configured. Set LLM_PROVIDER plus its key and model "
                                         "(GROQ_API_KEY + GROQ_MODEL, or GEMINI_API_KEY + LLM_MODEL), or run in cache "
                                         "mode.")
    var = "GROQ_MODEL" if last and last.provider == "groq" else "LLM_MODEL"
    if last and last.kind == "no_quota":
        raise LLMError("no_quota", f"The model '{last_model}' has no free-tier quota on this API key (the provider "
                                   f"reports a limit of 0). Set {var} to a model that the free tier includes.",
                       provider=last.provider)
    if last and last.kind == "model_not_found":
        where = "the Groq console" if last.provider == "groq" else "AI Studio"
        raise LLMError("model_not_found", f"The model '{last_model}' was not found. Copy the exact model ID from "
                                          f"{where} into {var}.", provider=last.provider)
    if last and last.kind == "no_vision":
        raise LLMError("no_vision", f"The model '{last_model}' can't read images. Set {var} to a vision-capable "
                                    f"model.", provider=last.provider)
    if last and last.kind in ("rate_limited", "server", "timeout"):
        reason = {"rate_limited": "rate limit reached", "server": "the provider is overloaded",
                  "timeout": "the provider timed out"}[last.kind]
        raise LLMError("busy", f"{BUSY_MESSAGE} ({reason}: {short_error(str(last), 160)})", provider=last.provider)
    if last and last.kind == "auth":
        key = "GROQ_API_KEY" if last.provider == "groq" else "GEMINI_API_KEY"
        raise LLMError("auth", f"The language-model API key was rejected. Check {key}.", provider=last.provider)
    raise last or LLMError("other", "Language model call failed.")


def quota_health() -> dict:
    s = get_settings()
    since_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    since_hour = utcnow() - timedelta(hours=1)
    with Session(get_engine()) as session:
        calls_today = session.exec(select(func.count()).select_from(LLMCall).where(LLMCall.created_at >= since_day)).one()
        ok_today = session.exec(select(func.count()).select_from(LLMCall).where(
            LLMCall.created_at >= since_day, LLMCall.status == "ok")).one()
        rl_hour = session.exec(select(func.count()).select_from(LLMCall).where(
            LLMCall.created_at >= since_hour, LLMCall.status == "rate_limited")).one()
        rl_today = session.exec(select(func.count()).select_from(LLMCall).where(
            LLMCall.created_at >= since_day, LLMCall.status == "rate_limited")).one()
        last_call = session.exec(select(LLMCall).order_by(LLMCall.id.desc())).first()
        last_err = session.exec(select(LLMCall).where(LLMCall.status != "ok").order_by(LLMCall.id.desc())).first()
        ext = session.exec(select(LLMCall).where(LLMCall.purpose == "extract", LLMCall.status == "ok")).all()
    avg_in = int(sum(c.tokens_in for c in ext) / len(ext)) if ext else None
    avg_out = int(sum(c.tokens_out for c in ext) / len(ext)) if ext else None
    cost = None
    if avg_in is not None and s.llm_price_input_per_m is not None and s.llm_price_output_per_m is not None:
        cost = round(avg_in / 1e6 * s.llm_price_input_per_m + avg_out / 1e6 * s.llm_price_output_per_m, 6)
    provs = providers_in_order(s)
    active = next((p for p in provs if p.configured()), None)
    return {
        "active_provider": active.name if active else None,
        "active_model": active.model if active else None,
        "fallback": s.llm_fallback,
        "configured": {p.name: p.configured() for p in provs},
        "extraction_mode": s.extraction_mode,
        "explain_mode": s.explain_mode,
        "calls_today": calls_today,
        "ok_today": ok_today,
        "rate_limited_last_hour": rl_hour,
        "rate_limited_today": rl_today,
        "last_call_at": iso(last_call.created_at) if last_call else None,
        "last_call_status": last_call.status if last_call else None,
        "last_error": short_error(last_err.error or "", 240) if last_err else None,
        "last_error_at": iso(last_err.created_at) if last_err else None,
        "avg_tokens_in_per_extraction": avg_in,
        "avg_tokens_out_per_extraction": avg_out,
        "measured_extractions": len(ext),
        "est_cost_usd_per_invoice_paid_tier": cost,
        "price_configured": s.llm_price_input_per_m is not None,
    }

