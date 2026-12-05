"""Turn the masters into what the game ships: plates, win plates, thumbnails, sprites and
static/art/keyart/manifest.js.

    uv run --with pillow --with numpy --with scipy python art/keyart/build.py            # everything
    uv run --with pillow --with numpy --with scipy python art/keyart/build.py auto       # (re)guess placements missing from place.json
    uv run --with pillow --with numpy --with scipy python art/keyart/build.py check out.jpg [slug ...]   # chosen image vs plate + sprite, side by side

place.json holds the hand-tuned part: where each character's base sits in its plate (`at`), how
big one sheet cell is in plate heights (`s`), the polygon that hides what is behind the desk
(`clip`), and per level the focus point and zoom of the camera.
Sprites are sized for a 390 px wide phone at 3x (the plate is PLATE_W wide), never upscaled.
"""
from __future__ import annotations

import json
import re
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import spec  # noqa: E402
from lib import HERE, OUT, RAW, ROOT, SOURCE  # noqa: E402

BUILD = ROOT / "art" / "build" / "keyart"
PLACE = HERE / "place.json"
ANIM = HERE / "anim.json"
ANIM_FILE = re.compile(r"_(fx_(blink|talk)_\w+|idle1|idle2)\.webp$")
PLATE_W, PLATE_H = 1200, 1600
THUMB_W = 420
VERSION = 1


def load_place() -> dict:
    return json.loads(PLACE.read_text()) if PLACE.exists() else {"levels": {}, "chars": {}}


def meta(cid: str) -> dict:
    p = BUILD / cid / "meta.json"
    return json.loads(p.read_text()) if p.exists() else {}


def chars_of(slug: str) -> list[str]:
    return [cid for cid, c in spec.CHARS.items() if c["slug"] == slug]


# ---------------------------------------------------------------- first guess from the picture
def guess(cid: str) -> dict:
    """Where the character was: the part of its crop box that changed between the chosen image and the plate."""
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage
    c = spec.CHARS[cid]
    src = Image.open(SOURCE / f"{c['slug']}.webp").convert("RGB").resize((600, 800), Image.LANCZOS)
    pl = Image.open(RAW / f"{c['slug']}_plate.webp").convert("RGB").resize((600, 800), Image.LANCZOS)
    d = np.abs(np.asarray(src.filter(ImageFilter.GaussianBlur(2))).astype(int) - np.asarray(pl.filter(ImageFilter.GaussianBlur(2))).astype(int)).sum(axis=2)
    x0, y0, x1, y1 = c["crop"]
    box = np.zeros_like(d, bool)
    box[int(y0 * 800):int(y1 * 800), int(x0 * 600):int(x1 * 600)] = True
    mask = ndimage.binary_opening((d > 70) & box, iterations=2)
    lab, n = ndimage.label(mask)
    if not n:
        return {"at": [(x0 + x1) / 2, y1], "s": (y1 - y0) * 1.2, "clip": None}
    big = 1 + int(np.argmax(ndimage.sum(mask, lab, range(1, n + 1))))
    ys, xs = np.nonzero(lab == big)
    bx0, bx1, by0, by1 = xs.min() / 600, (xs.max() + 1) / 600, ys.min() / 800, (ys.max() + 1) / 800
    m = meta(cid).get("neutral")
    if not m:
        return {"at": [(bx0 + bx1) / 2, by1], "s": by1 - by0, "clip": None}
    half = "upper thighs" in c["view"]
    # plate heights per sheet cell: match the width for a half figure, the height for a whole one
    if half:
        s = (bx1 - bx0) * 0.75 / (m["w"] / m["cell_h"])        # width in plate heights
    else:
        s = (by1 - by0) / (m["h"] / m["cell_h"])
    top = by0
    at = [round((bx0 + bx1) / 2, 4), round(top + m["ay"] / m["cell_h"] * s, 4)]
    clip = None
    if half:
        # hide everything below the desk edge: the lower contour of the changed area
        cols = {}
        for x, y in zip(xs, ys):
            cols[x] = max(cols.get(x, 0), y)
        keys = sorted(cols)
        vals = np.array([cols[k] for k in keys], float)
        vals = ndimage.median_filter(vals, size=max(3, len(vals) // 6))
        edge = float(np.percentile(vals, 60)) / 800
        clip = [[0, 0], [1, 0], [1, round(edge, 4)], [0, round(edge, 4)]]
    return {"at": at, "s": round(s, 4), "clip": clip}


def auto() -> None:
    place = load_place()
    for slug in spec.SLUGS:
        ids = chars_of(slug)
        for cid in ids:
            if cid not in place["chars"]:
                place["chars"][cid] = guess(cid)
                print("guessed", cid, place["chars"][cid])
        if slug not in place["levels"]:
            at = place["chars"][ids[0]]["at"]
            m = meta(ids[0]).get("neutral", {"h": 1, "cell_h": 1})
            face = at[1] - m["h"] / m["cell_h"] * place["chars"][ids[0]]["s"] * 0.72
            place["levels"][slug] = {"focus": [round(at[0], 3), round(face, 3)], "zoom": 1.0, "particles": None}
    PLACE.write_text(json.dumps(place, indent=1))


# ---------------------------------------------------------------- geometry shared by export and check
def pose_box(cid: str, pose: str, place: dict):
    """(w, h, ax, ay) of a pose in plate fractions (w and ax of the plate width, h and ay of its height)."""
    m = meta(cid)[pose]
    p = place["chars"][cid]
    o = p.get("poses", {}).get(pose, {})
    k = p["s"] / m["cell_h"] * o.get("k", 1)          # plate heights per sheet pixel
    w, h = m["w"] * k * 4 / 3, m["h"] * k
    ax, ay = m["ax"] * k * 4 / 3 - o.get("dx", 0), m["ay"] * k - o.get("dy", 0)
    return w, h, ax, ay


def composite(slug: str, place: dict, pose: str = "neutral", plate: str = "plate", width: int = 450):
    from PIL import Image, ImageDraw
    H = width * 4 // 3
    im = Image.open(RAW / f"{slug}_{plate}.webp").convert("RGB").resize((width, H), Image.LANCZOS)
    for cid in chars_of(slug):
        if pose not in meta(cid):
            continue
        w, h, ax, ay = pose_box(cid, pose, place)
        p = place["chars"][cid]
        spr = Image.open(BUILD / cid / meta(cid)[pose]["file"]).resize((max(1, round(w * width)), max(1, round(h * H))), Image.LANCZOS)
        layer = Image.new("RGBA", (width, H))
        layer.paste(spr, (round((p["at"][0] - ax) * width), round((p["at"][1] - ay) * H)), spr)
        if p.get("clip"):
            mask = Image.new("L", (width, H), 0)
            ImageDraw.Draw(mask).polygon([(x * width, y * H) for x, y in p["clip"]], fill=255)
            layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", (width, H), 0), mask))
        im.paste(layer, (0, 0), layer)
    return im


def check(out: str, slugs: list[str], pose: str = "neutral") -> None:
    from PIL import Image, ImageDraw
    place = load_place()
    slugs = slugs or spec.SLUGS
    W = 450
    H = W * 4 // 3
    sh = Image.new("RGB", (len(slugs) * W * 2, H))
    for i, slug in enumerate(slugs):
        src = Image.open(SOURCE / f"{slug}.webp").convert("RGB").resize((W, H), Image.LANCZOS)
        comp = composite(slug, place, pose)
        d = ImageDraw.Draw(comp)
        for g in range(1, 10):                     # a 10% grid to read coordinates off
            d.line((g * W // 10, 0, g * W // 10, H), fill=(255, 255, 255) if g == 5 else (140, 140, 140), width=1)
            d.line((0, g * H // 10, W, g * H // 10), fill=(255, 255, 255) if g == 5 else (140, 140, 140), width=1)
        sh.paste(src, (i * 2 * W, 0))
        sh.paste(comp, (i * 2 * W + W, 0))
    sh.save(out, quality=85)


# ---------------------------------------------------------------- export
def export(only: list[str]) -> None:
    from PIL import Image
    place = load_place()
    manifest = {"v": VERSION, "base": "/static/art/keyart/", "levels": {}}
    sizes = {}
    for slug in spec.SLUGS:
        lv = place["levels"][slug]
        d = OUT / slug
        d.mkdir(parents=True, exist_ok=True)
        do = not only or slug in only
        if do:
            for f in d.glob("*.webp"):
                if not ANIM_FILE.search(f.name):          # the animation frames belong to anim.py
                    f.unlink()
            Image.open(RAW / f"{slug}_plate.webp").convert("RGB").resize((PLATE_W, PLATE_H), Image.LANCZOS).save(d / "plate.webp", "WEBP", quality=78, method=6)
            Image.open(RAW / f"{slug}_win.webp").convert("RGB").resize((PLATE_W, PLATE_H), Image.LANCZOS).save(d / "win.webp", "WEBP", quality=74, method=6)
            # the thumbnail is the composition the owner chose, rebuilt from plate + neutral sprite so it has no stray text
            composite(slug, place, "neutral", "plate", THUMB_W).save(d / "thumb.webp", "WEBP", quality=72, method=6)
        entry = {"focus": lv["focus"], "zoom": lv.get("zoom", 1), "particles": lv.get("particles"), "chars": []}
        for cid in chars_of(slug):
            p = place["chars"][cid]
            poses = {}
            for pose, m in meta(cid).items():
                w, h, ax, ay = pose_box(cid, pose, place)
                name = pose.replace("tool:", "tool_")
                poses[name] = [round(w, 4), round(h, 4), round(ax, 4), round(ay, 4)]
                if do:
                    zoom = max(1.0, min(1.6, lv.get("zoom", 1)))
                    tw = min(m["w"], max(24, round(w * PLATE_W * zoom)))
                    th = max(1, round(m["h"] * tw / m["w"]))
                    spr = Image.open(BUILD / cid / m["file"]).resize((tw, th), Image.LANCZOS)
                    spr.save(d / f"{cid}_{name}.webp", "WEBP", quality=82, alpha_quality=88, method=6)
            c = {"id": cid, "agent": spec.CHARS[cid]["name"], "at": p["at"], "clip": p.get("clip"), "poses": poses}
            if p.get("z"):
                c["z"] = p["z"]
            entry["chars"].append(c)
        manifest["levels"][slug] = entry
    # The animation frames (anim.py: blink and talk overlays, idle gestures) are registered against the
    # exported sprites. After changing a neutral sprite or a placement, run `anim.py cut` again.
    anim = json.loads(ANIM.read_text()) if ANIM.exists() else {}
    for lv in manifest["levels"].values():
        for c in lv["chars"]:
            a = anim.get(c["id"])
            if a:
                c["poses"].update(a["poses"])
                c["fx"] = a["fx"]
    for slug in spec.SLUGS:
        sizes[slug] = sum(f.stat().st_size for f in (OUT / slug).glob("*.webp"))
    (OUT / "manifest.js").write_text(
        "// Generated by art/keyart/build.py from art/keyart/place.json and the cut sprites. Fractions of the 3:4 plate.\n"
        "window.BTB_KEYART = " + json.dumps(manifest, separators=(",", ":")) + ";\n")
    extra = {slug: sum(f.stat().st_size for f in (OUT / slug).glob("*.webp") if ANIM_FILE.search(f.name)) for slug in spec.SLUGS}
    (HERE / "sizes.json").write_text(json.dumps({"bytes_per_level": sizes, "total": sum(sizes.values()),
                                                 "anim_bytes_per_level": extra, "anim_total": sum(extra.values())}, indent=1))
    for slug, n in sizes.items():
        print(f"{slug:10s} {n / 1024:7.0f} KB")
    print(f"{'total':10s} {sum(sizes.values()) / 1024:7.0f} KB")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "auto":
        auto()
    elif a and a[0] == "check":
        pose = "neutral"
        if "--pose" in a:
            i = a.index("--pose")
            pose = a[i + 1]
            del a[i:i + 2]
        check(a[1], a[2:], pose)
    else:
        export(a)
