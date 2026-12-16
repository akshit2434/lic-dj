"""Timed lyrics: the official text from LRCLIB, every word lined up with this recording's own voice.

Put a lyrics.lrc in the song's folder to use your own text instead.
"""
from __future__ import annotations

import re

import numpy as np

from .. import library
from ..paths import SR
from .align import align, emissions, letters, readable
from .audio import load

API = "https://lrclib.net/api/search"
UA = {"User-Agent": "licdj (personal DJ project)"}
LRC_LINE = re.compile(r"^((?:\[\d+:\d+(?:\.\d+)?\])+)(.*)$")
LANGUAGES = (("pan", re.compile(r"[਀-੿]")), ("hin", re.compile(r"[ऀ-ॿ]")))        # by script; everything else counts as Latin


def language(text: str) -> str:
    return next((code for code, script in LANGUAGES if script.search(text)), "eng")


def parse_lrc(text: str) -> list[dict]:
    lines = []
    for raw in text.splitlines():
        m = LRC_LINE.match(raw.strip())
        if m and m[2].strip():
            for mm, ss in re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", m[1]):
                lines.append({"lrcStart": int(mm) * 60 + float(ss), "text": m[2].strip()})
    return sorted(lines, key=lambda l: l["lrcStart"])


def candidates(slug: str, title: str, artist: str, duration: float, n: int = 3) -> list[dict]:
    """The n most likely versions of the lyrics, best guess first. They are all lined up and the one that fits the voice is kept."""
    own = library.folder(slug) / "lyrics.lrc"
    if own.exists():
        return [{"id": "lyrics.lrc", "lines": parse_lrc(own.read_text(encoding="utf-8-sig"))}]
    import requests
    for q in (f"{title} {artist}", title):
        res = requests.get(API, params={"q": q}, headers=UA, timeout=20).json()
        if res:
            break
    first = title.lower().split()[0]
    found, seen = [], set()
    for r in sorted((r for r in res if r.get("syncedLyrics") and first in r["trackName"].lower()),
                    key=lambda r: abs((r.get("duration") or 0) - duration) - (3 if language(r["syncedLyrics"]) == "eng" else 0)):
        text = re.sub(r"[\[\]\d:.\s]", "", r["syncedLyrics"])[:400]
        if text not in seen:
            seen.add(text)
            found.append({"id": r["id"], "lines": parse_lrc(r["syncedLyrics"])})
    return found[:n]


def line_up(logp: np.ndarray, lines: list[dict]) -> list[dict]:
    """Start and end of every word, and for every line whether it can be trusted."""
    words = []      # (line, text, plain letters, how to show it)
    for i, ln in enumerate(lines):
        for w in ln["text"].split():
            lang = language(w)
            plain = letters(w, lang)
            if plain.strip("'"):
                words.append((i, w, plain, readable(plain, lang)))
    out = [{**ln, "words": []} for ln in lines]
    for (i, text, _, roman), (start, end, score) in zip(words, align(logp, [w[2] for w in words])):
        out[i]["words"].append({"text": text, "roman": roman, "start": round(start, 3), "end": round(end, 3), "score": round(score, 3)})
    sung = [ln for ln in out if ln["words"]]
    for ln in sung:
        ln["start"], ln["end"] = ln["words"][0]["start"], ln["words"][-1]["end"]
        ln["score"] = round(float(np.mean([w["score"] for w in ln["words"]])), 3)
        ln["roman"] = " ".join(w["roman"] for w in ln["words"])
    offset = float(np.median([ln["start"] - ln["lrcStart"] for ln in sung])) if sung else 0.0      # this may be another edit of the song
    for ln in sung:
        ln["drift"] = round(abs(ln["start"] - ln["lrcStart"] - offset), 2)
        ln["ok"] = bool(ln["drift"] < 4.0 and ln["score"] > 0.15)
    return out


def find_lyrics(slug: str) -> dict:
    info, duration = library.read(slug, "song"), library.read(slug, "analysis")["durationSec"]
    logp, best, best_score = None, None, 0.0
    for cand in candidates(slug, info["title"], info.get("artist", ""), duration):
        if len(cand["lines"]) < 4:
            continue
        if logp is None:
            logp = emissions(load(slug, "vocals").mean(1), SR)
        try:
            lines = line_up(logp, cand["lines"])
        except ValueError as e:      # one odd version must not stop the song
            print(f"{slug}: lyrics {cand['id']} don't fit ({e})")
            continue
        ok = sum(bool(l.get("ok")) for l in lines)
        if best is None or ok * ok / len(lines) > best_score:
            best_score, best = ok * ok / len(lines), {"source": f"lrclib:{cand['id']}", "okLines": ok, "lines": lines}
        if ok >= 0.85 * len(lines):
            break
    return best or {"source": "none", "lines": []}
