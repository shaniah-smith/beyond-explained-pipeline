"""Runs inside Blender:  blender -b --factory-startup -noaudio -P blender3d/build.py -- jobs.json

Builds the stylized 3D cast and sets in code (no downloaded models) and renders them with Cycles:
  sprites: one character, transparent background, orthographic, + a .json with where the feet and head land
  sets:    one location, no people, perspective camera, sized for the video frame
The pipeline then animates these (camera cuts, lip-sync swaps, bounce) exactly like the 2D cast.
"""
import json
import math
import random
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Euler, Vector

SKIN = {"light": "#F6D7C3", "fair": "#EFC3A4", "tan": "#D9A07A", "medium": "#B97A56", "brown": "#8D5A3B",
        "dark": "#5E3B28"}
HAIR = {"black": "#2A2523", "brown": "#5B3A26", "blonde": "#E2B85C", "red": "#B5482C", "grey": "#B9B4AE",
        "white": "#EDEAE4"}
ARM_POSES = {  # same angles as the 2D cast: (upper, forearm) degrees from straight down, (near arm, far arm)
    "idle": ((12, 6), (-12, -6)), "point": ((92, 88), (-12, -6)), "shrug": ((40, 125), (-40, -125)),
    "think": ((10, -165), (-12, -6)), "wave": ((150, 175), (-12, -6)), "cheer": ((150, 170), (-150, -170)),
    "hips": ((40, -35), (-40, 35)), "hold": ((20, 100), (14, 95)),
}
HEAD_C = Vector((0, 0, 1.85))
HEAD_R = 0.5
TOP_Z = 2.42  # head + hair top, reported to the compositor as the character's height

_mats = {}


# --------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------


def hexcol(h, k=1.0):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    if k != 1.0:
        r, g, b = (min(1.0, c * k) for c in (r, g, b))
    return tuple(c ** 2.2 for c in (r, g, b)) + (1.0,)  # sRGB -> linear


def _set(node, names, value):
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return


def mat(color, rough=0.55, emit=0.0, metal=0.0, key=None, glass=False):
    key = key or (color, rough, emit, metal, glass)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(str(key))
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    c = hexcol(color) if isinstance(color, str) else color
    _set(bsdf, ["Base Color"], c)
    _set(bsdf, ["Roughness"], rough)
    _set(bsdf, ["Metallic"], metal)
    _set(bsdf, ["Specular IOR Level", "Specular"], 0.35)
    _set(bsdf, ["Coat Weight", "Clearcoat"], 0.08)
    if emit:
        _set(bsdf, ["Emission Color", "Emission"], c)
        _set(bsdf, ["Emission Strength"], emit)
    if glass:
        _set(bsdf, ["Transmission Weight", "Transmission"], 0.92)
        _set(bsdf, ["Roughness"], 0.05)
        _set(bsdf, ["Alpha"], 0.35)
        m.blend_method = "BLEND"
    _mats[key] = m
    return m


def outline_mat():
    if "outline" in _mats:
        return _mats["outline"]
    m = bpy.data.materials.new("outline")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.02, 0.018, 0.02, 1)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    # Show the hull only to camera rays. Light/shadow/bounce rays must pass straight through it,
    # otherwise the shell blocks all light and every outlined object renders black.
    lp = nt.nodes.new("ShaderNodeLightPath")
    notcam = nt.nodes.new("ShaderNodeMath")
    notcam.operation = "SUBTRACT"
    notcam.inputs[0].default_value = 1.0
    nt.links.new(lp.outputs["Is Camera Ray"], notcam.inputs[1])
    fac = nt.nodes.new("ShaderNodeMath")
    fac.operation = "MAXIMUM"
    nt.links.new(geo.outputs["Backfacing"], fac.inputs[0])
    nt.links.new(notcam.outputs["Value"], fac.inputs[1])
    nt.links.new(fac.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(em.outputs["Emission"], mix.inputs[1])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    _mats["outline"] = m
    return m


def finish(obj, material, parent=None, smooth=True, outline=0.012):
    obj.data.materials.append(material)
    if smooth and hasattr(obj.data, "polygons"):
        for p in obj.data.polygons:
            p.use_smooth = True
    if outline and obj.type == "MESH":
        obj.data.materials.append(outline_mat())
        mod = obj.modifiers.new("outline", "SOLIDIFY")
        mod.thickness = outline
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_rim = False
        mod.material_offset = len(obj.data.materials) - 1
    if parent:
        obj.parent = parent
    return obj


def sphere(loc, radii, material, parent=None, seg=40, outline=0.012, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.scale = radii if isinstance(radii, (tuple, list)) else (radii,) * 3
    return finish(o, material, parent, outline=outline)


def box(loc, dims, material, parent=None, rot=(0, 0, 0), bevel=0.02, outline=0.01):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.active_object
    o.scale = (dims[0] / 2, dims[1] / 2, dims[2] / 2)
    if bevel:
        bpy.ops.object.transform_apply(scale=True)
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 3
    return finish(o, material, parent, smooth=bool(bevel), outline=outline)


def cyl(loc, r, depth, material, parent=None, rot=(0, 0, 0), verts=32, outline=0.01):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc, rotation=rot)
    return finish(bpy.context.active_object, material, parent, outline=outline)


def cone(loc, r1, r2, depth, material, parent=None, rot=(0, 0, 0), outline=0.01):
    bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    return finish(bpy.context.active_object, material, parent, outline=outline)


def torus(loc, major, minor, material, parent=None, rot=(0, 0, 0), outline=0.0):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor, location=loc, rotation=rot,
                                     major_segments=48, minor_segments=16)
    return finish(bpy.context.active_object, material, parent, outline=outline)


def limb(a, b, r, material, parent=None):
    """Cylinder from point a to point b with round joints."""
    a, b = Vector(a), Vector(b)
    d = b - a
    o = cyl((a + b) / 2, r, d.length, material, parent, outline=0.01)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    sphere(b, r * 1.02, material, parent, seg=24, outline=0.0)
    return o


def curve(points, depth, material, parent=None):
    cu = bpy.data.curves.new("c", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = depth
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(points) - 1)
    for bp, p in zip(sp.bezier_points, points):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    o = bpy.data.objects.new("curve", cu)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    if parent:
        o.parent = parent
    return o


def on_face(x, z, lift=0.0):
    """Point on the front of the head sphere (front = -Y)."""
    dz = z - HEAD_C.z
    y = -math.sqrt(max(0.0, HEAD_R ** 2 - x * x - dz * dz)) - lift
    return Vector((x, y, z))


def empty(name="root"):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    return o


# --------------------------------------------------------------------------------------
# character
# --------------------------------------------------------------------------------------


def build_face(root, look, expr, state, facing):
    skin = SKIN.get(look.get("skin"), SKIN["fair"])
    ink = mat("#2B2523", rough=0.4)
    white = mat("#FFFFFF", rough=0.25)
    blink = state == "blink"
    big = 1.22 if expr == "shocked" else 1.0
    for side in (-1, 1):
        ex, ez = 0.18 * side, 1.93
        p = on_face(ex, ez, -0.035)
        if blink or (expr in ("smug", "happy") and state == "closed_lids"):
            curve([on_face(ex - 0.09, ez + 0.005, 0.005), on_face(ex, ez - 0.035, 0.012),
                   on_face(ex + 0.09, ez + 0.005, 0.005)], 0.018, ink, root)
        else:
            sphere(p, (0.105 * big, 0.06, 0.135 * big), white, root, seg=32, outline=0.008)
            look_x = 0.025  # pupils look toward the facing side (mirrored with the body for facing -1)
            pr = 0.062 if expr != "shocked" else 0.048
            pp = on_face(ex + look_x, ez - 0.01, 0.075)
            sphere(pp, (pr, 0.03, pr * 1.15), ink, root, seg=24, outline=0.0)
            sphere(pp + Vector((0.025, -0.03, 0.035)), 0.017, mat("#FFFFFF", emit=2.0), root, seg=12, outline=0.0)
            if expr in ("smug", "sad", "worried"):  # heavy upper lids
                sphere(on_face(ex, ez + 0.07, 0.02), (0.125, 0.065, 0.075), mat(skin, rough=0.6), root,
                       seg=24, outline=0.006)
        # eyebrows: + = inner end up
        tilt = {"angry": -28, "worried": 22, "sad": 18}.get(expr, 0)
        lift = {"shocked": 0.07, "happy": 0.02}.get(expr, 0)
        if expr == "thinking" and side == 1:
            lift, tilt = 0.06, -10
        if expr == "smug" and side == -1:
            lift = 0.04
        bp = on_face(ex, 2.1 + lift, 0.0)
        b = box(bp, (0.16, 0.04, 0.035), mat(HAIR.get(look.get("hair_color"), HAIR["brown"]), rough=0.7), root,
                bevel=0.012, outline=0.0)
        b.rotation_euler = Euler((0, math.radians(tilt * side), 0))
    # nose, cheeks, ears
    sphere(on_face(0, 1.8, -0.02), 0.06, mat(skin, rough=0.6), root, seg=24, outline=0.006)
    for side in (-1, 1):
        sphere(on_face(0.3 * side, 1.74, -0.03), (0.075, 0.02, 0.05), mat("#FF8A80", rough=0.8), root, seg=16,
               outline=0.0)
        sphere((0.49 * side, 0.02, 1.84), (0.07, 0.05, 0.1), mat(skin), root, seg=20, outline=0.008)
    # mouth
    mz = 1.68
    mouth_ink = mat("#5A1E1E", rough=0.5)
    if state == "open" or expr == "talk":
        sphere(on_face(0, mz - 0.01, -0.01), (0.1, 0.035, 0.07), mouth_ink, root, seg=24, outline=0.006)
        sphere(on_face(0, mz - 0.05, -0.015), (0.06, 0.02, 0.025), mat("#E57373"), root, seg=16, outline=0.0)
    elif expr == "shocked":
        sphere(on_face(0, mz - 0.03, -0.01), (0.07, 0.035, 0.095), mouth_ink, root, seg=24, outline=0.006)
    else:
        bend = {"happy": -0.07, "neutral": -0.02, "smug": -0.04, "sad": 0.06, "worried": 0.035, "angry": 0.04,
                "thinking": 0.0}.get(expr, -0.02)
        w = 0.13 if expr != "thinking" else 0.08
        off = 0.06 if expr == "thinking" else 0.0
        pts = [(-w + off, 0.0), (off, bend), (w + off, 0.0)]
        if expr == "smug":
            pts = [(-0.12, 0.0), (0.0, -0.035), (0.13, 0.035)]
        curve([on_face(x, mz + z, 0.005) for x, z in pts], 0.022, mouth_ink, root)


def build_hair(root, look):
    style = look.get("hair", "short")
    col = HAIR.get(look.get("hair_color"), HAIR["brown"])
    m = mat(col, rough=0.75)
    if style == "bald":
        return
    if style == "curly":
        rng = random.Random(7)
        for i in range(26):
            a = rng.uniform(0, 2 * math.pi)
            e = rng.uniform(0.25, 1.2)
            p = HEAD_C + Vector((math.cos(a) * math.cos(e) * 0.5, math.sin(a) * math.cos(e) * 0.5 + 0.08,
                                 math.sin(e) * 0.5 + 0.05))
            if p.y < -0.3 and p.z < 2.15:
                continue
            sphere(p, 0.15, m, root, seg=16, outline=0.008)
        return
    sphere((0, 0.07, 1.95), (0.535, 0.53, 0.48), m, root)
    if style == "bun":
        sphere((0, 0.2, 2.38), 0.17, m, root)
    elif style == "long":
        sphere((0, 0.22, 1.55), (0.5, 0.25, 0.55), m, root)
    elif style == "ponytail":
        sphere((0, 0.48, 1.75), (0.13, 0.13, 0.32), m, root, rot=(math.radians(-25), 0, 0))
    elif style == "spiky":
        for i, x in enumerate((-0.3, -0.12, 0.08, 0.26)):
            cone((x, 0.05, 2.33 - abs(x) * 0.3), 0.12, 0.0, 0.3, m, root, rot=(0, math.radians(x * 50), 0))


def build_hat(root, look):
    hat = look.get("hat")
    if not hat or hat == "none":
        return
    if hat in ("hardhat", "helmet"):
        m = mat("#FFC928" if hat == "hardhat" else "#B0BEC5", rough=0.35)
        sphere((0, 0.04, 2.08), (0.56, 0.56, 0.4), m, root)
        cyl((0, 0.02, 2.0), 0.62, 0.035, m, root)
    elif hat in ("cap", "flatcap"):
        m = mat("#C62828" if hat == "cap" else "#6D4C41", rough=0.7)
        sphere((0, 0.05, 2.1), (0.54, 0.54, 0.34 if hat == "cap" else 0.26), m, root)
        box((0, -0.5, 2.06), (0.42, 0.3, 0.03), m, root, rot=(math.radians(-8), 0, 0), bevel=0.01)
    elif hat == "chef":
        m = mat("#FFFFFF", rough=0.8)
        cyl((0, 0.03, 2.25), 0.4, 0.35, m, root)
        sphere((0, 0.03, 2.5), (0.45, 0.45, 0.25), m, root)


def build_outfit(root, look, top, bottom):
    outfit = look.get("outfit", "shirt")
    white = mat("#F5F5F5", rough=0.6)
    if outfit in ("shirt", "scrubs", "uniform", "vest"):
        sphere((0, -0.24, 1.36), (0.2, 0.06, 0.05), white if outfit != "scrubs" else mat(top, rough=0.7), root,
               seg=24, outline=0.006)
    if outfit == "suit":
        sphere((0, -0.3, 1.16), (0.12, 0.04, 0.2), white, root, seg=24, outline=0.006)
        box((0, -0.345, 1.06), (0.06, 0.03, 0.22), mat("#C62828", rough=0.5), root, bevel=0.01, outline=0.005)
    elif outfit == "labcoat":
        sphere((0, -0.31, 1.0), (0.09, 0.04, 0.28), mat(look.get("top", "#4C7BD9")), root, seg=24, outline=0.006)
        cone((0, 0, 0.5), 0.46, 0.4, 0.45, white, root)
    elif outfit == "apron":
        sphere((0, -0.32, 0.78), (0.28, 0.04, 0.42), white, root, seg=24, outline=0.006)
    elif outfit == "vest":
        for z in (1.12, 0.98, 0.84):
            sphere((0, -0.335, z), 0.022, mat("#212121"), root, seg=12, outline=0.0)
    elif outfit == "hoodie":
        torus((0, 0.12, 1.38), 0.3, 0.09, top, root, rot=(math.radians(70), 0, 0), outline=0.008)
        for x in (-0.07, 0.07):
            cyl((x, -0.33, 1.15), 0.012, 0.2, white, root, outline=0.0)
    elif outfit == "uniform":
        cyl((-0.17, -0.32, 1.12), 0.045, 0.02, mat("#FFC107", metal=0.8, rough=0.3), root,
            rot=(math.radians(90), 0, 0), outline=0.004)
        torus((0, 0, 0.72), 0.4, 0.035, mat("#212121"), root, outline=0.0)
    elif outfit == "astronaut":
        box((0, -0.33, 1.0), (0.26, 0.05, 0.18), mat("#90A4AE"), root, bevel=0.015, outline=0.006)
        for i, c in enumerate(("#E53935", "#43A047", "#1E88E5")):
            sphere((-0.07 + i * 0.07, -0.36, 1.0), 0.022, mat(c, emit=1.5), root, seg=12, outline=0.0)
        box((0, 0.36, 1.0), (0.5, 0.2, 0.55), white, root, bevel=0.04)
        sphere(HEAD_C + Vector((0, 0, 0.05)), 0.66, mat("#BBDEFB", glass=True, key="visor"), root, outline=0.0)


def build_prop(root, prop, hand):
    if not prop or prop == "none":
        return
    p = Vector(hand) + Vector((0.0, -0.12, 0.0))
    if prop == "phone":
        box(p + Vector((0, 0, 0.1)), (0.13, 0.03, 0.24), mat("#212121"), root, bevel=0.02)
        box(p + Vector((0, -0.017, 0.1)), (0.11, 0.005, 0.2), mat("#4FC3F7", emit=1.2), root, bevel=0, outline=0)
    elif prop == "money":
        for i in range(3):
            box(p + Vector((0, 0, 0.04 + i * 0.035)), (0.3, 0.14, 0.03), mat("#43A047", rough=0.7), root, bevel=0.005)
        box(p + Vector((0, 0, 0.09)), (0.06, 0.145, 0.11), mat("#FFF59D"), root, bevel=0.002, outline=0.0)
    elif prop == "paper":
        box(p + Vector((0, 0, 0.14)), (0.24, 0.01, 0.32), mat("#FAFAFA", rough=0.9), root, bevel=0.002)
        for k in range(4):
            box(p + Vector((0, -0.007, 0.22 - k * 0.05)), (0.17, 0.002, 0.015), mat("#90A4AE"), root, bevel=0,
                outline=0)
    elif prop == "coffee":
        cone(p + Vector((0, 0, 0.1)), 0.06, 0.08, 0.2, mat("#FFFFFF"), root)
        cyl(p + Vector((0, 0, 0.1)), 0.082, 0.07, mat("#8D6E63"), root)
        cyl(p + Vector((0, 0, 0.215)), 0.085, 0.03, mat("#5D4037"), root)
    elif prop == "briefcase":
        box(p + Vector((0, 0, -0.18)), (0.4, 0.12, 0.3), mat("#6D4C41", rough=0.5), root, bevel=0.03)
        torus(p + Vector((0, 0, -0.01)), 0.07, 0.015, mat("#3E2723"), root, rot=(math.radians(90), 0, 0))
    elif prop == "magnifier":
        cyl(p + Vector((0, 0, 0.0)), 0.025, 0.2, mat("#5D4037"), root)
        torus(p + Vector((0, 0, 0.2)), 0.11, 0.022, mat("#B0BEC5", metal=0.9, rough=0.2), root,
              rot=(math.radians(90), 0, 0), outline=0.006)
        cyl(p + Vector((0, 0, 0.2)), 0.1, 0.01, mat("#B3E5FC", glass=True, key="lens"), root,
            rot=(math.radians(90), 0, 0), outline=0)
    elif prop == "food":
        for i, (c, h) in enumerate((("#E0A040", 0.06), ("#6D4C41", 0.05), ("#7CB342", 0.02), ("#E0A040", 0.07))):
            cyl(p + Vector((0, 0, 0.04 + i * 0.055)), 0.13 - (0.01 if i == 2 else 0), h, mat(c, rough=0.7), root)
    elif prop == "wrench":
        box(p + Vector((0, 0, 0.12)), (0.05, 0.03, 0.34), mat("#9E9E9E", metal=0.8, rough=0.3), root, bevel=0.01)
        torus(p + Vector((0, 0, 0.3)), 0.06, 0.025, mat("#9E9E9E", metal=0.8, rough=0.3), root,
              rot=(math.radians(90), 0, 0), outline=0.006)
    elif prop == "box":
        box(p + Vector((0, -0.05, 0.12)), (0.36, 0.3, 0.3), mat("#C69C6D", rough=0.85), root, bevel=0.01)
        box(p + Vector((0, -0.201, 0.12)), (0.06, 0.003, 0.3), mat("#A1887F"), root, bevel=0, outline=0)
    elif prop == "trophy":
        gold = mat("#FFC107", metal=0.9, rough=0.25)
        cone(p + Vector((0, 0, 0.22)), 0.06, 0.15, 0.2, gold, root)
        cyl(p + Vector((0, 0, 0.08)), 0.025, 0.1, gold, root)
        box(p + Vector((0, 0, 0.02)), (0.16, 0.12, 0.05), mat("#5D4037"), root, bevel=0.01)
    elif prop == "laptop":
        box(p + Vector((0, -0.08, 0.0)), (0.42, 0.28, 0.025), mat("#B0BEC5", metal=0.6, rough=0.35), root, bevel=0.01)
        box(p + Vector((0, 0.06, 0.14)), (0.42, 0.02, 0.28), mat("#B0BEC5", metal=0.6, rough=0.35), root,
            rot=(math.radians(-15), 0, 0), bevel=0.01)
        box(p + Vector((0, 0.045, 0.14)), (0.38, 0.004, 0.24), mat("#4FC3F7", emit=1.0), root,
            rot=(math.radians(-15), 0, 0), bevel=0, outline=0)


def build_character(look, expr, arms, prop, state, facing):
    root = empty("character")
    skin = mat(SKIN.get(look.get("skin"), SKIN["fair"]), rough=0.6)
    outfit = look.get("outfit", "shirt")
    top_hex = "#F5F5F5" if outfit in ("labcoat", "astronaut") else look.get("top", "#4C7BD9")
    bottom_hex = "#F5F5F5" if outfit == "astronaut" else look.get("bottom", "#36404F")
    top, bottom = mat(top_hex, rough=0.7), mat(bottom_hex, rough=0.7)
    # legs + shoes
    for side in (-1, 1):
        cyl((0.16 * side, 0, 0.22), 0.11, 0.36, bottom, root)
        sphere((0.16 * side, -0.06, 0.06), (0.13, 0.19, 0.08), mat("#3E2723" if outfit != "astronaut" else "#ECEFF1",
                                                                  rough=0.5), root, seg=24)
    # bean body: bottom colour below the waist, top colour above
    body = sphere((0, 0, 0.86), (0.43, 0.35, 0.57), top, root, seg=48)
    body.data.materials.clear()
    body.data.materials.append(top)
    body.data.materials.append(bottom)
    body.data.materials.append(outline_mat())
    for poly in body.data.polygons:
        poly.material_index = 1 if (body.matrix_world @ poly.center).z < 0.62 else 0
    body.modifiers["outline"].material_offset = 2
    # neck + head
    cyl((0, 0, 1.38), 0.13, 0.15, skin, root)
    sphere(HEAD_C, HEAD_R, skin, root, seg=56)
    build_face(root, look, expr, state, facing)
    build_hair(root, look)
    build_hat(root, look)
    if look.get("glasses"):
        frame = mat("#212121", rough=0.3)
        for side in (-1, 1):
            torus(on_face(0.18 * side, 1.93, 0.07), 0.12, 0.017, frame, root, rot=(math.radians(90), 0, 0))
        limb(on_face(-0.06, 1.95, 0.07), on_face(0.06, 1.95, 0.07), 0.012, frame, root)
    if look.get("beard"):
        sphere((0, -0.3, 1.52), (0.43, 0.26, 0.22), mat(HAIR.get(look.get("hair_color"), HAIR["brown"]), rough=0.8),
               root)
    build_outfit(root, look, top, bottom)
    # arms (near arm on +X, toward the facing side; mirrored below for facing -1)
    near, far = ARM_POSES.get(arms, ARM_POSES["idle"])
    hand_near = None
    sleeve = top
    for side, (a1, a2) in ((1, near), (-1, far)):
        s = Vector((0.4 * side, 0, 1.2))
        r1, r2 = math.radians(a1), math.radians(a2)
        e = s + Vector((math.sin(r1) * 0.42, -0.04, -math.cos(r1) * 0.42))
        h = e + Vector((math.sin(r2) * 0.38, -0.04, -math.cos(r2) * 0.38))
        limb(s, e, 0.085, sleeve, root)
        limb(e, h, 0.075, sleeve, root)
        sphere(h, 0.1, skin, root, seg=24)
        if side == 1:
            hand_near = h
    build_prop(root, prop, hand_near)
    # facing: mirror for -1, then turn the body a little toward the facing side
    root.scale = (facing, 1, 1)
    root.rotation_euler = Euler((0, 0, math.radians(-16 * facing)))
    return root


# --------------------------------------------------------------------------------------
# render setup
# --------------------------------------------------------------------------------------


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()


def cycles(w, h, samples, transparent):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.max_bounces = 6
    sc.cycles.transparent_max_bounces = 12
    has_oidn = getattr(bpy.app.build_options, "openimagedenoise", False)
    sc.cycles.use_denoising = bool(has_oidn)
    if has_oidn:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    else:  # no denoiser in this build: more samples instead
        sc.cycles.samples = samples * 3
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = transparent
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
    try:
        sc.view_settings.view_transform = "Standard"
        sc.view_settings.look = "None"
    except Exception:  # noqa: BLE001
        pass
    sc.view_settings.exposure = 0.0


def world(color, strength):
    w = bpy.data.worlds.new("world")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = hexcol(color) if isinstance(color, str) else color
    bg.inputs["Strength"].default_value = strength
    bpy.context.scene.world = w


def sun(rot_deg, strength, color=(1, 1, 1), angle=8):
    d = bpy.data.lights.new("sun", "SUN")
    d.energy = strength
    d.color = color
    d.angle = math.radians(angle)
    o = bpy.data.objects.new("sun", d)
    o.rotation_euler = Euler(tuple(math.radians(a) for a in rot_deg))
    bpy.context.collection.objects.link(o)
    return o


def area(loc, rot_deg, size, energy, color=(1, 1, 1)):
    d = bpy.data.lights.new("area", "AREA")
    d.energy = energy
    d.size = size
    d.color = color
    o = bpy.data.objects.new("area", d)
    o.location = loc
    o.rotation_euler = Euler(tuple(math.radians(a) for a in rot_deg))
    bpy.context.collection.objects.link(o)
    return o


def camera(loc, rot_deg, ortho=None, lens=30):
    c = bpy.data.cameras.new("cam")
    if ortho:
        c.type = "ORTHO"
        c.ortho_scale = ortho
    else:
        c.lens = lens
        c.sensor_fit = "AUTO"
    c.clip_end = 400
    o = bpy.data.objects.new("cam", c)
    o.location = loc
    o.rotation_euler = Euler(tuple(math.radians(a) for a in rot_deg))
    bpy.context.collection.objects.link(o)
    bpy.context.scene.camera = o
    return o


def render_sprite(job):
    reset()
    size = job.get("size", 1024)
    cycles(size, size, job.get("samples", 24), True)
    world("#DDE6F0", 0.55)
    sun((50, 0, -35), 2.6, (1.0, 0.97, 0.92))       # warm key, upper left front
    sun((70, 0, 60), 1.0, (0.85, 0.9, 1.0))          # cool fill
    sun((-35, 0, 170), 1.6, (1.0, 1.0, 1.0))         # rim from behind
    build_character(job["look"], job["expr"], job["arms"], job.get("prop"), job["state"], job.get("facing", 1))
    cam = camera((0, -12, 1.5 + 12 * math.tan(math.radians(5))), (85, 0, 0), ortho=3.4)
    bpy.context.view_layer.update()
    sc = bpy.context.scene
    sc.render.filepath = job["out"]
    bpy.ops.render.render(write_still=True)

    def px(p):
        v = world_to_camera_view(sc, cam, Vector(p))
        return [v.x * size, (1 - v.y) * size]

    with open(job["out"] + ".json", "w") as fh:
        json.dump({"size": size, "feet": px((0, 0, 0)), "top": px((0, 0, TOP_Z))}, fh)


# --------------------------------------------------------------------------------------
# sets
# --------------------------------------------------------------------------------------

INDOOR = {"office", "home", "kitchen", "lab", "store", "hospital", "classroom", "factory", "courtroom", "castle"}
PALETTE = {  # floor, wall, accent
    "office": ("#8D99AE", "#E8EEF4", "#2B6CB0"), "home": ("#B07D56", "#F4E3C8", "#C0504D"),
    "kitchen": ("#E9E4DA", "#BFE3D9", "#E07A5F"), "lab": ("#CFD8DC", "#E3F2FD", "#26A69A"),
    "store": ("#D7CCC8", "#FFF3E0", "#EF6C00"), "hospital": ("#CFD8DC", "#E0F2F1", "#26A69A"),
    "classroom": ("#B08968", "#FFF8E1", "#2E7D32"), "factory": ("#78909C", "#B0BEC5", "#F9A825"),
    "courtroom": ("#6D4C41", "#EFEBE9", "#4E342E"), "castle": ("#8D8D8D", "#A1A1A1", "#8E24AA"),
}
OUT = {  # ground, sky
    "outdoors_grass": ("#7CB342", "#8FD3FF"), "desert": ("#E6C38A", "#FFD8A8"), "city_street": ("#8A8F98", "#A7D8FF"),
    "snow": ("#F5F9FC", "#C9E4F5"), "beach": ("#F2D7A0", "#7FD6FF"), "forest": ("#558B2F", "#A5D6A7"),
    "space": ("#9E9E9E", "#05060F"), "night_city": ("#3A3F4B", "#141A33"),
}


def tree(x, y, s, rng, pine=False):
    trunk = mat("#6D4C41", rough=0.8)
    cyl((x, y, 0.6 * s), 0.12 * s, 1.2 * s, trunk)
    if pine:
        for k in range(3):
            cone((x, y, (1.3 + k * 0.55) * s), (0.9 - k * 0.22) * s, 0.0, 0.9 * s, mat("#2E7D32", rough=0.8))
    else:
        g = mat(rng.choice(["#43A047", "#66BB6A", "#388E3C"]), rough=0.8)
        for dx, dz, r in ((0, 1.6, 0.75), (-0.45, 1.3, 0.55), (0.45, 1.35, 0.55)):
            sphere((x + dx * s, y, dz * s), r * s, g, seg=24)


def building(x, y, w, d, h, color, lit, rng):
    box((x, y, h / 2), (w, d, h), mat(color, rough=0.8), bevel=0.05, outline=0.03)
    win = mat("#FFE082" if lit else "#90CAF9", emit=2.5 if lit else 0.3)
    rows, cols = int(h / 1.1), max(1, int(w / 1.0))
    for r in range(rows):
        for c in range(cols):
            if lit and rng.random() < 0.35:
                continue
            box((x - w / 2 + (c + 0.5) * w / cols, y - d / 2 - 0.01, 0.8 + r * 1.1), (0.45, 0.02, 0.6), win, bevel=0,
                outline=0)


def furniture(setting, rng, accent):
    wood = mat("#A47148", rough=0.7)
    metal = mat("#B0BEC5", metal=0.6, rough=0.35)
    acc = mat(accent, rough=0.6)
    if setting == "office":
        for x in (-3.2, 3.2):
            box((x, 2.2, 0.75), (2.2, 1.0, 0.08), mat("#ECEFF1"), bevel=0.02)
            for lx in (-0.95, 0.95):
                box((x + lx, 2.2, 0.37), (0.08, 0.9, 0.74), metal, bevel=0.01)
            box((x, 2.4, 1.15), (0.9, 0.06, 0.55), mat("#263238"), bevel=0.02)
            box((x, 2.37, 1.15), (0.82, 0.01, 0.47), mat("#4FC3F7", emit=1.2), bevel=0, outline=0)
        cyl((5.0, 3.2, 0.35), 0.3, 0.7, acc)
        sphere((5.0, 3.2, 1.1), 0.55, mat("#43A047"), seg=24)
        box((0, 3.95, 2.6), (3.6, 0.05, 1.8), mat("#B3E5FC", emit=0.6), bevel=0.02)
    elif setting == "store":
        for x in (-4.0, -1.4, 1.4, 4.0):
            box((x, 3.3, 1.3), (2.2, 0.8, 2.6), mat("#ECEFF1"), bevel=0.02)
            for shelf in range(3):
                for k in range(6):
                    c = mat(rng.choice(["#EF5350", "#FFCA28", "#42A5F5", "#66BB6A", "#AB47BC", "#FF7043"]), rough=0.5)
                    box((x - 0.85 + k * 0.34, 2.85, 0.5 + shelf * 0.8), (0.28, 0.3, 0.45), c, bevel=0.015,
                        outline=0.008)
    elif setting == "kitchen":
        box((0, 3.4, 0.5), (9, 1.0, 1.0), mat("#FFFFFF"), bevel=0.03)
        box((0, 3.4, 1.03), (9.1, 1.1, 0.08), mat("#8D6E63"), bevel=0.02)
        box((-4.0, 3.3, 1.2), (1.4, 1.1, 2.4), metal, bevel=0.05)
        for x in (-1.5, 0.0, 1.5):
            box((x, 3.95, 2.3), (1.3, 0.5, 0.8), acc, bevel=0.03)
    elif setting == "lab":
        box((0, 3.0, 0.5), (8, 1.2, 1.0), mat("#ECEFF1"), bevel=0.03)
        for k in range(7):
            c = rng.choice(["#4DD0E1", "#BA68C8", "#81C784", "#FFB74D"])
            cyl((-3 + k, 3.0, 1.25), 0.15, 0.5, mat(c, glass=True, key="flask" + c))
    elif setting == "hospital":
        box((-3, 2.8, 0.55), (2.6, 1.2, 0.3), mat("#FFFFFF"), bevel=0.05)
        box((-3, 2.8, 0.3), (2.4, 1.0, 0.5), metal, bevel=0.03)
        box((3.5, 3.6, 1.6), (2.4, 0.05, 3.0), mat("#80CBC4"), bevel=0.02)
    elif setting == "classroom":
        box((0, 3.95, 2.0), (6, 0.08, 2.0), mat("#2E7D32"), bevel=0.03)
        for x in (-3, -1, 1, 3):
            box((x, 1.8, 0.7), (1.2, 0.8, 0.07), wood, bevel=0.02)
            box((x, 1.8, 0.35), (0.1, 0.6, 0.7), metal, bevel=0.01)
    elif setting == "factory":
        for x in (-4, 0, 4):
            box((x, 3.0, 1.3), (2.2, 1.6, 2.6), mat("#546E7A"), bevel=0.05)
            cyl((x + 0.6, 3.0, 3.2), 0.25, 1.4, mat("#F9A825"))
        for k in range(5):
            box((-4 + k * 2, 1.5, 0.35), (0.7, 0.7, 0.7), mat("#C69C6D", rough=0.85), bevel=0.02)
    elif setting == "courtroom":
        box((0, 3.2, 0.8), (5, 1.0, 1.6), wood, bevel=0.04)
        box((0, 3.6, 1.9), (1.6, 0.3, 1.6), mat("#4E342E"), bevel=0.04)
        for x in (-4.5, 4.5):
            cyl((x, 3.6, 1.6), 0.03, 3.2, metal)
            box((x + 0.35, 3.6, 2.7), (0.7, 0.02, 0.9), acc, bevel=0)
    elif setting == "castle":
        for x in (-4, 0, 4):
            box((x, 3.9, 2.5), (1.2, 0.05, 2.0), acc, bevel=0)
        for x in (-5.5, 5.5):
            cyl((x, 3.3, 2.0), 0.5, 4.0, mat("#9E9E9E"))
    elif setting == "home":
        box((-2.5, 3.2, 0.45), (3.2, 1.0, 0.6), acc, bevel=0.15)
        box((-2.5, 3.65, 0.95), (3.2, 0.3, 0.9), acc, bevel=0.15)
        cyl((2.8, 3.3, 0.9), 0.04, 1.8, metal)
        cone((2.8, 3.3, 1.9), 0.25, 0.4, 0.4, mat("#FFF59D", emit=2.0))
        box((0.6, 3.95, 2.3), (1.3, 0.05, 0.9), mat("#90CAF9"), bevel=0.03)


def render_set(job):
    reset()
    setting = job.get("setting", "office")
    rng = random.Random(job.get("seed", setting))
    w, h = job["w"], job["h"]
    cycles(w, h, job.get("samples", 32), False)
    vertical = h > w
    if setting in INDOOR:
        floor, wall, accent = PALETTE[setting]
        world("#FFFFFF", 0.35)
        box((0, 0, -0.05), (40, 40, 0.1), mat(floor, rough=0.6), bevel=0, outline=0)
        box((0, 4.05, 3), (40, 0.1, 6), mat(wall, rough=0.9), bevel=0, outline=0)
        box((0, 3.98, 0.12), (40, 0.04, 0.24), mat(accent), bevel=0, outline=0)  # skirting
        for x in (-7.5, 7.5):
            box((x, 0, 3), (0.1, 12, 6), mat(wall, rough=0.9), bevel=0, outline=0)
        area((0, 0, 5.5), (0, 0, 0), 8, 500, (1.0, 0.97, 0.9))
        sun((55, 0, -30), 1.1, (1.0, 0.95, 0.88))
        furniture(setting, rng, accent)
    else:
        ground, sky = OUT.get(setting, OUT["outdoors_grass"])
        world(sky, 1.0 if setting not in ("space", "night_city") else 0.25)
        box((0, 30, -0.05), (200, 100, 0.1), mat(ground, rough=0.85), bevel=0, outline=0)
        if setting in ("space", "night_city"):
            sun((60, 0, -40), 1.2, (0.7, 0.8, 1.0))
            area((0, -3, 6), (20, 0, 0), 10, 600, (0.8, 0.85, 1.0))
        else:
            sun((50, 0, -35), 3.0, (1.0, 0.96, 0.88), angle=3)
        if setting in ("outdoors_grass", "forest"):
            n = 6 if setting == "outdoors_grass" else 14
            for _ in range(n):
                x = rng.uniform(-12, 12)
                if abs(x) < 3:
                    continue
                tree(x, rng.uniform(4, 14), rng.uniform(0.9, 1.5), rng)
            for _ in range(8):
                sphere((rng.uniform(-10, 10), rng.uniform(3, 8), 0.2), (0.6, 0.5, 0.45), mat("#689F38"), seg=20)
        elif setting == "snow":
            for _ in range(10):
                x = rng.uniform(-12, 12)
                if abs(x) > 2.5:
                    tree(x, rng.uniform(4, 14), rng.uniform(0.9, 1.4), rng, pine=True)
        elif setting == "desert":
            for _ in range(5):
                sphere((rng.uniform(-20, 20), rng.uniform(15, 30), -1), (6, 4, 2.5), mat("#E0B26E"), seg=24, outline=0)
            for _ in range(4):
                x = rng.uniform(-9, 9)
                if abs(x) > 2.5:
                    cg = mat("#558B2F")
                    cyl((x, rng.uniform(4, 9), 1.0), 0.25, 2.0, cg)
                    cyl((x + 0.45, 6, 1.2), 0.15, 0.8, cg)
        elif setting == "beach":
            box((0, 40, -0.02), (200, 60, 0.1), mat("#29B6F6", rough=0.1), bevel=0, outline=0)
            cyl((3.5, 4, 1.2), 0.05, 2.4, mat("#FAFAFA"))
            cone((3.5, 4, 2.4), 1.4, 0.0, 0.6, mat("#EF5350"))
        elif setting in ("city_street", "night_city"):
            lit = setting == "night_city"
            box((0, 3, 0.0), (200, 4, 0.04), mat("#455A64" if not lit else "#263238", rough=0.7), bevel=0, outline=0)
            x = -16
            while x < 16:
                bw = rng.uniform(2.5, 4)
                building(x + bw / 2, rng.uniform(8, 11), bw, 3, rng.uniform(4, 12),
                         rng.choice(["#90A4AE", "#B0BEC5", "#A1887F", "#8D6E63", "#78909C"]) if not lit
                         else rng.choice(["#37474F", "#263238", "#3E2723"]), lit, rng)
                x += bw + 0.3
        elif setting == "space":
            for _ in range(160):
                sphere((rng.uniform(-60, 60), rng.uniform(40, 60), rng.uniform(-5, 40)), rng.uniform(0.04, 0.12),
                       mat("#FFFFFF", emit=6.0), seg=8, outline=0)
            sphere((12, 45, 18), 7, mat("#5C6BC0", rough=0.6), seg=48, outline=0)
            for _ in range(10):
                sphere((rng.uniform(-10, 10), rng.uniform(2, 10), -0.1), (0.8, 0.8, 0.12), mat("#757575"), seg=20,
                       outline=0)
    lens = 24 if vertical else 30
    camera((0, -8.5, 1.9), (84, 0, 0), lens=lens)
    bpy.context.scene.render.filepath = job["out"]
    bpy.ops.render.render(write_still=True)


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    jobs = json.load(open(args[0]))
    for job in jobs.get("sets", []):
        try:
            render_set(job)
        except Exception as exc:  # noqa: BLE001 - the pipeline falls back to the 2D backdrop
            print("SET FAILED", job.get("out"), exc, flush=True)
    for job in jobs.get("sprites", []):
        try:
            render_sprite(job)
        except Exception as exc:  # noqa: BLE001 - the pipeline falls back to the 2D cast
            print("SPRITE FAILED", job.get("out"), exc, flush=True)


main()
