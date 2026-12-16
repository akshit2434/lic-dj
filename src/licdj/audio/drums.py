"""The DJ's own drum kit: synthesised hits, grooves and fills layered over the songs."""
from __future__ import annotations

import numpy as np

from .dsp import _bp, _hp
from ..grid import _at
from ..paths import SR


def kick(gain: float = 0.55, f0: float = 150, f1: float = 48, decay: float = 0.32) -> np.ndarray:
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t / decay)
    click = np.random.default_rng(1).standard_normal(n) * np.exp(-t / 0.003) * 0.3
    y = np.tanh((body + click) * 1.6)
    return (np.stack([y, y], 1) / np.abs(y).max() * gain).astype(np.float32)


def clap(gain: float = 0.32, seed: int = 2) -> np.ndarray:
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    env = sum(np.exp(-np.clip(t - d, 0, None) / 0.008) * (t >= d) for d in (0, 0.011, 0.022)) + np.exp(-np.clip(t - 0.03, 0, None) / 0.11) * (t >= 0.03)
    y = _bp(rng.standard_normal((n, 2)), 900, 4500) * env[:, None]
    return (y / np.abs(y).max() * gain).astype(np.float32)


def snare(gain: float = 0.35, tone: float = 190, seed: int = 3) -> np.ndarray:
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    noise = _hp(rng.standard_normal((n, 2)), 1500) * np.exp(-t / 0.07)[:, None]
    body = (np.sin(2 * np.pi * tone * t) * np.exp(-t / 0.05))[:, None]
    y = noise + body * 0.8
    return (y / np.abs(y).max() * gain).astype(np.float32)


def snare_roll(grid, at_beat: int, n_beats: int = 8, gain0: float = 0.06, gain1: float = 0.4):
    """Classic build roll ending on at_beat + n_beats: quarters -> eighths -> sixteenths, rising in level and pitch.
    Returns [(y, t)] hits in master time."""
    hits = []
    total = n_beats
    pos = 0.0
    while pos < total - 1e-6:
        frac = pos / total
        step = 1.0 if frac < 0.25 else 0.5 if frac < 0.5 else 0.25 if frac < 0.875 else 0.125
        b = at_beat + int(pos)
        t = grid[b] + (pos - int(pos)) * grid.beat_len(b)
        g_ = gain0 + (gain1 - gain0) * frac ** 1.5
        hits.append((snare(g_, tone=180 + 140 * frac, seed=int(pos * 8)), t))
        pos += step
    return hits


def dhol(kind: str = "dagga", gain: float = 0.45, seed: int = 5) -> np.ndarray:
    """Synth dhol: 'dagga' = the deep bass side, 'tilli' = the sharp stick slap."""
    rng = np.random.default_rng(seed)
    if kind == "dagga":
        n = int(0.5 * SR)
        t = np.arange(n) / SR
        f = 62 + 55 * np.exp(-t / 0.03)
        body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.28)
        slap = _bp(rng.standard_normal(n), 300, 1800) * np.exp(-t / 0.012) * 0.5
        y = np.tanh((body + slap) * 1.4)
    else:
        n = int(0.16 * SR)
        t = np.arange(n) / SR
        y = _bp(rng.standard_normal(n), 1800, 6500) * np.exp(-t / 0.03) + np.sin(2 * np.pi * 420 * t) * np.exp(-t / 0.025) * 0.6
    y = np.stack([y, y], 1)
    return (y / np.abs(y).max() * gain).astype(np.float32)


def hat(gain: float = 0.12, open_: bool = False, seed: int = 7) -> np.ndarray:
    n = int((0.25 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    y = _hp(np.random.default_rng(seed).standard_normal((n, 2)), 7000) * np.exp(-t / (0.09 if open_ else 0.015))[:, None]
    return (y / np.abs(y).max() * gain).astype(np.float32)


def tom(f: float = 140, gain: float = 0.35) -> np.ndarray:
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    fr = f + f * 0.6 * np.exp(-t / 0.04)
    y = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t / 0.18)
    y = np.stack([y, y], 1)
    return (y / np.abs(y).max() * gain).astype(np.float32)


# beat positions inside one 4-beat bar
PATTERNS = {
    "four":    {"kick": [0, 1, 2, 3], "clap": [1, 3], "hat": [0.5, 1.5, 2.5, 3.5]},
    "stomp":   {"kick": [0, 2], "clap": [1, 3], "tom": [3.5], "hat": [0.5, 1.5, 2.5, 3.5]},
    "bhangra": {"dagga": [0, 1.5, 2, 3.5], "tilli": [0.75, 1, 2.75, 3]},
    "trap":    {"kick": [0, 1.75, 2.5], "clap": [2], "hat": [x / 4 for x in range(16)]},
    "garage":  {"kick": [0, 1.75, 2.5], "clap": [1, 3], "hat": [0.5, 1.25, 2.5, 3.25, 3.75]},
}


def drum_layer(mix, grid, at_beat: int, bars: int, style: str = "four", level: float = 1.0, fade_bars: int = 2, label: str | None = None):
    """Layer a synthesised groove over the track (DJ drums), fading out over the last `fade_bars`."""
    p = PATTERNS[style]
    nb = bars * 4
    for bar in range(bars):
        left = bars - bar
        lv = level * (min(1.0, left / fade_bars) if fade_bars else 1.0)
        for kind, poss in p.items():
            for pos in poss:
                t = _at(grid, at_beat + bar * 4 + pos)
                first = bar == 0 and pos == 0
                if kind == "kick":
                    mix.add(kick(0.5 * lv * (1.15 if first else 1)), t)
                elif kind == "clap":
                    mix.add(clap(0.27 * lv, seed=int(pos * 4) + bar), t)
                elif kind == "hat":
                    mix.add(hat(0.08 * lv, seed=int(pos * 16)), t)
                elif kind == "tom":
                    mix.add(tom(110, 0.3 * lv), t)
                elif kind == "dagga":
                    mix.add(dhol("dagga", 0.5 * lv, seed=bar), t)
                elif kind == "tilli":
                    mix.add(dhol("tilli", 0.28 * lv, seed=int(pos * 4)), t)
    mix.event(grid[at_beat], "drums", label or f"DJ DRUMS: {style} groove layered over the drop ({bars} bars)", end=grid[at_beat + nb])


def fill(mix, grid, end_beat: int, kind: str = "snare", n_beats: int = 8, gain: float = 1.0):
    """A fill that ends exactly on end_beat (the drop). kinds: snare, triplet, toms, dhol."""
    start = end_beat - n_beats
    if kind == "snare":
        for y, t in snare_roll(grid, start, n_beats, gain1=0.4 * gain):
            mix.add(y, t)
    elif kind == "triplet":
        pos = 0.0
        while pos < n_beats - 1e-6:
            frac = pos / n_beats
            step = 2 / 3 if frac < 0.5 else 1 / 3 if frac < 0.85 else 1 / 6
            mix.add(snare((0.08 + 0.32 * frac ** 1.4) * gain, tone=170 + 160 * frac, seed=int(pos * 6)), _at(grid, start + pos))
            pos += step
    elif kind == "toms":
        k = 0
        for pos in np.arange(max(0, n_beats - 4), n_beats, 0.25):
            f = 220 * (0.55 ** ((pos - (n_beats - 4)) / 4 * 1.6))
            mix.add(tom(f, 0.33 * gain), _at(grid, start + pos))
            k += 1
        for y, t in snare_roll(grid, start, max(0, n_beats - 4), gain0=0.05, gain1=0.22 * gain):
            mix.add(y, t)
    elif kind == "dhol":
        pos = 0.0
        while pos < n_beats - 1e-6:
            frac = pos / n_beats
            step = 0.5 if frac < 0.5 else 0.25 if frac < 0.875 else 0.125
            kind_ = "dagga" if (pos * 4) % 4 == 0 else "tilli"
            mix.add(dhol(kind_, (0.12 + 0.38 * frac) * gain, seed=int(pos * 8)), _at(grid, start + pos))
            pos += step
    mix.event(grid[start], "fill", f"{kind.upper()} FILL into the drop", end=grid[end_beat])
