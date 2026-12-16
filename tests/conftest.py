"""Two or three made-up songs (drums, bass, chords and a "voice"), so that the tests need no music and no neural networks.
Everything happens in a temporary folder: tests never look at the real music, and never talk to a running player."""
import os
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="licdj-test-")
os.environ["LICDJ_MUSIC"] = TMP        # before anything from licdj is imported

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import soundfile as sf  # noqa: E402

from licdj import library  # noqa: E402
from licdj.ingest import cuesheet  # noqa: E402
from licdj.paths import MUSIC, SR  # noqa: E402

KEYS = {"A": ("C", "8B", 130.8), "B": ("G", "9B", 196.0), "C": ("F", "7B", 174.6)}


def make_song(slug: str, title: str, bpm: float, key: str, bars: int = 72):
    tonic, camelot, hz = KEYS[key]
    beat, n = 60 / bpm, int((bars * 4 + 2) * 60 / bpm * SR)
    t = np.arange(n) / SR
    beats = 0.5 + np.arange(bars * 4) * beat
    loud = np.array([0.3 if b < 8 or 40 <= b < 48 else 1.0 if (b // 8) % 2 else 0.65 for b in range(bars)])       # quiet, verse, chorus, ...
    level = np.interp(t, beats[::4], loud)
    rng = np.random.default_rng(len(slug))
    parts = {k: np.zeros(n) for k in ("drums", "bass", "other", "vocals")}
    kick = np.sin(2 * np.pi * 55 * np.arange(9000) / SR) * np.exp(-np.arange(9000) / 2500)
    snare = rng.normal(0, 0.5, 6000) * np.exp(-np.arange(6000) / 1200)
    for i, b in enumerate(beats):
        a, hit = int(b * SR), kick if i % 2 == 0 else snare
        parts["drums"][a: a + len(hit)] += hit[: n - a] * 0.7
    parts["bass"] += 0.25 * np.sin(2 * np.pi * hz / 2 * t)
    parts["other"] += 0.08 * sum(np.sin(2 * np.pi * hz * r * t) for r in (1, 1.25, 1.5))
    lines = []
    for bar in range(8, bars - 2, 2):
        words = []
        for k, w in enumerate(("sing", "this", "loudly")):
            s = float(beats[bar * 4 + k * 2])
            a, m = int(s * SR), int(beat * 1.5 * SR)
            x = np.arange(m) / SR
            parts["vocals"][a: a + m] += 0.3 * np.sin(2 * np.pi * hz * 2 * x) * np.sin(np.pi * np.arange(m) / m) ** 0.5
            words.append({"text": w, "roman": w, "start": round(s, 3), "end": round(s + beat * 1.5, 3), "score": 0.9})
        lines.append({"text": "sing this loudly", "roman": "sing this loudly", "words": words, "start": words[0]["start"], "end": words[-1]["end"], "score": 0.9, "ok": True})
    folder = library.folder(slug)
    folder.mkdir(parents=True, exist_ok=True)
    stereo = {k: np.repeat((0.6 * v * level)[:, None], 2, 1).astype(np.float32) for k, v in parts.items()}
    for k, v in {**stereo, "mix": sum(stereo.values())}.items():
        sf.write(folder / f"{k}.flac", v, SR, subtype="PCM_16")
    library.write(slug, "song", {"title": title, "artist": "The Tests", "source": {}})
    library.write(slug, "analysis", {
        "durationSec": n / SR, "tempo": {"bpm": bpm, "beatsPerBar": 4}, "beats": beats.tolist(), "novelty": [1.0 if b % 8 == 0 else 0.0 for b in range(bars)],
        "bars": [{"i": b, "start": float(beats[4 * b]), "end": float(beats[4 * b] + 4 * beat), "energyRaw": float(-30 + 20 * loud[b]), "vocalRatio": 0.6 if b >= 8 else 0.0} for b in range(bars)],
        "key": {"tonic": tonic, "mode": "major", "name": f"{tonic} maj", "camelot": camelot}, "loudness": {"integratedLufs": -14.0}})
    library.write(slug, "lyrics", {"source": "test", "lines": lines})
    library.write(slug, "onsets", {"beatShift": 0.0, "words": {f"{w['start']:.3f}": w["start"] for ln in lines for w in ln["words"]}})
    library.write(slug, "cues", cuesheet.build(slug))


@pytest.fixture(scope="session")
def music() -> Path:
    make_song("first", "First <b>Song</b>", 120, "A")
    make_song("second", "Second Song", 124, "B")
    make_song("third", "Third Song", 96, "C")
    return MUSIC
