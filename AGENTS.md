# For coding agents (and people) working on LICDJ

An AI DJ that mixes local songs live. Read [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) for the design and the map of the code. To add or fix songs, use the skill in `.claude/skills/add-songs/`.

## Never touch a running player

The person may be playing a set right now, usually on port 8766. **Never send it commands, restart it, kill it, or run tests against it.** This has happened, and it is scary: songs appear in the queue and the music restarts.

- Test with `uv run pytest`. It uses made-up songs in a temporary folder.
- To try the real program: `uv run dj --port 8799 --no-open`. Stop it by its own process id, never with a pattern like `pkill -f licdj`.
- Don't write to the real `music/` folder to try something out. Copy a song and set `LICDJ_MUSIC`.

## Rules

- **Nothing hardcoded per song.** No slugs, words or timestamps in the code. Feedback about one song becomes a general rule.
- **No AI calls and no network while playing.** At most one model call per song, when it is added.
- **Deterministic.** All randomness comes from the seeded generators that are passed around.
- **The player stays light.** Only numpy, scipy, soundfile and pedalboard. Heavy libraries belong to `ingest/` and the `ingest` extra, and are imported inside functions.
- **Windows and Mac.** Use `pathlib`, `encoding="utf-8"`, no shell tools, no packages that need a compiler. CI runs both.
- **Music never goes into git.** Neither do lyrics or anything else from `music/`.
- Song titles come from the internet: in the page they go in as text, never as HTML.
- Changed the rules in `ingest/cuesheet.py`? Raise its `VERSION`, and every library renews itself on the next start.
- Plain words in everything people read. Short docstrings that say why.

## Commands

```bash
uv sync --extra ingest      # everything, for development
uv run pytest               # about a minute
uv run ruff check
```

When what the DJ does changes, update `docs/HOW-IT-WORKS.md`. Experiments and measurements go into `docs/research/01-first-experiment.md`.
