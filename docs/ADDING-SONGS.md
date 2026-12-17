# Adding songs

Give it names, it does the rest. Nothing is ever tuned by hand for one song.

```bash
./dj add "Song - Artist" "Another Song - Artist"     # Windows: dj add "Song - Artist"
./dj add --file songs.txt                            # one per line, # starts a comment
./dj add                                             # finish interrupted songs + everything in music/inbox/
```

The **+ Add songs** button in the player does the same while the music plays. New songs appear by themselves.

**Your own files:** put them in `music/inbox/`, named `Song - Artist.mp3`. Any common audio or video format works. The name matters, because the lyrics are looked up with it.

## What happens to a song

Each step writes its own file into `music/<song>/` and is skipped if that file exists. Stop it whenever you like: the next `./dj add` continues where it was.

| Step | Writes | What it does |
|---|---|---|
| `fetch` | `mix.flac` | finds the studio version on YouTube (not live, cover or remix) and downloads it with yt-dlp, or reads your file |
| `stems` | `vocals` `drums` `bass` `other` `.flac` | Demucs takes the song apart |
| `analysis` | `analysis.json` | Beat This! finds the beats, and the whole song is counted at one speed (the model sometimes switches to double time, or marks a beat twice); tempo, bars, key, loudness and energy per bar |
| `lyrics` | `lyrics.json` | official lyrics from LRCLIB, every word lined up with the voice by a speech model |
| `tags` | `tags.json` | one Claude call for mood and hook words. *Optional* |
| `onsets` | `onsets.json` | the exact start of every word; whether the drums sit early or late |
| `cues` | `cues.json` | the cue sheet: 8-bar phrases, choruses and drops, loopable words |

`song.json` holds title, artist and source.

## What it needs

- **Space:** about 85 MB per song. The tools take about 2.5 GB once, installed by the first `./dj add`.
- **Memory:** 8 GB works, 16 GB is comfortable.
- **Time per song:** about 1 minute on an M4 Mac, about 2 minutes on the same Mac's processor alone. A PC without an NVIDIA card also uses only its processor, so expect a few minutes there.
- **Internet** for the download and the lyrics.
- **Claude, optional:** with the [`claude` command](https://claude.com/claude-code) installed and signed in, it reads the mood and picks the hook words. Without it both are estimated from the sound. Those estimates are rougher, above all the energy. `--no-claude` skips it.

ffmpeg, the JavaScript engine yt-dlp needs and all models come with it. Nothing has to be installed by hand, and no compiler is needed.

## When a song comes out wrong

`./dj songs` shows the state of every song and its folder name, which is what the commands below take.

| Problem | What to do |
|---|---|
| "can't be mixed: no steady beat found" | It is kept out of the player on purpose: mixing it would sound bad. Another recording of the song may work |
| Wrong recording was found | Delete its folder, and put the right file in `music/inbox/` |
| No lyrics, or the wrong ones | Save them as `music/<song>/lyrics.lrc` (lines like `[00:12.30]words`, from lrclib.net for example), then `./dj redo <song> lyrics` |
| Mood or hook words are off | Edit `tags.json`, then `./dj redo <song> cues`. Or `./dj redo <song> tags` to ask again |
| A step was interrupted | `./dj add` |
| The energy is off without Claude | Write `tags.json` yourself, see below |

`./dj redo <song> <step>` repeats that step and everything after it. `./dj redo all cues` does it for the whole library.

### tags.json by hand

```json
{"songMood": {"valence": 0.6, "arousal": 0.9, "labels": ["bhangra", "party"], "summary": "Everybody jumps."},
 "lines": [{"idx": 0, "isHook": true, "isCallout": false, "stutterWords": ["chashma"]}]}
```

- `arousal` drives the set: 0.4 a sad ballad, 0.6 a tender love song, 0.75 groovy, 0.85 a party song, 0.95 a peak-hour banger. `valence` runs from -1 (sad) to 1 (happy).
- `idx` is the line's position in `lyrics.json`, from 0. Lines you leave out just have no tags.
- `stutterWords` must be spelled like `roman` in `lyrics.json`. Pick strong, clearly sung words.
- The labels `bhangra`, `punjabi` and `dhol` make the DJ use dhol and bhangra drums.

## Moving and removing

- `./dj export` packs all finished songs into one zip, `./dj import <zip>` unpacks it on the other computer. Songs that are already there are kept.
- A song is its folder: copy it, or delete it.
- To keep the music somewhere else, such as an external disk, set the environment variable `LICDJ_MUSIC` to that folder.
