"""Exact hits: when every word is really heard, and whether the drums sit early or late against the tracked beats."""
from __future__ import annotations

import librosa
import numpy as np

from ..paths import SR
from ..song import Song


def beat_shift(song: Song) -> float:
    """Seconds between the tracked beats and where the drums really hit. 0 unless it is big and consistent enough to matter."""
    h = 44
    y = song.audio(["drums"]).mean(1)
    e = np.sqrt(np.convolve(y ** 2, np.ones(132) / 132, "same"))[::h]
    loud, off = np.percentile(e, 97), []
    for t in song.beats[:-4]:
        a = int((t - 0.08) * SR / h)
        w = e[max(a, 0): int((t + 0.12) * SR / h)]
        if a > 0 and len(w) and w.max() > 0.7 * loud:
            j = int(np.argmax(w > 0.5 * w.max()))
            if j > 3:
                off.append(j * h / SR - 0.08)
    if len(off) < 40:
        return 0.0
    med = float(np.median(off))
    agree = np.mean(np.abs(np.array(off) - med) < 0.012)
    return round(med, 4) if 0.01 < abs(med) < 0.045 and agree > 0.5 else 0.0


def word_start(voice: np.ndarray, t: float) -> float:
    """The strongest attack in the voice around t."""
    a = max(0, int((t - 0.12) * SR))
    env = librosa.onset.onset_strength(y=voice[a: int((t + 0.25) * SR)], sr=SR, hop_length=256)
    if len(env) == 0 or env.max() <= 0:
        return t
    return float(a / SR + librosa.frames_to_time(int(np.argmax(env)), sr=SR, hop_length=256) - 0.01)


def find_onsets(slug: str) -> dict:
    """Needs the song's analysis and lyrics, and no onsets.json yet (the beats have to be the tracked ones)."""
    song = Song(slug)
    voice = song.audio(["vocals"]).mean(1)
    return {"beatShift": beat_shift(song),
            "words": {f"{w['start']:.3f}": round(word_start(voice, w["start"]), 5) for ln in song.lines for w in ln.get("words", [])}}
