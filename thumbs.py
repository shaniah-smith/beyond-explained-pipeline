"""Click-first thumbnails in the channel's own bean-cartoon style.

The formula (the one most big cartoon-explainer channels use): a dark, blurred cinematic room; one huge, panicked
character face with a glowing sticker outline; one glowing object the story turns on; and a single bold line on top,
white words + a red number or twist ("ONE CANDY BAR." / "$1 BILLION"). Everything is drawn in code, so it is free and
every thumbnail of the channel looks like the same show.

    thumbs.render(spec, look, out_path)
    spec = {"top": "ONE CANDY BAR.", "red": "INVENTED THIS", "prop": "candy", "glow": "#7CFF4F",
            "expression": "shocked", "setting": "kitchen"}
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Optional

import skia

import cast
import story

W, H = 1280, 720
GLOWS = ["#7CFF4F", "#FFD43B", "#4FD8FF", "#FF5BD1", "#FF8A3D"]
PROPS = {"money", "phone", "paper", "coffee", "briefcase", "magnifier", "food", "wrench", "box", "trophy", "laptop",
         "diamond", "candy", "radiation", "crown", "bolt", "clock", "question", "chart_down", "chart_up", "skull",
         "key", "rocket", "brain", "flame", "lock", "coin"}


def _p(color: int, stroke: float = 0) -> skia.Paint:
    p = skia.Paint(AntiAlias=True, Color=color)
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeJoin(skia.Paint.kRound_Join)
        p.setStrokeCap(skia.Paint.kRound_Cap)
    return p


def _fo(c: skia.Canvas, path: skia.Path, color: str, ow: float = 9) -> None:
    c.drawPath(path, _p(cast.rgb(color)))
    c.drawPath(path, _p(cast.INK, ow))


def _typeface() -> skia.Typeface:
    for name, weight in (("Montserrat", 900), ("Montserrat", 800), ("Arial Black", 900), ("Impact", 400)):
        tf = skia.Typeface.MakeFromName(name, skia.FontStyle(weight, 5, skia.FontStyle.kUpright_Slant))
        if tf is not None and tf.getFamilyName().lower().startswith(name.lower().split()[0]):
            return tf
    return story.sign_typeface()


# ---------------------------------------------------------------- background


def _background(setting: str, seed: str) -> skia.Image:
    """The scene's room, pushed back: darkened, cooled, blurred, with warm bokeh and a heavy vignette."""
    base = story.coded_background(setting or "office", (W, H), seed)
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    dim = skia.ColorFilters.Matrix([0.42, 0, 0, 0, 0.0, 0, 0.40, 0, 0, 0.0, 0, 0, 0.55, 0, 0.03, 0, 0, 0, 1, 0])
    paint = skia.Paint(ImageFilter=skia.ImageFilters.Blur(9, 9), ColorFilter=dim)
    c.drawImageRect(base, skia.Rect(-30, -30, W + 30, H + 30), skia.SamplingOptions(), paint)
    rng = random.Random(seed)
    for _ in range(26):  # out-of-focus lights
        x, y, r = rng.uniform(0, W), rng.uniform(0, H * 0.7), rng.uniform(10, 34)
        col = rng.choice([0x55FFC46B, 0x44FFE2A8, 0x33FF8F6B, 0x3399C8FF])
        c.drawCircle(x, y, r, skia.Paint(AntiAlias=True, Color=col,
                                         MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, r * 0.35)))
    vig = skia.GradientShader.MakeRadial((W * 0.45, H * 0.55), W * 0.78, [0x00000000, 0x22000000, 0xD0000000],
                                         [0.0, 0.55, 1.0])
    c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Shader=vig))
    return surf.makeImageSnapshot()


# ---------------------------------------------------------------- the hero object


def _burst(c: skia.Canvas, x: float, y: float, r: float, glow: int, seed: str) -> None:
    """Radial glow + light rays behind the object, so the eye lands on it."""
    soft = skia.GradientShader.MakeRadial((x, y), r * 2.2, [glow | 0xFF000000, glow & 0x88FFFFFF, glow & 0x00FFFFFF],
                                          [0.0, 0.35, 1.0])
    c.drawCircle(x, y, r * 2.2, skia.Paint(Shader=soft))
    rng = random.Random(seed + "rays")
    for i in range(14):
        a = i / 14 * math.tau + rng.uniform(-0.12, 0.12)
        length = r * rng.uniform(1.5, 2.4)
        ray = skia.Path()
        ray.moveTo(x, y)
        ray.lineTo(x + math.cos(a - 0.05) * length, y + math.sin(a - 0.05) * length)
        ray.lineTo(x + math.cos(a + 0.05) * length, y + math.sin(a + 0.05) * length)
        ray.close()
        c.drawPath(ray, skia.Paint(AntiAlias=True, Color=glow & 0xAAFFFFFF,
                                   MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 4)))
    for _ in range(10):  # sparks
        a, d = rng.uniform(0, math.tau), rng.uniform(r * 0.9, r * 1.7)
        c.drawCircle(x + math.cos(a) * d, y + math.sin(a) * d, rng.uniform(3, 7), _p(0xFFFFFFFF))


def _rr(x0, y0, x1, y1, r) -> skia.Path:
    p = skia.Path()
    p.addRRect(skia.RRect.MakeRectXY(skia.Rect(x0, y0, x1, y1), r, r))
    return p


def _star_path(n: int, r1: float, r2: float, rot: float = -math.pi / 2) -> skia.Path:
    p = skia.Path()
    for i in range(n * 2):
        r = r1 if i % 2 == 0 else r2
        a = rot + i * math.pi / n
        (p.moveTo if i == 0 else p.lineTo)(math.cos(a) * r, math.sin(a) * r)
    p.close()
    return p


def draw_object(c: skia.Canvas, prop: str, x: float, y: float, size: float) -> None:
    """A big hero object centred on (x, y), about `size` px across."""
    c.save()
    c.translate(x, y)
    k = size / 200
    c.scale(k, k)
    if prop == "diamond":
        p = skia.Path(); p.moveTo(-90, -40); p.lineTo(-50, -85); p.lineTo(50, -85); p.lineTo(90, -40)
        p.lineTo(0, 90); p.close()
        _fo(c, p, "#BDF3FF")
        for a, b in (((-90, -40), (90, -40)), ((-50, -85), (-25, -40)), ((50, -85), (25, -40)),
                     ((-25, -40), (0, 90)), ((25, -40), (0, 90))):
            c.drawLine(*a, *b, _p(cast.INK, 5))
    elif prop == "candy":
        _fo(c, _rr(-95, -40, 95, 40, 10), "#6B3B22")
        _fo(c, _rr(-60, -48, 95, 48, 8), "#C0392B")
        f = skia.Font(_typeface(), 30)
        c.drawString("CANDY", -45, 11, f, _p(0xFFFFFFFF))
    elif prop == "radiation":
        c.drawCircle(0, 0, 95, _p(cast.rgb("#FFD43B"))); c.drawCircle(0, 0, 95, _p(cast.INK, 9))
        for i in range(3):
            p = skia.Path(); p.moveTo(0, 0)
            p.arcTo(skia.Rect(-80, -80, 80, 80), -90 + i * 120 - 30, 60, False); p.close()
            c.drawPath(p, _p(cast.INK))
        c.drawCircle(0, 0, 22, _p(cast.rgb("#FFD43B"))); c.drawCircle(0, 0, 14, _p(cast.INK))
    elif prop == "crown":
        p = skia.Path(); p.moveTo(-95, 60); p.lineTo(-95, -50); p.lineTo(-45, 0); p.lineTo(0, -80); p.lineTo(45, 0)
        p.lineTo(95, -50); p.lineTo(95, 60); p.close()
        _fo(c, p, "#F2C14E")
        for gx in (-50, 0, 50):
            _fo(c, _rr(gx - 12, 18, gx + 12, 42, 12), "#E5533D", 5)
    elif prop == "bolt":
        p = skia.Path(); p.moveTo(20, -100); p.lineTo(-60, 15); p.lineTo(-5, 15); p.lineTo(-25, 100)
        p.lineTo(60, -20); p.lineTo(5, -20); p.close()
        _fo(c, p, "#FFE66B")
    elif prop == "clock":
        c.drawCircle(0, 0, 92, _p(0xFFFFFFFF)); c.drawCircle(0, 0, 92, _p(cast.INK, 10))
        for i in range(12):
            a = i / 12 * math.tau
            c.drawLine(math.cos(a) * 72, math.sin(a) * 72, math.cos(a) * 82, math.sin(a) * 82, _p(cast.INK, 6))
        c.drawLine(0, 0, 0, -60, _p(cast.INK, 10)); c.drawLine(0, 0, 42, 18, _p(cast.rgb("#E5533D"), 8))
    elif prop == "question":
        f = skia.Font(_typeface(), 230)
        c.drawString("?", -60, 80, f, _p(cast.INK, 22)); c.drawString("?", -60, 80, f, _p(cast.rgb("#FFD43B")))
    elif prop in ("chart_down", "chart_up"):
        _fo(c, _rr(-100, -85, 100, 85, 14), "#F4F1EA")
        pts = [(-75, -50), (-30, -10), (5, -35), (70, 55)] if prop == "chart_down" else \
              [(-75, 55), (-30, 10), (5, 30), (70, -55)]
        col = cast.rgb("#E5533D") if prop == "chart_down" else cast.rgb("#3DBA5B")
        path = skia.Path(); path.moveTo(*pts[0])
        for pt in pts[1:]:
            path.lineTo(*pt)
        c.drawPath(path, _p(col, 16))
    elif prop == "skull":
        _fo(c, _rr(-80, -95, 80, 50, 75), "#F4F1EA")
        _fo(c, _rr(-45, 30, 45, 90, 14), "#F4F1EA")
        c.drawCircle(-32, -20, 24, _p(cast.INK)); c.drawCircle(32, -20, 24, _p(cast.INK))
    elif prop == "key":
        c.drawCircle(-50, 0, 45, _p(cast.rgb("#F2C14E"))); c.drawCircle(-50, 0, 45, _p(cast.INK, 9))
        c.drawCircle(-50, 0, 16, _p(cast.INK))
        _fo(c, _rr(-8, -14, 100, 14, 6), "#F2C14E", 7)
        _fo(c, _rr(60, 10, 76, 40, 3), "#F2C14E", 6)
    elif prop == "rocket":
        p = skia.Path(); p.moveTo(0, -100); p.quadTo(55, -40, 40, 60); p.lineTo(-40, 60); p.quadTo(-55, -40, 0, -100)
        p.close(); _fo(c, p, "#F4F1EA")
        c.drawCircle(0, -20, 20, _p(cast.rgb("#4FA3E6"))); c.drawCircle(0, -20, 20, _p(cast.INK, 7))
        fl = skia.Path(); fl.moveTo(-25, 60); fl.lineTo(0, 110); fl.lineTo(25, 60); fl.close(); _fo(c, fl, "#FF8A3D", 6)
    elif prop == "brain":
        lobes = skia.Path()
        for bx, by, br in ((-55, -30, 52), (0, -48, 55), (55, -30, 52), (-62, 22, 45), (62, 22, 45), (-20, 30, 48),
                           (22, 30, 48)):
            lobes.addCircle(bx, by, br)
        shape = lobes
        for extra in ((-30, -10, 55), (30, -10, 55)):
            e = skia.Path(); e.addCircle(*extra)
            shape = skia.Op(shape, e, skia.PathOp.kUnion_PathOp) or shape
        _fo(c, shape, "#F7A8C0")
        fold = _p(cast.rgb("#C2577E"), 7)
        c.drawLine(0, -95, 0, 70, fold)
        for path_pts in (((-80, -35), (-55, -10), (-75, 15)), ((-35, -70), (-20, -40), (-40, -15)),
                         ((80, -35), (55, -10), (75, 15)), ((35, -70), (20, -40), (40, -15)),
                         ((-45, 40), (-25, 25), (-10, 50)), ((45, 40), (25, 25), (10, 50))):
            q = skia.Path(); q.moveTo(*path_pts[0]); q.quadTo(*path_pts[1], *path_pts[2])
            c.drawPath(q, fold)
    elif prop == "flame":
        p = skia.Path(); p.moveTo(0, -100); p.cubicTo(70, -30, 90, 40, 0, 95); p.cubicTo(-90, 40, -60, -30, 0, -100)
        p.close(); _fo(c, p, "#FF8A3D")
        q = skia.Path(); q.moveTo(0, -20); q.cubicTo(35, 15, 40, 60, 0, 80); q.cubicTo(-40, 60, -35, 15, 0, -20)
        q.close(); c.drawPath(q, _p(cast.rgb("#FFE66B")))
    elif prop == "lock":
        c.drawPath(_rr(-55, -100, 55, 10, 55), _p(cast.INK, 26))
        c.drawPath(_rr(-55, -100, 55, 10, 55), _p(cast.rgb("#B9C0C8"), 12))
        _fo(c, _rr(-85, -20, 85, 95, 16), "#F2C14E")
    elif prop == "coin":
        c.drawCircle(0, 0, 92, _p(cast.rgb("#F2C14E"))); c.drawCircle(0, 0, 92, _p(cast.INK, 9))
        c.drawCircle(0, 0, 66, _p(cast.rgb("#C9962E"), 6))
        f = skia.Font(_typeface(), 110)
        c.drawString("$", -32, 38, f, _p(cast.rgb("#8A6420")))
    else:  # one of the cast's hand props, drawn big
        c.scale(1.9, 1.9)
        cast.draw_prop(c, prop if prop in PROPS else "money", -80, 60)
    c.restore()


# ---------------------------------------------------------------- the character


def _character_layer(look: cast.Look, expression: str, facing: int) -> skia.Image:
    """Head-and-shoulders close-up: the face takes up about half the frame height."""
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(skia.ColorTRANSPARENT)
    height = 1380
    s = height / 1000
    hx, hy = W * 0.29, H * 0.6
    pose = cast.Pose(expression=expression, arms="cheer" if expression == "shocked" else "shrug", facing=facing)
    cast.draw_character(c, look, pose, hx, hy + 870 * s, height)
    if expression in ("shocked", "worried", "sad"):  # big sweat drop
        dx = hx - facing * 175 * s
        dy = hy - 150 * s
        d = skia.Path()
        d.moveTo(dx, dy - 55); d.quadTo(dx - 38, dy + 15, dx, dy + 34); d.quadTo(dx + 38, dy + 15, dx, dy - 55)
        c.drawPath(d, _p(cast.rgb("#8FD3F4"))); c.drawPath(d, _p(cast.INK, 7))
        c.drawCircle(dx - 8, dy + 6, 7, _p(0xCCFFFFFF))
    return surf.makeImageSnapshot()


def _sticker(c: skia.Canvas, layer: skia.Image, glow: int) -> None:
    """Glowing outline around the character (dilate the silhouette, tint it, blur a copy for the halo)."""
    tint = skia.ColorFilters.Blend(glow, skia.BlendMode.kSrcIn)
    halo = skia.ImageFilters.Blur(18, 18, skia.TileMode.kDecal, skia.ImageFilters.ColorFilter(tint, skia.ImageFilters.Dilate(14, 14)))
    edge = skia.ImageFilters.ColorFilter(tint, skia.ImageFilters.Dilate(9, 9))
    c.drawImage(layer, 0, 0, skia.SamplingOptions(), skia.Paint(ImageFilter=halo))
    c.drawImage(layer, 0, 0, skia.SamplingOptions(), skia.Paint(ImageFilter=edge))
    c.drawImage(layer, 0, 0)


# ---------------------------------------------------------------- the headline


def _headline(c: skia.Canvas, top: str, red: str) -> None:
    """White words, then the red payoff, on one line across the top; two lines (white over red) if it won't fit big.
    Thick black outline + drop shadow so it reads at phone size."""
    top, red = (top or "").upper().strip(), (red or "").upper().strip()
    tf = _typeface()
    gap = 26 if top and red else 0

    def fit(texts, max_size, min_size):
        size = max_size
        while size > min_size:
            f = skia.Font(tf, size)
            if sum(f.measureText(t) for t in texts) + gap * (len(texts) - 1) <= W - 90:
                return size
            size -= 4
        return 0

    size = fit([top, red], 118, 76)
    lines = [[(top, 0xFFFFFFFF), (red, cast.rgb("#FF3B30"))]] if size else \
        [[(top, 0xFFFFFFFF)], [(red, cast.rgb("#FF3B30"))]]
    if not size:
        size = min(fit([top], 100, 40) or 40, fit([red], 100, 40) or 40)
    f = skia.Font(tf, size)
    y = 30 + size * 0.86
    for line in lines:
        line = [(t, col) for t, col in line if t]
        x = (W - (sum(f.measureText(t) for t, _ in line) + gap * (len(line) - 1))) / 2
        for text, col in line:
            shadow = skia.Paint(AntiAlias=True, Color=0xAA000000,
                                MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 8))
            c.drawString(text, x + 6, y + 8, f, shadow)
            c.drawString(text, x, y, f, _p(0xFF000000, size * 0.16))
            c.drawString(text, x, y, f, _p(col))
            x += f.measureText(text) + gap
        y += size * 1.0


# ---------------------------------------------------------------- entry point


def render(spec: dict, look: Optional[cast.Look], out: Path, seed: str = "") -> Path:
    seed = seed or (spec.get("top", "") + spec.get("red", ""))
    glow = cast.rgb(spec.get("glow") or GLOWS[sum(map(ord, seed)) % len(GLOWS)])
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.drawImage(_background(spec.get("setting") or "office", seed), 0, 0)
    ox, oy = W * 0.74, H * 0.58
    _burst(c, ox, oy, 175, glow, seed)
    layer = _character_layer(look or cast.Look(), spec.get("expression") or "shocked", 1)
    _sticker(c, layer, glow)
    c.save()
    c.rotate(-8, ox, oy)
    draw_object(c, spec.get("prop") or "question", ox, oy, 360)
    c.restore()
    _headline(c, spec.get("top", ""), spec.get("red", ""))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img = surf.makeImageSnapshot()
    data = img.encodeToData(skia.EncodedImageFormat.kJPEG, 90)
    out.write_bytes(bytes(data))
    return out
