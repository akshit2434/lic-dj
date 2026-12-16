# Roadmap

This is the original plan. What is built today: [HOW-IT-WORKS.md](../HOW-IT-WORKS.md).

Default posture: **personal/local mode** (one user, own machine, own library; see [ARCHITECTURE](./ARCHITECTURE.md) s6 for going public). Public features (rooms with multiple listeners, hosted catalog) come last and re-open licensing.

Rule for every phase: each exit criterion is a demo or a number, not "done coding". Eval harness (TRANSITION-ENGINE section i) is built in Phase 1 and used from then on.

Sizing assumes one strong engineer; ranges are calendar weeks of focused work.

## Phase 0: Spike, one great transition (1-2 weeks)

Goal: prove that precomputed analysis + browser engine yields a transition that sounds like a DJ made it.

Scope
- Pick 2 tracks you know (same genre, 4/4, ~120-128 BPM, keys within +/-1 Camelot).
- Offline Python script: Beat This! beats/downbeats, tempo, key (Essentia or chroma/KS), `htdemucs_ft` stems, structure by hand-labelled bars if needed. Emit `TrackAnalysis` JSON (subset).
- Next.js page + engine: two decks, master beat clock, Signalsmith worklet, lookahead scheduler, executes the `bassSwapBlend` JSON from TRANSITION-ENGINE example 1.

Exit criteria
- Beat alignment error < 10 ms median measured by recording output and comparing kick onsets (script in repo).
- 3 blind-ish listeners (incl. you, a week later) cannot hear the join as a "mix", i.e. rate it >= 4/5 for 16-bar blend.
- CPU: 2 decks x 4 stems with stretch runs on your laptop at < 40% of one core budget per audio callback, zero underruns over 10 minutes.

Risks and de-risking experiments
| Risk | Experiment |
|---|---|
| Downbeat wrong -> phrase misaligned | Run on 20 tracks of your own, listen to click-track overlay; record downbeat accuracy |
| Signalsmith artifacts on bass/drums at 2-4% | A/B vs Rubber Band offline render of same stretch; pick by ear; fallback is prerender via Rubber Band WASM |
| 8 stretch worklets CPU | Count instances needed; try stretching only audible stems; measure |
| Mix->stems switch audible | Test crossfade 1 beat before transition; measure residual |

## Phase 1: Analysis pipeline + eval harness (3-4 weeks)

- Local worker (CLI + watch folder) producing full `TrackAnalysis` v1 + Opus stems into the local library; resumable, cached by `(hash, stageVersion)`.
- Stages: beats/downbeats (Beat This! + madmom cross-check), structure (All-In-One + drop/break rules), key (Essentia + own chroma), vocal activity, loudness, energy curve, CLAP embedding, lyrics (LRCLIB + WhisperX).
- Library UI: import, analysis status, waveform with beats/sections/keys, **manual correction** of grid/downbeat/key (writes `gridOffsetEditedByUser`).
- Eval harness: golden set of 50 pairs, offline renderer, objective metrics from TRANSITION-ENGINE (i).

Exit criteria
- 200-track personal library analysed unattended; median wall time per 4-min song measured and recorded (target < 60 s on your GPU, otherwise note the bottleneck).
- Downbeat accuracy >= 90% on your hand-checked 50-track sample; tempo within 1% on >= 95%; key agreement with a reference (Mixed In Key/rekordbox if you have it) >= 70% exact, >= 90% within Camelot +/-1.
- Section boundary hit within 1 bar on >= 70% of 30 hand-labelled tracks.
- Stem sum vs mix residual < -25 dB on >= 95% tracks.

Risks: non-EDM downbeats (Bollywood, hip-hop, live) -> experiment: per-genre accuracy table and decide which genres get `blend` vs only `cut/echoOut`. Lyrics alignment on singing: measure error in ms against 20 hand-timed lines. Licence of downloaded sources: store bitrate; test whether 128 kbps sources break stems.

## Phase 2: Transition library (4-5 weeks)

- Planner: pair scoring, cue search, technique templates, validator (TRANSITION-ENGINE a-d) as a pure TS library with unit tests and the golden-set renderer.
- Techniques in this order: `bassSwapBlend`, `echoOut`, `cut`, `filterSweep`, `dropSwap`, `tempoRamp`, `loopRoll`, `stemSwap`.
- Engine: FX bus (echo, reverb), brake/spinback, per-stem control, prerender fallback, underrun telemetry.
- "Why" panel: shows chosen technique and numbers from the script's `explain`.

Exit criteria
- On the golden set: >= 90% of generated plans pass the objective metrics (alignment, bass, vocal, loudness, silence).
- Listening test #1 (20 listeners, or 6 if friends only): LICDJ plan preferred over 8 s crossfade on >= 75% of pairs; on the EDM/house subset not distinguishable from a human-made reference (if you can make 10).
- Planner returns a valid fallback for 100% of random pairs from your library (never throws).

Risks: genre generalisation, stemSwap artifacts. Experiment: for each technique run a per-genre confusion table "plan passes metrics but listener hates it" and ban technique/genre combos.

## Phase 3: Set brain + queue UX (4 weeks)

- Queue UI: add, reorder, vote (single user = "pins" and likes), steering chips ("sadder", "harder", "more X").
- Set brain: energy arc model, beam search, request handling with pending/bridge, vibe-kill guardrails, LLM chooser/narrator with schema + timeout + cache.
- 60-minute autonomous session from a 100-track pool.

Exit criteria
- Autoplay a 60-min set: 0 guardrail violations (hard constraints), 0 audible train-wrecks (self-report), energy curve tracks target (mean abs error < 1.5) in logs.
- Request "go harder" produces +1..+2 energy within 2 tracks without a vibe kill rating >= 4/5 from you.
- Bridge-track path found for 90% of requested genre jumps in the library.

Risks: LLM latency/cost -> experiment with deterministic-only vs LLM-chosen blind preference; if no difference, ship deterministic.

## Phase 4: Lyric play and meme drops (3-4 weeks)

- Lyric index, matching, `lyricHandoff`, echo-throw, `wordStutter`.
- Meme library (100-200 clips, tags, hitMs, licences), triggers, budget, ducking, host toggle.
- Eval: 20 lyric-handoff candidates, human review of timing; meme hit-rate and annoyance rating.

Exit criteria
- >= 70% of auto-proposed lyric handoffs judged "nice" (>= 4/5) by you and 2 friends, with 0 audible clipped words in accepted ones; the rest are rejected by the validator rather than played.
- Meme drops: >= 60% "funny/appropriate", < 10% "annoying" over a 2-hour test; caps hold.

Risks: word timing on singing (+/-100-200 ms expected). De-risk: onset snapping + echo-throw fallback; measure refined error on 50 words.

Founder note (2026-12-16): meme audios and crazy hooks ("huss, huss, huss") should be rare surprises, about once in 10 to 40 songs. Not started.

## Phase 5: Polish, packaging, learning (3-4 weeks)

- Tauri wrapper or stable local install; library management; backup of analysis.
- Feedback logging (skip < 20 s, likes, overrides) and an offline learned re-ranker over plan features (DJ-MC-style), reweighting only valid candidates.
- Exit: re-ranker improves held-out preference accuracy over default weights by >= 5 points with >= 500 logged decisions; no regression on objective metrics.

## Phase 6 (optional, only if going public): Rooms, catalog, licensing (open-ended)

Triggered by a go decision in OPEN-QUESTIONS #1/#2. Contains: room service + clock sync (client-side rendering from server-owned plan), voting/fairness, mobile controller, hosted workers, swap to licence-safe tool registry, licensed catalog integration, legal review, attribution UI.

Exit criteria: 5-person room stays within 30 ms of each other over 30 min (measured via audible click test with recordings); weight-licence audit sheet complete; signed catalog agreement or CC-only catalog.

Risks: licensing dominates; iOS Safari audio-session bugs (mobile = controller only); drift across Bluetooth devices. Experiment before building: rooms prototype with 3 laptops + a click track.

## Cross-cutting riskiest unknowns (ranked)

1. Downbeat/phrase accuracy outside EDM (Phase 1).
2. Stem artifacts and mix<->stems switching (Phases 0, 2).
3. Browser CPU/memory budget (Phase 0).
4. Quality of time-stretch at 3-6% on full mixes (Phase 0).
5. Lyric word timing (Phase 4).
6. Licensing, only if going public (Phase 6).
