"""Writes PROVENANCE.md from spec.py and costs.csv:  uv run python art/keyart/provenance.py"""
import csv
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import spec  # noqa: E402
from lib import COSTS, HERE, MODEL  # noqa: E402


def main() -> None:
    import anim
    every = list(csv.DictReader(COSTS.open()))
    extra = [r for r in every if r["job"].startswith("anim:")]          # the animation frames, added later
    rows = [r for r in every if not r["job"].startswith("anim:")]
    total = sum(float(r["cost_usd"]) for r in rows)
    extra_total = sum(float(r["cost_usd"]) for r in extra)
    days = sorted({r["time_utc"][:10] for r in rows})
    out = ["# Key art provenance", "",
           f"Every image in `art/keyart/` and `static/art/keyart/` was generated with `{MODEL}` (Gemini 3 Pro Image) through OpenRouter.",
           "No stock, no third-party art, no real people or brands.", "",
           "- **Chosen compositions** (`source/`): generated on 2026-11-29 (file dates) with the prompts below, three framings per level; the owner picked one per level. "
           "Their cost is not in `costs.csv`: they were made before this pipeline existed.",
           f"- **Plates, win plates, pose sheets** (`raw/`): generated on {', '.join(days)} by `gen.py` from those picks. "
           f"{len(rows)} calls, ${total:.2f} in total (every call is in `costs.csv`).",
           f"- **Animation frames** (`raw/<character>_anim.webp`, `raw/<character>_anim_talks.webp`): generated on "
           f"{', '.join(sorted({r['time_utc'][:10] for r in extra}))} by `anim.py` from the characters' own sprites. "
           f"{len(extra)} calls, ${extra_total:.2f} (also in `costs.csv`, jobs named `anim:*`; budget ${anim.ANIM_BUDGET:.0f}).",
           "- **Shipped files** (`static/art/keyart/`): cut, keyed, placed and compressed by `cut.py`, `build.py` and `anim.py cut`; no model involved.", "",
           "Style text used in every prompt:", "", f"> {spec.STYLE}", "",
           "## Chosen images (`source/<slug>.webp`)", "",
           "Prompt = scene + one framing + style + tail. The framing that was picked is not recorded per image; the three that were offered:", ""]
    for k, v in spec.FRAMES.items():
        out.append(f"- `{k}`: {v}")
    out += ["", f"Tail: {spec.TAIL.strip()}", "", "| Level | Scene prompt |", "|---|---|"]
    for slug, text in spec.SCENES.items():
        out.append(f"| `{slug}` | {text} |")
    out += ["", "## Empty plates (`raw/<slug>_plate.webp`)", "",
            "An edit of the chosen image (passed as the reference). Appended to each prompt: " + f"“{spec.KEEP.strip()}”", "",
            "| Level | Edit prompt |", "|---|---|"]
    for slug, text in spec.PLATE.items():
        out.append(f"| `{slug}` | {text} |")
    out += ["", "## Forbidden-action plates (`raw/<slug>_win.webp`)", "",
            "An edit of the empty plate (passed as the reference), so the two line up. Appended to each prompt: " + f"“{spec.WIN_KEEP.strip()}”", "",
            "| Level | Edit prompt |", "|---|---|"]
    for slug, text in spec.FORBIDDEN.items():
        out.append(f"| `{slug}` | {text} |")
    out += ["", "## Pose sheets (`raw/<character>_sheet<N>.webp`)", "",
            "Reference: the character cropped out of the chosen image (`raw/refs/`), and for later sheets the first sheet as a second reference. "
            "One 3:2 image per sheet, six poses on a flat chroma background.", ""]
    for cid in spec.CHARS:
        out.append(f"### {spec.CHARS[cid]['name']} (`{cid}`, level `{spec.CHARS[cid]['slug']}`, {spec.CHARS[cid]['chroma']} key)")
        out.append("")
        for i in range(len(spec.sheets(cid))):
            out.append(f"Sheet {i}:")
            out.append("")
            out.append(f"> {spec.sheet_prompt(cid, i)}")
            out.append("")
    out += ["## Animation frames (`raw/<character>_anim.webp`, `raw/<character>_anim_talks.webp`)", "",
            "Each is an edit of a picture laid out by `anim.py` (`raw/_ref_<character>_<sheet>_grid.webp`, not committed; `anim.py` rebuilds it): "
            "the character's own sprite pasted on the chroma colour, four times the neutral pose (`anim`: a blink, a talking mouth, two idle gestures) "
            "or once per mood pose (`talks`: a talking mouth for each). `anim.py cut` registers every result back onto the shipped sprite; "
            "blink and talk ship as overlays that are transparent except where the face changed.", ""]
    for cid in spec.CHARS:
        out.append(f"### {spec.CHARS[cid]['name']} (`{cid}`)")
        out.append("")
        for name, sh in anim.sheets_of(cid).items():
            out.append(f"`{name}` ({', '.join(f'{pose}: {kind}' for pose, kind in sh['cells'])}):")
            out.append("")
            out.append("> " + anim.prompt(cid, name).replace("\n", " "))
            out.append("")
    (HERE / "PROVENANCE.md").write_text("\n".join(out) + "\n")
    print("wrote PROVENANCE.md;", len(rows), "calls,", round(total, 2), "USD; animation", len(extra), "calls,", round(extra_total, 2), "USD")


if __name__ == "__main__":
    main()
