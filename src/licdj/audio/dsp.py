"""Fades, filters, time-stretching and effect tails."""
from __future__ import annotations

import numpy as np
import pyrubberband as prb
from pedalboard import Delay, Pedalboard, Reverb
from scipy.signal import butter, sosfilt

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


def warp(y: np.ndarray, src_times: np.ndarray, dst_times: np.ndarray, pitch: float = 0.0) -> np.ndarray:
    """Rubber Band time-map warp of y (which starts at src_times[0]) so src beat i lands on dst beat i."""
    src = np.round((src_times - src_times[0]) * SR).astype(int)
    dst = np.round((dst_times - dst_times[0]) * SR).astype(int)
    src[-1] = min(src[-1], len(y))
    seg = y[: src[-1]]
    # R2 engine on purpose: the R3 "--fine" engine (rubberband CLI 4.0) shifts output ~55 ms early
    # in timemap/tempo mode (measured with Beat This! re-tracking); R2 lands within ~7 ms.
    rb = {"--formant": ""} if abs(pitch) > 0 else {}
    if abs(pitch) > 0:
        rb["--pitch"] = str(pitch)
    tm = list(zip(src.tolist(), dst.tolist()))
    out = prb.timemap_stretch(seg, SR, tm, rbargs=rb)
    return out.astype(np.float32)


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
