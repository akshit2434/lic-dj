"""Risers, crashes, whooshes, sub drops, spin-backs."""
from __future__ import annotations

import numpy as np
from pedalboard import Pedalboard, Reverb
from scipy.signal import butter, sosfilt

from ..paths import SR
from .dsp import _hp, fade, sweep_filter


def noise_riser(seconds: float, gain: float = 0.25) -> np.ndarray:
    n = int(seconds * SR)
    rng = np.random.default_rng(7)
    y = rng.standard_normal((n, 2)).astype(np.float32) * 0.5
    y = sweep_filter(y, "hp", 300, 9000)
    env = np.linspace(0, 1, n) ** 2.2
    return (y * env[:, None] * gain).astype(np.float32)


def sub_drop(seconds: float = 1.4, f0: float = 90, f1: float = 32, gain: float = 0.7) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    f = f0 * (f1 / f0) ** (t / seconds)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.exp(-t * 2.2)
    y = np.sin(ph) * env * gain
    return np.stack([y, y], 1).astype(np.float32)


def crash(seconds: float = 1.6, gain: float = 0.18) -> np.ndarray:
    """Noise-burst crash cymbal substitute: bright noise, fast attack, exponential decay."""
    n = int(seconds * SR)
    rng = np.random.default_rng(3)
    y = rng.standard_normal((n, 2)).astype(np.float32)
    y = sosfilt(butter(2, 5000, btype="highpass", fs=SR, output="sos"), y, axis=0)
    env = np.exp(-np.arange(n) / SR * 3.2)
    return (y * env[:, None] * gain / 3).astype(np.float32)


def whoosh(seconds: float, up: bool = True, gain: float = 0.22) -> np.ndarray:
    """Band-passed noise sweep with a swell; up=True rises into the target downbeat."""
    n = int(seconds * SR)
    rng = np.random.default_rng(11)
    y = rng.standard_normal((n, 2)).astype(np.float32)
    f0, f1 = (400, 8000) if up else (8000, 300)
    y = sweep_filter(sweep_filter(y, "hp", f0 * 0.5, f1 * 0.5), "lp", f0 * 2, f1 * 2)
    t = np.linspace(0, 1, n)
    env = (np.sin(t * np.pi / 2) ** 3) if up else (np.cos(t * np.pi / 2) ** 2)
    # stereo movement
    pan = 0.5 + 0.4 * np.sin(t * np.pi * 2)
    y[:, 0] *= env * (1 - pan) * 2
    y[:, 1] *= env * pan * 2
    return (y / (np.abs(y).max() + 1e-9) * gain).astype(np.float32)


def reverse_cymbal(seconds: float, gain: float = 0.3) -> np.ndarray:
    """Reversed crash swelling into the next downbeat (place it so it ENDS on the downbeat)."""
    return crash(seconds, gain=gain)[::-1].copy()


def spinback(y: np.ndarray, seconds: float = 1.2) -> np.ndarray:
    """Vinyl rewind: the last part of y plays backwards, speeding up from 1x to ~5x, then fades."""
    n = int(seconds * SR)
    rate = 1 + 4 * np.linspace(0, 1, n) ** 1.6
    pos = len(y) - 2 - np.cumsum(rate)
    pos = pos[pos > 0]
    i = pos.astype(int)
    fr = (pos - i)[:, None]
    out = y[i] * (1 - fr) + y[i + 1] * fr
    out = _hp(out, 120)
    return fade(out.astype(np.float32), int(0.01 * SR), int(0.35 * len(out)), curve="lin")


def reverse_swell(v: np.ndarray, seconds: float = 1.0, gain: float = 0.8) -> np.ndarray:
    """Reverse-reverb swell of a vocal's first word: place it so it ENDS where the vocal starts."""
    head = v[: int(0.6 * SR)]
    wet = Pedalboard([Reverb(room_size=0.95, wet_level=1.0, dry_level=0.0)])(
        np.concatenate([head, np.zeros((int(seconds * SR), 2), np.float32)]).T.astype(np.float32), SR).T
    sw = wet[::-1][-int(seconds * SR):].copy()
    sw = fade(sw, int(0.4 * len(sw)), int(0.02 * SR), curve="lin")
    return (sw / (np.abs(sw).max() + 1e-9) * gain * np.abs(head).max()).astype(np.float32)


def boom(f: float = 46, seconds: float = 2.2, gain: float = 0.75) -> np.ndarray:
    """A long 808: the 'full bass' under a drop."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    fr = f * (1 + 1.8 * np.exp(-t / 0.03))
    y = np.tanh(1.8 * np.sin(2 * np.pi * np.cumsum(fr) / SR)) * np.exp(-t / (seconds * 0.4))
    y = fade(np.stack([y, y], 1).astype(np.float32), int(0.001 * SR), int(0.2 * SR), curve="lin")
    return (y / np.abs(y).max() * gain).astype(np.float32)
