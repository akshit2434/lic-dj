---
name: add-songs
description: Download, process, store and repair songs for LICDJ. Use when asked to add songs or a playlist, when a song is missing, unfinished or rejected, when its lyrics, mood or hook words are wrong, or to move the music folder to another computer.
---

# Adding songs to LICDJ

The full guide is [docs/ADDING-SONGS.md](../../../docs/ADDING-SONGS.md). Read it before repairing anything.

On Windows write `dj` instead of `./dj`.

1. `./dj songs` shows what is there, with folder names and problems.
2. `./dj add "Song - Artist" ...`, or `--file list.txt` for many. Always give the artist: it decides which recording and which lyrics are found. A new computer installs about 2.5 GB first, so run long lists in the background.
3. Read the report at the end. `ready` is good. `can't be mixed` is a verdict about the recording, not an error: say so and offer another version. `FAILED` gives the reason. Running the same command again continues where it stopped.
4. Check what was found: the output names the video it took. Wrong recording: delete that song's folder and use a file in `music/inbox/`.
5. An open player picks up new songs by itself. Don't restart it, and don't send it commands.

If the `claude` command isn't available, you can do its job: read `lyrics.json`, write `tags.json` in the format from the guide, then run `./dj redo <song> cues`.

Don't edit `analysis.json`, `onsets.json` or `cues.json`: they are generated. Don't change code to make a single song work. Never commit anything from `music/`.
