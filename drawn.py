"""Free, offline "crayon" scene cards drawn with Pillow (no image API, no cost).

Each scene becomes: off-white paper, a big hand-drawn icon in hatched crayon strokes, and 2-6 chunky on-screen
words with a yellow marker highlight. The layout keeps the bottom of the frame clear for the burned-in captions.
"""

from __future__ import annotations

import math
import random
import re
import textwrap
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

PAPER = (248, 245, 238)
INK = (43, 43, 43)
RED = (230, 57, 70)
BLUE = (29, 78, 216)
YELLOW = (255, 212, 59)
GREEN = (42, 157, 143)
ORANGE = (244, 140, 6)
PALETTE = [RED, BLUE, GREEN, ORANGE]

ICONS = ["money", "coin", "chart_up", "chart_down", "house", "bank", "factory", "robot", "chip", "lightbulb",
         "warning", "phone", "globe", "clock", "scale", "power", "person", "question"]

# keyword -> icon, used when the script has no icon (old scripts, mock runs) or names an unknown one
KEYWORDS: list[tuple[str, str]] = [
    (r"\b(chip|gpu|nvidia|semiconductor|processor|data ?cent)", "chip"),
    (r"\b(ai|robot|chatbot|model|openai|gpt|gemini|automat)", "robot"),
    (r"\b(crash|fall|fell|drop|lose|loss|debt|recession|down)", "chart_down"),
    (r"\b(stock|market|grow|rise|rally|soar|record|invest|up)\b", "chart_up"),
    (r"\b(house|home|rent|mortgage|property|real estate)", "house"),
    (r"\b(bank|fed|interest|rate|loan|credit|savings)", "bank"),
    (r"\b(power|energy|electric|grid|battery|oil|gas)", "power"),
    (r"\b(factory|tariff|manufactur|supply|trade|import|export)", "factory"),
    (r"\b(phone|app|iphone|android|social|tiktok|online)", "phone"),
    (r"\b(world|global|china|europe|country|countries|nation)", "globe"),
    (r"\b(law|court|regulat|government|congress|ban|rule)", "scale"),
    (r"\b(year|month|time|deadline|soon|future|expire)", "clock"),
    (r"\b(risk|warning|danger|scam|fraud|bubble|careful)", "warning"),
    (r"\b(idea|secret|trick|simple|explain|why|how)", "lightbulb"),
    (r"\b(coin|crypto|bitcoin|penny|cents?)\b", "coin"),
    (r"\b(dollar|money|cash|price|cost|pay|bill|budget|billion|million|trillion|salary|wage)", "money"),
    (r"\b(you|people|worker|job|family|consumer|customer)", "person"),
]

STOP = set("""a an the and or but if then so of to in on at by for with from into about as is are was were be been being
this that these those it its it's their there here what which who whom whose when where while how why your you we our
they them he she his her i me my just only also very really can could will would should may might must do does did
not no yes more most less than too out up down over under again once all any some each every own same such both few
has have had having like going get got let lets let's thing things way""".split())


def guess_icon(text: str) -> str:
    low = (text or "").lower()
    for pattern, icon in KEYWORDS:
        if re.search(pattern, low):
            return icon
    return "question"


def guess_card_text(narration: str, max_words: int = 4) -> str:
    words = re.findall(r"[A-Za-z0-9'%$.-]+", narration or "")
    keep = [w.strip(".'") for w in words if w.lower().strip(".'") not in STOP and len(w.strip(".'")) > 2]
    return " ".join(keep[:max_words]) or "Here's the thing"


# --------------------------------------------------------------------------------------
# Crayon drawing primitives (coordinates are 0..1 inside the icon box)
# --------------------------------------------------------------------------------------


class Crayon:
    def __init__(self, img: Image.Image, box: tuple[int, int, int, int], rng: random.Random):
        self.img = img
        self.x0, self.y0, self.x1, self.y1 = box
        self.rng = rng
        self.s = min(self.x1 - self.x0, self.y1 - self.y0)
        self.w = max(4, self.s // 55)

    def p(self, x: float, y: float) -> tuple[float, float]:
        return self.x0 + x * (self.x1 - self.x0), self.y0 + y * (self.y1 - self.y0)

    def _jitter(self, pts: list[tuple[float, float]], amt: float) -> list[tuple[float, float]]:
        return [(x + self.rng.uniform(-amt, amt), y + self.rng.uniform(-amt, amt)) for x, y in pts]

    def _densify(self, pts: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(bx - ax, by - ay) / step))
            out += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n)]
        out.append(pts[-1])
        return out

    def line(self, pts01: list[tuple[float, float]], color=INK, width: Optional[int] = None, closed: bool = False,
             passes: int = 2) -> None:
        pts = [self.p(x, y) for x, y in pts01]
        if closed:
            pts = pts + [pts[0]]
        pts = self._densify(pts, self.s / 40)
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        width = width or self.w
        for i in range(passes):
            d.line(self._jitter(pts, self.s / 260), fill=color + (235 if i == 0 else 150,), width=width, joint="curve")
        self.img.alpha_composite(layer)

    def ellipse_pts(self, cx: float, cy: float, rx: float, ry: float, n: int = 48) -> list[tuple[float, float]]:
        return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]

    def fill(self, pts01: list[tuple[float, float]], color, angle: float = 35, density: float = 1.0) -> None:
        """Hatched crayon fill clipped to a polygon."""
        pts = [self.p(x, y) for x, y in pts01]
        mask = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(mask).polygon(pts, fill=255)
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
        span = (bx1 - bx0) + (by1 - by0)
        gap = max(5, int(self.s / 42 / density))
        t = math.tan(math.radians(angle))
        for off in range(int(-span), int(span), gap):
            x_a, x_b = bx0 + off, bx0 + off + (by1 - by0) * t
            d.line([(x_a + self.rng.uniform(-3, 3), by1), (x_b + self.rng.uniform(-3, 3), by0)],
                   fill=color + (self.rng.randint(150, 210),), width=max(3, self.w - 2))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
        self.img.alpha_composite(layer)

    def solid(self, pts01, color, outline=INK, alpha: int = 255, passes: int = 2) -> None:
        """Flat fill (for eyes, mouths, the host's skin base) with an optional crayon outline."""
        pts = [self.p(x, y) for x, y in pts01]
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).polygon(pts, fill=color + (alpha,))
        self.img.alpha_composite(layer)
        if outline:
            self.line(pts01, outline, closed=True, passes=passes)

    def shape(self, pts01, color, outline=INK, angle: float = 35) -> None:
        self.fill(pts01, color, angle)
        self.line(pts01, outline, closed=True)

    def circle(self, cx, cy, r, color, outline=INK) -> None:
        self.shape(self.ellipse_pts(cx, cy, r, r), color, outline)

    def rect(self, x0, y0, x1, y1, color, outline=INK) -> None:
        self.shape([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], color, outline)

    def text(self, x: float, y: float, txt: str, size01: float, color=INK) -> None:
        font = load_font(int(self.s * size01))
        d = ImageDraw.Draw(self.img)
        d.text(self.p(x, y), txt, font=font, fill=color + (255,), anchor="mm")


# --------------------------------------------------------------------------------------
# Icons
# --------------------------------------------------------------------------------------


def icon_money(c: Crayon):
    c.rect(0.05, 0.25, 0.95, 0.75, GREEN)
    c.circle(0.5, 0.5, 0.16, PAPER)
    c.text(0.5, 0.5, "$", 0.26, INK)
    c.line([(0.12, 0.33), (0.25, 0.33)])
    c.line([(0.75, 0.67), (0.88, 0.67)])


def icon_coin(c: Crayon):
    c.circle(0.5, 0.5, 0.4, YELLOW)
    c.line(c.ellipse_pts(0.5, 0.5, 0.31, 0.31), ORANGE, closed=True)
    c.text(0.5, 0.5, "$", 0.42, ORANGE)


def _axes(c: Crayon):
    c.line([(0.1, 0.08), (0.1, 0.9), (0.95, 0.9)], INK)


def icon_chart_up(c: Crayon):
    _axes(c)
    for i, h in enumerate((0.25, 0.4, 0.55, 0.75)):
        x = 0.2 + i * 0.18
        c.rect(x, 0.9 - h, x + 0.12, 0.9, PALETTE[i % 4])
    c.line([(0.18, 0.62), (0.4, 0.48), (0.58, 0.36), (0.86, 0.12)], RED, width=c.w + 3)
    c.line([(0.74, 0.12), (0.86, 0.12), (0.84, 0.25)], RED, width=c.w + 3)


def icon_chart_down(c: Crayon):
    _axes(c)
    for i, h in enumerate((0.75, 0.55, 0.4, 0.2)):
        x = 0.2 + i * 0.18
        c.rect(x, 0.9 - h, x + 0.12, 0.9, PALETTE[(i + 1) % 4])
    c.line([(0.18, 0.12), (0.42, 0.3), (0.6, 0.45), (0.88, 0.72)], RED, width=c.w + 3)
    c.line([(0.76, 0.74), (0.88, 0.72), (0.86, 0.6)], RED, width=c.w + 3)


def icon_house(c: Crayon):
    c.shape([(0.1, 0.45), (0.5, 0.1), (0.9, 0.45)], RED)
    c.rect(0.18, 0.45, 0.82, 0.9, YELLOW)
    c.rect(0.42, 0.62, 0.58, 0.9, BLUE)
    c.rect(0.24, 0.52, 0.36, 0.64, PAPER)


def icon_bank(c: Crayon):
    c.shape([(0.08, 0.32), (0.5, 0.08), (0.92, 0.32)], BLUE)
    for i in range(4):
        x = 0.18 + i * 0.18
        c.rect(x, 0.36, x + 0.1, 0.8, PAPER)
    c.rect(0.06, 0.8, 0.94, 0.9, BLUE)
    c.text(0.5, 0.24, "$", 0.14, PAPER)


def icon_factory(c: Crayon):
    c.shape([(0.08, 0.9), (0.08, 0.5), (0.3, 0.38), (0.3, 0.5), (0.52, 0.38), (0.52, 0.5), (0.74, 0.38),
             (0.74, 0.15), (0.88, 0.15), (0.88, 0.9)], ORANGE)
    c.rect(0.16, 0.62, 0.26, 0.72, PAPER)
    c.rect(0.4, 0.62, 0.5, 0.72, PAPER)
    c.line(c.ellipse_pts(0.84, 0.08, 0.06, 0.04), INK, closed=True)


def icon_robot(c: Crayon):
    c.line([(0.5, 0.18), (0.5, 0.08)])
    c.circle(0.5, 0.06, 0.04, RED)
    c.rect(0.2, 0.18, 0.8, 0.55, BLUE)
    c.circle(0.36, 0.34, 0.07, YELLOW)
    c.circle(0.64, 0.34, 0.07, YELLOW)
    c.line([(0.36, 0.46), (0.64, 0.46)], PAPER)
    c.rect(0.28, 0.6, 0.72, 0.92, GREEN)
    c.line([(0.28, 0.68), (0.12, 0.82)])
    c.line([(0.72, 0.68), (0.88, 0.82)])


def icon_chip(c: Crayon):
    c.rect(0.22, 0.22, 0.78, 0.78, INK)
    c.rect(0.36, 0.36, 0.64, 0.64, ORANGE)
    for i in range(4):
        v = 0.3 + i * 0.13
        c.line([(v, 0.08), (v, 0.22)])
        c.line([(v, 0.78), (v, 0.92)])
        c.line([(0.08, v), (0.22, v)])
        c.line([(0.78, v), (0.92, v)])


def icon_lightbulb(c: Crayon):
    c.circle(0.5, 0.38, 0.28, YELLOW)
    c.rect(0.38, 0.66, 0.62, 0.86, PAPER)
    c.line([(0.38, 0.73), (0.62, 0.73)])
    c.line([(0.38, 0.8), (0.62, 0.8)])
    for a in range(0, 360, 45):
        r0, r1 = 0.34, 0.44
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        if sa > 0.5:
            continue
        c.line([(0.5 + r0 * ca, 0.38 + r0 * sa), (0.5 + r1 * ca, 0.38 + r1 * sa)], ORANGE)


def icon_warning(c: Crayon):
    c.shape([(0.5, 0.08), (0.94, 0.88), (0.06, 0.88)], YELLOW)
    c.line([(0.5, 0.32), (0.5, 0.62)], INK, width=c.w + 6)
    c.circle(0.5, 0.75, 0.04, INK)


def icon_phone(c: Crayon):
    c.rect(0.28, 0.05, 0.72, 0.95, INK)
    c.rect(0.32, 0.13, 0.68, 0.82, BLUE)
    c.circle(0.5, 0.88, 0.035, PAPER)
    c.rect(0.38, 0.22, 0.62, 0.34, YELLOW)
    c.rect(0.38, 0.42, 0.62, 0.54, RED)


def icon_globe(c: Crayon):
    c.circle(0.5, 0.5, 0.42, BLUE)
    c.shape([(0.3, 0.25), (0.45, 0.2), (0.5, 0.35), (0.4, 0.5), (0.28, 0.42)], GREEN)
    c.shape([(0.55, 0.55), (0.72, 0.5), (0.75, 0.7), (0.6, 0.8)], GREEN)
    c.line(c.ellipse_pts(0.5, 0.5, 0.18, 0.42), INK, closed=True, passes=1)
    c.line([(0.08, 0.5), (0.92, 0.5)], INK, passes=1)


def icon_clock(c: Crayon):
    c.circle(0.5, 0.5, 0.42, PAPER)
    c.line(c.ellipse_pts(0.5, 0.5, 0.42, 0.42), RED, closed=True, width=c.w + 3)
    c.line([(0.5, 0.5), (0.5, 0.2)], INK, width=c.w + 3)
    c.line([(0.5, 0.5), (0.7, 0.6)], INK, width=c.w + 3)
    for i in range(12):
        a = 2 * math.pi * i / 12
        c.line([(0.5 + 0.34 * math.cos(a), 0.5 + 0.34 * math.sin(a)),
                (0.5 + 0.38 * math.cos(a), 0.5 + 0.38 * math.sin(a))], passes=1)


def icon_scale(c: Crayon):
    c.line([(0.5, 0.12), (0.5, 0.85)], INK, width=c.w + 3)
    c.rect(0.32, 0.85, 0.68, 0.92, ORANGE)
    c.line([(0.15, 0.2), (0.85, 0.2)], INK, width=c.w + 3)
    for cx in (0.2, 0.8):
        c.line([(cx, 0.2), (cx - 0.12, 0.5)], passes=1)
        c.line([(cx, 0.2), (cx + 0.12, 0.5)], passes=1)
        c.shape([(cx - 0.15, 0.5), (cx + 0.15, 0.5), (cx + 0.1, 0.6), (cx - 0.1, 0.6)], YELLOW)


def icon_power(c: Crayon):
    c.shape([(0.58, 0.05), (0.2, 0.55), (0.46, 0.55), (0.38, 0.95), (0.8, 0.4), (0.54, 0.4)], YELLOW)


def icon_person(c: Crayon):
    c.circle(0.5, 0.25, 0.16, ORANGE)
    c.shape([(0.22, 0.92), (0.26, 0.55), (0.5, 0.45), (0.74, 0.55), (0.78, 0.92)], BLUE)
    c.circle(0.44, 0.23, 0.02, INK)
    c.circle(0.56, 0.23, 0.02, INK)
    c.line([(0.44, 0.31), (0.5, 0.34), (0.56, 0.31)], passes=1)


def icon_question(c: Crayon):
    c.circle(0.5, 0.5, 0.42, YELLOW)
    c.text(0.5, 0.52, "?", 0.6, RED)


ICON_FUNCS: dict[str, Callable[[Crayon], None]] = {name: globals()[f"icon_{name}"] for name in ICONS}


# --------------------------------------------------------------------------------------
# The host: "Bex", the channel's own crayon character (original design: purple pebble body, curly
# antenna with a yellow bulb, red scarf, blue sneakers). One mood per scene.
# --------------------------------------------------------------------------------------

HOST_MOODS = ["explain", "shocked", "excited", "worried", "smug", "thinking", "sad"]
HOST_PURPLE = (112, 72, 204)
HOST_TINT = (222, 212, 248)
SHOE = (40, 60, 140)
WHITE = (255, 255, 255)
MOUTH = (92, 26, 40)
BLUSH = (255, 140, 160)
DROP = (90, 170, 255)

MOOD_KEYWORDS = [
    (r"crash|plunge|collapse|record|shock|stun|insane|wild|massive|\bnever\b|biggest|explod", "shocked"),
    (r"soar|surge|boom|win|profit|jackpot|free|rich|gain|rally|\bup\b", "excited"),
    (r"risk|warn|fear|danger|debt|crisis|threat|hack|fall|drop|lose|loss|scam|fraud|bubble", "worried"),
    (r"\?|why|how|what if|mystery|secret|hidden|really", "thinking"),
    (r"genius|trick|loophole|smart|actually|truth|catch", "smug"),
    (r"fired|layoff|broke|poor|bankrupt|closed|dead|gone", "sad"),
]


def guess_mood(text: str) -> str:
    for pattern, mood in MOOD_KEYWORDS:
        if re.search(pattern, text, re.I):
            return mood
    return "explain"


def _lighter(color, k: float = 0.55):
    return tuple(int(c + (255 - c) * k) for c in color)


def _paint(c: Crayon, pts, color, angle: float = 35) -> None:
    c.solid(pts, _lighter(color), outline=None)
    c.fill(pts, color, angle, density=1.2)
    c.line(pts, INK, closed=True)


def _drop(c: Crayon, x: float, y: float, r: float = 0.022) -> None:
    arc = [(x + r * math.cos(math.radians(a)), y + r * math.sin(math.radians(a))) for a in range(-30, 211, 15)]
    c.solid([(x, y - r * 2.1)] + arc, DROP, passes=1)


def _star(c: Crayon, x: float, y: float, r: float) -> None:
    q = r * 0.3
    c.solid([(x, y - r), (x + q, y - q), (x + r, y), (x + q, y + q), (x, y + r), (x - q, y + q), (x - r, y),
             (x - q, y - q)], YELLOW, passes=1)


def _arm(c: Crayon, pts) -> None:
    c.line(pts, INK, width=int(c.w * 1.3))
    hx, hy = pts[-1]
    c.solid(c.ellipse_pts(hx, hy, 0.032, 0.032, 20), HOST_TINT, passes=1)


ARMS = {  # shoulder -> elbow -> hand, for (left, right)
    "explain": ([(0.27, 0.56), (0.15, 0.50), (0.05, 0.44)], [(0.73, 0.56), (0.85, 0.63), (0.75, 0.70)]),
    "shocked": ([(0.27, 0.56), (0.15, 0.45), (0.17, 0.30)], [(0.73, 0.56), (0.85, 0.45), (0.83, 0.30)]),
    "excited": ([(0.27, 0.56), (0.14, 0.38), (0.10, 0.20)], [(0.73, 0.56), (0.86, 0.38), (0.90, 0.20)]),
    "worried": ([(0.27, 0.56), (0.33, 0.70), (0.46, 0.68)], [(0.73, 0.56), (0.67, 0.70), (0.54, 0.68)]),
    "smug": ([(0.27, 0.56), (0.40, 0.67), (0.66, 0.63)], [(0.73, 0.56), (0.60, 0.69), (0.34, 0.64)]),
    "thinking": ([(0.27, 0.56), (0.34, 0.70), (0.44, 0.60)], [(0.73, 0.56), (0.85, 0.63), (0.75, 0.70)]),
    "sad": ([(0.27, 0.56), (0.22, 0.68), (0.22, 0.78)], [(0.73, 0.56), (0.78, 0.68), (0.78, 0.78)]),
}
BROWS = {
    "explain": ([(0.37, 0.31), (0.47, 0.30)], [(0.53, 0.30), (0.63, 0.31)]),
    "shocked": ([(0.36, 0.28), (0.42, 0.25), (0.48, 0.27)], [(0.52, 0.27), (0.58, 0.25), (0.64, 0.28)]),
    "excited": ([(0.37, 0.30), (0.42, 0.28), (0.47, 0.29)], [(0.53, 0.29), (0.58, 0.28), (0.63, 0.30)]),
    "worried": ([(0.37, 0.32), (0.47, 0.29)], [(0.53, 0.29), (0.63, 0.32)]),
    "smug": ([(0.37, 0.335), (0.47, 0.335)], [(0.53, 0.29), (0.63, 0.27)]),
    "thinking": ([(0.37, 0.325), (0.47, 0.335)], [(0.53, 0.28), (0.63, 0.29)]),
    "sad": ([(0.37, 0.34), (0.47, 0.30)], [(0.53, 0.30), (0.63, 0.34)]),
}
PUPILS = {"explain": (-0.025, 0.005), "shocked": (0, 0), "excited": (0, 0), "worried": (0, 0.02),
          "smug": (0.018, 0.012), "thinking": (0.022, -0.025), "sad": (0, 0.025)}


def _host_draw(c: Crayon, mood: str, blink: bool) -> None:
    # antenna (behind the body) with a yellow bulb
    c.line([(0.5, 0.25), (0.48, 0.17), (0.52, 0.11), (0.57, 0.10)], INK, width=int(c.w * 1.1))
    c.solid(c.ellipse_pts(0.585, 0.095, 0.035, 0.035, 24), YELLOW)
    for fx in (0.41, 0.59):  # sneakers
        _paint(c, c.ellipse_pts(fx, 0.84, 0.075, 0.04, 28), SHOE)
    _paint(c, c.ellipse_pts(0.5, 0.52, 0.25, 0.31, 64), HOST_PURPLE)  # body
    # scarf + tail
    _paint(c, [(0.255, 0.565), (0.745, 0.565), (0.738, 0.625), (0.262, 0.625)], RED, angle=-30)
    _paint(c, [(0.60, 0.61), (0.67, 0.75), (0.60, 0.77), (0.56, 0.62)], RED, angle=-30)
    # eyes
    r = 0.08 if mood == "shocked" else 0.066
    for ex in (0.42, 0.58):
        ey = 0.405
        if blink:
            c.line([(ex - r, ey), (ex, ey + r * 0.45), (ex + r, ey)], INK, width=int(c.w * 1.1), passes=1)
            continue
        c.solid(c.ellipse_pts(ex, ey, r, r * 1.15, 32), WHITE)
        dx, dy = PUPILS[mood]
        pr = 0.018 if mood == "shocked" else 0.03
        c.solid(c.ellipse_pts(ex + dx, ey + dy, pr, pr * 1.1, 20), INK, outline=None)
        c.solid(c.ellipse_pts(ex + dx + pr * 0.35, ey + dy - pr * 0.4, pr * 0.3, pr * 0.3, 12), WHITE, outline=None)
        if mood == "smug":  # heavy lids
            lid = [(ex + r * math.cos(math.radians(a)), ey - 0.004 + r * 1.15 * math.sin(math.radians(a)))
                   for a in range(180, 361, 15)]
            c.solid(lid, HOST_TINT, outline=None)
            c.line([(ex - r, ey - 0.004), (ex + r, ey - 0.004)], INK, passes=1)
    for brow in BROWS[mood]:
        c.line(brow, INK, width=int(c.w * 1.2), passes=1)
    # mouth
    if mood == "explain":
        c.line([(0.5 + 0.06 * math.cos(math.radians(a)), 0.50 + 0.045 * math.sin(math.radians(a)))
                for a in range(20, 161, 20)], INK, passes=1)
    elif mood == "shocked":
        c.solid(c.ellipse_pts(0.5, 0.53, 0.035, 0.045, 24), MOUTH)
    elif mood == "excited":
        arc = [(0.5 + 0.075 * math.cos(math.radians(a)), 0.505 + 0.07 * math.sin(math.radians(a)))
               for a in range(0, 181, 15)]
        c.solid([(0.425, 0.505)] + arc, MOUTH)
        c.solid(c.ellipse_pts(0.5, 0.55, 0.035, 0.016, 16), RED, outline=None)
    elif mood == "worried":
        c.line([(0.44, 0.535), (0.47, 0.52), (0.5, 0.535), (0.53, 0.52), (0.56, 0.535)], INK, passes=1)
    elif mood == "smug":
        c.line([(0.45, 0.525), (0.52, 0.53), (0.575, 0.505)], INK, passes=1)
    elif mood == "thinking":
        c.line([(0.47, 0.53), (0.54, 0.525)], INK, passes=1)
    else:  # sad
        c.line([(0.44, 0.545), (0.5, 0.515), (0.56, 0.545)], INK, passes=1)
    if mood in ("explain", "excited", "smug"):
        for bx in (0.355, 0.645):
            c.solid(c.ellipse_pts(bx, 0.475, 0.03, 0.017, 16), BLUSH, outline=None, alpha=150)
    left, right = ARMS[mood]
    _arm(c, left)
    _arm(c, right)
    # extras
    if mood == "shocked":
        c.line([(0.17, 0.17), (0.21, 0.23)], RED, passes=1)
        c.line([(0.11, 0.24), (0.17, 0.26)], RED, passes=1)
        c.line([(0.83, 0.17), (0.79, 0.23)], RED, passes=1)
        c.line([(0.89, 0.24), (0.83, 0.26)], RED, passes=1)
    elif mood == "excited":
        _star(c, 0.2, 0.1, 0.045)
        _star(c, 0.83, 0.07, 0.035)
        _star(c, 0.95, 0.3, 0.03)
    elif mood == "worried":
        _drop(c, 0.74, 0.3)
    elif mood == "thinking":
        c.solid(c.ellipse_pts(0.76, 0.27, 0.015, 0.015, 12), WHITE, passes=1)
        c.solid(c.ellipse_pts(0.80, 0.21, 0.022, 0.022, 14), WHITE, passes=1)
        c.solid(c.ellipse_pts(0.88, 0.11, 0.075, 0.065, 28), WHITE)
        c.text(0.88, 0.115, "?", 0.1, RED)
    elif mood == "sad" and not blink:
        _drop(c, 0.395, 0.5, 0.016)


_HOST_CACHE: dict = {}


def host_image(mood: str, variant: int = 0, blink: bool = False, canvas: int = 640) -> Image.Image:
    """The host in one mood, cropped to its drawing. Cached: the host looks the same in every scene."""
    mood = mood if mood in HOST_MOODS else "explain"
    key = (mood, variant, blink, canvas)
    if key not in _HOST_CACHE:
        img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
        _host_draw(Crayon(img, (0, 0, canvas, canvas), random.Random(f"bex|{variant}")), mood, blink)
        _HOST_CACHE[key] = img.crop(img.getbbox() or (0, 0, 1, 1))
    return _HOST_CACHE[key]


def fit_host(img: Image.Image, region: tuple[int, int, int, int]) -> tuple[Image.Image, tuple[int, int]]:
    """Scale the host into `region`, centred horizontally and standing on the region's bottom edge."""
    x0, y0, x1, y1 = region
    k = min((x1 - x0) / img.width, (y1 - y0) / img.height)
    out = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    return out, (int(x0 + ((x1 - x0) - out.width) / 2), int(y1 - out.height))


# --------------------------------------------------------------------------------------
# Text + page
# --------------------------------------------------------------------------------------

_FONT_PATH: Optional[str] = None


def set_font_path(path: Optional[str]) -> None:
    global _FONT_PATH
    _FONT_PATH = path


def load_font(size: int) -> ImageFont.ImageFont:
    if _FONT_PATH:
        try:
            return ImageFont.truetype(_FONT_PATH, max(10, size))
        except OSError:
            pass
    return ImageFont.load_default(size=max(10, size))


def paper(size: tuple[int, int], rng: random.Random) -> Image.Image:
    w, h = size
    img = Image.new("RGBA", size, PAPER + (255,))
    noise = Image.effect_noise((w // 4, h // 4), 18).resize(size).filter(ImageFilter.GaussianBlur(2))
    tint = Image.new("RGBA", size, (120, 110, 90, 0))
    tint.putalpha(noise.point(lambda v: max(0, v - 110) // 6))
    img.alpha_composite(tint)
    d = ImageDraw.Draw(img)
    for _ in range(2):  # wobbly crayon frame
        m = int(min(w, h) * 0.03)
        pts = [(m + rng.randint(-6, 6), m + rng.randint(-6, 6)), (w - m + rng.randint(-6, 6), m + rng.randint(-6, 6)),
               (w - m + rng.randint(-6, 6), h - m + rng.randint(-6, 6)), (m + rng.randint(-6, 6), h - m + rng.randint(-6, 6))]
        d.line(pts + [pts[0]], fill=rng.choice(PALETTE) + (170,), width=max(5, w // 300))
    return img


def is_hot(word: str) -> bool:
    return bool(re.search(r"\d|\$|%|billion|million|trillion|percent", word, re.I))


def draw_words(img: Image.Image, text: str, box: tuple[int, int, int, int], rng: random.Random) -> None:
    x0, y0, x1, y1 = box
    words = text.upper().split()
    if not words:
        return
    d = ImageDraw.Draw(img)
    size = int((y1 - y0) * 0.42)
    while size > 30:
        font = load_font(size)
        lines = textwrap.wrap(" ".join(words), width=max(4, int((x1 - x0) / (size * 0.62))), break_long_words=False)
        widest = max(d.textlength(line, font=font) for line in lines)
        if widest <= (x1 - x0) and len(lines) * size * 1.15 <= (y1 - y0) and len(lines) <= 3:
            break
        size -= 6
    font = load_font(size)
    lines = textwrap.wrap(" ".join(words), width=max(4, int((x1 - x0) / (size * 0.62))), break_long_words=False)[:3]
    key = max(range(len(words)), key=lambda i: (is_hot(words[i]), len(words[i])))
    key_word = words[key]
    y = y0 + ((y1 - y0) - len(lines) * size * 1.15) / 2
    for line in lines:
        lw = d.textlength(line, font=font)
        x = x0 + ((x1 - x0) - lw) / 2
        for word in line.split():
            ww = d.textlength(word, font=font)
            if word == key_word:  # yellow marker swash behind the key word
                hl = Image.new("RGBA", img.size, (0, 0, 0, 0))
                hd = ImageDraw.Draw(hl)
                for i in range(3):
                    off = rng.uniform(-4, 4)
                    hd.line([(x - 10, y + size * 0.62 + off), (x + ww + 10, y + size * 0.55 + off)],
                            fill=YELLOW + (150,), width=int(size * 0.55))
                img.alpha_composite(hl)
                d = ImageDraw.Draw(img)
            color = RED if is_hot(word) else INK
            d.text((x + 4, y + 5), word, font=font, fill=(0, 0, 0, 60))
            d.text((x, y), word, font=font, fill=color + (255,))
            x += ww + d.textlength(" ", font=font)
        y += size * 1.15


def _layout(size: tuple[int, int], layout: str, host: bool = False):
    """(icon_box, text_box, host_region). The bottom of the frame stays clear for burned-in captions."""
    w, h = size
    if layout == "thumb":
        if host:
            return ((int(w * 0.46), int(h * 0.16), int(w * 0.46) + int(h * 0.55), int(h * 0.71)), None,
                    (int(w * 0.73), int(h * 0.12), int(w * 0.99), int(h * 0.97)))
        return (int(w * 0.55), int(h * 0.12), int(w * 0.95), int(h * 0.88)), None, None
    if h > w:  # vertical: captions sit around 65-72% of the height
        text_box = (int(w * 0.08), int(h * 0.07), int(w * 0.92), int(h * 0.27))
        if host:
            return ((int(w * 0.04), int(h * 0.32), int(w * 0.52), int(h * 0.32) + int(w * 0.48)), text_box,
                    (int(w * 0.54), int(h * 0.29), int(w * 0.98), int(h * 0.635)))
        return (int(w * 0.2), int(h * 0.29), int(w * 0.8), int(h * 0.29) + int(w * 0.6)), text_box, None
    # horizontal: captions sit in the bottom ~25%
    if host:
        return ((int(w * 0.05), int(h * 0.1), int(w * 0.05) + int(h * 0.6), int(h * 0.7)),
                (int(w * 0.39), int(h * 0.12), int(w * 0.74), int(h * 0.7)),
                (int(w * 0.745), int(h * 0.07), int(w * 0.99), int(h * 0.75)))
    return ((int(w * 0.07), int(h * 0.1), int(w * 0.07) + int(h * 0.62), int(h * 0.72)),
            (int(w * 0.45), int(h * 0.12), int(w * 0.93), int(h * 0.7)), None)


def scene_layers(card_text: str, icon: str, size: tuple[int, int], seed: str = "", layout: str = "auto",
                 variants: int = 3, mood: Optional[str] = None) -> dict:
    """Separate RGBA layers so the animator can move them: paper background, `variants` slightly different
    redraws of the icon (for the hand-drawn "boil" wobble), and the words."""
    rng = random.Random(seed or card_text)
    icon = icon if icon in ICON_FUNCS else "question"
    icon_box, text_box, host_region = _layout(size, layout, host=mood is not None)
    bg = paper(size, rng)
    blob = Image.new("RGBA", size, (0, 0, 0, 0))
    bx0, by0, bx1, by1 = icon_box
    pad = (bx1 - bx0) * 0.06
    ImageDraw.Draw(blob).ellipse((bx0 - pad, by0 - pad, bx1 + pad, by1 + pad), fill=rng.choice(PALETTE) + (40,))
    bg.alpha_composite(blob.filter(ImageFilter.GaussianBlur(20)))
    icons = []
    for v in range(variants):
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        ICON_FUNCS[icon](Crayon(layer, icon_box, random.Random(f"{seed}|icon|{v}")))
        icons.append(layer)
    text = Image.new("RGBA", size, (0, 0, 0, 0))
    if text_box and card_text:
        draw_words(text, card_text, text_box, random.Random(f"{seed}|text"))
    return {"bg": bg, "icons": icons, "text": text, "icon_box": icon_box, "text_box": text_box,
            "host_region": host_region, "mood": mood}


def draw_scene(card_text: str, icon: str, size: tuple[int, int], out: Path, seed: str = "",
               layout: str = "auto", mood: Optional[str] = None) -> Path:
    """Render one still crayon scene card to `out` (PNG). layout: auto | thumb (text left, icon right)."""
    lay = scene_layers(card_text, icon, size, seed, layout, variants=1, mood=mood)
    img = lay["bg"]
    img.alpha_composite(lay["icons"][0])
    img.alpha_composite(lay["text"])
    if mood is not None:
        host, pos = fit_host(host_image(mood), lay["host_region"])
        img.alpha_composite(host, pos)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out)
    return out


# --------------------------------------------------------------------------------------
# Animation: pop-in, boil, slide-up words, slow camera drift (frames piped straight into ffmpeg)
# --------------------------------------------------------------------------------------


def _ease_out_back(x: float) -> float:
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def _crop(layer: Image.Image) -> tuple[Image.Image, tuple[int, int]]:
    box = layer.getbbox() or (0, 0, 1, 1)
    return layer.crop(box), (box[0], box[1])


def animate_scene(card_text: str, icon: str, size: tuple[int, int], duration: float, fps: int, out: Path,
                  seed: str = "", style: int = 0, ffmpeg: str = "ffmpeg", mood: Optional[str] = None) -> Path:
    import subprocess

    w, h = size
    lay = scene_layers(card_text, icon, size, seed, mood=mood)
    icons = [_crop(layer) for layer in lay["icons"]]
    hosts = {}
    if mood is not None:  # (boil variant, blink) -> fitted host image + position
        hosts = {(v, b): fit_host(host_image(mood, v, b), lay["host_region"]) for v in range(len(icons))
                 for b in (False, True)}
    hop_dur, hop_h, bob_h = 0.32, h * 0.035, h * 0.007
    blink_phase = random.Random(seed).uniform(0, 3.0)
    host_frames: dict[tuple, Image.Image] = {}
    text_img, text_pos = _crop(lay["text"])
    bg = lay["bg"]
    n = max(1, round(duration * fps))
    pop, text_in, text_dur, boil_fps = 0.45, 0.22, 0.35, 8
    zoom_in = style % 2 == 0
    settled: dict[int, Image.Image] = {}

    def compose(t: float, v: int) -> Image.Image:
        if t >= max(pop, text_in + text_dur) and v in settled:
            return settled[v]
        frame = bg.copy()
        ic, (ix, iy) = icons[v]
        k = 1.0 if t >= pop else max(0.05, _ease_out_back(t / pop))
        if k != 1.0:
            sw, sh = max(1, int(ic.width * k)), max(1, int(ic.height * k))
            scaled = ic.resize((sw, sh), Image.BILINEAR)
            cx, cy = ix + ic.width / 2, iy + ic.height / 2
            frame.alpha_composite(scaled, (int(cx - sw / 2), int(cy - sh / 2)))
        else:
            frame.alpha_composite(ic, (ix, iy))
        p = min(1.0, max(0.0, (t - text_in) / text_dur))
        if p > 0:
            e = 1 - (1 - p) ** 3
            txt = text_img
            if p < 1:
                txt = text_img.copy()
                txt.putalpha(txt.getchannel("A").point(lambda a: int(a * e)))
            frame.alpha_composite(txt, (text_pos[0], int(text_pos[1] + (1 - e) * h * 0.04)))
        if t >= max(pop, text_in + text_dur):
            settled[v] = frame
        return frame

    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "-", "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-an", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            t = i / fps
            v = int(t * boil_fps) % len(icons)
            frame = compose(t, v)
            if hosts:
                step = int(t * boil_fps)  # host moves "on twos" like hand-drawn animation
                blink = (t + blink_phase) % 3.2 < 0.13
                dy = -math.sin(2 * math.pi * (step % 12) / 12) * bob_h
                if t < hop_dur:  # little hop as the host reacts to the new scene
                    dy -= math.sin(math.pi * t / hop_dur) * hop_h
                key = (id(frame), v, blink, int(dy))
                if key not in host_frames:
                    img, (hx, hy) = hosts[(v, blink)]
                    composed = frame.copy()
                    composed.alpha_composite(img, (hx, int(hy + dy)))
                    if t >= hop_dur and frame is settled.get(v):
                        host_frames[key] = composed
                    frame = composed
                else:
                    frame = host_frames[key]
            z = 1 + 0.05 * (i / n if zoom_in else 1 - i / n)  # gentle camera drift
            if z > 1.001:
                cw, ch = w / z, h / z
                x0, y0 = (w - cw) / 2, (h - ch) / 2
                frame = frame.resize((w, h), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
            proc.stdin.write(frame.convert("RGB").tobytes())
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed animating {out.name} (exit {rc})")
    return out
