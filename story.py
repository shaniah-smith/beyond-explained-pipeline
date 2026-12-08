"""Story scenes: a background (free FLUX image or a coded backdrop) with the vector cast acting on top, filmed
with hard-cut camera shots, rendered frame by frame and piped straight into ffmpeg.
"""

from __future__ import annotations

import base64
import logging
import math
import random
import subprocess
from pathlib import Path
from typing import Any, Optional

import skia

import cast
import scenery
from cast import Look, Pose, _paint, rgb, shade

log = logging.getLogger("pipeline")

POSES = list(cast.ARM_POSES)
EXPRESSIONS = ["neutral", "happy", "talk", "shocked", "worried", "angry", "smug", "sad", "thinking"]
OUTFITS = ["shirt", "suit", "scrubs", "apron", "vest", "labcoat", "astronaut", "hoodie", "uniform"]
HAIRS = ["short", "curly", "bun", "long", "bald", "ponytail", "spiky"]
HATS = ["none", "hardhat", "cap", "flatcap", "helmet"]
SETTINGS = ["outdoors_grass", "desert", "city_street", "snow", "beach", "forest", "office", "home", "kitchen",
            "lab", "store", "hospital", "classroom", "factory", "space", "night_city", "castle", "courtroom"]
POSITIONS = {"far_left": 0.16, "left": 0.3, "center": 0.5, "right": 0.7, "far_right": 0.84}

BACKGROUND_STYLE = ("flat 2D cartoon background illustration for an animated explainer video, clean bold dark "
                    "outlines, flat soft colors with light cel shading, simple readable shapes, warm lighting, wide "
                    "establishing view with open empty floor space in the lower third, no people, no characters, "
                    "no animals, no text, no letters, no logos")


# --------------------------------------------------------------------------------------
# Cast definitions from the script
# --------------------------------------------------------------------------------------


def look_from(d: dict) -> Look:
    def pick(v, options, default):
        v = (v or "").strip().lower()
        return v if v in options else default

    def color(v, default):
        v = (v or "").strip()
        return v if v.startswith("#") and len(v) == 7 else default

    hat = pick(d.get("hat"), HATS, "none")
    return Look(
        skin=pick(d.get("skin"), cast.SKIN, "fair"),
        hair=pick(d.get("hair"), HAIRS, "short"),
        hair_color=pick(d.get("hair_color"), cast.HAIR, "brown"),
        beard=bool(d.get("beard")),
        glasses=bool(d.get("glasses")),
        outfit=pick(d.get("outfit"), OUTFITS, "shirt"),
        top=color(d.get("top"), "#4C7BD9"),
        bottom=color(d.get("bottom"), "#36404F"),
        hat=None if hat == "none" else hat,
    )


# --------------------------------------------------------------------------------------
# Backgrounds
# --------------------------------------------------------------------------------------


def flux_background(prompt: str, out: Path, account: str, token: str, steps: int = 6) -> Optional[Path]:
    """Cloudflare Workers AI FLUX.1 schnell (free daily allowance). Returns None on any failure."""
    import requests

    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    for attempt in range(3):
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {token}"},
                              json={"prompt": f"{prompt}. {BACKGROUND_STYLE}", "steps": steps}, timeout=120)
            if r.status_code == 200:
                data = r.json()
                img = (data.get("result") or {}).get("image")
                if img:
                    out.write_bytes(base64.b64decode(img))
                    return out
            log.warning("FLUX background HTTP %s: %s", r.status_code, r.text[:160])
            if r.status_code in (401, 403):
                return None
        except Exception as exc:  # noqa: BLE001
            log.warning("FLUX background failed (attempt %d): %s", attempt + 1, exc)
    return None


def _grad(c: skia.Canvas, rect: skia.Rect, top: int, bot: int) -> None:
    shader = skia.GradientShader.MakeLinear([(rect.left(), rect.top()), (rect.left(), rect.bottom())], [top, bot])
    c.drawRect(rect, skia.Paint(Shader=shader))


def _poly(c: skia.Canvas, pts, color: int, ow: float = 6) -> None:
    path = skia.Path()
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    path.close()
    c.drawPath(path, _paint(color))
    if ow:
        c.drawPath(path, _paint(cast.INK, ow))


def _box(c, x0, y0, x1, y1, color, ow=6, r=0):
    path = skia.Path()
    path.addRRect(skia.RRect.MakeRectXY(skia.Rect(x0, y0, x1, y1), r, r))
    c.drawPath(path, _paint(color))
    if ow:
        c.drawPath(path, _paint(cast.INK, ow))


def _cloud(c, x, y, s):
    path = skia.Path()
    for dx, dy, r in ((0, 0, 40), (45, -18, 52), (95, 0, 42), (48, 14, 44)):
        path.addCircle(x + dx * s, y + dy * s, r * s)
    path = skia.Op(path, skia.Path(), skia.PathOp.kUnion_PathOp) or path
    c.drawPath(path, _paint(0xFFFFFFFF))
    c.drawPath(path, _paint(0x33000000, 4))


OUTDOOR = {  # sky top, sky bottom, ground top, ground bottom
    "outdoors_grass": ("#8FCDEE", "#E3F3FA", "#8CCB6E", "#6BAE52"),
    "desert": ("#7FC4E8", "#F6D9A8", "#E9B97A", "#D99A5B"),
    "city_street": ("#9FCBE8", "#E6F0F6", "#9A9EA6", "#7D828B"),
    "snow": ("#B9D7EA", "#EEF5FA", "#FFFFFF", "#E3ECF3"),
    "beach": ("#7CC6EE", "#E8F6FC", "#F3DDA6", "#E8C984"),
    "forest": ("#9CCFE4", "#E2F1E9", "#6FA85A", "#4E8A44"),
    "castle": ("#A9C8E0", "#E9EEF2", "#8DA36E", "#6E8556"),
}
INDOOR = {  # wall, wall trim, floor
    "office": ("#E9E2D3", "#C9BFA9", "#8C7B6B"),
    "home": ("#F1D9C2", "#D7B999", "#A0785A"),
    "kitchen": ("#E3EEE8", "#BFD3C8", "#C9C2B6"),
    "lab": ("#E4ECF2", "#BCCAD6", "#A9B3BC"),
    "store": ("#F4E6C8", "#D9C59B", "#B9A27A"),
    "hospital": ("#E3F0EE", "#B9D6D2", "#C7D1D0"),
    "classroom": ("#F0E3C4", "#D3C196", "#A58A62"),
    "factory": ("#C9CED3", "#9EA6AE", "#6F757C"),
    "courtroom": ("#D9C2A3", "#A9865E", "#7A5A3C"),
}


def coded_background(setting: str, size: tuple[int, int], seed: str) -> skia.Image:
    """Furnished cartoon backdrop drawn in code: the free fallback when no FLUX token is set."""
    w, h = size
    surf = skia.Surface(w, h)
    scenery.draw_backdrop(surf.getCanvas(), setting if setting in SETTINGS else "outdoors_grass", w, h, seed)
    return surf.makeImageSnapshot()


_TYPEFACE = None


def sign_typeface():
    global _TYPEFACE
    if _TYPEFACE is None:
        for name in ("Montserrat", "Arial Black", "DejaVu Sans", "Helvetica"):
            tf = skia.Typeface(name, skia.FontStyle.Bold())
            if tf is not None and tf.getFamilyName().lower().startswith(name.lower().split()[0]):
                _TYPEFACE = tf
                break
        _TYPEFACE = _TYPEFACE or skia.Typeface("", skia.FontStyle.Bold())
    return _TYPEFACE


def load_background(path: Optional[Path], setting: str, size: tuple[int, int], seed: str) -> skia.Image:
    if path and Path(path).exists():
        img = skia.Image.open(str(path))
        if img is not None:
            return img
    return coded_background(setting, size, seed)


# --------------------------------------------------------------------------------------
# Scene animation
# --------------------------------------------------------------------------------------


def _cover_rect(img_w: int, img_h: int, w: int, h: int) -> skia.Rect:
    """Source rect that crops the image to the frame's aspect ratio (like CSS object-fit: cover)."""
    scale = max(w / img_w, h / img_h)
    sw, sh = w / scale, h / scale
    return skia.Rect.MakeXYWH((img_w - sw) / 2, (img_h - sh) / 2, sw, sh)


def _shots(n: int, shots: int, focus: list[tuple[float, float]], index: int, vertical: bool = False) -> list[tuple[int, int, tuple]]:
    """Plan hard-cut shots: wide first, then close-ups on the actors (zoom, fx, fy start/end)."""
    out = []
    bounds = [round(n * (k + 1) / shots) for k in range(shots)]
    a = 0
    for k, b in enumerate(bounds):
        if k == 0:
            cam = (1.0, 1.06, 0.5, 0.5, 0.5, 0.5)
        else:
            fx, fy = focus[(index + k) % len(focus)] if focus else (0.5, 0.45)
            z = (1.45 if k % 2 else 1.25) if not vertical else (1.22 if k % 2 else 1.12)
            cam = (z, z + 0.06, fx, fx + 0.01, fy, fy)
        out.append((a, b, cam))
        a = b
    return out


def actor_state(actor: dict) -> tuple[str, str, str]:
    expr = (actor.get("expression") or "neutral").lower()
    arms = (actor.get("pose") or "idle").lower()
    return (expr if expr in EXPRESSIONS else "neutral", arms if arms in cast.ARM_POSES else "idle",
            (actor.get("prop") or "none").lower())


def placements(scene: dict, cast_looks: dict, vertical: bool, index: int) -> list[tuple[dict, float, int]]:
    """Who stands where in a scene: (actor, x as a fraction of the width, facing 1 = right / -1 = left)."""
    actors = [a for a in (scene.get("actors") or []) if a.get("name", "").lower() in cast_looks][:3]
    if not actors and cast_looks:  # always show someone
        first = next(iter(cast_looks))
        actors = [{"name": first, "pose": "idle", "expression": "neutral", "position": "center"}]
    used: set[float] = set()
    placed = []
    for a in actors:
        x = POSITIONS.get((a.get("position") or "center").lower(), 0.5)
        if vertical:  # narrow frame: spread actors out so arms don't collide
            x = min(0.8, max(0.2, 0.5 + (x - 0.5) * 1.3))
        while x in used:
            x = round(min(0.84, x + 0.2) if x < 0.84 else 0.16, 3)
        used.add(x)
        placed.append((a, x))
    out = []
    for a, x in placed:
        facing = 1 if x < 0.5 else -1
        if len(placed) == 1:
            facing = 1 if (index % 2 == 0) else -1
        out.append((a, x, facing))
    return out


_sprite_cache: dict[str, tuple[skia.Image, dict]] = {}


def draw_sprite(c: skia.Canvas, path: str, x: float, feet: float, height: float) -> None:
    """Draw a 3D-rendered character sprite with its feet at (x, feet), `height` pixels from feet to head top."""
    if path not in _sprite_cache:
        import json as _json
        img = skia.Image.open(path)
        meta = _json.loads(Path(path + ".json").read_text())
        _sprite_cache[path] = (img, meta)
    img, meta = _sprite_cache[path]
    fx, fy = meta["feet"]
    top = meta["top"][1]
    k = height / max(1.0, fy - top)
    dst = skia.Rect(x - fx * k, feet - fy * k, x + (img.width() - fx) * k, feet + (img.height() - fy) * k)
    c.drawImageRect(img, skia.Rect(0, 0, img.width(), img.height()), dst,
                    skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear), skia.Paint(AntiAlias=True))


def animate_scene(scene: dict, cast_looks: dict[str, Look], background: Optional[Path], size: tuple[int, int],
                  duration: float, fps: int, out: Path, words: list[Any], index: int = 0,
                  ffmpeg: str = "ffmpeg", framing: Optional[tuple[float, float]] = None) -> Path:
    w, h = size
    vertical = h > w
    # seed on the place description so every scene in the same location gets the identical room
    if scene.get("_set3d") and Path(scene["_set3d"]).exists():
        background = Path(scene["_set3d"])
    bg = load_background(background, scene.get("setting", ""), size, scene.get("background") or scene.get("setting", ""))
    indoor = scene.get("setting", "") in scenery.INDOOR
    sign = (scene.get("card_text") or "").strip() if indoor and scene.get("sign", True) else ""
    popup = (scene.get("popup") or "").strip().upper()[:18]
    if popup and vertical:
        sign = ""  # one big graphic at a time on the narrow screen
    slam_at = 0.08  # lands with the scene-cut bass hit
    src = _cover_rect(bg.width(), bg.height(), w, h)
    n = max(1, round(duration * fps))
    floor = h * (0.93 if not vertical else 0.78)
    char_h = h * (0.64 if not vertical else 0.41)
    if framing:  # (floor, character height) as fractions of frame height, e.g. a big waist-up thumbnail
        floor, char_h = h * framing[0], h * framing[1]
    placed = [(a, x) for a, x, _ in placements(scene, cast_looks, vertical, index)]
    facings = {a["name"].lower(): f for a, _, f in placements(scene, cast_looks, vertical, index)}
    sprites = scene.get("_sprites3d") or {}
    speaker = (scene.get("speaker") or "").lower()
    rng = random.Random(scene.get("narration", ""))
    phases = {a["name"].lower(): rng.uniform(0, 3) for a, _ in placed}
    focus = [(x, (floor - char_h * (0.62 if not vertical else 0.38)) / h) for _, x in placed]
    shots = _shots(n, max(1, min(4, round(duration / 2.8))) if duration > 3.6 else 1, focus, index, vertical)
    word_spans = [(wd.start, wd.end) for wd in words]

    def talking(t: float) -> float:
        for s0, s1 in word_spans:
            if s0 <= t <= s1:
                return 0.35 + 0.65 * abs(math.sin(t * 2 * math.pi * 4.5))
        return 0.0

    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "-", "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-an", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    # explicit RGBA: skia's native order is BGRA on Linux, which would swap red and blue in the video
    surf = skia.Surface.MakeRaster(skia.ImageInfo.Make(w, h, skia.ColorType.kRGBA_8888_ColorType,
                                                       skia.AlphaType.kPremul_AlphaType))
    canvas = surf.getCanvas()
    paint_img = skia.Paint(AntiAlias=True)
    sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
    try:
        for i in range(n):
            t = i / fps
            a, b, (z0, z1, fx0, fx1, fy0, fy1) = next(s for s in shots if s[0] <= i < s[1] or s is shots[-1])
            p = (i - a) / max(1, b - a)
            z = z0 + (z1 - z0) * p
            fx = fx0 + (fx1 - fx0) * p
            fy = fy0 + (fy1 - fy0) * p
            canvas.save()
            if popup and slam_at <= t < slam_at + 0.3:  # screen shake as the pop-up lands
                amp = (1 - (t - slam_at) / 0.3) * h * 0.012
                canvas.translate(math.sin(t * 95) * amp, math.cos(t * 77) * amp)
            # camera: zoom about the focus point, clamped so we never show outside the frame
            cx = min(max(fx * w, w / (2 * z)), w - w / (2 * z))
            cy = min(max(fy * h, h / (2 * z)), h - h / (2 * z))
            canvas.translate(w / 2, h / 2)
            canvas.scale(z, z)
            canvas.translate(-cx, -cy)
            canvas.drawImageRect(bg, src, skia.Rect(0, 0, w, h), sampling, paint_img)
            if sign:
                scenery.wall_sign(canvas, sign, w, h, sign_typeface())
            # soft ground shadow + characters (moving "on twos" like hand animation)
            tq = math.floor(t * 12) / 12
            for actor, x in placed:
                name = actor["name"].lower()
                look = cast_looks[name]
                facing = facings[name]
                expr, arms, prop = actor_state(actor)
                ph = phases.get(name, 0)
                blink = ((t + ph) % 3.4) < 0.12
                mouth = talking(t) if name == speaker else 0.0
                bob = math.sin((tq + ph) * 2 * math.pi / 1.6) * char_h * 0.006
                pop = 1.0
                if t < 0.25 and index == 0:
                    pop = 0.9 + 0.1 * (t / 0.25)
                sh = skia.Path()
                sh.addOval(skia.Rect(x * w - char_h * 0.17, floor - char_h * 0.02, x * w + char_h * 0.17,
                                     floor + char_h * 0.025))
                canvas.drawPath(sh, _paint(0x33000000))
                sp = sprites.get(name)
                if sp:  # 3D render: swap the closed / talking / blinking frames
                    key = "open" if mouth > 0.5 else ("blink" if blink else "closed")
                    draw_sprite(canvas, sp.get(key) or sp["closed"], x * w, floor + bob, char_h * pop)
                else:
                    cast.draw_character(canvas, look, Pose(expr if mouth == 0 or expr != "neutral" else "talk",
                                                           arms, facing, blink, mouth, prop),
                                        x * w, floor + bob, char_h * pop)
                draw_emote(canvas, expr, x * w, floor + bob, char_h * pop, facing, t)
            canvas.restore()
            if popup and t >= slam_at:
                draw_popup(canvas, popup, w, h, min(1.0, (t - slam_at) / 0.16), t)
            img = surf.makeImageSnapshot()
            proc.stdin.write(img.toarray(colorType=skia.ColorType.kRGBA_8888_ColorType).tobytes())
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed rendering story scene {out.name} (exit {rc})")
    return out


def _outlined_text(c, text, x, y, font, fill, stroke, sw):
    o = skia.Paint(AntiAlias=True, Color=stroke, Style=skia.Paint.kStroke_Style, StrokeWidth=sw,
                   StrokeJoin=skia.Paint.kRound_Join)
    c.drawString(text, x, y, font, o)
    c.drawString(text, x, y, font, skia.Paint(AntiAlias=True, Color=fill))


def draw_emote(c: skia.Canvas, expr: str, x: float, feet: float, height: float, facing: int, t: float) -> None:
    """Reaction marks above the head: ! when shocked, ? when thinking, a sweat drop when worried, steam when angry."""
    k = height / 1000
    pop = min(1.0, t / 0.22)
    scale = pop * (1 + 0.25 * math.sin(pop * math.pi))  # quick overshoot
    if scale <= 0:
        return
    hx, hy = x + facing * 150 * k, feet - 1120 * k + math.sin(t * 6) * 6 * k
    c.save()
    c.translate(hx, hy)
    c.scale(scale, scale)
    if expr in ("shocked", "thinking"):
        mark, col = ("!", cast.rgb("#E5533D")) if expr == "shocked" else ("?", cast.rgb("#3B7DD8"))
        font = skia.Font(sign_typeface(), 200 * k)
        tw = font.measureText(mark)
        _outlined_text(c, mark, -tw / 2, 70 * k, font, col, 0xFFFFFFFF, 26 * k)
        o = skia.Paint(AntiAlias=True, Color=cast.INK, Style=skia.Paint.kStroke_Style, StrokeWidth=7 * k)
        c.drawString(mark, -tw / 2, 70 * k, font, o)
    elif expr == "worried":
        d = skia.Path()
        d.moveTo(-facing * 60 * k, 60 * k)
        d.quadTo(-facing * 100 * k, 140 * k, -facing * 60 * k, 160 * k)
        d.quadTo(-facing * 20 * k, 140 * k, -facing * 60 * k, 60 * k)
        c.drawPath(d, _paint(cast.rgb("#8FD3F4"))); c.drawPath(d, _paint(cast.INK, 6 * k))
    elif expr == "angry":
        for i, (dx, dy) in enumerate(((-90, 40), (90, 20))):
            r = (40 + 10 * math.sin(t * 8 + i)) * k
            c.drawCircle(dx * k, dy * k - (t * 60 % 40) * k, r, _paint(0xCCFFFFFF))
            c.drawCircle(dx * k, dy * k - (t * 60 % 40) * k, r, _paint(cast.INK, 6 * k))
    c.restore()


def draw_popup(c: skia.Canvas, text: str, w: int, h: int, p: float, t: float) -> None:
    """Big slam-in graphic for reveals ("$50,000,000", "BANKRUPT"): tilted yellow badge with a heavy outline."""
    vertical = h > w
    size = (h * 0.11) if not vertical else (w * 0.13)
    font = skia.Font(sign_typeface(), size)
    tw = font.measureText(text)
    max_w = w * 0.8
    if tw > max_w:
        size *= max_w / tw
        font = skia.Font(sign_typeface(), size)
        tw = font.measureText(text)
    cx, cy = w / 2, h * (0.14 if not vertical else 0.155)
    scale = 1 + 1.4 * (1 - p) ** 2
    bw, bh = tw + size * 0.9, size * 1.45
    ow = max(6, size * 0.09)
    c.save()
    c.translate(cx, cy)
    c.rotate(-4 + math.sin(t * 2.2) * 0.8)
    c.scale(scale, scale)
    alpha = int(255 * min(1.0, p * 1.5))
    shadow = skia.Path(); shadow.addRRect(skia.RRect.MakeRectXY(skia.Rect(-bw / 2 + ow, -bh / 2 + ow * 1.6,
                                                                          bw / 2 + ow, bh / 2 + ow * 1.6), 18, 18))
    c.drawPath(shadow, _paint((alpha // 3) << 24))
    badge = skia.Path(); badge.addRRect(skia.RRect.MakeRectXY(skia.Rect(-bw / 2, -bh / 2, bw / 2, bh / 2), 18, 18))
    c.drawPath(badge, _paint((alpha << 24) | 0xFFD23F))
    c.drawPath(badge, _paint((alpha << 24) | 0x2B2B2B, ow))
    red = any(ch.isdigit() for ch in text) or text.startswith(("-", "$"))
    _outlined_text(c, text, -tw / 2, size * 0.36, font, (alpha << 24) | (0xD7263D if red else 0x2B2B2B),
                   (alpha << 24) | 0xFFFFFF, size * 0.14)
    c.restore()
