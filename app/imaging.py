"""Input preparation and quality checks: the cheapest way to raise try-on accuracy is to
stop bad inputs before they cost a credit."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageOps

MAX_SIDE = 1600


def to_jpeg(img: Image.Image, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)   # drops EXIF (GPS etc.)
    return buf.getvalue()


def load(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)           # phone photos are often stored sideways
    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1])
        img = bg
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return img


def _gray(img: Image.Image) -> np.ndarray:
    g = img.convert("L")
    g.thumbnail((640, 640))
    return np.asarray(g, dtype=np.float32)


def sharpness(g: np.ndarray) -> float:
    """Variance of a discrete Laplacian (higher = sharper)."""
    lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(lap.var())


def person_checks(img: Image.Image) -> list[dict]:
    """Return a list of {level, msg}. level 'block' = don't spend a credit; 'warn' = may hurt quality."""
    w, h = img.size
    g = _gray(img)
    out = []
    if min(w, h) < 400:
        out.append({"level": "block", "msg": f"Photo is too small ({w}×{h}). Use at least 600 px on the short side."})
    if h / w < 1.15:
        out.append({"level": "warn", "msg": "Use a portrait, full-length photo. Landscape or close-up shots fit garments less accurately."})
    mean = g.mean()
    if mean < 55:
        out.append({"level": "warn", "msg": "Photo is quite dark. Face a window or turn on a light."})
    elif mean > 215:
        out.append({"level": "warn", "msg": "Photo is very bright or washed out."})
    clipped = float(((g < 5) | (g > 250)).mean())
    if clipped > 0.35:
        out.append({"level": "warn", "msg": "Large areas are pure black or white. Avoid strong backlight."})
    s = sharpness(g)
    if s < 25:
        out.append({"level": "warn", "msg": "Photo looks blurry. Hold the phone steady or use the timer."})
    return out


def trim_garment(img: Image.Image, tol: int = 18, pad_frac: float = 0.06) -> Image.Image:
    """Crop uniform background around a product photo and re-pad on white, so the garment
    fills the frame (product shots with huge margins place less accurately)."""
    a = np.asarray(img.convert("RGB"), dtype=np.int16)
    corners = np.array([a[0, 0], a[0, -1], a[-1, 0], a[-1, -1]])
    bg = np.median(corners, axis=0)
    diff = np.abs(a - bg).max(axis=2) > tol
    ys, xs = np.where(diff)
    if len(xs) < 50:
        return img
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    crop = img.crop((x0, y0, x1 + 1, y1 + 1))
    cw, ch = crop.size
    pad = int(max(cw, ch) * pad_frac)
    side_w, side_h = cw + 2 * pad, ch + 2 * pad
    canvas = Image.new("RGB", (side_w, side_h), tuple(int(c) for c in bg))
    canvas.paste(crop, (pad, pad))
    canvas.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return canvas
