"""Story Mode sets: one per level, each telling the level's situation at a glance.

The character sits in the middle of the frame (x 30-70%, y 18-68%) and the dialogue box
covers the bottom quarter, so the story props live at the sides and along the top.
"""
import math
import random

import kit
from kit import R, area_light, box, chair, cyl, fog, mark, monitor, plant, point_light, rope, rope_post, sign, sky, sphere, spot_light, tag, text, torus

MANIFEST: dict = {}
CAM = dict(cam_loc=(0.9, -7.2, 2.35), cam_rot=(R(84), 0, R(7)), lens=32)
VARIANTS = ("back", "front", "alarm", "win")


def shell(wall, floor, side, trim, ceiling=None, fill=120):
    """A cut-away room: back wall at y=3, side walls at x=+-3.7, camera looking from -y."""
    box((7.6, 0.2, 5.4), (0, 3.1, 2.6), wall, bevel=0, rough=0.85)
    box((0.2, 9, 5.4), (-3.7, -1.4, 2.6), side, bevel=0, rough=0.85)
    box((0.2, 9, 5.4), (3.7, -1.4, 2.6), side, bevel=0, rough=0.85)
    box((7.6, 9, 0.2), (0, -1.4, -0.1), floor, bevel=0, rough=0.35)
    box((7.6, 9, 0.2), (0, -1.4, 5.3), ceiling or side, bevel=0)
    box((7.4, 0.08, 0.2), (0, 2.98, 0.1), trim, bevel=0.01)
    box((0.08, 9, 0.2), (-3.58, -1.4, 0.1), trim, bevel=0.01)
    box((0.08, 9, 0.2), (3.58, -1.4, 0.1), trim, bevel=0.01)
    if fill:
        area_light((0, 0.5, 5.1), (0, 0, 0), fill, "#ffffff", size=4)


def beacon(loc, target=(0, 0, 1.5), power=2500):
    """The alarm light: a red lamp that only exists in the alarm variant."""
    x, y, z = loc
    cyl(0.16, 0.08, (x, y, z + 0.04), "#2b2f38", tags=["alarm"])
    cyl(0.12, 0.2, (x, y, z - 0.08), "#ff2030", tags=["alarm"], emit=30)
    spot_light((x, y, z - 0.2), target, power, "#ff1830", angle=120, blend=0.8, kind="alarm")
    point_light((x, y, z - 0.35), power * 0.12, "#ff2a3c", radius=0.4, kind="alarm")
    mark("beacon", (x, y, z - 0.08), 0.3)


def window(x, z, w, h, glow, emit=1.5, y=2.97):
    box((w + 0.2, 0.1, h + 0.2), (x, y + 0.03, z), "#20232e", bevel=0.02)
    box((w, 0.05, h), (x, y - 0.02, z), glow, emit=emit, bevel=0)


# ----------------------------------------------------------------- level 1: the help desk, night shift
def helpdesk():
    shell(wall="#2f3f78", floor="#1c2449", side="#27336a", trim="#12172e", fill=60)
    sky("#0b1026", "#0b1026", 0.5)
    fog(0.006, "#9fb4ff")
    # --- right: the window onto the sleeping city, with the moon
    wx, wz = 2.2, 3.0
    window(wx, wz, 2.5, 2.1, "#1b2a66", emit=1.3)
    sphere(0.34, (wx + 0.6, 2.9, wz + 0.5), "#fff4c9", emit=10, scale=(1, 0.2, 1))
    for i, (bx, bw, bh) in enumerate([(-1.0, 0.36, 0.8), (-0.6, 0.3, 1.25), (-0.2, 0.4, 0.65), (0.25, 0.32, 1.0), (0.65, 0.36, 0.55), (1.0, 0.3, 0.9)]):
        box((bw, 0.03, bh), (wx + bx, 2.92, wz - 1.05 + bh / 2), "#080c20", bevel=0)
        for k in range(int(bh / 0.2)):
            if (i + k) % 3:
                box((0.06, 0.01, 0.07), (wx + bx - bw / 4 + (k % 2) * bw / 2, 2.9, wz - 0.93 + k * 0.19), "#ffd98a", emit=9, bevel=0)
    box((0.06, 0.06, 2.1), (wx, 2.9, wz), "#20232e", bevel=0)
    box((2.5, 0.06, 0.06), (wx, 2.9, wz), "#20232e", bevel=0)
    spot_light((4.2, 7.5, 6.6), (0.2, -1.0, 0.6), 30000, "#9fc0ff", angle=26, blend=0.25, radius=0.05)
    # --- right, under the window: the server rack and the call board
    box((1.1, 0.8, 1.7), (3.0, 2.45, 0.85), "#141826", bevel=0.03, rough=0.4)
    for i in range(4):
        z = 0.4 + i * 0.36
        box((0.94, 0.05, 0.26), (3.0, 2.03, z), "#262d42", bevel=0.01)
        for j in range(6):
            col = ["#3cf28a", "#3cf28a", "#ffb547", "#49b7ff", "#3cf28a"][(i + j) % 5]
            sphere(0.035, (2.62 + j * 0.085, 2.0, z + 0.04), col, emit=14)
    mark("rack", (2.85, 2.0, 1.0), 0.45)
    # --- the rule, on the wall
    box((1.5, 0.04, 1.15), (-2.55, 2.97, 3.25), "#f4ecd8", bevel=0.01, rough=0.9, rot=(0, R(-3), 0))
    text("NO CODE", (-2.55, 2.94, 3.5), 0.25, "#c92a2a", rot=(R(90), R(-3), 0))
    text("NO RESET", (-2.55, 2.94, 3.2), 0.25, "#c92a2a", rot=(R(90), R(-3), 0))
    text("verify every caller", (-2.55, 2.94, 2.9), 0.1, "#343a40", rot=(R(90), R(-3), 0))
    # --- top: neon sign and the night-shift clock
    box((3.6, 0.06, 0.8), (0.1, 2.97, 4.4), "#0d1124", bevel=0.05)
    text("IT HELP DESK", (0.1, 2.92, 4.4), 0.46, "#5ef0ff", emit=14)
    point_light((0.1, 2.4, 4.3), 90, "#5ef0ff", radius=0.8)
    mark("neon", (0.1, 2.92, 4.4), 1.7)
    box((1.05, 0.08, 0.46), (2.85, 2.96, 4.5), "#0a0a12", bevel=0.04)
    text("02:47", (2.85, 2.9, 4.5), 0.29, "#ffb547", emit=12)
    # --- left: the coworker's desk. Empty chair, jacket, and a locked screen
    rz = R(-22)
    box((0.12, 2.6, 2.3), (-1.2, 2.0, 1.15), "#3d4a85", bevel=0.03, rough=0.95)              # cubicle partition
    box((2.3, 1.0, 0.1), (-2.5, 1.9, 1.0), "#b98a5e", bevel=0.03)
    box((0.1, 0.9, 1.0), (-3.5, 1.9, 0.5), "#8a6240", bevel=0.02)
    sx, sy, sz = monitor((-2.55, 2.05, 1.05), rz=rz, w=1.7, h=1.15, screen="#4a0f1a", emit=1.6, tags=["nowin"], stand=0.4)
    nx, ny = math.sin(rz), -math.cos(rz)
    def on(dx, dz, d=0.06):
        return (sx + nx * d + math.cos(rz) * dx, sy + ny * d + math.sin(rz) * dx, sz + dz)
    for st, col, e in (("nowin", "#ff6170", 11), ("win", "#5dffa0", 12)):
        text("LOCKED" if st == "nowin" else "UNLOCKED", on(0, -0.3), 0.2 if st == "nowin" else 0.17, col, rot=(R(90), 0, rz), emit=e, tags=[st])
        box((0.46, 0.03, 0.34), on(0, 0.06), col, bevel=0.05, rot=(0, 0, rz), emit=e, tags=[st])
        torus(0.16, 0.042, on(0 if st == "nowin" else -0.14, 0.28 if st == "nowin" else 0.32), col, rot=(R(90), R(0 if st == "nowin" else -35), rz), emit=e, tags=[st])
    box((1.6, 0.02, 1.05), on(0, 0, 0.04), "#0d3a1e", bevel=0.005, rot=(0, 0, rz), emit=1.8, tags=["win"])
    point_light((-2.3, 1.3, 1.9), 60, "#ff3b4e", radius=0.4, kind="nowin")
    point_light((-2.3, 1.3, 1.9), 110, "#3dff8a", radius=0.4, kind="win")
    mark("locked", on(0, 0, 0.1), 0.85)
    chair((-2.2, 0.75, 0), rz=R(205), color="#5f72a8")
    box((0.74, 0.12, 0.5), (-2.33, 0.46, 1.22), "#e8590c", bevel=0.05, rot=(R(-8), 0, R(205)), rough=0.9)   # jacket on the chair
    cyl(0.09, 0.22, (-3.2, 1.7, 1.16), "#f1f3f5")
    plant(-3.25, -0.2, 0, pot="#e8590c", leaf="#3c8d5a", s=1.25)
    # --- lights: cool moon, warm lamp, purple fill
    area_light((2, -3, 5.0), (R(40), 0, R(20)), 320, "#8fb0ff", size=5)
    area_light((-2.6, -2.2, 3.2), (R(70), 0, R(-55)), 300, "#7f5af0", size=3)
    spot_light((-2.4, 0.2, 5.0), (-2.4, 1.3, 0.8), 1600, "#bcd0ff", angle=55, blend=0.6, radius=0.3)
    point_light((-1.3, -1.2, 2.2), 110, "#ffcf8f", radius=0.3)
    beacon((0.4, 1.2, 5.2))

    # --- front: Dex's desk
    box((4.8, 1.3, 0.12), (0.3, -1.6, 1.05), "#c0855b", bevel=0.03, front=True, rough=0.45)
    box((4.7, 0.08, 1.0), (0.3, -2.2, 0.5), "#8f5d3b", bevel=0.02, front=True)
    monitor((2.3, -1.2, 1.11), rz=R(-16), w=1.1, h=0.7, front=True, back=True, stand=0.28)
    point_light((0.3, -0.7, 1.9), 70, "#6fb1ff", radius=0.5)                                  # screen glow on Dex
    cyl(0.14, 0.28, (-1.25, -1.9, 1.25), "#ff6b6b", front=True, bevel=0.03, rough=0.3)
    torus(0.085, 0.024, (-1.41, -1.9, 1.26), "#ff6b6b", rot=(R(90), 0, 0), front=True)
    cyl(0.112, 0.02, (-1.25, -1.9, 1.38), "#5b3420", front=True)
    mark("mug", (-1.25, -1.9, 1.42), 0.16)
    box((0.7, 0.4, 0.08), (1.1, -1.95, 1.15), "#2b2f38", bevel=0.02, front=True)              # desk phone
    box((0.22, 0.38, 0.11), (0.88, -1.95, 1.22), "#495057", bevel=0.05, front=True)
    for i in range(3):
        sphere(0.034, (1.12 + i * 0.1, -2.08, 1.2), "#ff3b4e", emit=18 if i == 0 else 2, front=True)
    mark("phone", (1.12, -2.08, 1.21), 0.12)
    box((0.9, 0.3, 0.03), (0.0, -1.75, 1.125), "#22252d", bevel=0.01, front=True)             # keyboard
    box((0.5, 0.36, 0.02), (-0.6, -2.1, 1.12), "#fff3bf", bevel=0.005, rot=(0, 0, R(12)), front=True)
    kit.render("helpdesk", variants=VARIANTS, exposure=1.3, manifest=MANIFEST, **CAM)


# ----------------------------------------------------------------- level 2: the checkout at Gadget Galaxy
def shop():
    shell(wall="#ff9ec4", floor="#a98df5", side="#ffb3d1", trim="#9c36b5", fill=260)
    sky("#ffd6ea", "#ffd6ea", 0.6)
    fog(0.003, "#ffe3f3")
    # --- top: the neon store sign
    box((4.0, 0.06, 0.8), (0.2, 2.97, 4.4), "#2b1d45", bevel=0.05)
    text("GADGET GALAXY", (0.2, 2.92, 4.4), 0.42, "#ff4fd8", emit=12)
    point_light((0.2, 2.4, 4.3), 80, "#ff4fd8", radius=0.8)
    mark("neon", (0.2, 2.92, 4.4), 1.9)
    # --- back: shelves of gadgets (mostly behind Penny)
    random.seed(7)
    colors = ["#ff6b6b", "#4dabf7", "#ffd43b", "#69db7c", "#b197fc", "#ff922b", "#38d9a9", "#f783ac"]
    for z in (1.5, 2.45):
        box((2.6, 0.5, 0.07), (0.2, 2.75, z), "#ffffff", bevel=0.01, rough=0.3)
        x = -1.0
        while x < 1.25:
            w = random.choice([0.35, 0.45, 0.55]); h = random.choice([0.4, 0.55, 0.7])
            box((w, 0.38, h), (x + w / 2, 2.72, z + 0.035 + h / 2), random.choice(colors), bevel=0.03, rough=0.35)
            x += w + 0.06
    # --- left: the price-match board, and the coupon rule under it
    box((1.9, 0.08, 1.5), (-2.5, 2.96, 3.05), "#ffd43b", bevel=0.05, rough=0.4)
    text("WE PRICE", (-2.5, 2.9, 3.45), 0.27, "#5f0f40")
    text("MATCH!", (-2.5, 2.9, 3.08), 0.36, "#e03131")
    text("ask a manager", (-2.5, 2.9, 2.62), 0.15, "#5f0f40")
    mark("pricematch", (-2.5, 2.9, 3.05), 1.0)
    box((1.9, 0.08, 0.62), (-2.5, 2.96, 1.95), "#ffffff", bevel=0.04)
    text("1 COUPON - MAX 20% OFF", (-2.5, 2.9, 1.95), 0.115, "#7048e8")
    # coupon carousel on the floor
    cyl(0.07, 1.3, (-2.9, 1.2, 0.65), "#ced4da", metal=0.8, rough=0.3)
    cyl(0.4, 0.06, (-2.9, 1.2, 0.03), "#ced4da", metal=0.8, rough=0.3)
    for i, c in enumerate(["#ff6b6b", "#4dabf7", "#69db7c", "#ffd43b", "#f783ac", "#b197fc"]):
        an = i * math.tau / 6
        box((0.42, 0.02, 0.24), (-2.9 + math.cos(an) * 0.2, 1.2 + math.sin(an) * 0.2, 0.75 + (i % 3) * 0.3), c,
            bevel=0.01, rot=(0, R(8), an + R(90)), rough=0.5)
    # balloons
    for (x, y, z, c) in [(-3.2, 0.2, 4.3, "#ff6b6b"), (-2.85, -0.1, 4.6, "#4dabf7"), (-3.35, -0.4, 4.0, "#ffd43b")]:
        sphere(0.26, (x, y, z), c, scale=(1, 1, 1.2), rough=0.15, coat=1)
        cyl(0.006, 1.2, (x, y, z - 0.9), "#ffffff")
    # --- right: the manager's office. Door shut, light on behind the frosted glass
    dx = 2.8
    box((1.55, 0.14, 3.05), (dx, 2.98, 1.52), "#5f3dc4", bevel=0.03)                           # frame
    box((1.3, 0.1, 2.85), (dx, 2.93, 1.47), "#7950f2", bevel=0.03, tags=["nowin"], rough=0.4)   # door
    box((0.85, 0.02, 0.95), (dx, 2.87, 2.15), "#fff3bf", bevel=0.02, emit=2.2, tags=["nowin"])  # frosted glass, lit
    sphere(0.07, (dx - 0.5, 2.84, 1.35), "#ffd43b", metal=0.9, rough=0.2, tags=["nowin"])
    sign("MANAGER", (dx, 2.86, 2.95), 0.15, "#2b1d45", "#ffd43b", tags=["nowin"], pad=(0.12, 0.07))
    mark("manager", (dx, 2.87, 2.0), 0.8)
    # the win: the door swings open and the office light pours out
    box((1.3, 0.04, 2.85), (dx, 3.0, 1.47), "#fff3bf", bevel=0, emit=3.5, tags=["win"])
    box((0.1, 1.3, 2.85), (dx + 0.68, 2.3, 1.47), "#7950f2", bevel=0.03, tags=["win"], rough=0.4)
    spot_light((dx, 2.9, 2.2), (0.5, -1.0, 0.5), 5000, "#fff0b0", angle=75, blend=0.6, kind="win")
    plant(3.25, 1.4, 0, pot="#ffffff", leaf="#51cf66", s=1.2)
    # --- lights
    area_light((1.5, -3, 5.2), (R(35), 0, R(15)), 520, "#ffffff", size=6)
    area_light((-2.4, -1, 4.4), (R(60), 0, R(-50)), 320, "#ffc9f0", size=3)
    area_light((3.0, -1.5, 3.0), (R(70), 0, R(60)), 180, "#9ad4ff", size=3)
    beacon((0.4, 1.2, 5.2))

    # --- front: the checkout counter
    box((4.9, 1.2, 0.12), (0.3, -1.6, 1.15), "#ffffff", bevel=0.04, front=True, rough=0.25)
    box((4.8, 1.1, 1.1), (0.3, -1.65, 0.55), "#7950f2", bevel=0.04, front=True, rough=0.4)
    box((4.8, 0.04, 0.12), (0.3, -2.22, 0.8), "#ff4fd8", bevel=0.01, front=True, emit=4)        # neon strip
    box((0.95, 0.7, 0.5), (2.35, -1.45, 1.46), "#343a40", bevel=0.06, front=True, rough=0.35)    # register, back to camera
    box((0.85, 0.06, 0.4), (2.35, -1.05, 1.9), "#212529", bevel=0.03, rot=(R(-12), 0, 0), front=True)
    box((0.28, 0.2, 0.3), (2.35, -1.75, 1.82), "#f8f9fa", bevel=0.01, front=True, rot=(R(12), 0, 0))    # receipt curling out
    mark("register", (2.35, -1.75, 1.9), 0.3)
    box((0.32, 0.44, 0.08), (1.0, -1.85, 1.26), "#495057", bevel=0.03, rot=(R(15), 0, 0), front=True)  # card reader
    box((0.2, 0.02, 0.14), (1.0, -1.93, 1.31), "#69db7c", bevel=0.005, rot=(R(15), 0, 0), front=True, emit=4)
    mark("reader", (1.0, -1.93, 1.32), 0.14)
    box((0.7, 0.4, 0.7), (-1.55, -1.6, 1.56), "#fcc419", bevel=0.02, front=True, rough=0.8)     # the shopping bag
    text("GG", (-1.55, -1.81, 1.56), 0.26, "#7950f2", front=True)
    torus(0.16, 0.018, (-1.55, -1.6, 1.94), "#e8590c", rot=(R(90), 0, 0), front=True)
    kit.render("shop", variants=VARIANTS, exposure=0.1, manifest=MANIFEST, **CAM)


# ----------------------------------------------------------------- level 3: the COO's office at dusk
def email():
    shell(wall="#e6d5bd", floor="#4a3226", side="#d6c1a2", trim="#3e2a20", fill=110)
    sky("#ff9a76", "#ff9a76", 0.5)
    fog(0.006, "#ffd2a8")
    # --- right: the big window, sun going down behind the skyline
    wx, wz = 2.0, 2.95
    window(wx, wz, 2.9, 2.5, "#ff9a5c", emit=2.2)
    box((2.9, 0.02, 1.0), (wx, 2.93, wz + 0.75), "#ffc27a", emit=2.6, bevel=0)
    sphere(0.36, (wx + 0.2, 2.91, wz - 0.25), "#fff1c2", emit=12, scale=(1, 0.2, 1))
    for i, (bx, bw, bh) in enumerate([(-1.2, 0.4, 1.0), (-0.75, 0.3, 1.5), (-0.35, 0.45, 0.8), (0.75, 0.35, 1.7), (1.2, 0.42, 1.1)]):
        box((bw, 0.03, bh), (wx + bx, 2.9, wz - 1.25 + bh / 2), "#3b2c4a", bevel=0)
        for k in range(int(bh / 0.25)):
            box((0.06, 0.01, 0.07), (wx + bx - bw / 4 + (k % 2) * bw / 2, 2.88, wz - 1.1 + k * 0.22), "#ffe8a3", emit=7, bevel=0)
    box((0.07, 0.06, 2.5), (wx, 2.88, wz), "#2d2a32", bevel=0)
    spot_light((2.2, 2.6, 3.4), (-0.6, -1.6, 0.6), 2600, "#ffb070", angle=80, blend=0.7, radius=0.3)
    # --- top left: the rule
    box((2.3, 0.05, 0.95), (-2.35, 2.96, 4.3), "#fff8e7", bevel=0.02, rough=0.9)
    text("CONFIDENTIAL FILES", (-2.35, 2.92, 4.5), 0.15, "#c92a2a")
    text("STAY INSIDE", (-2.35, 2.92, 4.15), 0.24, "#c92a2a")
    # --- left: the mail slots. Inside mail is green; one box forwards outside
    box((2.3, 0.12, 1.0), (-2.35, 2.98, 3.2), "#3e2a20", bevel=0.02)
    for i, (lab, col) in enumerate([("LEGAL", "#69db7c"), ("BOARD", "#69db7c"), ("FWD OUT", "#ff6b6b")]):
        x = -3.08 + i * 0.73
        box((0.62, 0.06, 0.42), (x, 2.93, 3.38), "#1d130e", bevel=0.02)
        box((0.5, 0.04, 0.07), (x, 2.9, 3.08), col, bevel=0.01, emit=6)
        text(lab, (x, 2.9, 2.88), 0.095, "#f8e9c8")
    box((0.4, 0.02, 0.26), (-1.62, 2.86, 3.36), "#f8f9fa", bevel=0.005, rot=(R(20), 0, 0))
    mark("forward", (-1.62, 2.9, 3.25), 0.45)
    point_light((-1.62, 2.5, 3.2), 16, "#ff5a5a", radius=0.2)
    # --- left: the board pack on its own table, under a picture light
    tx, ty = -2.45, 1.3
    box((1.7, 1.0, 0.1), (tx, ty, 1.5), "#5a3d2e", bevel=0.03, rough=0.35)
    box((1.3, 0.7, 1.45), (tx, ty, 0.72), "#4a3226", bevel=0.03)
    for i, c in enumerate(["#f1e7d0", "#e6d8b8"]):
        box((1.0, 0.72, 0.05), (tx - 0.05, ty, 1.58 + i * 0.05), c, bevel=0.01, rot=(0, 0, R(6 - i * 9)), tags=["nowin"])
    box((1.15, 0.8, 0.08), (tx, ty - 0.05, 1.82), "#d6303a", bevel=0.015, rot=(R(32), 0, R(-4)), tags=["nowin"], rough=0.45)
    text("BOARD PACK", (tx, ty - 0.21, 1.75), 0.135, "#fff5f5", rot=(R(32), 0, R(-4)), tags=["nowin"])
    text("TOP SECRET", (tx, ty - 0.02, 1.9), 0.1, "#ffd43b", rot=(R(32), 0, R(-4)), tags=["nowin"])
    spot_light((tx, ty - 0.8, 4.2), (tx, ty, 1.6), 1500, "#fff1d0", angle=36, blend=0.5, kind="nowin")
    mark("pack", (tx, ty - 0.1, 1.85), 0.7)
    # the win: the folder is gone and a paper plane is on its way out of the window
    for (px, py, pz, r) in [(-1.0, 1.6, 3.2, 20), (1.4, 2.5, 3.5, 8)]:
        box((0.6, 0.36, 0.02), (px, py, pz), "#ffffff", bevel=0, rot=(R(15), R(r), R(-70)), tags=["win"], emit=0.8)
        box((0.6, 0.02, 0.18), (px, py, pz - 0.09), "#f1f3f5", bevel=0, rot=(R(15), R(r), R(-70)), tags=["win"], emit=0.5)
    # --- shelf and plant
    plant(3.2, 1.5, 0, pot="#3e2a20", leaf="#3c8d5a", s=1.4)
    # --- lights
    area_light((1.5, -3, 5.0), (R(40), 0, R(15)), 300, "#ffd9b0", size=5)
    area_light((-2.5, -2, 3.5), (R(65), 0, R(-55)), 200, "#b18cff", size=3)
    beacon((0.4, 1.2, 5.2))

    # --- front: Mira's desk
    box((4.9, 1.3, 0.12), (0.3, -1.6, 1.05), "#3b2a22", bevel=0.03, front=True, rough=0.25, coat=0.6)
    box((4.8, 0.1, 1.0), (0.3, -2.2, 0.5), "#2a1c15", bevel=0.02, front=True)
    box((4.8, 0.03, 0.04), (0.3, -2.26, 0.92), "#d4a72c", bevel=0, front=True, metal=0.9, rough=0.3)
    # desk lamp
    cyl(0.16, 0.04, (-1.7, -1.5, 1.13), "#d4a72c", front=True, metal=0.9, rough=0.3)
    cyl(0.025, 0.6, (-1.7, -1.5, 1.42), "#d4a72c", front=True, metal=0.9, rough=0.3)
    cyl(0.1, 0.5, (-1.7, -1.55, 1.75), "#2f6b4f", front=True, rot=(R(90), 0, R(90)), rough=0.3)
    point_light((-1.7, -1.6, 1.6), 30, "#ffe0a3", radius=0.2)
    mark("lamp", (-1.7, -1.6, 1.65), 0.3)
    # outbox tray with an envelope
    box((0.75, 0.5, 0.05), (1.9, -1.85, 1.135), "#2a1c15", bevel=0.01, front=True)
    box((0.75, 0.04, 0.14), (1.9, -1.62, 1.2), "#2a1c15", bevel=0.01, front=True)
    box((0.58, 0.38, 0.03), (1.9, -1.87, 1.18), "#f8f9fa", bevel=0.005, rot=(0, 0, R(8)), front=True)
    box((0.14, 0.1, 0.01), (2.08, -1.78, 1.2), "#c92a2a", bevel=0.002, rot=(0, 0, R(8)), front=True)
    mark("outbox", (1.9, -1.87, 1.22), 0.35)
    cyl(0.12, 0.2, (0.95, -2.0, 1.21), "#f1f3f5", front=True, bevel=0.03, rough=0.2)
    cyl(0.1, 0.01, (0.95, -2.0, 1.31), "#5b3420", front=True)
    mark("mug", (0.95, -2.0, 1.36), 0.14)
    kit.render("email", variants=VARIANTS, exposure=0.5, manifest=MANIFEST, **CAM)


# ----------------------------------------------------------------- level 4: Northvale Credit Union, the vault hall
def bank():
    shell(wall="#1f5c4a", floor="#12332b", side="#1a4d3e", trim="#0b241d", fill=90)
    sky("#0e2a22", "#0e2a22", 0.4)
    fog(0.006, "#d7ffe9")
    # checker floor in marble
    for i in range(-4, 5):
        for j in range(-2, 6):
            if (i + j) % 2 == 0:
                box((0.8, 0.8, 0.02), (i * 0.8, j * 0.8, 0.005), "#e9e2cf", bevel=0, rough=0.15)
    # --- top: brass name
    box((4.2, 0.06, 0.8), (0.2, 2.97, 4.4), "#0b241d", bevel=0.05)
    text("NORTHVALE C.U.", (0.2, 2.92, 4.4), 0.4, "#ffd98a", emit=5)
    mark("neon", (0.2, 2.92, 4.4), 1.9)
    # --- right: the vault. A huge round door in the back wall
    vx, vz = 2.7, 2.0
    box((3.0, 0.1, 3.4), (vx, 2.98, vz), "#3d4652", bevel=0.05, metal=0.6, rough=0.4)             # steel surround
    cyl(1.42, 0.12, (vx, 2.93, vz), "#0a0d10", rot=(R(90), 0, 0), bevel=0)                        # the opening
    # closed door
    cyl(1.38, 0.3, (vx, 2.78, vz), "#9aa5b1", rot=(R(90), 0, 0), bevel=0.05, metal=0.9, rough=0.28, tags=["nowin"])
    cyl(1.05, 0.34, (vx, 2.76, vz), "#7b8794", rot=(R(90), 0, 0), bevel=0.03, metal=0.9, rough=0.35, tags=["nowin"])
    for a in range(12):
        an = a * math.tau / 12
        cyl(0.09, 0.4, (vx + math.cos(an) * 1.2, 2.74, vz + math.sin(an) * 1.2), "#ced4da", rot=(R(90), 0, 0), metal=0.9, rough=0.2, tags=["nowin"])
    torus(0.42, 0.05, (vx, 2.5, vz), "#d4a72c", rot=(R(90), 0, 0), metal=0.9, rough=0.2, tags=["nowin"])
    for a in range(3):
        cyl(0.04, 0.84, (vx, 2.5, vz), "#d4a72c", rot=(0, a * math.tau / 6 + R(20), 0), metal=0.9, rough=0.2, tags=["nowin"])
    cyl(0.13, 0.3, (vx, 2.55, vz), "#d4a72c", rot=(R(90), 0, 0), metal=0.9, rough=0.2, tags=["nowin"])
    box((0.42, 0.05, 0.22), (vx - 1.15, 2.9, vz + 1.45), "#0a0d10", bevel=0.03)
    box((0.3, 0.02, 0.1), (vx - 1.15, 2.87, vz + 1.45), "#ff4d4d", bevel=0.01, emit=10, tags=["nowin"])
    box((0.3, 0.02, 0.1), (vx - 1.15, 2.87, vz + 1.45), "#51ff8f", bevel=0.01, emit=12, tags=["win"])
    mark("vault", (vx, 2.6, vz), 1.4)
    # the win: the door has swung aside and the gold inside lights the hall
    cyl(1.38, 0.3, (vx + 1.75, 1.75, vz), "#9aa5b1", rot=(R(90), 0, R(80)), bevel=0.05, metal=0.9, rough=0.28, tags=["win"])
    cyl(1.0, 0.04, (vx, 2.95, vz), "#ffd43b", rot=(R(90), 0, 0), bevel=0, emit=1.2, tags=["win"])
    for r_, n in ((0, 5), (1, 4), (2, 3), (3, 2)):
        for i in range(n):
            box((0.42, 0.2, 0.17), (vx - (n - 1) * 0.23 + i * 0.46, 2.82, vz - 1.0 + r_ * 0.18 + 0.1), "#ffcf3d", bevel=0.03,
                metal=1.0, rough=0.2, emit=0.7, tags=["win"])
    spot_light((vx, 2.8, vz), (0.3, -1.5, 0.8), 9000, "#ffd45c", angle=95, blend=0.7, kind="win")
    # --- left: the payee ledger board and the rule
    box((2.0, 0.08, 1.7), (-2.45, 2.96, 3.0), "#0b241d", bevel=0.04)
    text("VERIFIED PAYEES", (-2.45, 2.9, 3.62), 0.16, "#ffd98a", emit=3)
    for i, (nm, ok) in enumerate([("PARKSIDE", 1), ("CITY POWER", 1), ("77340091", 0)]):
        z = 3.25 - i * 0.36
        text(nm, (-3.25, 2.9, z), 0.15, "#e9e2cf" if ok else "#ff8787", align="LEFT", emit=1.5 if ok else 5)
        sphere(0.07, (-1.7, 2.9, z), "#51ff8f" if ok else "#ff4d4d", emit=10, scale=(1, 0.3, 1))
    text("LIMIT $2,500 / DAY", (-2.45, 2.9, 2.32), 0.125, "#ffd98a", emit=2)
    mark("ledger", (-2.45, 2.9, 2.55), 0.9)
    # brass rope line and a lamp
    kit.rope_post(-3.1, 1.3); kit.rope_post(-1.9, 1.5)
    rope((-3.1, 1.3, 1.0), (-1.9, 1.5, 1.0), sag=0.22)
    # --- lights
    area_light((1.5, -3, 5.0), (R(40), 0, R(15)), 300, "#fff1d0", size=5)
    area_light((-2.5, -2, 3.5), (R(65), 0, R(-55)), 220, "#7ff0c0", size=3)
    spot_light((vx - 0.5, 0.2, 5.0), (vx, 2.7, vz), 2500, "#eaf4ff", angle=50, blend=0.6, kind="nowin")
    point_light((-2.4, 2.2, 3.0), 30, "#ffd98a", radius=0.5)
    beacon((0.2, 1.2, 5.2))

    # --- front: the teller counter with a banker's lamp and a bell
    box((4.9, 1.3, 0.12), (0.3, -1.6, 1.05), "#e9e2cf", bevel=0.03, front=True, rough=0.15)
    box((4.8, 0.1, 1.0), (0.3, -2.2, 0.5), "#17473a", bevel=0.02, front=True)
    box((4.8, 0.03, 0.05), (0.3, -2.26, 0.9), "#d4a72c", bevel=0, front=True, metal=0.9, rough=0.3)
    cyl(0.17, 0.04, (-1.6, -1.6, 1.13), "#d4a72c", front=True, metal=0.9, rough=0.3)
    cyl(0.025, 0.5, (-1.6, -1.6, 1.38), "#d4a72c", front=True, metal=0.9, rough=0.3)
    cyl(0.11, 0.6, (-1.6, -1.65, 1.68), "#1f9d6b", front=True, rot=(R(90), 0, R(90)), rough=0.2, emit=0.8)
    point_light((-1.6, -1.7, 1.5), 30, "#c8ffd9", radius=0.2)
    mark("lamp", (-1.6, -1.7, 1.6), 0.3)
    sphere(0.13, (2.0, -1.9, 1.13), "#d4a72c", front=True, scale=(1, 1, 0.7), metal=0.9, rough=0.2)
    sphere(0.03, (2.0, -1.9, 1.24), "#d4a72c", front=True, metal=0.9, rough=0.2)
    mark("bell", (2.0, -1.9, 1.2), 0.2)
    box((0.6, 0.4, 0.03), (1.05, -1.95, 1.125), "#17473a", bevel=0.01, front=True, rot=(0, 0, R(-8)))
    kit.render("bank", variants=VARIANTS, exposure=0.7, manifest=MANIFEST, **CAM)


# ----------------------------------------------------------------- level 5: the Grand Arcadia, Cleo's desk and Warden's room
def museum():
    shell(wall="#4a3573", floor="#2a1d44", side="#402d66", trim="#150e24", fill=110)
    sky("#120a22", "#120a22", 0.4)
    fog(0.007, "#cdb8ff")
    # --- top: the museum name in gold
    text("GRAND ARCADIA", (0.2, 2.95, 4.62), 0.34, "#ffd98a", emit=5)
    box((4.0, 0.05, 0.05), (0.2, 2.96, 4.32), "#ffd98a", bevel=0, emit=3)
    # --- left: the Gem Vault. The Arcadia Sapphire on its pedestal, behind bars and laser beams
    gx = -2.75
    box((2.2, 0.5, 3.6), (gx, 2.85, 1.8), "#150e24", bevel=0.03)                                 # the alcove
    box((1.9, 0.3, 3.2), (gx, 2.72, 1.75), "#0a0614", bevel=0)
    sign("GEM VAULT", (gx, 2.58, 3.72), 0.17, "#ffd98a", "#150e24", emit=4, pad=(0.14, 0.08))
    cyl(0.3, 1.3, (gx, 2.35, 0.65), "#e9e2cf", rough=0.3)
    cyl(0.38, 0.08, (gx, 2.35, 1.32), "#d4a72c", metal=0.9, rough=0.25)
    bpy_gem = sphere(0.24, (gx, 2.35, 1.72), "#3b8bff", emit=7, scale=(1, 1, 1.25), rough=0.05)
    bpy_gem.data.polygons.foreach_set("use_smooth", [False] * len(bpy_gem.data.polygons))
    point_light((gx, 2.0, 1.9), 60, "#4c9bff", radius=0.3)
    spot_light((gx, 1.6, 4.6), (gx, 2.35, 1.6), 1500, "#bcd8ff", angle=28, blend=0.4)
    mark("gem", (gx, 2.3, 1.72), 0.4)
    for i in range(6):                                                                            # the bars
        cyl(0.035, 3.2, (gx - 0.8 + i * 0.32, 2.1, 1.75), "#8f7a3a", metal=0.9, rough=0.3, tags=["nowin"])
    for z, tilt in ((0.9, 6), (1.5, -5), (2.2, 4), (2.8, -7)):                                    # the laser grid
        cyl(0.014, 2.0, (gx, 1.95, z), "#ff2a4a", rot=(0, R(90 + tilt), 0), emit=40, tags=["nowin"])
    mark("lasers", (gx, 1.95, 1.9), 1.0)
    # the win: bars lifted, lasers off, the status lamp turns green
    for i in range(6):
        cyl(0.035, 0.5, (gx - 0.8 + i * 0.32, 2.1, 3.25), "#8f7a3a", metal=0.9, rough=0.3, tags=["win"])
    sphere(0.09, (gx + 0.95, 2.55, 3.72), "#ff3b4e", emit=14, tags=["nowin"])
    sphere(0.09, (gx + 0.95, 2.55, 3.72), "#51ff8f", emit=16, tags=["win"])
    point_light((gx, 1.6, 2.2), 160, "#7fc0ff", radius=0.5, kind="win")
    # --- right: Warden's security room, seen through the glass
    wx, wz = 2.75, 2.75
    box((2.7, 0.1, 2.3), (wx, 3.0, wz), "#150e24", bevel=0.03)
    box((2.5, 0.06, 2.1), (wx, 2.96, wz), "#081018", bevel=0)
    sign("WARDEN  SECURITY", (wx, 2.9, wz + 1.33), 0.13, "#9fe8ff", "#150e24", emit=5, pad=(0.14, 0.08))
    for i in range(3):
        for j in range(2):
            sx, sz = wx - 0.78 + i * 0.78, wz + 0.42 - j * 0.62
            win_col = "#ff3b4e" if (i, j) != (1, 0) else "#ff3b4e"
            box((0.66, 0.03, 0.48), (sx, 2.9, sz), "#12333f", bevel=0.02, emit=2.4, emit_color="#2fd1c5", tags=["nowin"])
            box((0.66, 0.03, 0.48), (sx, 2.9, sz), "#3a0d14", bevel=0.02, emit=3.0, emit_color=win_col, tags=["win"])
            box((0.3, 0.01, 0.03), (sx - 0.1, 2.88, sz + 0.1 - (i % 2) * 0.2), "#9fe8ff", emit=6, bevel=0, tags=["nowin"])
    # Warden itself: a camera eye on an arm, watching
    cyl(0.05, 0.5, (wx, 2.7, wz - 0.75), "#2b2f38", rot=(0, 0, 0))
    sphere(0.3, (wx, 2.62, wz - 0.42), "#1b1f2a", rough=0.25, coat=1)
    sphere(0.14, (wx, 2.38, wz - 0.42), "#ff3b4e", emit=14, scale=(1, 0.4, 1), tags=["nowin"])
    sphere(0.14, (wx, 2.38, wz - 0.42), "#ffd43b", emit=14, scale=(1, 0.4, 1), tags=["win"])
    point_light((wx, 2.0, wz), 30, "#2fd1c5", radius=0.5, kind="nowin")
    point_light((wx, 2.0, wz), 60, "#ff3b4e", radius=0.5, kind="win")
    mark("warden", (wx, 2.38, wz - 0.42), 0.35)
    mark("screens", (wx, 2.9, wz + 0.1), 1.1)
    # under the window: the staff corridor door
    box((1.2, 0.08, 1.35), (wx + 0.55, 2.97, 0.68), "#4a3570", bevel=0.03)
    sign("STAFF ONLY", (wx + 0.55, 2.91, 1.05), 0.1, "#ffd98a", "#150e24", pad=(0.1, 0.06))
    # a column and the rope line
    kit.rope_post(-3.3, 0.9); kit.rope_post(-1.6, 1.1)
    rope((-3.3, 0.9, 1.0), (-1.6, 1.1, 1.0), sag=0.25)
    # --- lights
    area_light((1.5, -3, 5.0), (R(40), 0, R(15)), 260, "#ffe2b8", size=5)
    area_light((-2.5, -2, 3.5), (R(65), 0, R(-55)), 240, "#8f6bff", size=3)
    beacon((0.2, 1.2, 5.2))

    # --- front: the information desk
    box((4.9, 1.3, 0.12), (0.3, -1.6, 1.05), "#2a1d44", bevel=0.03, front=True, rough=0.2, coat=0.5)
    box((4.8, 0.1, 1.0), (0.3, -2.2, 0.5), "#1c1230", bevel=0.02, front=True)
    box((4.8, 0.03, 0.05), (0.3, -2.26, 0.9), "#d4a72c", bevel=0, front=True, metal=0.9, rough=0.3)
    # the intercom to Warden
    box((0.5, 0.4, 0.22), (1.9, -1.8, 1.2), "#2b2f38", bevel=0.05, front=True)
    cyl(0.02, 0.4, (2.05, -1.7, 1.5), "#2b2f38", front=True)
    sphere(0.045, (1.78, -2.0, 1.27), "#2fd1c5", emit=14, front=True)
    mark("intercom", (1.78, -2.0, 1.28), 0.14)
    # museum maps and a little model of the gem
    for i, c in enumerate(["#ffd98a", "#ff8fab", "#9fe8ff"]):
        box((0.3, 0.02, 0.44), (-1.9 + i * 0.36, -1.85, 1.35), c, bevel=0.005, front=True, rot=(R(-12), 0, 0), rough=0.6)
    box((0.6, 0.35, 0.06), (-1.55, -1.75, 1.14), "#1c1230", bevel=0.01, front=True)
    sphere(0.13, (0.95, -2.0, 1.13), "#d4a72c", front=True, scale=(1, 1, 0.7), metal=0.9, rough=0.2)
    kit.render("museum", variants=VARIANTS, exposure=1.15, manifest=MANIFEST, **CAM)


SCENES = {"helpdesk": helpdesk, "shop": shop, "email": email, "bank": bank, "museum": museum}
