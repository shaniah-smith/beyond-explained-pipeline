"""3D look: Blender (free, headless Cycles) renders every set and character pose a video needs, then story.py
animates those renders (camera cuts, lip-sync, bounce) the same way it animates the 2D cast.

Turn on with RENDER_STYLE=3d. Needs the `blender` binary (apt install blender) or BLENDER=/path/to/blender.
Renders are cached by content, so a character in the same pose is rendered once per job, across videos.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

import story

log = logging.getLogger("pipeline")
HERE = Path(__file__).resolve().parent
BUILD = HERE / "blender3d" / "build.py"
LOOK_KEYS = ("skin", "hair", "hair_color", "beard", "glasses", "outfit", "top", "bottom", "hat")


def enabled() -> bool:
    return os.environ.get("RENDER_STYLE", "2d").lower() == "3d" and bool(blender())


def blender() -> str | None:
    return os.environ.get("BLENDER") or shutil.which("blender")


def _key(d: dict) -> str:
    return hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]


def _look_dict(look) -> dict:
    return {k: getattr(look, k) for k in LOOK_KEYS}


def prepare(scenes: list[dict], looks: dict, size: tuple[int, int], cache: Path) -> None:
    """Render (or reuse) every set and sprite these scenes need, and attach their paths to the scenes as
    scene["_set3d"] and scene["_sprites3d"] = {name: {"closed", "open", "blink"}}."""
    cache.mkdir(parents=True, exist_ok=True)
    w, h = size
    vertical = h > w
    sprite_px = int(os.environ.get("SPRITE_PX", "1024"))
    set_scale = float(os.environ.get("SET_SCALE", "0.6"))
    sets: dict[str, dict] = {}
    sprites: dict[str, dict] = {}
    for i, sc in enumerate(scenes):
        setting = sc.get("setting") or "office"
        place = (sc.get("background") or setting).strip()
        sjob = {"setting": setting, "seed": place, "w": int(w * set_scale), "h": int(h * set_scale),
                "samples": int(os.environ.get("SET_SAMPLES", "32"))}
        sk = "set_" + _key(sjob)
        sjob["out"] = str(cache / f"{sk}.png")
        sets[sk] = sjob
        sc["_set3d"] = sjob["out"]
        per_actor: dict[str, dict] = {}
        speaker = (sc.get("speaker") or "").lower()
        for actor, _x, facing in story.placements(sc, looks, vertical, i):
            name = actor["name"].lower()
            expr, arms, prop = story.actor_state(actor)
            states = ["closed", "blink"] + (["open"] if name == speaker else [])
            per_actor[name] = {}
            for state in states:
                job = {"look": _look_dict(looks[name]), "expr": expr, "arms": arms, "prop": prop, "state": state,
                       "facing": facing, "size": sprite_px, "samples": int(os.environ.get("SPRITE_SAMPLES", "24"))}
                k = "spr_" + _key(job)
                job["out"] = str(cache / f"{k}.png")
                sprites[k] = job
                per_actor[name][state] = job["out"]
        sc["_sprites3d"] = per_actor
    todo_sets = [j for j in sets.values() if not Path(j["out"]).exists()]
    todo_spr = [j for j in sprites.values() if not (Path(j["out"]).exists() and Path(j["out"] + ".json").exists())]
    if not todo_sets and not todo_spr:
        log.info("3D: all %d sets and %d sprites cached", len(sets), len(sprites))
        return
    jobs = cache / f"jobs_{int(time.time() * 1000)}.json"
    jobs.write_text(json.dumps({"sets": todo_sets, "sprites": todo_spr}))
    log.info("3D: rendering %d sets + %d character poses in Blender (%d cached)", len(todo_sets), len(todo_spr),
             len(sets) + len(sprites) - len(todo_sets) - len(todo_spr))
    t0 = time.time()
    proc = subprocess.run([blender(), "-b", "--factory-startup", "-noaudio", "-P", str(BUILD), "--", str(jobs)],
                          capture_output=True, text=True)
    fails = [ln for ln in (proc.stdout + proc.stderr).splitlines() if "FAILED" in ln or "Error" in ln]
    for ln in fails[:10]:
        log.warning("Blender: %s", ln[:300])
    log.info("3D: Blender finished in %.0fs (exit %d)", time.time() - t0, proc.returncode)
    # anything that didn't render falls back to the 2D cast / backdrop for that scene
    for sc in scenes:
        if sc.get("_set3d") and not Path(sc["_set3d"]).exists():
            sc.pop("_set3d")
        for name, states in list((sc.get("_sprites3d") or {}).items()):
            ok = {s: p for s, p in states.items() if Path(p).exists() and Path(p + ".json").exists()}
            if "closed" in ok:
                states.clear()
                states.update(ok)
            else:
                sc["_sprites3d"].pop(name)
