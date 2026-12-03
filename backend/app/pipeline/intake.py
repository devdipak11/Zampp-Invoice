"""Stage 1 — Receive: the file is a PDF of sane size; fingerprint it and count pages."""
from __future__ import annotations

import hashlib

import pymupdf

from ..config import get_settings
from .types import RunContext, StageOutcome, fail, passed

PDF_MAGIC = b"%PDF-"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_upload(data: bytes, max_mb: int) -> str | None:
    """Return a plain-English problem with an uploaded file, or None if it can be processed."""
    if not data:
        return "The file is empty (0 bytes)."
    if len(data) > max_mb * 1024 * 1024:
        return f"The file is larger than {max_mb} MB."
    if not data[:1024].lstrip().startswith(PDF_MAGIC) and PDF_MAGIC not in data[:1024]:
        return "The file is not a PDF (its contents don't start with a PDF header), even if its name ends in .pdf."
    return None


def receive(ctx: RunContext) -> StageOutcome:
    data = ctx.file_path.read_bytes()
    ctx.file_bytes = data
    ctx.file_hash = sha256(data)
    out = {"file_name": ctx.file_name, "size_bytes": len(data), "file_hash": ctx.file_hash}
    problem = check_upload(data, get_settings().max_upload_mb)
    if problem:
        return StageOutcome(summary=problem, output=out, halt=True, halt_reason="unreadable",
                            rules=[fail("R-DOC-00", problem, "high", file_name=ctx.file_name, size_bytes=len(data))])
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        msg = f"The PDF could not be opened: it appears to be damaged ({type(exc).__name__})."
        return StageOutcome(summary=msg, output=out, halt=True, halt_reason="unreadable",
                            rules=[fail("R-DOC-00", msg, "high", error=str(exc)[:300])])
    if doc.needs_pass:
        msg = "The PDF is password-protected. Ask the sender for an unlocked copy."
        return StageOutcome(summary=msg, output=out, halt=True, halt_reason="unreadable",
                            rules=[fail("R-DOC-00", msg, "high", encrypted=True)])
    ctx.pages = doc.page_count
    if ctx.pages == 0:
        msg = "The PDF has no pages."
        return StageOutcome(summary=msg, output=out, halt=True, halt_reason="unreadable",
                            rules=[fail("R-DOC-00", msg, "high")])
    out["pages"] = ctx.pages
    size_kb = len(data) / 1024
    size = f"{size_kb:.0f} KB" if size_kb < 1024 else f"{size_kb / 1024:.1f} MB"
    return StageOutcome(
        summary=f"PDF received · {ctx.pages} page{'s' if ctx.pages != 1 else ''} · {size}",
        output=out,
        rules=[passed("R-DOC-00", f"Readable PDF with {ctx.pages} page(s).", pages=ctx.pages, sha256=ctx.file_hash)],
    )
