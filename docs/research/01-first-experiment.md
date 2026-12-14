# Experiment 1: 7 Hindi/Punjabi songs, analysis + hand-planned remix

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
