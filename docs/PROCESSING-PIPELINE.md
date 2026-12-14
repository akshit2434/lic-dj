# Processing pipeline: what runs, how often, and why

Companion to [ARCHITECTURE.md](./ARCHITECTURE.md) §analysis. This doc covers the *reasoning*: which data each DJ decision needs, and the cheapest way to get it.

## Principle: work backwards from decisions

Compute a feature only if a planner decision uses it.

| DJ decision | Data needed | Where it comes from |
|---|---|---|
| Beatmatch, lock beats | tempo, beat times, downbeats | beat tracker |
| Start/end on a phrase | bars → 8/16/32-bar phrases, sections | downbeats + structure model |
| Avoid key clash / pitch-fix | key, Camelot, key confidence | key detector |
| Avoid two vocals at once | vocal activity over time | vocals stem energy |
| Bass swap, stem swap, acapella over beat | 4 stems | separation model |
| Energy arc, no vibe-kill | energy curve, mood/valence, danceability | features + mood model |
| "More like this", genre steering | embedding, genre tags | embedding model |
| Lyric handoff, word stutter | words with start/end times, meaning | lyrics + alignment |
| Even volume across songs | loudness (LUFS), peak | loudness meter |
| Never process a song twice | content hash, fingerprint | hashing / Chromaprint |

## How many runs?

**One ingest run per track, made of cached stages.** The pipeline is a small DAG run once when the track is added. Each stage's output is keyed by `(audioHash, stageName, stageVersion)`.

A stage re-runs only when:
1. **A model is upgraded** (bump `stageVersion`, so only that stage and its dependants re-run), or
2. **You correct something** (e.g. fix the downbeat; then phrases, sections and cue candidates re-run, while stems and lyrics do not).

Everything else is computed later at **runtime, not ingest**:
- **Pair work (A→B compatibility, cue search, transition plan)** is not precomputed for every pair (N² pairs). It runs lazily for the current song against the next few candidates, in milliseconds, from the cached JSON.
- **Prerendering** happens only for the *next* transition, and only if live time-stretch of stems would overload the CPU.

So per song: **1 heavy run (once, ever) + cheap re-runs of single stages when something changes.**

## The DAG (order matters)

```
 file ─► 0 decode + normalize (44.1k stereo) ─► hash + fingerprint (dedupe, version match)
             │
             ├─► 1 stems (Demucs/BS-RoFormer)  ◄── heaviest step, run first, reused by many stages
             │       ├─► vocal activity (from vocals stem; no extra model)
             │       └─► lyrics alignment (on the clean vocals stem)
             ├─► 2 beats/downbeats/tempo (Beat This!) ─► bars ─► phrases
             ├─► 3 key (on harmonic stems: bass+other; drums removed → cleaner chroma)
             ├─► 4 structure/sections (All-In-One; reuse our stems if it accepts them, else it runs its own Demucs, which wastes time)
             ├─► 5 loudness (LUFS), energy curve, danceability, mood
             ├─► 6 embedding (CLAP/MERT), whole-track + per-section
             └─► 7 lyric semantics (per-line keywords/themes/embeddings) ─► global word index
```

Separating stems first helps the other stages: beats are easier on drums, key on harmonic stems, and alignment on isolated vocals.

## Lyrics: why Whisper if official lyrics exist?

Official lyrics answer **what** is sung. Transitions need **exactly when each word** is sung, to within about 50 ms, in **this exact audio file**. Those are different problems:

| Source | Gives | Missing |
|---|---|---|
| Plain lyrics (Genius etc.) | the text | any timing |
| Synced lyrics (LRCLIB, LRC files) | text + **line**-level start times | word timings; may be timed for a different version (radio edit vs extended, intro length); timing quality varies by contributor |
| Whisper transcription | text + rough word times | text accuracy on singing is poor (mishears words, especially with effects, Hindi/Hinglish, rap); hallucinates in instrumental parts |

So the plan is **not "transcribe with Whisper"**. It is:

1. **Fetch official/synced lyrics** (LRCLIB by artist + title + duration; reject if duration differs by > 2 s, since that means a different version).
2. **Forced alignment**: give the *known text* plus the *vocals stem* to an aligner (wav2vec2 CTC aligner, the same alignment step WhisperX uses, or `ctc-forced-aligner`). Forced alignment doesn't guess words. It only finds *where* the known words occur, which is far more accurate than transcription. LRC line times serve as anchors and sanity checks.
3. **Whisper only as fallback**, when no lyrics are found (obscure tracks, remixes, regional songs). Transcribe the vocals stem, then align. Mark these words `source: "asr"` with lower confidence; the planner won't base a lyric-centric transition on low-confidence words.
4. **Validate**: check that aligned words fall inside detected vocal activity. If coverage is low, the track gets `lyricPlay: false` and falls back to non-lyric transitions.
5. **Manual fix** in the UI for songs you care about (nudge a word); stored as `source: "user"`.

Which models are needed per case:
- **Synced lyrics found:** aligner only, no Whisper.
- **Plain lyrics found:** aligner only.
- **Nothing found:** Whisper + aligner.

## Lyric semantics (done once per track, used across all pairs)

Timed words are not enough for wordplay; the planner also needs *meaning*:
- Per line: normalized words (lowercase, lemmatized, Hinglish transliteration normalized), keywords, an embedding, and tags such as theme (love, party, heartbreak, night, money), whether it's a hook or repeated line, and whether it's a call-out ("put your hands up").
- Updated incrementally into a **global word/theme index**: `word → [(track, time, isHook, confidence)]`.
- At runtime, finding a lyric handoff becomes a lookup: "A ends a phrase on *tonight* → which candidate B has *tonight* or a close synonym/theme on a phrase start?" No model runs at mix time.
- An LLM can do the tagging once per track. That's cheap, and there's no live latency because it runs at ingest.

## The meme library gets the same treatment

Each meme clip is ingested like a song, just shorter: trim silence, loudness-normalize, find the punch onset (the moment it must land on a beat), find any tempo if it's musical, transcribe its words, and add tags for meaning, mood and when it fits (e.g. "bruh" after a hard drop or a fail; "emotional damage" after a sad switch). Each clip's embedding goes into the same semantic index so lyrics can trigger memes.

## Cost per song (estimates, measure in Phase 1)

| Stage | Apple Silicon (MPS) rough | Notes |
|---|---|---|
| Stems (htdemucs_ft) | 30-90 s | dominant cost; `htdemucs` (non-ft) ~4x faster with slightly lower quality |
| Beats (Beat This!) | 2-5 s | |
| Structure (All-In-One) | 10-30 s | more if it re-runs Demucs internally |
| Key, loudness, energy | < 5 s | |
| Alignment | 5-15 s | |
| Whisper (fallback only) | 20-60 s | large-v3; `turbo` faster |
| Embedding + LLM tagging | 5-10 s | |

Rough total is **about 1-3 min per song**, run once. A 500-song library takes an overnight run. Storage is about 12-15 MB of Opus stems plus a few hundred KB of JSON per song (estimate).

## Explicitly not precomputed

- Every pair's compatibility (N²; cheap at runtime).
- Rendered transitions for all pairs.
- Time-stretched audio (done live, or prerendered only for the next transition).
