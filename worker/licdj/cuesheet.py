"""Ingest stage: fuse analysis + lyric annotations + Gemini listening notes into a DJ cue sheet.

Runs once per track. The live planner only reads data/cues/<slug>.json.

Usage: uv run python -m licdj.cuesheet [slug ...]   (default: all analysed tracks)
"""
from __future__ import annotations

import json
import sys
from collections import Counter

import numpy as np
import soundfile as sf

from .analyze import DATA, SR

PHRASE = 8  # bars


def load_json(p):
    return json.loads(p.read_text()) if p.exists() else None


def bar_rms(slug: str, stem: str, bars: list[dict]) -> np.ndarray:
    y, _ = sf.read(DATA / "stems" / "htdemucs" / slug / f"{stem}.wav", dtype="float32")
    y = y.mean(1)
    return np.array([np.sqrt(np.mean(y[int(b["start"] * SR): int(b["end"] * SR)] ** 2) + 1e-12) for b in bars])


def rel(x: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(x, 5), np.percentile(x, 95)
    return np.clip((x - lo) / (hi - lo + 1e-9), 0, 1)


def anchor_phrases(a: dict, lines: list[dict]) -> int:
    """Pick the 8-bar phrase offset that best matches novelty peaks and lyric-line starts (with pickups)."""
    bars, nov = a["bars"], np.asarray(a["novelty"])
    beat = 60 / a["tempo"]["bpm"]
    starts = np.array([b["start"] for b in bars])
    best, best_s = 0, -1e9
    for off in range(PHRASE):
        idx = list(range(off, len(bars), PHRASE))
        s = float(nov[idx].sum())
        for ln in lines:
            if not ln.get("ok", True) or not ln.get("words"):
                continue
            d = starts[idx] - ln["start"]  # positive: line starts before the boundary (pickup)
            if np.any((d > -0.5 * beat) & (d < 2.5 * beat)):
                s += 1.0
        if s > best_s:
            best, best_s = off, s
    return best


def gemini_label_at(gem, t):
    if not gem:
        return None
    for s in gem.get("sections", []):
        if s["start"] <= t < s["end"]:
            return s["label"]
    return None


def estimate_mood(slug: str, a: dict, bars: list[dict]) -> dict:
    """Arousal and valence from the sound alone, for songs nobody has tagged: fast, busy, drum-driven and bright means excited."""
    def rms(stem):
        return float(np.sqrt(np.mean(bar_rms(slug, stem, bars) ** 2)))
    d, v, o = rms("drums"), rms("vocals"), rms("other") + 1e-6
    y, _ = sf.read(DATA / "stems" / "htdemucs" / slug / "drums.wav", dtype="float32")
    e = np.abs(y.mean(1))[: len(y) // 441 * 441].reshape(-1, 441).mean(1)
    hits = float(np.mean(np.diff(e) > 0.35 * np.percentile(e, 95)) * 100)       # drum hits per second
    x = 0.30 * np.clip((a["tempo"]["bpm"] - 70) / 70, 0, 1) + 0.40 * np.clip(d / (d + v + o) / 0.45, 0, 1) + 0.30 * np.clip(hits / 4.5, 0, 1)
    val = (0.6 if a["key"]["mode"] == "major" else 0.35) + 0.4 * (x - 0.5)
    return {"arousal": round(float(0.35 + 0.6 * x), 2), "valence": round(float(val), 2), "estimated": True}


def build(slug: str) -> dict:
    a = load_json(DATA / "analysis" / f"{slug}.json")
    ann = load_json(DATA / "annotations" / f"{slug}.json")
    gem = load_json(DATA / "gemini" / f"{slug}.json")
    bars = a["bars"]
    nb = len(bars)
    lines = a.get("lyrics", {}).get("lines", [])
    ann_lines = (ann or {}).get("lines", [])
    for i, ln in enumerate(lines):
        if i < len(ann_lines):
            ln["ann"] = ann_lines[i]

    drums = rel(np.log(bar_rms(slug, "drums", bars) + 1e-6))
    vox = rel(np.log(bar_rms(slug, "vocals", bars) + 1e-6))
    energy = rel(np.array([b["energyRaw"] for b in bars]))

    # hook detection: lines whose roman text repeats >= 3 times, or annotated as hook
    counts = Counter(ln.get("roman", "") for ln in lines if ln.get("words"))
    for ln in lines:
        a_ = ln.get("ann", {})
        ln["_hook"] = bool(a_.get("isHook")) or counts.get(ln.get("roman", ""), 0) >= 3
        ln["_callout"] = bool(a_.get("isCallout"))

    off = anchor_phrases(a, lines)
    bounds = ([0] if off else []) + list(range(off, nb, PHRASE)) + [nb]
    phrases = []
    for i in range(len(bounds) - 1):
        s, e = bounds[i], bounds[i + 1]
        if e - s < 2 and phrases:  # glue tiny tail onto previous
            phrases[-1]["endBar"] = e
            continue
        t0, t1 = bars[s]["start"], bars[e - 1]["end"]
        inside = [j for j, ln in enumerate(lines) if ln.get("words") and t0 - 0.3 <= ln["start"] < t1 - 0.3]
        anns = [lines[j].get("ann", {}) for j in inside]
        phrases.append({
            "i": len(phrases), "startBar": s, "endBar": e, "start": round(t0, 3), "end": round(t1, 3),
            "energy": round(float(energy[s:e].mean()), 3), "drums": round(float(drums[s:e].mean()), 3),
            "vocals": round(float(vox[s:e].mean()), 3), "lines": inside,
            "hook": bool(inside) and bool(np.mean([lines[j]["_hook"] for j in inside]) >= 0.5), "callout": any(lines[j]["_callout"] for j in inside),
            "valence": round(float(np.mean([x["valence"] for x in anns if "valence" in x])), 2) if any("valence" in x for x in anns) else None,
            "arousal": round(float(np.mean([x["arousal"] for x in anns if "arousal" in x])), 2) if any("arousal" in x for x in anns) else None,
            "gemini": gemini_label_at(gem, (t0 + t1) / 2),
        })

    # label phrases
    n = len(phrases)
    for k, p in enumerate(phrases):
        e, d, v, g = p["energy"], p["drums"], p["vocals"], (p["gemini"] or "")
        nxt = phrases[k + 1] if k + 1 < n else None
        if k == 0 and (e < 0.45 or d < 0.35 or g == "intro"):
            lab = "intro"
        elif k == n - 1 and (e < 0.6 or g == "outro"):
            lab = "outro"
        elif d < 0.3:
            lab = "breakdown"
        elif g in ("prechorus", "build") or (nxt and nxt["energy"] - e > 0.15 and e < 0.75):
            lab = "build"
        elif p["hook"] and e >= 0.55 or g in ("chorus", "hook"):
            lab = "chorus"
        elif v < 0.35 and e >= 0.55 or g == "drop":
            lab = "drop"
        else:
            lab = "verse"
        p["label"] = lab

    # entries: where B may start. Prefer builds/intros that pay off into a chorus/drop.
    def payoff_after(k):
        for j in range(k + 1, n):
            if phrases[j]["label"] in ("chorus", "drop") and phrases[j]["energy"] >= 0.6:
                return j
        return None

    entries = []
    for k, p in enumerate(phrases):
        if p["label"] in ("intro", "build", "breakdown") or (k > 0 and phrases[k - 1]["label"] in ("chorus", "drop") and p["label"] == "verse"):
            j = payoff_after(k)
            if j is None:
                continue
            lead = phrases[j]["startBar"] - p["startBar"]
            if not 4 <= lead <= 32:
                continue
            score = {"build": 1.0, "intro": 0.8, "breakdown": 0.6, "verse": 0.4}[p["label"]]
            score += 0.2 * (1 - abs(lead - 16) / 16) + 0.1 * (phrases[j]["hook"])
            entries.append({"phrase": k, "bar": p["startBar"], "type": p["label"], "payoffPhrase": j, "payoffBar": phrases[j]["startBar"],
                            "leadBars": lead, "drumsAtEntry": p["drums"], "score": round(score, 3)})

    # exits: phrases after a payoff where A can hand over (A must have delivered >= 1 chorus/drop)
    exits = []
    seen_payoff = False
    for k, p in enumerate(phrases):
        if p["label"] in ("chorus", "drop"):
            seen_payoff = True
        if not seen_payoff or k == 0:
            continue
        prev = phrases[k - 1]
        if prev["label"] in ("chorus", "drop") and p["label"] not in ("chorus", "drop"):
            typ, sc = "post-payoff", 1.0
        elif p["label"] in ("breakdown", "outro"):
            typ, sc = p["label"], 0.9 if p["label"] == "outro" else 0.8
        elif p["label"] in ("chorus", "drop") and k + 1 < n and phrases[k + 1]["label"] not in ("chorus", "drop"):
            typ, sc = "chorus-tail", 0.7  # hand over during the last payoff phrase
        else:
            typ, sc = "phrase", 0.5  # any phrase boundary after a payoff is a usable (lesser) exit
        # the line the crowd hears last before/at the exit: candidate for loop/stutter (wordplay from what's playing)
        last_lines = [j for j in prev["lines"] + p["lines"] if lines[j].get("ok", True)]
        exits.append({"phrase": k, "bar": p["startBar"], "type": typ, "score": sc, "playedBars": p["startBar"],
                      "lastLine": last_lines[-1] if last_lines else None})

    # loop/stutter material: each trusted line with its stutter words and the bar it lives in
    loops = []
    for j, ln in enumerate(lines):
        if not ln.get("words") or not ln.get("ok", True):
            continue
        bar = int(np.searchsorted([b["start"] for b in bars], ln["start"], side="right") - 1)
        sw = (ln.get("ann") or {}).get("stutterWords") or []
        if not ln.get("ann"):       # no tags: the longest-held words are the ones people sing along to
            sw = [w["roman"] for w in sorted(ln["words"], key=lambda w: w["start"] - w["end"])[:2] if w["end"] - w["start"] >= 0.25 and len(w["roman"]) >= 3]
        words = [w for w in ln["words"] if w["roman"] in sw] or ([ln["words"][0]] if ln["_hook"] or ln["_callout"] else [])
        if not words:
            continue
        loops.append({"line": j, "bar": max(bar, 0), "roman": ln.get("roman"), "hook": ln["_hook"], "callout": ln["_callout"],
                      "words": [{"roman": w["roman"], "start": w["start"], "end": w["end"]} for w in words],
                      "emotion": (ln.get("ann") or {}).get("emotion")})

    song_mood = (ann or {}).get("songMood") or {}
    mood = {"valence": song_mood.get("valence", gem.get("valence") if gem else None),
            "arousal": song_mood.get("arousal", gem.get("arousal") if gem else None),
            "labels": song_mood.get("labels") or (gem or {}).get("mood"), "summary": song_mood.get("summary")}
    if mood["arousal"] is None:
        mood = {**estimate_mood(slug, a, bars), "labels": mood["labels"] or [], "summary": mood["summary"]}
    ibi = np.diff(a["beats"])
    steady = float(np.mean(np.abs(ibi - np.median(ibi)) < 0.07 * np.median(ibi)))     # good songs: 0.92 and up, unmixable ones: under 0.7
    problem = None
    if len(bars) < 40:
        problem = "too short to mix"
    elif steady < 0.8:
        problem = "no steady beat found"
    elif not any(p["energy"] >= 0.5 and p["startBar"] >= 8 for p in phrases):
        problem = "no section loud enough to land on"
    return {
        "problem": problem,
        "slug": slug, "title": a.get("meta", {}).get("title", slug), "bpm": a["tempo"]["bpm"], "key": a["key"],
        "lufs": a["loudness"]["integratedLufs"], "mood": mood, "phraseOffset": off,
        "phrases": phrases, "entries": sorted(entries, key=lambda x: -x["score"]), "exits": exits, "loops": loops,
        "iconic": (gem or {}).get("iconicMoments", []), "geminiNotes": (gem or {}).get("djNotes"),
    }


if __name__ == "__main__":
    out = DATA / "cues"
    out.mkdir(exist_ok=True)
    slugs = sys.argv[1:] or sorted(p.stem for p in (DATA / "analysis").glob("*.json"))
    for slug in slugs:
        c = build(slug)
        (out / f"{slug}.json").write_text(json.dumps(c, indent=1))
        labs = " ".join(f"{p['startBar']}:{p['label'][:5]}" for p in c["phrases"])
        print(f"{slug:15s} off={c['phraseOffset']} | {labs}")
        print(f"{'':15s} entries: {[(e['type'], e['bar'], '->', e['payoffBar']) for e in c['entries'][:4]]}")
        print(f"{'':15s} exits:   {[(x['type'], x['bar']) for x in c['exits']]}")
