"""Check a hand-written script.json before rendering:  python validate_script.py scripts/batch/slot-1.json"""
import json
import re
import sys

import cast
import drawn
import story

PROPS = {"none", "money", "phone", "paper", "coffee", "briefcase", "magnifier", "food", "wrench", "box", "trophy",
         "laptop"}
THUMB_PROPS = {"money", "phone", "paper", "coffee", "briefcase", "magnifier", "food", "wrench", "box", "trophy", "laptop",
               "diamond", "candy", "radiation", "crown", "bolt", "clock", "question", "chart_down", "chart_up", "skull",
               "key", "rocket", "brain", "flame", "lock", "coin"}
SFX = {"bass_thud", "paper_flip", "cash_register", "crayon_scribble", "none"}
CHAR_ENUMS = {"skin": set(cast.SKIN), "hair": set(story.HAIRS), "hair_color": set(cast.HAIR),
              "outfit": set(story.OUTFITS), "hat": set(story.HATS)}


def words(t):
    return len(t.split())


def check_chars(where, chars, errs):
    names = set()
    for c in chars:
        names.add(c["name"].lower())
        for k, opts in CHAR_ENUMS.items():
            if c.get(k) not in opts:
                errs.append(f"{where}: character {c.get('name')} {k}={c.get(k)!r} not in {sorted(opts)}")
        for k in ("top", "bottom"):
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c.get(k, ""))):
                errs.append(f"{where}: character {c.get('name')} {k} must be #RRGGBB")
        for k in ("beard", "glasses"):
            if not isinstance(c.get(k), bool):
                errs.append(f"{where}: character {c.get('name')} {k} must be true/false")
    return names


def check_scene(where, sc, names, errs):
    for k in ("narration", "image_prompt", "setting", "background", "actors", "speaker", "characters", "card_text",
              "icon", "sfx"):
        if k not in sc:
            errs.append(f"{where}: missing {k}")
    if sc.get("setting") not in story.SETTINGS:
        errs.append(f"{where}: setting {sc.get('setting')!r}")
    if sc.get("icon") not in drawn.ICONS:
        errs.append(f"{where}: icon {sc.get('icon')!r}")
    if sc.get("sfx") not in SFX:
        errs.append(f"{where}: sfx {sc.get('sfx')!r}")
    if re.search(r"[0-9%$#&@*\[\](){}<>]", sc.get("narration", "")):
        errs.append(f"{where}: narration has digits/symbols (write numbers as words): {sc['narration'][:60]}")
    if len(str(sc.get("popup", "")).split()) > 4 or len(str(sc.get("popup", ""))) > 18:
        errs.append(f"{where}: popup must be 1-4 words, max 18 chars: {sc.get('popup')!r}")
    acts = sc.get("actors") or []
    if not 1 <= len(acts) <= 3:
        errs.append(f"{where}: needs 1-3 actors")
    for a in acts:
        if a.get("name", "").lower() not in names:
            errs.append(f"{where}: actor {a.get('name')!r} is not a defined character")
        if a.get("pose") not in story.POSES:
            errs.append(f"{where}: pose {a.get('pose')!r}")
        if a.get("expression") not in story.EXPRESSIONS:
            errs.append(f"{where}: expression {a.get('expression')!r}")
        if a.get("prop", "none") not in PROPS:
            errs.append(f"{where}: prop {a.get('prop')!r} not in {sorted(PROPS)}")
        if a.get("position") not in story.POSITIONS:
            errs.append(f"{where}: position {a.get('position')!r}")
    if len({a.get("position") for a in acts}) != len(acts):
        errs.append(f"{where}: two actors share a position")
    spk = sc.get("speaker", "")
    if spk != "narrator" and spk.lower() not in {a.get("name", "").lower() for a in acts}:
        errs.append(f"{where}: speaker {spk!r} must be 'narrator' or an actor in the scene")


def main(path):
    d = json.load(open(path))
    errs = []
    lf = d.get("long_form") or {}
    for k in ("title", "alt_titles", "description", "hashtags", "tags", "thumbnail_prompt", "thumbnail_text",
              "thumbnail_icon", "characters", "chapters", "scenes"):
        if k not in lf:
            errs.append(f"long_form missing {k}")
    names = check_chars("long_form", lf.get("characters", []), errs)
    total = 0
    for i, sc in enumerate(lf.get("scenes", []), 1):
        check_scene(f"long scene {i}", sc, names, errs)
        if sc.get("scene_number") != i:
            errs.append(f"long scene {i}: scene_number should be {i}")
        if sc.get("chapter") not in lf.get("chapters", []):
            errs.append(f"long scene {i}: chapter {sc.get('chapter')!r} not in chapters")
        total += words(sc.get("narration", ""))
    th = lf.get("thumb")
    if th is not None:  # optional click-thumbnail spec (thumbs.py)
        if th.get("prop") not in THUMB_PROPS:
            errs.append(f"thumb prop {th.get('prop')!r} not in {sorted(THUMB_PROPS)}")
        if th.get("setting") not in story.SETTINGS:
            errs.append(f"thumb setting {th.get('setting')!r}")
        if len(f"{th.get('top', '')} {th.get('red', '')}") > 34 or not th.get("red"):
            errs.append("thumb top + red must be at most 34 characters, red required")
    if len(lf.get("title", "")) > 70:
        errs.append("long title over 70 chars")
    shorts = d.get("shorts", [])
    stats = []
    for j, sh in enumerate(shorts, 1):
        n2 = check_chars(f"short {j}", sh.get("characters", []), errs)
        w = 0
        for i, sc in enumerate(sh.get("scenes", []), 1):
            check_scene(f"short {j} scene {i}", sc, n2, errs)
            w += words(sc.get("narration", ""))
        if not 115 <= w <= 155:
            errs.append(f"short {j}: {w} words (want 125-145)")
        if sh.get("hashtags") is not None and not all(h.startswith("#") for h in sh["hashtags"]):
            errs.append(f"short {j}: hashtags must start with #")
        if len(sh.get("title", "")) > 60:
            errs.append(f"short {j}: title over 60 chars")
        stats.append(w)
    print(f"long: {len(lf.get('scenes', []))} scenes, {total} words (~{total / 150:.1f} min) | shorts words: {stats}")
    for e in errs[:60]:
        print("ERROR", e)
    print("OK" if not errs else f"{len(errs)} problem(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
