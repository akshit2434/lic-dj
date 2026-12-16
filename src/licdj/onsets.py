"""Ingest stage: precompute the refined vocal onset of every lyric word, so the live player needs no librosa.

Usage: uv run python -m licdj.onsets [slug ...]
"""
import json
import sys

import numpy as np

from .common import DATA, SR
from .engine import Song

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


if __name__ == "__main__":
    out = DATA / "onsets"
    out.mkdir(exist_ok=True)
    for p in sorted((DATA / "cues").glob("*.json")):
        if sys.argv[1:] and p.stem not in sys.argv[1:]:
            continue
        (out / p.name).unlink(missing_ok=True)
        ap = DATA / "analysis" / p.name
        doc = json.loads(ap.read_text(encoding="utf-8"))
        doc.pop("beatShift", None)
        ap.write_text(json.dumps(doc), encoding="utf-8")
        doc["beatShift"] = beat_shift(Song(p.stem))
        ap.write_text(json.dumps(doc), encoding="utf-8")
        s = Song(p.stem)
        words = [w for _, w in s.words()] + [w for l in json.loads(p.read_text(encoding="utf-8"))["loops"] for w in l["words"]]
        res = {f"{w['start']:.3f}": round(s.refine_onset(dict(w))["start"], 5) for w in words}
        (out / p.name).write_text(json.dumps(res), encoding="utf-8")
        print(p.stem, len(res), f"beat shift {1000 * doc['beatShift']:+.0f} ms")
