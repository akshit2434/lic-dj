# Experiment 1: 7 Hindi/Punjabi songs, analysis + hand-planned remix

> This is a logbook. File names and commands are those of the day; `worker/`, `data/` and the `remix_*` scripts no longer exist. Today's layout: [HOW-IT-WORKS](../HOW-IT-WORKS.md). The old code is in git up to commit `be27d42`.

Date: 2026-12-14. Code: `worker/licdj/` (`analyze.py`, `lyrics.py`, `engine.py`, `remix_v1..v3.py`). Viewer: `data/viewer.html`.

## Setup
- Songs: Barsaat, Desi Boyz, Chammak Challo, Laavan, Badtameez Dil, Mundian To Bach Ke, Tunak Tunak Tun. Downloaded with yt-dlp (personal mode).
- Machine: Apple M4, 16 GB. Python 3.11 venv via uv; torch MPS.

## Pipeline results

| Stage | Tool | Time / song (M4) | Result |
|---|---|---|---|
| Stems | Demucs `htdemucs`, MPS | ~50 s | Good enough for swaps/stutters. |
| Beats/downbeats | Beat This! `final0` (weights from HF mirror `safe-models/beat-this-final0`; the JKU server ran at ~40 KB/s) | ~5 s | Very stable local tempo on all 7 songs. |
| Key | Chroma (CQT on bass+other stems) + Krumhansl | ~5 s | Plausible; confidence low on Barsaat (G maj vs D maj). Not yet checked against a reference. |
| Sections | Bar-level novelty (k=8) + heuristics | ~10 s | Rough but usable; Gemini's sections disagree in places. |
| Lyrics | LRCLIB synced lyrics + `ctc-forced-aligner` (MMS-300m, uroman) on the vocals stem | ~30 s | See below. |

### Tempo/beat lessons
- **Don't compute BPM as `60/median(IBI)`.** Beat This! outputs on a 20 ms frame grid, so the median IBI quantises BPM (136.36, 142.86, 150.0). The median of local 16-beat line fits gives 135.98, 141.98, 133.95.
- **A single global line fit fails** on songs with beatless intros (Tunak's alaap, Badtameez Dil's trumpet intro).
- **Downbeats need regularising.** Mundian got 24 "two-beat bars". Forcing a strict 4-beat grid that re-syncs only on consistent disagreement keeps 89-99% agreement with the model and fixes it.
- Measured tempos: Barsaat 136, Chammak 134, Desi Boyz 142, Tunak 150 / Laavan 107, Badtameez 106, Mundian 98.
- **Gemini's BPM guesses were badly wrong** (Barsaat 96 vs 136 measured). Use Gemini for descriptions, mood, iconic moments and DJ ideas, never for measurements.

### Lyrics lessons
- LRCLIB had synced lyrics for all 7, so Whisper was not needed.
- Forced alignment on the vocals stem: Barsaat 37/37 lines trusted, Mundian 45/46, Badtameez 52/63, Chammak 41/62, Tunak 62/127, Desi Boyz 11/47, Laavan 8/39.
- Failures come from **version mismatch**: YouTube video edits differ from the LRC version (Tunak's video is about 45 s shorter). Detect it with the duration check plus the per-line drift-vs-LRC check (already flagged as `ok:false`).
- **Word starts from CTC can sit in the gap before the syllable.** Snapping to the strongest vocal-stem onset nearby (`Song.refine_onset`) fixed this.

## Remix engine lessons
- **Everything on one master beat grid.** Each placed segment is warped with Rubber Band *timemap* so each of its own detected beats lands on a grid beat. Tempo ramps come for free, and source tempo wobble is absorbed.
- **The Rubber Band R3 engine (`--fine`, CLI 4.0) shifts output ~55 ms early** in timemap and tempo modes. The R2 engine is within ~7 ms. Measured by re-tracking the render with Beat This!.
- Verification loop: re-run beat tracking on the render and compare to the intended grid. v1 with R3 had a 35 ms median error, with sections off by 60 ms. With R2: 5 ms median, 17 ms p90.
- Loudness: match each song to about -9 LUFS before mixing (the songs ranged from -7.7 to -18 LUFS).

## Gemini-as-ears critique loop
Gemini 4 (via Antigravity) listened to each render and wrote timestamped critiques (`data/remix/critique-v*.md`).

| Version | Score | Key issues found |
|---|---|---|
| v1 | 5.5 | Stutters didn't say the word (slices were 1/8 beat, about 50 ms at 150 BPM); 150 BPM echo over 98 BPM intro; Barsaat bass muddying Chammak kick; cheesy air horn; brake sounded like a skip |
| v2 | 7.5 | Fixed most. Remaining: 1/4-beat tails still buzz; Tunak to Mundian cold start; Mundian dholak vs Badtameez drums |
| v3 | not yet reviewed | Min stutter slice 1/2 beat, whole-word chops; Mundian drums under its tumbi intro; drum swap fully mutes Mundian drums and bass |

**Rules learned (now candidates for the transition planner):**
1. Stutter slices must be at least 1/2 beat and start at a detected vocal onset. Shorter slices turn into an unrecognisable buzz.
2. Never overlap two tempo-synced things at unrelated tempos. Let echo tails decay in a gap, or cut on a downbeat.
3. In a blend, only one drum kit and one bassline at a time. A low-cut isn't enough, because dholak and claps above 250 Hz still flam, so mute the outgoing `drums` and `bass` stems.
4. A "hold" must be true silence (mute the master), not just a gap in one layer.
5. A big BPM drop (150 to 98) needs energy carried across: a sub-drop, or a drum layer under a drumless intro.
6. Sad song in a party set: keep its vocal and melody, swap in a dance drum stem at a near tempo (Barsaat 136 over Chammak 134 drums). Drums carry no key, so there is no key clash.

## Founder listening review of v3 (the real judge)

| Moment | Verdict | Why |
|---|---|---|
| Barsaat opener | Good | Started from a good part with good lyrics |
| Chammak drums under Barsaat chorus | OK in principle | It can work if executed well |
| "barsaat" stutter | Questionable | The word wasn't from the part that was playing. It was pulled in from elsewhere and repeated, so it had no context. Loop what the crowd *just heard*. |
| Loop + riser build | Good | |
| 1-beat silence, then straight into the Chammak chorus | Bad | Skipped Chammak's build-up, which is the best part to enter on. Sad straight to the peak chorus didn't land. The silence felt like a glitch, not intent. Use a whoosh, scratch or reverse swell. |
| "HEY" transition into Tunak | Good idea, too short | Too little overlap and no tease. DJs take longer. |
| Tunak stutter | Cool | Could be complemented with other FX |
| Tunak to Mundian | Fine but too quick | Little overlap, not felt |
| Mundian to Badtameez | Too quick | Longer overlap, but the main switch was instant and felt like a fast crossfade |
| Badtameez to Barsaat outro | Failed badly | It killed a good song abruptly, and Barsaat popped in to finish in one verse. There was no vibe switch at all. |

**Rules from this review (these override earlier defaults):**
1. **Transitions must be long and felt.** Default overlap is 16-32 bars, with a tease (B's hook or riff peeking in, filtered) before the switch. Avoid "the main song switched instantly".
2. **Enter on B's build-up, not its drop.** A song's build/pre-chorus is the entry point; its drop is the payoff the transition earns.
3. **Wordplay uses what's playing.** Loop or stutter the line the crowd just heard (from the outgoing song's current phrase), or a lyric that semantically bridges A to B. Never drag in a random word from another part of the song.
4. **Silence must sound intentional.** A gap needs an FX gesture (whoosh, reverse cymbal, scratch, tape stop, vocal echo throw) and must land exactly on the phrase. Otherwise fill it.
5. **Vibe downshifts need time.** Going from a banger to a sad song requires a wind-down: B's intro or breakdown under A's breakdown, energy stepping down over 16-32+ bars. The sad song gets real time (more than one verse), or don't do it at the end.
6. **Don't stack many tricks early.** Build intensity across the set; save the crazy moves for peaks.
7. **Keep good songs alive long enough.** Don't kill a strong section to make a transition happen.

**Architectural lesson:** v1-v3 needed many LLM and critique round-trips. A live DJ can't. The knowledge must be **precomputed per track** (a cue sheet), and transitions **chosen deterministically** from templates using that sheet. LLM/Gemini is used only at ingest time (a one-time listening annotation per track) and optionally for set-level intent. See "DJ cue sheet" in TRANSITION-ENGINE.md (to add).

## Open issues
- Laavan and Desi Boyz lyric alignment (version mismatch). Try other LRC candidates, or Whisper fallback.
- Section labels are heuristic. Compare against Gemini sections and hand labels before trusting them.
- Gemini's scoring is a noisy judge. It is useful for catching broken moves, not a ground truth.

## Experiment 2: cue sheets + deterministic planner (Mix A) vs curated (Mix B)

**Ingest (once per track, no LLM at mix time):**
- `annotations/<slug>.json`: one LLM pass tags every lyric line with translation, valence, arousal, emotion, themes, hook, callout and stutter words. It also writes `_bridges.json`, 17 cross-song lyric bridges (same-word, answer, contrast, theme).
- `cues/<slug>.json` (`licdj/cuesheet.py`, deterministic): 8-bar phrases anchored on novelty plus lyric-line starts with pickups.
  - Each phrase has energy, drums and vocals levels, its lyric lines, a hook flag and a label (intro, build, chorus, drop, breakdown, verse, outro). Gemini's labels act as a tiebreaker.
  - **Entries:** builds, intros and breakdowns, each with the payoff bar it leads to.
  - **Exits:** post-payoff, breakdown, outro, chorus-tail or any later phrase.
  - **Loops:** each trusted line plus its stutter words.
- Song-level mood comes from the annotations, not from loudness-based energy. Barsaat is mastered as loud as the bangers, so energy cannot carry the emotional arc.

**Mix A (`licdj/planner.py --seed 7`): fully automatic.**
- Order: seeded permutation search over an arousal arc, plus tempo, key and mood-drop penalties.
- Exits: inside a 70-110 s window per song; entry = a build whose payoff lands exactly at the end of the overlap.
- Templates: `blend` (16 bars, hat tease, then bass+drum swap; melodies never overlap on key clash), `loopbuild` (loop the line just heard, 2 bars then 1 bar then a stutter, with a tempo ramp), `echocut` (big tempo gap: echo throw synced to B's tempo, whoosh, then B's build), `winddown` (A strips drums, then bass, then LPF while B's intro rises), `ending`.
- Result: Barsaat → Chammak Challo (blend) → Mundian (echocut) → Laavan (winddown) → Badtameez Dil (loopbuild) → ending, 8:16, beat error 6.8 ms median.

**Mix B (`licdj/remix_b.py`): curated with the same data**, a lyric story "Baarish to Baraat":
- Barsaat plays in full; its "barsaat" is echo-thrown, pitched +1 st into Laavan's key, over a synthesised rain texture.
- Laavan's "saath sade saawan da" lands as the contrast bridge.
- Laavan's "sohniye" loop gives way to Mundian's tumbi tease.
- Mundian's "OYE" is answered by Desi Boyz's "make some noise for the desi boyz".
- Desi Boyz's "un dos tres GO" drop-swaps into Tunak, with a chant juggle, ending on the dhol break. 8:22, beat error 7.6 ms.

**Known weaknesses:**
- Tunak's phrases all label as "chorus" (flat energy, chant everywhere), so it has few exits.
- Desi Boyz and Laavan LRC versions are translated or mismatched, so their word timings are weak.
- FX are synthesised placeholders (no sample library yet).

### Founder review of Mix A / Mix B (2026-12-14)

| Mix | Verdict |
|---|---|
| A (automatic) | Awful. Songs far too long (86-124 s each, untouched); the song pool itself was a bad sequence. |
| B T1 Barsaat->Laavan | Hard pairing; didn't feel like much. |
| B T2 Laavan->Mundian | Best transition yet (loop current line + tumbi tease + tempo ramp + slam). |
| B T3 Mundian->Desi Boyz | Okay. |
| B T4 Desi Boyz->Tunak | Did not hit. |

Tips: echo/reverb tails must fade, never cut (cause found: fixed `tail_beats` pad of 6-12 beats vs ~9+ beats of feedback decay, plus no end fade). Bring vocals in early; layer extra drums/bass on drops so they hit harder. Avoid stretches where nothing changes.

## Experiment 3: short sets with DJ moves (`worker/licdj/dj.py`)

- Library grown to 18 songs (11 added); tempo clusters: Punjabi 92-107 BPM, Bollywood party 120-150 BPM. Proper Patola (beat grid at 172) and Gur Nalon (lyrics misaligned) left out of sets.
- Sets of 3-4 songs, picked by hand for tempo/key fit; everything inside a set is automatic (seed 1).
- Each song leads for ~40-60 s from its payoff; a low-energy verse after a chorus is skipped (jump to the next chorus).
- In-song moves at phrase boundaries: drum cut, filter rise + snare roll, half-beat gap hold, hook stutter.
- Devices: loop_tease (Mix B's best transition, generalised), vocal_first (needs a strong drum bed under B's voice), echo_cut (big tempo gaps).
- Every drop: snare roll, optional half-beat gap, crash, sub, synthesised kick + clap layered for 4 bars.
- Engine: FX tails sized from feedback/reverb and always faded; set always ends on a fade.
- Automatic checks: abrupt-cut detector (caught a vocal_first over a near-silent drum stem), 4 s LUFS windows, Beat This! grid error (median 5.5-6.9 ms).
- Mixes c1-c8 in `data/remix/`, selectable in the viewer.

### Founder review of c1-c8 (2026-12-14)

"Much better, good checkpoint." Stutters liked. Problems: drum cut / vocals-to-stutter bars felt laggy (London Thumakda); only two transition types; chorus-to-chorus every time is tiring; incoming vocals start at odd points; switches (esp. vocals) too sudden; loops and drums should be more varied. Favourite: loop the music then bring the vocal in, or scratch + vocal. Wish: easter-egg teases of the next song inside the current one, and occasional long anticipation teases.

Fixes found: beat times were frame-quantised (20 ms), warping onto them made the rate wobble every beat -> `smooth_beats` (local linear fit); stem switches got short crossfades.

## Experiment 4: transition vocabulary (`dj.py` v3, mixes d1-d8)

- Devices: loop_vocal, loop_tease, vocal_first, beat_bridge, long_tease (max 1/set), scratch_vocal, rewind, echo_cut. Chosen by weights from tempo gap, key, drum strength (per-bar drum RMS), and whether B has a line head before its landing; never the same device twice in a row, repeats discouraged.
- Landings vary: chorus, drop, or the head of a sung verse after an intro/build; chorus-to-chorus discouraged after a chorus landing.
- Incoming vocals start from the head of a lyric line, preceded by a reverse-reverb swell; outgoing vocals fade over 2-3 bars.
- Easter eggs (60% of transitions): a bar of the next song's riff, its beat under the current song, or its hook word echoing, >= 12 bars before the handover.
- Loops: random recipes of 2/1-bar loops and beat rolls; long tease uses a pitch-rising roll.
- Drums: four / stomp / bhangra (synth dhol) / trap / garage grooves; fills: snare, triplet, toms, dhol.
- New moves: beat roll. Moves that remove vocals (drum cut, hook stutter) only on bars with a real instrumental bed.
- Checker caught three silences during development (scratch into a late line, drumless bridge bars, near-a-cappella stutter bar); all fixed. d1-d8: no cut flags, beat error median 4-7 ms.

## Experiment 5: live mode (`worker/licdj/live.py`, `worker/licdj/web/live.html`)

- Endless set steered from the browser: queue songs, pick a transition per song or leave it on Auto; with nothing queued the DJ picks (compatible tempo/key, energy drifting up, recent songs avoided).
- Rendered block by block: block = transition out of the playing song + the next song's section up to its exit. Next block is locked in and rendered when < 40 s of audio is left (renders take 2-5 s). Browser schedules blocks sample-accurately (Web Audio, 16-bit WAV).
- Tails spill into the next block; fixed-gain bus (no per-block normalisation); 4 ms ramps at seams (seam sample jumps measured 0).
- Queueing two ahead pre-plans the second song so easter eggs of it can be planted.
- New: `dj_solo` device (tone down, one word repeating faster with drone + heartbeat kick, B's riff rises, 1 bar of utter silence, beats only, drop) and 7 scratch styles (baby, chirp, transformer, tear, flare, scribble, release) used in scratch_vocal and a new `scratch_fill` move.
- Run: `cd worker && uv run python -m licdj.live` then open http://localhost:8766.

### Seek, Transition now, Windows build (2026-12-16)

- Set-wide scrubber (drag, wheel, arrow keys) plus ⏮ / ⏭. "Transition now" (or T, or ⚡ Now on a song) finds the first bar far enough ahead to finish rendering, shortens the playing block to that bar and renders a real transition from there. Later blocks are dropped and the user's own picks go back to the queue.
- Stretches within a block now run in parallel (`Mix.place` returns a future, `flush()` adds them): renders went from 1.5-5.6 s to 0.7-2.8 s on an M4 with the same audio. Transition now starts about 6-8 s after the press there.
- Portable Windows build: `uv run python portable/build_windows.py --out <dir> --downloads <dir>` (from `worker/`; the two downloads are named in the script). Bundles Python, packages, Rubber Band, Microsoft's C++ runtime (pedalboard needs `msvcp140.dll`) and 16 songs as FLAC.
- Tested under Wine, not on a real Windows PC. All 9 devices rendered on both: same lengths and landings, audio within one sample (0.02 ms) of the Mac.

## Experiment 6: insane drops (`MELT` in `dj.py`, `melt()` in `engine.py`)

- Founder ask: more insane transitions, like the Barsaat repeat: loop speeds up until it is a single note, pitch up/down, music silent or loud behind it, then silence / sudden drop / full bass / crab scratch.
- One engine: a word, beat or riff repeats on a curve (halving, triplets, bouncing ball, yo-yo) until the repeats fuse into a pitch, tuned to the incoming song's tonic. The note then climbs, holds or dives into the sub. It has no tempo, so it also hides any BPM jump.
- Devices: word_spiral, beat_melt, dive_bomb, crab_drop, fake_drop; each rolls its own curve, bed, climb, note/void length and drop. New in-song move `speed_up` (2 bars, max once per song) and `crab` scratch style.
- Frequency: about 1 in 5 automatic transitions, never two in a row; `speed_up` in about 1 in 4 songs.
- Build-up loudness follows the quieter of the two songs so the drop stays the loudest moment (first version was 4-8 dB too hot).

### Founder review of the live set + fixes (2026-12-16)

Heard: the gap after a riser kills it; snare risers and drops in the middle of a verse are weird; hard cuts should land in the section before the hit; long tease too subtle; loops with an obvious gap at the end; a beats-only loop that collapsed. "Some silence can be good."

- No dead air between a riser and its drop: the riser peaks on the drop and only the bass is swept out before it (`Mix.thin`). The one deliberate silence left is in `dj_solo`, before its riser, not after.
- Build-up moves (riser, roll, speed-up, bass out) only in front of a chorus/drop with energy >= 0.5 (`is_hit`, `builds_up`); elsewhere only stutter, scratch, drum cut. Big wind-ups (`BIG`) never land on a verse.
- Cuts come in 4-8 bars before the hit (`lead_in`): rewind, echo cut, scratch + vocal, and the skip-the-verse jump.
- `best_loop` scores 2-bar windows (holes, thin last beat, how well the jump back matches). Before: 15 of 58 loop points had a hole > 0.15 s (up to 4.9 s), after: 0. Cause was looping the bars after the exit, where arrangements strip down.
- `beats_only`: if a song's drummer drops out, a full 2-bar loop of the same kit carries on.
- `long_tease` rewritten: A and B's hook trade 2 bars twice with shouts, B's beat takes over, loop climbs an octave, drop.
- Beat rolls were 25 ms late and clipped short; Gallan Goodiyaan / High Rated Gabru beats shifted -17 / +20 ms to sit on their drums (`BEAT_SHIFT`).

## Experiment 7: set flow, medleys, word loops, automatic ingest (2026-12-16)

Founder ask: bring back word-looping drops for any song; longer handovers (next voice over the previous beat for a couple of verses); choose each song's segment for the transition that follows; a set-level flow (no crazy drop every time, no soft/hard/soft); loops without near-silent stretches; nothing hardcoded per song.

- `flow.py`: the set follows a wave (build, build, lift, peak, peak, release, soft, soft, rebuild). Each step sets a target energy, how hard the transition should hit (1-5) and how long the song stays. Two songs of lookahead; a big moment is never followed by another, and is due after three gentler transitions.
- The next song and its transition are planned while the current one is rendered, and `fit_exit` cuts the current song for them.
- New devices: `medley` (8-24 bars, B's voice over A's music, rhythm sections swap half way), `dissolve` (soft handover at any tempo), `word_loop` (the word just heard, looped and chopped, said once alone, drop).
- Loops: with clashing keys only the drums were looped, so 24-28% of one loop was near-silent. They now keep a melody and a pulse. Measured since: 2% on average, 9% worst (word loops 5% / 14%, the space between words).
- Automatic ingest: `uv run python -m licdj.add "Song - Artist" ...` or `--file songs.txt`. Download, stems, beats, lyrics, one LLM tagging call per song, cue sheet, drum-hit timing. About 2 min per song on an M4. Songs without a steady beat are kept out with a reason. `BEAT_SHIFT`, preferred lyrics and the exclude list are gone; all measured now.
- Checked on 80 automatic transitions: 25% big moments, never back to back, median stay 47 s, no errors. Every device and "Transition now" tested through the HTTP API.
- Known weak spots: the energy estimate without the LLM (`--no-llm`) barely matches the tagged values (correlation 0.15). Some choruses land quieter than the build-up before them (8 of the drops in 24 test sets).

## Experiment 8: real scratching (`worker/licdj/scratch.py`, 2026-12-16)

Founder review: the scratches, crab included, are awful and have unnecessary reverb. Replaces the 7+1 styles of experiments 5 and 6.

What was wrong: one technique repeated 8 times at equal length; the same 0.28 s of sound squeezed into every stroke, so shorter strokes only got squeakier; fader cuts spread over the whole stroke instead of its fast part; a clear sung vowel as the sample, which turns into a siren; delay plus a large reverb on top.

What measured DJs do (sources below):
- The record moves near normal speed (about 78% of gestures between 0.65x and 1.5x), pull-backs 11% faster, staying at the start of the sample.
- 5.7 tones a second, most intervals under a 1/16 note at 90 bpm, sound 54% of the time. No DJ in the study used echo-like effects.
- The record moves about 50 ms before the fader opens. The fader works as an on/off switch (about 1 mm of travel).
- Chirp: the fader hides the turn. Flare: clicks inside the stroke, turns heard. Crab: a burst of taps within one quick push. Tear: the pull-back is split. Techniques are blended, never repeated alone.
- Samples are breathy or noisy ("ahhh", "fresh").

What the first version did (replaced the same day, see below):
- Record position from hand strokes, a separate fader, cubic reading with alias filtering, level that follows groove speed, and the phono equaliser (that shifts with speed, which is the vinyl tone).
- 9 one-bar phrases (flares, chirps, tresillo, transform, baby, crab, crab build, scribble, drop) mixing 10 techniques; never the same phrase twice in a row.
- The sample is the hardest, noisiest syllable of the last 8 bars, evened out, with 60% of a whispered copy mixed in.
- Completely dry. A beat always runs under the a cappella line that follows (the old reverb hid a half-second hole there).

Measured: typical tone length 25-150 ms depending on the phrase (the old baby scratch: mostly 200-400 ms; KTH's recorded DJ piece: 100 ms). 52 scratches over the live API: no errors, longest quiet spot in the 2 s after one is 0.32 s. Not judged by ear yet.

Sources: [Hansen 2002, The Basics of Scratching](https://www.speech.kth.se/~hansen/files/thesis/Hansen02_JNMR.pdf), [Hansen, Fabiani & Bresin 2009](https://www.speech.kth.se/~hansen/files/thesis/HansenEtAl09_AAA.pdf), [TTM guide](https://lcme.uwl.ac.uk/media/tmpfvcmu/ttm-guide-may-2021.pdf), [KTH audio examples](https://www.speech.kth.se/~hansen/thesis/examples.php?ex=30).

### Second pass, same day

Founder: "SCRATCH (crab build) 'chhan' into the drop" was messed up and buggy; chirps felt like a bug when they started.

Cause, seen by comparing spectrograms with KTH's recording: ours were flat blocks of hiss cut by dead silence, like a buffering glitch. The averages (tone length, share of sound) matched while the thing that makes it a scratch was missing.

- Every stroke is now an arch: pitch and loudness follow the hand (sine speed curve), peaking near 1.8x.
- Strokes take about twice as long: push + pull is one beat, half beats are accents. The first version was about twice human speed.
- Every phrase lets the word play at normal speed first. 8 phrases; stab, scribble and tresillo are gone.
- Chirp hides only the turn. Crab is clicks inside a moving stroke plus a full pull-back.
- Sample: 0.75 s instead of 0.42, 30% whisper instead of 60%, less levelling. Syllables that stop early are avoided.
- The song's music stays under a scratch instead of dropping to drums only.
- Crab drop: scratches the word that was just speeding up, over a kick and a soft snare build. It had no beat under it at all.

Lesson: compare against a real recording's spectrogram, not only summary numbers. Still to be judged by ear.

## Rebuild as a program anyone can install (2026-12-16)

Same DJ, new structure: one package, one folder per song, one command, Windows and Mac. What was measured on the way:

- **Nothing about the mixing changed by moving the code.** 42 blocks (two automatic sets and every device) were rendered with the old and the new code: all 42 identical, sample for sample.
- **Time-stretching moved from the Rubber Band program to the copy inside pedalboard.** Hits land within a few milliseconds of the old renders. One surprise: the old program turned a stretch down whenever it would clip, about 3 dB on loud songs (Gallan Goodiyaan, Abhi Toh Party). So the loudness match between songs was off; now it isn't.
- **pedalboard's own pitch shift loses up to 5 dB** on short vocal slices. Stretching further and resampling back matches the old sound within 2 dB and is faster.
- **Lyric alignment without a compiler.** Our own Viterbi over the same speech model gives the same word times (median difference 0) and peaks at 2.7 GB of memory instead of 11.8 GB.
- **Beats, key, loudness and energy** come out identical for the six songs compared, the cue sheets for all 18.
- Founder report: songs were queued and the set restarted by itself around 21:40. Cause: test scripts of the coding agent, pointed at the running player. Now only the window in control can change a set, a restart has to be confirmed, and tests never touch a running player (`tests/test_server.py`).

## "It chops before the drum cut" (17 Dec 2026)

London Thumakda again, 0.3 s of complete silence in the mix. The beat model had marked a beat twice, 0.08 s apart. Warping stretched that sliver to a whole beat, and the stretcher came back short. 12 songs had such beats. Now extra beats are removed when a song is analysed, uneven beats are stretched evenly, and a short result is stretched again instead of padded with silence. 84 test blocks (104 minutes) after the fix: no silence longer than 150 ms, and those five are spaces between drum hits.

## "Riser + one low word absolutely sucks" (17 Dec 2026)

The `dj_solo` from Raataan Lambiyan to Suit Suit. Measured over six pairs, level against the drop: 28 to 41 s of wind-up, 5 to 15 s of it more than 9 dB under the drop, with a bar of silence. It took the first word of a line, pitched it up over a hum in the other song's key. All other big moments stayed within 7 to 17 s and kept their level.

Rebuilt: the strongest word just heard, as loud as the song, over A's groove (2 bars), faster while the tempo moves to B (2 bars), B's beat and riff (4 bars), drop. 15 to 22 s, at most 1 s more than 9 dB under. Not offered for tender songs (heat under 0.7) any more, and neither are the speed-up drops.
