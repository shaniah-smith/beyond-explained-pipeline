"""The channel's cartoon cast, drawn as clean vectors with Skia (free, offline, identical in every video).

Characters are described by a small dict (skin, hair, outfit, colours) so Gemini can "cast" a story once and every
frame of every video draws that person the same way. Poses and expressions are parameters, so characters can talk
(mouth flaps), blink and gesture instead of being frozen pictures.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Optional

import skia

INK = 0xFF2B2B2B


def rgb(hexstr: str) -> int:
    h = hexstr.lstrip("#")
    return 0xFF000000 | int(h, 16)


def shade(color: int, k: float) -> int:
    """k < 1 darkens, k > 1 lightens."""
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    if k < 1:
        r, g, b = int(r * k), int(g * k), int(b * k)
    else:
        r, g, b = (int(c + (255 - c) * (k - 1)) for c in (r, g, b))
    return 0xFF000000 | (min(r, 255) << 16) | (min(g, 255) << 8) | min(b, 255)


SKIN = {"light": "#F6D7C3", "fair": "#EFC3A4", "tan": "#D9A07A", "medium": "#B97A56", "brown": "#8D5A3B",
        "dark": "#5E3B28"}
HAIR = {"black": "#2A2523", "brown": "#5B3A26", "blonde": "#E2B85C", "red": "#B5482C", "grey": "#B9B4AE",
        "white": "#EDEAE4"}


@dataclass
class Look:
    skin: str = "fair"
    hair: str = "short"          # short, curly, bun, long, bald, ponytail, spiky
    hair_color: str = "brown"
    beard: bool = False
    glasses: bool = False
    outfit: str = "shirt"        # shirt, suit, scrubs, apron, vest, labcoat, astronaut, hoodie, uniform
    top: str = "#4C7BD9"
    bottom: str = "#36404F"
    hat: Optional[str] = None    # hardhat, cap, flatcap, chef, helmet


@dataclass
class Pose:
    expression: str = "neutral"  # neutral, happy, talk, shocked, worried, angry, smug, sad, thinking
    arms: str = "idle"           # idle, point, shrug, think, wave, cheer, hips, hold
    facing: int = 1              # 1 = pointing/looking right, -1 = left
    blink: bool = False
    mouth_open: float = 0.0      # 0..1 for lip-sync
    prop: str = "none"           # held in the near hand: money, phone, paper, coffee, briefcase, magnifier, ...


def _paint(color: int, stroke: float = 0, cap=skia.Paint.kRound_Cap) -> skia.Paint:
    p = skia.Paint(AntiAlias=True, Color=color)
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(cap)
        p.setStrokeJoin(skia.Paint.kRound_Join)
    return p


def _fill_outline(c: skia.Canvas, path: skia.Path, color: int, ow: float = 9) -> None:
    c.drawPath(path, _paint(color))
    c.drawPath(path, _paint(INK, ow))


def _rrect(x0, y0, x1, y1, r) -> skia.Path:
    p = skia.Path()
    p.addRRect(skia.RRect.MakeRectXY(skia.Rect(x0, y0, x1, y1), r, r))
    return p


def _circle(x, y, r) -> skia.Path:
    p = skia.Path()
    p.addCircle(x, y, r)
    return p


def _limb(c: skia.Canvas, pts: list[tuple[float, float]], width: float, color: int, ow: float = 9) -> None:
    path = skia.Path()
    path.moveTo(*pts[0])
    for pt in pts[1:]:
        path.lineTo(*pt)
    c.drawPath(path, _paint(INK, width + ow * 2))
    c.drawPath(path, _paint(color, width))


ARM_POSES = {  # (upper arm, forearm) angles in degrees from straight down; + swings toward the facing side
    "idle": ((12, 6), (-12, -6)),        # (near arm, far arm)
    "point": ((92, 88), (-12, -6)),
    "shrug": ((40, 125), (-40, -125)),
    "think": ((10, -165), (-12, -6)),
    "wave": ((150, 175), (-12, -6)),
    "cheer": ((150, 170), (-150, -170)),
    "hips": ((40, -35), (-40, 35)),
    "hold": ((20, 100), (14, 95)),
}


def arm_points(side: int, angles: tuple[float, float]) -> list[tuple[float, float]]:
    sx, sy = side * 135, -600
    a1, a2 = (math.radians(a) for a in angles)
    ex, ey = sx + 150 * math.sin(a1), sy + 150 * math.cos(a1)
    return [(sx, sy), (ex, ey), (ex + 140 * math.sin(a2), ey + 140 * math.cos(a2))]


STYLE = os.environ.get("CAST_STYLE", "bean")  # bean = round body, stick limbs (default); classic = blocky
SHADED = True


def draw_character(c: skia.Canvas, look: Look, pose: Pose, x: float, y: float, height: float) -> None:
    """Draw a character standing with feet at (x, y), `height` pixels tall."""
    if STYLE == "bean":
        return draw_bean(c, look, pose, x, y, height)
    s = height / 1000.0
    c.save()
    c.translate(x, y)
    c.scale(s * pose.facing, s)
    skin = rgb(SKIN.get(look.skin, look.skin))
    hair = rgb(HAIR.get(look.hair_color, look.hair_color))
    top = rgb(look.top)
    bottom = rgb(look.bottom)
    if look.outfit == "astronaut":
        top, bottom = rgb("#F2F2F0"), rgb("#E4E4E0")
    if look.outfit == "labcoat":
        coat = rgb("#FAFAFA")

    # --- legs and shoes
    for lx in (-52, 52):
        _limb(c, [(lx, -330), (lx, -70)], 96, bottom)
    for lx in (-58, 58):
        shoe = skia.Path()
        shoe.addOval(skia.Rect(lx - 62 + (18 if lx > 0 else -18), -95, lx + 62 + (18 if lx > 0 else -18), -10))
        _fill_outline(c, shoe, rgb("#3A3A3A") if look.outfit != "astronaut" else rgb("#C9C9C4"))

    # --- far arm (behind body)

    sleeve = coat if look.outfit == "labcoat" else top
    far_pts = arm_points(-1, ARM_POSES.get(pose.arms, ARM_POSES["idle"])[1])
    _limb(c, far_pts, 74, shade(sleeve, 0.9))
    c.drawPath(_circle(*far_pts[-1], 36), _paint(shade(skin, 0.95)))
    c.drawPath(_circle(*far_pts[-1], 36), _paint(INK, 8))

    # --- torso
    torso = _rrect(-150, -650, 150, -300, 70)
    _fill_outline(c, torso, top)
    if look.outfit == "suit":
        lapel = skia.Path()
        lapel.moveTo(-60, -640); lapel.lineTo(0, -520); lapel.lineTo(60, -640); lapel.close()
        c.drawPath(lapel, _paint(rgb("#FFFFFF")))
        tie = skia.Path()
        tie.moveTo(-14, -615); tie.lineTo(14, -615); tie.lineTo(22, -470); tie.lineTo(0, -440); tie.lineTo(-22, -470)
        tie.close()
        _fill_outline(c, tie, rgb("#C0392B"), 6)
        for sx_ in (-1, 1):
            c.drawLine(sx_ * 60, -640, sx_ * 20, -470, _paint(INK, 7))
    elif look.outfit == "scrubs":
        v = skia.Path()
        v.moveTo(-55, -648); v.lineTo(0, -560); v.lineTo(55, -648)
        c.drawPath(v, _paint(INK, 8))
        c.drawPath(_rrect(-110, -470, -40, -420, 10), _paint(INK, 6))
    elif look.outfit == "apron":
        apron = _rrect(-100, -600, 100, -280, 30)
        _fill_outline(c, apron, rgb("#F4F1EA"), 7)
        c.drawLine(-80, -600, -120, -650, _paint(INK, 7))
        c.drawLine(80, -600, 120, -650, _paint(INK, 7))
    elif look.outfit == "vest":
        for sx_ in (-1, 1):
            panel = _rrect(sx_ * 150 - (0 if sx_ < 0 else 90), -645, sx_ * 150 + (90 if sx_ < 0 else 0), -305, 40)
            _fill_outline(c, panel, rgb("#FF8A1E"), 7)
            c.drawLine(sx_ * 120, -480, sx_ * 70, -480, _paint(rgb("#E9E9E9"), 16))
            c.drawLine(sx_ * 120, -420, sx_ * 70, -420, _paint(rgb("#E9E9E9"), 16))
    elif look.outfit == "labcoat":
        for sx_ in (-1, 1):
            panel = _rrect(sx_ * 152 - (0 if sx_ < 0 else 110), -650, sx_ * 152 + (110 if sx_ < 0 else 0), -250, 50)
            _fill_outline(c, panel, coat, 8)
    elif look.outfit == "astronaut":
        c.drawPath(_rrect(-70, -560, 70, -470, 18), _paint(rgb("#2E5AAC")))
        c.drawPath(_rrect(-70, -560, 70, -470, 18), _paint(INK, 6))
        c.drawCircle(95, -560, 22, _paint(rgb("#C0392B")))
        c.drawCircle(95, -560, 22, _paint(INK, 6))
        ring = skia.Path(); ring.addOval(skia.Rect(-120, -690, 120, -620))
        _fill_outline(c, ring, rgb("#BFC3C9"), 8)
    elif look.outfit == "hoodie":
        c.drawPath(_rrect(-80, -430, 80, -350, 20), _paint(INK, 7))
        c.drawLine(-30, -640, -34, -560, _paint(rgb("#FFFFFF"), 8))
        c.drawLine(30, -640, 34, -560, _paint(rgb("#FFFFFF"), 8))
    elif look.outfit == "uniform":
        for bx in (-470, -420, -370):
            c.drawCircle(0, bx, 10, _paint(rgb("#E8C547")))
        c.drawLine(-150, -560, 150, -560, _paint(shade(top, 0.75), 18))
    else:  # shirt with collar
        collar = skia.Path()
        collar.moveTo(-60, -648); collar.lineTo(-20, -600); collar.lineTo(0, -640); collar.lineTo(20, -600)
        collar.lineTo(60, -648)
        c.drawPath(collar, _paint(INK, 7))

    # --- neck + head
    c.drawPath(_rrect(-38, -700, 38, -630, 14), _paint(shade(skin, 0.9)))
    hy, hr = -830, 175
    _draw_head(c, look, pose, skin, hair, hy, hr)

    # --- near arm (in front)
    near_pts = arm_points(1, ARM_POSES.get(pose.arms, ARM_POSES["idle"])[0])
    _limb(c, near_pts, 74, sleeve)
    _fill_outline(c, _circle(*near_pts[-1], 38), skin, 8)
    if pose.arms == "point":
        hx, hy2 = near_pts[-1]
        c.drawLine(hx + 20, hy2 - 4, hx + 70, hy2 - 8, _paint(INK, 30))
        c.drawLine(hx + 20, hy2 - 4, hx + 70, hy2 - 8, _paint(skin, 16))
    c.restore()

def _draw_head(c: skia.Canvas, look: Look, pose: Pose, skin: int, hair: int, hy: float, hr: float) -> None:
    """Hair, ears, face, expression and hat, centred on (0, hy) with radius hr (character units)."""
    if look.hair in ("long", "bun", "ponytail") or look.outfit == "astronaut":
        back = skia.Path()
        if look.outfit == "astronaut":
            back.addCircle(0, hy, hr + 55)
            c.drawPath(back, _paint(0x55CFE8FF))
        else:
            back.addRRect(skia.RRect.MakeRectXY(skia.Rect(-hr - 18, hy - hr - 10, hr + 18, hy + hr * 0.95), 140, 140))
            _fill_outline(c, back, hair)
        if look.hair == "bun":
            _fill_outline(c, _circle(0, hy - hr - 30, 62), hair)
        if look.hair == "ponytail":
            pt = skia.Path(); pt.addOval(skia.Rect(-hr - 70, hy - 40, -hr + 20, hy + 150))
            _fill_outline(c, pt, hair)
    for ex in (-hr + 4, hr - 4):  # ears
        _fill_outline(c, _circle(ex, hy + 10, 34), shade(skin, 0.95), 8)
    face = _circle(0, hy, hr)
    c.drawPath(face, _paint(skin))
    if SHADED:  # soft cel shading: darker crescent on the back of the head
        c.save(); c.clipPath(face, doAntiAlias=True)
        c.drawPath(_circle(-hr * 0.55, hy + hr * 0.25, hr * 0.95), _paint(shade(skin, 0.9)))
        c.drawPath(_circle(hr * 0.12, hy - hr * 0.05, hr * 0.98), _paint(skin))
        c.restore()
    c.drawPath(face, _paint(INK, 9))

    # hair on top
    if look.hair == "short":
        h = skia.Path()
        h.moveTo(-hr + 6, hy - 10)
        h.cubicTo(-hr, hy - hr * 1.25, hr, hy - hr * 1.25, hr - 6, hy - 10)
        h.cubicTo(hr * 0.6, hy - hr * 0.55, -hr * 0.1, hy - hr * 0.7, -hr * 0.35, hy - hr * 0.45)
        h.cubicTo(-hr * 0.6, hy - hr * 0.5, -hr * 0.8, hy - hr * 0.3, -hr + 6, hy - 10)
        _fill_outline(c, h, hair)
    elif look.hair == "spiky":
        h = skia.Path()
        h.moveTo(-hr + 4, hy - 20)
        for i in range(9):
            t = i / 8
            ang = math.pi + t * math.pi
            r1 = hr * (1.28 if i % 2 else 1.02)
            h.lineTo(math.cos(ang) * r1, hy + math.sin(ang) * r1)
        h.lineTo(hr - 4, hy - 20)
        h.cubicTo(hr * 0.5, hy - hr * 0.6, -hr * 0.5, hy - hr * 0.6, -hr + 4, hy - 20)
        _fill_outline(c, h, hair)
    elif look.hair == "curly":
        cap = skia.Path()
        cap.moveTo(-hr + 4, hy - 30)
        cap.cubicTo(-hr, hy - hr * 1.3, hr, hy - hr * 1.3, hr - 4, hy - 30)
        cap.cubicTo(hr * 0.5, hy - hr * 0.62, -hr * 0.5, hy - hr * 0.62, -hr + 4, hy - 30)
        bumps = skia.Path()
        for i in range(9):
            ang = math.pi * (1.08 + 0.84 * i / 8)
            bumps.addCircle(math.cos(ang) * hr * 0.98, hy - 20 + math.sin(ang) * hr * 0.98, 46)
        merged = skia.Op(cap, bumps, skia.PathOp.kUnion_PathOp) or cap
        _fill_outline(c, merged, hair)
    elif look.hair in ("long", "bun", "ponytail"):
        fr = skia.Path()
        fr.moveTo(-hr, hy)
        fr.cubicTo(-hr, hy - hr * 1.3, hr, hy - hr * 1.3, hr, hy)
        fr.cubicTo(hr * 0.7, hy - hr * 0.6, hr * 0.1, hy - hr * 0.62, -hr * 0.05, hy - hr * 0.42)
        fr.cubicTo(-hr * 0.3, hy - hr * 0.62, -hr * 0.8, hy - hr * 0.6, -hr, hy)
        _fill_outline(c, fr, hair)
    if look.beard:
        b = skia.Path()
        b.moveTo(-hr * 0.9, hy + 40)
        b.cubicTo(-hr * 0.75, hy + hr * 1.2, hr * 0.75, hy + hr * 1.2, hr * 0.9, hy + 40)
        b.cubicTo(hr * 0.55, hy + hr * 0.62, -hr * 0.55, hy + hr * 0.62, -hr * 0.9, hy + 40)
        _fill_outline(c, b, hair, 7)

    # --- face (drawn looking toward +x, mirrored by facing)
    fx = 22
    ey = hy - 10
    expr = pose.expression
    brow_y = ey - 52
    brows = {
        "neutral": ((-6, 0), (6, 0)), "happy": ((-4, -6), (4, -6)), "talk": ((-6, -2), (6, -2)),
        "shocked": ((-6, -26), (6, -26)), "worried": ((-14, 8), (14, 8)), "angry": ((14, 8), (-14, 8)),
        "smug": ((0, 4), (8, -14)), "sad": ((-14, 10), (14, 10)), "thinking": ((0, 6), (6, -16)),
    }.get(expr, ((0, 0), (0, 0)))
    for side, (dy_in, dy_out) in zip((-1, 1), (brows[0], brows[1])):
        bx = fx + side * 62
        c.drawLine(bx - 26, brow_y + (dy_in if side < 0 else dy_out) * 1.2 - 0,
                   bx + 26, brow_y + (dy_out if side < 0 else dy_in) * 1.2, _paint(INK, 11))
    for side in (-1, 1):
        exx = fx + side * 62
        if pose.blink:
            c.drawLine(exx - 16, ey, exx + 16, ey, _paint(INK, 9))
        else:
            r = 17 if expr == "shocked" else 13
            c.drawCircle(exx + 4, ey, r, _paint(INK))
            c.drawCircle(exx + 8, ey - 5, 4, _paint(0xFFFFFFFF))
    if look.glasses:
        for side in (-1, 1):
            c.drawCircle(fx + side * 62, ey, 36, _paint(INK, 7))
        c.drawLine(fx - 26, ey, fx + 26, ey, _paint(INK, 7))
    # nose
    nose = skia.Path(); nose.moveTo(fx + 8, ey + 28); nose.quadTo(fx + 26, ey + 48, fx + 4, ey + 56)
    c.drawPath(nose, _paint(shade(skin, 0.75), 7))
    my = ey + 92
    m_open = max(pose.mouth_open, {"talk": 0.55, "shocked": 0.9, "happy": 0.0}.get(expr, 0.0))
    if m_open > 0.1:
        mw, mh = 44, 14 + 44 * m_open
        mouth = skia.Path(); mouth.addOval(skia.Rect(fx - mw, my - mh / 2, fx + mw, my + mh / 2))
        c.drawPath(mouth, _paint(rgb("#5A1F25")))
        tongue = skia.Path(); tongue.addOval(skia.Rect(fx - mw * 0.6, my, fx + mw * 0.6, my + mh / 2))
        c.save(); c.clipPath(mouth, doAntiAlias=True); c.drawPath(tongue, _paint(rgb("#E86A6A"))); c.restore()
        c.drawPath(mouth, _paint(INK, 7))
    else:
        mp = skia.Path()
        if expr in ("happy", "neutral", "smug"):
            curve = 34 if expr == "happy" else 16
            x0 = fx - 46 if expr != "smug" else fx - 30
            mp.moveTo(x0, my - 6); mp.quadTo(fx, my + curve, fx + 46, my - 6 - (14 if expr == "smug" else 0))
        elif expr in ("sad", "worried"):
            mp.moveTo(fx - 40, my + 12); mp.quadTo(fx, my - 18, fx + 40, my + 12)
        elif expr == "angry":
            mp.moveTo(fx - 40, my + 6); mp.lineTo(fx + 40, my + 6)
        else:  # thinking
            mp.moveTo(fx - 20, my + 4); mp.lineTo(fx + 30, my - 2)
        c.drawPath(mp, _paint(INK, 10))
    if expr in ("happy", "talk"):
        for side in (-1, 1):
            c.drawCircle(fx + side * 105, ey + 55, 22, _paint(0x55FF7F7F))

    # hats
    if look.hat == "hardhat":
        hh = skia.Path(); hh.moveTo(-hr - 10, hy - 60)
        hh.cubicTo(-hr, hy - hr * 1.45, hr, hy - hr * 1.45, hr + 10, hy - 60); hh.close()
        _fill_outline(c, hh, rgb("#F5C518"))
        c.drawPath(_rrect(-hr - 40, hy - 78, hr + 40, hy - 48, 14), _paint(rgb("#F5C518")))
        c.drawPath(_rrect(-hr - 40, hy - 78, hr + 40, hy - 48, 14), _paint(INK, 8))
    elif look.hat in ("cap", "flatcap"):
        cp = skia.Path(); cp.moveTo(-hr + 4, hy - 70)
        cp.cubicTo(-hr, hy - hr * 1.35, hr, hy - hr * 1.35, hr - 4, hy - 70); cp.close()
        _fill_outline(c, cp, rgb(look.top) if look.hat == "cap" else rgb("#5A6B7D"))
        brim = skia.Path(); brim.addOval(skia.Rect(hr * 0.2, hy - 95, hr + 95, hy - 55))
        _fill_outline(c, brim, shade(rgb(look.top) if look.hat == "cap" else rgb("#5A6B7D"), 0.8))
    elif look.hat == "helmet" or look.outfit == "astronaut":
        c.drawCircle(0, hy, hr + 55, _paint(rgb("#DADDE2"), 18))
        c.drawCircle(0, hy, hr + 55, _paint(INK, 6))
        glare = skia.Path(); glare.addArc(skia.Rect(-hr - 30, hy - hr - 30, hr + 30, hy + hr + 30), 200, 50)
        c.drawPath(glare, _paint(0xAAFFFFFF, 14))


def _egg(top: float = -705, bottom: float = -290, w: float = 170) -> skia.Path:
    p = skia.Path()
    p.moveTo(0, top)
    p.cubicTo(w * 0.68, top, w * 1.01, top + 145, w, top + 275)
    p.cubicTo(w * 0.99, bottom - 30, w * 0.6, bottom, 0, bottom)
    p.cubicTo(-w * 0.6, bottom, -w * 0.99, bottom - 30, -w, top + 275)
    p.cubicTo(-w * 1.01, top + 145, -w * 0.68, top, 0, top)
    return p


def _bean_arm(side: int, angles) -> list[tuple[float, float]]:
    sx, sy = side * 120, -590
    a1, a2 = (math.radians(a) for a in angles)
    ex, ey = sx + 145 * math.sin(a1), sy + 145 * math.cos(a1)
    return [(sx, sy), (ex, ey), (ex + 135 * math.sin(a2), ey + 135 * math.cos(a2))]


def _stick(c, pts, w=15):
    path = skia.Path()
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    c.drawPath(path, _paint(INK, w))


def draw_bean(c: skia.Canvas, look: Look, pose: Pose, x: float, y: float, height: float) -> None:
    """Round 'bean' body with stick arms and legs, ball hands, big shaded head."""
    s = height / 1000.0
    c.save()
    c.translate(x, y)
    c.scale(s * pose.facing, s)
    skin = rgb(SKIN.get(look.skin, look.skin))
    hair = rgb(HAIR.get(look.hair_color, look.hair_color))
    top = rgb(look.top)
    if look.outfit == "astronaut":
        top = rgb("#F2F2F0")
    if look.outfit == "labcoat":
        top = rgb("#FAFAFA")
    arms = ARM_POSES.get(pose.arms, ARM_POSES["idle"])

    # legs: thin sticks with little feet pointing the way they face
    for lx in (-50, 50):
        _stick(c, [(lx, -320), (lx + 3, -14), (lx + 42, -14)], 16)

    # far arm behind the body
    far = _bean_arm(-1, arms[1])
    _stick(c, far)
    _fill_outline(c, _circle(*far[-1], 30), shade(skin, 0.93), 7)

    # torso with soft shading
    body = _egg()
    c.drawPath(body, _paint(shade(top, 0.84)))
    c.save()
    c.clipPath(body, doAntiAlias=True)
    lit = skia.Path()
    lit.addOval(skia.Rect(-140, -720, 200, -320))
    c.drawPath(lit, _paint(top))
    _outfit_details(c, look, top)
    hl = skia.Path()
    hl.addOval(skia.Rect(40, -660, 120, -560))
    c.drawPath(hl, _paint(0x1FFFFFFF))
    c.restore()
    c.drawPath(body, _paint(INK, 9))

    # head overlaps the top of the body (no neck), like most cartoon explainers
    _draw_head(c, look, pose, skin, hair, -870, 190)

    # near arm in front
    near = _bean_arm(1, arms[0])
    _stick(c, near)
    if pose.arms == "point":
        hx, hy2 = near[-1]
        c.drawLine(hx + 18, hy2 - 3, hx + 62, hy2 - 6, _paint(INK, 26))
        c.drawLine(hx + 18, hy2 - 3, hx + 62, hy2 - 6, _paint(skin, 12))
    if pose.prop and pose.prop != "none":
        draw_prop(c, pose.prop, *near[-1])
    _fill_outline(c, _circle(*near[-1], 32), skin, 7)
    c.restore()


def _outfit_details(c: skia.Canvas, look: Look, top: int) -> None:
    """Clothing details drawn inside the (already clipped) bean torso."""
    o = look.outfit
    ink = lambda w: _paint(INK, w)  # noqa: E731
    if o == "suit":
        v = skia.Path(); v.moveTo(-62, -720); v.lineTo(0, -560); v.lineTo(62, -720); v.close()
        c.drawPath(v, _paint(rgb("#F4F4F2")))
        tie = skia.Path()
        tie.moveTo(-13, -690); tie.lineTo(13, -690); tie.lineTo(20, -575); tie.lineTo(0, -545); tie.lineTo(-20, -575)
        tie.close()
        _fill_outline(c, tie, rgb("#B8322A"), 5)
        for sx in (-1, 1):
            c.drawLine(sx * 78, -705, sx * 18, -545, ink(7))
        c.drawLine(0, -545, 0, -280, ink(6))
        c.drawCircle(-22, -470, 7, _paint(INK)); c.drawCircle(-22, -400, 7, _paint(INK))
    elif o == "labcoat":
        c.drawPath(_rrect(-48, -720, 48, -280, 0), _paint(rgb(look.bottom if look.bottom else "#4C7BD9")))
        for sx in (-1, 1):
            c.drawLine(sx * 90, -705, sx * 48, -560, ink(7))
            c.drawLine(sx * 48, -560, sx * 48, -280, ink(6))
        c.drawPath(_rrect(70, -470, 130, -420, 8), ink(5))
    elif o == "scrubs":
        v = skia.Path(); v.moveTo(-55, -705); v.lineTo(0, -610); v.lineTo(55, -705)
        c.drawPath(v, ink(8))
        c.drawPath(_rrect(-115, -500, -45, -440, 10), ink(6))
    elif o == "apron":
        ap = _rrect(-110, -610, 110, -250, 40)
        _fill_outline(c, ap, rgb("#F4F1EA"), 6)
        c.drawPath(_rrect(-60, -470, 60, -400, 10), ink(5))
        for sx in (-1, 1):
            c.drawLine(sx * 85, -610, sx * 120, -720, ink(6))
    elif o == "vest":
        for sx in (-1, 1):
            x0, x1 = (-200, -55) if sx < 0 else (55, 200)
            _fill_outline(c, _rrect(x0, -730, x1, -260, 30), rgb("#FF8A1E"), 6)
            for yy in (-500, -430):
                c.drawLine(x0 + 10, yy, x1 - 10, yy, _paint(rgb("#ECECEC"), 18))
    elif o == "astronaut":
        _fill_outline(c, _rrect(-70, -600, 70, -500, 16), rgb("#2E5AAC"), 6)
        c.drawCircle(-30, -550, 12, _paint(rgb("#E5533D"))); c.drawCircle(10, -550, 12, _paint(rgb("#F2C14E")))
        c.drawLine(-170, -380, 170, -380, _paint(shade(top, 0.8), 22))
    elif o == "hoodie":
        _fill_outline(c, _rrect(-90, -430, 90, -340, 24), shade(top, 0.92), 6)
        c.drawLine(-28, -700, -32, -600, _paint(0xFFFFFFFF, 9))
        c.drawLine(28, -700, 32, -600, _paint(0xFFFFFFFF, 9))
        hood = skia.Path(); hood.moveTo(-110, -705); hood.quadTo(0, -620, 110, -705)
        c.drawPath(hood, ink(7))
    elif o == "uniform":
        for by in (-620, -540, -460, -380):
            c.drawCircle(0, by, 11, _paint(rgb("#E8C547")))
            c.drawCircle(0, by, 11, ink(4))
        c.drawLine(-180, -350, 180, -350, _paint(shade(top, 0.7), 26))
        star = _circle(85, -590, 24)
        _fill_outline(c, star, rgb("#E8C547"), 5)
    else:  # shirt: collar + buttons
        col = skia.Path(); col.moveTo(-58, -702); col.lineTo(-18, -650); col.lineTo(0, -690); col.lineTo(18, -650)
        col.lineTo(58, -702)
        c.drawPath(col, ink(7))
        for by in (-600, -530, -460):
            c.drawCircle(0, by, 7, _paint(shade(top, 0.6)))


def draw_prop(c: skia.Canvas, prop: str, hx: float, hy: float) -> None:
    """A held object centred just in front of the hand (character units, drawn before the hand so fingers overlap)."""
    x, y = hx + 30, hy
    fo = lambda path, col, w=7: _fill_outline(c, path, rgb(col), w)  # noqa: E731
    if prop == "money":
        for i in range(3):
            fo(_rrect(x - 20 + i * 8, y - 70 - i * 14, x + 120 + i * 8, y - 5 - i * 14, 8), "#7CC47F", 6)
        c.drawCircle(x + 66, y - 66, 18, _paint(rgb("#4E9A5B"), 6))
        c.drawLine(x + 66, y - 82, x + 66, y - 50, _paint(rgb("#4E9A5B"), 6))
    elif prop == "phone":
        fo(_rrect(x - 10, y - 120, x + 60, y + 10, 14), "#2F3B4C")
        c.drawPath(_rrect(x - 2, y - 108, x + 52, y - 4, 6), _paint(rgb("#7FB8E6")))
    elif prop == "paper":
        p = skia.Path(); p.moveTo(x - 10, y - 140); p.lineTo(x + 90, y - 150); p.lineTo(x + 100, y + 10)
        p.lineTo(x, y + 20); p.close()
        fo(p, "#FBFAF5")
        for i in range(4):
            c.drawLine(x + 10, y - 110 + i * 30, x + 80, y - 117 + i * 30, _paint(rgb("#B9B2A0"), 6))
    elif prop == "coffee":
        fo(_rrect(x - 5, y - 80, x + 60, y + 15, 10), "#FFFFFF")
        c.drawPath(_rrect(x - 5, y - 50, x + 60, y - 20, 0), _paint(rgb("#C46A45")))
        fo(_rrect(x - 12, y - 96, x + 67, y - 78, 8), "#5B3A26", 6)
    elif prop == "briefcase":
        fo(_rrect(x - 40, y + 10, x + 120, y + 120, 12), "#7A5236")
        c.drawPath(_rrect(x + 10, y - 10, x + 70, y + 14, 10), _paint(INK, 9))
        c.drawLine(x - 40, y + 50, x + 120, y + 50, _paint(INK, 6))
    elif prop == "magnifier":
        c.drawLine(x - 10, y + 10, x + 60, y - 60, _paint(rgb("#6B4A33"), 22))
        c.drawCircle(x + 95, y - 95, 50, _paint(0x88CFE8FF))
        c.drawCircle(x + 95, y - 95, 50, _paint(INK, 12))
    elif prop == "food":  # burger
        fo(_rrect(x - 10, y - 30, x + 110, y + 5, 14), "#D9A05B")
        c.drawPath(_rrect(x - 14, y - 52, x + 114, y - 30, 8), _paint(rgb("#6B3B22")))
        c.drawPath(_rrect(x - 14, y - 62, x + 114, y - 50, 6), _paint(rgb("#6FBF73")))
        p = skia.Path(); p.addArc(skia.Rect(x - 10, y - 130, x + 110, y - 30), 180, 180); p.close()
        fo(p, "#E2A65A")
    elif prop == "wrench":
        c.drawLine(x - 10, y + 20, x + 90, y - 90, _paint(INK, 34))
        c.drawLine(x - 10, y + 20, x + 90, y - 90, _paint(rgb("#B9C0C8"), 20))
        c.drawCircle(x + 100, y - 100, 30, _paint(rgb("#B9C0C8"))); c.drawCircle(x + 100, y - 100, 30, _paint(INK, 7))
    elif prop == "box":
        fo(_rrect(x - 30, y - 110, x + 120, y + 10, 4), "#C08A55")
        c.drawLine(x + 45, y - 110, x + 45, y - 60, _paint(rgb("#E9D8B4"), 18))
    elif prop == "trophy":
        p = skia.Path(); p.moveTo(x - 10, y - 160); p.lineTo(x + 110, y - 160); p.quadTo(x + 105, y - 60, x + 50, y - 50)
        p.quadTo(x - 5, y - 60, x - 10, y - 160); p.close()
        fo(p, "#F2C14E")
        fo(_rrect(x + 35, y - 55, x + 65, y - 15, 4), "#F2C14E", 6)
        fo(_rrect(x + 5, y - 20, x + 95, y + 10, 6), "#7A5236", 6)
    elif prop == "laptop":
        fo(_rrect(x - 40, y - 150, x + 120, y - 40, 8), "#3B4552")
        c.drawPath(_rrect(x - 28, y - 138, x + 108, y - 52, 4), _paint(rgb("#7FB8E6")))
        fo(_rrect(x - 60, y - 40, x + 140, y - 18, 6), "#9AA3AE", 6)
