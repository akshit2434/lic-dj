"""Where songs come from: a name is looked up and downloaded, a file is copied in."""
from __future__ import annotations

import re
import tempfile
import unicodedata
from pathlib import Path

from .. import library
from ..paths import INBOX
from .audio import decode, save

AUDIO_FILES = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".webm", ".wma", ".aiff", ".aif", ".mp4"}
NOT_THE_SONG = re.compile(r"\b(live|cover|karaoke|instrumental|slowed|reverb|lo-?fi|remix|mashup|8d|nightcore|sped|teaser|trailer|reaction|jukebox|dance|status|edit|bass boosted|vocals only|without music|ringtone|16d|mix|unplugged|jhankar|dj)\b", re.I)


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].strip("-") or "song"


def _youtube(**options):
    from yt_dlp import YoutubeDL
    try:        # YouTube needs a JavaScript engine next to yt-dlp; this one came with the Python packages
        import deno
        options["js_runtimes"] = {"deno": {"path": deno.find_deno_bin()}}
    except (ImportError, FileNotFoundError):
        pass
    return YoutubeDL({"quiet": True, "no_warnings": True, "noprogress": True, **options})


def search(query: str) -> dict:
    """Best match for a song name: the normal studio version, not a live take, remix or cover."""
    with _youtube(extract_flat=True) as y:
        res = y.extract_info(f"ytsearch8:{query} audio", download=False)["entries"]
    res = [e for e in res if e.get("title")]        # when YouTube is asked too often, it answers with nameless results
    want = set(slugify(query).split("-"))

    def score(i, e):
        d = e.get("duration") or 0
        bad = len({m.lower() for m in NOT_THE_SONG.findall(e["title"])} - want)
        hit = len(want & set(slugify(e["title"] + " " + (e.get("channel") or "")).split("-"))) / max(1, len(want))
        film = bool(re.search(r"\bvideo\b", e["title"], re.I)) and not re.search(r"\b(lyric|lyrics|lyrical|audio)\b", e["title"], re.I)     # talking, pauses
        return 2 * hit - 1.5 * bad - 0.4 * film - 0.12 * i - (3 if not 100 <= d <= 480 else 0)

    if not res:
        raise RuntimeError("nothing found (or YouTube wants a break: try again in a few minutes)")
    return max(enumerate(res), key=lambda x: score(*x))[1]


def _new_slug(title: str, artist: str) -> str:
    taken = set(library.slugs())
    tries = [slugify(title), slugify(f"{title} {artist}"), *(f"{slugify(title)}-{i}" for i in range(2, 100))]
    return next(s for s in tries if s not in taken and s != INBOX.name)


def _names(text: str) -> tuple[str, str]:
    """"Song - Artist" -> (song, artist)"""
    title, _, artist = (x.strip() for x in text.partition(" - "))
    return title, artist


def find(query: str) -> str:
    """The song's slug; a song that isn't in the library yet is looked up and gets its folder (without audio)."""
    path = Path(query).expanduser()
    is_file = path.suffix.lower() in AUDIO_FILES and path.is_file()
    known = {s: library.read(s, "song") for s in library.slugs()}
    want = slugify(path.stem if is_file else query)
    for slug, info in known.items():
        if query == slug or want in (slugify(info["title"]), slugify(f"{info['title']} {info.get('artist', '')}")):
            return slug
    if is_file:
        title, artist = _names(path.stem)
        source = {"file": str(path.resolve())}
    else:
        title, artist = _names(query)
        hit = search(query)
        source = {"youtube": hit["id"]}
        same = next((s for s, info in known.items() if info.get("source") == source), None)
        if same:
            return same
        artist = artist or hit.get("channel") or ""
        print(f"{query}: found \"{hit['title']}\" (youtube.com/watch?v={hit['id']})", flush=True)
    slug = _new_slug(title, artist)
    library.write(slug, "song", {"title": title, "artist": artist, "source": source})
    return slug


def fetch(slug: str):
    """Get the song's audio into its folder."""
    info = library.read(slug, "song")
    source = info["source"]
    if "file" in source:
        path = Path(source["file"])
        save(slug, "mix", decode(path))
        library.write(slug, "song", {**info, "source": {"file": path.name}})      # where it was on this computer is nobody else's business
        return
    with tempfile.TemporaryDirectory(prefix="licdj-get-") as tmp:
        with _youtube(format="bestaudio/best", outtmpl=f"{tmp}/song.%(ext)s") as y:
            y.download([f"https://www.youtube.com/watch?v={source['youtube']}"])
        save(slug, "mix", decode(next(Path(tmp).glob("song.*"))))


def inbox() -> list[str]:
    """Audio files waiting in music/inbox."""
    return sorted(str(p) for p in INBOX.glob("*") if p.suffix.lower() in AUDIO_FILES) if INBOX.exists() else []
