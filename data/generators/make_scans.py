"""Turn chosen text PDFs into image-only "phone scans": 150 dpi, slight rotation, blur, noise, paper tint,
JPEG quality ~60, plus an optional rubber stamp or a handwritten-looking tick.

Reads data/generators/_build/<file>, writes data/invoices/<file>. Deterministic (seeded).
Run: python data/generators/make_scans.py
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from invoice_specs import SPECS  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "data" / "generators" / "_build"
OUT = ROOT / "data" / "invoices"
DPI = 150


def _font(size: int):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def add_stamp(img: Image.Image, text: str) -> Image.Image:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font = _font(30)
    lines = text.split("\n")
    w = max(d.textlength(t, font=font) for t in lines) + 40
    h = 44 * len(lines) + 24
    x, y = img.width * 0.52, img.height * 0.70
    red = (178, 34, 34, 170)
    d.rounded_rectangle([x, y, x + w, y + h], radius=10, outline=red, width=5)
    d.rounded_rectangle([x + 8, y + 8, x + w - 8, y + h - 8], radius=8, outline=red, width=2)
    for i, t in enumerate(lines):
        d.text((x + 20, y + 16 + i * 44), t, font=font, fill=red)
    layer = layer.rotate(9, resample=Image.BICUBIC, center=(x + w / 2, y + h / 2))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def add_tick(img: Image.Image) -> Image.Image:
    d = ImageDraw.Draw(img)
    x, y = img.width * 0.78, img.height * 0.11
    blue = (35, 60, 140)
    pts = [(x, y + 18), (x + 10, y + 30), (x + 14, y + 33), (x + 40, y - 6)]
    d.line(pts, fill=blue, width=5, joint="curve")
    d.text((x + 46, y - 4), "recd 19/11", font=_font(22), fill=blue)
    return img


def scanify(src: Path, dst: Path, angle: float, seed: int, stamp: str | None = None, tick: bool = False) -> None:
    rng = np.random.default_rng(seed)
    doc = pymupdf.open(src)
    out = pymupdf.open()
    for page in doc:
        pix = page.get_pixmap(dpi=DPI)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if stamp:
            img = add_stamp(img, stamp)
        if tick:
            img = add_tick(img)
        img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(236, 233, 224))
        img = img.filter(ImageFilter.GaussianBlur(radius=0.7))
        arr = np.asarray(img).astype(np.float32)
        # paper tint + uneven lighting + sensor noise
        arr *= np.array([0.97, 0.955, 0.92], dtype=np.float32)
        gy = np.linspace(1.0, 0.93, arr.shape[0], dtype=np.float32)[:, None, None]
        gx = np.linspace(0.97, 1.0, arr.shape[1], dtype=np.float32)[None, :, None]
        arr = arr * gy * gx + rng.normal(0, 7.0, arr.shape).astype(np.float32)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=60)
        rect = page.rect
        new = out.new_page(width=rect.width, height=rect.height)
        new.insert_image(new.rect, stream=buf.getvalue())
    out.set_metadata({"producer": "Scanner", "creator": "Mobile Scan"})
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.save(dst, garbage=4, deflate=True, no_new_id=True)


def main():
    for spec in SPECS:
        if not spec.scan:
            continue
        o = spec.scan_options
        scanify(BUILD / spec.file, OUT / spec.file, angle=o.get("angle", 1.0), seed=o.get("seed", 0),
                stamp=o.get("stamp"), tick=o.get("tick", False))
        print(f"scanned {spec.file}")


if __name__ == "__main__":
    main()
