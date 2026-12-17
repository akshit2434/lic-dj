# How it works

Two halves that only meet in the [music folder](../music/README.md):

1. **Adding a song** (`src/licdj/ingest/`) happens once. Neural networks and one optional Claude call turn it into audio parts and JSON. See [ADDING-SONGS.md](./ADDING-SONGS.md).
2. **Playing** (everything else) reads those files, decides and mixes. It is deterministic: the same seed and the same choices give the same set. No AI call and no network while it plays.

## The set

The set is mixed one *block* at a time: a transition plus the part of the next song up to where the transition after it starts. A new block is mixed when less than 40 seconds are left, which takes a few seconds. The browser plays the blocks end to end, owns the clock and reports where it is.

Each block already plans the next one, because where a song should be left depends on how it is left. "Transition now" ends the playing block at the next good bar and mixes from there.

## Which file does what

| File (in `src/licdj/`) | Job |
|---|---|
| `cli.py`, `share.py` | the `dj` command; export and import |
| `library.py`, `paths.py`, `song.py` | the music folder; one song as the mixer sees it |
| `dj/flow.py` | shape of the set: energy, how hard the next transition should hit, how long a song stays, which song is next |
| `dj/catalog.py` | every transition the DJ knows, and when it is possible |
| `dj/plan.py` | where to land, which transition, where to leave, small moves in between |
| `dj/listen.py` | reading a song: line starts, good loops, words worth repeating |
| `dj/render.py` | from plan to sound, using `body.py` (the song itself), `blends.py` (long), `cuts.py` (short), `bigs.py` (big moments) |
| `mix.py`, `grid.py` | the mix buffer: every source beat is stretched onto a beat of the master grid |
| `audio/` | effects and stretching (`dsp`), risers and impacts (`fx`), the drum kit (`drums`), the turntable (`scratch`), repeats that melt into a note (`melt`) |
| `live/session.py`, `live/render.py` | queue, what to mix when; mixing one block |
| `live/server.py`, `live/adder.py` | web server and who is in control; adding songs from the page |
| `web/` | the page: `player.js` (audio and clock), `views.js` (drawing), `app.js` (buttons), `api.js` (server). Plain JavaScript, nothing to build |

## Transitions

- **Long:** `medley`, `dissolve`, `loop_vocal`, `loop_tease`, `vocal_first`, `beat_bridge`, `long_tease`
- **Cuts:** `scratch_vocal`, `rewind`, `echo_cut`
- **Big moments:** `dj_solo`, `word_loop`, `word_spiral`, `beat_melt`, `dive_bomb`, `crab_drop`, `fake_drop`

A new one is a method of that name in `blends.py`, `cuts.py` or `bigs.py`, its length in `SetRenderer.layout`, and its entries in `catalog.py`.

## Rules learned from listening

- A riser runs straight into the drop. Build-ups only before a real chorus or drop.
- Hard cuts land 4 to 8 bars before the hit.
- A loop never contains a near-silent stretch.
- The beat never goes away for long: no bars of silence, no half minute of wind-up, no word alone over a hum.
- Tender songs get no DJ solo and no speed-up drops.
- Never two big moments in a row, no soft/hard/soft seesaw.
- Scratches are dry. The word is heard plainly first, every stroke swoops, and music or a beat always runs underneath and after.
- Transitions are long enough to be felt, and wordplay uses a word the crowd just heard.

## Who may change a set

A running set must never be changed by anything but the person playing it:

- One window at a time is in control. Others can look, and take over only with a button.
- Commands need a header that other websites can't send, and the server only listens on this computer.
- Restarting a running set has to be confirmed, in the page and in the command itself.
- Every player keeps its audio in its own temporary folder, so two of them can't break each other.

`tests/test_server.py` and `tests/test_session.py` hold this in place.

## Known gaps

- Energy estimates without Claude are unreliable.
- Some choruses land quieter than the build-up before them.
- Very short words make weak crab drops.
