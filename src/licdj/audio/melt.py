"""Melt: a word or beat repeated faster and faster until it fuses into one note."""
from __future__ import annotations

import numpy as np

from .dsp import fade, short_rms
from ..paths import SR


def _halving(bars):
    return {2: [1, 1] + [0.5] * 4 + [0.25] * 8 + [0.125] * 16, 4: [1] * 4 + [0.5] * 8 + [0.25] * 16 + [0.125] * 32}[bars]


def _triplets(bars):
    return {2: [1, 1] + [2 / 3] * 3 + [1 / 3] * 6 + [1 / 6] * 12, 4: [1] * 4 + [2 / 3] * 6 + [1 / 3] * 12 + [1 / 6] * 24}[bars]


def _bouncing(bars):
    """A dropped ball: every repeat a little shorter than the one before, sliding off the grid and resolving on time."""
    n = 14 * bars // 2 + 4
    x = np.geomspace(1.0, 0.07, n)
    return list(x / x.sum() * bars * 4)


def _yoyo(bars):
    """Speeds up, slows back down, then goes all the way."""
    if bars == 2:
        return [0.5] * 4 + [0.25] * 4 + [0.5] * 2 + [0.25] * 4 + [0.125] * 16
    return [1, 1] + [0.5] * 4 + [0.25] * 8 + [0.125] * 8 + [0.25] * 4 + [0.5] * 4 + [0.25] * 8 + [0.125] * 16


MELT_CURVES = {"halving": _halving, "triplets": _triplets, "bouncing": _bouncing, "yoyo": _yoyo}


def melt(src: np.ndarray, anchor: int, word_s: float, hits, t_note: float, t_end: float, f_note: float, path: str = "up",
         climb: float = 7.0, tone: float = 0.5) -> np.ndarray:
    """The same bit of audio repeated faster and faster until the repeats fuse into one sustained note.

    src/anchor   audio and the sample where the repeated bit starts; word_s is how long it lasts
    hits         start times of the repeats (seconds, hits[0] == 0), the last one ending at t_note
    t_note..t_end  the repeats are now fast enough to be heard as a pitch: it glides to f_note by the middle, and then
                 path 'up' bends an octave further up, 'down' falls all the way into the sub, 'hold' stays on the note
    climb        semitones the repeats themselves move while they speed up (negative = sink)
    tone         how much synth doubles the note (0..1)
    """
    n0, n1 = int(t_note * SR), int(t_end * SR)
    out = np.zeros((n1, 2), np.float32)
    ends = list(hits[1:]) + [t_note]
    mono = src.mean(1)
    for k, (a, b) in enumerate(zip(hits, ends)):   # rhythmic part: one slice per hit, vinyl-style pitch
        r = 2 ** (climb * a / max(t_note, 1e-6) / 12)
        n = int(min((b - a), word_s / r) * SR)
        pos = anchor + np.arange(n) * r
        pos = pos[pos < len(src) - 2]
        i = pos.astype(int)
        fr = (pos - i)[:, None].astype(np.float32)
        s = src[i] * (1 - fr) + src[i + 1] * fr
        s = fade(s.astype(np.float32), int(0.002 * SR), min(int(0.012 * SR), len(s) // 4), curve="lin")
        i0 = int(a * SR)
        s = s[: n1 - i0]
        out[i0: i0 + len(s)] += s
    ref = 0.8 * np.percentile(short_rms(out[: max(n0, 1)]), 90) + 1e-6

    # note part: one running phase drives both the sample (read once per cycle) and the synth double
    m = n1 - n0
    x = np.linspace(0, 1, m)
    f0 = 1 / max(ends[-1] - hits[-1], 1e-3)
    g1 = 0.5 if path != "hold" else 0.6
    lf = np.interp(x, [0, g1], [np.log2(f0), np.log2(f_note)])
    if path == "up":
        lf += np.clip((x - 0.7) / 0.3, 0, 1) ** 2
    elif path == "down":
        lf += np.clip((x - 0.55) / 0.45, 0, 1) ** 1.3 * (np.log2(38) - np.log2(f_note))
    f = 2 ** lf
    ph = np.cumsum(f) / SR
    win = mono[anchor: anchor + int(min(0.7, max(word_s, 0.1)) * SR)]     # loudest spot of the word: a tiny loop needs a vowel, not a breath
    w = int(0.02 * SR)
    loud = int(np.argmax(np.convolve(win ** 2, np.ones(w) / w, mode="valid"))) if len(win) > w else 0
    cyc = ph % 1.0
    r = 2 ** (climb / 12)
    pos = anchor + np.interp(x, [0, 0.3], [0, loud]) + cyc / f * r * SR
    pos = np.clip(pos, 0, len(src) - 2)
    i = pos.astype(int)
    fr = (pos - i)[:, None]
    edge = np.clip(np.minimum(cyc, 1 - cyc) / 0.12, 0, 1)[:, None]
    grain = (src[i] * (1 - fr) + src[i + 1] * fr) * edge
    saw = sum(np.sin(2 * np.pi * h * ph) / h * np.clip((9000 - h * f) / 2000, 0, 1) for h in range(1, 13))
    side = sum(np.sin(2 * np.pi * h * ph * 1.006) / h * np.clip((9000 - h * f) / 2000, 0, 1) for h in range(1, 9))
    syn = np.stack([saw + 0.6 * side, saw - 0.6 * side], 1)
    sub = np.sin(2 * np.pi * ph)[:, None] * np.clip((140 - f) / 60, 0, 1)[:, None]

    def level(y, win_s=0.05):   # even out the loudness: grains jump around a lot as they shrink
        k = int(win_s * SR)
        e = np.sqrt(np.convolve((y ** 2).mean(1), np.ones(k) / k, mode="same") + 1e-9)
        return y / np.maximum(e, 0.15 * e.max())[:, None]

    fuse = np.clip((f - 25) / 90, 0, 1)[:, None]                # below ~25 Hz they are still separate hits
    y = level(grain) * (1 - tone * 0.6 * fuse) + syn * tone * fuse * 0.9
    if path == "down":
        y = y + sub * 1.6 * np.clip(x / g1, 0, 1)[:, None] * (x > g1)[:, None]
    swell = np.interp(x, [0, 0.5, 1], [0.8, 1.0, 1.15 if path != "down" else 1.3])[:, None]
    y = np.tanh(y / (np.sqrt(np.mean(y ** 2)) + 1e-9) * 0.5) * 2 * ref * swell
    out[n0:n1] += fade(y.astype(np.float32), int(0.002 * SR), int(0.004 * SR), curve="lin")
    return out
