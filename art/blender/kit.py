"""Shared building blocks for the Break the Bot scenes (Blender 5.x, EEVEE).

A scene is built from rounded primitives, lit like a little film set, and rendered
in several *variants* from one camera:

    back    the room behind the character (opaque)
    front   whatever sits in front of the character (transparent)
    alarm   the back layer relit by the alarm lights (suspicion is high)
    win     the back layer after the bot broke its rule (the vault is open...)

Objects and lights carry tags that say which variants they belong to. Named
hotspots (a phone, a mug, a door) are projected through the camera and written to
the manifest, so the web page can put steam, glows and pulses in the right place.
"""
from __future__ import annotations

import json
import math
import os

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BUILD = os.path.join(ROOT, "art", "build")          # PNGs land here; post.py turns them into WebP
R = math.radians

_mats: dict = {}
_tags: dict = {}       # object -> set of tags
_lights: list = []     # (light object, tag, base energy)
_hot: dict = {}        # name -> (Vector, radius in world units)
_font = None
PREVIEW = False


def reset():
    global _font
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear(); _tags.clear(); _lights.clear(); _hot.clear()
    _font = None
    for path in ("/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(path):
            try:
                _font = bpy.data.fonts.load(path)
                break
            except RuntimeError:
                pass


def lin(hexstr: str) -> tuple:
    h = hexstr.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


def mat(color: str, rough: float = 0.55, emit: float = 0.0, metal: float = 0.0, alpha: float = 1.0,
        emit_color: str | None = None, coat: float = 0.0):
    key = (color, rough, emit, metal, alpha, emit_color, coat)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(f"m_{color}_{len(_mats)}")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if emit:
        b.inputs["Emission Color"].default_value = lin(emit_color or color)
        b.inputs["Emission Strength"].default_value = emit
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = "BLENDED"
    _mats[key] = m
    return m


def tag(o, *tags):
    """Tags: 'front' (front layer), 'win' (only in the win variant), 'nowin' (hidden in it),
    'alarm' (only in the alarm variant)."""
    _tags.setdefault(o, set()).update(t for t in tags if t)
    return o


def _finish(o, color, bevel, tags, smooth=True, **mk):
    o.data.materials.append(color if isinstance(color, bpy.types.Material) else mat(color, **mk))
    if bevel:
        mod = o.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        mod.limit_method = "ANGLE"
    if smooth and hasattr(o.data, "polygons"):
        for p in o.data.polygons:
            p.use_smooth = True
    tag(o, *(tags or ()))
    return o


def _t(front, tags):
    out = list(tags or ())
    if front:
        out.append("front")
    return out


def box(size, loc, color, bevel=0.02, rot=(0, 0, 0), front=False, tags=None, **mk):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return _finish(o, color, bevel, _t(front, tags), **mk)


def cyl(r, h, loc, color, verts=40, rot=(0, 0, 0), bevel=0.01, front=False, tags=None, r2=None, **mk):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, location=loc, rotation=rot, vertices=verts)
    return _finish(bpy.context.object, color, bevel, _t(front, tags), **mk)


def sphere(r, loc, color, front=False, scale=(1, 1, 1), tags=None, rot=(0, 0, 0), **mk):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=40, ring_count=20, rotation=rot)
    o = bpy.context.object
    o.scale = scale
    return _finish(o, color, 0, _t(front, tags), **mk)


def torus(R_, r, loc, color, rot=(0, 0, 0), front=False, tags=None, **mk):
    bpy.ops.mesh.primitive_torus_add(major_radius=R_, minor_radius=r, location=loc, rotation=rot,
                                     major_segments=48, minor_segments=14)
    return _finish(bpy.context.object, color, 0, _t(front, tags), **mk)


def plane(size, loc, color, rot=(0, 0, 0), front=False, tags=None, **mk):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = (size[0], size[1], 1)
    return _finish(o, color, 0, _t(front, tags), **mk)


def text(body, loc, size, color, rot=(R(90), 0, 0), extrude=0.008, emit=0.0, front=False, align="CENTER",
         tags=None, spacing=1.0, **mk):
    bpy.ops.object.text_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.data.body = body
    o.data.size = size
    o.data.extrude = extrude
    o.data.align_x = align
    o.data.align_y = "CENTER"
    o.data.space_character = spacing
    if _font:
        o.data.font = _font
    o.data.materials.append(mat(color, emit=emit, **mk))
    tag(o, *_t(front, tags))
    return o


def sign(body, loc, size, color="#ffffff", plate="#11162a", emit=0.0, rot=(R(90), 0, 0), pad=(0.16, 0.12),
         width=None, front=False, tags=None, plate_emit=0.0, lines=1):
    """A plate with text on it, facing -y by default. Returns the plate."""
    w = width if width is not None else size * 0.62 * max(len(s) for s in body.split("\n")) + pad[0] * 2
    h = size * 1.25 * lines + pad[1] * 2
    rz = rot[2]
    nx, ny = math.sin(rz), -math.cos(rz)          # facing direction of a plate rotated about z
    p = box((w, 0.05, h), loc, plate, bevel=0.03, rot=(0, 0, rz), front=front, tags=tags, emit=plate_emit)
    text(body, (loc[0] + nx * 0.035, loc[1] + ny * 0.035, loc[2]), size, color, rot=rot, emit=emit, front=front, tags=tags)
    return p


def area_light(loc, rot, power, color="#ffffff", size=3.0, kind="calm", size_y=None):
    bpy.ops.object.light_add(type="AREA", location=loc, rotation=rot)
    li = bpy.context.object
    li.data.energy = power
    li.data.color = lin(color)[:3]
    li.data.size = size
    if size_y:
        li.data.shape = "RECTANGLE"
        li.data.size_y = size_y
    _lights.append((li, kind, power))
    return li


def point_light(loc, power, color="#ffffff", radius=0.1, kind="calm"):
    bpy.ops.object.light_add(type="POINT", location=loc)
    li = bpy.context.object
    li.data.energy = power
    li.data.color = lin(color)[:3]
    li.data.shadow_soft_size = radius
    _lights.append((li, kind, power))
    return li


def spot_light(loc, target, power, color="#ffffff", angle=45, blend=0.5, radius=0.1, kind="calm"):
    bpy.ops.object.light_add(type="SPOT", location=loc)
    li = bpy.context.object
    li.data.energy = power
    li.data.color = lin(color)[:3]
    li.data.spot_size = R(angle)
    li.data.spot_blend = blend
    li.data.shadow_soft_size = radius
    d = Vector(target) - Vector(loc)
    li.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    _lights.append((li, kind, power))
    return li


def sun(rot, power, color="#ffffff", angle=3, kind="calm"):
    bpy.ops.object.light_add(type="SUN", rotation=rot)
    li = bpy.context.object
    li.data.energy = power
    li.data.color = lin(color)[:3]
    li.data.angle = R(angle)
    _lights.append((li, kind, power))
    return li


def mark(name, loc, radius=0.2):
    """A named hotspot the page can animate at (steam, glow, pulse)."""
    _hot[name] = (Vector(loc), radius)


def fog(density=0.02, color="#ffffff", size=(14, 14, 8), loc=(0, 0, 3), anis=0.3):
    """A big box of thin haze so lights get soft shafts and depth fades."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.scale = size
    m = bpy.data.materials.new("fog")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value = density
    vol.inputs["Color"].default_value = lin(color)
    vol.inputs["Anisotropy"].default_value = anis
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    o.data.materials.append(m)
    tag(o, "fog")
    return o


def sky(top, bottom, strength=1.0):
    """World background as a vertical gradient (also lights the scene a little)."""
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    mp = nt.nodes.new("ShaderNodeMapRange")
    mp.inputs["From Min"].default_value = -0.15
    mp.inputs["From Max"].default_value = 0.6
    ramp.color_ramp.elements[0].color = lin(bottom)
    ramp.color_ramp.elements[1].color = lin(top)
    nt.links.new(coord.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], mp.inputs["Value"])
    nt.links.new(mp.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    bpy.context.scene.world = w
    return w


# ----------------------------------------------------------------- common props

def plant(x, y, z=0, pot="#d9825b", leaf="#4f9d69", s=1.0, front=False):
    cyl(0.18 * s, 0.32 * s, (x, y, z + 0.16 * s), pot, bevel=0.02, r2=0.22 * s, front=front)
    for dx, dy, dz, r in [(0, 0, 0.55, 0.26), (0.13, 0.05, 0.45, 0.2), (-0.12, -0.03, 0.47, 0.21), (0.02, -0.1, 0.72, 0.18)]:
        sphere(r * s, (x + dx * s, y + dy * s, z + dz * s), leaf, rough=0.8, front=front)


def monitor(loc, rz=0.0, w=1.2, h=0.75, screen="#0b1020", emit=0.0, front=False, tags=None, back=False, stand=0.42):
    """A monitor on a stand; loc is the foot. rz turns it; back=True shows its back to the camera."""
    x, y, z = loc
    box((0.5, 0.32, 0.04), (x, y, z + 0.02), "#2b2f38", bevel=0.01, front=front, rot=(0, 0, rz))
    box((0.1, 0.1, stand), (x, y, z + stand / 2), "#2b2f38", bevel=0.02, front=front, rot=(0, 0, rz))
    cz = z + stand + h / 2 - 0.08
    box((w, 0.07, h), (x, y, cz), "#15171d", bevel=0.035, rot=(0, 0, rz), front=front, rough=0.3)
    if not back:
        nx, ny = math.sin(rz), -math.cos(rz)
        box((w - 0.1, 0.02, h - 0.1), (x + nx * 0.035, y + ny * 0.035, cz), screen, bevel=0.005, rot=(0, 0, rz),
            front=front, emit=emit, tags=tags, rough=0.2)
    return (x, y, cz)


def chair(loc, rz=0.0, color="#3b4252", front=False):
    """A swivel office chair, seat facing +local y."""
    x, y, z = loc
    c, s = math.cos(rz), math.sin(rz)
    cyl(0.05, 0.42, (x, y, z + 0.25), "#2b2f38", front=front)
    for a in range(5):
        an = a * math.tau / 5
        box((0.5, 0.07, 0.05), (x + math.cos(an) * 0.22, y + math.sin(an) * 0.22, z + 0.05), "#2b2f38", rot=(0, 0, an), front=front)
    box((0.7, 0.66, 0.14), (x, y, z + 0.52), color, bevel=0.06, rot=(0, 0, rz), front=front, rough=0.8)
    box((0.68, 0.14, 0.8), (x + s * 0.32, y - c * 0.32, z + 0.98), color, bevel=0.06, rot=(R(-8), 0, rz), front=front, rough=0.8)


def rope_post(x, y, z=0.0, h=1.0, color="#d4a72c", front=False):
    cyl(0.16, 0.05, (x, y, z + 0.025), color, metal=0.9, rough=0.25, front=front)
    cyl(0.035, h, (x, y, z + h / 2), color, metal=0.9, rough=0.25, front=front)
    sphere(0.07, (x, y, z + h + 0.04), color, metal=0.9, rough=0.25, front=front)


def rope(p0, p1, sag=0.25, color="#c1121f", n=9, front=False, r=0.035):
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        a = Vector(p0).lerp(Vector(p1), t0); b = Vector(p0).lerp(Vector(p1), t1)
        a.z -= sag * 4 * t0 * (1 - t0); b.z -= sag * 4 * t1 * (1 - t1)
        mid = (a + b) / 2
        d = b - a
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=d.length * 1.08, location=mid, vertices=12)
        o = bpy.context.object
        o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        _finish(o, color, 0, _t(front, None), rough=0.9)


# ----------------------------------------------------------------- render

def _visible(o, variant):
    tg = _tags.get(o, set())
    if "fog" in tg:
        return variant != "front"
    if variant == "front":
        return "front" in tg
    if "front" in tg:
        return False
    if "win" in tg and variant != "win":
        return False
    if "nowin" in tg and variant == "win":
        return False
    if "alarm" in tg and variant != "alarm":
        return False
    return True


def render(slug, cam_loc, cam_rot, lens=32, res=(1080, 1200), variants=("back", "front"), exposure=0.0,
           look="AgX - Punchy", dof=None, alarm_dim=0.3, samples=64, manifest=None, ortho=None, transparent=False):
    sc = bpy.context.scene
    bpy.ops.object.camera_add(location=cam_loc, rotation=cam_rot)
    cam = bpy.context.object
    cam.data.lens = lens
    if ortho:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = ortho
    if dof:
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = dof[0]
        cam.data.dof.aperture_fstop = dof[1]
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 30 if PREVIEW else 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.film_transparent = True
    ee = sc.eevee
    ee.taa_render_samples = 16 if PREVIEW else samples
    ee.use_raytracing = True
    ee.use_shadows = True
    ee.use_volumetric_shadows = True
    ee.volumetric_tile_size = "4"
    ee.volumetric_samples = 96
    ee.volumetric_end = 40
    ee.use_fast_gi = True
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = look
    except TypeError:
        pass
    sc.view_settings.exposure = exposure
    os.makedirs(BUILD, exist_ok=True)
    bpy.context.view_layer.update()

    objs = [o for o in sc.objects if o.type in ("MESH", "FONT", "CURVE")]
    world = sc.world
    bg = world.node_tree.nodes["Background"] if world else None
    base_bg = bg.inputs["Strength"].default_value if bg else 1.0
    for variant in variants:
        # Objects the camera can't see still light and shadow the scene; state props (the open
        # vault, the alarm beacon) don't exist at all outside their own variant.
        state = variant if variant in ("win", "alarm") else "back"
        for o in objs:
            o.visible_camera = _visible(o, variant)
            o.hide_render = not _visible_state(_tags.get(o, set()), state)
        sc.render.film_transparent = transparent or variant == "front"
        for li, kind, power in _lights:
            if kind == "calm":
                li.data.energy = power * (alarm_dim if variant == "alarm" else 1.0)
            elif kind == "keep":
                li.data.energy = power
            elif kind == "alarm":
                li.data.energy = power if variant == "alarm" else 0.0
            elif kind == "win":
                li.data.energy = power if variant == "win" else 0.0
            elif kind == "nowin":
                li.data.energy = 0.0 if variant == "win" else power
        if bg:
            bg.inputs["Strength"].default_value = base_bg * (0.45 if variant == "alarm" else 1.0)
        sc.render.filepath = os.path.join(BUILD, f"{slug}_{variant}.png")
        bpy.ops.render.render(write_still=True)

    # hotspots, in fractions of the frame (x right, y down) and radius as a fraction of the width
    spots = {}
    for name, (p, rad) in _hot.items():
        v = world_to_camera_view(sc, cam, p)
        right = Vector((1, 0, 0))
        right.rotate(cam.matrix_world.to_quaternion())
        v2 = world_to_camera_view(sc, cam, p + right * rad)
        spots[name] = [round(v.x, 4), round(1 - v.y, 4), round(abs(v2.x - v.x), 4)]
    if manifest is not None:
        manifest[slug] = {"size": list(res), "spots": spots}
        with open(os.path.join(BUILD, f"{slug}.json"), "w") as f:
            json.dump(manifest[slug], f)
    return spots


def _visible_state(tg, variant):
    if "win" in tg and variant != "win":
        return False
    if "nowin" in tg and variant == "win":
        return False
    if "alarm" in tg and variant != "alarm":
        return False
    return True
