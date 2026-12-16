# Your songs live here

One folder per song, with everything the DJ needs. Copy a song's folder and you have copied the song.

| File | What it is |
|---|---|
| `song.json` | title, artist, where it came from |
| `mix.flac` | the song |
| `vocals.flac` `drums.flac` `bass.flac` `other.flac` | the song taken apart |
| `analysis.json` | beats, bars, tempo, key, loudness, energy |
| `lyrics.json` | every word and when it is sung |
| `tags.json` | mood and hook words (optional) |
| `onsets.json` | the exact start of every word, drum timing |
| `cues.json` | the DJ's cue sheet |

A song takes about 85 MB. Nothing in here goes into git, so updating the DJ never touches it.

- **Add a song:** `./dj add "Song - Artist"` (Windows: `dj add "Song - Artist"`), or the "Add songs" button in the player.
- **Add your own files:** put them in `music/inbox/`, named `Song - Artist.mp3` (any audio format), and run `./dj add`.
- **Move everything to another computer:** `./dj export`, carry the zip over, `./dj import licdj-music.zip` there.
- **Remove a song:** delete its folder.

Details: [docs/ADDING-SONGS.md](../docs/ADDING-SONGS.md)
