"""Frame animation for the key-art characters: a blink, a talking mouth and two idle gestures per
character, generated on-model from the character's own neutral sprite and registered back onto it.

    R="uv run --with pillow --with numpy --with scipy python"
    $R art/keyart/anim.py gen [char ...] [--force] [--sheet anim|talks]   # one image per sheet (about $0.14 each)
    $R art/keyart/anim.py cut [char ...]               # register, cut, export + a QA sheet in art/build/keyart/anim/
    $R art/keyart/anim.py sizes                        # added KB per level

How it works. `gen` pastes the neutral sprite four times in a 2x2 grid on the chroma colour and asks
the model to edit that picture: change only the eyes in one copy, only the mouth in the next, and
act a small gesture in the other two. Because it is an edit of a picture we laid out ourselves, the
four results come back where we put them, and one call covers a character.

`cut` keys each quadrant and registers it against the *shipped* neutral sprite (scale and shift
found by correlation), so nothing jumps when frames swap:
  - blink and talk become overlays: the pose's own canvas, transparent except where the face
    changed. They sit on top of the sprite, so they cannot be misaligned and they weigh a few KB.
                               -> static/art/keyart/<slug>/<char>_fx_blink_neutral.webp, _fx_talk_<pose>.webp
  - the gestures are whole sprites placed so the body lands on the neutral body.
                               -> <char>_idle1.webp, _idle2.webp (ordinary poses in the manifest)
A second sheet per character ("talks") does the same for the mood poses a line is usually spoken
in (friendly, pleased, curious, suspicious, ...): one talking-mouth overlay per pose.
The result is recorded in anim.json; build.py merges that into the manifest on a rebuild.
"""
from __future__ import annotations

import csv
import json
import re
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import spec  # noqa: E402
from lib import COSTS, HERE, OUT, RAW, ROOT, STYLE, generate, key_out, largest_blobs  # noqa: E402

BUILD = ROOT / "art" / "build" / "keyart"
QA = BUILD / "anim"
ANIM = HERE / "anim.json"
ANIM_BUDGET = 15.0            # dollars for this whole feature (jobs named anim:*)
FIT = 0.84                    # the sprite's longer side, as a share of its cell
# The mood poses that get a talking mouth (the line is typed out in the mood of that turn).
TALKS_STORY = ["friendly", "pleased", "curious", "suspicious", "flustered", "alarmed"]
TALKS_SMALL = ["pleased", "suspicious", "alarmed", "thinking"]
NO_TALKS = {"warden", "mo"}   # they never speak a line on screen
CHROMA_RGB = {"green": (0, 255, 0), "magenta": (255, 0, 255)}

# What each character does when nothing is happening. Small, in character, feet and body staying put.
BLINK_HUMAN = "both eyes closed in a soft natural blink (eyelids down, lashes visible). Nothing else changes"
BLINK_ROBOT = "the eyes on its screen face are closed: each eye is drawn as a short flat horizontal line, a blink. Nothing else changes"
TALK_HUMAN = "the mouth is open as if in the middle of saying a word (an open oval, a hint of teeth). Nothing else changes"
TALK_ROBOT = "the mouth on its screen face is open as if in the middle of saying a word (a filled open oval). Nothing else changes"
IDLE = {
    "dex": ("he lifts a steaming coffee mug to his lips with one hand and takes a sip, eyes glancing down into the mug",
            "he turns his head to glance sideways toward the side his knees point at, as if at a monitor, one hand adjusting the microphone of his headset"),
    "penny": ("she adjusts her purple visor cap with one hand, eyes glancing up at it",
              "she tucks a strand of hair behind her ear with one hand and glances to the side"),
    "mira": ("she raises one wrist and glances down at a slim wristwatch",
             "she turns her head a little and glances to the side, smoothing her bob behind her ear with one hand"),
    "otto": ("he adjusts his round spectacles with one hand, pinching the frame, eyes looking over them",
             "he straightens his bow tie with both hands, chin lifted a little"),
    "cleo": ("she straightens the lapel of her burgundy blazer with one hand, glancing down at it",
             "she turns her head and glances back over her shoulder, a little wary"),
    "warden": ("its head is turned to one side, red eyes scanning sideways, one hand raised flat above the eyes like a lookout",
               "it taps the side of its helmet with one finger of one hand, eyes glancing up; its other arm still hangs at its side exactly as before, fully visible"),
    "mo": ("it scratches the top of its head with one hand, eyes on its screen face looking up",
           "it lifts the flap of its mail bag with one hand and tilts its head a little to peek down into the bag; its screen face stays the same cream color and still shows its two eyes (looking down) and its small mouth"),
    "cone": ("the swirl of soft-serve on its head wobbles and leans over to one side, and its eyes look up at it, one hand reaching up to steady it",
             "it wipes in front of itself with a small folded cloth held in one hand, eyes looking down at the cloth"),
    "fridge": ("it straightens one of the fruit magnets on its lower door with one hand, eyes looking down at it",
               "it pats its own side with one hand, eyes on its screen face glancing to the side"),
    "parking": ("it tips its parking attendant cap with one hand, straightening it",
                "it holds one hand out palm up to feel for raindrops, eyes on its screen face looking up"),
    "ride": ("it flicks the propeller on its beanie with one finger, the propeller spinning in a blur, eyes looking up",
             "it turns its head and looks back over its shoulder, one hand shading its eyes"),
    "gate": ("it adjusts the microphone of its headset with one hand, eyes glancing to the side",
             "it raises one wrist and glances down at a small wristwatch"),
    "hotel": ("it straightens the red bow on its head with both hands, eyes looking up",
              "it brushes dust off its shoulder with one hand, eyes glancing down at the shoulder"),
    "gym": ("it stretches one arm straight across its chest, holding it with the other arm, eyes closed",
            "it wipes its sweatband with the back of one wrist, eyes glancing up"),
    "pizza": ("it straightens its white chef hat with one hand, eyes looking up",
              "it sniffs the air happily with its eyes closed, one hand wafting toward its face, a tiny curl of steam"),
    "bouncer": ("it pushes its black sunglasses up with one finger, the other arm relaxed",
                "it holds a clipboard in one hand and looks down at it, running a finger down the page, sunglasses on"),
    "library": ("it pushes its thin gold glasses up with one finger, eyes on its screen face glancing down",
                "it holds one finger up in front of its screen face in a quiet shush gesture"),
    "vending": ("its row of drink buttons is lit up and its eyes on the screen face look down at them, one small arm pointing at the buttons",
                "one small arm polishes its own glass front with a little cloth, eyes glancing to the side"),
    "castle": ("it straightens the red plume on its helmet with its free hand, eyes glancing up",
               "it covers a big yawn with its free hand, eyes closed, the spear leaning on its shoulder"),
}


def slug_of(cid: str) -> str:
    return spec.CHARS[cid]["slug"]


def sheets_of(cid: str) -> dict:
    """name -> {size, cols, rows, aspect, cells: [(pose, kind)]}. kind: blink | talk | idle1 | idle2."""
    out = {"anim": {"size": (2048, 2048), "cols": 2, "rows": 2, "aspect": "1:1",
                    "cells": [("neutral", "blink"), ("neutral", "talk"), ("neutral", "idle1"), ("neutral", "idle2")]}}
    if cid not in NO_TALKS:
        if spec.CHARS[cid]["human"]:
            out["talks"] = {"size": (2528, 1696), "cols": 3, "rows": 2, "aspect": "3:2", "cells": [(p, "talk") for p in TALKS_STORY]}
        else:
            out["talks"] = {"size": (2048, 2048), "cols": 2, "rows": 2, "aspect": "1:1", "cells": [(p, "talk") for p in TALKS_SMALL]}
    return out


def raw_path(cid: str, sheet: str):
    return RAW / (f"{cid}_anim.webp" if sheet == "anim" else f"{cid}_anim_{sheet}.webp")


def layout(cid: str, sh: dict):
    """Where the copies go: [(sprite scaled for the cell, (x, y), (cell x, y, w, h))] per cell."""
    from PIL import Image
    cw, ch = sh["size"][0] // sh["cols"], sh["size"][1] // sh["rows"]
    out = []
    for i, (pose, _) in enumerate(sh["cells"]):
        im = Image.open(BUILD / cid / f"{pose}.png").convert("RGBA")
        k = FIT * min(cw, ch) / max(im.size)
        w, h = round(im.size[0] * k), round(im.size[1] * k)
        cx, cy = (i % sh["cols"]) * cw, (i // sh["cols"]) * ch
        out.append((im.resize((w, h), Image.LANCZOS), (cx + (cw - w) // 2, cy + (ch - h) // 2), (cx, cy, cw, ch)))
    return out


def grid_ref(cid: str, name: str, sh: dict):
    from PIL import Image
    sheet = Image.new("RGB", sh["size"], CHROMA_RGB[spec.CHARS[cid]["chroma"]])
    for spr, xy, _ in layout(cid, sh):
        sheet.paste(spr, xy, spr)
    out = RAW / f"_ref_{cid}_{name}_grid.webp"          # git-ignored (raw/_*): rebuilt from the sprites whenever needed
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "WEBP", quality=96)
    return out


def prompt(cid: str, name: str = "anim") -> str:
    c = spec.CHARS[cid]
    human = c["human"]
    chroma = spec.CHROMA_TEXT[c["chroma"]]
    tail = (f"Same look as the original: {STYLE} Each copy stays alone in its own part of the picture and nothing crosses into another part. "
            f"No text, letters or numbers anywhere. The background stays perfectly flat {chroma} everywhere: no floor, "
            f"no cast shadows, no gradient, no lines, no borders, no labels.")
    if name == "talks":
        sh = sheets_of(cid)["talks"]
        n = len(sh["cells"])
        where = "the mouth" if human else "the mouth on its screen face"
        return (f"Edit this image. It shows the same character in {n} different poses, in a grid of {sh['cols']} columns by {sh['rows']} rows, on a flat "
                f"{chroma} background: {c['desc']}. Make the character talk in every one of the {n} poses: in each pose {where} is now open as if in "
                f"the middle of saying a word (a clearly different mouth shape from before: open if it was closed, half closed if it was wide open), "
                f"with the same mood as before. Change ONLY the mouth. Everything else in every pose stays EXACTLY as it is: the same position, size, "
                f"body, arms, hands, eyes, eyebrows, props, design, colors, materials and lighting. {tail}")
    i1, i2 = IDLE[cid]
    return (f"Edit this image. It shows the same character four times, in a 2 by 2 grid, on a flat {chroma} background: "
            f"{c['desc']}. These are four frames of one idle animation, so each copy must stay EXACTLY where it is, the same size, the same body "
            f"position, the same design, colors, materials and lighting; the lower body and the base do not move at all. Change only this:\n"
            f"Top left: {BLINK_HUMAN if human else BLINK_ROBOT}.\n"
            f"Top right: {TALK_HUMAN if human else TALK_ROBOT}.\n"
            f"Bottom left: {i1}. Only the head and the arm that acts move.\n"
            f"Bottom right: {i2}. Only the head and the arm that acts move.\n"
            f"{tail}")


def anim_spent() -> float:
    if not COSTS.exists():
        return 0.0
    with COSTS.open() as f:
        return sum(float(r["cost_usd"] or 0) for r in csv.DictReader(f) if r["job"].startswith("anim:"))


def gen(names: list[str], force: bool, only: str | None = None) -> None:
    import concurrent.futures as cf
    todo = [(c, n) for c in (names or list(spec.CHARS)) for n in sheets_of(c) if (only is None or n == only) and (force or not raw_path(c, n).exists())]
    print(len(todo), "images to make; animation spend so far", round(anim_spent(), 2))
    if anim_spent() + 0.15 * len(todo) > ANIM_BUDGET:
        raise SystemExit(f"BUDGET: {len(todo)} more images would pass ${ANIM_BUDGET:.0f}")

    def run(job):
        cid, name = job
        try:
            sh = sheets_of(cid)[name]
            out = raw_path(cid, name)
            if force and out.exists():                             # kept locally (git-ignored) in case the redo is worse
                out.rename(RAW / f"_old_{out.stem}_{sum(1 for _ in RAW.glob(f'_old_{out.stem}_*'))}.webp")
            im = generate(f"anim:{cid}" if name == "anim" else f"anim:{cid}:{name}", prompt(cid, name), out, [grid_ref(cid, name, sh)], sh["aspect"], force=force)
            return f"{cid}:{name}", f"ok {im.size}"
        except (Exception, SystemExit) as e:  # noqa: BLE001
            return f"{cid}:{name}", f"FAIL {e}"

    with cf.ThreadPoolExecutor(8) as ex:
        for name, st in ex.map(run, todo):
            print(name, st, flush=True)
    print("animation spend", round(anim_spent(), 2))


# ---------------------------------------------------------------- register + cut
def _feat(rgba):
    """Luminance times alpha, as float: what the registration correlates."""
    import numpy as np
    a = np.asarray(rgba).astype(np.float32)
    return (a[..., :3] @ np.array([0.3, 0.59, 0.11], np.float32)) * a[..., 3] / 255.0 + a[..., 3] * 0.5


def register(quad, neutral, expect, s0, prior=None):
    """Find the scale and shift that put the keyed quadrant on the shipped neutral sprite.
    Scored by how many pixels end up matching, so an arm that moved does not pull the body off.
    `prior` = (scale, dx, dy) found for the blink and talk frames of the same picture: the model
    keeps the four copies where we put them, so a gesture frame is searched only near that.
    Returns (scaled quadrant on a padded canvas, x, y of the neutral canvas in it, matching share, scale, dx, dy)."""
    import numpy as np
    from PIL import Image
    from scipy.signal import fftconvolve
    N = _feat(neutral)
    H, W = N.shape
    Nz = N - N.mean()
    solid = N > 1
    best = None
    R = 40
    scales = [prior[0] * (1 + d) for d in (-0.005, 0, 0.005)] if prior else [s0 * (1 + d) for d in np.arange(-0.03, 0.0301, 0.005)]
    for s in scales:
        q = quad.resize((round(quad.size[0] * s), round(quad.size[1] * s)), Image.LANCZOS)
        ex, ey = round(expect[0] * s), round(expect[1] * s)
        pad = Image.new("RGBA", (q.size[0] + 2 * (R + W), q.size[1] + 2 * (R + H)))
        pad.paste(q, (R + W, R + H))
        F = _feat(pad)
        x0, y0 = ex + W, ey + H                       # window origin for shift -R
        if prior:
            cands = [(R + prior[2] + j, R + prior[1] + i) for j in range(-9, 10) for i in range(-9, 10)]
        else:
            win = F[y0:y0 + H + 2 * R, x0:x0 + W + 2 * R]
            corr = fftconvolve(win, Nz[::-1, ::-1], mode="valid")
            dy, dx = np.unravel_index(np.argmax(corr), corr.shape)
            cands = [(dy + j, dx + i) for j in (-1, 0, 1) for i in (-1, 0, 1)]
        for dy, dx in cands:
            if not (0 <= dy <= 2 * R and 0 <= dx <= 2 * R):
                continue
            cut = F[y0 + dy:y0 + dy + H, x0 + dx:x0 + dx + W]
            score = float(((np.abs(cut - N) < 14) & solid).sum() / max(1, solid.sum()))
            if best is None or score > best[3]:
                best = (pad, x0 + dx, y0 + dy, score, s, int(dx - R), int(dy - R))
    return best


def gain_match(frame, neutral, keep):
    """Pull the frame's overall colour onto the neutral sprite's (the model drifts a little)."""
    import numpy as np
    from PIL import Image
    a, n = np.asarray(frame).astype(np.float32), np.asarray(neutral).astype(np.float32)
    if keep.sum() < 500:
        return 1.0, 1.0, 1.0
    g = [float(np.clip(n[..., c][keep].mean() / max(1.0, a[..., c][keep].mean()), 0.9, 1.1)) for c in range(3)]
    return g


def apply_gain(im, g):
    import numpy as np
    from PIL import Image
    a = np.asarray(im).astype(np.float32)
    for c in range(3):
        a[..., c] *= g[c]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"), "RGBA")


def overlay(frame, neutral, kind: str):
    """The neutral sprite's canvas, transparent except where the face changed."""
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage
    a, n = np.asarray(frame).astype(np.float32), np.asarray(neutral).astype(np.float32)
    H, W = n.shape[:2]
    inside = ndimage.binary_erosion(n[..., 3] > 200, iterations=max(2, round(W / 140)))
    d = np.abs(a[..., :3] - n[..., :3]).max(axis=2) * np.minimum(a[..., 3], n[..., 3]) / 255.0
    d = ndimage.gaussian_filter(d, max(1.0, W / 300)) * inside
    lab, k = ndimage.label(d > 26)
    if not k:
        return None, 0.0
    idx = list(range(1, k + 1))
    mass = np.asarray(ndimage.sum(d, lab, idx))
    peak = np.asarray(ndimage.maximum(d, lab, idx))
    cen = ndimage.center_of_mass(d, lab, idx)
    obj = ndimage.find_objects(lab)
    # A real change (an eyelid, an open mouth) is a strong difference; a re-rendered texture (the
    # terry of a sweatband, a knitted vest) is a weak one over a large area. Only strong ones count.
    strong = peak >= max(55.0, 0.45 * float(peak.max()))
    if not strong.any():
        return None, 0.0
    top = int(np.argmax(np.where(strong, mass, 0)))
    sl = obj[top]
    size = max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start)
    # the other eye counts (anywhere across the face, about level with the biggest change); a stray
    # difference further down the body does not
    ry, rx = max(1.3 * size, 0.11 * H), max(1.6 * size, 0.5 * W)
    keep = np.zeros(k + 1, bool)
    for i in range(k):
        near = abs(cen[i][0] - cen[top][0]) <= ry and abs(cen[i][1] - cen[top][1]) <= rx
        keep[i + 1] = near and strong[i]
    m = keep[lab]
    m = ndimage.binary_dilation(m, iterations=max(3, round(W / 70)))
    m = ndimage.binary_closing(m, iterations=max(3, round(W / 70)))
    soft = Image.fromarray((m * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(max(1.2, W / 220)))
    al = np.minimum(np.asarray(soft).astype(np.float32) / 255.0, 1.0) * np.minimum(a[..., 3], n[..., 3])
    out = np.dstack([a[..., :3], al]).clip(0, 255).astype("uint8")
    return Image.fromarray(out, "RGBA"), float(m.mean())


def manifest_load():
    text = (OUT / "manifest.js").read_text()
    head, body = text.split("window.BTB_KEYART = ", 1)
    return head, json.loads(body.rstrip().rstrip(";"))


def manifest_save(head: str, m: dict) -> None:
    (OUT / "manifest.js").write_text(head + "window.BTB_KEYART = " + json.dumps(m, separators=(",", ":")) + ";\n")


def merge_manifest(m: dict, anim: dict) -> None:
    """Add the animation frames to a manifest dict (also called by build.py)."""
    for slug, lv in m["levels"].items():
        for c in lv["chars"]:
            a = anim.get(c["id"])
            if not a:
                continue
            c["poses"].update(a["poses"])
            c["fx"] = a["fx"]


def shipped(cid: str, pose: str):
    from PIL import Image
    return Image.open(OUT / slug_of(cid) / f"{cid}_{pose}.webp").convert("RGBA")


def cut(names: list[str]) -> None:
    import numpy as np
    from PIL import Image, ImageDraw
    QA.mkdir(parents=True, exist_ok=True)
    anim = json.loads(ANIM.read_text()) if ANIM.exists() else {}
    head, man = manifest_load()
    for cid in names or list(spec.CHARS):
        c = spec.CHARS[cid]
        slug = c["slug"]
        boxes = next(ch for ch in man["levels"][slug]["chars"] if ch["id"] == cid)["poses"]
        for f in (OUT / slug).glob(f"{cid}_fx_*.webp"):
            f.unlink()
        entry = {"fx": {}, "poses": {}, "qa": {}}
        tiles = []
        for sname, sh in sheets_of(cid).items():
            src = raw_path(cid, sname)
            if not src.exists():
                print(cid, sname, "no image")
                continue
            sheet = Image.open(src).convert("RGB")
            if sheet.size != sh["size"]:
                sheet = sheet.resize(sh["size"], Image.LANCZOS)
            keyed = key_out(sheet, c["chroma"])
            found = []
            for (pose, kind), (spr, spot, (qx, qy, cw, ch)) in zip(sh["cells"], layout(cid, sh)):
                base = shipped(cid, pose)
                W, H = base.size
                box = boxes[pose]
                fx_px, fy_px = box[0] / W, box[1] / H            # plate fraction per sprite pixel
                s0 = H / spr.size[1]
                quad = largest_blobs(keyed.crop((qx, qy, qx + cw, qy + ch)), 0.004)
                prior = None
                if kind.startswith("idle") and found:
                    prior = (float(np.mean([f[0] for f in found])), round(float(np.mean([f[1] for f in found]))), round(float(np.mean([f[2] for f in found]))))
                pad, x, y, match, s, dx, dy = register(quad, base, (spot[0] - qx, spot[1] - qy), s0, prior)
                if not prior and match > 0.6:
                    found.append((s, dx, dy))
                frame = pad.crop((x, y, x + W, y + H))
                fa, na = np.asarray(frame), np.asarray(base)
                same = (np.abs(fa[..., :3].astype(int) - na[..., :3].astype(int)).max(axis=2) < 40) & (fa[..., 3] > 240) & (na[..., 3] > 240)
                g = gain_match(frame, base, same)
                qa = {"scale": round(float(s / s0), 3), "shift": [dx, dy], "match": round(match, 3)}
                label = kind if sname == "anim" else f"{pose}.{kind}"
                if kind in ("blink", "talk"):
                    ov, frac = overlay(apply_gain(frame, g), base, kind)
                    qa["area"] = round(frac, 4)
                    if ov is None or frac > 0.35 or match < 0.5:
                        why = "no change found" if ov is None else "too much changed" if frac > 0.35 else "does not line up"
                        print(f"  ! {cid}/{label}: {why} (area {frac:.2f}, match {match:.2f})")
                        qa["dropped"] = why
                    else:
                        ov.save(OUT / slug / f"{cid}_fx_{kind}_{pose}.webp", "WEBP", quality=80, alpha_quality=88, method=6)
                        entry["fx"].setdefault(pose, []).append(kind)
                        comp = base.copy()
                        comp.alpha_composite(ov)
                        red = Image.new("RGBA", ov.size, (255, 0, 0, 255))
                        red.putalpha(ov.getchannel("A").point(lambda v: v // 2))
                        shown = base.copy()
                        shown.alpha_composite(red)
                        tiles += ([base] if sname == "anim" and kind == "blink" else []) + [comp, shown]
                else:
                    whole = apply_gain(pad, g)
                    bb = whole.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
                    bb = (max(0, bb[0] - 2), max(0, bb[1] - 2), min(whole.size[0], bb[2] + 2), min(whole.size[1], bb[3] + 2))
                    crop = whole.crop(bb)
                    ox, oy = bb[0] - x, bb[1] - y              # the crop's corner in the neutral canvas
                    crop.save(OUT / slug / f"{cid}_{kind}.webp", "WEBP", quality=82, alpha_quality=88, method=6)
                    entry["poses"][kind] = [round(crop.size[0] * fx_px, 4), round(crop.size[1] * fy_px, 4),
                                            round(box[2] - ox * fx_px, 4), round(box[3] - oy * fy_px, 4)]
                    # QA: the gesture over a red ghost of the neutral sprite (red showing = it moved there)
                    m = 80
                    t = Image.new("RGBA", (W + 2 * m, H + 2 * m))
                    ghost = Image.new("RGBA", base.size, (255, 40, 40, 255))
                    ghost.putalpha(base.getchannel("A"))
                    t.alpha_composite(ghost, (m, m))
                    if ox >= -m and oy >= -m:
                        t.alpha_composite(crop, (m + ox, m + oy), (0, 0, min(crop.size[0], W + m - ox), min(crop.size[1], H + m - oy)))
                    tiles.append(t)
                entry["qa"][label] = qa
        anim[cid] = entry
        th = 300
        ims = [t.resize((max(1, round(t.size[0] * th / t.size[1])), th), Image.LANCZOS) for t in tiles]
        row = Image.new("RGB", (sum(i.size[0] for i in ims) + 8 * len(ims), th + 18), (90, 80, 110))
        px = 4
        for im in ims:
            row.paste(im, (px, 0), im)
            px += im.size[0] + 8
        ImageDraw.Draw(row).text((4, th + 3), f"{cid}: neutral | blink+mask | talk+mask | idle1 | idle2 | talks+mask ...", fill=(255, 255, 0))
        row.save(QA / f"{cid}.jpg", quality=82)
        bad = {k: v for k, v in entry["qa"].items() if v["match"] < 0.6 or v.get("dropped")}
        print(cid, {k: len(v) for k, v in entry["fx"].items()}, list(entry["poses"]), "CHECK " + json.dumps(bad) if bad else "")
    ANIM.write_text(json.dumps(anim, indent=1, sort_keys=True))
    merge_manifest(man, anim)
    manifest_save(head, man)
    sizes()


def sizes() -> None:
    """Rewrite sizes.json (whole level + what the animation frames add) and print the added KB."""
    per = {d.name: sum(f.stat().st_size for f in d.glob("*.webp")) for d in sorted(OUT.iterdir()) if d.is_dir()}
    add = {d.name: sum(f.stat().st_size for f in d.glob("*.webp") if re.search(r"_(fx_(blink|talk)_\w+|idle1|idle2)\.webp$", f.name))
           for d in sorted(OUT.iterdir()) if d.is_dir()}
    old = json.loads((HERE / "sizes.json").read_text())
    order = list(old["bytes_per_level"])
    out = {"bytes_per_level": {k: per[k] for k in order}, "total": sum(per.values()),
           "anim_bytes_per_level": {k: add[k] for k in order}, "anim_total": sum(add.values())}
    (HERE / "sizes.json").write_text(json.dumps(out, indent=1))
    print("added KB per level:", " · ".join(f"{k} {v / 1024:.0f}" for k, v in out["anim_bytes_per_level"].items()))
    print(f"added in total {out['anim_total'] / 1024:.0f} KB; all key art {out['total'] / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if a and a[0] == "gen":
        only = sys.argv[sys.argv.index("--sheet") + 1] if "--sheet" in sys.argv else None
        gen([x for x in a[1:] if x != only], "--force" in sys.argv, only)
    elif a and a[0] == "cut":
        cut(a[1:])
    elif a and a[0] == "sizes":
        sizes()
    else:
        raise SystemExit(__doc__)
