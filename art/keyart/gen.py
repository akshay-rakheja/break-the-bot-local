"""Generate the key-art masters with Gemini 3 Pro Image (via OpenRouter).

    uv run --with pillow --with numpy python art/keyart/gen.py plates [slug ...]
    uv run --with pillow --with numpy python art/keyart/gen.py sheets [char ...] [--only 0]   # sheet 0 first; later sheets use it as a reference
    uv run --with pillow --with numpy python art/keyart/gen.py forbidden [slug ...]
    add --force to redo an image that already exists in art/keyart/raw/

Every call is logged to art/keyart/costs.csv and the script stops before the budget (lib.BUDGET).
"""
from __future__ import annotations

import concurrent.futures as cf
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import spec  # noqa: E402
from lib import RAW, SOURCE, generate, spent  # noqa: E402


def crop_ref(cid: str):
    """The character cut out of the chosen image, upscaled: the on-model reference."""
    from PIL import Image
    c = spec.CHARS[cid]
    out = RAW / "refs" / f"{cid}.webp"
    if not out.exists():
        im = Image.open(SOURCE / f"{c['slug']}.webp").convert("RGB")
        w, h = im.size
        x0, y0, x1, y1 = c["crop"]
        cr = im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
        k = 1400 / max(cr.size)
        cr = cr.resize((round(cr.size[0] * k), round(cr.size[1] * k)), Image.LANCZOS)
        out.parent.mkdir(parents=True, exist_ok=True)
        cr.save(out, "WEBP", quality=95)
    return out


def gym_band():
    """The clean middle band of the glitched gym image."""
    from PIL import Image
    out = RAW / "refs" / "gym_band.webp"
    if not out.exists():
        im = Image.open(SOURCE / "gym.webp").convert("RGB")
        w, h = im.size
        out.parent.mkdir(parents=True, exist_ok=True)
        im.crop((0, int(h * 0.262), w, int(h * 0.70))).save(out, "WEBP", quality=95)
    return out


def jobs(kind: str, names: list[str], only: int | None):
    if kind == "plates":
        for s in names or spec.SLUGS:
            ref = gym_band() if s == "gym" else SOURCE / f"{s}.webp"
            yield (f"plate:{s}", spec.PLATE[s] + ("" if s == "gym" else spec.KEEP), RAW / f"{s}_plate.webp", [ref], "3:4")
    elif kind == "forbidden":
        for s in names or spec.SLUGS:
            yield (f"forbidden:{s}", spec.FORBIDDEN[s] + spec.WIN_KEEP, RAW / f"{s}_win.webp", [RAW / f"{s}_plate.webp"], "3:4")
    elif kind == "sheets":
        for cid in names or list(spec.CHARS):
            for i in range(len(spec.sheets(cid))):
                if only is not None and i != only:
                    continue
                refs = [crop_ref(cid)]
                alt = RAW / f"{cid}_sheet1.webp"
                if i == 0 and "--like-sheet1" in sys.argv and alt.exists():
                    refs.append(alt)        # redo of sheet 0: keep it in line with the sheet that is already right
                    yield (f"sheet:{cid}:{i}", spec.sheet_prompt(cid, i, True), RAW / f"{cid}_sheet{i}.webp", refs, "3:2")
                    continue
                if i:
                    first = RAW / f"{cid}_sheet0.webp"
                    if not first.exists():
                        print("skip", cid, i, "(sheet 0 missing)")
                        continue
                    refs.append(first)
                yield (f"sheet:{cid}:{i}", spec.sheet_prompt(cid, i), RAW / f"{cid}_sheet{i}.webp", refs, "3:2")
    else:
        raise SystemExit(__doc__)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    only = int(sys.argv[sys.argv.index("--only") + 1]) if "--only" in sys.argv else None
    if only is not None:
        args = [a for a in args if a != str(only)]
    todo = [j for j in jobs(args[0], args[1:], only) if force or not j[2].exists()]
    print(len(todo), "images to make; spent so far", round(spent(), 2))

    def run(j):
        try:
            im = generate(j[0], j[1], j[2], j[3], j[4], force=force)
            return j[0], f"ok {im.size}"
        except (Exception, SystemExit) as e:  # noqa: BLE001
            return j[0], f"FAIL {e}"

    with cf.ThreadPoolExecutor(8) as ex:
        for name, st in ex.map(run, todo):
            print(name, st, flush=True)
    print("spent", round(spent(), 2))


if __name__ == "__main__":
    main()
