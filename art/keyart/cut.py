"""Cut the pose sheets into keyed sprites.

    uv run --with pillow --with numpy --with scipy python art/keyart/cut.py [char ...]

Reads art/keyart/raw/<char>_sheet<N>.webp, keys the chroma background, finds the empty gutters
of the 3x2 grid, and writes one transparent PNG per pose to art/build/keyart/<char>/ with a
meta.json (size, anchor, cell height). `pick.json` can point a pose at a different sheet cell
(a regenerated sheet) and can flip or skip one.
"""
from __future__ import annotations

import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import spec  # noqa: E402
from lib import HERE, RAW, ROOT, key_out, largest_blobs  # noqa: E402

BUILD = ROOT / "art" / "build" / "keyart"
PICK = json.loads((HERE / "pick.json").read_text()) if (HERE / "pick.json").exists() else {}


def groups(prof, min_gap: float, min_size: float) -> list[tuple[int, int]]:
    """Split a coverage profile into occupied spans separated by empty gaps. Spans smaller than
    min_size (a prop or a puff of smoke drawn apart) join their nearest neighbour.
    Returns cut bounds (start, end) per span, cut in the middle of the gaps."""
    import numpy as np
    n = len(prof)
    occ = prof > max(2, prof.max() * 0.004)
    idx = np.flatnonzero(occ)
    if not len(idx):
        return []
    spans = [[r[0], r[-1] + 1] for r in np.split(idx, np.flatnonzero(np.diff(idx) > min_gap * n) + 1)]
    changed = True
    while changed and len(spans) > 1:
        changed = False
        for i, (a, b) in enumerate(spans):
            if b - a < min_size * n:
                left = a - spans[i - 1][1] if i else 1e9
                right = spans[i + 1][0] - b if i + 1 < len(spans) else 1e9
                j = i - 1 if left <= right else i + 1
                spans[j] = [min(spans[j][0], a), max(spans[j][1], b)]
                del spans[i]
                changed = True
                break
    cuts = [0] + [(spans[i][1] + spans[i + 1][0]) // 2 for i in range(len(spans) - 1)] + [n]
    return [(cuts[i], cuts[i + 1]) for i in range(len(spans))]


def erase_rules(rgba):
    """The model sometimes draws thin dark grid lines despite being told not to. Erase long thin
    dark runs that have empty background on both sides (so a line crossing a character survives
    only where it touches the character)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(rgba).copy()
    al = a[..., 3]
    dark = (al > 40) & (a[..., :3].max(axis=2) < 70)
    H, W = al.shape
    gap = 9
    for axis, size, span in ((0, W, H), (1, H, W)):
        count = dark.sum(axis=axis)
        hot = np.flatnonzero(count > span * 0.22)
        if not len(hot):
            continue
        for band in np.split(hot, np.flatnonzero(np.diff(hot) > 2) + 1):
            lo, hi = band[0], band[-1]
            if hi - lo > 14 or lo - gap < 0 or hi + gap >= size:
                continue
            if axis == 0:
                clear = (al[:, lo - gap] < 40) & (al[:, hi + gap] < 40)
                al[clear, lo - 2:hi + 3] = 0
            else:
                clear = (al[lo - gap, :] < 40) & (al[hi + gap, :] < 40)
                al[lo - 2:hi + 3, clear] = 0
    out = Image.fromarray(a)
    return out


def cells(im, chroma: str):
    """Row-major list of cell images. The model usually draws the 3x2 grid it was asked for,
    sometimes 4x2 with bonus poses; the grid is read from the empty gutters."""
    import numpy as np
    rgba = erase_rules(key_out(im, chroma))
    al = np.asarray(rgba.getchannel("A")) > 40
    out, shape = [], []
    rows = groups(al.sum(axis=1), 0.012, 0.16)
    if len(rows) != 2:                       # something bridges the two rows: cut in the middle
        h = al.shape[0]
        rows = [(0, h // 2), (h // 2, h)]
    for y0, y1 in rows:
        cols = groups(al[y0:y1].sum(axis=0), 0.012, 0.08)
        shape.append(len(cols))
        for x0, x1 in cols:
            out.append(rgba.crop((x0, y0, x1, y1)))
    return out, (im.size[1] / 2), shape


def trim(cell):
    """Tight crop + anchor (x of the base, y of the bottom) in the cropped image."""
    import numpy as np
    cell = largest_blobs(cell, 0.004)
    al = np.asarray(cell.getchannel("A"))
    ys, xs = np.nonzero(al > 24)
    if len(xs) < 400:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    pad = 3
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(cell.size[0], x1 + pad), min(cell.size[1], y1 + pad)
    crop = cell.crop((x0, y0, x1, y1))
    a = np.asarray(crop.getchannel("A")) > 60
    h = a.shape[0]
    base = a[int(h * 0.88):, :]
    cols = np.nonzero(base.any(axis=0))[0]
    ax = float((cols.min() + cols.max()) / 2) if len(cols) else crop.size[0] / 2
    touches = bool(y1 >= cell.size[1] - pad - 1)
    return crop, ax, float(h - pad), touches


def cut(cid: str) -> dict:
    from PIL import Image, ImageOps
    c = spec.CHARS[cid]
    out = BUILD / cid
    out.mkdir(parents=True, exist_ok=True)
    meta = {}
    pick = PICK.get(cid, {})
    cache = {}

    def sheet(name: str):
        if name not in cache:
            p = RAW / f"{cid}_{name}.webp"
            cache[name] = cells(Image.open(p).convert("RGB"), c["chroma"]) if p.exists() else None
        return cache[name]

    for si, names in enumerate(spec.sheets(cid)):
        for ci, pose in enumerate(names):
            src = pick.get(pose, {})
            if src.get("skip"):
                continue
            got = sheet(src.get("sheet", f"sheet{si}"))
            if not got:
                continue
            cs, cell_h, shape = got
            n = src.get("cell", ci)
            if shape != [3, 3] and "cell" not in src:
                continue                      # an unexpected grid: pick.json says which cell is which pose
            if n >= len(cs):
                continue
            res = trim(cs[n])
            if not res:
                print(f"  ! {cid}/{pose}: empty cell")
                continue
            crop, ax, ay, touches = res
            if src.get("flip", pick.get("_flip", False)):
                crop = ImageOps.mirror(crop)
                ax = crop.size[0] - ax
            fn = pose.replace("tool:", "tool_") + ".png"
            crop.save(out / fn)
            k = float(pick.get("_scale", {}).get(src.get("sheet", f"sheet{si}"), 1)) * float(src.get("scale", 1))
            meta[pose] = {"file": fn, "w": crop.size[0], "h": crop.size[1], "ax": round(ax, 1), "ay": round(ay, 1),
                          "cell_h": cell_h / k, "cut": touches}
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    for name, got in cache.items():
        if got and got[2] != [3, 3]:
            print(f"  ! {cid} {name}: grid {got[2]} (map its cells in pick.json)")
    return meta


def contact(cid: str, meta: dict) -> None:
    """A QA sheet on a mid-grey checker so fringes and holes show."""
    from PIL import Image, ImageDraw
    if not meta:
        return
    th = 300
    tiles = []
    for pose, m in meta.items():
        im = Image.open(BUILD / cid / m["file"])
        k = th / m["cell_h"] * 0.95
        im = im.resize((max(1, round(im.size[0] * k)), max(1, round(im.size[1] * k))), Image.LANCZOS)
        tiles.append((pose, im))
    cols = 6
    rows = (len(tiles) + cols - 1) // cols
    W, H = 300, 380
    sh = Image.new("RGB", (cols * W, rows * H), (70, 60, 90))
    d = ImageDraw.Draw(sh)
    for i, (pose, im) in enumerate(tiles):
        x, y = (i % cols) * W, (i // cols) * H
        if (i + i // cols) % 2:
            d.rectangle((x, y, x + W, y + H), fill=(215, 210, 200))
        sh.paste(im, (x + (W - im.size[0]) // 2, y + H - 24 - im.size[1]), im)
        d.text((x + 6, y + H - 16), pose, fill=(255, 255, 0) if not (i + i // cols) % 2 else (0, 0, 0))
    sh.save(BUILD / f"{cid}_contact.jpg", quality=85)


if __name__ == "__main__":
    for cid in sys.argv[1:] or list(spec.CHARS):
        m = cut(cid)
        want = spec.poses(cid)
        missing = [p for p in want if p not in m]
        print(cid, len(m), "poses", ("MISSING " + ",".join(missing)) if missing else "")
        contact(cid, m)
