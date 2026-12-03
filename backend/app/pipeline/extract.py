"""Stage 3 — Extract: one LLM call per invoice (fields + classification), with an extraction cache.

EXTRACTION_MODE
  cache            committed cache only (tests, CI, offline demo)
  live             always call the model
  cache_then_live  cache first, model on a miss (default): demo files are instant, new uploads run live

Committed cache: data/llm_cache/{sha256}.json (written by `make cache`).
Runtime cache:   {STORAGE_DIR}/llm_cache/{sha256}.json (new uploads; not committed).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from pydantic import ValidationError

from ..config import CACHE_DIR, get_settings
from ..llm.providers import LLMError, parse_json
from ..llm.router import call_llm
from ..llm.schema import GEMINI_SCHEMA, Extraction
from .read_document import page_images, truncated_pdf
from .types import RunContext, StageOutcome, fail, passed

DOC_TYPE_LABEL = {
    "tax_invoice": "tax invoice", "proforma": "proforma invoice", "quotation": "quotation",
    "credit_note": "credit note", "statement": "statement of account", "other": "document that is not an invoice",
}


def runtime_cache_dir() -> Path:
    return Path(get_settings().storage_dir) / "llm_cache"


def cache_lookup(file_hash: str) -> dict | None:
    for d in (CACHE_DIR, runtime_cache_dir()):
        p = d / f"{file_hash}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def cache_store(file_hash: str, extraction: dict, meta: dict, committed: bool = False) -> Path:
    d = CACHE_DIR if committed else runtime_cache_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{file_hash}.json"
    payload = {"_meta": {**meta, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
               "extraction": extraction}
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return p


class ExtractionFailed(Exception):
    pass


def live_extract(pdf_bytes: bytes, pages: int, run_id: int | None, attempts: list | None = None) -> tuple[dict, dict]:
    """Call the model (with retries / fallback) and validate against the schema; one corrective retry."""
    images_cache: list[bytes] = []

    def images() -> list[bytes]:
        if not images_cache:
            images_cache.extend(page_images(pdf_bytes, pages))
        return images_cache

    correction = None
    tokens_in = tokens_out = 0
    provider = model = ""
    for attempt in (1, 2):
        def fn(p, correction=correction):
            imgs = images() if p.name != "gemini" else []
            return p.extract(pdf_bytes, imgs, GEMINI_SCHEMA, correction)

        res = call_llm("extract", fn, run_id=run_id, attempts_log=attempts)
        tokens_in += res.tokens_in
        tokens_out += res.tokens_out
        provider, model = res.provider, res.model
        try:
            data = parse_json(res.text)
            ext = Extraction.model_validate(data)
            return ext.to_json(), {"source": "live", "provider": provider, "model": model,
                                   "tokens_in": tokens_in, "tokens_out": tokens_out, "attempts": attempt}
        except (ValueError, ValidationError) as exc:
            correction = str(exc)[:1500]
            if attempt == 2:
                raise ExtractionFailed(f"The model's answer did not match the invoice schema twice: {correction[:300]}")
    raise ExtractionFailed("unreachable")


def evidence_boxes(pdf_bytes: bytes, field_meta: dict, pages: int) -> dict:
    """Locate each field's evidence text on the page (text PDFs) -> normalised rectangles for the preview."""
    boxes: dict[str, dict] = {}
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return boxes
    for name, meta in (field_meta or {}).items():
        ev = (meta or {}).get("evidence") or ""
        if not ev or len(ev) < 2:
            continue
        page_no = int((meta or {}).get("page") or 1)
        order = [page_no - 1] + [i for i in range(min(pages, doc.page_count)) if i != page_no - 1]
        for idx in order:
            if idx < 0 or idx >= doc.page_count:
                continue
            page = doc[idx]
            rects = page.search_for(ev[:80])
            if rects:
                r = rects[0]
                w, h = page.rect.width, page.rect.height
                boxes[name] = {"page": idx + 1, "x0": r.x0 / w, "y0": r.y0 / h, "x1": r.x1 / w, "y1": r.y1 / h}
                break
    return boxes


def extract(ctx: RunContext) -> StageOutcome:
    settings = get_settings()
    mode = settings.extraction_mode
    cached = None if mode == "live" else cache_lookup(ctx.file_hash)
    attempts: list = []
    if cached is not None:
        ext = Extraction.model_validate(cached["extraction"]).to_json()
        meta = cached.get("_meta", {})
        ctx.extraction_source = "cache_bootstrap" if meta.get("source") == "bootstrap" else "cache"
        ctx.llm_provider = meta.get("provider")
    elif mode == "cache":
        raise ExtractionFailed("No cached extraction for this file and the system is in cache-only mode. "
                               "Switch EXTRACTION_MODE to cache_then_live to read new invoices.")
    else:
        pdf = truncated_pdf(ctx.file_bytes, ctx.pages_read or 5)
        try:
            ext, meta = live_extract(pdf, ctx.pages_read or 5, None if ctx.simulate else ctx.run_id, attempts)
        except LLMError as exc:
            raise ExtractionFailed(str(exc)) from exc
        ctx.extraction_source = "live"
        ctx.llm_provider = meta["provider"]
        ctx.tokens_in, ctx.tokens_out = meta["tokens_in"], meta["tokens_out"]
        if not ctx.simulate:
            cache_store(ctx.file_hash, ext, {**meta, "file": ctx.file_name})
    ctx.extraction = ext

    boxes = evidence_boxes(ctx.file_bytes, ext.get("field_meta", {}), ctx.pages_read or 1) \
        if ctx.doc_kind in ("text_pdf", "mixed") else {}

    doc_type = ext.get("document_type", "other")
    rules = []
    if doc_type == "tax_invoice":
        rules.append(passed("R-DOC-01", "The document is a tax invoice.", document_type=doc_type))
    else:
        label = DOC_TYPE_LABEL.get(doc_type, doc_type)
        extra = {
            "proforma": " A proforma asks for advance payment; it is not a tax invoice and creates no payable.",
            "quotation": " A quotation is an offer, not a bill.",
            "credit_note": " Credit notes are handled outside this flow.",
            "statement": " A statement summarises balances; pay against the underlying invoices.",
            "other": "",
        }.get(doc_type, "")
        ev = ext.get("field_meta", {}).get("document_type", {}).get("evidence", "")
        rules.append(fail("R-DOC-01", f"This is a {label}, not a tax invoice.{extra}", "critical",
                          document_type=doc_type, evidence=ev))

    n_fields = sum(1 for k, v in ext.get("field_meta", {}).items() if (v or {}).get("evidence"))
    n_lines = len(ext.get("line_items") or [])
    src_label = {"live": f"live model call ({ctx.llm_provider})", "cache": "cached extraction",
                 "cache_bootstrap": "cached extraction (reference)"}[ctx.extraction_source]
    summary = f"{n_fields} fields and {n_lines} line item{'s' if n_lines != 1 else ''} read · {src_label}"
    if doc_type != "tax_invoice":
        summary = f"Classified as {DOC_TYPE_LABEL.get(doc_type, doc_type)} · {src_label}"
    return StageOutcome(
        summary=summary,
        rules=rules,
        output={"extraction": ext, "source": ctx.extraction_source, "provider": ctx.llm_provider,
                "model": (cached or {}).get("_meta", {}).get("model") if cached else None,
                "tokens_in": ctx.tokens_in, "tokens_out": ctx.tokens_out, "evidence_boxes": boxes,
                "attempts": attempts, "document_type": doc_type},
        halt=doc_type != "tax_invoice", halt_reason="not_invoice" if doc_type != "tax_invoice" else "",
    )
