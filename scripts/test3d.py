"""3D look check: renders a contact sheet of characters (expressions, poses, props, outfits) and sets.
   python scripts/test3d.py OUT_DIR"""
import json
import subprocess
import sys
from pathlib import Path

import skia

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import render3d  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
looks = [
    {"skin": "fair", "hair": "short", "hair_color": "brown", "beard": False, "glasses": True, "outfit": "suit",
     "top": "#263238", "bottom": "#37474F", "hat": None},
    {"skin": "brown", "hair": "curly", "hair_color": "black", "beard": False, "glasses": False, "outfit": "hoodie",
     "top": "#E53935", "bottom": "#1E3A5F", "hat": None},
    {"skin": "light", "hair": "ponytail", "hair_color": "blonde", "beard": False, "glasses": False,
     "outfit": "labcoat", "top": "#7E57C2", "bottom": "#455A64", "hat": None},
    {"skin": "tan", "hair": "bald", "hair_color": "grey", "beard": True, "glasses": False, "outfit": "uniform",
     "top": "#1565C0", "bottom": "#263238", "hat": "cap"},
]
combos = [(0, "happy", "point", "money", "closed"), (0, "talk", "idle", "none", "open"),
          (1, "shocked", "cheer", "none", "closed"), (1, "worried", "think", "phone", "closed"),
          (2, "smug", "hips", "none", "closed"), (2, "thinking", "hold", "laptop", "closed"),
          (3, "angry", "shrug", "none", "closed"), (3, "neutral", "wave", "coffee", "blink")]
sprites = []
for i, (li, expr, arms, prop, state) in enumerate(combos):
    sprites.append({"look": looks[li], "expr": expr, "arms": arms, "prop": prop, "state": state,
                    "facing": 1 if i % 2 == 0 else -1, "size": 768, "samples": 24, "out": str(out / f"spr_{i}.png")})
sets = [{"setting": s, "seed": s, "w": 960, "h": 540, "samples": 24, "out": str(out / f"set_{s}.png")}
        for s in ("office", "store", "city_street", "space", "kitchen", "outdoors_grass")]
jobs = out / "jobs.json"
jobs.write_text(json.dumps({"sets": sets, "sprites": sprites}))
r = subprocess.run([render3d.blender(), "-b", "--factory-startup", "-noaudio", "-P", str(render3d.BUILD), "--",
                    str(jobs)], capture_output=True, text=True)
print(r.stdout[-3000:], r.stderr[-3000:])

# contact sheets
def sheet(paths, cols, cell, name, bg=0xFFDDE6F0):
    rows = (len(paths) + cols - 1) // cols
    surf = skia.Surface(cols * cell[0], rows * cell[1])
    c = surf.getCanvas()
    c.clear(bg)
    for k, p in enumerate(paths):
        if not Path(p).exists():
            continue
        img = skia.Image.open(p)
        x, y = (k % cols) * cell[0], (k // cols) * cell[1]
        c.drawImageRect(img, skia.Rect(x, y, x + cell[0], y + cell[1]))
    surf.makeImageSnapshot().save(str(out / name), skia.kPNG)

sheet([s["out"] for s in sprites], 4, (384, 384), "characters.png")
sheet([s["out"] for s in sets], 3, (480, 270), "sets.png")
print("done", sorted(p.name for p in out.glob("*.png")))
