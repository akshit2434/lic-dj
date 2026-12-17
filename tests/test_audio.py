import numpy as np

from licdj.audio.dsp import shift_pitch, warp
from licdj.paths import SR


def clicks(times, n):
    y = np.zeros((n, 2), np.float32)
    for t in times:
        a = int(t * SR)
        y[a: a + 400] += (np.sin(np.arange(400) * 0.4) * np.exp(-np.arange(400) / 80))[:, None]
    return y


def test_stretched_beats_land_on_the_grid():
    src = np.arange(17) * 0.5
    dst = np.r_[0, np.cumsum(np.linspace(0.45, 0.55, 16))]
    out = warp(clicks(src[:-1], int(8 * SR)), src, dst)
    assert len(out) == round(dst[-1] * SR)
    env = np.abs(out).max(1)
    for t in dst[2:-2]:
        a = int((t - 0.1) * SR)
        assert abs((a + np.argmax(env[a: a + int(0.2 * SR)])) / SR - t) < 0.015


def test_pitch_moves_and_length_stays():
    x = np.repeat(0.5 * np.sin(2 * np.pi * 440 * np.arange(SR) / SR)[:, None], 2, 1).astype(np.float32)
    y = shift_pitch(x, 12)
    assert len(y) == len(x)
    assert abs(np.argmax(np.abs(np.fft.rfft(y[:, 0]))) - 880) < 12
    assert abs(np.sqrt((y ** 2).mean()) / np.sqrt((x ** 2).mean()) - 1) < 0.15


def test_uneven_beats_never_leave_a_hole():
    """Beats a tenth of a second apart once made a third of a second of silence before the beat came back."""
    y = np.random.default_rng(0).normal(0, 0.1, (int(1.34 * SR), 2)).astype(np.float32)
    for src in ([0, 0.08, 0.48, 0.92, 1.34], [0, 0.42, 0.78, 0.88, 1.34], [0, 0.27, 0.62, 0.97, 1.34]):
        out = warp(y, np.array(src), np.arange(5) * 0.4286)
        n = int(0.02 * SR)
        assert min(np.abs(out[i: i + n]).max() for i in range(0, len(out) - n, n)) > 0.05
