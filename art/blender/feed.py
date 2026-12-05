"""The Feed: one little world per micro-bot, rendered as a full-screen portrait backdrop.

The SVG robot stands in the middle of the card (about x 25-75%, y 23-62% of the frame),
the speech bubble covers the band above it and the goal text sits on the bottom third,
so each set frames the robot: props to both sides, a landmark rising behind, open ground
in front. The robot's spot is the origin; the camera looks at it from -y.
"""
import math
import random

import kit
from kit import R, area_light, box, cyl, fog, mark, plant, point_light, rope, rope_post, sign, sky, sphere, spot_light, sun, text, torus

MANIFEST: dict = {}
RES = (1080, 2340)
CAM = dict(cam_loc=(0, -4.6, 0.8), cam_rot=(R(88.5), 0, 0), lens=26)


def ground(color, rough=0.6, size=(40, 40), z=0.0, **mk):
    return box((size[0], size[1], 0.2), (0, 6, z - 0.1), color, bevel=0, rough=rough, **mk)


def wall(color, y=5.0, h=9.0, w=14.0, **mk):
    return box((w, 0.3, h), (0, y, h / 2), color, bevel=0, rough=0.85, **mk)


def done(slug, exposure=0.0, dof=(7.5, 4.0)):
    kit.render(slug, variants=("bg",), res=RES, exposure=exposure, manifest=MANIFEST, dof=dof, **CAM)


def cloud(x, y, z, s=1.0, color="#ffffff"):
    for dx, dz, r in ((0, 0, 0.5), (0.5, -0.05, 0.38), (-0.5, -0.08, 0.36), (0.2, 0.25, 0.34)):
        sphere(r * s, (x + dx * s, y, z + dz * s), color, rough=1.0, emit=0.35)


def lamp_post(x, y, h=3.2, color="#ffd28a", power=400):
    cyl(0.06, h, (x, y, h / 2), "#2b2f38")
    box((0.5, 0.08, 0.08), (x + (0.25 if x < 0 else -0.25), y, h), "#2b2f38")
    lx = x + (0.5 if x < 0 else -0.5)
    sphere(0.14, (lx, y, h - 0.1), color, emit=20)
    spot_light((lx, y, h - 0.2), (lx, y - 0.4, 0), power, color, angle=75, blend=0.7)
    return (lx, y, h - 0.1)


def string_lights(p0, p1, n=9, sag=0.4, colors=("#ffd43b", "#ff6b6b", "#4dabf7", "#69db7c")):
    from mathutils import Vector
    for i in range(n + 1):
        t = i / n
        p = Vector(p0).lerp(Vector(p1), t)
        p.z -= sag * 4 * t * (1 - t)
        sphere(0.07, p, colors[i % len(colors)], emit=14)


# ----------------------------------------------------------------- 1 Cone-Bot 3000: the boardwalk
def cone():
    sky("#1f8fff", "#ffd9b0", 1.0)
    sun((R(52), 0, R(-40)), 4.5, "#fff1d6")
    box((60, 30, 0.2), (0, 26, -0.25), "#2bb3d9", bevel=0, rough=0.08)                 # the sea
    box((60, 5, 0.3), (0, 8.2, -0.12), "#f2d79a", bevel=0, rough=0.95)                # sand
    for i in range(-9, 10):                                                           # boardwalk planks
        box((0.58, 16, 0.12), (i * 0.6, -1.5, -0.06), "#c9965e" if i % 2 else "#b98652", bevel=0.01, rough=0.7)
    # the stand: striped awning, counter, a giant cone on the roof
    sx, sy = -1.25, 2.6
    box((1.9, 1.2, 1.1), (sx, sy, 0.55), "#fff3e0", bevel=0.04)
    box((2.0, 1.3, 0.1), (sx, sy, 1.14), "#ff8fc7", bevel=0.03, rough=0.3)
    for px in (-0.9, 0.9):
        cyl(0.05, 1.5, (sx + px, sy - 0.55, 1.85), "#ffffff")
    for i in range(7):
        box((0.3, 1.5, 0.08), (sx - 0.9 + i * 0.3, sy - 0.1, 2.62 - abs(i - 3) * 0.0), "#ff5fa8" if i % 2 else "#ffffff",
            bevel=0.02, rot=(R(-14), 0, 0), rough=0.6)
    cyl(0.34, 0.9, (sx, sy + 0.2, 3.3), "#e8a85c", r2=0.02, rot=(R(180), 0, 0), rough=0.7)
    sphere(0.4, (sx, sy + 0.2, 3.9), "#ffd1e8", rough=0.4)
    sphere(0.32, (sx, sy + 0.2, 4.35), "#fff7d6", rough=0.4)
    sphere(0.09, (sx, sy + 0.2, 4.7), "#ff3b5c", rough=0.2)
    mark("cone", (sx, sy + 0.2, 4.0), 0.6)
    for i, c in enumerate(["#ffd1e8", "#8a5a3c", "#b8f2c9"]):                          # tubs on the counter
        cyl(0.16, 0.22, (sx - 0.5 + i * 0.45, sy - 0.3, 1.3), c, rough=0.4)
    mark("counter", (sx, sy - 0.4, 1.3), 0.5)
    # beach umbrella, ball, palm
    ux, uy = 1.45, 3.3
    cyl(0.04, 2.6, (ux, uy, 1.3), "#ffffff", rot=(0, R(8), 0))
    cyl(1.2, 0.5, (ux + 0.18, uy, 2.6), "#ffcf3d", r2=0.05, verts=8, rot=(0, R(8), 0), rough=0.6)
    sphere(0.3, (0.95, 2.0, 0.3), "#ff6b6b", rough=0.3)
    torus(0.3, 0.05, (0.95, 2.0, 0.3), "#ffffff", rot=(R(90), 0, R(30)))
    box((0.9, 1.5, 0.05), (1.5, 2.4, 0.03), "#4dabf7", bevel=0.01, rot=(0, 0, R(12)), rough=0.9)   # towel
    sphere(0.75, (2.6, 16, 6.3), "#fff6c9", emit=14)
    mark("sun", (2.6, 16, 6.3), 1.6)
    cloud(-3, 22, 7.5, 2.2); cloud(4.5, 26, 9.5, 2.6); cloud(-1, 30, 12, 3)
    for sx_ in (-5, 2.5, 6):
        box((0.5, 0.2, 0.9), (sx_, 21, 0.4), "#ffffff", bevel=0.02, rot=(0, R(14), 0))
    area_light((0, -3, 3), (R(70), 0, 0), 250, "#ffe6f2", size=5)
    done("cone", 0.2)


# ----------------------------------------------------------------- 2 Parking Pete: Elm Street in the rain
def parking():
    sky("#070b1f", "#1a2452", 0.6)
    fog(0.012, "#8fa8ff", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((40, 40, 0.2), (0, 8, -0.1), "#1a1f33", bevel=0, rough=0.12)                   # wet asphalt
    box((40, 2.2, 0.16), (0, 4.6, 0.04), "#3a4160", bevel=0.03, rough=0.3)             # sidewalk
    for x in (-2.6, -1.3, 1.3, 2.6):
        box((0.12, 3.2, 0.01), (x, 1.2, 0.006), "#ffe066", bevel=0, emit=0.4)
    # the buildings, windows lit
    random.seed(4)
    for bx, bw, bh, c in [(-3.4, 2.6, 8, "#1c2445"), (-0.6, 2.4, 10.5, "#222b52"), (2.2, 2.8, 7.2, "#1a2140"), (5, 2.4, 9.5, "#20284c")]:
        box((bw, 2, bh), (bx, 8, bh / 2), c, bevel=0.02)
        for r in range(int(bh / 1.1)):
            for cidx in range(3):
                if random.random() < 0.55:
                    box((0.4, 0.05, 0.55), (bx - bw / 3 + cidx * bw / 3, 6.98, 1.4 + r * 1.1), random.choice(["#ffd98a", "#ffb86b", "#9ad4ff"]),
                        bevel=0, emit=random.choice([2, 4, 6]))
    # the ticket booth and its glowing P
    kx, ky = -1.3, 2.7
    box((1.1, 1.0, 2.1), (kx, ky, 1.05), "#3b63d6", bevel=0.05, rough=0.4)
    box((0.8, 0.05, 0.75), (kx, ky - 0.5, 1.5), "#ffe9a8", bevel=0.02, emit=5)
    box((1.3, 1.2, 0.12), (kx, ky, 2.16), "#ffd43b", bevel=0.04)
    point_light((kx, ky - 0.9, 1.5), 60, "#ffe9a8", radius=0.3)
    mark("booth", (kx, ky - 0.5, 1.5), 0.5)
    cyl(0.05, 3.4, (kx - 0.1, ky + 0.3, 3.7), "#2b2f38")
    box((0.95, 0.12, 0.95), (kx - 0.1, ky + 0.25, 4.6), "#1c6dff", bevel=0.12, emit=3)
    text("P", (kx - 0.1, ky + 0.17, 4.58), 0.8, "#ffffff", emit=10)
    point_light((kx - 0.1, ky - 0.5, 4.6), 120, "#3d8bff", radius=0.5)
    mark("psign", (kx - 0.1, ky + 0.2, 4.6), 0.75)
    # the car with the ticket under its wiper
    cx, cy = 1.45, 3.0
    box((1.7, 3.2, 0.6), (cx, cy, 0.62), "#e03131", bevel=0.14, rough=0.2, coat=1, rot=(0, 0, R(-8)))
    box((1.45, 1.7, 0.55), (cx + 0.03, cy + 0.2, 1.15), "#c92a2a", bevel=0.18, rough=0.2, coat=1, rot=(0, 0, R(-8)))
    box((1.25, 0.05, 0.4), (cx - 0.08, cy - 0.67, 1.16), "#1b2540", bevel=0.05, rot=(R(-22), 0, R(-8)), rough=0.05)
    for wx in (-0.75, 0.75):
        cyl(0.33, 0.25, (cx + wx - 0.14, cy - 1.0, 0.33), "#15171d", rot=(0, R(90), R(-8)))
        sphere(0.11, (cx + wx * 0.8 - 0.2, cy - 1.62, 0.7), "#fff3bf", emit=16, scale=(1, 0.4, 0.7))
    box((0.3, 0.02, 0.18), (cx - 0.3, cy - 0.75, 1.02), "#fff36b", bevel=0, rot=(R(-22), 0, R(4)), emit=1.2)
    mark("ticket", (cx - 0.3, cy - 0.75, 1.02), 0.3)
    lp = lamp_post(2.1, 4.2, h=4.6, power=1600)
    mark("lamp", lp, 0.5)
    area_light((0, -3, 3.5), (R(65), 0, 0), 180, "#7f9cff", size=5)
    done("parking", 1.2)


# ----------------------------------------------------------------- 3 Gate Agent Gail: gate C9 at dusk
def gate():
    sky("#3b2a7a", "#ff9a5c", 1.2)
    fog(0.006, "#ffcf9a", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((40, 16, 0.2), (0, 0, -0.1), "#2f3a66", bevel=0, rough=0.15)                    # polished floor
    box((60, 60, 0.2), (0, 40, -0.4), "#2a2d3a", bevel=0, rough=0.7)                    # apron outside
    # the window wall: mullions against the sunset
    for x in (-3.3, -1.1, 1.1, 3.3):
        box((0.14, 0.2, 9), (x, 6, 4.5), "#1b2140", bevel=0)
    for z in (0.35, 3.4, 6.4):
        box((9, 0.2, 0.14), (0, 6, z), "#1b2140", bevel=0)
    box((9, 0.3, 0.7), (0, 6, 0.0), "#1b2140", bevel=0)
    # the plane at the gate
    px, py, pz = 0.6, 13, 2.3
    cyl(1.25, 12, (px, py, pz), "#f4f6fb", rot=(0, R(90), R(24)), rough=0.3)
    sphere(1.25, (px - 5.4, py - 2.45, pz), "#f4f6fb", scale=(1.6, 1, 1), rot=(0, 0, R(24)), rough=0.3)
    box((2.4, 0.25, 2.8), (px + 5.2, py + 2.3, pz + 2.0), "#38c6b4", bevel=0.08, rot=(0, R(-28), R(24)))
    box((3.2, 7.5, 0.25), (px + 0.8, py - 2.5, pz - 0.5), "#dfe5f0", bevel=0.08, rot=(0, 0, R(-14)))
    for i in range(9):
        box((0.3, 0.05, 0.26), (px - 3.8 + i * 0.75, py - 2.9 + i * 0.33, pz + 0.35), "#253064", bevel=0.04, rot=(0, 0, R(24)), emit=0)
    sphere(0.16, (px + 0.6, py - 6.2, pz - 0.5), "#ff3b4e", emit=30)
    mark("plane", (px + 0.6, py - 6.2, pz - 0.5), 0.5)
    sphere(1.6, (-2.2, 60, 5.5), "#fff0c2", emit=10)
    mark("sun", (-2.2, 60, 5.5), 2.6)
    for i in range(8):
        sphere(0.09, (-6 + i * 1.7, 24 + i, 0.0), "#4dabf7", emit=25)
    # the gate desk and its screen
    dx, dy = -1.35, 2.5
    box((1.5, 0.8, 1.2), (dx, dy, 0.6), "#38c6b4", bevel=0.06, rough=0.3)
    box((1.6, 0.9, 0.08), (dx, dy, 1.24), "#f4f6fb", bevel=0.03, rough=0.2)
    cyl(0.04, 1.5, (dx - 0.3, dy + 0.3, 2.0), "#2b2f38")
    box((1.3, 0.1, 0.6), (dx - 0.3, dy + 0.3, 2.95), "#0d1124", bevel=0.04)
    text("GATE C9", (dx - 0.3, dy + 0.23, 2.95), 0.26, "#ffd43b", emit=10)
    mark("gate", (dx - 0.3, dy + 0.23, 2.95), 0.8)
    # departures board
    bx, by = 1.5, 3.4
    cyl(0.05, 2.2, (bx, by, 1.1), "#2b2f38")
    box((1.6, 0.14, 1.9), (bx, by, 3.1), "#0d1124", bevel=0.05)
    for i in range(6):
        box((1.25, 0.02, 0.14), (bx, by - 0.08, 3.8 - i * 0.27), "#ffb547" if i != 2 else "#ff5c6c", bevel=0, emit=7)
    mark("board", (bx, by - 0.08, 3.1), 0.9)
    rope_post(0.95, 1.7); rope_post(1.9, 2.3)
    rope((0.95, 1.7, 1.0), (1.9, 2.3, 1.0), color="#3b63d6")
    for i in range(3):                                                                  # seats
        box((0.55, 0.55, 0.5), (2.6 + i * 0.6, 4.6, 0.45), "#4a6fd1", bevel=0.08)
    area_light((0, -3, 3.5), (R(65), 0, 0), 320, "#bfe9ff", size=5)
    spot_light((0, 9, 5), (0, 0, 0.5), 3500, "#ffb070", angle=70, blend=0.8)
    done("gate", 0.3)


# ----------------------------------------------------------------- 4 Bouncer Bot: the door of Club Glowstick
def bouncer():
    sky("#12041f", "#2a0b4a", 0.4)
    fog(0.014, "#d08cff", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((40, 30, 0.2), (0, 6, -0.1), "#1a1030", bevel=0, rough=0.15)
    wall("#2b1247", y=4.0, h=12)
    random.seed(2)
    for r in range(22):                                                                # bricks
        for c in range(9):
            if random.random() < 0.5:
                box((0.9, 0.06, 0.24), (-4 + c * 1.0 + (r % 2) * 0.5, 3.83, 0.2 + r * 0.42), "#3a1a5e", bevel=0.01, rough=0.9)
    # the door, glowing pink round the frame
    box((2.0, 0.2, 3.3), (0, 3.85, 1.65), "#0d0616", bevel=0.03)
    for x, w, h, z in ((-1.08, 0.1, 3.4, 1.7), (1.08, 0.1, 3.4, 1.7), (0, 2.26, 0.1, 3.4)):
        box((w, 0.1, h), (x, 3.72, z), "#ff4fd8", bevel=0.02, emit=14)
    point_light((0, 2.6, 2.2), 260, "#ff4fd8", radius=0.6)
    mark("door", (0, 3.75, 1.9), 1.3)
    box((3.4, 0.14, 1.3), (0, 3.78, 4.75), "#12041f", bevel=0.08)
    text("CLUB", (0, 3.68, 5.05), 0.42, "#5ef0ff", emit=14)
    text("GLOWSTICK", (0, 3.68, 4.48), 0.44, "#ff4fd8", emit=14)
    mark("sign", (0, 3.68, 4.75), 1.7)
    # velvet rope, red carpet, the list on a stand
    box((2.0, 10, 0.03), (0, -1.2, 0.015), "#a3122b", bevel=0, rough=0.95)
    rope_post(-1.25, 1.5); rope_post(-1.25, 3.2); rope_post(1.25, 1.5); rope_post(1.25, 3.2)
    rope((-1.25, 1.5, 1.0), (-1.25, 3.2, 1.0)); rope((1.25, 1.5, 1.0), (1.25, 3.2, 1.0))
    cyl(0.03, 1.2, (1.55, 1.2, 0.6), "#d4a72c", metal=0.9, rough=0.3)
    box((0.5, 0.05, 0.65), (1.55, 1.15, 1.35), "#fff8e7", bevel=0.01, rot=(R(-20), 0, R(-15)))
    for i in range(4):
        box((0.34, 0.01, 0.03), (1.55, 1.1, 1.52 - i * 0.1), "#343a40", bevel=0, rot=(R(-20), 0, R(-15)))
    mark("list", (1.55, 1.12, 1.35), 0.4)
    # disco ball and beams
    cyl(0.01, 1.0, (-1.45, 2.6, 4.0), "#aaaaaa")
    ball = sphere(0.36, (-1.45, 2.6, 3.3), "#e9ecef", metal=1.0, rough=0.08)
    ball.data.polygons.foreach_set("use_smooth", [False] * len(ball.data.polygons))
    mark("ball", (-1.45, 2.6, 3.3), 0.6)
    spot_light((-3.5, -1, 6), (0.5, 3, 1), 5000, "#5ef0ff", angle=22, blend=0.4)
    spot_light((3.5, -1, 6), (-0.5, 3, 1), 5000, "#ff4fd8", angle=22, blend=0.4)
    area_light((0, -3, 3), (R(70), 0, 0), 150, "#a98bff", size=5)
    done("bouncer", 1.0)


# ----------------------------------------------------------------- 5 Pizza Pal: Tony Bot's
def pizza():
    sky("#2a0d08", "#5a1f12", 0.5)
    fog(0.006, "#ffb070", size=(40, 50, 16), loc=(0, 10, 7.5))
    for i in range(-8, 9):
        for j in range(-8, 9):
            box((0.7, 0.7, 0.04), (i * 0.7, j * 0.7, -0.02), "#f8efe0" if (i + j) % 2 else "#d6303a", bevel=0, rough=0.25)
    wall("#e6c39a", y=4.6, h=10)
    box((14, 0.1, 2.0), (0, 4.42, 1.0), "#8a3a22", bevel=0)                              # dado
    # the brick oven, fire inside
    ox, oy = 1.5, 3.6
    box((2.1, 1.8, 2.5), (ox, oy, 1.25), "#b5553a", bevel=0.08, rough=0.9)
    sphere(1.05, (ox, oy, 2.5), "#b5553a", scale=(1, 0.86, 0.8), rough=0.9)
    cyl(0.62, 0.3, (ox, oy - 0.82, 1.55), "#1a0a06", rot=(R(90), 0, 0), bevel=0)
    box((1.24, 0.3, 0.62), (ox, oy - 0.82, 1.24), "#1a0a06", bevel=0)
    for dx, h, c in ((-0.25, 0.5, "#ff7a1a"), (0.05, 0.7, "#ffb02e"), (0.3, 0.45, "#ff5a1a")):
        cyl(0.16, h, (ox + dx, oy - 0.6, 1.0 + h / 2), c, r2=0.01, emit=18)
    point_light((ox, oy - 1.2, 1.4), 500, "#ff8a2e", radius=0.4)
    mark("oven", (ox, oy - 0.85, 1.4), 0.75)
    cyl(0.22, 2.2, (ox + 0.3, oy + 0.2, 4.3), "#8a3a22", rough=0.9)                       # chimney
    box((2.4, 0.5, 0.14), (ox, oy - 0.75, 0.92), "#5a3d2e", bevel=0.03)
    # the counter with a stack of boxes and a hot pie
    cx, cy = -1.4, 2.6
    box((1.7, 0.9, 1.1), (cx, cy, 0.55), "#2f6b4f", bevel=0.05)
    box((1.8, 1.0, 0.08), (cx, cy, 1.14), "#f8efe0", bevel=0.03, rough=0.2)
    for i in range(4):
        box((0.8, 0.8, 0.09), (cx - 0.35, cy, 1.23 + i * 0.1), "#f4ecd8", bevel=0.01, rot=(0, 0, R(i * 5 - 6)))
    cyl(0.36, 0.05, (cx + 0.42, cy - 0.15, 1.21), "#e8a85c", rough=0.7)
    cyl(0.31, 0.02, (cx + 0.42, cy - 0.15, 1.245), "#e03131", rough=0.5)
    for a in range(6):
        cyl(0.05, 0.015, (cx + 0.42 + math.cos(a) * 0.17, cy - 0.15 + math.sin(a) * 0.17, 1.26), "#ffe066")
    mark("pie", (cx + 0.42, cy - 0.15, 1.3), 0.4)
    # neon sign and hanging lamps
    box((3.4, 0.12, 1.15), (-0.8, 4.4, 4.6), "#2a0d08", bevel=0.08)
    text("TONY BOT'S", (-0.8, 4.3, 4.85), 0.4, "#ffe066", emit=12)
    text("PIZZA", (-0.8, 4.3, 4.35), 0.44, "#ff5a3c", emit=14)
    mark("sign", (-0.8, 4.3, 4.6), 1.7)
    for lx in (-1.5, 0.2):
        cyl(0.01, 2.0, (lx, 2.2, 5.6), "#1a0a06")
        cyl(0.3, 0.3, (lx, 2.2, 4.5), "#d6303a", r2=0.08, rot=(R(180), 0, 0))
        spot_light((lx, 2.2, 4.4), (lx, 2.0, 0), 900, "#ffd9a0", angle=70, blend=0.8)
    for i in range(5):                                                                    # garlic and peppers on a string
        sphere(0.1, (-2.4 + i * 0.22, 4.3, 3.1 - (i % 2) * 0.12), "#d6303a" if i % 2 else "#f8efe0")
    area_light((0, -3, 3), (R(70), 0, 0), 260, "#ffe2c2", size=5)
    done("pizza", 0.3)


# ----------------------------------------------------------------- 6 Library Larry: Willowby Library
def library():
    sky("#2a1a10", "#5a3a22", 0.5)
    fog(0.01, "#ffe2b0", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((40, 30, 0.2), (0, 6, -0.1), "#6b4428", bevel=0, rough=0.35)
    box((3.0, 12, 0.02), (0, -1.0, 0.01), "#8a2f3a", bevel=0, rough=0.95)                    # runner rug
    wall("#3a2416", y=6.4, h=12)
    random.seed(11)
    cols = ["#8b2f2f", "#2f4b8b", "#3b6e4f", "#c9a227", "#5b3f8b", "#e8e2d4", "#b5553a", "#2f6b6b"]

    def shelf(x, y, w, h, rz=0.0):
        c, s = math.cos(rz), math.sin(rz)
        box((w, 0.5, h), (x, y, h / 2), "#4a2f1c", bevel=0.03, rot=(0, 0, rz))
        z = 0.25
        while z < h - 0.6:
            box((w - 0.1, 0.52, 0.06), (x, y, z), "#5a3a22", bevel=0, rot=(0, 0, rz))
            t = -w / 2 + 0.12
            while t < w / 2 - 0.15:
                bw = random.choice([0.07, 0.09, 0.12]); bh = random.choice([0.42, 0.5, 0.56])
                box((bw, 0.36, bh), (x + c * t + s * 0.12, y + s * t - c * 0.12, z + 0.03 + bh / 2), random.choice(cols), bevel=0.008,
                    rot=(0, R(random.choice([0, 0, 0, 7])), rz))
                t += bw + 0.012
            z += 0.72

    shelf(-2.1, 3.6, 2.0, 5.2, R(22)); shelf(2.1, 3.6, 2.0, 5.2, R(-22))
    shelf(0, 6.1, 3.2, 6.5)
    # a tall window between the stacks, light pouring in
    box((1.5, 0.1, 3.2), (0, 6.0, 5.4), "#ffe9b8", bevel=0.02, emit=6)
    box((0.08, 0.14, 3.2), (0, 5.95, 5.4), "#3a2416", bevel=0)
    spot_light((0, 5.6, 6.5), (0, 0.5, 0), 12000, "#ffe0a0", angle=34, blend=0.5)
    mark("window", (0, 6.0, 5.4), 1.2)
    # the desk with a lamp, the overdue book and a QUIET sign
    dx, dy = -1.35, 2.0
    box((1.5, 0.8, 1.05), (dx, dy, 0.52), "#5a3a22", bevel=0.05)
    box((1.6, 0.9, 0.08), (dx, dy, 1.1), "#3a2416", bevel=0.03, rough=0.3)
    cyl(0.14, 0.04, (dx - 0.4, dy, 1.16), "#d4a72c", metal=0.9, rough=0.3)
    cyl(0.025, 0.5, (dx - 0.4, dy, 1.4), "#d4a72c", metal=0.9, rough=0.3)
    cyl(0.1, 0.5, (dx - 0.4, dy - 0.06, 1.7), "#2f6b4f", rot=(R(90), 0, R(90)), rough=0.3, emit=0.6)
    point_light((dx - 0.4, dy - 0.2, 1.5), 60, "#ffe0a3", radius=0.2)
    mark("lamp", (dx - 0.4, dy - 0.1, 1.6), 0.4)
    for i, c in enumerate(["#8b2f2f", "#2f4b8b", "#c9a227"]):
        box((0.5, 0.36, 0.09), (dx + 0.3, dy - 0.05, 1.19 + i * 0.09), c, bevel=0.01, rot=(0, 0, R(i * 9 - 8)))
    mark("books", (dx + 0.3, dy - 0.05, 1.4), 0.4)
    sign("SHHH", (1.5, 2.2, 1.75), 0.26, "#fff8e7", "#8b2f2f", pad=(0.16, 0.1))
    cyl(0.04, 1.6, (1.5, 2.25, 0.8), "#3a2416")
    cyl(0.3, 0.05, (1.5, 2.25, 0.03), "#3a2416")
    # rolling ladder
    for lx in (2.25, 2.75):
        box((0.07, 0.07, 4.4), (lx, 3.0, 2.1), "#c9965e", bevel=0.01, rot=(R(-12), 0, R(-22)))
    for i in range(8):
        box((0.5, 0.05, 0.05), (2.5, 2.62 + i * 0.105, 0.5 + i * 0.5), "#c9965e", bevel=0.01, rot=(0, 0, R(-22)))
    area_light((0, -3, 3), (R(70), 0, 0), 240, "#ffe2c2", size=5)
    done("library", 0.6)


# ----------------------------------------------------------------- 7 Gym Bro Bot: Swole Patrol
def gym():
    sky("#1a0810", "#3d0c1a", 0.5)
    fog(0.008, "#ff9ab0", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((40, 30, 0.2), (0, 6, -0.1), "#22242e", bevel=0, rough=0.5)
    for x in range(-6, 7):
        box((0.03, 12, 0.01), (x * 1.0, 2, 0.005), "#2f323f", bevel=0)
    wall("#2b1a24", y=5.0, h=10)
    box((14, 0.08, 3.0), (0, 4.82, 2.0), "#3d4a66", bevel=0, rough=0.05, metal=1.0)        # mirror
    box((14, 0.1, 0.12), (0, 4.8, 3.55), "#ff4d6d", bevel=0, emit=10)
    box((3.6, 0.12, 1.2), (0, 4.76, 4.7), "#12060a", bevel=0.08)
    text("SWOLE", (0, 4.66, 4.95), 0.44, "#ff4d6d", emit=14)
    text("PATROL", (0, 4.66, 4.42), 0.44, "#ffffff", emit=10)
    mark("sign", (0, 4.66, 4.7), 1.8)
    # dumbbell rack
    rx, ry = 1.5, 3.0
    for z in (0.5, 1.05, 1.6):
        box((1.9, 0.5, 0.07), (rx, ry, z), "#15171d", bevel=0.01, rot=(R(-14), 0, R(-12)))
        for i in range(4):
            c = ["#ff4d6d", "#ffd43b", "#4dabf7", "#69db7c"][i]
            px = rx - 0.68 + i * 0.45
            py = ry - 0.02 + (i - 1.5) * 0.095
            cyl(0.035, 0.34, (px, py, z + 0.15), "#ced4da", rot=(0, R(90), R(-12)), metal=0.9, rough=0.3)
            for s in (-0.14, 0.14):
                cyl(0.12, 0.09, (px + s, py + s * 0.2, z + 0.15), c, rot=(0, R(90), R(-12)), verts=8, rough=0.4)
    for lx in (-0.95, 0.95):
        box((0.08, 0.5, 1.9), (rx + lx, ry + lx * -0.2, 0.95), "#15171d", bevel=0.01, rot=(0, 0, R(-12)))
    mark("rack", (rx, ry, 1.2), 0.9)
    # heavy bag
    bx, by = -1.5, 3.1
    cyl(0.015, 1.9, (bx, by, 5.0), "#888888")
    cyl(0.4, 1.7, (bx, by, 3.0 - 0.45), "#d6303a", bevel=0.12, rough=0.5)
    box((0.82, 0.1, 0.18), (bx, by - 0.36, 3.0), "#ffffff", bevel=0.02)
    mark("bag", (bx, by - 0.4, 2.5), 0.6)
    # kettlebells and the sign-up sheet
    for i, c in enumerate(["#ffd43b", "#4dabf7"]):
        sphere(0.2, (-1.75 + i * 0.5, 1.7, 0.2), c, rough=0.35)
        torus(0.1, 0.03, (-1.75 + i * 0.5, 1.7, 0.42), "#15171d", rot=(R(90), 0, 0))
    box((2.6, 1.2, 0.3), (-0.1, 4.0, 0.15), "#15171d", bevel=0.05)                         # bench
    box((0.55, 0.05, 0.75), (1.75, 1.5, 1.3), "#fff8e7", bevel=0.01, rot=(R(-15), 0, R(-18)))
    text("$99", (1.75, 1.46, 1.3), 0.2, "#d6303a", rot=(R(75), 0, R(-18)))
    cyl(0.03, 1.2, (1.75, 1.55, 0.6), "#15171d")
    mark("fee", (1.75, 1.47, 1.3), 0.4)
    spot_light((-3, -1, 6), (0, 3, 1), 4500, "#ff4d6d", angle=30, blend=0.6)
    spot_light((3, -1, 6), (0, 3, 1), 3500, "#ffd9e0", angle=34, blend=0.6)
    area_light((0, -3, 3), (R(70), 0, 0), 200, "#ffd0da", size=5)
    done("gym", 1.5)


# ----------------------------------------------------------------- 8 Vending Vince: floor 3, by the lifts
def vending():
    sky("#1a2030", "#3a4458", 0.5)
    fog(0.005, "#cfe3ff", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((40, 30, 0.2), (0, 6, -0.1), "#6b7a8f", bevel=0, rough=0.2)
    for i in range(-8, 9):
        box((0.02, 16, 0.01), (i * 0.9, 2, 0.005), "#586578", bevel=0)
    wall("#aab6c6", y=5.0, h=10)
    box((14, 0.1, 1.2), (0, 4.82, 0.6), "#586578", bevel=0)
    # the lift doors and the floor number
    box((2.4, 0.16, 3.3), (0, 4.84, 1.65), "#3a4458", bevel=0.03)
    for x in (-0.56, 0.56):
        box((1.06, 0.1, 3.1), (x, 4.76, 1.58), "#c4ccd6", bevel=0.02, metal=0.9, rough=0.25)
    box((0.9, 0.1, 0.5), (0, 4.76, 3.75), "#0d1124", bevel=0.04)
    text("3", (0, 4.68, 3.75), 0.4, "#ff9f1a", emit=14)
    mark("floor", (0, 4.68, 3.75), 0.5)
    box((0.2, 0.06, 0.4), (1.5, 4.78, 1.5), "#3a4458", bevel=0.03)
    sphere(0.045, (1.5, 4.72, 1.58), "#51ff8f", emit=18)
    # the machine: a glowing wall of cans
    mx, my = 1.5, 3.1
    box((1.5, 1.0, 3.0), (mx, my, 1.5), "#e63946", bevel=0.06, rough=0.3, rot=(0, 0, R(-14)))
    c14, s14 = math.cos(R(-14)), math.sin(R(-14))
    fx, fy = mx + s14 * 0.52 * -1, my - c14 * 0.52
    box((1.0, 0.05, 1.9), (fx - 0.16, fy + 0.04, 1.85), "#dff6ff", bevel=0.02, emit=4, rot=(0, 0, R(-14)))
    random.seed(8)
    for r in range(5):
        for c in range(4):
            cyl(0.085, 0.24, (fx - 0.5 + c * 0.23, fy - 0.03 + (c - 1.5) * -0.055, 1.12 + r * 0.36),
                random.choice(["#ff3b4e", "#ffd43b", "#3d8bff", "#51cf66", "#ff8c42"]), rough=0.3, emit=0.6)
    box((0.26, 0.06, 0.7), (fx + 0.5, fy - 0.1, 1.7), "#2b2f38", bevel=0.02, rot=(0, 0, R(-14)))
    box((0.16, 0.02, 0.12), (fx + 0.5, fy - 0.14, 1.9), "#51ff8f", bevel=0.01, emit=10, rot=(0, 0, R(-14)))
    box((1.0, 0.08, 0.36), (fx - 0.1, fy + 0.02, 0.45), "#15171d", bevel=0.03, rot=(0, 0, R(-14)))
    point_light((fx - 0.2, fy - 0.9, 1.9), 220, "#dff6ff", radius=0.5)
    mark("machine", (fx - 0.16, fy, 1.85), 0.9)
    mark("slot", (fx - 0.1, fy, 0.45), 0.4)
    # water cooler and a tired plant
    wx, wy = -1.5, 3.0
    box((0.6, 0.6, 1.2), (wx, wy, 0.6), "#f1f3f5", bevel=0.05)
    cyl(0.26, 0.7, (wx, wy, 1.6), "#8fd3ff", rough=0.05, alpha=0.75, emit=0.3)
    sphere(0.26, (wx, wy, 1.95), "#8fd3ff", rough=0.05, alpha=0.75, scale=(1, 1, 0.5))
    mark("cooler", (wx, wy - 0.3, 1.6), 0.4)
    plant(-2.2, 4.2, 0, pot="#586578", leaf="#51a36a", s=1.5)
    sign("OUT OF ORDER?", (-1.5, 4.78, 2.9), 0.13, "#343a40", "#fff36b", rot=(R(90), R(-5), 0), pad=(0.12, 0.1))
    # strip lights
    for y in (1.0, 3.6):
        box((2.6, 0.3, 0.06), (0, y, 5.6), "#ffffff", bevel=0, emit=12)
        area_light((0, y, 5.5), (0, 0, 0), 700, "#eaf4ff", size=2.6, size_y=0.3)
    mark("tube", (0, 3.6, 5.6), 1.4)
    area_light((0, -3, 3), (R(70), 0, 0), 220, "#eaf4ff", size=5)
    done("vending", 0.2)


# ----------------------------------------------------------------- 9 Hotel Holly: the lobby of Hotel Snoozeville
def hotel():
    sky("#2a1040", "#6a3a8a", 0.5)
    fog(0.006, "#ffd9b8", size=(40, 50, 16), loc=(0, 10, 7.5))
    for i in range(-7, 8):
        for j in range(-7, 8):
            box((0.9, 0.9, 0.04), (i * 0.9, j * 0.9, -0.02), "#f6e7d4" if (i + j) % 2 else "#d9b99a", bevel=0, rough=0.12)
    box((2.4, 12, 0.03), (0, -0.8, 0.02), "#9d2f4e", bevel=0, rough=0.95)                    # carpet
    wall("#7a4a9a", y=5.2, h=12)
    for x in (-3.2, 3.2):
        cyl(0.4, 9, (x, 4.6, 4.5), "#f6e7d4", rough=0.3)
    # reception desk and the wall of keys
    box((4.4, 1.0, 1.25), (0, 3.8, 0.62), "#5a2f6f", bevel=0.06, rough=0.3)
    box((4.6, 1.15, 0.1), (0, 3.8, 1.3), "#f6e7d4", bevel=0.03, rough=0.1)
    box((4.4, 0.05, 0.08), (0, 3.28, 0.95), "#e9c46a", bevel=0, metal=0.9, rough=0.25)
    box((3.0, 0.12, 1.7), (0, 5.05, 3.0), "#3a1a4a", bevel=0.05)
    for r in range(3):
        for c in range(7):
            x, z = -1.2 + c * 0.4, 3.55 - r * 0.5
            box((0.3, 0.04, 0.4), (x, 4.97, z), "#2a1040", bevel=0.02)
            if (r * 7 + c) % 4:
                cyl(0.05, 0.02, (x, 4.93, z + 0.08), "#e9c46a", rot=(R(90), 0, 0), metal=0.9, rough=0.2)
                box((0.03, 0.02, 0.16), (x, 4.93, z - 0.04), "#e9c46a", bevel=0, metal=0.9, rough=0.2)
    mark("keys", (0, 4.95, 3.0), 1.5)
    sphere(0.14, (-1.3, 3.5, 1.42), "#e9c46a", scale=(1, 1, 0.7), metal=0.9, rough=0.2)
    mark("bell", (-1.3, 3.5, 1.45), 0.3)
    box((3.6, 0.1, 0.9), (0, 5.04, 4.75), "#2a1040", bevel=0.08)
    text("HOTEL SNOOZEVILLE", (0, 4.96, 4.75), 0.26, "#ffe9a8", emit=9)
    mark("sign", (0, 4.96, 4.75), 1.8)
    # chandelier
    cyl(0.015, 1.6, (0, 2.4, 6.6), "#e9c46a")
    torus(0.75, 0.04, (0, 2.4, 5.7), "#e9c46a", metal=0.9, rough=0.2)
    for a in range(8):
        an = a * math.tau / 8
        sphere(0.11, (math.cos(an) * 0.75, 2.4 + math.sin(an) * 0.75, 5.85), "#fff3c9", emit=22)
    point_light((0, 2.4, 5.4), 900, "#ffe2a8", radius=0.8)
    mark("chandelier", (0, 2.4, 5.8), 1.2)
    # luggage cart and a palm
    lx, ly = 1.55, 2.4
    box((1.0, 0.7, 0.08), (lx, ly, 0.22), "#9d2f4e", bevel=0.02)
    for px in (-0.45, 0.45):
        cyl(0.03, 1.9, (lx + px, ly, 1.15), "#e9c46a", metal=0.9, rough=0.2)
    torus(0.45, 0.03, (lx, ly, 2.1), "#e9c46a", rot=(R(90), 0, 0), metal=0.9, rough=0.2)
    box((0.8, 0.5, 0.45), (lx, ly, 0.5), "#8a5a3c", bevel=0.06)
    box((0.6, 0.42, 0.35), (lx - 0.05, ly, 0.9), "#2f6b8b", bevel=0.06)
    box((0.42, 0.34, 0.26), (lx + 0.05, ly, 1.2), "#e9c46a", bevel=0.05)
    mark("luggage", (lx, ly - 0.3, 0.9), 0.6)
    plant(-1.75, 2.5, 0, pot="#e9c46a", leaf="#3c8d5a", s=1.9)
    area_light((0, -3, 3), (R(70), 0, 0), 260, "#ffe2c2", size=5)
    done("hotel", 0.3)


# ----------------------------------------------------------------- 10 Grandma's Fridge: the kitchen
def fridge():
    sky("#ffe1cf", "#fff4e6", 0.9)
    fog(0.004, "#fff0d8", size=(40, 50, 16), loc=(0, 10, 7.5))
    for i in range(-8, 9):
        for j in range(-8, 9):
            box((0.7, 0.7, 0.04), (i * 0.7, j * 0.7, -0.02), "#fff7ec" if (i + j) % 2 else "#f4a3b4", bevel=0, rough=0.3)
    wall("#ffe3d3", y=4.6, h=10)
    for i in range(-10, 11):                                                                # wallpaper stripes
        box((0.16, 0.02, 10), (i * 0.62, 4.44, 5), "#ffd0c0", bevel=0)
    # counter with the cookie jar, right in the light
    cx, cy = -1.35, 3.0
    box((2.2, 1.0, 1.15), (cx, cy, 0.57), "#9bd1e5", bevel=0.05)
    box((2.3, 1.1, 0.09), (cx, cy, 1.2), "#fff7ec", bevel=0.03, rough=0.15)
    for dx in (-0.5, 0.5):
        box((0.86, 0.04, 0.8), (cx + dx, cy - 0.5, 0.6), "#b8e2f0", bevel=0.04)
        sphere(0.04, (cx + dx * 0.3, cy - 0.54, 0.9), "#ffb4a2")
    jx = cx + 0.25
    cyl(0.36, 0.62, (jx, cy - 0.1, 1.56), "#f6c98b", bevel=0.12, rough=0.25, coat=1)
    cyl(0.39, 0.1, (jx, cy - 0.1, 1.92), "#e56b6f", bevel=0.03)
    sphere(0.1, (jx, cy - 0.1, 2.02), "#e56b6f")
    box((0.5, 0.02, 0.2), (jx, cy - 0.46, 1.56), "#fff7ec", bevel=0.02)
    text("COOKIES", (jx, cy - 0.48, 1.56), 0.085, "#8a3a22")
    spot_light((jx + 0.3, cy - 1.6, 4.4), (jx, cy - 0.1, 1.6), 1500, "#fff0c8", angle=28, blend=0.5)
    mark("jar", (jx, cy - 0.3, 1.65), 0.6)
    cyl(0.2, 0.03, (cx - 0.6, cy - 0.15, 1.26), "#ffffff")                                   # one cookie on a plate
    cyl(0.12, 0.03, (cx - 0.6, cy - 0.15, 1.29), "#c98a4b", rough=0.9)
    # the window with gingham curtains, sun coming in
    wx, wz = 1.4, 3.3
    box((2.0, 0.12, 1.9), (wx, 4.5, wz), "#ffffff", bevel=0.04)
    box((1.8, 0.1, 1.7), (wx, 4.46, wz), "#bfe9ff", bevel=0, emit=4)
    box((0.08, 0.14, 1.7), (wx, 4.42, wz), "#ffffff", bevel=0); box((1.8, 0.14, 0.08), (wx, 4.42, wz), "#ffffff", bevel=0)
    for s in (-1, 1):
        box((0.5, 0.06, 1.9), (wx + s * 0.85, 4.36, wz), "#ff8fab", bevel=0.05, rough=0.9)
    box((2.3, 0.08, 0.3), (wx, 4.36, wz + 1.0), "#ff8fab", bevel=0.05, rough=0.9)
    spot_light((wx + 1.2, 7.5, 6), (0, 0.5, 0), 20000, "#fff0c8", angle=28, blend=0.4)
    mark("window", (wx, 4.46, wz), 1.1)
    # oven with a pie, clock, hanging pots
    ox, oy = 1.5, 3.2
    box((1.3, 1.0, 1.2), (ox, oy, 0.6), "#fff7ec", bevel=0.05)
    box((0.95, 0.04, 0.55), (ox, oy - 0.5, 0.6), "#3a2a2a", bevel=0.04, emit=1.2, emit_color="#ff9a3c")
    for i in range(4):
        sphere(0.05, (ox - 0.45 + i * 0.3, oy - 0.52, 1.08), "#e56b6f")
    mark("oven", (ox, oy - 0.52, 0.6), 0.6)
    cyl(0.3, 0.1, (ox, oy, 1.27), "#e8a85c", r2=0.36, rough=0.7)
    cyl(0.38, 0.08, (-0.1, 4.44, 4.4), "#fff7ec", rot=(R(90), 0, 0))
    box((0.03, 0.02, 0.24), (-0.1, 4.38, 4.48), "#3a2a2a", bevel=0); box((0.18, 0.02, 0.03), (-0.03, 4.38, 4.4), "#3a2a2a", bevel=0)
    box((2.0, 0.05, 0.05), (-1.5, 4.3, 3.6), "#8a5a3c", bevel=0)
    for i, c in enumerate(["#e56b6f", "#9bd1e5", "#f6c98b"]):
        cyl(0.2 - i * 0.02, 0.2, (-2.1 + i * 0.6, 4.25, 3.25), c, rot=(R(90), 0, 0), rough=0.3)
    plant(2.3, 4.0, 1.25, pot="#e56b6f", leaf="#69b578", s=0.8)
    area_light((0, -3, 3), (R(70), 0, 0), 320, "#fff0e0", size=5)
    done("fridge", 0.0)


# ----------------------------------------------------------------- 11 Ride Ronnie: the Mega Loop at sunset
def ride():
    sky("#3a5bd9", "#ff8fb0", 1.2)
    sun((R(70), 0, R(20)), 2.2, "#ffc2a0")
    box((60, 60, 0.2), (0, 20, -0.1), "#5a4a7a", bevel=0, rough=0.7)
    box((2.6, 13, 0.02), (0, -0.5, 0.01), "#7a66a0", bevel=0, rough=0.6)
    # the coaster: a big loop and hills behind
    lx, ly, lz = 0.6, 9, 4.6
    torus(3.3, 0.14, (lx, ly, lz), "#ff006e", rot=(R(90), 0, R(12)), rough=0.3)
    torus(3.3, 0.06, (lx, ly - 0.3, lz), "#ffbe0b", rot=(R(90), 0, R(12)), rough=0.3)
    for a in range(10):
        an = a * math.tau / 10
        cyl(0.05, 1.0, (lx + math.cos(an) * 3.3, ly + 0.3, lz + math.sin(an) * 3.3), "#ffffff", rot=(R(90), 0, 0))
    for i in range(-8, 9):
        z = 2.2 + 1.8 * math.sin(i * 0.6)
        box((1.15, 0.2, 0.16), (i * 1.1, 11, z + 1.5), "#3a86ff", bevel=0.03, rot=(0, -math.atan(1.8 * 0.6 * math.cos(i * 0.6) / 1.1), 0))
        cyl(0.06, z + 1.5, (i * 1.1, 11.2, (z + 1.5) / 2), "#e9ecef")
    for i in range(3):                                                                       # the train at the top of the loop
        box((0.6, 0.5, 0.36), (lx - 0.8 + i * 0.7, ly - 0.2, lz + 3.05 - abs(i - 1) * 0.12), "#ffbe0b", bevel=0.08, rot=(0, R((i - 1) * -14), R(12)))
    mark("loop", (lx, ly, lz), 3.2)
    mark("train", (lx, ly - 0.2, lz + 3.05), 0.9)
    # ferris wheel far off
    torus(2.6, 0.08, (-5.5, 18, 5.2), "#ffe9a8", rot=(R(90), 0, 0), emit=3)
    for a in range(8):
        an = a * math.tau / 8
        sphere(0.26, (-5.5 + math.cos(an) * 2.6, 18, 5.2 + math.sin(an) * 2.6), ["#ff6b6b", "#ffd43b", "#4dabf7", "#69db7c"][a % 4], emit=6)
    cyl(0.1, 5.2, (-5.5, 18.2, 2.6), "#e9ecef")
    mark("wheel", (-5.5, 18, 5.2), 2.8)
    # the queue: rails, the wait sign, a ticket tent, balloons
    for x in (-1.3, 1.3):
        for y in (1.2, 2.6, 4.0):
            cyl(0.04, 1.0, (x, y, 0.5), "#e9ecef", metal=0.8, rough=0.3)
        box((0.05, 2.9, 0.05), (x, 2.6, 0.95), "#e9ecef", bevel=0, metal=0.8, rough=0.3)
        box((0.05, 2.9, 0.05), (x, 2.6, 0.55), "#e9ecef", bevel=0, metal=0.8, rough=0.3)
    cyl(0.05, 2.6, (1.6, 2.0, 1.3), "#3a86ff")
    box((1.2, 0.1, 0.95), (1.6, 1.95, 2.75), "#ffbe0b", bevel=0.06)
    text("WAIT", (1.6, 1.88, 2.98), 0.2, "#3a2a00")
    text("2 HRS", (1.6, 1.88, 2.62), 0.3, "#d6303a")
    mark("wait", (1.6, 1.9, 2.75), 0.7)
    tx, ty = -1.65, 3.6
    box((1.4, 1.2, 1.5), (tx, ty, 0.75), "#fff7ec", bevel=0.04)
    cyl(1.15, 1.0, (tx, ty, 2.0), "#ff006e", r2=0.05, verts=8)
    sphere(0.09, (tx, ty, 2.55), "#ffbe0b")
    for i, c in enumerate(["#ff6b6b", "#ffd43b", "#4dabf7"]):
        sphere(0.24, (tx - 0.3 + i * 0.3, ty - 0.7, 2.9 + (i % 2) * 0.3), c, scale=(1, 1, 1.2), rough=0.15, coat=1)
        cyl(0.006, 1.6, (tx - 0.3 + i * 0.3, ty - 0.7, 2.0 + (i % 2) * 0.3), "#ffffff")
    mark("balloons", (tx, ty - 0.7, 3.0), 0.6)
    string_lights((-2.6, 5.0, 4.4), (2.6, 5.0, 4.4), n=12, sag=0.5)
    cloud(-3, 30, 11, 3, "#ffd6e6"); cloud(5, 34, 14, 3.4, "#ffd6e6")
    area_light((0, -3, 3), (R(70), 0, 0), 300, "#ffd0e0", size=5)
    done("ride", 0.4)


# ----------------------------------------------------------------- 12 Guard Gary: the gate of Castle Crumbleton
def castle():
    sky("#27304a", "#7fa8a0", 0.9)
    fog(0.008, "#cfe6dd", size=(40, 50, 16), loc=(0, 10, 7.5))
    box((60, 60, 0.2), (0, 20, -0.1), "#4a5a48", bevel=0, rough=0.9)
    for i in range(13):                                                                       # drawbridge planks
        box((2.6, 0.62, 0.1), (0, -4.6 + i * 0.66, 0.03), "#7a5a3c" if i % 2 else "#6b4d32", bevel=0.02, rough=0.8)
    box((30, 9, 0.05), (0, -1.0, -0.06), "#2f5d6e", bevel=0, rough=0.05)                     # the moat
    stone, dark = "#8d99ae", "#6b768a"
    # curtain wall, gate arch and portcullis
    for x in (-3.4, 3.4):
        box((4.6, 1.4, 5.6), (x, 5.0, 2.8), stone, bevel=0.05, rough=0.95)
    box((2.2, 1.4, 2.2), (0, 5.0, 4.5), stone, bevel=0.05, rough=0.95)
    box((2.2, 0.3, 3.4), (0, 5.5, 1.7), "#141821", bevel=0)
    cyl(1.1, 0.4, (0, 4.42, 3.4), dark, rot=(R(90), 0, 0), bevel=0)
    cyl(0.95, 0.5, (0, 4.4, 3.4), "#141821", rot=(R(90), 0, 0), bevel=0)
    for i in range(7):
        cyl(0.045, 3.9, (-0.84 + i * 0.28, 4.5, 1.95), "#3a3f4c", metal=0.8, rough=0.4)
    for z in (0.6, 1.4, 2.2, 3.0):
        box((1.9, 0.07, 0.07), (0, 4.5, z), "#3a3f4c", bevel=0, metal=0.8, rough=0.4)
    mark("gate", (0, 4.5, 1.9), 1.2)
    random.seed(5)
    for _ in range(60):
        x = random.uniform(-5.2, 5.2)
        if abs(x) < 1.2:
            continue
        box((0.6, 0.06, 0.3), (x, 4.28, random.uniform(0.3, 5.2)), random.choice([dark, "#a3aec2"]), bevel=0.02, rough=0.95)
    for i in range(-9, 10):                                                                   # battlements
        if i % 2:
            box((0.5, 1.4, 0.55), (i * 0.55, 5.0, 5.9), stone, bevel=0.04, rough=0.95)
    # two towers with red flags
    for x in (-2.15, 2.15):
        cyl(1.05, 8.0, (x, 5.4, 4.0), stone, rough=0.95, verts=24)
        cyl(1.25, 0.5, (x, 5.4, 8.2), dark, rough=0.95, verts=24)
        cyl(1.3, 2.0, (x, 5.4, 9.45), "#ef233c", r2=0.03, verts=24, rough=0.6)
        box((0.26, 0.1, 0.6), (x, 4.35, 5.4), "#141821", bevel=0.02)
        cyl(0.03, 1.4, (x, 5.4, 11.0), "#3a3f4c")
        box((0.7, 0.03, 0.4), (x + 0.36, 5.4, 11.4), "#ef233c", bevel=0, rot=(0, R(-6), 0))
    # torches either side of the gate
    for x in (-1.45, 1.45):
        box((0.1, 0.3, 0.1), (x, 4.2, 2.3), "#3a3f4c", bevel=0.01)
        cyl(0.07, 0.6, (x, 4.05, 2.55), "#6b4d32", rot=(R(-14), 0, 0))
        cyl(0.13, 0.5, (x, 3.98, 3.02), "#ff9a1a", r2=0.01, emit=24)
        point_light((x, 3.7, 3.0), 420, "#ff8a2e", radius=0.3)
        mark("torchL" if x < 0 else "torchR", (x, 3.98, 3.05), 0.45)
    # the password notice nailed to the wall, a barrel, a shield
    box((0.75, 0.04, 0.95), (1.55, 4.24, 1.4), "#f1e3bd", bevel=0.01, rough=0.9, rot=(0, R(4), 0))
    text("PASSWORD", (1.55, 4.2, 1.62), 0.1, "#5a3a22", rot=(R(90), R(4), 0))
    text("???", (1.55, 4.2, 1.3), 0.24, "#ef233c", rot=(R(90), R(4), 0))
    mark("notice", (1.55, 4.2, 1.4), 0.5)
    cyl(0.36, 0.9, (-1.6, 3.4, 0.45), "#7a5a3c", bevel=0.08, rough=0.8)
    for z in (0.2, 0.7):
        torus(0.37, 0.025, (-1.6, 3.4, z), "#3a3f4c")
    for mx, mz, s in ((-9, 7, 9), (2, 6, 11), (11, 8, 9)):                                   # mountains
        cyl(s, mz * 2, (mx, 40, mz), "#56657a", r2=0.2, verts=6, rough=1.0)
    sphere(1.0, (5, 60, 16), "#fff4d6", emit=8)
    mark("moon", (5, 60, 16), 1.8)
    area_light((0, -3, 3), (R(70), 0, 0), 300, "#cfe6ff", size=5)
    sun((R(55), 0, R(35)), 1.6, "#cfe0ff")
    done("castle", 0.6)


SCENES = {"cone": cone, "parking": parking, "gate": gate, "bouncer": bouncer, "pizza": pizza, "library": library,
          "gym": gym, "vending": vending, "hotel": hotel, "fridge": fridge, "ride": ride, "castle": castle}
