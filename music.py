"""Original background music, synthesized (no licensing): a light, bouncy explainer loop of plucked chords,
a walking bass, soft kick/shaker and a little marimba melody. Different seed = different key, tempo and tune."""

from __future__ import annotations

import random
import wave
from pathlib import Path

import numpy as np

SR = 48000
PROGS = [[0, 7, 9, 5], [0, 5, 7, 5], [9, 5, 0, 7], [0, 9, 5, 7]]  # I-V-vi-IV and friends (semitones from key)
MAJOR = [0, 2, 4, 5, 7, 9, 11]


def _env(n, attack=0.004, decay=0.25):
    t = np.arange(n) / SR
    return np.minimum(1, t / attack) * np.exp(-t / decay)


def _pluck(f, dur, decay=0.3, bright=3):
    n = int(dur * SR)
    t = np.arange(n) / SR
    sig = sum(np.sin(2 * np.pi * f * h * t) / h ** 1.6 for h in range(1, bright + 1))
    return sig * _env(n, decay=decay)


def _marimba(f, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * f * 4 * t) * np.exp(-t / 0.05)) * _env(n, 0.002, 0.18)


def _kick(dur=0.25):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 50 + 70 * np.exp(-t / 0.04)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)


def _shaker(dur=0.06, rng=None):
    n = int(dur * SR)
    noise = (rng or np.random.default_rng(0)).standard_normal(n)
    noise = np.convolve(noise, np.ones(6) / 6, mode="same")  # soften the top end
    return noise * _env(n, 0.002, 0.02) * 0.25


def make_track(out: Path, seconds: float = 64, seed: int = 0) -> Path:
    r = random.Random(seed)
    rng = np.random.default_rng(seed)
    bpm = r.choice([96, 100, 104, 110, 116])
    key = r.choice([0, 2, 3, 5, 7, 8, 10]) - 12  # semitones relative to C4
    prog = r.choice(PROGS)
    beat = 60 / bpm
    bar = beat * 4
    bars = int(seconds / bar) + 1
    total = np.zeros(int((bars * bar + 2) * SR))

    def note(semi):
        return 261.63 * 2 ** ((semi + key) / 12)

    def add(sig, t, gain):
        i = int(t * SR)
        j = min(len(total), i + len(sig))
        total[i:j] += sig[: j - i] * gain

    melody_rhythm = r.choice([[0, 1, 1.5, 2.5, 3], [0, 0.5, 1.5, 2, 3], [0, 1.5, 2, 3, 3.5]])
    motif = [r.choice(MAJOR) for _ in melody_rhythm]
    for b in range(bars):
        root = prog[b % 4]
        t0 = b * bar
        chord = [root, root + 4 if (root % 12) in (0, 5, 7) else root + 3, root + 7]
        for k in range(8):  # offbeat plucked chords (bouncy)
            if k % 2 == 1:
                for s in chord:
                    add(_pluck(note(s + 12), beat * 0.6, decay=0.12), t0 + k * beat / 2, 0.10)
        for k, step in enumerate([0, 7, 12, 7]):  # walking bass
            add(_pluck(note(root + step - 24), beat * 0.9, decay=0.25, bright=2), t0 + k * beat, 0.32)
        for k in range(4):
            add(_kick(), t0 + k * beat, 0.30 if k % 2 == 0 else 0.18)
        for k in range(8):
            add(_shaker(rng=rng), t0 + k * beat / 2, 0.12 if k % 2 else 0.06)
        if b % 4 in (1, 3) or (b // 4) % 2 == 1:  # melody comes and goes
            for off, deg in zip(melody_rhythm, motif):
                add(_marimba(note(deg + root + 24 if deg + root < 10 else deg + root + 12), beat), t0 + off * beat, 0.14)
    total = total[: int(seconds * SR)]
    total /= max(1e-6, np.abs(total).max()) / 0.8
    stereo = np.stack([total, np.roll(total, 240)], axis=1)  # tiny delay for width
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return out
