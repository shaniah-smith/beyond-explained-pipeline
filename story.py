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
    """Clean flat backdrop drawn in code: the free fallback when no FLUX token is set."""
    w, h = size
    rng = random.Random(seed)
    surf = skia.Surface(w, h)
    c = surf.getCanvas()
    floor_y = h * (0.66 if h < w else 0.6)
    setting = setting if setting in SETTINGS else "outdoors_grass"
    if setting in ("space", "night_city"):
        _grad(c, skia.Rect(0, 0, w, h), rgb("#0E1630"), rgb("#2A3A6B"))
        for _ in range(140):
            c.drawCircle(rng.uniform(0, w), rng.uniform(0, floor_y), rng.uniform(1, 3.2), _paint(0xDDFFFFFF))
        if setting == "space":
            c.drawCircle(w * 0.78, h * 0.25, min(w, h) * 0.16, _paint(rgb("#4F86C6")))
            c.drawCircle(w * 0.74, h * 0.22, min(w, h) * 0.05, _paint(rgb("#6FBF73")))
            c.drawCircle(w * 0.78, h * 0.25, min(w, h) * 0.16, _paint(cast.INK, 6))
            _box(c, -10, floor_y, w + 10, h + 10, rgb("#C9CED6"))
            for i in range(8):
                x = i * w / 7
                c.drawLine(x, floor_y, x + (x - w / 2) * 0.6, h, _paint(rgb("#AEB4BE"), 5))
        else:
            for i in range(9):
                bw = w / 9
                top = floor_y - rng.uniform(0.25, 0.6) * floor_y
                _box(c, i * bw, top, (i + 1) * bw - 6, floor_y, rgb("#24304F"), 5)
                for _ in range(10):
                    wx = rng.uniform(i * bw + 10, (i + 1) * bw - 30)
                    wy = rng.uniform(top + 10, floor_y - 30)
                    c.drawRect(skia.Rect(wx, wy, wx + 14, wy + 18), _paint(rgb("#F6D46B")))
            _box(c, -10, floor_y, w + 10, h + 10, rgb("#3B4252"))
    elif setting in OUTDOOR:
        st, sb, gt, gb = (rgb(x) for x in OUTDOOR[setting])
        _grad(c, skia.Rect(0, 0, w, floor_y), st, sb)
        for _ in range(3):
            _cloud(c, rng.uniform(0, w * 0.85), rng.uniform(h * 0.05, floor_y * 0.4), rng.uniform(0.8, 1.4))
        if setting == "desert":
            _poly(c, [(0, floor_y), (w * 0.1, floor_y * 0.7), (w * 0.3, floor_y * 0.68), (w * 0.4, floor_y)],
                  rgb("#C9714A"))
            _poly(c, [(w * 0.6, floor_y), (w * 0.7, floor_y * 0.74), (w * 0.9, floor_y * 0.72), (w, floor_y * 0.8),
                      (w, floor_y)], rgb("#B5603E"))
        elif setting == "city_street":
            for i in range(7):
                bw = w / 7
                top = floor_y * rng.uniform(0.25, 0.55)
                col = rgb(rng.choice(["#E7C9A9", "#C9D6E3", "#E3B9A0", "#D6D0C4", "#B9C9B0"]))
                _box(c, i * bw + 4, top, (i + 1) * bw - 4, floor_y, col, 5)
                for r_ in range(int((floor_y - top) // 90)):
                    for k in range(2):
                        x0 = i * bw + 20 + k * (bw / 2 - 6)
                        y0 = top + 25 + r_ * 90
                        _box(c, x0, y0, x0 + bw / 2 - 40, y0 + 50, rgb("#BFE3F5"), 4)
        elif setting == "forest" or setting == "outdoors_grass":
            for i in range(6 if setting == "forest" else 3):
                x = rng.uniform(0, w)
                s = rng.uniform(0.7, 1.2) * h / 1080
                _box(c, x - 14 * s, floor_y - 120 * s, x + 14 * s, floor_y + 4, rgb("#7A5235"), 5)
                tree = skia.Path()
                tree.addCircle(x, floor_y - 190 * s, 90 * s)
                tree.addCircle(x - 60 * s, floor_y - 140 * s, 60 * s)
                tree.addCircle(x + 60 * s, floor_y - 140 * s, 60 * s)
                tree = skia.Op(tree, skia.Path(), skia.PathOp.kUnion_PathOp) or tree
                c.drawPath(tree, _paint(rgb("#4E9A5B")))
                c.drawPath(tree, _paint(cast.INK, 5))
        elif setting == "castle":
            _box(c, w * 0.15, floor_y * 0.35, w * 0.85, floor_y, rgb("#A7A29A"), 6)
            for i in range(9):
                x = w * 0.15 + i * (w * 0.7 / 8.5)
                _box(c, x, floor_y * 0.3, x + w * 0.04, floor_y * 0.36, rgb("#A7A29A"), 5)
            _box(c, w * 0.45, floor_y * 0.62, w * 0.55, floor_y, rgb("#5A4632"), 6, 30)
        elif setting == "beach":
            _box(c, -10, floor_y * 0.82, w + 10, floor_y + 2, rgb("#4FA3D9"), 0)
        _grad(c, skia.Rect(0, floor_y, w, h), gt, gb)
        c.drawLine(0, floor_y, w, floor_y, _paint(cast.INK, 6))
    else:
        wall, trim, floor = (rgb(x) for x in INDOOR[setting])
        _box(c, -10, -10, w + 10, floor_y, wall, 0)
        _box(c, -10, floor_y - 24, w + 10, floor_y, trim, 5)
        _grad(c, skia.Rect(0, floor_y, w, h), floor, shade(floor, 0.85))
        c.drawLine(0, floor_y, w, floor_y, _paint(cast.INK, 6))
        # window + a few setting props
        wx = w * rng.choice([0.12, 0.62])
        _box(c, wx, floor_y * 0.22, wx + w * 0.24, floor_y * 0.62, rgb("#BFE3F5"), 7, 8)
        c.drawLine(wx + w * 0.12, floor_y * 0.22, wx + w * 0.12, floor_y * 0.62, _paint(cast.INK, 6))
        if setting in ("office", "classroom", "lab", "courtroom"):
            dx = w * (0.62 if wx < w * 0.5 else 0.08)
            _box(c, dx, floor_y * 0.85, dx + w * 0.3, floor_y * 0.92, rgb("#9B6B43"), 6, 6)
            if setting == "classroom":
                _box(c, w * 0.32, floor_y * 0.2, w * 0.6, floor_y * 0.55, rgb("#2F5D50"), 8, 6)
            if setting == "lab":
                for k in range(3):
                    fx = dx + 40 + k * 90
                    _box(c, fx, floor_y * 0.72, fx + 40, floor_y * 0.85, rgb(rng.choice(["#7FD1AE", "#F2A65A", "#8FB3F2"])), 5, 10)
        elif setting in ("kitchen", "store", "factory", "hospital", "home"):
            col = {"kitchen": "#D7DEE3", "store": "#C98E5A", "factory": "#7F8790", "hospital": "#FFFFFF",
                   "home": "#C77D5A"}[setting]
            cx = w * (0.55 if wx < w * 0.5 else 0.05)
            _box(c, cx, floor_y * 0.7, cx + w * 0.4, floor_y, rgb(col), 6, 8)
            if setting == "store":
                for k in range(4):
                    _box(c, cx + 20 + k * w * 0.09, floor_y * 0.6, cx + 20 + k * w * 0.09 + w * 0.06, floor_y * 0.7,
                         rgb(rng.choice(["#E5533D", "#F2C14E", "#4FA3D9", "#6FBF73"])), 5, 6)
    return surf.makeImageSnapshot()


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


def _shots(n: int, shots: int, focus: list[tuple[float, float]], index: int) -> list[tuple[int, int, tuple]]:
    """Plan hard-cut shots: wide first, then close-ups on the actors (zoom, fx, fy start/end)."""
    out = []
    bounds = [round(n * (k + 1) / shots) for k in range(shots)]
    a = 0
    for k, b in enumerate(bounds):
        if k == 0:
            cam = (1.0, 1.06, 0.5, 0.5, 0.5, 0.5)
        else:
            fx, fy = focus[(index + k) % len(focus)] if focus else (0.5, 0.45)
            z = 1.45 if k % 2 else 1.25
            cam = (z, z + 0.06, fx, fx + 0.01, fy, fy)
        out.append((a, b, cam))
        a = b
    return out


def animate_scene(scene: dict, cast_looks: dict[str, Look], background: Optional[Path], size: tuple[int, int],
                  duration: float, fps: int, out: Path, words: list[Any], index: int = 0,
                  ffmpeg: str = "ffmpeg", framing: Optional[tuple[float, float]] = None) -> Path:
    w, h = size
    vertical = h > w
    bg = load_background(background, scene.get("setting", ""), size, scene.get("narration", ""))
    src = _cover_rect(bg.width(), bg.height(), w, h)
    n = max(1, round(duration * fps))
    floor = h * (0.93 if not vertical else 0.74)
    char_h = h * (0.62 if not vertical else 0.33)
    if framing:  # (floor, character height) as fractions of frame height, e.g. a big waist-up thumbnail
        floor, char_h = h * framing[0], h * framing[1]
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
    speaker = (scene.get("speaker") or "").lower()
    rng = random.Random(scene.get("narration", ""))
    phases = {a["name"].lower(): rng.uniform(0, 3) for a, _ in placed}
    focus = [(x, (floor - char_h * 0.62) / h) for _, x in placed]
    shots = _shots(n, max(1, min(4, round(duration / 2.8))) if duration > 3.6 else 1, focus, index)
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
            # camera: zoom about the focus point, clamped so we never show outside the frame
            cx = min(max(fx * w, w / (2 * z)), w - w / (2 * z))
            cy = min(max(fy * h, h / (2 * z)), h - h / (2 * z))
            canvas.translate(w / 2, h / 2)
            canvas.scale(z, z)
            canvas.translate(-cx, -cy)
            canvas.drawImageRect(bg, src, skia.Rect(0, 0, w, h), sampling, paint_img)
            # soft ground shadow + characters (moving "on twos" like hand animation)
            tq = math.floor(t * 12) / 12
            for actor, x in placed:
                name = actor["name"].lower()
                look = cast_looks[name]
                facing = 1 if x < 0.5 else -1
                if len(placed) == 1:
                    facing = 1 if (index % 2 == 0) else -1
                expr = (actor.get("expression") or "neutral").lower()
                expr = expr if expr in EXPRESSIONS else "neutral"
                arms = (actor.get("pose") or "idle").lower()
                arms = arms if arms in cast.ARM_POSES else "idle"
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
                cast.draw_character(canvas, look, Pose(expr if mouth == 0 or expr != "neutral" else "talk", arms,
                                                       facing, blink, mouth),
                                    x * w, floor + bob, char_h * pop)
            canvas.restore()
            img = surf.makeImageSnapshot()
            proc.stdin.write(img.toarray(colorType=skia.ColorType.kRGBA_8888_ColorType).tobytes())
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed rendering story scene {out.name} (exit {rc})")
    return out
