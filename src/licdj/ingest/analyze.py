"""What the music does: beats, bars, tempo, key, loudness, and how busy every bar is."""
from __future__ import annotations

import librosa
import numpy as np
import pyloudnorm

from ..paths import SR, STEMS
from .audio import load
from .models import track_beats

# Krumhansl-Kessler key profiles
KK_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Camelot: major keys are "B", minor keys are "A"
CAMELOT_MAJ = {"B": 1, "F#": 2, "C#": 3, "G#": 4, "D#": 5, "A#": 6, "F": 7, "C": 8, "G": 9, "D": 10, "A": 11, "E": 12}
CAMELOT_MIN = {"G#": 1, "D#": 2, "A#": 3, "F": 4, "C": 5, "G": 6, "D": 7, "A": 8, "E": 9, "B": 10, "F#": 11, "C#": 12}


def detect_key(harmonic: np.ndarray) -> dict:
    y = librosa.resample(harmonic, orig_sr=SR, target_sr=22050)
    chroma = librosa.feature.chroma_cqt(y=y, sr=22050, hop_length=2048)
    prof = chroma.mean(axis=1)
    scores = []
    for i in range(12):
        scores.append((np.corrcoef(prof, np.roll(KK_MAJ, i))[0, 1], NOTES[i], "major"))
        scores.append((np.corrcoef(prof, np.roll(KK_MIN, i))[0, 1], NOTES[i], "minor"))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    tonic, mode = best[1], best[2]
    num = CAMELOT_MAJ[tonic] if mode == "major" else CAMELOT_MIN[tonic]
    return {
        "tonic": tonic,
        "mode": mode,
        "name": f"{tonic} {'maj' if mode == 'major' else 'min'}",
        "camelot": f"{num}{'B' if mode == 'major' else 'A'}",
        "confidence": round(float(best[0] - second[0]), 3),
        "runnerUp": f"{second[1]} {'maj' if second[2] == 'major' else 'min'}",
        "chromaProfile": np.round(prof / prof.max(), 3).tolist(),
    }


def regularize_downbeats(beats: np.ndarray, downbeats: np.ndarray, bpb: int = 4) -> np.ndarray:
    """Force a strict bpb-beat grid; re-sync phase only when the model consistently disagrees.

    The model's downbeats vote for a phase (beat index mod bpb) in sliding 8-bar windows; we keep
    the current phase unless a different phase wins a window clearly. Beat gaps (beatless intros)
    are bridged by keeping the phase counter on the beat index.
    """
    if len(beats) < bpb * 2:
        return downbeats
    is_db = np.zeros(len(beats), bool)
    idx = np.searchsorted(beats, downbeats)
    for i, t in zip(idx, downbeats):
        for j in (i - 1, i):
            if 0 <= j < len(beats) and abs(beats[j] - t) < 0.07:
                is_db[j] = True
    win = bpb * 8
    phase_at = np.zeros(len(beats), int)
    first = np.nonzero(is_db)[0]
    cur = int(np.bincount(first[:8] % bpb).argmax()) if len(first) else None
    for start in range(0, len(beats), bpb * 2):
        seg = slice(start, min(start + win, len(beats)))
        counts = np.zeros(bpb)
        for k in np.nonzero(is_db[seg])[0] + start:
            counts[k % bpb] += 1
        best = int(np.argmax(counts)) if counts.sum() else cur
        if cur is None:
            cur = best if best is not None else 0
        elif best is not None and best != cur and counts[best] >= 3 and counts[best] >= 2 * counts[cur]:
            cur = best
        phase_at[start : start + bpb * 2] = cur
    return np.array([beats[i] for i in range(len(beats)) if i % bpb == phase_at[i]])


def without_extras(beats: np.ndarray) -> np.ndarray:
    """Sometimes the model marks one beat twice, a tenth of a second apart. Mixed as it is, that sliver would be stretched to a whole beat:
    a smear, then a hole. Of such a pair, keep the beat that fits its neighbours."""
    b = list(beats)
    period = float(np.median(np.diff(beats)))
    off = lambda i, j: abs((b[j] - b[i]) / period - max(1, round((b[j] - b[i]) / period))) if 0 <= i and j < len(b) else 0.0
    i = 0
    while i < len(b) - 1:
        if b[i + 1] - b[i] >= 0.6 * period:
            i += 1
            continue
        drop_first = off(i - 1, i + 1) + off(i + 1, i + 2)
        drop_second = off(i - 1, i) + off(i, i + 2)
        b.pop(i if drop_first < drop_second else i + 1)
        i = max(0, i - 1)
    return np.array(b)


def one_count(beats: np.ndarray, downbeats: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The beat model sometimes counts parts of a song in double time (79 BPM, then 158, then 79). The song itself is steady, so count all
    of it the same way: the one closer to 120 BPM. A single missed beat is filled in on the way."""
    d = np.diff(beats)
    near = lambda period: np.abs(d / period - 1) < 0.07
    usual = float(np.median(d))
    other = max((usual / 2, usual * 2), key=lambda p: near(p).sum())
    period = usual
    if near(other).mean() >= 0.08:
        usual, other = float(np.median(d[near(usual)])), float(np.median(d[near(other)]))
        period = min(usual, other, key=lambda p: abs(np.log2(60 / p / 120)))
    halved, doubled = near(period * 2), near(period / 2)
    if doubled.mean() >= 0.08:      # bars counted in double time say nothing about where the long bars start
        at = np.clip(np.searchsorted(beats, downbeats - 0.07), 0, len(d) - 1)
        downbeats = downbeats[~doubled[at]]
    full = np.sort(np.r_[beats, (beats[:-1] + d / 2)[halved]])
    if not doubled.any():
        return full, downbeats
    anchor = int(np.argmax(np.abs(np.diff(full) / period - 1) < 0.07))      # start where the count is right, then walk both ways
    def walk(times):
        kept = [times[0]]
        for t in times[1:]:
            if abs(t - kept[-1]) > 0.75 * period:
                kept.append(t)
        return kept
    return np.array(walk(full[anchor::-1])[::-1] + walk(full[anchor:])[1:]), downbeats


def steady_part(beats: np.ndarray, min_beats: int = 192) -> np.ndarray:
    """Some songs slow down for a last part, or speed up after a free intro. If one long stretch is steady (48 bars or more), that stretch
    is what the DJ plays. Otherwise everything stays, and the cue sheet decides whether the song can be mixed."""
    d = np.diff(beats)
    if np.mean(np.abs(d / np.median(d) - 1) < 0.07) >= 0.85:
        return beats
    local = np.array([np.median(d[max(0, i - 4): i + 5]) for i in range(len(d))])
    same = np.abs(local / np.median(d) - 1) < 0.05
    edges = np.flatnonzero(np.diff(np.r_[0, same, 0]))
    a, b = max(zip(edges[::2], edges[1::2]), key=lambda r: r[1] - r[0], default=(0, 0))
    return beats[a: b + 1] if b - a >= min_beats else beats


def tempo(beats: np.ndarray) -> float:
    """Median of local line fits over 16 beats: robust to intros without a beat and to the tracker's 20 ms steps."""
    W = 16
    if len(beats) <= W:
        return 60 / float(np.median(np.diff(beats)))
    return float(np.median([60 / np.polyfit(np.arange(W), beats[i: i + W], 1)[0] for i in range(0, len(beats) - W, 4)]))


def bar_features(stems: dict[str, np.ndarray], mix: np.ndarray, bars: list[tuple[float, float]]):
    """(what every bar sounds like, for finding where the song changes; loudness of every part per bar). All inputs mono."""
    m, harm = mix, stems["bass"] + stems["other"]
    y22 = librosa.resample(m, orig_sr=SR, target_sr=22050)
    h22 = librosa.resample(harm, orig_sr=SR, target_sr=22050)
    hop = 512
    mfcc = librosa.feature.mfcc(y=y22, sr=22050, n_mfcc=13, hop_length=hop)
    chroma = librosa.feature.chroma_cqt(y=h22, sr=22050, hop_length=hop)
    onset = librosa.onset.onset_strength(y=y22, sr=22050, hop_length=hop)
    fr = 22050 / hop

    def seg_mean(mat, a, b):
        i, j = int(a * fr), max(int(b * fr), int(a * fr) + 1)
        return mat[..., i:j].mean(axis=-1)

    def seg_rms(x, a, b):
        s = x[int(a * SR) : int(b * SR)]
        return float(np.sqrt(np.mean(s**2) + 1e-12))

    rows, raw = [], []
    for a, b in bars:
        mf = seg_mean(mfcc, a, b)
        ch = seg_mean(chroma, a, b)
        on = float(seg_mean(onset, a, b))
        r = {k: seg_rms(v, a, b) for k, v in stems.items()}
        r["mix"] = seg_rms(m, a, b)
        rows.append(np.concatenate([mf, ch * 3, [20 * np.log10(r[k] + 1e-6) / 10 for k in ["mix", "drums", "bass", "vocals"]]]))
        raw.append({**r, "onset": on})
    return np.array(rows), raw


def novelty(feat: np.ndarray, k: int = 8) -> np.ndarray:
    """How much the song changes at each bar (checkerboard filter on the bars' self-similarity)."""
    f = (feat - feat.mean(0)) / (feat.std(0) + 1e-6)
    ssm = f @ f.T / f.shape[1]
    n = len(f)
    g = np.outer(np.r_[-np.ones(k), np.ones(k)], np.r_[-np.ones(k), np.ones(k)])
    win = np.hanning(2 * k)
    g = g * np.outer(win, win)
    pad = np.pad(ssm, k, mode="edge")
    nov = np.array([(pad[i : i + 2 * k, i : i + 2 * k] * g).sum() for i in range(n)])
    nov = np.maximum(nov, 0)
    return nov / (nov.max() + 1e-9)


def analyze(slug: str) -> dict:
    mix = load(slug, "mix")
    stems = {s: load(slug, s).mean(1) for s in STEMS}
    dur = len(mix) / SR
    beats, downbeats = track_beats(mix)
    if len(beats) < 32:
        raise RuntimeError("no beat found in this song")
    beats, downbeats = one_count(beats, downbeats)
    beats = steady_part(without_extras(beats))
    downbeats = downbeats[(downbeats > beats[0] - 0.1) & (downbeats < beats[-1] + 0.1)]
    bpm = tempo(beats)
    downbeats = regularize_downbeats(beats, downbeats)
    bars = list(zip(downbeats[:-1], downbeats[1:]))
    if downbeats[-1] + 240 / bpm <= dur:
        bars.append((downbeats[-1], downbeats[-1] + 240 / bpm))

    feat, raw = bar_features(stems, mix.mean(1), bars)
    db = {k: np.array([20 * np.log10(r[k] + 1e-6) for r in raw]) for k in ("mix", "drums", "bass", "vocals")}
    onsets = np.array([r["onset"] for r in raw])
    energy = 0.5 * db["mix"] + 0.25 * db["drums"] + 0.15 * db["bass"] + 4.0 * np.log1p(onsets)      # loud, busy and full
    vocal = np.clip((db["vocals"] - db["mix"] + 20) / 16, 0, 1)         # how much of the bar is voice
    return {
        "durationSec": round(dur, 3),
        "tempo": {"bpm": round(bpm, 2), "beatsPerBar": 4},
        "beats": np.round(beats, 4).tolist(),
        "bars": [{"i": i, "start": round(float(a), 4), "end": round(float(b), 4), "energyRaw": round(float(energy[i]), 3), "vocalRatio": round(float(vocal[i]), 3)}
                 for i, (a, b) in enumerate(bars)],
        "novelty": np.round(novelty(feat), 3).tolist(),
        "key": detect_key(stems["bass"] + stems["other"]),
        "loudness": {"integratedLufs": round(float(pyloudnorm.Meter(SR).integrated_loudness(mix)), 2)},
    }
