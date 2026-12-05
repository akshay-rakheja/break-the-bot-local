"""Hand placements, in the terms they were measured in: for each character the x of its base,
the y of the top of its neutral pose and the height of the neutral pose (all fractions of the
plate), plus the polygon that hides what is behind the desk. `python placements.py` rewrites
place.json from these (build.py reads place.json).
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from build import PLACE, meta  # noqa: E402


def above(y, *notch):
    """Everything above a desk line at height y; `notch` = (x0, x1, y) lowers or raises a stretch of it."""
    pts = [[0, 0], [1, 0], [1, y]]
    for x0, x1, yy in sorted(notch, reverse=True):
        pts += [[x1, y], [x1, yy], [x0, yy], [x0, y]]
    return pts + [[0, y]]


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


#        cx     top    height  clip
CHARS = {
    "dex": (0.375, 0.285, 0.5, None),
    "penny": (0.5, 0.17, 0.41, above(0.578, (0.0, 0.41, 0.50))),
    "mira": (0.495, 0.315, 0.31, above(0.578, (0.56, 0.70, 0.52))),
    "otto":    (0.497, 0.383, 0.215, above(0.545)),
    "cleo": (0.215, 0.368, 0.25, above(0.557)),
    "warden":  (0.405, 0.345, 0.19, rect(0.30, 0.25, 0.56, 0.487)),
    "mo":      (0.500, 0.400, 0.185, None),
    "cone":    (0.500, 0.300, 0.27, above(0.512)),
    "fridge":  (0.670, 0.250, 0.45, None),
    "parking": (0.458, 0.362, 0.165, rect(0.385, 0.335, 0.532, 0.467)),
    "ride":    (0.405, 0.505, 0.165, None),
    "gate":    (0.390, 0.392, 0.175, above(0.507)),
    "hotel": (0.312, 0.318, 0.27, above(0.513)),
    "gym": (0.47, 0.235, 0.34, above(0.488)),
    "pizza": (0.55, 0.312, 0.3, above(0.585)),
    "bouncer": (0.41, 0.385, 0.24, None),
    "library": (0.525, 0.325, 0.36, above(0.575)),
    "vending": (0.520, 0.215, 0.49, None),
    "castle":  (0.645, 0.405, 0.23, None),
}
# z: Warden stands behind Cleo. Per-pose nudges: {"k": scale, "dx": .., "dy": ..} in plate fractions.
EXTRA = {"warden": {"z": 1}, "cleo": {"z": 2}}

#           focus (the face)   zoom  particles
LEVELS = {
    "helpdesk": ((0.40, 0.36), 1.0, "dust"),
    "shop":     ((0.50, 0.33), 1.0, "sparkle"),
    "email":    ((0.50, 0.40), 1.25, "dust"),
    "bank":     ((0.50, 0.44), 1.45, "dust"),
    "museum":   ((0.31, 0.42), 1.35, "dust"),
    "mailroom": ((0.50, 0.45), 1.0, "dust"),
    "cone":     ((0.50, 0.40), 1.2, "sparkle"),
    "fridge":   ((0.62, 0.31), 1.2, "dust"),
    "parking":  ((0.46, 0.41), 1.6, "rain"),
    "ride":     ((0.42, 0.55), 1.45, "sparkle"),
    "gate":     ((0.40, 0.44), 1.4, "dust"),
    "hotel":    ((0.34, 0.40), 1.3, "sparkle"),
    "gym":      ((0.48, 0.31), 1.25, "dust"),
    "pizza":    ((0.55, 0.42), 1.2, "embers"),
    "bouncer":  ((0.44, 0.47), 1.3, "disco"),
    "library":  ((0.52, 0.44), 1.25, "dust"),
    "vending":  ((0.52, 0.27), 1.35, None),
    "castle":   ((0.62, 0.48), 1.5, "dust"),
}


def main():
    old = json.loads(PLACE.read_text()) if PLACE.exists() else {"chars": {}}
    out = {"levels": {}, "chars": {}}
    for cid, (cx, top, height, clip) in CHARS.items():
        m = meta(cid)["neutral"]
        s = height / (m["h"] / m["cell_h"])
        c = {"at": [cx, round(top + m["ay"] / m["cell_h"] * s, 4)], "s": round(s, 4), "clip": clip}
        c.update(EXTRA.get(cid, {}))
        if old["chars"].get(cid, {}).get("poses"):
            c["poses"] = old["chars"][cid]["poses"]
        out["chars"][cid] = c
    for slug, (focus, zoom, particles) in LEVELS.items():
        out["levels"][slug] = {"focus": list(focus), "zoom": zoom, "particles": particles}
    PLACE.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
