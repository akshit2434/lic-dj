"""Lyrics stage: fetch synced lyrics from LRCLIB, force-align words onto the vocals stem.

Usage: uv run python -m licdj.lyrics <slug> [...]
Needs data/raw/songs.tsv (slug, ytid, title, artist) and data/stems/htdemucs/<slug>/vocals.wav.
Adds a "lyrics" block to data/analysis/<slug>.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import requests
import torch

from .analyze import DATA

UA = {"User-Agent": "licdj-local/0.1 (personal project)"}
LRC_LINE = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?)\](.*)$")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
GURMUKHI = re.compile(r"[਀-੿]")

def songs() -> dict[str, dict]:
    out = {}
    for line in (DATA / "raw" / "songs.tsv").read_text().splitlines():
        slug, ytid, title, artist = line.split("\t")
        out[slug] = {"ytid": ytid, "title": title, "artist": artist}
    return out


def fetch_lrc(title: str, artist: str, duration: float, n: int = 3) -> list[dict]:
    """The n most likely versions of the lyrics, best guess first. main() aligns them all and keeps the one that fits the audio."""
    res = requests.get("https://lrclib.net/api/search", params={"q": f"{title} {artist}"}, headers=UA, timeout=20).json()
    if not res:
        res = requests.get("https://lrclib.net/api/search", params={"q": title}, headers=UA, timeout=20).json()
    synced = [r for r in res if r.get("syncedLyrics") and title.lower().split()[0] in r["trackName"].lower()]
    # closest duration; small bonus for Latin script (nicer display)
    def cost(r):
        latin = not (DEVANAGARI.search(r["syncedLyrics"]) or GURMUKHI.search(r["syncedLyrics"]))
        return abs((r.get("duration") or 0) - duration) - (3 if latin else 0)

    out, seen = [], set()
    for r in sorted(synced, key=cost):
        k = re.sub(r"[\[\]\d:.\s]", "", r["syncedLyrics"])[:400]
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out[:n]


def parse_lrc(text: str) -> list[dict]:
    lines = []
    for raw in text.splitlines():
        m = LRC_LINE.match(raw.strip())
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        words = m.group(3).strip()
        if words:
            lines.append({"lrcStart": t, "text": words})
    return lines


def lang_for(text: str) -> str:
    if GURMUKHI.search(text):
        return "pan"
    if DEVANAGARI.search(text):
        return "hin"
    return "eng"


def align(slug: str, lines: list[dict], model, tokenizer, device) -> list[dict]:
    from ctc_forced_aligner import (generate_emissions, get_alignments, get_spans, load_audio,
                                    postprocess_results, preprocess_text, text_normalize)
    from uroman import Uroman

    ur = Uroman()
    audio = load_audio(str(DATA / "stems" / "htdemucs" / slug / "vocals.wav"), model.dtype, device)
    emissions, stride = generate_emissions(model, audio, batch_size=4)

    words = []  # (lineIdx, wordText)
    for li, ln in enumerate(lines):
        for w in ln["text"].split():
            lang = lang_for(w)
            if text_normalize(w, lang).strip():
                words.append((li, w, lang))
    lang = lang_for(" ".join(l["text"] for l in lines))
    text = " ".join(w for _, w, _ in words)
    tokens, text_starred = preprocess_text(text, romanize=True, language=lang)
    segments, scores, blank = get_alignments(emissions, tokens, tokenizer)
    spans = get_spans(tokens, segments, blank)
    results = postprocess_results(text_starred, spans, stride, scores)
    assert len(results) == len(words), (len(results), len(words))

    out_lines = [{**ln, "words": []} for ln in lines]
    for (li, w, wl), r in zip(words, results):
        roman = ur.romanize_string(w, lcode=wl if wl != "eng" else None)
        out_lines[li]["words"].append({
            "text": w, "roman": re.sub(r"[^\w'\-]", "", roman).lower() or w.lower(),
            "start": round(r["start"], 3), "end": round(r["end"], 3), "score": round(float(np.exp(r["score"])), 3),
        })
    # line timing + global offset vs LRC (our audio may be a different edit)
    for ln in out_lines:
        if ln["words"]:
            ln["start"], ln["end"] = ln["words"][0]["start"], ln["words"][-1]["end"]
            ln["score"] = round(float(np.mean([w["score"] for w in ln["words"]])), 3)
            ln["roman"] = " ".join(w["roman"] for w in ln["words"])
    offs = [ln["start"] - ln["lrcStart"] for ln in out_lines if ln["words"]]
    offset = float(np.median(offs)) if offs else 0.0
    for ln in out_lines:
        if ln["words"]:
            drift = abs(ln["start"] - ln["lrcStart"] - offset)
            # trustworthy if timing agrees with LRC (after offset) and the aligner is confident
            ln["ok"] = bool(drift < 4.0 and ln["score"] > 0.15)
            ln["drift"] = round(drift, 2)
    return out_lines, offset


def main(slugs: list[str]):
    from ctc_forced_aligner import load_alignment_model

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model, tokenizer = load_alignment_model(device, dtype=torch.float32)
    meta = songs()
    for slug in slugs:
        path = DATA / "analysis" / f"{slug}.json"
        doc = json.loads(path.read_text())
        m = meta[slug]
        best = None
        for cand in fetch_lrc(m["title"], m["artist"], doc["durationSec"]):
            lines = parse_lrc(cand["syncedLyrics"])
            if len(lines) < 4:
                continue
            try:
                got = align(slug, lines, model, tokenizer, device)
            except Exception as e:      # one odd version must not stop the song
                print(f"{slug}: lrclib {cand['id']} could not be aligned ({type(e).__name__})")
                continue
            ok = sum(bool(l.get("ok")) for l in got[0])
            if best is None or ok * ok / len(lines) > best[0]:
                best = (ok * ok / len(lines), cand, *got)
            if ok >= 0.85 * len(lines):
                break
        if best is None:
            doc["lyrics"] = {"source": "none", "lines": []}
            print(slug, "no lyrics found")
        else:
            _, lrc, aligned, offset = best
            ok = sum(1 for l in aligned if l.get("ok"))
            doc["lyrics"] = {
                "source": "lrclib+ctc-align", "lrclibId": lrc["id"], "lrcDuration": lrc.get("duration"),
                "language": lang_for(lrc["syncedLyrics"]), "offsetVsLrc": round(offset, 2),
                "lines": aligned, "okLines": ok,
            }
            print(f"{slug}: lrclib {lrc['id']} ({lrc['trackName']} / {lrc['artistName']}), {len(aligned)} lines, "
                  f"{ok} trusted, offset {offset:+.1f}s")
        doc["meta"] = {**m, "slug": slug}
        path.write_text(json.dumps(doc))


if __name__ == "__main__":
    main(sys.argv[1:])
