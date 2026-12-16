"""One song: its audio, stems, beats and words, as the mixer sees them."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

from . import library


def smooth_beats(b: np.ndarray, half: int = 8, keep_ms: float = 40.0) -> np.ndarray:
    """Remove the beat tracker's 20 ms frame quantisation before warping.

    Detected beats jitter by 5-15 ms around the true (studio-steady) pulse; warping onto them makes the playback
    rate wobble every beat, heard as lag/choppiness. Each beat is replaced by a local linear fit over +-`half`
    beats; beats that sit far off the fit (real tempo breaks, pauses) keep their detected time.
    """
    out = b.astype(float).copy()
    n = len(b)
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        if hi - lo < 5:
            continue
        x = np.arange(lo, hi)
        p = np.polyfit(x, b[lo:hi], 1)
        r = b[lo:hi] - np.polyval(p, x)
        if np.abs(r).max() * 1000 > keep_ms:  # a break inside the window: refit on the side without it
            ok = np.abs(r) * 1000 <= keep_ms
            if ok.sum() < 5 or not ok[i - lo]:
                continue
            p = np.polyfit(x[ok], b[lo:hi][ok], 1)
        out[i] = np.polyval(p, i)
    return out


@lru_cache(maxsize=12)
def _read_int16(path: Path) -> np.ndarray:
    return sf.read(path, dtype="int16", always_2d=True)[0]


def read_audio(path: Path) -> np.ndarray:
    """(n, 2) float32. Recently used files stay in memory (as int16, ~35 MB each), which keeps live renders fast."""
    return _read_int16(path).astype(np.float32) / 32768.0


class Song:
    def __init__(self, slug: str):
        self.slug = slug
        self.a = library.read(slug, "analysis")
        self.title = library.read(slug, "song")["title"]
        self.lines = library.read(slug, "lyrics", {}).get("lines", [])
        onsets = library.read(slug, "onsets", {})
        self._onsets = onsets.get("words", {})
        # beatShift: measured by ingest, where the drums really hit
        self.beats = smooth_beats(np.asarray(self.a["beats"])) + onsets.get("beatShift", 0.0)
        self._audio: dict[str, np.ndarray] = {}
        # loudness match: bring every song to about -9 LUFS integrated
        self.gain = float(10 ** ((-9.0 - self.a["loudness"]["integratedLufs"]) / 20))

    def audio(self, stems=None) -> np.ndarray:
        """(n, 2) float32. stems=None -> full mix; else sum of the named stems."""
        key = "mix" if stems is None else "+".join(sorted(stems))
        if key not in self._audio:
            self._audio[key] = sum(read_audio(library.audio_file(self.slug, part)) for part in (stems or ["mix"]))
        return self._audio[key]

    def beat_index(self, t: float) -> int:
        """Index of the beat nearest to time t."""
        return int(np.argmin(np.abs(self.beats - t)))

    def refine_onset(self, word: dict) -> dict:
        """The word, starting where it is really heard. Lyric alignment can sit in the gap before a syllable; a loop cut there catches
        silence instead of the word. The exact starts are measured once per song (ingest/onsets.py)."""
        hit = self._onsets.get(f"{word['start']:.3f}")
        return dict(word) if hit is None else {**word, "start": hit, "alignedStart": word["start"]}
