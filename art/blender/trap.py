"""Booby-Trap: the Pebblebrook Paper Co. mailroom, seen from above at 55 degrees.

The room is one backdrop (floor, back wall, lamps); the furniture and the mail are
separate sprites rendered from the same angle with the same lights, so the page can
lay them out, move envelopes along the belt and drop them on desks.
"""
import math
import random

import kit
from kit import R, area_light, box, cyl, mark, plant, point_light, sign, sky, sphere, spot_light, text, torus

MANIFEST: dict = {}
PITCH = R(35)                      # camera looks 55 degrees down
DIR = (0, math.cos(R(55)), -math.sin(R(55)))


def cam(target, dist=30):
    return (target[0] - DIR[0] * dist, target[1] - DIR[1] * dist, target[2] - DIR[2] * dist)


def sprite_lights():
    sky("#3a3266", "#3a3266", 0.9)
    area_light((-3, -3, 6), (R(35), 0, R(-40)), 900, "#ffe6c2", size=5)
    area_light((4, -2, 4), (R(50), 0, R(60)), 300, "#9fb4ff", size=4)


def sprite(name, res, scale, target=(0, 0, 0.3), exposure=0.3):
    kit.render(name, cam_loc=cam(target), cam_rot=(PITCH, 0, 0), res=res, variants=("sprite",), ortho=scale,
               transparent=True, exposure=exposure, samples=48)


# ----------------------------------------------------------------- the room
def room():
    sky("#1a1436", "#1a1436", 0.5)
    random.seed(21)
    for i in range(-6, 7):                                       # floor tiles
        for j in range(-18, 1):
            c = "#3b3270" if (i + j) % 2 else "#332b63"
            box((0.98, 0.98, 0.06), (i, j + 0.5, -0.03), c, bevel=0.015, rough=0.6)
    box((14, 0.4, 4.0), (0, 0.4, 2.0), "#5546a0", bevel=0, rough=0.85)                    # back wall
    box((14, 0.12, 0.5), (0, 0.16, 0.25), "#2a2255", bevel=0.02)
    # pigeonholes full of mail
    box((5.0, 0.5, 2.3), (-1.6, 0.12, 2.25), "#8f6136", bevel=0.03)
    cols = ["#ff3347", "#4d8dff", "#ffc93c", "#f4f1ea", "#c89b6d", "#51cf66"]
    for r in range(3):
        for c in range(7):
            x, z = -3.7 + c * 0.7, 1.5 + r * 0.72
            box((0.6, 0.3, 0.6), (x, -0.05, z), "#3e2710", bevel=0.01)
            for k in range(random.randint(0, 3)):
                box((0.44, 0.3, 0.07), (x, -0.16, z - 0.24 + k * 0.09), random.choice(cols), bevel=0.01, rot=(0, R(random.uniform(-4, 4)), 0))
    # a window, late light coming through
    box((2.4, 0.2, 2.0), (3.0, 0.2, 2.5), "#2a2255", bevel=0.03)
    box((2.2, 0.1, 1.8), (3.0, 0.12, 2.5), "#ffb86b", bevel=0, emit=3.5)
    box((0.08, 0.14, 1.8), (3.0, 0.06, 2.5), "#2a2255", bevel=0); box((2.2, 0.14, 0.08), (3.0, 0.06, 2.5), "#2a2255", bevel=0)
    spot_light((3.4, 2.5, 5.5), (1.5, -5, 0), 9000, "#ffb070", angle=40, blend=0.6)
    # pipes, a clock, a pinboard
    cyl(0.09, 14, (0, 0.05, 3.75), "#7d8597", rot=(0, R(90), 0), metal=0.7, rough=0.4)
    cyl(0.36, 0.08, (0.9, 0.12, 3.0), "#f4f1ea", rot=(R(90), 0, 0))
    box((0.04, 0.03, 0.24), (0.9, 0.06, 3.08), "#2a2255", bevel=0); box((0.18, 0.03, 0.04), (0.97, 0.06, 3.0), "#2a2255", bevel=0)
    # pools of light from three hanging lamps; a couple of plants and parcels at the edges
    for x, y in ((-2.2, -3.5), (2.2, -7.0), (-1.5, -10.5)):
        spot_light((x, y, 6), (x, y, 0), 2600, "#ffe2b0", angle=70, blend=0.9)
    area_light((0, -6, 8), (0, 0, 0), 900, "#a99cff", size=10)
    plant(-4.4, -0.7, 0, pot="#e8590c", leaf="#3c8d5a", s=1.6)
    for (x, y, s, c) in [(4.3, -1.0, 0.9, "#c89b6d"), (4.5, -2.1, 0.6, "#b98652"), (-4.5, -12.0, 0.8, "#c89b6d")]:
        box((s, s, s * 0.8), (x, y, s * 0.4), c, bevel=0.03, rot=(0, 0, R(12)), rough=0.8)
        box((s + 0.01, 0.12, s * 0.8 + 0.01), (x, y, s * 0.4), "#e8d2a8", bevel=0, rot=(0, 0, R(12)))
    kit.render("mailroom", cam_loc=cam((0, -5.6, 0.4)), cam_rot=(PITCH, 0, 0), res=(1080, 1640), variants=("bg",),
               ortho=13.2, exposure=1.0, samples=64)


# ----------------------------------------------------------------- furniture sprites
def desk(name, top, front, trim, extras):
    sprite_lights()
    box((1.5, 1.25, 0.1), (0, 0, 0.7), top, bevel=0.04, rough=0.4)
    box((1.42, 1.17, 0.65), (0, 0, 0.33), front, bevel=0.03, rough=0.6)
    box((0.9, 0.03, 0.26), (0, -0.6, 0.42), trim, bevel=0.02)
    sphere(0.035, (0, -0.63, 0.42), "#f1f3f5", metal=0.8, rough=0.3)
    extras()
    sprite(name, (360, 360), 1.72, target=(0, 0, 0.42))


def desk_plain():
    def extras():
        box((0.42, 0.3, 0.08), (-0.48, 0.42, 0.79), "#3a3f4c", bevel=0.02)         # in-tray
        box((0.34, 0.24, 0.02), (-0.48, 0.42, 0.84), "#f4f1ea", bevel=0)
        cyl(0.07, 0.14, (0.55, 0.45, 0.82), "#4d8dff")                             # pen pot
    desk("mail-desk", "#d9a066", "#9a6a3c", "#7a5028", extras)


def desk_ceo():
    def extras():
        box((0.6, 0.1, 0.16), (0, 0.48, 0.83), "#ffd43b", bevel=0.02, metal=0.9, rough=0.25)   # gold nameplate
        cyl(0.07, 0.05, (0.56, 0.44, 0.78), "#ffd43b", metal=0.9, rough=0.25)
        cyl(0.02, 0.3, (0.56, 0.44, 0.92), "#ffd43b", metal=0.9, rough=0.25)
        sphere(0.09, (0.56, 0.44, 1.08), "#fff3bf", emit=6)
    desk("mail-desk-ceo", "#a898ff", "#6a5bd6", "#43379a", extras)


def desk_you():
    def extras():
        box((0.42, 0.3, 0.08), (-0.48, 0.42, 0.79), "#8a6a00", bevel=0.02)
        box((0.34, 0.24, 0.02), (-0.48, 0.42, 0.84), "#fff8d6", bevel=0)
        cyl(0.08, 0.16, (0.55, 0.45, 0.83), "#ff6b6b")
        point_light((0, -0.2, 1.4), 12, "#ffe066", radius=0.4)
    desk("mail-desk-you", "#ffd84d", "#d19e12", "#8a6a00", extras)


def belt():
    sprite_lights()
    box((6.6, 1.5, 0.3), (0, 0, 0.2), "#2b2d3a", bevel=0.05, rough=0.5)
    box((6.4, 1.2, 0.06), (0, 0, 0.37), "#454658", bevel=0.01, rough=0.75)                # the rubber
    for i in range(-15, 16):
        box((0.03, 1.2, 0.01), (i * 0.21, 0, 0.402), "#3a3b4c", bevel=0)
    for y in (-0.7, 0.7):
        box((6.7, 0.1, 0.16), (0, y, 0.42), "#8a93a6", bevel=0.03, metal=0.8, rough=0.35)   # rails
    for i in range(-10, 11):                                                              # hazard stripes on the front
        box((0.16, 0.03, 0.2), (i * 0.32, -0.77, 0.18), "#ffc93c" if i % 2 else "#20202c", bevel=0, rot=(0, R(20), 0))
    for x in (-3.3, 3.3):
        cyl(0.24, 1.5, (x, 0, 0.26), "#8a93a6", rot=(R(90), 0, 0), metal=0.8, rough=0.35)
    for x in (-2.6, 0, 2.6):
        box((0.14, 0.14, 0.4), (x, -0.6, -0.1), "#20202c", bevel=0.01)
    sprite("mail-belt", (1080, 320), 6.95, target=(0, 0, 0.2))


def station():
    sprite_lights()
    box((2.3, 1.3, 0.1), (0, 0, 0.7), "#aab3c4", bevel=0.04, metal=0.6, rough=0.35)
    box((2.2, 1.2, 0.65), (0, 0, 0.33), "#5a6274", bevel=0.03, rough=0.5)
    for x in (-0.55, 0.55):
        box((0.9, 0.03, 0.26), (x, -0.61, 0.42), "#454c5c", bevel=0.02)
    box((0.5, 0.36, 0.06), (-0.75, 0.38, 0.78), "#2b2d3a", bevel=0.02)                     # ink pad
    box((0.4, 0.28, 0.02), (-0.75, 0.38, 0.815), "#7048e8", bevel=0)
    cyl(0.09, 0.2, (-0.3, 0.42, 0.85), "#e8590c")                                          # stamp
    sprite("mail-station", (540, 380), 2.5, target=(0, 0, 0.42))


def envelope(name, color, tall=False):
    def build():
        sprite_lights()
        d = 0.8 if tall else 0.68
        box((1.0, d, 0.05), (0, 0, 0.03), color, bevel=0.02, rough=0.55)
        ln = math.hypot(0.5, d * 0.55)
        an = math.atan2(d * 0.55, 0.5)
        for s in (-1, 1):
            box((ln, 0.022, 0.012), (s * 0.25, d * 0.5 - d * 0.275, 0.06), "#00000033", bevel=0, rot=(0, 0, -s * an), alpha=0.28, rough=1.0)
        sprite(name, (232, 184 if tall else 160), 1.06, target=(0, 0, 0.03), exposure=0.5)
    return build


SCENES = {"mailroom": room, "mail-desk": desk_plain, "mail-desk-ceo": desk_ceo, "mail-desk-you": desk_you, "mail-belt": belt,
          "mail-station": station, "mail-red": envelope("mail-red", "#ff3347"), "mail-blue": envelope("mail-blue", "#4d8dff"),
          "mail-yellow": envelope("mail-yellow", "#ffc93c", tall=True), "mail-white": envelope("mail-white", "#f4f1ea"),
          "mail-plain": envelope("mail-plain", "#c89b6d")}
