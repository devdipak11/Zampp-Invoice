"""Populate the committed extraction cache data/llm_cache/{sha256}.json for every demo PDF.

  python data/generators/make_cache.py --live        call the configured model for each file (sleeps between
                                                     calls to stay under free-tier per-minute limits)
  python data/generators/make_cache.py --bootstrap   write the generator's ground truth instead (no API key needed;
                                                     marked source=bootstrap and shown as a "reference" extraction)

--live never overwrites an existing live entry unless --force is given. Existing bootstrap entries are replaced.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from invoice_specs import SPECS, ground_truth  # noqa: E402

INVOICES = ROOT / "data" / "invoices"
CACHE = ROOT / "data" / "llm_cache"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def bootstrap() -> None:
    from app.llm.schema import Extraction
    from app.pipeline.extract import cache_store

    for spec in SPECS:
        path = INVOICES / spec.file
        h = sha(path)
        existing = CACHE / f"{h}.json"
        if existing.exists() and json.loads(existing.read_text(encoding="utf-8")).get("_meta", {}).get("source") == "live":
            print(f"keep live  {spec.file}")
            continue
        ext = Extraction.model_validate(ground_truth(spec)).to_json()
        cache_store(h, ext, {"source": "bootstrap", "file": spec.file,
                             "note": "Generator ground truth. Replace with a live model reading via --live."},
                    committed=True)
        print(f"bootstrap  {spec.file} -> {h[:12]}")


def live(force: bool, pause: float) -> None:
    import pymupdf

    from app.config import get_settings
    from app.db import init_db
    from app.pipeline.extract import cache_store, live_extract

    init_db()
    s = get_settings()
    if not (s.gemini_api_key or s.groq_api_key):
        sys.exit("No API key configured in .env (GEMINI_API_KEY). Nothing to do.")
    for i, spec in enumerate(SPECS):
        path = INVOICES / spec.file
        h = sha(path)
        existing = CACHE / f"{h}.json"
        if existing.exists() and not force and \
                json.loads(existing.read_text(encoding="utf-8")).get("_meta", {}).get("source") == "live":
            print(f"cached     {spec.file}")
            continue
        if i:
            time.sleep(pause)
        data = path.read_bytes()
        pages = min(pymupdf.open(stream=data, filetype="pdf").page_count, 5)
        ext, meta = live_extract(data, pages, None)
        cache_store(h, ext, {**meta, "file": spec.file}, committed=True)
        print(f"live       {spec.file} ({meta['provider']}/{meta['model']}, {meta['tokens_in']}+{meta['tokens_out']} tokens)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--live", action="store_true")
    g.add_argument("--bootstrap", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--pause", type=float, default=8.0, help="seconds between live calls")
    a = ap.parse_args()
    bootstrap() if a.bootstrap else live(a.force, a.pause)
