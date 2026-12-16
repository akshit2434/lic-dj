import zipfile

import numpy as np
import pytest

from licdj import library, share
from licdj.ingest import cuesheet
from licdj.ingest.align import best_path
from licdj.ingest.fetch import slugify
from licdj.ingest.lyrics import parse_lrc


def test_songs_are_usable(music):
    assert [s["slug"] for s in library.songs()] == ["first", "second", "third"]
    labels = {p["label"] for p in library.cue("first")["phrases"]}
    assert labels & {"chorus", "drop"} and library.cue("first")["loops"]


def test_unfinished_song_is_not_offered(music):
    library.write("half", "song", {"title": "Half", "source": {}})
    assert "half" in library.slugs() and not library.is_ready("half")
    assert "half" not in [s["slug"] for s in library.songs()]
    (library.folder("half") / "song.json").unlink()


def test_export_and_import(music, tmp_path, monkeypatch):
    share.export_music(str(tmp_path / "m.zip"))
    for m in (share, library):
        monkeypatch.setattr(m, "MUSIC", tmp_path / "other computer")
    share.import_music(str(tmp_path / "m.zip"))
    assert library.slugs() == ["first", "second", "third"] and all(map(library.is_ready, library.slugs()))


def test_import_ignores_anything_that_is_not_a_song(music, tmp_path):
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("music/../../evil.json", "{}")
        z.writestr("music/x/run.bat", "boo")
    with pytest.raises(SystemExit):
        share.import_music(str(tmp_path / "bad.zip"))


def test_slugs():
    assert slugify("Kar Gayi Chull!") == "kar-gayi-chull"
    assert slugify("काला चश्मा") == "song"


def test_lrc_lines_can_repeat():
    assert [(ln["lrcStart"], ln["text"]) for ln in parse_lrc("[00:10.00][00:30.50]hey\n[ar:x]\n[00:20]you\n[00:25]")] == [(10, "hey"), (20, "you"), (30.5, "hey")]


def test_alignment_finds_where_the_letters_are():
    p = np.full((9, 3), 0.05)       # blank, a, b: "a" in frames 2-3, "b" in frames 6-7
    for t, k in enumerate((0, 0, 1, 1, 0, 0, 2, 2, 0)):
        p[t, k] = 0.9
    assert best_path(np.log(p), np.array([1, 2]), 0).tolist() == [0, 0, 1, 1, 2, 2, 3, 3, 4]


def test_old_cue_sheets_are_renewed(music):
    new = library.cue("first")
    library.write("first", "cues", {**new, "version": 0, "phrases": []})
    cuesheet.renew_old()
    assert library.cue("first") == new
