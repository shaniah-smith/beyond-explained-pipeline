"""Furnished cartoon backdrops drawn in code (free, consistent): rooms with perspective floors and props, streets,
landscapes. Same setting + seed = the identical picture, so a location looks the same in every scene.
"""

from __future__ import annotations

import math
import random

import skia

from cast import INK, _paint, rgb, shade


def _rect(c, x0, y0, x1, y1, color, ow=5.0, r=0.0):
    p = skia.Path()
    p.addRRect(skia.RRect.MakeRectXY(skia.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), r, r))
    c.drawPath(p, _paint(color))
    if ow:
        c.drawPath(p, _paint(INK, ow))
    return p


def _poly(c, pts, color, ow=5.0):
    p = skia.Path()
    p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    p.close()
    c.drawPath(p, _paint(color))
    if ow:
        c.drawPath(p, _paint(INK, ow))
    return p


def _circ(c, x, y, r, color, ow=5.0):
    c.drawCircle(x, y, r, _paint(color))
    if ow:
        c.drawCircle(x, y, r, _paint(INK, ow))


def _grad(c, rect, top, bot):
    sh = skia.GradientShader.MakeLinear([(rect.left(), rect.top()), (rect.left(), rect.bottom())], [top, bot])
    c.drawRect(rect, skia.Paint(Shader=sh))


def _shadow(c, x0, y, x1, k):
    p = skia.Path()
    p.addOval(skia.Rect(x0, y - 8 * k, x1, y + 10 * k))
    c.drawPath(p, _paint(0x26000000))


# ---------------------------------------------------------------- props (x = left edge or centre, y = floor line)

def clock(c, x, y, k):
    _circ(c, x, y, 52 * k, rgb("#FBFAF5"), 6 * k)
    c.drawLine(x, y, x, y - 32 * k, _paint(INK, 6 * k))
    c.drawLine(x, y, x + 24 * k, y, _paint(INK, 6 * k))


def frame(c, x, y, k, w=150, h=110, art="cert", rng=None):
    _rect(c, x, y, x + w * k, y + h * k, rgb("#C9A35B"), 6 * k, 4 * k)
    _rect(c, x + 12 * k, y + 12 * k, x + (w - 12) * k, y + (h - 12) * k, rgb("#F7F2E4"), 3 * k)
    if art == "cert":
        for i in range(3):
            yy = y + (40 + i * 18) * k
            c.drawLine(x + 30 * k, yy, x + (w - 30) * k, yy, _paint(rgb("#B9B2A0"), 5 * k))
    else:  # little landscape painting
        _rect(c, x + 12 * k, y + 12 * k, x + (w - 12) * k, y + (h - 12) * k, rgb("#9ED0EA"), 0)
        _poly(c, [(x + 12 * k, y + (h - 12) * k), (x + w * 0.45 * k, y + 40 * k), (x + (w - 12) * k, y + (h - 12) * k)],
              rgb("#7DB36B"), 0)
        _rect(c, x, y, x + w * k, y + h * k, 0x00000000, 6 * k, 4 * k)


def window(c, x, y, k, w=300, h=260, view="sky", blinds=True):
    _rect(c, x - 10 * k, y - 10 * k, x + (w + 10) * k, y + (h + 10) * k, rgb("#F4F1EA"), 6 * k, 4 * k)
    if view == "brick":
        _rect(c, x, y, x + w * k, y + h * k, rgb("#B86B4B"), 0)
        for r in range(int(h / 26)):
            off = 0 if r % 2 else 24
            for b in range(-1, int(w / 48) + 1):
                bx = x + (b * 48 + off) * k
                c.drawRect(skia.Rect(max(x, bx), y + r * 26 * k, min(x + w * k, bx + 44 * k), y + (r * 26 + 22) * k),
                           _paint(rgb("#C77A57")))
        for wx in (0.2, 0.62):
            _rect(c, x + w * wx * k, y + h * 0.35 * k, x + (w * wx + 44) * k, y + (h * 0.35 + 50) * k,
                  rgb("#3E4A5A"), 3 * k)
    elif view == "night":
        _grad(c, skia.Rect(x, y, x + w * k, y + h * k), rgb("#1B2747"), rgb("#33467A"))
        c.drawCircle(x + w * 0.75 * k, y + h * 0.3 * k, 22 * k, _paint(rgb("#F4E6B0")))
    else:
        _grad(c, skia.Rect(x, y, x + w * k, y + h * k), rgb("#8CCBF0"), rgb("#DDF1FA"))
        _rect(c, x + w * 0.1 * k, y + h * 0.62 * k, x + w * 0.4 * k, y + h * k, rgb("#9FB7C9"), 0)
        _rect(c, x + w * 0.5 * k, y + h * 0.48 * k, x + w * 0.75 * k, y + h * k, rgb("#B4C6D4"), 0)
    if blinds:
        for i in range(5):
            yy = y + (8 + i * 16) * k
            c.drawLine(x, yy, x + w * k, yy, _paint(rgb("#ECE8DD"), 12 * k))
    c.drawLine(x + w * 0.5 * k, y, x + w * 0.5 * k, y + h * k, _paint(rgb("#F4F1EA"), 10 * k))
    _rect(c, x, y, x + w * k, y + h * k, 0x00000000, 6 * k)
    _rect(c, x - 22 * k, y + (h + 6) * k, x + (w + 22) * k, y + (h + 24) * k, rgb("#F4F1EA"), 5 * k, 3 * k)


def cabinet(c, x, y, k, color="#9AA3AE"):
    w, h = 130 * k, 290 * k
    _shadow(c, x - 10 * k, y, x + w + 10 * k, k)
    _rect(c, x, y - h, x + w, y, rgb(color), 6 * k, 6 * k)
    for i in range(4):
        yy = y - h + (10 + i * 70) * k
        _rect(c, x + 12 * k, yy, x + w - 12 * k, yy + 60 * k, shade(rgb(color), 1.06), 4 * k, 4 * k)
        c.drawLine(x + w / 2 - 20 * k, yy + 30 * k, x + w / 2 + 20 * k, yy + 30 * k, _paint(INK, 6 * k))


def coat_rack(c, x, y, k):
    c.drawLine(x, y, x, y - 380 * k, _paint(rgb("#6B4A33"), 14 * k))
    c.drawLine(x - 50 * k, y, x + 50 * k, y, _paint(rgb("#6B4A33"), 14 * k))
    coat = skia.Path()
    coat.addRRect(skia.RRect.MakeRectXY(skia.Rect(x - 45 * k, y - 360 * k, x + 45 * k, y - 160 * k), 40 * k, 40 * k))
    c.drawPath(coat, _paint(rgb("#4F5B6E"))); c.drawPath(coat, _paint(INK, 5 * k))
    _rect(c, x - 50 * k, y - 405 * k, x + 50 * k, y - 392 * k, rgb("#4A3B33"), 4 * k, 3 * k)
    _rect(c, x - 30 * k, y - 440 * k, x + 30 * k, y - 400 * k, rgb("#4A3B33"), 4 * k, 6 * k)


def desk(c, x, y, k, w=420, color="#9B6B43", monitor=True):
    W = w * k
    _shadow(c, x - 10 * k, y, x + W + 10 * k, k)
    _rect(c, x, y - 190 * k, x + W, y - 165 * k, rgb(color), 6 * k, 4 * k)
    _rect(c, x + 14 * k, y - 165 * k, x + 120 * k, y, shade(rgb(color), 0.9), 5 * k)
    _rect(c, x + W - 120 * k, y - 165 * k, x + W - 14 * k, y, shade(rgb(color), 0.9), 5 * k)
    for i in range(2):
        yy = y - (150 - i * 75) * k
        c.drawLine(x + W - 90 * k, yy + 30 * k, x + W - 44 * k, yy + 30 * k, _paint(INK, 6 * k))
    if monitor:
        mx = x + W * 0.38
        _rect(c, mx, y - 330 * k, mx + 150 * k, y - 230 * k, rgb("#2F3B4C"), 6 * k, 6 * k)
        _rect(c, mx + 12 * k, y - 318 * k, mx + 138 * k, y - 242 * k, rgb("#7FB8E6"), 0)
        c.drawLine(mx + 75 * k, y - 230 * k, mx + 75 * k, y - 192 * k, _paint(INK, 10 * k))
        _rect(c, mx + 175 * k, y - 230 * k, mx + 235 * k, y - 192 * k, rgb("#E9E2D3"), 4 * k, 3 * k)


def plant(c, x, y, k):
    _shadow(c, x - 50 * k, y, x + 50 * k, k)
    _poly(c, [(x - 42 * k, y - 90 * k), (x + 42 * k, y - 90 * k), (x + 32 * k, y), (x - 32 * k, y)], rgb("#C46A45"),
          5 * k)
    for ang, ln in ((-60, 150), (-90, 190), (-120, 150), (-40, 110), (-140, 110)):
        a = math.radians(ang)
        leaf = skia.Path()
        ex, ey = x + math.cos(a) * ln * k, y - 90 * k + math.sin(a) * ln * k
        leaf.moveTo(x, y - 90 * k)
        leaf.quadTo((x + ex) / 2 - 30 * k, (y - 90 * k + ey) / 2, ex, ey)
        leaf.quadTo((x + ex) / 2 + 30 * k, (y - 90 * k + ey) / 2, x, y - 90 * k)
        c.drawPath(leaf, _paint(rgb("#5FA463"))); c.drawPath(leaf, _paint(INK, 4 * k))


def bookshelf(c, x, y, k, rng):
    w, h = 260 * k, 420 * k
    _shadow(c, x - 10 * k, y, x + w + 10 * k, k)
    _rect(c, x, y - h, x + w, y, rgb("#8A5E3C"), 6 * k, 4 * k)
    for r in range(4):
        top = y - h + (16 + r * 100) * k
        _rect(c, x + 14 * k, top, x + w - 14 * k, top + 86 * k, rgb("#5E3F28"), 0)
        bx = x + 18 * k
        while bx < x + w - 40 * k:
            bw = rng.uniform(16, 30) * k
            bh = rng.uniform(55, 80) * k
            _rect(c, bx, top + 86 * k - bh, bx + bw, top + 86 * k,
                  rgb(rng.choice(["#E5533D", "#4FA3D9", "#F2C14E", "#6FBF73", "#9B6BC4", "#EDE6D8"])), 3 * k)
            bx += bw + 3 * k


def door(c, x, y, k, color="#A8754E"):
    _rect(c, x - 10 * k, y - 470 * k, x + 210 * k, y, rgb("#F4F1EA"), 6 * k)
    _rect(c, x, y - 460 * k, x + 200 * k, y, rgb(color), 6 * k)
    _rect(c, x + 30 * k, y - 420 * k, x + 170 * k, y - 270 * k, shade(rgb(color), 1.08), 4 * k)
    _rect(c, x + 30 * k, y - 230 * k, x + 170 * k, y - 40 * k, shade(rgb(color), 1.08), 4 * k)
    _circ(c, x + 170 * k, y - 240 * k, 12 * k, rgb("#E8C547"), 4 * k)


def board(c, x, y, k, w=520, h=260, color="#2F5D50", rng=None):
    _rect(c, x - 14 * k, y - 14 * k, x + (w + 14) * k, y + (h + 14) * k, rgb("#9B6B43"), 6 * k, 4 * k)
    _rect(c, x, y, x + w * k, y + h * k, rgb(color), 4 * k)
    ink = rgb("#E9F1EC") if color != "#FBFBF8" else rgb("#3B5BA5")
    for i in range(4):
        yy = y + (50 + i * 50) * k
        c.drawLine(x + 40 * k, yy, x + (40 + (rng.uniform(180, w - 90) if rng else 300)) * k, yy, _paint(ink, 7 * k))


def counter(c, x0, x1, y, k, color, top="#E9E4DA"):
    _rect(c, x0, y - 210 * k, x1, y, rgb(color), 6 * k)
    _rect(c, x0 - 12 * k, y - 232 * k, x1 + 12 * k, y - 205 * k, rgb(top), 6 * k, 4 * k)
    n = max(1, int((x1 - x0) / (170 * k)))
    for i in range(n):
        cx0 = x0 + (x1 - x0) * i / n
        _rect(c, cx0 + 14 * k, y - 190 * k, cx0 + (x1 - x0) / n - 14 * k, y - 20 * k, shade(rgb(color), 1.05), 4 * k)


def shelf_unit(c, x, y, k, rng, w=360):
    W = w * k
    _shadow(c, x - 10 * k, y, x + W + 10 * k, k)
    _rect(c, x, y - 400 * k, x + W, y, rgb("#D9D2C3"), 6 * k)
    for r in range(4):
        sy = y - (400 - 18 - r * 96) * k
        c.drawLine(x, sy + 80 * k, x + W, sy + 80 * k, _paint(INK, 5 * k))
        bx = x + 14 * k
        while bx < x + W - 50 * k:
            bw = rng.uniform(34, 52) * k
            bh = rng.uniform(46, 70) * k
            _rect(c, bx, sy + 80 * k - bh, bx + bw, sy + 80 * k,
                  rgb(rng.choice(["#E5533D", "#4FA3D9", "#F2C14E", "#6FBF73", "#F08A4B", "#C9A7E8"])), 4 * k, 6 * k)
            bx += bw + 8 * k


def flasks(c, x, y, k):
    for i, col in enumerate(("#7FD1AE", "#F2A65A", "#8FB3F2")):
        fx = x + i * 70 * k
        p = skia.Path()
        p.moveTo(fx + 18 * k, y - 110 * k); p.lineTo(fx + 18 * k, y - 70 * k); p.lineTo(fx - 8 * k, y)
        p.lineTo(fx + 52 * k, y); p.lineTo(fx + 28 * k, y - 70 * k); p.lineTo(fx + 28 * k, y - 110 * k); p.close()
        c.drawPath(p, _paint(rgb("#E8F4F8")));
        liquid = skia.Path(); liquid.moveTo(fx - 2 * k, y - 16 * k); liquid.lineTo(fx + 46 * k, y - 16 * k)
        liquid.lineTo(fx + 52 * k, y); liquid.lineTo(fx - 8 * k, y); liquid.close()
        c.drawPath(liquid, _paint(rgb(col)))
        c.drawPath(p, _paint(INK, 4 * k))


def bed(c, x, y, k):
    _shadow(c, x - 10 * k, y, x + 430 * k, k)
    _rect(c, x, y - 200 * k, x + 30 * k, y, rgb("#B9C4CC"), 5 * k, 6 * k)
    _rect(c, x + 30 * k, y - 140 * k, x + 420 * k, y - 90 * k, rgb("#FFFFFF"), 5 * k, 10 * k)
    _rect(c, x + 120 * k, y - 150 * k, x + 420 * k, y - 105 * k, rgb("#8CC7E8"), 5 * k, 10 * k)
    _rect(c, x + 40 * k, y - 175 * k, x + 130 * k, y - 135 * k, rgb("#FFFFFF"), 5 * k, 14 * k)
    for lx in (x + 50 * k, x + 400 * k):
        c.drawLine(lx, y - 90 * k, lx, y, _paint(INK, 8 * k))


def monitor_stand(c, x, y, k):
    c.drawLine(x, y, x, y - 300 * k, _paint(rgb("#8E99A3"), 10 * k))
    _rect(c, x - 80 * k, y - 400 * k, x + 80 * k, y - 290 * k, rgb("#2F3B4C"), 6 * k, 8 * k)
    pts = [(x - 60 * k, y - 345 * k), (x - 30 * k, y - 345 * k), (x - 15 * k, y - 380 * k), (x + 5 * k, y - 315 * k),
           (x + 20 * k, y - 345 * k), (x + 60 * k, y - 345 * k)]
    p = skia.Path(); p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    c.drawPath(p, _paint(rgb("#6EE7A0"), 6 * k))


def stove_fridge(c, x, y, k):
    _shadow(c, x - 10 * k, y, x + 430 * k, k)
    _rect(c, x, y - 460 * k, x + 190 * k, y, rgb("#E7EDF0"), 6 * k, 10 * k)
    c.drawLine(x, y - 300 * k, x + 190 * k, y - 300 * k, _paint(INK, 5 * k))
    c.drawLine(x + 160 * k, y - 420 * k, x + 160 * k, y - 340 * k, _paint(INK, 8 * k))
    _rect(c, x + 210 * k, y - 230 * k, x + 430 * k, y, rgb("#D5DBDF"), 6 * k, 6 * k)
    _rect(c, x + 240 * k, y - 170 * k, x + 400 * k, y - 40 * k, rgb("#3B4552"), 5 * k, 6 * k)
    for bx in (x + 260 * k, x + 330 * k, x + 380 * k):
        c.drawLine(bx, y - 232 * k, bx + 30 * k, y - 232 * k, _paint(INK, 8 * k))


def couch(c, x, y, k, color="#5E81AC"):
    _shadow(c, x - 10 * k, y, x + 470 * k, k)
    _rect(c, x + 20 * k, y - 230 * k, x + 440 * k, y - 110 * k, shade(rgb(color), 0.92), 6 * k, 30 * k)
    _rect(c, x + 40 * k, y - 130 * k, x + 420 * k, y - 40 * k, rgb(color), 6 * k, 20 * k)
    _rect(c, x, y - 170 * k, x + 60 * k, y - 30 * k, rgb(color), 6 * k, 24 * k)
    _rect(c, x + 400 * k, y - 170 * k, x + 460 * k, y - 30 * k, rgb(color), 6 * k, 24 * k)


def lamp(c, x, y, k):
    c.drawLine(x, y, x, y - 330 * k, _paint(INK, 8 * k))
    c.drawLine(x - 40 * k, y, x + 40 * k, y, _paint(INK, 10 * k))
    _poly(c, [(x - 60 * k, y - 330 * k), (x + 60 * k, y - 330 * k), (x + 40 * k, y - 420 * k), (x - 40 * k, y - 420 * k)],
          rgb("#F4D27A"), 5 * k)


def crates(c, x, y, k, rng):
    for i, (dx, dy) in enumerate(((0, 0), (130, 0), (60, -120))):
        s = 120 * k
        bx, by = x + dx * k, y + dy * k
        _rect(c, bx, by - s, bx + s, by, rgb("#C08A55"), 5 * k)
        c.drawLine(bx, by - s, bx + s, by, _paint(shade(rgb("#C08A55"), 0.75), 6 * k))
        c.drawLine(bx + s, by - s, bx, by, _paint(shade(rgb("#C08A55"), 0.75), 6 * k))


def pipes(c, w, y, k):
    for i, yy in enumerate((y * 0.18, y * 0.3)):
        c.drawLine(0, yy, w, yy, _paint(INK, 44 * k))
        c.drawLine(0, yy, w, yy, _paint(rgb("#A8B0B8") if i == 0 else rgb("#C97B4A"), 32 * k))
        for jx in range(0, int(w), int(300 * k)):
            _rect(c, jx, yy - 26 * k, jx + 22 * k, yy + 26 * k, rgb("#7E868F"), 4 * k)


def machine(c, x, y, k):
    _shadow(c, x - 10 * k, y, x + 390 * k, k)
    _rect(c, x, y - 300 * k, x + 380 * k, y, rgb("#6F8FA6"), 6 * k, 10 * k)
    _rect(c, x + 30 * k, y - 260 * k, x + 170 * k, y - 160 * k, rgb("#2F3B4C"), 5 * k, 6 * k)
    for i, col in enumerate(("#E5533D", "#F2C14E", "#6FBF73")):
        _circ(c, x + (230 + i * 50) * k, y - 220 * k, 16 * k, rgb(col), 4 * k)
    for i in range(5):
        c.drawLine(x + (40 + i * 70) * k, y - 120 * k, x + (40 + i * 70) * k, y - 30 * k, _paint(INK, 6 * k))


def flag_bench(c, x, y, k, w):
    _rect(c, x, y - 300 * k, x + w * k, y, rgb("#7A5236"), 6 * k)
    _rect(c, x - 20 * k, y - 330 * k, x + (w + 20) * k, y - 295 * k, rgb("#8D6142"), 6 * k, 4 * k)
    _rect(c, x + w * 0.35 * k, y - 250 * k, x + w * 0.65 * k, y - 120 * k, rgb("#C9A35B"), 5 * k, 50 * k)


# ---------------------------------------------------------------- outdoor elements

def _cloud(c, x, y, s):
    p = skia.Path()
    for dx, dy, r in ((0, 0, 40), (45, -18, 52), (95, 0, 42), (48, 14, 44)):
        p.addCircle(x + dx * s, y + dy * s, r * s)
    p = skia.Op(p, skia.Path(), skia.PathOp.kUnion_PathOp) or p
    c.drawPath(p, _paint(0xFFFFFFFF)); c.drawPath(p, _paint(0x30000000, 4))


def tree(c, x, y, k, color="#4E9A5B", snowy=False, pine=False):
    if pine:
        c.drawLine(x, y, x, y - 60 * k, _paint(rgb("#7A5235"), 22 * k))
        for i in range(3):
            w_ = (120 - i * 30) * k
            top = y - (60 + i * 80) * k
            _poly(c, [(x - w_, top), (x + w_, top), (x, top - 150 * k)], rgb(color), 5 * k)
            if snowy:
                _poly(c, [(x - w_ * 0.4, top - 90 * k), (x + w_ * 0.4, top - 90 * k), (x, top - 150 * k)], 0xFFFFFFFF, 0)
        return
    _rect(c, x - 16 * k, y - 150 * k, x + 16 * k, y, rgb("#7A5235"), 5 * k)
    p = skia.Path()
    p.addCircle(x, y - 230 * k, 95 * k); p.addCircle(x - 70 * k, y - 170 * k, 65 * k)
    p.addCircle(x + 70 * k, y - 170 * k, 65 * k)
    p = skia.Op(p, skia.Path(), skia.PathOp.kUnion_PathOp) or p
    c.drawPath(p, _paint(rgb(color))); c.drawPath(p, _paint(INK, 5 * k))
    hl = skia.Path(); hl.addCircle(x + 25 * k, y - 260 * k, 40 * k)
    c.drawPath(hl, _paint(0x22FFFFFF))


def building(c, x0, x1, top, y, k, color, rng, shop=False):
    _rect(c, x0, top, x1, y, rgb(color), 6 * k)
    _rect(c, x0 - 8 * k, top - 14 * k, x1 + 8 * k, top + 8 * k, shade(rgb(color), 0.85), 5 * k)
    cols = max(2, int((x1 - x0) / (90 * k)))
    rows = max(1, int((y - top - (180 if shop else 60) * k) / (110 * k)))
    for r in range(rows):
        for cidx in range(cols):
            wx = x0 + (x1 - x0) * (cidx + 0.5) / cols - 26 * k
            wy = top + (40 + r * 110) * k
            lit = rng.random() < 0.15
            _rect(c, wx, wy, wx + 52 * k, wy + 66 * k, rgb("#F6D46B") if lit else rgb("#BFE3F5"), 4 * k, 3 * k)
    if shop:
        _rect(c, x0 + 20 * k, y - 160 * k, x1 - 20 * k, y, rgb("#BFE3F5"), 5 * k)
        aw = skia.Path()
        n = 6
        for i in range(n):
            col = rgb("#E5533D") if i % 2 == 0 else 0xFFFFFFFF
            ax = x0 + (x1 - x0) * i / n
            _poly(c, [(ax, y - 200 * k), (ax + (x1 - x0) / n, y - 200 * k), (ax + (x1 - x0) / n, y - 165 * k),
                      (ax, y - 165 * k)], col, 4 * k)


def streetlamp(c, x, y, k):
    c.drawLine(x, y, x, y - 420 * k, _paint(INK, 14 * k))
    c.drawLine(x, y - 420 * k, x + 60 * k, y - 420 * k, _paint(INK, 12 * k))
    _rect(c, x + 40 * k, y - 425 * k, x + 100 * k, y - 400 * k, rgb("#F6D46B"), 5 * k, 6 * k)


def cactus(c, x, y, k):
    _rect(c, x - 28 * k, y - 260 * k, x + 28 * k, y, rgb("#5FA463"), 5 * k, 28 * k)
    _rect(c, x - 90 * k, y - 190 * k, x - 50 * k, y - 100 * k, rgb("#5FA463"), 5 * k, 20 * k)
    _rect(c, x - 90 * k, y - 120 * k, x - 20 * k, y - 90 * k, rgb("#5FA463"), 0, 14 * k)
    _rect(c, x + 50 * k, y - 220 * k, x + 90 * k, y - 140 * k, rgb("#5FA463"), 5 * k, 20 * k)
    _rect(c, x + 20 * k, y - 160 * k, x + 90 * k, y - 130 * k, rgb("#5FA463"), 0, 14 * k)


def rock(c, x, y, k, color="#A88C76"):
    p = skia.Path(); p.addOval(skia.Rect(x - 70 * k, y - 60 * k, x + 70 * k, y + 8 * k))
    c.drawPath(p, _paint(rgb(color))); c.drawPath(p, _paint(INK, 5 * k))


def fence(c, x0, x1, y, k):
    c.drawLine(x0, y - 70 * k, x1, y - 70 * k, _paint(INK, 26 * k)); c.drawLine(x0, y - 70 * k, x1, y - 70 * k, _paint(rgb("#F4F1EA"), 16 * k))
    xx = x0
    while xx < x1:
        _poly(c, [(xx, y), (xx, y - 120 * k), (xx + 20 * k, y - 140 * k), (xx + 40 * k, y - 120 * k), (xx + 40 * k, y)],
              rgb("#F4F1EA"), 4 * k)
        xx += 70 * k


def house(c, x, y, k, color="#E7C9A9"):
    _rect(c, x, y - 300 * k, x + 360 * k, y, rgb(color), 6 * k)
    _poly(c, [(x - 30 * k, y - 300 * k), (x + 180 * k, y - 460 * k), (x + 390 * k, y - 300 * k)], rgb("#B5503C"), 6 * k)
    _rect(c, x + 140 * k, y - 170 * k, x + 220 * k, y, rgb("#7A5235"), 5 * k)
    for wx in (x + 40 * k, x + 260 * k):
        _rect(c, wx, y - 230 * k, wx + 70 * k, y - 160 * k, rgb("#BFE3F5"), 5 * k)


# ---------------------------------------------------------------- scenes

INDOOR = {  # wall, trim, floor
    "office": ("#E8E1D3", "#C9BFA9", "#B9B2A6"),
    "home": ("#F1D9C2", "#D7B999", "#A0785A"),
    "kitchen": ("#E3EEE8", "#BFD3C8", "#D6CFC2"),
    "lab": ("#E4ECF2", "#BCCAD6", "#B6C0C8"),
    "store": ("#F4E6C8", "#D9C59B", "#CFC4AE"),
    "hospital": ("#E3F0EE", "#B9D6D2", "#CBD5D4"),
    "classroom": ("#F0E3C4", "#D3C196", "#B49A72"),
    "factory": ("#C9CED3", "#9EA6AE", "#8A9097"),
    "courtroom": ("#D9C2A3", "#A9865E", "#8B6A4C"),
}


def _room(c, w, h, k, floor_y, wall, trim, floor):
    _grad(c, skia.Rect(0, 0, w, floor_y), shade(rgb(wall), 1.03), shade(rgb(wall), 0.94))
    # perspective floor boards converging to a vanishing point above the frame centre
    _grad(c, skia.Rect(0, floor_y, w, h), rgb(floor), shade(rgb(floor), 0.86))
    vx, vy = w / 2, floor_y - h * 0.9
    for i in range(-6, 17):
        x = i * w / 10
        t = (h - floor_y) / (h - vy)
        c.drawLine(x + (vx - x) * 0 , h, x + (vx - x) * (1 - (floor_y - vy) / (h - vy)), floor_y,
                   _paint(shade(rgb(floor), 0.9), 3 * k))
    c.drawRect(skia.Rect(0, floor_y - 26 * k, w, floor_y), _paint(rgb(trim)))
    c.drawLine(0, floor_y - 26 * k, w, floor_y - 26 * k, _paint(INK, 5 * k))
    c.drawLine(0, floor_y, w, floor_y, _paint(INK, 6 * k))


def _furnish(c, setting, w, h, k, fy, rng, vertical):
    """Props along the back wall: big pieces at the edges so the middle stays clear for the cast."""
    L = lambda f: w * f  # noqa: E731
    wall_top = fy - 560 * k
    if setting == "office":
        clock(c, L(0.2 if not vertical else 0.25), wall_top + 40 * k, k)
        frame(c, L(0.3 if not vertical else 0.55), wall_top + 60 * k, k)
        window(c, L(0.6) if not vertical else L(0.08), wall_top - 20 * k, k, view=rng.choice(["brick", "sky"]))
        cabinet(c, L(0.02), fy + 40 * k, k)
        coat_rack(c, L(0.5), fy + 50 * k, k)
        desk(c, L(0.72) if not vertical else L(0.55), fy + 70 * k, k)
        plant(c, L(0.95), fy + 60 * k, k)
    elif setting == "home":
        frame(c, L(0.12), wall_top + 40 * k, k, art="art")
        frame(c, L(0.62), wall_top + 70 * k, k, 120, 90, art="art")
        window(c, L(0.34) if not vertical else L(0.55), wall_top - 10 * k, k, view="sky", blinds=False)
        couch(c, L(0.05), fy + 60 * k, k, rng.choice(["#5E81AC", "#B5503C", "#6FA36B"]))
        lamp(c, L(0.85), fy + 50 * k, k)
        plant(c, L(0.95), fy + 60 * k, k)
    elif setting == "kitchen":
        window(c, L(0.4), wall_top, k, w=260, h=200, view="sky", blinds=False)
        for i in range(4):
            _rect(c, L(0.02) + i * 140 * k, wall_top + 10 * k, L(0.02) + (i + 1) * 140 * k - 8 * k,
                  wall_top + 180 * k, rgb("#F4F1EA"), 5 * k)
        stove_fridge(c, L(0.62), fy + 60 * k, k)
        counter(c, L(0.0), L(0.36), fy + 60 * k, k, "#B98A60")
    elif setting == "lab":
        board(c, L(0.35), wall_top + 20 * k, k, color="#FBFBF8", rng=rng)
        clock(c, L(0.15), wall_top + 60 * k, k)
        counter(c, L(0.0), L(0.3), fy + 60 * k, k, "#DCE3E8", top="#3B4552")
        flasks(c, L(0.05), fy - 170 * k, k)
        machine(c, L(0.72), fy + 60 * k, k)
    elif setting == "store":
        shelf_unit(c, L(0.0), fy + 50 * k, k, rng)
        shelf_unit(c, L(0.7), fy + 50 * k, k, rng)
        counter(c, L(0.36), L(0.62), fy + 70 * k, k, "#C98E5A")
        _rect(c, L(0.44), fy - 300 * k, L(0.54), fy - 230 * k, rgb("#3B4552"), 5 * k, 6 * k)
    elif setting == "hospital":
        window(c, L(0.55), wall_top, k, view="sky")
        clock(c, L(0.3), wall_top + 50 * k, k)
        bed(c, L(0.02), fy + 70 * k, k)
        monitor_stand(c, L(0.88), fy + 60 * k, k)
        c.drawLine(L(0.0), wall_top + 260 * k, L(1), wall_top + 260 * k, _paint(rgb("#9CC9C3"), 14 * k))
    elif setting == "classroom":
        board(c, L(0.25), wall_top, k, w=700 if not vertical else 520, rng=rng)
        clock(c, L(0.12), wall_top + 40 * k, k)
        bookshelf(c, L(0.82), fy + 50 * k, k, rng)
        desk(c, L(0.0), fy + 70 * k, k, w=320, monitor=False)
    elif setting == "factory":
        pipes(c, w, fy, k)
        machine(c, L(0.0), fy + 60 * k, k)
        crates(c, L(0.75), fy + 60 * k, k, rng)
        for i in range(3):
            _rect(c, L(0.3) + i * 150 * k, fy - 60 * k, L(0.3) + i * 150 * k + 110 * k, fy - 20 * k,
                  rgb("#F2C14E"), 4 * k)
    elif setting == "courtroom":
        flag_bench(c, L(0.3), fy + 30 * k, k, 600 if not vertical else 420)
        for fx in (L(0.08), L(0.88)):
            c.drawLine(fx, fy + 40 * k, fx, wall_top, _paint(rgb("#C9A35B"), 12 * k))
        for i in range(6):
            c.drawLine(L(0.0) + i * w / 6, wall_top - 80 * k, L(0.0) + i * w / 6, fy - 26 * k,
                       _paint(shade(rgb("#A9865E"), 0.9), 6 * k))


def draw_backdrop(c: skia.Canvas, setting: str, w: int, h: int, seed: str) -> None:
    rng = random.Random(seed or setting)
    vertical = h > w
    k = (h / 1080) * (0.8 if vertical else 1.0)
    if vertical:
        k = w / 1080 * 0.95
    fy = h * (0.64 if not vertical else 0.62)
    if setting in INDOOR:
        wall, trim, floor = INDOOR[setting]
        _room(c, w, h, k, fy, wall, trim, floor)
        _furnish(c, setting, w, h, k, fy, rng, vertical)
        return
    if setting in ("space", "night_city"):
        _grad(c, skia.Rect(0, 0, w, h), rgb("#0E1630"), rgb("#2A3A6B"))
        for _ in range(160):
            c.drawCircle(rng.uniform(0, w), rng.uniform(0, fy), rng.uniform(1, 3.2) * k, _paint(0xDDFFFFFF))
        if setting == "space":
            _circ(c, w * 0.8, h * 0.2, min(w, h) * 0.14, rgb("#4F86C6"), 6 * k)
            p = skia.Path(); p.addCircle(w * 0.77, h * 0.18, min(w, h) * 0.05)
            c.drawPath(p, _paint(rgb("#6FBF73")))
            _grad(c, skia.Rect(0, fy, w, h), rgb("#C9CED6"), rgb("#9AA2AE"))
            for _ in range(9):
                cx, cy = rng.uniform(0, w), rng.uniform(fy + 30 * k, h)
                o = skia.Path(); o.addOval(skia.Rect(cx - 70 * k, cy - 18 * k, cx + 70 * k, cy + 18 * k))
                c.drawPath(o, _paint(rgb("#B0B7C2"))); c.drawPath(o, _paint(INK, 4 * k))
            c.drawLine(0, fy, w, fy, _paint(INK, 6 * k))
        else:
            x = 0.0
            while x < w:
                bw = rng.uniform(140, 260) * k
                building(c, x, x + bw - 10 * k, fy - rng.uniform(300, 640) * k, fy, k,
                         rng.choice(["#2B3657", "#33406A", "#28304C"]), random.Random(rng.random()))
                x += bw
            _grad(c, skia.Rect(0, fy, w, h), rgb("#3B4252"), rgb("#2B303B"))
            c.drawLine(0, fy, w, fy, _paint(INK, 6 * k))
            for lx in (w * 0.1, w * 0.9):
                streetlamp(c, lx, fy + 40 * k, k)
        return
    sky = {"desert": ("#7FC4E8", "#F6D9A8"), "snow": ("#B9D7EA", "#EEF5FA"), "beach": ("#7CC6EE", "#E8F6FC"),
           "castle": ("#A9C8E0", "#E9EEF2")}.get(setting, ("#8FCDEE", "#E3F3FA"))
    ground = {"desert": ("#E9B97A", "#D99A5B"), "snow": ("#FFFFFF", "#E3ECF3"), "beach": ("#F3DDA6", "#E8C984"),
              "city_street": ("#B5B9C0", "#8D929A"), "forest": ("#7DBA62", "#5E9A4C"),
              "castle": ("#8DA36E", "#6E8556")}.get(setting, ("#8CCB6E", "#6BAE52"))
    _grad(c, skia.Rect(0, 0, w, fy), rgb(sky[0]), rgb(sky[1]))
    for _ in range(3):
        _cloud(c, rng.uniform(0, w * 0.85), rng.uniform(h * 0.05, fy * 0.35), rng.uniform(0.8, 1.4) * k)
    if setting == "city_street":
        x = -20 * k
        while x < w:
            bw = rng.uniform(240, 380) * k
            building(c, x, x + bw - 14 * k, fy - rng.uniform(380, 620) * k, fy, k,
                     rng.choice(["#E7C9A9", "#C9D6E3", "#E3B9A0", "#D6D0C4", "#B9C9B0", "#F0DFB4"]),
                     random.Random(rng.random()), shop=rng.random() < 0.6)
            x += bw
        _rect(c, -10, fy, w + 10, fy + 60 * k, rgb("#D9D6D0"), 5 * k)
        _grad(c, skia.Rect(0, fy + 60 * k, w, h), rgb(ground[0]), rgb(ground[1]))
        for i in range(8):
            c.drawLine(i * w / 7, fy + 60 * k, i * w / 7 + 40 * k, h, _paint(rgb("#ECECEC"), 10 * k))
        for lx in (w * 0.08, w * 0.92):
            streetlamp(c, lx, fy + 30 * k, k)
        return
    if setting == "desert":
        _poly(c, [(0, fy), (w * 0.08, fy - 230 * k), (w * 0.3, fy - 240 * k), (w * 0.38, fy)], rgb("#C9714A"), 6 * k)
        _poly(c, [(w * 0.6, fy), (w * 0.68, fy - 180 * k), (w * 0.88, fy - 190 * k), (w, fy - 120 * k), (w, fy)],
              rgb("#B5603E"), 6 * k)
    elif setting == "castle":
        _rect(c, w * 0.15, fy - 420 * k, w * 0.85, fy, rgb("#A7A29A"), 6 * k)
        n = 12
        for i in range(n):
            x = w * 0.15 + i * (w * 0.7) / n
            _rect(c, x, fy - 460 * k, x + w * 0.7 / n * 0.55, fy - 418 * k, rgb("#A7A29A"), 5 * k)
        _rect(c, w * 0.45, fy - 230 * k, w * 0.55, fy, rgb("#5A4632"), 6 * k, 50 * k)
        for tx in (w * 0.12, w * 0.82):
            _rect(c, tx, fy - 560 * k, tx + w * 0.07, fy, rgb("#9C978F"), 6 * k)
            _poly(c, [(tx - 10 * k, fy - 560 * k), (tx + w * 0.035, fy - 700 * k), (tx + w * 0.07 + 10 * k, fy - 560 * k)],
                  rgb("#5B6E9A"), 6 * k)
    elif setting == "beach":
        _rect(c, -10, fy - 80 * k, w + 10, fy + 2, rgb("#4FA3D9"), 0)
        for i in range(6):
            c.drawLine(rng.uniform(0, w), fy - rng.uniform(20, 70) * k, rng.uniform(0, w), fy - 40 * k,
                       _paint(0x66FFFFFF, 5 * k))
    _grad(c, skia.Rect(0, fy, w, h), rgb(ground[0]), rgb(ground[1]))
    c.drawLine(0, fy, w, fy, _paint(INK, 6 * k))
    if setting == "outdoors_grass":
        house(c, w * (0.62 if not vertical else 0.5), fy + 10 * k, k)
        fence(c, 0, w * 0.45, fy + 30 * k, k)
        tree(c, w * 0.08, fy + 20 * k, k)
        tree(c, w * 0.95, fy + 30 * k, k)
    elif setting == "forest":
        for i in range(7):
            tree(c, rng.uniform(0, w), fy + rng.uniform(0, 40) * k, k * rng.uniform(0.8, 1.3),
                 rng.choice(["#4E9A5B", "#5FA463", "#3F8A4F"]), pine=rng.random() < 0.5)
    elif setting == "snow":
        for i in range(5):
            tree(c, rng.uniform(0, w), fy + rng.uniform(0, 30) * k, k * rng.uniform(0.9, 1.3), "#3F7F5F",
                 snowy=True, pine=True)
    elif setting == "desert":
        cactus(c, w * 0.12, fy + 40 * k, k)
        cactus(c, w * 0.9, fy + 20 * k, k * 0.8)
        rock(c, w * 0.75, fy + 50 * k, k)
    elif setting == "beach":
        um = w * 0.85
        c.drawLine(um, fy + 60 * k, um - 40 * k, fy - 200 * k, _paint(INK, 10 * k))
        _poly(c, [(um - 200 * k, fy - 160 * k), (um - 40 * k, fy - 260 * k), (um + 120 * k, fy - 180 * k)],
              rgb("#E5533D"), 6 * k)


def wall_sign(c: skia.Canvas, text: str, w: int, h: int, typeface) -> None:
    """A hanging paper sign with a red tab, carrying the scene's key words (like a price tag or headline)."""
    text = (text or "").upper().strip()[:22]
    if not text:
        return
    vertical = h > w
    size = (h * 0.042) if not vertical else (w * 0.05)
    font = skia.Font(typeface, size)
    tw = font.measureText(text)
    pad = size * 0.6
    sw, sh = tw + pad * 2 + size * 0.5, size * 1.8
    x = w * 0.97 - sw if not vertical else (w - sw) / 2
    y = h * 0.05 if not vertical else h * 0.085
    shadow = skia.Path(); shadow.addRRect(skia.RRect.MakeRectXY(skia.Rect(x + 6, y + 8, x + sw + 6, y + sh + 8), 6, 6))
    c.drawPath(shadow, _paint(0x33000000))
    _rect(c, x, y, x + sw, y + sh, rgb("#FBFAF5"), max(3, size * 0.12), 6)
    _rect(c, x, y, x + size * 0.5, y + sh, rgb("#E5533D"), max(3, size * 0.12), 6)
    c.drawString(text, x + size * 0.5 + pad, y + sh / 2 + size * 0.36, font, _paint(INK))
