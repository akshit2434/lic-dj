"""Fades, filters, time-stretching and effect tails."""
from __future__ import annotations

from fractions import Fraction

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb, time_stretch
from scipy.signal import butter, resample_poly, sosfilt

from ..paths import SR


def fade(y: np.ndarray, n_in: int = 0, n_out: int = 0, curve="equal") -> np.ndarray:
    y = y.copy()
    if n_in > 0:
        r = np.linspace(0, 1, n_in)
        y[:n_in] *= (np.sin(r * np.pi / 2) if curve == "equal" else r)[:, None]
    if n_out > 0:
        r = np.linspace(1, 0, n_out)
        y[-n_out:] *= (np.sin(r * np.pi / 2) if curve == "equal" else r)[:, None]
    return y


def sweep_filter(y: np.ndarray, kind: str, f0: float, f1: float, block: int = 512, order: int = 2) -> np.ndarray:
    """Time-varying Butterworth HP/LP, exponential cutoff sweep f0 -> f1, state carried across blocks."""
    out = np.empty_like(y)
    n_blocks = int(np.ceil(len(y) / block))
    zi = None
    for b in range(n_blocks):
        frac = b / max(n_blocks - 1, 1)
        fc = float(np.clip(f0 * (f1 / f0) ** frac, 20, SR / 2 - 100))
        sos = butter(order, fc, btype="highpass" if kind == "hp" else "lowpass", fs=SR, output="sos")
        if zi is None:
            zi = np.zeros((sos.shape[0], 2, y.shape[1]))
        seg = y[b * block : (b + 1) * block]
        o, zi = sosfilt(sos, seg, axis=0, zi=zi)
        out[b * block : (b + 1) * block] = o
    return out


def eq_cut_lows(y: np.ndarray, fc: float = 180.0) -> np.ndarray:
    return sosfilt(butter(2, fc, btype="highpass", fs=SR, output="sos"), y, axis=0)


def _fit(y: np.ndarray, n: int) -> np.ndarray:
    """Exactly n samples long."""
    return np.pad(y[:n], ((0, max(0, n - len(y))), (0, 0))).astype(np.float32)


def _stretch(y: np.ndarray, speed, semitones: float = 0.0) -> np.ndarray:
    """Rubber Band time-stretch, run inside pedalboard so that nothing has to be installed next to Python.

    Its "high quality" engine is off on purpose: against an exact reference the normal one keeps drum hits within about 1 ms.
    Pitch is moved by stretching further and resampling back: Rubber Band's own pitch shift loses up to 5 dB in pedalboard."""
    ratio = Fraction(2 ** (semitones / 12)).limit_denominator(200)
    out = time_stretch(np.ascontiguousarray(y.T), SR, stretch_factor=speed / float(ratio), high_quality=False).T
    return resample_poly(out, ratio.denominator, ratio.numerator, axis=0) if semitones else out


def warp(y: np.ndarray, src_times: np.ndarray, dst_times: np.ndarray, pitch: float = 0.0) -> np.ndarray:
    """Time-stretch y (which starts at src_times[0]) so that source beat i lands on destination beat i."""
    src = np.round((src_times - src_times[0]) * SR).astype(int)
    dst = np.round((dst_times - dst_times[0]) * SR).astype(int)
    src[-1] = min(src[-1], len(y))
    rates, usual = np.diff(src) / np.maximum(1, np.diff(dst)), src[-1] / max(1, dst[-1])
    if rates.min() < 0.6 * usual or rates.max() > 1.6 * usual:      # beats this uneven are a mistake: stretching each to fit would smear
        rates = np.full(len(rates), usual)
    speed = np.repeat(rates, np.maximum(0, np.diff(src)))
    out = _stretch(y[: src[-1]], speed, pitch)
    if len(out) < dst[-1] - 0.01 * SR:      # it came out short: never leave a hole, go a little slower instead
        out = _stretch(y[: src[-1]], speed * len(out) / dst[-1], pitch)
    return _fit(out, dst[-1])


def shift_pitch(y: np.ndarray, semitones: float) -> np.ndarray:
    """Same length, other pitch."""
    return _fit(_stretch(y, 1.0, semitones), len(y))


def echo_fx(beat: float, feedback=0.55, mix=0.45, reverb=0.25):
    return Pedalboard([Delay(delay_seconds=beat * 0.75, feedback=feedback, mix=mix), Reverb(room_size=0.6, wet_level=reverb, dry_level=1 - reverb / 2)])


def fx_tail_seconds(board) -> float:
    """How long an effect keeps ringing after its input stops: delay repeats down to -60 dB + reverb decay."""
    t = 0.0
    for p in board:
        if isinstance(p, Delay) and p.feedback > 0:
            t += p.delay_seconds * (np.log(1e-3) / np.log(min(p.feedback, 0.95)))
        elif isinstance(p, Reverb):
            t += 0.5 + 3.0 * p.room_size
    return t


def apply_fx(y: np.ndarray, board, tail_s: float | None = None) -> np.ndarray:
    """Run y through an effect with room for its full tail, and fade the tail's end so it never stops dead."""
    tail_s = fx_tail_seconds(board) if tail_s is None else tail_s
    pad = np.zeros((int(tail_s * SR), 2), np.float32)
    out = board(np.concatenate([y, pad]).T.astype(np.float32), SR).T.astype(np.float32)
    n_f = int(min(len(pad), max(0.5 * len(pad), 0.3 * SR)))
    return fade(out, 0, n_f, curve="lin")


def _hp(y, fc):
    return sosfilt(butter(2, fc, btype="highpass", fs=SR, output="sos"), y, axis=0)


def _bp(y, lo, hi):
    return sosfilt(butter(2, [lo, hi], btype="bandpass", fs=SR, output="sos"), y, axis=0)


def short_rms(y: np.ndarray, win_s: float = 0.05) -> np.ndarray:
    """Loudness over time in win_s windows, every 10 ms."""
    k = int(win_s * SR)
    return np.sqrt(np.convolve((y ** 2).mean(1), np.ones(k) / k, mode="same")[::441])


def live_master(y: np.ndarray, drive: float = 0.6) -> np.ndarray:
    """Fixed-gain bus for live blocks (no per-block normalisation, so loudness is continuous across blocks)."""
    return np.clip(0.89 * np.tanh(1.2 * drive * y) / np.tanh(1.2), -0.999, 0.999).astype(np.float32)
