"""The DJ's cue sheet: the song in 8-bar phrases with what each is good for, its loopable words, its mood, and whether it can be mixed.

Cheap (about a second) and needs no neural network. When the rules here change, raise VERSION: the player then rebuilds every song's
cue sheet by itself the next time it starts.
"""
from __future__ import annotations

from collections import Counter

import numpy as np
import soundfile as sf

from .. import library
from ..paths import SR

VERSION = 1
PHRASE = 8  # bars


def bar_rms(slug: str, stem: str, bars: list[dict]) -> np.ndarray:
    y = sf.read(library.audio_file(slug, stem), dtype="float32", always_2d=True)[0].mean(1)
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


def section_at(notes: dict, t: float) -> str:
    """What a human (or a listening model) called this part of the song, if there are notes."""
    return next((s["label"] for s in notes.get("sections", []) if s["start"] <= t < s["end"]), "")


def estimate_mood(slug: str, a: dict, bars: list[dict]) -> dict:
    """Arousal and valence from the sound alone, for songs nobody has tagged: fast, busy, drum-driven and bright means excited."""
    def rms(stem):
        return float(np.sqrt(np.mean(bar_rms(slug, stem, bars) ** 2)))
    d, v, o = rms("drums"), rms("vocals"), rms("other") + 1e-6
    y = sf.read(library.audio_file(slug, "drums"), dtype="float32", always_2d=True)[0]
    e = np.abs(y.mean(1))[: len(y) // 441 * 441].reshape(-1, 441).mean(1)
    hits = float(np.mean(np.diff(e) > 0.35 * np.percentile(e, 95)) * 100)       # drum hits per second
    x = 0.30 * np.clip((a["tempo"]["bpm"] - 70) / 70, 0, 1) + 0.40 * np.clip(d / (d + v + o) / 0.45, 0, 1) + 0.30 * np.clip(hits / 4.5, 0, 1)
    val = (0.6 if a["key"]["mode"] == "major" else 0.35) + 0.4 * (x - 0.5)
    return {"arousal": round(float(0.35 + 0.6 * x), 2), "valence": round(float(val), 2), "estimated": True}


def label_phrases(phrases: list[dict]):
    """intro, verse, build, breakdown, chorus, drop or outro."""
    n = len(phrases)
    for k, p in enumerate(phrases):
        e, d, v, g = p["energy"], p["drums"], p["vocals"], p.pop("noted")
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


def cut_phrases(a: dict, lines: list[dict], notes: dict, slug: str) -> list[dict]:
    bars = a["bars"]
    drums, vox = (rel(np.log(bar_rms(slug, s, bars) + 1e-6)) for s in ("drums", "vocals"))
    energy = rel(np.array([b["energyRaw"] for b in bars]))
    off = anchor_phrases(a, lines)
    bounds = ([0] if off else []) + list(range(off, len(bars), PHRASE)) + [len(bars)]
    phrases = []
    for s, e in zip(bounds, bounds[1:]):
        if e - s < 2 and phrases:  # glue a tiny tail onto the previous one
            phrases[-1]["endBar"] = e
            continue
        t0, t1 = bars[s]["start"], bars[e - 1]["end"]
        hooks = [ln["hook"] for ln in lines if ln.get("words") and t0 - 0.3 <= ln["start"] < t1 - 0.3]
        phrases.append({"i": len(phrases), "startBar": s, "endBar": e, "start": round(t0, 3), "end": round(t1, 3),
                        "energy": round(float(energy[s:e].mean()), 3), "drums": round(float(drums[s:e].mean()), 3),
                        "vocals": round(float(vox[s:e].mean()), 3), "hook": bool(hooks) and bool(np.mean(hooks) >= 0.5),
                        "noted": section_at(notes, (t0 + t1) / 2)})
    label_phrases(phrases)
    return phrases


def find_loops(a: dict, lines: list[dict]) -> list[dict]:
    """Lines that can be looped or stuttered: where they are, and which of their words are worth repeating."""
    starts = [b["start"] for b in a["bars"]]
    loops = []
    for j, ln in enumerate(lines):
        if not ln.get("words") or not ln.get("ok", True):
            continue
        strong = ln["tag"].get("stutterWords") or []
        if not ln["tag"]:       # no tags: the longest-held words are the ones people sing along to
            strong = [w["roman"] for w in sorted(ln["words"], key=lambda w: w["start"] - w["end"])[:2] if w["end"] - w["start"] >= 0.25 and len(w["roman"]) >= 3]
        words = [w for w in ln["words"] if w["roman"] in strong] or ([ln["words"][0]] if ln["hook"] or ln["tag"].get("isCallout") else [])
        if words:
            loops.append({"line": j, "bar": max(0, int(np.searchsorted(starts, ln["start"], side="right") - 1)), "roman": ln["roman"],
                          "hook": ln["hook"], "words": [{k: w[k] for k in ("roman", "start", "end")} for w in words]})
    return loops


def find_problem(a: dict, phrases: list[dict]) -> str | None:
    """Why this song can't be mixed, or None."""
    ibi = np.diff(a["beats"])
    steady = float(np.mean(np.abs(ibi - np.median(ibi)) < 0.07 * np.median(ibi)))     # good songs: 0.92 and up, unmixable ones: under 0.7
    if len(a["bars"]) < 40:
        return "too short to mix"
    if steady < 0.8:
        return "no steady beat found"
    if not any(p["energy"] >= 0.5 and p["startBar"] >= 8 for p in phrases):
        return "no section loud enough to land on"
    return None


def build(slug: str) -> dict:
    a, tags, notes = library.read(slug, "analysis"), library.read(slug, "tags", {}), library.read(slug, "notes", {})
    lines = library.read(slug, "lyrics", {}).get("lines", [])
    said = Counter(ln["roman"] for ln in lines if ln.get("words"))
    tagged = {t["idx"]: t for t in tags.get("lines", [])}
    for i, ln in enumerate(lines):
        ln["tag"] = tagged.get(i, {})
        ln["hook"] = bool(ln["tag"].get("isHook")) or said[ln.get("roman", "")] >= 3       # tagged as one, or sung three times
    phrases = cut_phrases(a, lines, notes, slug)
    mood = {k: tags.get("songMood", {}).get(k) for k in ("valence", "arousal", "labels", "summary")}
    if mood["arousal"] is None:
        mood = {"labels": [], "summary": None, **estimate_mood(slug, a, a["bars"])}
    return {"version": VERSION, "slug": slug, "problem": find_problem(a, phrases), "title": library.read(slug, "song")["title"], "bpm": a["tempo"]["bpm"], "key": a["key"],
            "lufs": a["loudness"]["integratedLufs"], "mood": mood, "phrases": phrases, "loops": find_loops(a, lines)}


def renew_old():
    """After an update of the DJ: rebuild the cue sheets that were written with older rules."""
    old = [s for s in library.slugs() if library.is_ready(s) and library.cue(s).get("version") != VERSION]
    for i, slug in enumerate(old):
        print(f"Updating cue sheets for this version ({i + 1}/{len(old)}): {slug}", flush=True)
        library.write(slug, "cues", build(slug))
