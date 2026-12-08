#!/usr/bin/env python3
"""
Beyond Explained: daily faceless explainer pipeline (cloud-only).

  Google News RSS -> Gemini (topic, research, script JSON)
  -> crayon scenes: drawn locally for free (IMAGE_MODE=drawn, default) or Gemini image (IMAGE_MODE=gemini, paid)
  -> edge-tts (narration + word timestamps)
  -> ffmpeg (Ken Burns motion, word-by-word captions, music, SFX)
  -> YouTube Data API v3 (upload, thumbnail, metadata)
  -> wipe the work dir

Modes:
  PLAN       only write the script JSON (used by the first GitHub Actions job)
  LONG_FORM  render + upload the 16:9 long-form video
  SHORTS     render + upload the 9:16 Shorts
  ALL        everything in one process

Examples:
  python main.py --mode PLAN --script-out /tmp/pipeline/script.json
  python main.py --mode LONG_FORM --script /tmp/pipeline/script.json
  python main.py --mode ALL --mock --no-upload     # free offline test of the render path
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import textwrap
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel

import cast
import drawn
import story
import render3d
import thumbs

log = logging.getLogger("pipeline")
T = TypeVar("T")

# --------------------------------------------------------------------------------------
# Configuration (everything can be overridden with env vars / GitHub repo variables)
# --------------------------------------------------------------------------------------


def env(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def env_bool(name: str, default: bool) -> bool:
    return str(env(name, str(default))).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    work_dir: Path = field(default_factory=lambda: Path(env("WORK_DIR", "/tmp/pipeline")))
    assets_dir: Path = field(default_factory=lambda: Path(env("ASSETS_DIR", str(Path(__file__).resolve().parent / "assets"))))
    channel_name: str = field(default_factory=lambda: env("CHANNEL_NAME", "Beyond Explained"))
    channel_url: str = field(default_factory=lambda: env("CHANNEL_URL", "https://www.youtube.com/@BeyondExplainedTV"))

    text_model: str = field(default_factory=lambda: env("GEMINI_TEXT_MODEL", "gemini-3.8-flash"))
    image_model: str = field(default_factory=lambda: env("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image"))
    fallback_image_model: str = field(default_factory=lambda: env("GEMINI_FALLBACK_IMAGE_MODEL", "gemini-nano-banana-2.1"))
    # story = free: vector cartoon cast acting over FLUX (Cloudflare free tier) or coded backgrounds (default);
    # gemini = AI image per scene (needs Gemini API credit); drawn = old crayon cards.
    image_mode: str = field(default_factory=lambda: (env("IMAGE_MODE") or "story").lower())
    # false on "Shorts only" days: skips writing and rendering the long video (saves free-tier calls)
    make_long_form: bool = field(default_factory=lambda: env_bool("MAKE_LONG_FORM", True))
    use_search_grounding: bool = field(default_factory=lambda: env_bool("USE_SEARCH_GROUNDING", True))

    voice: str = field(default_factory=lambda: env("TTS_VOICE", "en-GB-RyanNeural"))
    tts_rate: str = field(default_factory=lambda: env("TTS_RATE", "+6%"))

    long_minutes: int = field(default_factory=lambda: int(env("LONG_FORM_MINUTES", "12")))
    max_scenes: int = field(default_factory=lambda: int(env("MAX_SCENES", "70")))
    short_max_scenes: int = field(default_factory=lambda: int(env("SHORT_MAX_SCENES", "10")))
    num_shorts: int = field(default_factory=lambda: int(env("NUM_SHORTS", "3")))
    fps: int = field(default_factory=lambda: int(env("FPS", "30")))
    image_workers: int = field(default_factory=lambda: int(env("IMAGE_WORKERS", "3")))
    render_workers: int = field(default_factory=lambda: int(env("RENDER_WORKERS", str(max(1, (os.cpu_count() or 2) // 2)))))

    music_db: float = field(default_factory=lambda: float(env("MUSIC_DB", "-22")))
    sfx_db: float = field(default_factory=lambda: float(env("SFX_DB", "-14")))
    caption_font: str = field(default_factory=lambda: env("CAPTION_FONT", "Montserrat ExtraBold"))

    upload: bool = field(default_factory=lambda: env_bool("UPLOAD_TO_YOUTUBE", False))
    privacy: str = field(default_factory=lambda: env("UPLOAD_PRIVACY", "private"))

    @property
    def tmp(self) -> Path:
        return self.work_dir / "tmp"

    @property
    def out(self) -> Path:
        return self.work_dir / "out"


STYLE_ANCHOR = (
    "STYLE: polished flat 2D cartoon illustration like a modern animated YouTube explainer. Simple characters with "
    "big round heads, small black dot eyes, simple expressive eyebrows and mouths, short necks, clean bold dark "
    "outlines, flat soft colors with light cel shading. Detailed, believable real-world background (rooms, streets, "
    "landscapes, factories, labs, historical settings) drawn in the same clean cartoon style. Cinematic framing, "
    "clear focal point, warm natural lighting, rich but harmonious colors. Absolutely no text, letters, numbers, "
    "logos, watermarks, speech bubbles or captions in the image. Not photorealistic, not 3D, not anime, not crayon"
)

DISCLAIMER = (
    "This video is for educational and entertainment purposes only. It is not financial, medical or legal advice. "
    "Figures reflect reporting at the time of production. Illustrations are cartoon dramatizations."
)

SFX_KINDS = ("crayon_scribble", "paper_flip", "cash_register", "bass_thud")

NEWS_FEEDS = [
    "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/HEALTH?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=artificial+intelligence+when:1d&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=stock+market+OR+interest+rates+OR+inflation+when:1d&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=personal+finance+OR+credit+cards+OR+mortgage+rates+when:1d&hl=en-US&gl=US&ceid=US:en",
]

# --------------------------------------------------------------------------------------
# Small utilities
# --------------------------------------------------------------------------------------


def retry(fn: Callable[[], T], *, what: str, attempts: int = 5, base: float = 2.0) -> T:
    for i in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - we re-raise on the final attempt
            if i == attempts:
                raise
            wait = min(base ** i, 90) + random.random()
            log.warning("%s failed (attempt %d/%d): %s. Retrying in %.0fs", what, i, attempts, exc, wait)
            time.sleep(wait)
    raise RuntimeError("unreachable")


def run(cmd: list[str], *, cwd: Optional[Path] = None, what: str = "ffmpeg") -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-25:])
        raise RuntimeError(f"{what} failed (exit {proc.returncode}):\n{tail}")
    return proc


def ffprobe_duration(path: Path) -> float:
    proc = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
               what="ffprobe")
    return float(proc.stdout.strip())


def fmt_ts(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def styled(prompt: str) -> str:
    """Strip Midjourney flags and force the house style onto every image prompt."""
    prompt = re.sub(r"--\w+\s+\S+", "", prompt).strip().rstrip(",. ")
    if "STYLE: polished flat 2D cartoon" not in prompt:
        prompt = f"{prompt}. {STYLE_ANCHOR}"
    return prompt


def find_font_file() -> Optional[str]:
    if env("THUMB_FONT_FILE") and Path(env("THUMB_FONT_FILE")).exists():
        return env("THUMB_FONT_FILE")
    if shutil.which("fc-match"):
        for query in ("Montserrat:style=ExtraBold", "Montserrat:style=Black", "Fredoka:style=Bold"):
            try:
                path = subprocess.run(["fc-match", "-f", "%{file}", query], capture_output=True, text=True).stdout.strip()
                if path and ("ontserrat" in path or "redoka" in path):
                    return path
            except OSError:
                pass
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/System/Library/Fonts/Supplemental/Arial Black.ttf",
                 "/Library/Fonts/Arial Bold.ttf"):
        if Path(path).exists():
            return path
    return None


# --------------------------------------------------------------------------------------
# Schemas (no default values: the Gemini response_schema rejects them)
# --------------------------------------------------------------------------------------


class TopicPick(BaseModel):
    topic: str
    angle: str
    why_now: str
    source_headlines: list[str]


class ChapterPlan(BaseModel):
    title: str
    purpose: str
    beats: list[str]
    target_words: int


class Character(BaseModel):
    name: str
    look: str
    skin: str
    hair: str
    hair_color: str
    beard: bool
    glasses: bool
    outfit: str
    top: str
    bottom: str
    hat: str


class Actor(BaseModel):
    name: str
    pose: str
    expression: str
    position: str


class ShortScene(BaseModel):
    narration: str
    image_prompt: str
    setting: str
    background: str
    actors: list[Actor]
    speaker: str
    characters: list[str]
    card_text: str
    icon: str
    sfx: str


class ShortPlan(BaseModel):
    title: str
    description: str
    tags: list[str]
    characters: list[Character]
    scenes: list[ShortScene]


class ShortsPlan(BaseModel):
    shorts: list[ShortPlan]


class VideoPlan(BaseModel):
    title: str
    alt_titles: list[str]
    description: str
    tags: list[str]
    thumbnail_prompt: str
    thumbnail_text: str
    thumbnail_icon: str
    characters: list[Character]
    chapters: list[ChapterPlan]


class Scene(BaseModel):
    scene_number: int
    narration: str
    image_prompt: str
    setting: str
    background: str
    actors: list[Actor]
    speaker: str
    characters: list[str]
    card_text: str
    icon: str
    sfx: str


class ChapterScenes(BaseModel):
    scenes: list[Scene]


# --------------------------------------------------------------------------------------
# 1. Trend + script engine (Gemini)
# --------------------------------------------------------------------------------------

SYSTEM_PROMPT = f"""You are the head writer and director of "{{channel}}", a faceless animated YouTube channel that answers
the questions everybody secretly wants answered. Format: cartoon STORIES, not lectures. Every video follows a character
through a situation, so the viewer learns the answer by watching what happens to them.

WRITING (this is what makes videos go viral):
- Open with the strangest, most specific fact or image in the first 2 seconds, then the question it raises.
- Tell it as a story: a person (a railroad worker, a medieval guard, a cashier, a scientist, a CEO) wants something,
  hits a problem, and the twist is the answer. Use "he", "she", "they", concrete actions and sensory details.
- Short spoken sentences. One idea per sentence. Plain words a 12-year-old knows. Mild humor and personality.
- Build tension, then pay it off with a satisfying "so that's why" reveal. No filler, no "in this video".
- Accuracy: only real, well-established facts. Illustrative characters may be unnamed composites ("a worker"),
  but never invent events, numbers, quotes or studies, and never claim a made-up story really happened.
  Attribute fresh news ("reportedly"). Never give personal financial, medical or legal advice.

VISUALS: every scene has an image_prompt describing ONE illustrated cartoon frame: who is in it (use the character
names), what they are doing, their facial expression, the setting, and the camera framing (wide establishing shot,
medium shot, close-up on a face or object, over-the-shoulder, bird's-eye). Vary framing scene to scene like a film.
Show the idea literally and dramatically. No text, numbers or logos inside images. Never depict a real person's
likeness or a real company logo: real people become generic cartoon characters described by role.
{STYLE_ANCHOR}

characters: define every recurring character once with a precise, fixed visual description (age, hair, skin tone,
clothing colors, one distinctive item) so every frame draws them identically. Each scene lists which named
characters appear in it.

STAGING (the video is animated from these fields, so fill them carefully for EVERY scene):
- characters: each also gets fixed cartoon attributes. skin: one of {', '.join(cast.SKIN)}. hair: one of
  {', '.join(story.HAIRS)}. hair_color: one of {', '.join(cast.HAIR)}. beard, glasses: true/false. outfit: one of
  {', '.join(story.OUTFITS)} (pick what the role wears: scrubs for nurses, labcoat for scientists, suit for CEOs,
  uniform for police or soldiers, apron for cooks or cashiers, vest for workers, astronaut for space). top and bottom:
  hex colors like #E5533D, distinct per character. hat: one of {', '.join(story.HATS)}.
- setting: one of {', '.join(story.SETTINGS)}, the closest match to where the scene happens.
- background: a vivid description of the PLACE only (no people, no animals, no text), e.g. "a dusty 1880s railroad
  track crossing an empty desert at noon, telegraph poles, distant red mesas". Keep the same background text for
  consecutive scenes in the same place so the location stays consistent.
- actors: 1-3 characters on screen, each with pose (one of {', '.join(story.POSES)}), expression (one of
  {', '.join(story.EXPRESSIONS)}) and position (one of {', '.join(story.POSITIONS)}). Act the moment: shocked at
  reveals, thinking at questions, point when explaining, cheer at wins. Vary poses scene to scene.
- speaker: the actor's name when the narration is that character talking or thinking out loud, else "narrator".

Fallback cards (only used if images fail): card_text is 2-5 punchy words, icon is exactly one of:
{', '.join(drawn.ICONS)}.

TTS RULES for every narration field: plain spoken English, numbers written as words ("fifty billion dollars",
"twenty percent"), no symbols, no emojis, no stage directions, no brackets."""


def fetch_headlines(limit: int = 50) -> list[str]:
    import feedparser
    import requests

    seen: set[str] = set()
    headlines: list[str] = []
    for url in NEWS_FEEDS:
        try:
            resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (compatible; explainer-bot/1.0)"})
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except Exception as exc:  # noqa: BLE001
            log.warning("News feed failed (%s): %s", url[:70], exc)
            continue
        for entry in feed.entries[:15]:
            title = re.sub(r"\s+-\s+[^-]+$", "", entry.get("title", "")).strip()
            key = title.lower()
            if title and key not in seen:
                seen.add(key)
                headlines.append(f"- {title} ({entry.get('published', '')[:16]})")
    log.info("Collected %d headlines", len(headlines))
    if not headlines:
        raise RuntimeError("No headlines fetched from Google News RSS")
    return headlines[:limit]


def gemini_client():
    from google import genai

    key = env("GEMINI_API_KEY") or env("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    return genai.Client(api_key=key)


def image_client():
    """Images can use a separate key (a project with prepaid credit) so text stays on the free tier."""
    from google import genai

    key = env("GEMINI_IMAGE_API_KEY") or env("GEMINI_API_KEY") or env("GOOGLE_API_KEY")
    return genai.Client(api_key=key) if key else None


def gemini_json(client, cfg: Config, prompt: str, schema: type[BaseModel], temperature: float = 0.9) -> Any:
    from google.genai import types

    system = SYSTEM_PROMPT.replace("{channel}", cfg.channel_name)

    def call():
        resp = client.models.generate_content(
            model=cfg.text_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.text or "").strip())
        return schema.model_validate_json(text)

    return retry(call, what=f"Gemini {schema.__name__}")


def gemini_research(client, cfg: Config, pick: TopicPick) -> str:
    """Optional grounded research pass so the script uses real, current facts."""
    if not cfg.use_search_grounding:
        return ""
    from google.genai import types

    prompt = (
        f"Research this topic for a YouTube explainer published today ({dt.date.today():%B %d, %Y}).\n"
        f"Topic: {pick.topic}\nAngle: {pick.angle}\n\n"
        "Return 10-15 short bullet points of verified, current facts and figures (each with the outlet name), "
        "plus 3 bullets on how the underlying mechanism works and 3 on how it affects ordinary people's money. "
        "Flag anything uncertain as uncertain."
    )
    try:
        resp = retry(lambda: client.models.generate_content(
            model=cfg.text_model, contents=prompt,
            config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())], temperature=0.2),
        ), what="Gemini grounded research", attempts=3)
        notes = (resp.text or "").strip()
        log.info("Research notes: %d chars", len(notes))
        return notes
    except Exception as exc:  # noqa: BLE001 - research is a nice-to-have
        log.warning("Search grounding unavailable, continuing with headlines only: %s", exc)
        return ""


def recent_titles(limit: int = 60) -> list[str]:
    """Titles already on the channel, so we never repeat a topic. Empty if YouTube secrets are missing."""
    try:
        yt = youtube_client()
        ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
        uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        titles: list[str] = []
        token = None
        while len(titles) < limit:
            items = yt.playlistItems().list(part="snippet", playlistId=uploads, maxResults=50,
                                            pageToken=token).execute()
            titles += [it["snippet"]["title"] for it in items.get("items", [])]
            token = items.get("nextPageToken")
            if not token:
                break
        log.info("Found %d existing channel titles to avoid", len(titles))
        return titles
    except Exception as exc:  # noqa: BLE001 - nice to have
        log.info("Could not read existing titles (%s)", str(exc)[:100])
        return []


def _characters(chars) -> list[dict]:
    keys = ("skin", "hair", "hair_color", "beard", "glasses", "outfit", "top", "bottom", "hat")
    return [{"name": c.name.strip(), "look": c.look.strip(), **{k: getattr(c, k, None) for k in keys}}
            for c in chars if c.name.strip()]


def _staging(sc) -> dict:
    return {"setting": sc.setting.strip().lower(), "background": sc.background.strip(),
            "actors": [a.model_dump() for a in sc.actors], "speaker": sc.speaker.strip()}


def focus_line() -> str:
    """Batch runs give each job its own lane (TOPIC_FOCUS) so parallel jobs never pick the same topics."""
    focus = env("TOPIC_FOCUS")
    return (f"THIS BATCH'S LANE: every topic you pick must come from: {focus}. Stay strictly inside this lane.\n"
            if focus else "")


def plan_shorts(client, cfg: Config, today: str, headlines: str, avoid: list[str]) -> list[dict]:
    plan: ShortsPlan = gemini_json(client, cfg, f"""Today is {today}.
Trending headlines right now (use them for timely hooks when a strong curiosity question fits, otherwise ignore):
{headlines}

Titles already on the channel (never repeat these topics): {json.dumps(avoid) if avoid else '(none yet)'}
{focus_line()}
Write {cfg.num_shorts} YouTube Shorts. Each answers ONE question millions of people are curious about, the kind that
gets 10M+ views: "Why perfect railroads don't work", "How a mirror rigged a horse race", "Why cashiers keep winning
the lottery", "The instinct that makes you crash", "Why astronauts can't flush in space". Mix categories across the
{cfg.num_shorts}: everyday science, engineering, history, psychology, money and business, the human body, crime and
heists, nature, technology. At most one may hook into a trending headline. All facts must be true and well known.

For each Short:
- title: under 50 characters, a curiosity statement or "Why/How" question, no hashtags, no clickbait lies.
- description: one curious sentence.
- tags: 8 search tags.
- characters: 2-3 characters with fixed looks: the main character plus who they deal with (a boss, coworker,
  customer, doctor, scientist, rival). At least 4 of the 9 scenes show two actors reacting to each other, and the
  story moves through 2-3 different settings so it never feels static.
- scenes: exactly 9 scenes, 125-145 spoken words total (about 50-55 seconds). Each scene's narration is 1-2 short
  sentences (13-17 words). Scene 1 is the hook: the most surprising fact or image, under 8 words, then the story
  starts in scene 2. The final scene delivers the payoff and its last words loop naturally into scene 1.
- every scene: image_prompt (vertical 9:16 composition, subject large in the frame), the STAGING fields
  (setting, background, actors, speaker), characters, card_text, icon,
  sfx (one of: bass_thud, paper_flip, cash_register, crayon_scribble, none; bass_thud on the hook and big reveals,
  mostly none).""", ShortsPlan, temperature=1.0)
    shorts = []
    for sp in plan.shorts[: cfg.num_shorts]:
        shorts.append({
            "title": sp.title.strip()[:90],
            "description": sp.description.strip(),
            "tags": sp.tags,
            "characters": _characters(sp.characters),
            "scenes": [{"narration": sc.narration.strip(), "image_prompt": sc.image_prompt.strip(),
                        **_staging(sc), "characters": sc.characters, "card_text": sc.card_text.strip(),
                        "icon": sc.icon.strip().lower(),
                        "sfx": sc.sfx if sc.sfx in SFX_KINDS else "none"} for sc in sp.scenes],
        })
        log.info("Short planned: %s", sp.title)
    return shorts


def fact_check_short(client, cfg: Config, short: dict) -> dict:
    """Search-grounded pass that fixes wrong facts in the narration before any image is paid for."""
    if not cfg.use_search_grounding:
        return short
    from google.genai import types

    lines = [sc["narration"] for sc in short["scenes"]]
    prompt = (f"Fact-check this YouTube Short titled \"{short['title']}\" using Google Search. Fix any wrong year, "
              "number, place, name or claim, and soften anything uncertain (\"reportedly\"). Keep the wording, "
              "length and storytelling of correct lines exactly as they are. Numbers stay written as words.\n"
              f"Return ONLY a JSON array of exactly {len(lines)} strings, one per line, in order.\n\n"
              + json.dumps(lines, ensure_ascii=False))
    try:
        resp = retry(lambda: client.models.generate_content(
            model=cfg.text_model, contents=prompt,
            config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())], temperature=0.1),
        ), what="fact check", attempts=3)
        m = re.search(r"\[[\s\S]*\]", resp.text or "")
        fixed = json.loads(m.group(0)) if m else None
        if isinstance(fixed, list) and len(fixed) == len(lines) and all(isinstance(x, str) and x.strip() for x in fixed):
            changed = sum(1 for a_, b_ in zip(lines, fixed) if a_.strip() != b_.strip())
            for sc, line in zip(short["scenes"], fixed):
                sc["narration"] = line.strip()
            log.info("Fact check '%s': %d line(s) corrected", short["title"], changed)
        else:
            log.warning("Fact check '%s' returned an unusable answer, keeping the original", short["title"])
    except Exception as exc:  # noqa: BLE001
        log.warning("Fact check unavailable for '%s': %s", short["title"], exc)
    return short


def plan_script(client, cfg: Config) -> dict:
    today = dt.date.today().strftime("%A, %B %d, %Y")
    headlines = "\n".join(fetch_headlines())
    avoid = recent_titles()
    shorts = [fact_check_short(client, cfg, sh) for sh in plan_shorts(client, cfg, today, headlines, avoid)]
    script: dict[str, Any] = {"topic": shorts[0]["title"] if shorts else "",
                              "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                              "long_form": {"scenes": []}, "shorts": shorts}
    if not cfg.make_long_form:
        log.info("Shorts-only day: skipping the long-form script")
        return script

    pick: TopicPick = gemini_json(client, cfg, f"""Today is {today}. Live headlines:
{headlines}

Titles already on the channel (do not repeat): {json.dumps(avoid) if avoid else '(none yet)'}
{focus_line()}
Pick ONE subject for a long "Explained Like You're 5" or "How They Did It" story video: a company, person, invention,
scandal or event that is in the news right now or that huge numbers of people are curious about (examples of the
format: "NVIDIA Explained Like You're 5", "How Steve Jobs Actually Built Apple", "Why The Richest Company in History
Went Bankrupt", "The First Big Victim of the AI Bubble"). It needs a dramatic arc (humble start, big bet, twist,
consequences). Return the topic, the story angle, why it matters now, and any headlines you used.""", TopicPick)
    log.info("Long-form topic: %s", pick.topic)
    research = gemini_research(client, cfg, pick)
    total_words = cfg.long_minutes * 150
    context = f"""Today is {today}.
TOPIC: {pick.topic}
ANGLE: {pick.angle}
WHY NOW: {pick.why_now}
HEADLINES USED: {'; '.join(pick.source_headlines)}
RESEARCH NOTES:
{research or '(none, so rely only on widely established facts)'}"""

    plan: VideoPlan = gemini_json(client, cfg, f"""{context}

Plan a {cfg.long_minutes}-minute animated story video (about {total_words} spoken words).
- title: under 60 characters in a proven format ("X Explained Like You're 5", "How X Actually Did Y",
  "X: The Richest ... (And How He Did It)", "Why X Went Bankrupt"). Also 4 alt_titles.
- description: a 2-sentence curiosity hook. tags: 20 search tags, no '#'.
- thumbnail_prompt: one dramatic cartoon moment with a big readable facial expression, no text.
- thumbnail_text: 2-3 punchy words. thumbnail_icon: one fallback icon.
- characters: the 2-5 main characters (real people as generic cartoon characters described by role and look).
- chapters: exactly 6 with target_words summing to about {total_words}:
  1. Cold open: drop into the most dramatic moment, then rewind ("But to understand how we got here...") ~7%
  2. The humble beginning, explained like you're 5 with one simple everyday analogy ~17%
  3. The big bet or breakthrough, and how it actually works ~18%
  4. The twist nobody saw coming ~18%
  5. The consequences: who won, who lost, what it means for ordinary people ~25%
  6. Where it goes next, the lesson, and a question for the comments ~15%
  Each chapter gets 4-8 concrete story beats.""", VideoPlan)

    scenes: list[dict] = []
    previous_tail = ""
    for idx, chapter in enumerate(plan.chapters, start=1):
        n_scenes = max(3, round(chapter.target_words / 26))
        chunk: ChapterScenes = gemini_json(client, cfg, f"""{context}

VIDEO TITLE: {plan.title}
CHARACTERS: {json.dumps(_characters(plan.characters))}
FULL CHAPTER PLAN: {' | '.join(f'{i}. {c.title}' for i, c in enumerate(plan.chapters, 1))}

Write chapter {idx} of 6: "{chapter.title}". Purpose: {chapter.purpose}
Beats, in order: {json.dumps(chapter.beats)}
Previous lines (continue naturally, do not repeat): {previous_tail or '(this is the opening)'}

Write exactly {n_scenes} scenes, about {chapter.target_words} words total. Each scene's narration is 2 short spoken
sentences (22-30 words). Each scene gets an image_prompt for one cinematic cartoon frame (16:9) of that exact moment,
the STAGING fields (setting, background, actors, speaker), the characters in it, card_text, icon, and sfx (bass_thud on reveals, paper_flip on time jumps, cash_register on money
moments, otherwise none; about 1 in 5 scenes).
{'End with the lesson and a question viewers will want to answer in the comments.' if idx == 6 else ''}""",
                                         ChapterScenes, temperature=0.85)
        for scene in chunk.scenes:
            scenes.append({
                "scene_number": len(scenes) + 1,
                "narration": scene.narration.strip(),
                "image_prompt": scene.image_prompt.strip(),
                **_staging(scene),
                "characters": scene.characters,
                "card_text": scene.card_text.strip(),
                "icon": scene.icon.strip().lower(),
                "sfx": scene.sfx if scene.sfx in SFX_KINDS else "none",
                "chapter": chapter.title,
            })
        previous_tail = " ".join(s["narration"] for s in scenes[-2:])
        log.info("Chapter %d/6 '%s': %d scenes", idx, chapter.title, len(chunk.scenes))

    script["topic"] = pick.topic
    script["source_headlines"] = pick.source_headlines
    script["long_form"] = {
        "title": plan.title[:100],
        "alt_titles": plan.alt_titles,
        "description": plan.description,
        "hashtags": ["#explained", "#storytime", "#animation"],
        "tags": plan.tags,
        "thumbnail_prompt": plan.thumbnail_prompt,
        "thumbnail_text": plan.thumbnail_text,
        "thumbnail_icon": plan.thumbnail_icon.strip().lower(),
        "characters": _characters(plan.characters),
        "chapters": [c.title for c in plan.chapters],
        "scenes": scenes,
    }
    return script


def mock_script() -> dict:
    """Tiny built-in staged script for free test runs (no Gemini, no images API)."""
    chars = [
        {"name": "Hank", "look": "1880s railroad worker", "skin": "tan", "hair": "short", "hair_color": "brown",
         "beard": True, "glasses": False, "outfit": "vest", "top": "#C8553D", "bottom": "#3D4A5C", "hat": "flatcap"},
        {"name": "Dr. Ada", "look": "engineer", "skin": "deep", "hair": "bun", "hair_color": "black",
         "beard": False, "glasses": True, "outfit": "labcoat", "top": "#FFFFFF", "bottom": "#2F3B52", "hat": "none"},
    ]
    desert = "a dusty railroad track crossing an empty desert at noon, telegraph poles, distant red mesas"
    lab = "a bright engineering workshop with blueprints pinned on the wall and a workbench"
    beats = [
        ("Train wheels are never actually flat.", "desert", desert, [("Hank", "think", "shocked", "center")], "narrator", "bass_thud"),
        ("In the eighteen hundreds, a worker named Hank noticed something strange about every wheel he fixed.", "desert", desert,
         [("Hank", "point", "thinking", "left")], "narrator", "none"),
        ("Why are these wheels shaped like cones, he wondered.", "desert", desert, [("Hank", "shrug", "worried", "center")], "Hank", "none"),
        ("The engineer explained. On a curve, the outer wheel has to travel farther than the inner one.", "lab", lab,
         [("Dr. Ada", "point", "talk", "left"), ("Hank", "idle", "thinking", "right")], "Dr. Ada", "paper_flip"),
        ("The cone lets the train slide outward, so the outer wheel rolls on its wider part and covers more ground.", "lab", lab,
         [("Dr. Ada", "hold", "happy", "left"), ("Hank", "cheer", "shocked", "right")], "narrator", "bass_thud"),
        ("And that is why train wheels are never actually flat.", "desert", desert, [("Hank", "wave", "happy", "center")], "narrator", "none"),
    ]
    scenes = [{"narration": n, "image_prompt": n, "setting": st, "background": bg,
               "actors": [{"name": a, "pose": p, "expression": e, "position": pos} for a, p, e, pos in acts],
               "speaker": spk, "characters": [a for a, *_ in acts], "sfx": sfx} for n, st, bg, acts, spk, sfx in beats]
    return {
        "topic": "Mock run",
        "long_form": {
            "title": "MOCK: Why Train Wheels Are Never Flat",
            "description": "A free test render of the pipeline.",
            "hashtags": ["#explained"], "tags": ["test", "pipeline"],
            "thumbnail_prompt": "a shocked railroad worker", "thumbnail_text": "NOT FLAT?!",
            "characters": chars, "chapters": ["The hook", "The answer"],
            "scenes": [dict(sc, scene_number=i + 1, chapter="The hook" if i < 3 else "The answer")
                       for i, sc in enumerate(scenes)],
        },
        "shorts": [{"title": "MOCK: Why train wheels are never flat", "description": "Test short.",
                    "tags": ["test"], "characters": chars, "scenes": scenes}],
    }


# --------------------------------------------------------------------------------------
# 2. Images (Imagen -> Gemini image -> placeholder card)
# --------------------------------------------------------------------------------------


def placeholder_image(text: str, out: Path, size: tuple[int, int]) -> Path:
    w, h = size
    img = Image.new("RGB", size, "#F8F5EE")
    draw = ImageDraw.Draw(img)
    rng = random.Random(text)
    for _ in range(3):  # wobbly crayon border
        pts = [(rng.randint(20, 50), rng.randint(20, 50)), (w - rng.randint(20, 50), rng.randint(20, 50)),
               (w - rng.randint(20, 50), h - rng.randint(20, 50)), (rng.randint(20, 50), h - rng.randint(20, 50))]
        draw.line(pts + [pts[0]], fill=rng.choice(["#E63946", "#1D4ED8", "#F4B400", "#2A9D8F"]), width=6)
    font_path = find_font_file()
    font = ImageFont.truetype(font_path, size=max(28, w // 22)) if font_path else ImageFont.load_default()
    wrapped = textwrap.fill(text, width=24 if h > w else 34)
    draw.multiline_text((w / 2, h / 2), wrapped, font=font, fill="#2B2B2B", anchor="mm", align="center", spacing=14)
    img.save(out)
    return out


def card_spec(scene: dict) -> dict:
    """card_text + icon for a drawn scene (guessed from the narration when the script has none)."""
    narration = scene.get("narration", "")
    text = scene.get("card_text") or drawn.guess_card_text(narration)
    icon = scene.get("icon") if scene.get("icon") in drawn.ICONS else drawn.guess_icon(f"{text} {narration}")
    mood = None
    if env_bool("HOST", False):
        mood = scene.get("host_mood")
        if mood not in drawn.HOST_MOODS:
            mood = drawn.guess_mood(f"{text} {narration}")
    return {"text": text, "icon": icon, "seed": narration, "mood": mood}


def drawn_card(scene: dict, size: tuple[int, int], out: Path) -> Path:
    """Free still crayon card (used as the fallback image and for CHECK)."""
    spec = card_spec(scene)
    drawn.set_font_path(find_font_file())
    return drawn.draw_scene(spec["text"], spec["icon"], size, out.with_suffix(".png"), seed=spec["seed"],
                            mood=spec["mood"])


def character_refs(client, cfg: Config, characters: list[dict], work: Path, mock: bool) -> dict[str, bytes]:
    """One reference drawing per character, fed into every scene so they look identical in every frame."""
    refs: dict[str, bytes] = {}
    if cfg.image_mode != "gemini" or mock or client is None:
        return refs
    for i, ch in enumerate(characters[:4]):
        out = work / f"char_{i}.raw"
        prompt = (f"Character reference sheet: {ch['name']}, {ch['look']}. Full body, standing, front view, neutral "
                  "friendly expression, plain light grey background, nothing else in the frame")
        path = generate_image(client, cfg, prompt, "1:1", out, (1024, 1024), mock, fallback=lambda: None)
        if path and Path(path).exists():
            refs[ch["name"].lower()] = Path(path).read_bytes()
    log.info("Character references ready: %s", ", ".join(refs) or "none")
    return refs


def scene_image(client, cfg: Config, scene: dict, aspect: str, out: Path, size: tuple[int, int], mock: bool,
                refs: Optional[dict[str, bytes]] = None) -> Path:
    if cfg.image_mode != "gemini" or mock or client is None:
        return drawn_card(scene, size, out)
    names = [n.lower() for n in scene.get("characters") or []]
    use = [(n, refs[n]) for n in names if refs and n in refs]
    prompt = scene["image_prompt"]
    if use:
        prompt = (f"Draw this scene: {prompt}. The reference images show the characters "
                  f"{', '.join(n.title() for n, _ in use)}; keep their faces, hair, skin tone and clothing exactly the "
                  "same, but give them the pose and expression this scene needs")
    return generate_image(client, cfg, prompt, aspect, out, size, mock,
                          fallback=lambda: drawn_card(scene, size, out), refs=[b for _, b in use])


def generate_image(client, cfg: Config, prompt: str, aspect: str, out: Path, size: tuple[int, int], mock: bool,
                   fallback: Optional[Callable[[], Path]] = None, refs: Optional[list[bytes]] = None) -> Path:
    if mock or client is None:
        return placeholder_image(prompt, out.with_suffix(".png"), size)
    from google.genai import types

    full_prompt = styled(prompt)

    def make_with(model: str) -> Callable[[], None]:
        def imagen():
            resp = client.models.generate_images(
                model=model, prompt=full_prompt,
                config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio=aspect),
            )
            if not resp.generated_images:
                raise RuntimeError("no image returned (probably blocked by the safety filter)")
            out.write_bytes(resp.generated_images[0].image.image_bytes)

        def gemini_image():
            kwargs: dict[str, Any] = {"response_modalities": ["IMAGE"]}
            try:
                kwargs["image_config"] = types.ImageConfig(aspect_ratio=aspect)
            except (AttributeError, TypeError):
                pass
            contents: list[Any] = [types.Part.from_bytes(data=b, mime_type="image/png") for b in (refs or [])]
            contents.append(f"{full_prompt}. Aspect ratio {aspect}.")
            resp = client.models.generate_content(
                model=model, contents=contents, config=types.GenerateContentConfig(**kwargs),
            )
            for part in resp.candidates[0].content.parts:
                if getattr(part, "inline_data", None) and part.inline_data.data:
                    out.write_bytes(part.inline_data.data)
                    return
            raise RuntimeError("no image part in response")

        return imagen if model.startswith("imagen") and not refs else gemini_image

    for name, attempts in ((cfg.image_model, 3), (cfg.fallback_image_model, 2)):
        fn = make_with(name)
        try:
            retry(fn, what=f"{name} image {out.name}", attempts=attempts, base=3)
            with Image.open(out) as im:  # validate + normalize
                im.convert("RGB").save(out.with_suffix(".png"))
            return out.with_suffix(".png")
        except Exception as exc:  # noqa: BLE001
            log.warning("%s gave up on %s: %s", name, out.name, exc)
    log.error("All image models failed for %s, using a drawn card instead", out.name)
    return fallback() if fallback else placeholder_image(prompt, out.with_suffix(".png"), size)


# --------------------------------------------------------------------------------------
# 3. Voiceover (edge-tts, free, with word timestamps)
# --------------------------------------------------------------------------------------


@dataclass
class Word:
    text: str
    start: float
    end: float


async def _tts(text: str, voice: str, rate: str, mp3: Path) -> list[Word]:
    import edge_tts

    try:
        comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    except TypeError:  # edge-tts < 7 always emits word boundaries
        comm = edge_tts.Communicate(text, voice, rate=rate)
    words: list[Word] = []
    with open(mp3, "wb") as fh:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                fh.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))
    if mp3.stat().st_size < 1000:
        raise RuntimeError("edge-tts returned no audio")
    return words


def synthesize(cfg: Config, text: str, mp3: Path) -> tuple[list[Word], float]:
    words = retry(lambda: asyncio.run(_tts(text, cfg.voice, cfg.tts_rate, mp3)), what=f"TTS {mp3.name}")
    duration = ffprobe_duration(mp3)
    if not words:  # fallback: spread words evenly
        tokens = text.split()
        step = duration / max(1, len(tokens))
        words = [Word(t, i * step, (i + 1) * step) for i, t in enumerate(tokens)]
    return words, duration


# --------------------------------------------------------------------------------------
# 4. Captions (ASS, word-by-word, keyword colors)
# --------------------------------------------------------------------------------------

YELLOW = "&H003BD4FF&"  # #FFD43B in ASS BGR
RED = "&H004D4DFF&"     # #FF4D4D
WHITE = "&H00FFFFFF&"
MONEY_RE = re.compile(r"[$€£%]|\d|^(hundreds?|thousands?|millions?|billions?|trillions?|percent|dollars?|cents?|"
                      r"one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|"
                      r"eighty|ninety)$", re.I)
POWER_WORDS = {
    "ai", "why", "how", "secret", "secretly", "hidden", "nobody", "crash", "crashed", "bubble", "debt", "free",
    "risk", "warning", "never", "scam", "lose", "loses", "loser", "wins", "winner", "truth", "actually", "exactly",
    "biggest", "dangerous", "broke", "panic", "rich", "taxes", "inflation", "recession", "monopoly", "algorithm",
}


def ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def word_color(word: str) -> Optional[str]:
    clean = re.sub(r"[^\w$%€£]", "", word).lower()
    if MONEY_RE.search(clean):
        return YELLOW
    if clean in POWER_WORDS:
        return RED
    return None


def build_ass(words: list[Word], size: tuple[int, int], vertical: bool, font: str, high: bool = False) -> str:
    w, h = size
    fontsize, margin_v, per_line = (96, 560, 3) if vertical else (74, 110, 4)
    if high and vertical:  # story Shorts: captions sit in the open sky above the cast, never over faces
        margin_v = 1420
    max_chars = 15 if vertical else 30
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{fontsize},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,{7 if vertical else 6},3,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # group into chunks of 2-4 words, breaking on long pauses
    chunks: list[list[Word]] = []
    for word in words:
        line_len = sum(len(x.text) + 1 for x in chunks[-1]) + len(word.text) if chunks else 0
        if (not chunks or len(chunks[-1]) >= per_line or word.start - chunks[-1][-1].end > 0.6
                or (chunks[-1] and line_len > max_chars)):
            chunks.append([])
        chunks[-1].append(word)

    events = []
    for ci, chunk in enumerate(chunks):
        next_start = chunks[ci + 1][0].start if ci + 1 < len(chunks) else chunk[-1].end + 0.5
        chunk_end = min(chunk[-1].end + 0.25, next_start)
        for wi, active in enumerate(chunk):
            start = active.start
            end = chunk[wi + 1].start if wi + 1 < len(chunk) else chunk_end
            parts = []
            for word in chunk:
                text = re.sub(r"[{}\\]", "", word.text).upper()
                color = word_color(word.text) or WHITE
                if word is active:
                    parts.append(f"{{\\c{color}\\fscx118\\fscy118}}{text}{{\\c{WHITE}\\fscx100\\fscy100}}")
                else:
                    parts.append(f"{{\\c{color}}}{text}{{\\c{WHITE}}}")
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(max(end, start + 0.05))},Cap,,0,0,0,,{' '.join(parts)}")
    return header + "\n".join(events) + "\n"


# --------------------------------------------------------------------------------------
# 5. SFX (your files in assets/sfx override the built-in synthesized ones)
# --------------------------------------------------------------------------------------

SR = 48000


def _noise(n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.standard_normal(n).astype(np.float32)


def _smooth(x: np.ndarray, k: int) -> np.ndarray:
    return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same")


def synth_sfx(kind: str) -> np.ndarray:
    rng = np.random.default_rng(sum(map(ord, kind)))
    if kind == "paper_flip":
        n = int(0.38 * SR)
        t = np.arange(n) / SR
        sig = np.diff(_noise(n + 1, rng))  # bright, papery noise
        env = np.exp(-t * 14) * (1 + 0.8 * np.sin(2 * np.pi * 26 * t) ** 2)
        sig = sig * env
    elif kind == "crayon_scribble":
        n = int(0.65 * SR)
        t = np.arange(n) / SR
        band = _smooth(np.diff(_noise(n + 1, rng)), 6)
        strokes = np.abs(np.sin(2 * np.pi * 9 * t)) ** 1.5
        sig = band * strokes * np.minimum(1, t * 20) * np.minimum(1, (0.65 - t) * 10)
    elif kind == "cash_register":
        n = int(1.2 * SR)
        t = np.arange(n) / SR
        sig = sum(np.sin(2 * np.pi * f * t) * a for f, a in ((2093, 1.0), (2637, 0.6), (3136, 0.4), (4186, 0.2)))
        sig = sig * np.exp(-t * 4)
        click = np.zeros(n, dtype=np.float32)
        click[: int(0.03 * SR)] = _noise(int(0.03 * SR), rng) * np.linspace(1, 0, int(0.03 * SR))
        sig = sig + click * 0.8
    elif kind == "bass_thud":
        n = int(0.9 * SR)
        t = np.arange(n) / SR
        freq = 45 + 50 * np.exp(-t * 12)
        sig = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 5)
        sig = sig + _smooth(_noise(n, rng), 40) * np.exp(-t * 30) * 0.6
    else:
        return np.zeros(1, dtype=np.float32)
    sig = np.asarray(sig, dtype=np.float32)
    return sig / (np.max(np.abs(sig)) + 1e-9)


def load_sfx(cfg: Config, kind: str) -> np.ndarray:
    for ext in ("wav", "mp3", "ogg", "m4a"):
        path = cfg.assets_dir / "sfx" / f"{kind}.{ext}"
        if path.exists():
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                                 capture_output=True).stdout
            sig = np.frombuffer(raw, dtype=np.float32)
            if sig.size:
                return sig / (np.max(np.abs(sig)) + 1e-9)
    return synth_sfx(kind)


def write_wav(path: Path, mono: np.ndarray) -> None:
    pcm = (np.clip(mono, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# --------------------------------------------------------------------------------------
# 6. Video assembly (ffmpeg)
# --------------------------------------------------------------------------------------


@dataclass
class Segment:
    index: int
    narration: str
    image: Path
    audio: Path
    words: list[Word]
    duration: float
    sfx: str = "none"
    chapter: Optional[str] = None
    start: float = 0.0
    card: Optional[dict] = None  # set for drawn scenes: animated instead of Ken Burns
    stage: Optional[dict] = None  # set for story scenes: {"scene", "looks"} acted out by the vector cast


KEN_BURNS = [  # (zoom, x, y) expressions for ffmpeg zoompan; {n} = total frames
    ("1+0.12*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),           # slow zoom in
    ("1.12-0.12*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),        # slow zoom out
    ("1.10", "(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),                  # pan right
    ("1.10", "(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),              # pan left
    ("1.10", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/{n})"),              # pan up
    ("1.04+0.08*on/{n}", "(iw-iw/zoom)*0.3", "(ih-ih/zoom)*0.3"),         # drift into upper-left third
]


# Shots cut from one image like a film editor would: (zoom start, zoom end, focus x start, x end, y start, y end)
SHOTS = [
    (1.00, 1.07, 0.5, 0.5, 0.5, 0.5),      # wide, slow push in
    (1.45, 1.55, 0.30, 0.34, 0.35, 0.38),  # close-up, left subject
    (1.40, 1.50, 0.70, 0.66, 0.38, 0.40),  # close-up, right subject
    (1.30, 1.22, 0.5, 0.5, 0.62, 0.58),    # medium on the lower half, slow pull out
    (1.55, 1.62, 0.5, 0.5, 0.30, 0.33),    # tight on faces (upper middle)
]


def multi_shot(n: int, index: int, shots: int) -> tuple[str, str, str]:
    """zoompan expressions that hard-cut between `shots` framings of the same image (cuts every ~2.5-3.5 s)."""
    order = [0] + [1 + (index + k) % (len(SHOTS) - 1) for k in range(shots - 1)]
    bounds = [round(n * (k + 1) / shots) for k in range(shots)]
    zs, xs, ys = [], [], []
    a = 0
    for k, b in zip(order, bounds):
        z0, z1, fx0, fx1, fy0, fy1 = SHOTS[k]
        span = max(1, b - a)
        p = f"((on-{a})/{span})"
        zs.append((b, f"({z0}+({z1 - z0:.3f})*{p})"))
        xs.append((b, f"(iw-iw/zoom)*({fx0}+({fx1 - fx0:.3f})*{p})"))
        ys.append((b, f"(ih-ih/zoom)*({fy0}+({fy1 - fy0:.3f})*{p})"))
        a = b

    def chain(parts: list[tuple[int, str]]) -> str:
        expr = parts[-1][1]
        for b, e in reversed(parts[:-1]):
            expr = f"if(lt(on,{b}),{e},{expr})"
        return expr

    return chain(zs), chain(xs), chain(ys)


def render_segment(seg: Segment, out: Path, size: tuple[int, int], fps: int) -> Path:
    if seg.stage:
        try:
            rel = [Word(wd.text, wd.start - seg.start, wd.end - seg.start) for wd in seg.words]
            return story.animate_scene(seg.stage["scene"], seg.stage["looks"], seg.image, size, seg.duration, fps,
                                       out, rel, index=seg.index)
        except Exception as exc:  # noqa: BLE001
            log.warning("Story render failed for segment %d, using a drawn card: %s", seg.index, exc)
            seg.image = drawn_card({"narration": seg.narration}, size, out.with_name(f"card_{seg.index}.png"))
            seg.card = None
    if seg.card:
        try:
            drawn.set_font_path(find_font_file())
            return drawn.animate_scene(seg.card["text"], seg.card["icon"], size, seg.duration, fps, out,
                                       seed=seg.card["seed"], style=seg.index, mood=seg.card.get("mood"))
        except Exception as exc:  # noqa: BLE001 - fall back to the still card with Ken Burns
            log.warning("Animation failed for segment %d, using a still: %s", seg.index, exc)
    w, h = size
    n = max(1, round(seg.duration * fps))
    if env_bool("MULTI_SHOT", True) and seg.duration > 3.6:
        z, x, y = multi_shot(n, seg.index, max(2, min(4, round(seg.duration / 2.8))))
    else:
        z, x, y = (e.format(n=n) for e in KEN_BURNS[seg.index % len(KEN_BURNS)])
    up_w, up_h = w * 2, h * 2  # upscale first so zoompan's integer rounding doesn't jitter
    vf = (f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={up_w}:{up_h},"
          f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={w}x{h}:fps={fps},format=yuv420p")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(seg.image), "-vf", vf, "-frames:v", str(n), "-r", str(fps),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", str(out)], what=f"segment {seg.index}")
    return out


def pick_music(cfg: Config) -> Optional[Path]:
    music_dir = cfg.assets_dir / "music"
    tracks = [p for p in music_dir.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")] if music_dir.exists() else []
    if not tracks:
        if not env_bool("SYNTH_MUSIC", True):
            log.warning("No music in %s, rendering without background music", music_dir)
            return None
        import music
        out = cfg.tmp / f"music_{random.randrange(10**6)}.wav"
        cfg.tmp.mkdir(parents=True, exist_ok=True)
        log.info("No music files in %s: using an original synthesized track", music_dir)
        return music.make_track(out, seconds=64, seed=random.randrange(10**6))
    return random.choice(tracks)


def story_backgrounds(scenes: list[dict], work: Path, mock: bool) -> list[Optional[Path]]:
    """One FLUX background per distinct place (free Cloudflare tier); None = coded backdrop for that setting."""
    account, token = env("CLOUDFLARE_ACCOUNT_ID"), env("CLOUDFLARE_API_TOKEN")
    use_flux = bool(account and token) and not mock
    log.info("Backgrounds: %s", "FLUX via Cloudflare Workers AI (free tier)" if use_flux else "coded backdrops")
    if not use_flux:
        return [None] * len(scenes)
    keys = [(sc.get("background") or sc.get("setting") or "").strip() for sc in scenes]
    unique = list(dict.fromkeys(k for k in keys if k))
    paths: dict[str, Optional[Path]] = {}

    def make(i_k):
        i, k = i_k
        return k, story.flux_background(k, work / f"bg_{i:03d}.png", account, token)

    with ThreadPoolExecutor(max_workers=3) as ex:
        paths.update(ex.map(make, enumerate(unique)))
    log.info("Backgrounds: %d/%d generated", sum(1 for v in paths.values() if v), len(unique))
    return [paths.get(k) for k in keys]


def render_video(client, cfg: Config, scenes: list[dict], name: str, vertical: bool, mock: bool,
                 characters: Optional[list[dict]] = None) -> tuple[Path, list[Segment]]:
    size = (1080, 1920) if vertical else (1920, 1080)
    aspect = "9:16" if vertical else "16:9"
    work = cfg.tmp / name
    work.mkdir(parents=True, exist_ok=True)
    fps = cfg.fps

    looks: dict[str, Any] = {}
    if cfg.image_mode == "story":
        looks = {ch["name"].lower(): story.look_from(ch) for ch in (characters or []) if ch.get("name")}
        if render3d.enabled():  # Blender-rendered 3D sets and cast (RENDER_STYLE=3d)
            images = [None] * len(scenes)
            render3d.prepare(scenes, looks, size, cfg.tmp / "3dcache")
        else:
            images = story_backgrounds(scenes, work, mock)
    else:
        refs = character_refs(client, cfg, characters or [], work, mock)
        log.info("[%s] Generating %d images", name, len(scenes))
        with ThreadPoolExecutor(max_workers=cfg.image_workers) as ex:
            images = list(ex.map(
                lambda i_s: scene_image(client, cfg, i_s[1], aspect, work / f"img_{i_s[0]:04d}.raw", size, mock, refs),
                enumerate(scenes)))

    log.info("[%s] Synthesizing narration", name)
    with ThreadPoolExecutor(max_workers=int(env("TTS_WORKERS", "2"))) as ex:
        tts = list(ex.map(lambda i_s: synthesize(cfg, i_s[1]["narration"], work / f"vo_{i_s[0]:04d}.mp3"), enumerate(scenes)))

    gap = 0.35
    animate = (cfg.image_mode != "gemini" or mock or client is None) and env_bool("ANIMATE", True)
    segments: list[Segment] = []
    t = 0.0
    for i, (scene, image, (words, dur)) in enumerate(zip(scenes, images, tts)):
        seg_dur = dur + (1.2 if i == len(scenes) - 1 else gap)
        seg_dur = round(seg_dur * fps) / fps  # frame-exact so audio and video never drift
        segments.append(Segment(i, scene["narration"], image, work / f"vo_{i:04d}.mp3",
                                [Word(wd.text, wd.start + t, wd.end + t) for wd in words],
                                seg_dur, scene.get("sfx", "none"), scene.get("chapter"), t,
                                card_spec(scene) if animate and cfg.image_mode != "story" else None,
                                {"scene": scene, "looks": looks} if cfg.image_mode == "story" else None))
        t += seg_dur
    total = t
    log.info("[%s] Runtime %.1fs across %d scenes", name, total, len(segments))

    # narration track: pad every clip to its exact segment length, then concatenate
    concat_audio = work / "audio_list.txt"
    with open(concat_audio, "w") as fh:
        for seg in segments:
            padded = work / f"vo_{seg.index:04d}.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(seg.audio), "-af", "apad", "-t", f"{seg.duration:.4f}",
                 "-ar", str(SR), "-ac", "2", str(padded)], what="pad audio")
            fh.write(f"file '{padded.name}'\n")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_audio.name, "-c", "copy", "narration.wav"],
        cwd=work, what="concat narration")

    log.info("[%s] Rendering Ken Burns segments", name)
    with ThreadPoolExecutor(max_workers=cfg.render_workers) as ex:
        clips = list(ex.map(lambda s: render_segment(s, work / f"seg_{s.index:04d}.mp4", size, fps), segments))
    with open(work / "video_list.txt", "w") as fh:
        fh.writelines(f"file '{c.name}'\n" for c in clips)
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "video_list.txt", "-c", "copy", "silent.mp4"],
        cwd=work, what="concat video")

    # SFX track: one hit at the scene cut, at most one every 4 seconds
    sfx_track = np.zeros(int(total * SR) + SR, dtype=np.float32)
    gain = 10 ** (cfg.sfx_db / 20)
    cache: dict[str, np.ndarray] = {}
    last_hit = -99.0
    for seg in segments:
        kind = seg.sfx if seg.sfx in SFX_KINDS else None
        if vertical and seg.index == 0:
            kind = kind or "bass_thud"
        if not kind or seg.start - last_hit < 4:
            continue
        sig = cache.setdefault(kind, load_sfx(cfg, kind)) * gain
        start = int(max(0, seg.start - 0.05) * SR)
        end = min(len(sfx_track), start + len(sig))
        sfx_track[start:end] += sig[: end - start]
        last_hit = seg.start
    write_wav(work / "sfx.wav", sfx_track)

    all_words = [wd for seg in segments for wd in seg.words]
    (work / "captions.ass").write_text(build_ass(all_words, size, vertical, cfg.caption_font,
                                                     high=cfg.image_mode == "story"), encoding="utf-8")

    cfg.out.mkdir(parents=True, exist_ok=True)
    final = cfg.out / f"{name}.mp4"
    music = pick_music(cfg)
    inputs = ["-i", "silent.mp4", "-i", "narration.wav", "-i", "sfx.wav"]
    fmt = f"aformat=sample_rates={SR}:channel_layouts=stereo"
    filters = [f"[1:a]{fmt}[nar]", f"[2:a]{fmt}[sfx]"]
    mix_inputs = "[nar][sfx]"
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music.resolve())]
        filters.append(f"[3:a]{fmt},volume={cfg.music_db}dB,afade=t=in:d=2,afade=t=out:st={max(0, total - 3):.2f}:d=3[mus]")
        mix_inputs += "[mus]"
    n_mix = mix_inputs.count("[")
    filters.append(f"{mix_inputs}amix=inputs={n_mix}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,{fmt}[aout]")
    fonts_dir = env("FONTS_DIR", "/usr/share/fonts")
    sub = "subtitles=captions.ass" + (f":fontsdir={fonts_dir}" if Path(fonts_dir).exists() else "")
    filters.append(f"[0:v]{sub}[vout]")

    log.info("[%s] Final mix + captions", name)
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
         "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}",
         "-c:v", "libx264", "-preset", env("X264_PRESET", "faster"), "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final.resolve())],
        cwd=work, what="final render")
    log.info("[%s] Done: %s (%.1f MB)", name, final, final.stat().st_size / 1e6)
    return final, segments


def story_thumbnail(cfg: Config, lf: dict, mock: bool) -> Optional[Path]:
    """Thumbnail base = the most dramatic staged scene, re-acted with a shocked face, as a still frame."""
    try:
        scenes = lf.get("scenes") or []
        if not scenes or not lf.get("characters"):
            return None
        scene = dict(next((s for s in scenes if s.get("sfx") == "bass_thud"), scenes[0]))
        scene["actors"] = [dict(a, expression="shocked") for a in (scene.get("actors") or [])][:2]
        scene["speaker"] = "narrator"
        work = cfg.tmp / "thumb"
        work.mkdir(parents=True, exist_ok=True)
        bg = story_backgrounds([scene], work, mock)[0]
        looks = {ch["name"].lower(): story.look_from(ch) for ch in lf["characters"] if ch.get("name")}
        for a in scene["actors"]:  # push the cast to the right so the big text fits on the left
            a["position"] = "right" if a is scene["actors"][0] else "far_right"
        clip = story.animate_scene(scene, looks, bg, (1280, 720), 1 / cfg.fps, cfg.fps, work / "thumb.mp4", [], index=1,
                                   framing=(1.12, 0.95))
        out = work / "thumb_base.png"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-frames:v", "1", str(out)], what="thumbnail still")
        return out
    except Exception as exc:  # noqa: BLE001
        log.warning("Story thumbnail failed, using a drawn one: %s", exc)
        return None


def make_thumbnail(client, cfg: Config, script: dict, mock: bool) -> Path:
    lf = script["long_form"]
    if cfg.image_mode == "story" and lf.get("characters"):  # bold-hook thumbnail: panicked face + glowing object
        words = (lf.get("thumbnail_text") or lf.get("title", "")).upper().split()
        spec = lf.get("thumb") or {"top": " ".join(words[:-1]) if len(words) > 1 else "", "red": words[-1] if words else "",
                                    "prop": lf.get("thumbnail_icon") or "question",
                                    "setting": next((s.get("setting") for s in lf.get("scenes") or [] if s.get("setting")), "office")}
        try:
            return thumbs.render(spec, story.look_from(lf["characters"][0]), cfg.out / "thumbnail.jpg", seed=lf.get("title", ""))
        except Exception as exc:  # noqa: BLE001
            log.warning("Hook thumbnail failed, using the scene still: %s", exc)
    base = story_thumbnail(cfg, lf, mock) if cfg.image_mode == "story" else None
    if base:
        pass
    elif cfg.image_mode != "gemini" or mock or client is None:
        icon = lf.get("thumbnail_icon")
        if icon not in drawn.ICONS:
            icon = drawn.guess_icon(f"{lf.get('thumbnail_text', '')} {lf.get('title', '')}")
        drawn.set_font_path(find_font_file())
        base = drawn.draw_scene("", icon, (1280, 720), cfg.tmp / "thumb_base.png", seed=lf.get("title", ""),
                                layout="thumb", mood="shocked" if env_bool("HOST", False) else None)
    else:
        base = generate_image(client, cfg, lf["thumbnail_prompt"] + ", absolutely no text or letters in the image",
                              "16:9", cfg.tmp / "thumb_base.raw", (1280, 720), mock)
    img = ImageOps.fit(Image.open(base).convert("RGB"), (1280, 720))
    draw = ImageDraw.Draw(img)
    words = (lf.get("thumbnail_text") or "").upper().split()[:3]
    font_path = find_font_file()
    if words and font_path:
        size = 190
        while size > 60:
            font = ImageFont.truetype(font_path, size)
            if max(draw.textlength(wd, font=font) for wd in words) <= 560 and size * len(words) * 1.05 <= 640:
                break
            size -= 8
        y = 40
        for i, word in enumerate(words):
            fill = "#FF4D4D" if i == len(words) - 1 else "#111111"
            draw.text((52, y + 6), word, font=font, fill="#3A3A3A")
            draw.text((44, y), word, font=font, fill=fill, stroke_width=12, stroke_fill="#FFFFFF")
            y += int(size * 1.05)
    out = cfg.out / "thumbnail.jpg"
    cfg.out.mkdir(parents=True, exist_ok=True)
    quality = 92
    img.save(out, "JPEG", quality=quality)
    while out.stat().st_size > 1_900_000 and quality > 50:
        quality -= 10
        img.save(out, "JPEG", quality=quality)
    return out


# --------------------------------------------------------------------------------------
# 7. YouTube upload
# --------------------------------------------------------------------------------------

YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube"]


def youtube_client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    missing = [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if not env(k)]
    if missing:
        raise RuntimeError(f"Missing YouTube secrets: {', '.join(missing)}")
    creds = Credentials(None, refresh_token=env("YT_REFRESH_TOKEN"), client_id=env("YT_CLIENT_ID"),
                        client_secret=env("YT_CLIENT_SECRET"), token_uri="https://oauth2.googleapis.com/token",
                        scopes=YT_SCOPES)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def clean_tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for tag in tags:
        tag = re.sub(r"[<>,#\"]", "", tag).strip()
        if tag and total + len(tag) + 3 <= 450:
            out.append(tag)
            total += len(tag) + 3
    return out


def publish_time(title: str) -> Optional[str]:
    """Scheduled public time for this title from SCHEDULE_FILE (only when SCHEDULE_PUBLISH=true), if still ahead."""
    if not env_bool("SCHEDULE_PUBLISH", False):
        return None
    path = Path(env("SCHEDULE_FILE", str(Path(__file__).resolve().parent / "scripts/batch/schedule.json")))
    if not path.exists():
        return None
    key = re.sub(r"\s*#shorts\s*$", "", title, flags=re.I).strip().lower()
    when = {k.strip().lower(): v for k, v in json.loads(path.read_text()).items()}.get(key)
    if not when:
        return None
    if dt.datetime.fromisoformat(when.replace("Z", "+00:00")) <= dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=30):
        log.warning("Scheduled time for '%s' has passed; uploading as private for you to publish", title)
        return None
    return when


def upload_video(yt, cfg: Config, path: Path, title: str, description: str, tags: list[str],
                 thumbnail: Optional[Path] = None, schedule_key: Optional[str] = None) -> str:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    when = publish_time(schedule_key or title)  # the schedule knows a video by the title it was rendered with

    body = {
        "snippet": {
            "title": re.sub(r"[<>]", "", title)[:100],
            "description": re.sub(r"[<>]", "", description)[:4900],
            "tags": clean_tags(tags),
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": "private" if when else cfg.privacy,
            **({"publishAt": when} if when else {}),
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,  # AI-generated voice + images disclosure
            "embeddable": True,
        },
    }
    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media,
                                 notifySubscribers=cfg.privacy == "public")
    response, errors = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                log.info("Uploading %s: %d%%", path.name, int(status.progress() * 100))
        except HttpError as exc:
            if exc.resp.status in (500, 502, 503, 504) and errors < 8:
                errors += 1
                time.sleep(min(2 ** errors, 60))
                continue
            raise
        except (ConnectionError, TimeoutError, OSError) as exc:
            if errors < 8:
                errors += 1
                log.warning("Upload connection error (%s), retrying", exc)
                time.sleep(min(2 ** errors, 60))
                continue
            raise
    video_id = response["id"]
    log.info("Uploaded %s -> https://youtu.be/%s (%s)", path.name, video_id,
             f"goes public {when}" if when else cfg.privacy)
    if thumbnail:
        try:
            yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumbnail), mimetype="image/jpeg")).execute()
            log.info("Thumbnail set")
        except HttpError as exc:
            log.warning("Thumbnail upload failed (is the channel phone-verified?): %s", exc)
    return video_id


def upload_or_queue(yt, cfg: Config, path: Path, title: str, description: str, tags: list[str],
                    thumbnail: Optional[Path] = None) -> str:
    """Upload; if YouTube refuses (e.g. the daily upload quota), leave a pending/*.json so it can go up later.
    QUEUE_ONLY=true skips the upload and just queues it, so a new batch waits its turn behind an older queue."""
    def queue() -> Path:
        pending = cfg.out / "pending"
        pending.mkdir(parents=True, exist_ok=True)
        (pending / f"{path.stem}.json").write_text(json.dumps({
            "file": path.name, "title": title, "description": description, "tags": tags,
            "thumbnail": thumbnail.name if thumbnail else None}, indent=1, ensure_ascii=False))
        return pending

    if env_bool("QUEUE_ONLY", False):
        log.info("Queued %s for the daily upload run (QUEUE_ONLY)", path.name)
        queue()
        return "queued"
    try:
        return upload_video(yt, cfg, path, title, description, tags, thumbnail)
    except Exception:
        log.warning("Upload of %s failed; queued in %s for a later run", path.name, queue())
        raise


METADATA_FILE = Path(__file__).resolve().parent / "scripts" / "metadata.json"


def _bare(title: str) -> str:
    return re.sub(r"\s*#shorts\s*$", "", title, flags=re.I).strip().lower()


def script_look(title: str) -> Optional[Any]:
    """The main character's look for a pre-written long video, found by its original title."""
    for f in sorted((Path(__file__).resolve().parent / "scripts").glob("batch*/slot-*.json")):
        lf = json.loads(f.read_text()).get("long_form") or {}
        if _bare(lf.get("title", "")) == _bare(title) and lf.get("characters"):
            return story.look_from(lf["characters"][0])
    return None


def apply_metadata(cfg: Config, meta: dict, video: Path) -> tuple[str, str, list[str], Optional[Path]]:
    """Upgraded title / hook / hashtags (scripts/metadata.json) and a fresh click thumbnail for a queued video."""
    title, desc, tags = meta["title"], meta["description"], list(meta.get("tags") or [])
    thumb = video.parent / meta["thumbnail"] if meta.get("thumbnail") else None
    over = (json.loads(METADATA_FILE.read_text()) if METADATA_FILE.exists() else {}).get(_bare(title))
    if not over:
        return title, desc, tags, thumb
    paras = desc.split("\n\n")
    paras[0] = over["hook"]
    if paras[-1].lstrip().startswith("#"):
        paras[-1] = over["hashtags"]
    else:
        paras.append(over["hashtags"])
    tags = [h.lstrip("#") for h in over["hashtags"].split()] + tags
    if over.get("thumb"):
        try:
            thumb = thumbs.render(over["thumb"], script_look(title), video.parent / "thumbnail_v2.jpg", seed=title)
        except Exception as exc:  # noqa: BLE001 - the old thumbnail is still fine
            log.warning("New thumbnail failed for %s: %s", title, exc)
    return over["title"], "\n\n".join(paras), tags, thumb


def upload_pending(cfg: Config, root: Path) -> int:
    """Upload every queued video under root (downloaded artifacts), skipping titles already on the channel."""
    yt = youtube_client()
    have = {t.strip().lower() for t in recent_titles(200)}
    done = failed = 0
    def run_id(p_: Path) -> int:  # artifacts are downloaded as <root>/<batch run id>/<artifact>/...
        top = p_.relative_to(root).parts[0]
        return int(top) if top.isdigit() else 0

    by_title: dict[str, Path] = {}  # same title in two batch runs (a re-render): keep the newest run's video
    for p_ in root.rglob("pending/*.json"):
        key = json.loads(p_.read_text())["title"].strip().lower()
        if key not in by_title or run_id(p_) > run_id(by_title[key]):
            by_title[key] = p_
    try:
        long_id = latest_long_id(channel_videos(yt))
    except Exception as exc:  # noqa: BLE001 - links are a nice-to-have
        log.warning("Could not find the latest long video: %s", exc)
        long_id = None
    queued = sorted(by_title.values(),  # earliest scheduled first, so nothing misses its slot
                    key=lambda p_: publish_time(json.loads(p_.read_text())["title"]) or "9999")
    for meta_path in queued:
        meta = json.loads(meta_path.read_text())
        if meta["title"].strip().lower() in have:
            log.info("Already on the channel, skipping: %s", meta["title"])
            continue
        video = meta_path.parent.parent / meta["file"]
        title, description, tags, thumb = apply_metadata(cfg, meta, video)
        if title.strip().lower() in have:
            log.info("Already on the channel, skipping: %s", title)
            continue
        description = with_header(description, promo_header(cfg, long_id, "#shorts" in title.lower()))
        try:
            upload_video(yt, cfg, video, title, description, tags, thumb, schedule_key=meta["title"])
            done += 1
        except Exception as exc:  # noqa: BLE001
            log.error("Upload failed for %s: %s", title, str(exc)[:200])
            failed += 1
            if "quota" in str(exc).lower() or "limit" in str(exc).lower():
                log.error("YouTube upload limit reached; run this again tomorrow (already-uploaded ones are skipped)")
                break
    log.info("Pending uploads: %d uploaded, %d failed", done, failed)
    return 0 if not failed else 1


PROMO_MARK = "🔔 Subscribe"


def channel_videos(yt) -> list[dict]:
    """Every video on the channel with snippet + status (cheap: 1 quota unit per 50)."""
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids: list[str] = []
    token = None
    while True:
        page = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50,
                                       pageToken=token).execute()
        ids += [it["contentDetails"]["videoId"] for it in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    videos: list[dict] = []
    for i in range(0, len(ids), 50):
        videos += yt.videos().list(part="snippet,status", id=",".join(ids[i:i + 50])).execute().get("items", [])
    return videos


def is_short(video: dict) -> bool:
    return "#shorts" in video["snippet"]["title"].lower()


def latest_long_id(videos: list[dict]) -> Optional[str]:
    """Newest public long video: Shorts point their viewers at it."""
    longs = [v for v in videos if not is_short(v) and v["status"]["privacyStatus"] == "public"]
    longs.sort(key=lambda v: v["snippet"]["publishedAt"], reverse=True)
    return longs[0]["id"] if longs else None


def promo_header(cfg: Config, long_id: Optional[str], short: bool) -> str:
    """Top-of-description lines: the subscribe link (opens the subscribe prompt) and, on Shorts, the full story."""
    sub = f"{PROMO_MARK} for a new story every day: {cfg.channel_url}?sub_confirmation=1"
    if short and long_id:
        return f"▶ Watch the full story: https://youtu.be/{long_id}\n{sub}"
    return sub


def with_header(description: str, header: str) -> str:
    lines = description.split("\n")
    while lines and (lines[0].startswith("▶ Watch the full story") or lines[0].startswith(PROMO_MARK) or not lines[0].strip()):
        lines.pop(0)  # replace an older header
    return header + "\n\n" + "\n".join(lines)


def promote(cfg: Config) -> int:
    """One-off: add the subscribe / full-story header to videos already on the channel (public or scheduled)."""
    yt = youtube_client()
    videos = channel_videos(yt)
    long_id = latest_long_id(videos)
    changed = 0
    for v in videos:
        st = v["status"]
        if st["privacyStatus"] != "public" and not st.get("publishAt"):
            continue  # private on purpose
        sn = v["snippet"]
        want = with_header(sn.get("description", ""), promo_header(cfg, long_id, is_short(v)))
        if want == sn.get("description", ""):
            continue
        body = {"id": v["id"], "snippet": {"title": sn["title"], "description": want[:4900],
                                           "categoryId": sn.get("categoryId", "27"), "tags": sn.get("tags", []),
                                           "defaultLanguage": sn.get("defaultLanguage", "en"),
                                           "defaultAudioLanguage": sn.get("defaultAudioLanguage", "en")}}
        yt.videos().update(part="snippet", body=body).execute()
        changed += 1
        log.info("Added subscribe/full-story links: %s", sn["title"])
    log.info("Promote: %d videos updated (full story -> %s)", changed, long_id)
    return 0


# --------------------------------------------------------------------------------------
# Producers
# --------------------------------------------------------------------------------------


def cap_scenes(scenes: list[dict], cap: int) -> list[dict]:
    """Merge neighbouring scenes so we never generate more than `cap` images."""
    if cap <= 0 or len(scenes) <= cap:
        return scenes
    groups = np.array_split(np.arange(len(scenes)), cap)
    merged = []
    for i, group in enumerate(groups):
        first = scenes[int(group[0])]
        merged.append({**first, "scene_number": i + 1,
                       "narration": " ".join(scenes[int(j)]["narration"] for j in group),
                       "sfx": next((scenes[int(j)].get("sfx") for j in group if scenes[int(j)].get("sfx") in SFX_KINDS), "none")})
    log.info("Capped %d scenes to %d images", len(scenes), len(merged))
    return merged


def chapter_block(segments: list[Segment]) -> str:
    marks: list[tuple[float, str]] = []
    for seg in segments:
        if seg.chapter and (not marks or marks[-1][1] != seg.chapter):
            marks.append((seg.start, seg.chapter))
    if not marks:
        return ""
    marks[0] = (0.0, marks[0][1])
    kept = [marks[0]]
    for mark in marks[1:]:  # YouTube needs chapters at least 10 seconds apart
        if mark[0] - kept[-1][0] >= 10:
            kept.append(mark)
    marks = kept
    if len(marks) < 3:  # YouTube needs at least 3 chapters
        return ""
    return "⏱️ CHAPTERS\n" + "\n".join(f"{fmt_ts(t)} {title}" for t, title in marks)


def produce_long_form(client, cfg: Config, script: dict, mock: bool, yt) -> dict:
    lf = script["long_form"]
    if not cfg.make_long_form or not lf.get("scenes"):
        log.info("No long-form video today (Shorts-only day)")
        return {"skipped": "shorts-only day"}
    scenes = cap_scenes(lf["scenes"], cfg.max_scenes)
    video, segments = render_video(client, cfg, scenes, "long_form", vertical=False, mock=mock,
                                   characters=lf.get("characters"))
    thumb = make_thumbnail(client, cfg, script, mock)
    hashtags = " ".join(lf.get("hashtags") or ["#explained", "#storytime", "#animation"])
    description = "\n\n".join(filter(None, [
        lf["description"].strip(),
        "A new full story every day, plus daily Shorts. Subscribe so you don't miss the next one.",
        chapter_block(segments), f"More stories: {cfg.channel_url}", DISCLAIMER, hashtags]))
    result = {"file": str(video), "thumbnail": str(thumb), "title": lf["title"], "description": description}
    if yt:
        result["video_id"] = upload_or_queue(yt, cfg, video, lf["title"], description, lf.get("tags", []), thumb)
    return result


def produce_shorts(client, cfg: Config, script: dict, mock: bool, yt) -> list[dict]:
    results = []
    for i, short in enumerate(script.get("shorts", [])[: cfg.num_shorts], start=1):
        try:
            scenes = cap_scenes(short["scenes"], cfg.short_max_scenes)
            video, segments = render_video(client, cfg, scenes, f"short_{i}", vertical=True, mock=mock,
                                           characters=short.get("characters"))
            runtime = segments[-1].start + segments[-1].duration
            if runtime > 59:
                log.warning("Short %d runs %.0fs (over a minute)", i, runtime)
            title = short["title"] if "#shorts" in short["title"].lower() else f"{short['title']} #shorts"
            tags_line = " ".join((short.get("hashtags") or ["#explained", "#didyouknow"])[:3] + ["#shorts"])
            description = "\n\n".join([short.get("description", ""), "Follow for a new 60-second story every day.",
                                       f"More stories: {cfg.channel_url}", tags_line])
            result = {"file": str(video), "title": title}
            if yt:
                result["video_id"] = upload_or_queue(yt, cfg, video, title, description,
                                                     (short.get("tags") or [])[:12] + ["shorts"])
            results.append(result)
        except Exception as exc:  # noqa: BLE001 - one bad short shouldn't kill the others
            log.exception("Short %d failed: %s", i, exc)
            results.append({"error": str(exc)})
    return results


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


def check_credentials(cfg: Config) -> int:
    """Cheap test of every secret: no images, no rendering, no uploads."""
    ok = True
    try:
        client = gemini_client()
        names = sorted(m.name.replace("models/", "") for m in client.models.list())
        log.info("Models this key can use: %s", ", ".join(n for n in names if "gemini" in n or "imagen" in n))
        working_text = []
        for model in [cfg.text_model] + [n for n in ("gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash",
                                                     "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-4-neon")
                                         if n != cfg.text_model]:
            try:
                client.models.generate_content(model=model, contents="Reply with the single word OK.")
                working_text.append(model)
                log.info("Text model %s: works", model)
            except Exception as exc:  # noqa: BLE001
                log.info("Text model %s: unavailable (%s)", model, str(exc)[:120])
        if cfg.text_model not in working_text:
            ok = False
            log.error("Configured text model %s does not work. Set repo variable GEMINI_TEXT_MODEL to one of: %s",
                      cfg.text_model, working_text)
        tmp = Path(env("WORK_DIR", "/tmp/pipeline")) / "check"
        tmp.mkdir(parents=True, exist_ok=True)
        if cfg.image_mode != "gemini":
            drawn_card({"narration": "Fifty billion dollars", "card_text": "$50B", "icon": "money"},
                       (640, 360), tmp / "drawn.raw")
            log.info("Images: drawn locally for free (IMAGE_MODE=%s), no image API needed", cfg.image_mode)
        for model in ((cfg.image_model, cfg.fallback_image_model) if cfg.image_mode == "gemini" else ()):
            try:
                cfg_one = Config()
                cfg_one.image_model = model
                cfg_one.fallback_image_model = model
                from google.genai import types  # noqa: F401
                path = generate_image(image_client(), cfg_one, "a cashier counting coins behind a counter", "16:9",
                                      tmp / f"{model}.raw", (640, 360), mock=False)
                with Image.open(path) as im:
                    real = im.size != (640, 360)
                log.info("Image model %s: %s", model, "works" if real else "FAILED (placeholder used)")
                if model == cfg.image_model and not real:
                    ok = False
            except Exception as exc:  # noqa: BLE001
                log.error("Image model %s check failed: %s", model, exc)
                ok = False
    except Exception as exc:  # noqa: BLE001
        log.error("Gemini check FAILED: %s", exc)
        ok = False
    try:
        yt = youtube_client()
        items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
        if not items:
            raise RuntimeError("signed-in account has no YouTube channel")
        log.info("YouTube login works: channel '%s'", items[0]["snippet"]["title"])
    except Exception as exc:  # noqa: BLE001
        log.error("YouTube check FAILED: %s", exc)
        ok = False
    log.info("All credentials OK" if ok else "Some credentials are wrong, see errors above")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Beyond Explained daily video pipeline")
    parser.add_argument("--mode", choices=["CHECK", "PLAN", "LONG_FORM", "SHORTS", "ALL", "UPLOAD_PENDING", "PROMOTE"], default=env("MODE", "ALL"))
    parser.add_argument("--script", help="Use an existing script JSON instead of planning a new one")
    parser.add_argument("--script-out", help="Write the script JSON here")
    parser.add_argument("--mock", action="store_true", help="No Gemini/Imagen calls: placeholder images + mock script")
    parser.add_argument("--no-upload", action="store_true", help="Render only, never upload")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    cfg = Config()
    if args.mode == "UPLOAD_PENDING":
        return upload_pending(cfg, Path(args.script or cfg.out))
    if args.mode == "PROMOTE":
        return promote(cfg)
    if args.mode == "CHECK":
        return check_credentials(cfg)
    if args.no_upload or args.mock:
        cfg.upload = False
    for tool in ("ffmpeg", "ffprobe"):
        if args.mode != "PLAN" and not shutil.which(tool):
            log.error("%s is not installed", tool)
            return 1

    cfg.tmp.mkdir(parents=True, exist_ok=True)
    ok = False
    try:
        render_only = bool(args.script and Path(args.script).exists())
        client = None if args.mock or render_only else gemini_client()  # text: only needed to write scripts
        img = image_client() if cfg.image_mode == "gemini" and not args.mock else None
        if args.script and Path(args.script).exists():
            script = json.loads(Path(args.script).read_text())
            log.info("Loaded script: %s", script.get("topic"))
        elif args.mock:
            script = mock_script()
        else:
            script = plan_script(client, cfg)
        if args.script_out:
            Path(args.script_out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.script_out).write_text(json.dumps(script, indent=2, ensure_ascii=False))
            log.info("Script written to %s", args.script_out)
        if args.mode == "PLAN":
            ok = True
            return 0

        yt = youtube_client() if cfg.upload else None
        summary: dict[str, Any] = {"topic": script.get("topic"), "privacy": cfg.privacy if yt else "not uploaded"}
        failed = False
        if args.mode in ("LONG_FORM", "ALL"):
            try:
                summary["long_form"] = produce_long_form(img, cfg, script, args.mock, yt)
            except Exception as exc:  # noqa: BLE001
                log.exception("Long-form failed: %s", exc)
                summary["long_form"] = {"error": str(exc)}
                failed = True
        if args.mode in ("SHORTS", "ALL"):
            summary["shorts"] = produce_shorts(img, cfg, script, args.mock, yt)
            failed = failed or any("error" in s for s in summary["shorts"])
        cfg.out.mkdir(parents=True, exist_ok=True)
        (cfg.out / f"summary_{args.mode.lower()}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        ok = not failed
        return 0 if ok else 1
    except Exception as exc:  # noqa: BLE001
        log.exception("Pipeline failed: %s", exc)
        return 1
    finally:
        shutil.rmtree(cfg.tmp, ignore_errors=True)
        if ok and cfg.upload and not (cfg.out / "pending").exists():  # queued videos must survive for the queue
            shutil.rmtree(cfg.out, ignore_errors=True)  # uploaded, so nothing worth keeping
            log.info("Work directory wiped")


if __name__ == "__main__":
    sys.exit(main())
