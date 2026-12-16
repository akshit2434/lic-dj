# How it works today

What is actually built (the other docs are the original plan and research). Everything lives in `worker/` and runs on one machine. No AI calls happen while mixing.

## Run it

```bash
cd worker
uv run python -m licdj.live                          # player on http://localhost:8766
uv run python -m licdj.add "Song - Artist" "Song 2 - Artist"   # or --file songs.txt, --no-llm
```

Restart the player after adding songs. Needs `uv`, `ffmpeg`, the Rubber Band CLI and, for tagging, the `claude` CLI. Dependencies are pinned for macOS on Apple silicon. Audio, stems and all JSON go to `data/`, which is not in git.

## Adding a song (`add.py`)

Download, stems, beats/key/energy (`analyze.py`), official lyrics aligned to the audio (`lyrics.py`), one LLM tagging call, cue sheet (`cuesheet.py`), drum-hit timing (`onsets.py`). About 2 minutes per song on an M4. Nothing is set by hand per song; songs without a steady beat or a section loud enough to land on are kept out with a reason (`problem` in the cue sheet).

## Mixing

| File | Job |
|---|---|
| `flow.py` | Shape of the set: energy target, how hard the next transition should hit, how long a song stays, which song is next |
| `dj.py` | Plans and renders transitions ("devices"), landings, exits, in-song moves, easter eggs |
| `scratch.py` | Turntable model: hand, crossfader, needle, scratch phrases |
| `engine.py` | Audio: beat grid, time-stretching, stems, drum kit, risers, melts, effects |
| `live.py`, `web/live.html` | Player: renders block by block (transition + next song's section), queue, seek, Transition now |
| `planner.py` | Shared cue and key helpers, and the older offline planner |

Block N also plans block N+1, so a song's exit is cut for the transition that follows.

Devices:
- **Long:** `medley`, `dissolve`, `loop_vocal`, `loop_tease`, `vocal_first`, `beat_bridge`, `long_tease`
- **Cuts:** `scratch_vocal`, `rewind`, `echo_cut`
- **Big moments:** `dj_solo`, `word_loop`, `word_spiral`, `beat_melt`, `dive_bomb`, `crab_drop`, `fake_drop`

## Rules learned from listening

- Riser runs straight into the drop. Build-ups only before a real chorus or drop.
- Hard cuts land 4-8 bars before the hit.
- A loop never contains a near-silent stretch.
- Never two big moments in a row, no soft/hard/soft seesaw.
- Scratches are dry. The word is heard plainly first, every stroke swoops, and music or a beat always runs underneath and after.

## Offline Windows package

`uv run python portable/build_windows.py --out <dir> --downloads <dir>` from `worker/`. The two downloads are named in the script. New modules used by the player must be added to `MODULES` there.

## Known gaps

- `--no-llm` energy estimates are unreliable.
- Some choruses land quieter than the build-up before them.
- The Windows package has only been tested under Wine, and not since `flow.py` and `scratch.py` were added.

History and measurements: [research/01-first-experiment.md](./research/01-first-experiment.md).
