"""Adding a song, from its name to ready-to-mix. Every stage writes its own file into the song's folder and is skipped when that file is
already there, so an interrupted song simply continues where it stopped. Nothing is tuned by hand per song.

    stage      writes                              what
    fetch      mix.flac                            download, or copy of your own file
    stems      drums, bass, other, vocals .flac    the song taken apart
    analysis   analysis.json                       beats, bars, tempo, key, loudness, energy
    lyrics     lyrics.json                         the words and when they are sung
    tags       tags.json                           mood and hook words (optional, needs the `claude` command)
    onsets     onsets.json                         exact start of every word, drum timing
    cues       cues.json                           the DJ's cue sheet
"""
from __future__ import annotations

import time

from .. import library
from ..paths import STEMS
from . import cuesheet, tags
from .fetch import fetch, find

STAGES = ("fetch", "stems", "analysis", "lyrics", "tags", "onsets", "cues")
SAYS = {"fetch": "getting the audio", "stems": "taking it apart into voice, drums, bass and music", "analysis": "finding beats, key and energy",
        "lyrics": "lining up the lyrics", "tags": "reading the mood", "onsets": "measuring exact hits", "cues": "writing the cue sheet"}


def _files(stage: str) -> tuple[str, ...]:
    return {"fetch": ("mix.flac",), "stems": tuple(f"{s}.flac" for s in STEMS)}.get(stage, (f"{stage}.json",))


def _done(slug: str, stage: str) -> bool:
    return all((library.folder(slug) / f).exists() for f in _files(stage))


def _run(slug: str, stage: str):
    """Imports happen here, so that a finished song doesn't load a single neural network."""
    if stage == "fetch":
        fetch(slug)
    elif stage == "stems":
        from .audio import load, save
        from .models import separate
        for part, y in separate(load(slug, "mix")).items():
            save(slug, part, y)
    elif stage == "analysis":
        from .analyze import analyze
        library.write(slug, "analysis", analyze(slug))
    elif stage == "lyrics":
        from .lyrics import find_lyrics
        old, new = library.read(slug, "lyrics-old", {}).get("lines"), find_lyrics(slug)
        library.write(slug, "lyrics", new)
        if old is not None and [ln.get("roman") for ln in old] != [ln.get("roman") for ln in new["lines"]]:
            (library.folder(slug) / "tags.json").unlink(missing_ok=True)        # they belong to lines that are gone
        (library.folder(slug) / "lyrics-old.json").unlink(missing_ok=True)
    elif stage == "tags":
        library.write(slug, "tags", tags.find_tags(slug), indent=1)
    elif stage == "onsets":
        from .onsets import find_onsets
        library.write(slug, "onsets", find_onsets(slug))
    elif stage == "cues":
        library.write(slug, "cues", cuesheet.build(slug))


def process(slug: str, use_claude: bool = True) -> dict:
    """Run every stage that is missing. Returns the cue sheet."""
    ran = False
    for stage in STAGES:
        if _done(slug, stage) and not (stage == "cues" and ran):
            continue
        if stage == "tags" and not (use_claude and tags.available() and library.read(slug, "lyrics")["lines"]):
            continue
        print(f"{slug}: {SAYS[stage]}", flush=True)
        try:
            _run(slug, stage)
            ran = True
        except Exception as e:
            if stage != "tags":
                raise
            print(f"{slug}: skipped, the mood is estimated from the sound instead ({type(e).__name__}: {e})", flush=True)
    return library.cue(slug)


def redo(slug: str, stage: str, use_claude: bool = True) -> dict:
    """Throw away a stage and everything after it, and do it again. Tags may be hand-made, so they survive unless you name them
    or the lyrics turn out to be a different text."""
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}; choose one of {', '.join(STAGES)}")
    if stage == "fetch" and "youtube" not in library.read(slug, "song")["source"]:
        raise ValueError("this song came from a file of yours: delete its folder and add the file again")
    lyrics = library.folder(slug) / "lyrics.json"
    if lyrics.exists() and STAGES.index(stage) <= STAGES.index("lyrics"):
        lyrics.replace(lyrics.with_name("lyrics-old.json"))
    for s in STAGES[STAGES.index(stage):]:
        if s != "tags" or stage == "tags":
            for f in _files(s):
                (library.folder(slug) / f).unlink(missing_ok=True)
    return process(slug, use_claude)


def describe(c: dict) -> str:
    if c["problem"]:
        return f"can't be mixed: {c['problem']}"
    guess = " (estimated)" if c["mood"].get("estimated") else ""
    return f"ready: {c['bpm']:.0f} BPM, {c['key']['camelot']}, energy {c['mood']['arousal']}{guess}, {len(c['loops'])} loopable lines"


def add(names: list[str], use_claude: bool = True) -> bool:
    """Add a list of songs. One bad song doesn't stop the list. Returns whether all of them worked."""
    report, good = [], True
    for i, name in enumerate(names):
        print(f"\n[{i + 1}/{len(names)}] {name}", flush=True)
        t0 = time.time()
        try:
            says = describe(process(find(name), use_claude))
        except Exception as e:
            good, says = False, f"FAILED: {type(e).__name__}: {e}"
        report.append(f"{name}: {says}")
        print(f"{report[-1]}  [{time.time() - t0:.0f} s]", flush=True)
    if len(names) > 1:
        print("\n" + "\n".join(report), flush=True)
    return good
