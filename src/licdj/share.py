"""Moving processed songs between computers as one zip file."""
from __future__ import annotations

import os
import re
import shutil
import zipfile
from pathlib import Path

from . import library
from .paths import MUSIC

NAME = re.compile(r"^music/([a-z0-9][a-z0-9-]*)/([a-z]+\.(?:flac|json|lrc))$")


def export_music(target: str):
    """Every finished song, stored as it is: FLAC doesn't get any smaller."""
    out = Path(target).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    slugs = [s for s in library.slugs() if library.is_ready(s)]
    if not slugs:
        raise SystemExit(f"No finished songs in {MUSIC}.")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for slug in slugs:
            for p in sorted(library.folder(slug).iterdir()):
                name = f"music/{slug}/{p.name}"
                if NAME.match(name):
                    z.write(p, name)
    os.replace(tmp, out)
    print(f"{len(slugs)} songs, {out.stat().st_size / 1e9:.1f} GB: {out}")


def import_music(source: str):
    with zipfile.ZipFile(Path(source).expanduser()) as z:
        files: dict[str, list] = {}
        for info in z.infolist():
            m = NAME.match(info.filename)       # nothing else gets out of the zip, so it can't write anywhere else
            if m:
                files.setdefault(m[1], []).append((info, m[2]))
        if not files:
            raise SystemExit("That zip has no songs in it. It should come from `dj export`.")
        new = [s for s in sorted(files) if not library.is_ready(s)]
        for i, slug in enumerate(new):
            print(f"[{i + 1}/{len(new)}] {slug}", flush=True)
            folder = MUSIC / slug
            folder.mkdir(parents=True, exist_ok=True)
            # cues.json last: the player shows a song as soon as everything is there
            for info, name in sorted(files[slug], key=lambda x: x[1] == "cues.json"):
                tmp = folder / (name + ".part")
                with z.open(info) as src, tmp.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                os.replace(tmp, folder / name)
    print(f"{len(new)} songs added, {len(files) - len(new)} were already here: {MUSIC}")
