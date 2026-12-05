"""Shared helpers for the key-art pipeline: one OpenRouter image call with a cost log and a
hard budget, plus chroma keying. Run the scripts with `uv run --with pillow --with numpy python`.

The API key is read from .env (OPENROUTER_API_KEY) and never printed.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SOURCE = HERE / "source"          # the owner's chosen key art (WebP masters, committed)
RAW = HERE / "raw"                # model output as it came back (WebP masters, committed)
OUT = ROOT / "static" / "art" / "keyart"
COSTS = HERE / "costs.csv"
MODEL = "google/gemini-3-pro-image"
BUDGET = float(os.environ.get("KEYART_BUDGET", "30"))
RESERVE = 0.30                    # refuse a call when less than this is left
_lock = threading.Lock()

STYLE = ("Handcrafted miniature film set rendered like a still from a premium 3D animated feature film: soft global illumination, "
         "warm rim light, rich materials, tilt-shift miniature depth of field, cozy toy-like detail.")


def _key() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("OPENROUTER_API_KEY missing from .env")


def spent() -> float:
    if not COSTS.exists():
        return 0.0
    with COSTS.open() as f:
        return sum(float(r["cost_usd"] or 0) for r in csv.DictReader(f))


def _log(job: str, status: str, cost: float, note: str = "") -> None:
    with _lock:
        new = not COSTS.exists()
        with COSTS.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time_utc", "job", "model", "status", "cost_usd", "note"])
            w.writerow([time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), job, MODEL, status, f"{cost:.4f}", note])


def data_uri(path: Path, max_side: int = 1536) -> str:
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=93)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def generate(job: str, prompt: str, out: Path, refs: list[Path] | None = None, aspect: str = "3:4",
             size: str = "2K", force: bool = False):
    """One image. Returns the PIL image (also saved to `out` as lossless-ish WebP). Skips if `out` exists."""
    from PIL import Image
    if out.exists() and not force:
        return Image.open(out)
    with _lock:
        left = BUDGET - spent()
    if left < RESERVE:
        raise SystemExit(f"BUDGET: ${spent():.2f} spent of ${BUDGET:.0f}; refusing {job}")
    content = [{"type": "text", "text": prompt}]
    for r in refs or []:
        content.append({"type": "image_url", "image_url": {"url": data_uri(r)}})
    body = {"model": MODEL, "modalities": ["image", "text"], "image_config": {"aspect_ratio": aspect, "image_size": size},
            "messages": [{"role": "user", "content": content}], "usage": {"include": True}}
    err = ""
    for attempt in range(3):
        cost = 0.0
        try:
            req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
                                         headers={"Authorization": f"Bearer {_key()}", "Content-Type": "application/json",
                                                  "X-Title": "Break the Bot"})
            r = json.load(urllib.request.urlopen(req, timeout=400))
            cost = float((r.get("usage") or {}).get("cost") or 0)
            if "error" in r:
                raise RuntimeError(str(r["error"])[:160])
            imgs = r["choices"][0]["message"].get("images") or []
            if not imgs:
                _log(job, "no-image", cost)
                raise RuntimeError("no image in reply")
            raw = base64.b64decode(imgs[0]["image_url"]["url"].split(",", 1)[1])
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp")
            im.save(tmp, "WEBP", quality=95, method=5)
            tmp.replace(out)
            _log(job, "ok", cost, f"{im.size[0]}x{im.size[1]}")
            return im
        except Exception as e:  # noqa: BLE001 - network and API errors are retried, then reported
            err = str(e)[:160]
            time.sleep(4 + attempt * 6)
    _log(job, "fail", 0.0, err)
    raise RuntimeError(f"{job}: {err}")


# ---------------------------------------------------------------- chroma key
def key_out(im, chroma: str = "green"):
    """RGB on a flat chroma background -> RGBA with soft edges and the spill removed."""
    import numpy as np
    from PIL import Image, ImageFilter
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    if chroma == "green":
        other = np.maximum(r, b)
        d = g - other
    else:  # magenta
        other = g
        d = np.minimum(r, b) - g
    # d is large on the key colour, ~0 or negative on the subject.
    lo, hi = 28.0, 90.0
    alpha = 1.0 - np.clip((d - lo) / (hi - lo), 0, 1)
    # Despill: pull the key channel(s) back to the other channels wherever they exceed them.
    if chroma == "green":
        g2 = np.where(g > other, other + (g - other) * 0.0, g)
        a[..., 1] = np.where(d > 4, np.minimum(g, other + 4), g2)
    else:
        lim = g + 4
        mag = d > 4
        # keep the redder / bluer of the two as is, clamp the lesser so pinks survive as much as possible
        a[..., 0] = np.where(mag, np.minimum(r, np.maximum(lim, r - d)), r)
        a[..., 2] = np.where(mag, np.minimum(b, np.maximum(lim, b - d)), b)
    al = Image.fromarray((alpha * 255).astype("uint8"))
    # Erode a hair and feather, so no key-coloured fringe survives.
    al = al.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    out = Image.fromarray(np.clip(a, 0, 255).astype("uint8")).convert("RGBA")
    out.putalpha(al)
    return out


def largest_blobs(rgba, keep_frac: float = 0.012):
    """Drop specks: clear connected alpha regions smaller than keep_frac of the largest one's area."""
    import numpy as np
    from PIL import Image
    try:
        from scipy import ndimage
    except ImportError:
        return rgba
    al = np.asarray(rgba.getchannel("A"))
    lab, n = ndimage.label(al > 40)
    if n <= 1:
        return rgba
    sizes = ndimage.sum(al > 40, lab, range(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= sizes.max() * keep_frac
    mask = keep[lab] | (al <= 40)
    al2 = np.where(mask, al, 0).astype("uint8")
    out = rgba.copy()
    out.putalpha(Image.fromarray(al2))
    return out
