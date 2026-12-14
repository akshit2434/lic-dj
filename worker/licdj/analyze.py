"""Per-track analysis: beats, bars, phrases, key, sections, energy, vocal activity, loudness, peaks.

Usage: uv run python -m licdj.analyze <slug> [<slug> ...]
Reads data/raw/<slug>.wav and data/stems/htdemucs/<slug>/{drums,bass,other,vocals}.wav
Writes data/analysis/<slug>.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.ndimage import median_filter
from scipy.signal import find_peaks

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
STEMS = ["drums", "bass", "other", "vocals"]
SR = 44100
PEAKS_PER_SEC = 40

# Krumhansl-Kessler key profiles
KK_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Camelot: major keys are "B", minor keys are "A"
CAMELOT_MAJ = {"B": 1, "F#": 2, "C#": 3, "G#": 4, "D#": 5, "A#": 6, "F": 7, "C": 8, "G": 9, "D": 10, "A": 11, "E": 12}
CAMELOT_MIN = {"G#": 1, "D#": 2, "A#": 3, "F": 4, "C": 5, "G": 6, "D": 7, "A": 8, "E": 9, "B": 10, "F#": 11, "C#": 12}


def load(path: Path) -> np.ndarray:
    y, sr = sf.read(path, always_2d=True)
    assert sr == SR, f"{path} sr={sr}"
    return y.T.astype(np.float32)  # (ch, n)


def mono(y: np.ndarray) -> np.ndarray:
    return y.mean(axis=0)


def peaks(y: np.ndarray) -> list[float]:
    m = np.abs(mono(y))
    hop = SR // PEAKS_PER_SEC
    n = len(m) // hop
    p = m[: n * hop].reshape(n, hop).max(axis=1)
    return np.round(p, 3).tolist()


def rms_db_frames(x: np.ndarray, hop: int) -> np.ndarray:
    r = librosa.feature.rms(y=x, frame_length=hop * 2, hop_length=hop)[0]
    return 20 * np.log10(r + 1e-6)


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


def beats_and_downbeats(path: Path) -> tuple[np.ndarray, np.ndarray]:
    from beat_this.inference import File2Beats

    f2b = File2Beats(checkpoint_path=str(Path.home() / ".cache/licdj/beat_this-final0.ckpt"), device="mps", dbn=False)
    beats, downbeats = f2b(str(path))
    return np.asarray(beats), np.asarray(downbeats)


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
    cur = None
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


def bar_features(stems: dict[str, np.ndarray], mix: np.ndarray, bars: list[tuple[float, float]]):
    """Per-bar feature matrix for segmentation + energy."""
    m = mono(mix)
    harm = mono(stems["bass"] + stems["other"])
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
        r = {k: seg_rms(mono(v), a, b) for k, v in stems.items()}
        r["mix"] = seg_rms(m, a, b)
        rows.append(np.concatenate([mf, ch * 3, [20 * np.log10(r[k] + 1e-6) / 10 for k in ["mix", "drums", "bass", "vocals"]]]))
        raw.append({**{f"rms_{k}": v for k, v in r.items()}, "onset": on})
    return np.array(rows), raw


def novelty(feat: np.ndarray, k: int = 8) -> np.ndarray:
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


def label_sections(sec_bounds, feat, raw, n_bars):
    """Cluster sections by mean features; name them with energy/vocal heuristics."""
    from scipy.cluster.hierarchy import fcluster, linkage

    means = np.array([feat[a:b].mean(0) for a, b in sec_bounds])
    z = (means - means.mean(0)) / (means.std(0) + 1e-6)
    clusters = fcluster(linkage(z, "ward"), t=min(4, len(sec_bounds)), criterion="maxclust") if len(sec_bounds) > 1 else [1]
    energy = np.array([np.mean([raw[i]["energy"] for i in range(a, b)]) for a, b in sec_bounds])
    vocal = np.array([np.mean([raw[i]["vocalRatio"] for i in range(a, b)]) for a, b in sec_bounds])
    drums = np.array([np.mean([raw[i]["rms_drums"] for i in range(a, b)]) for a, b in sec_bounds])
    letters = {}
    out = []
    hi = np.percentile(energy, 66)
    for idx, ((a, b), c) in enumerate(zip(sec_bounds, clusters)):
        letters.setdefault(int(c), chr(ord("A") + len(letters)))
        e, v, d = energy[idx], vocal[idx], drums[idx]
        if idx == 0 and e < np.median(energy):
            name = "intro"
        elif idx == len(sec_bounds) - 1 and e < np.median(energy):
            name = "outro"
        elif d < 0.35 * drums.max():
            name = "breakdown"
        elif e >= hi and v > 0.4:
            name = "chorus"
        elif e >= hi:
            name = "drop"
        elif v > 0.4:
            name = "verse"
        else:
            name = "instrumental"
        out.append({"startBar": a, "endBar": b, "label": name, "group": letters[int(c)], "energy": round(float(e), 2), "vocalRatio": round(float(v), 2)})
    return out


def analyze(slug: str) -> dict:
    raw_path = DATA / "raw" / f"{slug}.wav"
    stem_dir = DATA / "stems" / "htdemucs" / slug
    mix = load(raw_path)
    stems = {s: load(stem_dir / f"{s}.wav") for s in STEMS}
    dur = mix.shape[1] / SR

    # Beats / downbeats
    beats, downbeats = beats_and_downbeats(raw_path)
    ibi = np.diff(beats)
    # Tempo: median of local line fits over 16-beat windows (robust to beatless intros and
    # the 20 ms frame quantisation of the model output)
    W = 16
    local = [60 / np.polyfit(np.arange(W), beats[i : i + W], 1)[0] for i in range(0, max(len(beats) - W, 1), 4)] if len(beats) > W else [60 / np.median(ibi)]
    bpm = float(np.median(local))
    beats_per_bar = 4
    downbeats = regularize_downbeats(beats, downbeats, beats_per_bar)
    db = downbeats.tolist()
    bar_len = beats_per_bar * 60 / bpm
    bars = [(db[i], db[i + 1]) for i in range(len(db) - 1)]
    if db and db[-1] + bar_len <= dur:
        bars.append((db[-1], db[-1] + bar_len))

    # Bar-level features
    feat, raw = bar_features(stems, mix, bars)
    voc_db = np.array([20 * np.log10(r["rms_vocals"] + 1e-6) for r in raw])
    mix_db = np.array([20 * np.log10(r["rms_mix"] + 1e-6) for r in raw])
    for i, r in enumerate(raw):
        # vocal ratio: how strong vocals are vs the mix, mapped to 0..1
        r["vocalRatio"] = float(np.clip((voc_db[i] - mix_db[i] + 20) / 16, 0, 1))
    # raw energy: loudness + percussive density + low-end (library-normalised later)
    on = np.array([r["onset"] for r in raw])
    dr = np.array([20 * np.log10(r["rms_drums"] + 1e-6) for r in raw])
    bs = np.array([20 * np.log10(r["rms_bass"] + 1e-6) for r in raw])
    e_raw = 0.5 * mix_db + 0.25 * dr + 0.15 * bs + 4.0 * np.log1p(on)
    for i, r in enumerate(raw):
        r["energyRaw"] = float(e_raw[i])
        r["energy"] = float(e_raw[i])  # placeholder, normalised per-song for labelling

    # per-song normalised energy for labelling
    en = (e_raw - e_raw.min()) / (np.ptp(e_raw) + 1e-9)
    for i, r in enumerate(raw):
        r["energy"] = float(en[i])

    # Sections via novelty peaks snapped to bars, min 4 bars
    nov = novelty(feat, k=8)
    pk, _ = find_peaks(nov, height=0.2, distance=8, prominence=0.1)
    bounds = [0] + [int(p) for p in pk if 2 <= p <= len(bars) - 2] + [len(bars)]
    bounds = sorted(set(bounds))
    sec_bounds = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1) if bounds[i + 1] - bounds[i] >= 4]
    sections = label_sections(sec_bounds, feat, raw, len(bars))
    for s in sections:
        s["start"] = round(bars[s["startBar"]][0], 3)
        s["end"] = round(bars[s["endBar"] - 1][1], 3)

    # Phrases: 8-bar grid anchored at the offset that best matches section/novelty boundaries
    best_off, best_score = 0, -1
    for off in range(8):
        score = sum(nov[i] for i in range(off, len(bars), 8)) + sum(2 for s in sections if (s["startBar"] - off) % 8 == 0)
        if score > best_score:
            best_off, best_score = off, score
    phrases = []
    starts = ([0] if best_off else []) + list(range(best_off, len(bars), 8))
    for i, a in enumerate(starts):
        b = starts[i + 1] if i + 1 < len(starts) else len(bars)
        phrases.append({"startBar": a, "endBar": b, "start": round(bars[a][0], 3), "end": round(bars[b - 1][1], 3)})

    # Vocal activity (50 ms frames on the vocals stem)
    hop = int(SR * 0.05)
    v = rms_db_frames(mono(stems["vocals"]), hop)
    thr = max(np.percentile(v, 95) - 20, -45)
    act = median_filter((v > thr).astype(int), size=7)
    segs, on_t = [], None
    for i, a in enumerate(act):
        t = i * hop / SR
        if a and on_t is None:
            on_t = t
        elif not a and on_t is not None:
            if t - on_t > 0.3:
                segs.append([round(on_t, 2), round(t, 2)])
            on_t = None
    if on_t is not None:
        segs.append([round(on_t, 2), round(dur, 2)])

    # Key on harmonic stems (drums and vocals removed)
    key = detect_key(mono(stems["bass"] + stems["other"]))

    # Loudness
    meter = pyln.Meter(SR)
    lufs = float(meter.integrated_loudness(mix.T))

    # Onsets of drums (useful for hit alignment)
    return {
        "slug": slug,
        "durationSec": round(dur, 3),
        "sampleRate": SR,
        "tempo": {"bpm": round(bpm, 2), "beatsPerBar": beats_per_bar, "stability": round(float(np.std(ibi) / np.median(ibi)), 4)},
        "beats": np.round(beats, 4).tolist(),
        "downbeats": np.round(downbeats, 4).tolist(),
        "bars": [
            {"i": i, "start": round(a, 4), "end": round(b, 4), "energyRaw": round(raw[i]["energyRaw"], 3), "vocalRatio": round(raw[i]["vocalRatio"], 3)}
            for i, (a, b) in enumerate(bars)
        ],
        "phrases": phrases,
        "sections": sections,
        "novelty": np.round(nov, 3).tolist(),
        "key": key,
        "loudness": {"integratedLufs": round(lufs, 2)},
        "vocalActivity": segs,
        "peaks": {"perSec": PEAKS_PER_SEC, "mix": peaks(mix), **{s: peaks(stems[s]) for s in STEMS}},
    }


def normalise_library():
    """Map energyRaw to 1..10 across the whole library so songs are comparable."""
    files = sorted((DATA / "analysis").glob("*.json"))
    docs = [json.loads(f.read_text()) for f in files]
    allv = np.concatenate([[b["energyRaw"] for b in d["bars"]] for d in docs])
    lo, hi = np.percentile(allv, 2), np.percentile(allv, 98)
    for f, d in zip(files, docs):
        for b in d["bars"]:
            b["energy"] = round(float(np.clip(1 + 9 * (b["energyRaw"] - lo) / (hi - lo), 1, 10)), 2)
        e = [b["energy"] for b in d["bars"]]
        d["energy"] = {"mean": round(float(np.mean(e)), 2), "peak": round(float(np.percentile(e, 95)), 2)}
        for s in d["sections"]:
            s["energy10"] = round(float(np.mean(e[s["startBar"] : s["endBar"]])), 2)
        f.write_text(json.dumps(d))


if __name__ == "__main__":
    out = DATA / "analysis"
    out.mkdir(exist_ok=True)
    for slug in sys.argv[1:]:
        res = analyze(slug)
        prev = out / f"{slug}.json"
        if prev.exists():  # keep lyrics/gemini blocks from other stages
            old = json.loads(prev.read_text())
            for k in ("lyrics", "gemini", "meta"):
                if k in old:
                    res[k] = old[k]
        prev.write_text(json.dumps(res))
        print(f"{slug}: {res['tempo']['bpm']} bpm, key {res['key']['name']} ({res['key']['camelot']}), "
              f"{len(res['bars'])} bars, {len(res['sections'])} sections, {res['loudness']['integratedLufs']} LUFS")
    normalise_library()
