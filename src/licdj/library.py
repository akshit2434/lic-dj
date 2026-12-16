"""The music folder: music/<song>/ with song.json (title, artist, source), mix + stems as FLAC and the JSON made by ingest."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .paths import INBOX, MUSIC, STEMS

AUDIO = ("mix", *STEMS)
READY = ("song.json", "analysis.json", "cues.json", "onsets.json", *(f"{a}.flac" for a in AUDIO))


def folder(slug: str) -> Path:
    return MUSIC / slug


def audio_file(slug: str, part: str) -> Path:
    return MUSIC / slug / f"{part}.flac"


def read(slug: str, name: str, default=None):
    """music/<slug>/<name>.json, or `default` if it isn't there."""
    p = MUSIC / slug / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def write(slug: str, name: str, doc, indent=None):
    """Written next to the old file and swapped in, so a crash or an unplugged disk never leaves half a file."""
    p = MUSIC / slug / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.part")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=indent), encoding="utf-8")
    os.replace(tmp, p)


def slugs() -> list[str]:
    """Every song folder, finished or not."""
    if not MUSIC.exists():
        return []
    return sorted(p.name for p in MUSIC.iterdir() if p.is_dir() and p != INBOX and (p / "song.json").exists())


def fingerprint() -> tuple:
    """Changes whenever a song is added, finished or removed."""
    return tuple((s, is_ready(s), (MUSIC / s / "cues.json").stat().st_mtime_ns if is_ready(s) else 0) for s in slugs())


def is_ready(slug: str) -> bool:
    return all((MUSIC / slug / f).exists() for f in READY)


def cue(slug: str) -> dict:
    return read(slug, "cues")


def songs() -> list[dict]:
    """What the player shows: songs that are processed and can be mixed."""
    out = []
    for slug in slugs():
        if not is_ready(slug):
            continue
        c, info = cue(slug), read(slug, "song")
        if c.get("problem"):        # ingest found it unusable
            continue
        out.append({"slug": slug, "title": info["title"], "artist": info.get("artist", ""), "bpm": round(c["bpm"], 1),
                    "camelot": c["key"]["camelot"], "arousal": c["mood"].get("arousal"), "labels": (c["mood"].get("labels") or [])[:4]})
    return out
