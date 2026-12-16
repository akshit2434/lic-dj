"""The `dj` command."""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys

from . import library
from .paths import INBOX, MUSIC, ROOT


def play(a):
    from .live.server import serve
    serve(a.port, a.seed, open_page=not a.no_open)


def add(a):
    from .ingest import fetch, pipeline
    names = list(a.songs)
    if a.file:
        with open(a.file, encoding="utf-8") as f:
            names += [line.strip() for line in f if line.strip() and not line.startswith("#")]
    names = names or [s for s in library.slugs() if not library.is_ready(s)] + fetch.inbox()       # first finish what was interrupted
    if not names:
        print(f'Nothing to add. Try:  dj add "Song - Artist"   or put audio files named "Song - Artist" in {INBOX}')
        return 0
    return 0 if pipeline.add(names, not a.no_claude) else 1


def redo(a):
    from .ingest import pipeline
    for slug in (library.slugs() if a.song == "all" else [a.song]):
        if slug not in library.slugs():
            print(f"No song called {slug!r}. `dj songs` lists them.")
            return 1
        try:
            print(f"{slug}: {pipeline.describe(pipeline.redo(slug, a.stage, not a.no_claude))}")
        except ValueError as e:
            print(f"{slug}: {e}")
            return 1


def songs(a):
    every = library.slugs()
    for slug in every:
        info = library.read(slug, "song")
        c = library.cue(slug) if library.is_ready(slug) else None
        state = "unfinished: run `dj add`" if c is None else f"can't be mixed: {c['problem']}" if c.get("problem") else f"{c['bpm']:.0f} BPM  {c['key']['camelot']}"
        print(f"{slug:32s} {info['title'][:34]:34s} {info.get('artist', '')[:28]:28s} {state}")
    print(f"\n{len(every)} songs in {MUSIC}")


def update(a):
    if not (ROOT / ".git").exists():
        print("This copy wasn't made with git, so it can't update itself. Clone the repository once and move your music folder into it.")
        return 1
    r = subprocess.run(["git", "-C", str(ROOT), "pull", "--ff-only"])
    if r.returncode:
        print("\nCouldn't update. If you changed files yourself, commit or undo that first (git status shows them). Your music is not affected.")
        return 1
    print("\nUp to date. If the player is open, close it and start it again. Anything new it needs is installed on that start.")


def doctor(a):
    ok = lambda good, text: print(("  ok   " if good else "  !!   ") + text)
    every, ready = library.slugs(), library.songs()
    ok(True, f"Python {sys.version.split()[0]} on {sys.platform}")
    ok(len(ready) >= 2, f"{len(ready)} of {len(every)} songs can be mixed ({MUSIC})" + ("" if len(ready) >= 2 else ": the DJ needs at least two"))
    for slug in every:
        if not library.is_ready(slug):
            missing = [f for f in library.READY if not (library.folder(slug) / f).exists()]
            ok(False, f"{slug} is unfinished (no {', '.join(missing)}): run `dj add`")
    free = shutil.disk_usage(MUSIC if MUSIC.exists() else ROOT).free / 1e9
    ok(free > 5, f"{free:.0f} GB free (a song takes about 0.1 GB, the tools for adding songs about 2.5 GB)")
    if importlib.util.find_spec("torch"):
        from .ingest.audio import ffmpeg
        from .ingest.models import device
        ok(True, f"adding songs: installed, runs on {device()}, {os.path.basename(ffmpeg())}")
    else:
        ok(True, "adding songs: not installed yet, happens by itself the first time you use `dj add`")
    ok(True, "mood tags: " + ("by Claude" if shutil.which("claude") else "estimated from the sound (the optional `claude` command isn't installed)"))


def export(a):
    from .share import export_music
    export_music(a.zip)


def import_(a):
    from .share import import_music
    import_music(a.zip)


def main():
    for s in (sys.stdout, sys.stderr):      # a Windows console may not know every letter of a song title
        if hasattr(s, "reconfigure"):
            s.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(prog="dj", description="LICDJ: an AI DJ for your own songs. Without a command it starts the player.")
    sub = ap.add_subparsers(dest="command", metavar="command")

    def command(name, run, help):
        p = sub.add_parser(name, help=help, description=help)
        p.set_defaults(run=run)
        return p

    p = command("play", play, "start the player and open it in the browser (the default)")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--seed", type=int, default=7, help="same seed and same choices = same set")
    p.add_argument("--no-open", action="store_true", help="don't open the browser")
    p = command("add", add, "download and process songs; without names: everything in music/inbox, or whatever was interrupted")
    p.add_argument("songs", nargs="*", metavar="song", help='"Song - Artist", or an audio file')
    p.add_argument("--file", help="text file with one song per line")
    p.add_argument("--no-claude", action="store_true", help="don't ask Claude for mood and hook words")
    p = command("redo", redo, "process a song again from a stage on")
    p.add_argument("song", help="its folder name (see `dj songs`), or all")
    p.add_argument("stage", nargs="?", default="lyrics", help="fetch, stems, analysis, lyrics, tags, onsets or cues (default: lyrics)")
    p.add_argument("--no-claude", action="store_true")
    command("songs", songs, "list the music folder")
    command("update", update, "get the newest version of the DJ from GitHub; your music stays as it is")
    command("doctor", doctor, "check that everything is in place")
    p = command("export", export, "pack the music folder into one zip for another computer")
    p.add_argument("zip", nargs="?", default="licdj-music.zip")
    p = command("import", import_, "unpack such a zip; songs you already have are kept")
    p.add_argument("zip")

    argv = sys.argv[1:]
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help")):
        argv = ["play", *argv]
    a = ap.parse_args(argv)
    try:
        sys.exit(a.run(a))
    except KeyboardInterrupt:
        sys.exit(130)
