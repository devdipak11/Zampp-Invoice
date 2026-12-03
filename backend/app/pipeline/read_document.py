"""Stage 2 — Read document: text layer or scan? Render thumbnails. Cap very long documents."""
from __future__ import annotations

from pathlib import Path

import pymupdf

from ..config import get_settings
from .types import RunContext, StageOutcome, passed, warn

TEXT_CHARS_PER_PAGE = 40


def storage_dir(run_id: int) -> Path:
    p = Path(get_settings().storage_dir) / str(run_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def classify(chars: list[int]) -> str:
    text_pages = sum(1 for c in chars if c >= TEXT_CHARS_PER_PAGE)
    if text_pages == len(chars):
        return "text_pdf"
    if text_pages == 0:
        return "scanned"
    return "mixed"


def read_document(ctx: RunContext) -> StageOutcome:
    max_pages = int(ctx.policy.get("extraction", {}).get("max_pages", 5))
    doc = pymupdf.open(stream=ctx.file_bytes, filetype="pdf")
    ctx.pages_read = min(doc.page_count, max_pages)
    chars: list[int] = []
    thumbs: list[str] = []
    ctx.page_sizes = []
    out_dir = None if ctx.simulate else storage_dir(ctx.run_id)
    for i in range(ctx.pages_read):
        page = doc[i]
        chars.append(len(page.get_text("text").strip()))
        ctx.page_sizes.append((page.rect.width, page.rect.height))
        if out_dir is not None:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(0.42, 0.42))
            name = f"thumb_{i + 1}.png"
            pix.save(out_dir / name)
            thumbs.append(name)
    ctx.doc_kind = classify(chars)
    kinds = {"text_pdf": "Digital PDF with a text layer", "scanned": "Scanned image, no text layer",
             "mixed": "Mixed: some pages scanned"}
    rules = []
    if doc.page_count > max_pages:
        rules.append(warn("R-DOC-02", f"Only the first {max_pages} of {doc.page_count} pages were read.", "info",
                          pages=doc.page_count, pages_read=max_pages))
    else:
        rules.append(passed("R-DOC-02", f"All {doc.page_count} page(s) read.", pages=doc.page_count))
    return StageOutcome(
        summary=f"{kinds[ctx.doc_kind]} · {ctx.pages_read} page{'s' if ctx.pages_read != 1 else ''} read",
        output={"doc_kind": ctx.doc_kind, "chars_per_page": chars, "thumbnails": thumbs,
                "pages_read": ctx.pages_read, "page_sizes": ctx.page_sizes},
        rules=rules,
    )


def truncated_pdf(data: bytes, pages: int) -> bytes:
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.page_count <= pages:
        return data
    doc.select(list(range(pages)))
    return doc.tobytes(garbage=3, deflate=True)


def page_images(data: bytes, pages: int, dpi: int = 150) -> list[bytes]:
    """Page renders for providers without PDF input (Groq). JPEG keeps a scanned A4 page well under 1 MB."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    return [doc[i].get_pixmap(dpi=dpi).tobytes("jpeg", jpg_quality=85) for i in range(min(pages, doc.page_count, 3))]


def text_layer(data: bytes, pages: int, limit: int = 12000) -> str:
    """The PDF's own text (empty for scans). Given to image-only providers as a reading aid."""
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        return ""
    parts = []
    for i in range(min(pages, doc.page_count)):
        t = doc[i].get_text("text").strip()
        if t:
            parts.append(f"--- page {i + 1} ---\n{t}")
    return "\n".join(parts)[:limit]
