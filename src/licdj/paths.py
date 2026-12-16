"""Where things live. Kept free of dependencies.

The music folder holds one folder per song, with everything that song needs. Copying a song's folder copies the song.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MUSIC = Path(os.environ.get("LICDJ_MUSIC") or ROOT / "music").expanduser()
INBOX = MUSIC / "inbox"     # drop your own audio files here
SR = 44100
STEMS = ("drums", "bass", "other", "vocals")
