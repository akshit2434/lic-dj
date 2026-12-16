# Transition Engine and Set Brain

The core of LICDJ. Input: `TrackAnalysis` objects ([ARCHITECTURE s2.4](./ARCHITECTURE.md)). Output: a `TransitionScript` executed by the browser engine.

**All numeric defaults below are priors** distilled from DJ pedagogy (mostly marked unverified in [raw/03](../research/raw/03-transition-craft-and-theory.md)) and my judgement. They live in one `config/dj-defaults.ts`, are overridable per genre, and are to be calibrated against the eval set in section (i). Do not treat them as facts.

Pipeline per transition:

```
queue/request state ──► (g) set brain picks candidate next tracks (top-K)
                              │
        for each candidate B: (a) pair score + gates ──► allowed technique set
                              │
                (b) cue search: (outBar in A, inBar in B, technique, length) top-N windows
                              │
                (c)+(d) instantiate template ──► TransitionScript
                              │
                  validator (rules + offline render checks, (i))
                              │
        (h) LLM/learned ranker picks among valid plans, writes "why"
                              ▼
                     script → engine
```

Shared notation: `bar` indexes into `bars[]` of a track; 4 beats/bar unless `meter` says otherwise (non-4/4 tracks are restricted to cut/echo techniques in V1). `L` is blend length in bars.

---

## (a) Compatibility scoring between tracks

### Tempo

Resolve octave ambiguity: `bpmB' = argmin over {bpmB, 2*bpmB, bpmB/2} of |ln(bpmB'/bpmA)|`; set `halfTime = true` if not `bpmB`. `delta% = 100*|bpmB'/bpmA - 1|`.

Piecewise-linear score (priors from raw/03 s2: <=2% seamless, 2-6% fine with ramp, 6-8% short blend only, >8% don't beatmatch):

| delta% | 0-1.5 | 4 | 8 | 12 | >12 |
|---|---|---|---|---|---|
| s_tempo | 1.0 | 0.7 | 0.3 | 0.0 | 0 (gate) |

Meeting tempo: pick master `m` in `[min,max]` of the two so that each deck's stretch ratio is <= 6% (`|m/bpm - 1| <= 0.06`); prefer `m` closer to the deck that stays longer. Stretch quality degrades beyond ~6% (raw/03 s2, Signalsmith best at 0.75x-1.5x but DJ material is less forgiving).

### Key (Camelot)

Camelot `(n, L)`, `n in 1..12`, `L in {A (minor), B (major)}`. Shifting pitch by `k` semitones moves `n` by `7k mod 12`. Base table `T(dn, sameLetter)` where `dn = circular |nA - nB|`:

| relation | T |
|---|---|
| same key | 1.00 |
| +/-1 same letter | 0.92 |
| same number, other letter (relative) | 0.88 |
| +/-2 same letter ("energy boost" +2) | 0.60 |
| +/-1 other letter (diagonal) | 0.45 |
| everything else | 0.10 (dissonant: tritone, semitone-adjacent) |

Pitch-shift repair: `s_key = max_{k in -2..+2, applied to B or A} ( T(shifted) - 0.07*|k| )`, allowed only if `|k| <= 2` and the shifted track's stretch+pitch combined quality flag is ok (raw/03: keep shifts <= 2 semitones). Confidence blend: `c = min(confA, confB)`; `s_key_final = c*s_key + (1-c)*0.6` (when unsure, don't reward or punish strongly; see "key-agnostic" techniques below).

Per-section keys (`keyBySection`) are used in window scoring: the key that matters is that of the sections actually overlapping.

### Energy

`eA = mean energy over A's last 8 bars of the candidate exit region (or whole-track mean pre-cue)`, `eB = mean over B's first 16 bars of entry region`. Set brain supplies `deltaTarget` (default 0; +1..+2 when building; -1..-2 when breathing). `s_energy = exp(-((eB - eA - deltaTarget)/2.5)^2)`.

### Mood

`(valence, arousal)` in [-1,1]. `s_mood = 1 - min(1, dist(A,B)/1.2)`. Rule: major<->minor relative switch (8A->8B) is a valence shift, not penalised by key but picked up here.

### Genre / embedding similarity

`s_emb = clamp((cos(embA, embB) - 0.2) / 0.6, 0, 1)` using CLAP embeddings (centre/standardise embeddings over the catalog first, otherwise cosines cluster high). Genre tags give a secondary exact-match bonus of up to +0.1 on `s_emb` (capped at 1).

### Vocal clash prior

`s_vocal = 1 - pA*pB` where `pA`/`pB` are mean `vocalActivity` over A's last 16 bars and B's first 16 bars. Window-level overlap (exact) is computed in (b). Stem swap can neutralise clash (b/c), so `s_vocal` only gates which techniques are *cheap*.

### Structure readiness

`s_struct = max(outroUsable(A), introUsable(B))` where usable = a >= 8-bar section with low vocal activity and drums present (or A has a breakdown/outro near the end; B has an intro/pickup). Gate-ish: if both are false only cut/echo-out techniques survive.

### Combined

```
pair = 0.22*s_tempo + 0.20*s_key + 0.14*s_energy + 0.10*s_mood
     + 0.14*s_emb  + 0.10*s_vocal + 0.10*s_struct
```

Hard gates (pair = rejected unless the technique list is restricted):

| Condition | Effect |
|---|---|
| `delta% > 12` (after octave resolution) | only `cut`, `echoOut`, `dropSwap` allowed |
| `s_key < 0.3` after repair | only drums-only/stem-filtered blends, `cut`, `echoOut` |
| `tempo.stable == false` for either | no blends longer than 8 bars; no loops |
| `qa.needsReview` | not auto-schedulable (still playable via cut) |
| rights `allowsDerivatives == false` | no stems/stretch >1%, effectively crossfade only |
| `meter != 4` | `cut`, `echoOut`, simple 8-bar fade only |

Allowed-technique set is derived from the gates plus the table in (c).

---

## (b) Cue-point search

Goal: choose `(outBar in A, inBar in B, technique, L)` maximising a window score. Cheap: prune then brute force (~600 evaluations x O(L) per candidate pair, a few ms).

### Candidate generation

**Out-points in A**: bars `b` such that
- `b` is a phrase start (from `phrases[]`; 8/16/32-bar grid) and not in the first `max(40% of duration, 90 s)` (don't skip most of the song; configurable "play fraction"), and
- `bars_remaining >= L_min`.

Also include `endBar` of the last chorus/drop (early exit) if `playFraction >= 0.6`.

**In-points in B**: `c = firstDownbeatBar` (normal intro), the start of the first section after the intro (skips a vocal-less intro, for cuts), starts of chorus/drop sections (for cut/drop-swap), and pickup-adjusted bars (if vocal starts within the 2 beats before a downbeat, in-point = that downbeat; the engine cues slightly earlier).

### Out-point score

```
out(b) = 0.30*structFit + 0.25*vocalGap + 0.20*energyFit + 0.15*phraseStrength + 0.10*remaining
structFit      : 1.0 if b begins outro/breakdown or ends a chorus; 0.8 if b begins any section;
                 0.5 if only 16-aligned; 0.2 if only 8-aligned
vocalGap       : 1 - mean(vocalActivity over [b, b+L))   (A's vocal over the blend zone is what collides)
                 (and -0.5 if a sung line is cut mid-phrase at b, i.e. lines[].endSec crosses bar b)
energyFit      : 1 - |energy(b) - targetExitEnergy|/5
phraseStrength : boundary conf of the phrase (section boundary conf)
remaining      : 1 if bars_remaining >= L+8 else scaled down (need runway for the outgoing tail)
```

### In-point score

```
in(c) = 0.30*structFit + 0.25*vocalGap' + 0.20*energyFit' + 0.15*phraseStrength + 0.10*landing
vocalGap'  : 1 - mean(vocalActivity over [c, c+L))
energyFit' : 1 - |energy(c+L) - energy(b)+deltaTarget|/5     (B ends the overlap near the energy we want)
landing    : 1 if a section boundary (esp. chorus/drop) of B occurs exactly at c+L (B "arrives" when A is gone);
             0.6 if phrase boundary; else 0.1
```

### Joint window score

For a candidate `(b, c, T, L)`:

```
window = 0.25*mean(out,in) 
       + 0.20*(1 - vocalOverlap)         // sum_t vA[t]*vB[t] over overlap beats, after technique stem plan
       + 0.15*(1 - bassOverlapPenalty)   // 0 if technique has an explicit swap, else fraction of beats both bass stems > -20 dB
       + 0.15*keyWindow                  // key table on keyBySection overlapped, shift repaired
       + 0.10*(1 - tempoRampCost)        // rampPercentPerBar / 0.4
       + 0.10*landing
       + 0.05*loudnessEvenness           // predicted short-term LUFS dip/bump < 2 LU
```

and the final plan score is `0.35*pair + 0.65*window` (tune). Phrase-alignment is a hard constraint: `b` and `c` must both be phrase starts on 8-bar grids (or 4 for short techniques); L is a multiple of 4 bars except cuts/echo.

### Pseudocode

```ts
function planTransition(A, B, ctx): Plan[] {
  const techs = allowedTechniques(A, B, pairGates(A, B));
  const outs = topK(outCandidates(A), 6), ins = topK(inCandidates(B), 6);
  const plans = [];
  for (const T of techs)
    for (const L of T.lengthsBars)               // e.g. [8,16,32]
      for (const b of outs) for (const c of ins) {
        if (!T.precondition(A, B, b, c, L)) continue;
        const s = windowScore(A, B, b, c, T, L);
        plans.push({ T, L, b, c, score: 0.35*pair + 0.65*s });
      }
  return topK(plans, 5).map(instantiateScript).filter(validate);
}
```

Shorter-set scaling: peak-phase sets bias `L` lower (8-16), warm-up bias 32-64 (raw/03 s5 priors). Genre defaults table (e.g. house: 32-bar blends; pop/hip-hop: 8-bar or cuts with hook entering) is a config object keyed by `genreGuess`.

---

## (c) Transition technique catalog

Every technique is a parameterised template: `T = {id, preconditions, lengthsBars, requires: {stems?, vocalsFree?}, build(params) -> TransitionScript}`.

Legend: **stems?** = better with stems, works on mix via EQ.

| id | Preconditions (all must hold) | Bars | Needs stems | Idea |
|---|---|---|---|---|
| `bassSwapBlend` | tempo delta <= 6%, key score >= 0.6, vocalOverlap < 0.25, both have drums | 16 (8-32) | no | B in with lows cut; swap lows on the phrase mid-point; A fades |
| `filterSweep` | as above, A mids busy | 8-16 | no | A high-pass sweeps up; B enters; swap at sweep end |
| `echoOut` | any tempo/key; A ends on vocal/hook or big change | 2-4 | no | Tempo-synced echo on A, A fader down, B enters on its phrase 1 |
| `cut` | any; use for tempo >8%, key clash, or drop landing | 0-1 | no | Hard stop A on beat, B starts on its downbeat (5-10 ms declick) |
| `loopRoll` | A has clean 2-4 bar loopable region (drums/vocal gap) and `tempo.stable` | 2-8 | prefers | Roll 1/2 -> 1/4 -> 1/8 loop into the drop of B (build) |
| `stemSwap` (acapella over instr) | key score >= 0.6 (after shift) on the swapped stems; vocals stem clean (stem residual ok); tempo <= 6% | 8-32 | **yes** | B vocals over A instrumental (or reverse) then swap beds |
| `dropSwap` | both have a drop/chorus entry; any key if cut hard; tempo <= 8% | 1-8 | no | A's build runs to bar b; at b, A cut, B's drop lands on beat 1 |
| `tempoRamp` | 6% < delta <= 12% and A has >= 16 bars of solid remaining | 16 + blend | no | Ramp master tempo toward target at <= 0.4%/bar before a short blend/cut |
| `lyricHandoff` | matched word/phrase pair (section e), word confidence >= 0.7, A vocal ends at b | 1-2 beats of handoff + short blend | **yes** (vocals) | A's last word hands to B's first matching word |
| `wordStutter` / `wordEcho` | vocal word >= 150 ms, conf >= 0.7, drums present | 1-2 bars | **yes** | Slice-repeat or echo-throw a word into the downbeat |
| `memeDrop` | meme match + budget (section f); not during vocal hook; placed on phrase beat | 1-2 beats | no | One-shot with ducked music |
| `tempoMatchedLoopExtend` | B's intro too short or A's outro too short | +4-8 | prefers | Loop A's last clean bars to buy blend length |
| `spinback`/`brake` | exit to cut; hip-hop/pop | 1-2 | no | Rate -> 0 in 1 beat then B on the one |

Technique priors by phase: warm-up -> `bassSwapBlend`/`filterSweep` 32 bars; peak -> `dropSwap`/`cut`/`echoOut` 8-16 bars; breather -> `echoOut`/long fade (raw/03 s5).

Rules enforced by all templates (validator checks these):
- **One bass at a time**: never two bass sources above -12 dB for more than 1 beat except inside the swap (raw/03 s4 bass rule, parameterised).
- **Vocal exclusion**: vocalOverlap beats where both vocal activities > 0.5 must be < 2 beats unless the technique is explicitly a mashup (`stemSwap`).
- **Phrase landing**: any large state change (bass swap, drop, vocal enter) lands on a bar that is a multiple of 4 from the script's origin.
- **Loudness**: overlapped sum gain trim keeps short-term LUFS within +/-2 LU of target.

Example scripts follow the DSL in section (d).

---

## (d) Transition script DSL

Time unit: **beats on the master clock**, relative to `t0` (origin). Origin = the instant where A's out-bar `b` and B's in-bar `c` are aligned downbeats. Negative `at` allowed (pre-roll). Bars are 4 beats (script field `meter`). The engine converts beats -> `ctx.currentTime` via the tempo map, so tempo ramps stay consistent for every action.

```ts
type Beats = number;
type Curve = "lin" | "exp" | "equalPower" | "smooth" | "step";
type Stem = "vocals" | "drums" | "bass" | "other" | "mix" | "*";
// target path: "<deck>.<stem>.<param>"  deck: A|B|master|fx
// params: gain (0..1 linear), pitch (semitones), eq.low|eq.mid|eq.high (dB, -48 = kill),
//         filter.hp|filter.lp (Hz, log-interpolated), pan (-1..1)

interface TransitionScript {
  v: 1; id: string; technique: string; meter: 4;
  lengthBeats: Beats;                       // when the engine may release deck A
  anchor: { A: { trackId: string; bar: number }; B: { trackId: string; bar: number } };
  tempo: { at: Beats; bpm: number; to?: number; dur?: Beats; curve?: Curve }[];   // master tempo map
  deckRate: { A?: "follow" | "native"; B?: "follow" | "native" };                  // follow=stretch to master
  init: Action[];                           // applied at t0 - preroll, before audio starts
  actions: Action[];                        // sorted by `at`
  safety: { maxOverlapBassDb: number; fallback: "echoOut" | "cut" };
  explain: string;                          // human text, shown in UI
}

type Action =
  | { at: Beats; op: "set";  target: string; value: number }
  | { at: Beats; op: "ramp"; target: string; to: number; from?: number; dur: Beats; curve?: Curve }
  | { at: Beats; op: "play"; deck: "A" | "B"; srcBar?: number; srcSec?: number }       // starts on master beat
  | { at: Beats; op: "stop"; deck: "A" | "B"; fadeMs?: number }                       // default declick 8 ms
  | { at: Beats; op: "loop"; deck: "A" | "B"; stem?: Stem; lenBeats: Beats; repeat: number | "until-release" }
  | { at: Beats; op: "release"; deck: "A" | "B" }
  | { at: Beats; op: "slice"; deck: "A" | "B"; stem: Stem; srcStartSec: number; srcEndSec: number;
      div: "1/4" | "1/8" | "1/16"; repeat: number; fadeMs?: number; gateCurve?: Curve }  // stutter
  | { at: Beats; op: "fx"; target: string; type: "echo" | "reverb" | "flanger" | "bitcrush" | "gate";
      params: Record<string, number | string>; wet?: { to: number; dur: Beats } ; off?: Beats }
  | { at: Beats; op: "brake"; deck: "A" | "B"; dur: Beats }
  | { at: Beats; op: "sample"; id: string; gainDb: number; duck?: { db: number; attackMs: number; holdBeats: Beats; releaseMs: number } };
```

Validator rules on any script: actions sorted; every `play` has anchor alignment to a downbeat of the source (or explicit pickup); no param outside range; `stop` of A exists before `lengthBeats`; the simulated gain graph never exceeds +0 dBFS sum (offline estimate), and the bass rule holds.

### Example 1: `bassSwapBlend`, 16 bars (64 beats), A 124 BPM, B 126 BPM

```json
{
  "v": 1, "id": "tx_bass16", "technique": "bassSwapBlend", "meter": 4, "lengthBeats": 64,
  "anchor": { "A": { "trackId": "A", "bar": 96 }, "B": { "trackId": "B", "bar": 0 } },
  "tempo": [ { "at": 0, "bpm": 124 }, { "at": 16, "bpm": 126, "to": 126, "dur": 48, "curve": "smooth" } ],
  "deckRate": { "A": "follow", "B": "follow" },
  "init": [
    { "at": 0, "op": "set", "target": "B.*.gain", "value": 0 },
    { "at": 0, "op": "set", "target": "B.*.eq.low", "value": -48 }
  ],
  "actions": [
    { "at": 0,  "op": "play", "deck": "B", "srcBar": 0 },
    { "at": 0,  "op": "ramp", "target": "B.*.gain", "to": 0.9, "dur": 32, "curve": "equalPower" },
    { "at": 32, "op": "ramp", "target": "A.*.eq.low", "to": -48, "dur": 1, "curve": "step" },
    { "at": 32, "op": "ramp", "target": "B.*.eq.low", "to": 0, "dur": 1, "curve": "step" },
    { "at": 40, "op": "ramp", "target": "A.*.filter.hp", "to": 400, "dur": 24, "curve": "exp" },
    { "at": 48, "op": "ramp", "target": "A.*.gain", "to": 0, "dur": 16, "curve": "equalPower" },
    { "at": 64, "op": "stop", "deck": "A" }
  ],
  "safety": { "maxOverlapBassDb": -12, "fallback": "echoOut" },
  "explain": "8A -> 9A (+1), +1.6% tempo, 16-bar blend; B bass enters at bar 8 as A's bass leaves."
}
```
With stems the same template targets `A.bass.gain`/`B.bass.gain` instead of low-EQ (cleaner, no EQ colouration).

### Example 2: `echoOut` into B's phrase start (B enters on bar 4)

```json
{
  "v": 1, "id": "tx_echo", "technique": "echoOut", "meter": 4, "lengthBeats": 16,
  "anchor": { "A": { "trackId": "A", "bar": 120 }, "B": { "trackId": "B", "bar": 0 } },
  "tempo": [ { "at": 0, "bpm": 100 }, { "at": 16, "bpm": 100, "to": 128, "dur": 0, "curve": "step" } ],
  "deckRate": { "A": "follow", "B": "native" },
  "init": [ { "at": 0, "op": "set", "target": "B.*.gain", "value": 1 } ],
  "actions": [
    { "at": -2, "op": "fx", "target": "A.*", "type": "echo", "params": { "time": "3/8", "feedback": 0.55, "hpHz": 300 }, "wet": { "to": 0.6, "dur": 2 } },
    { "at": 0,  "op": "ramp", "target": "A.*.gain", "to": 0, "dur": 2, "curve": "exp" },
    { "at": 12, "op": "stop", "deck": "A" },
    { "at": 16, "op": "play", "deck": "B", "srcBar": 0 }
  ],
  "safety": { "maxOverlapBassDb": -12, "fallback": "cut" },
  "explain": "Different tempos (100 -> 128): echo A out over 3 beats of tail, restart on B's phrase."
}
```
(Tempo jump at beat 16 is a re-anchor, valid only because A is silent by then.)

### Example 3: `cut` / `dropSwap` (A's build ends on its bar 128; B's drop lands on the one)

```json
{ "v":1,"id":"tx_drop","technique":"dropSwap","meter":4,"lengthBeats":8,
  "anchor":{"A":{"trackId":"A","bar":128},"B":{"trackId":"B","bar":32}},
  "tempo":[{"at":0,"bpm":128}], "deckRate":{"A":"follow","B":"follow"}, "init":[],
  "actions":[
    {"at":-8,"op":"ramp","target":"A.*.filter.hp","to":900,"dur":8,"curve":"exp"},
    {"at":0,"op":"stop","deck":"A","fadeMs":5},
    {"at":0,"op":"play","deck":"B","srcBar":32},
    {"at":0,"op":"sample","id":"impact_short","gainDb":-6}
  ],
  "safety":{"maxOverlapBassDb":-12,"fallback":"cut"},
  "explain":"Cut on the phrase: A's build rises into B's drop (bar 32)."}
```

### Example 4: `stemSwap` (B vocals over A instrumental, then bed swap), 16 bars, B pitch-shifted +1 semitone

```json
{ "v":1,"id":"tx_stem","technique":"stemSwap","meter":4,"lengthBeats":64,
  "anchor":{"A":{"trackId":"A","bar":64},"B":{"trackId":"B","bar":16}},
  "tempo":[{"at":0,"bpm":100}], "deckRate":{"A":"follow","B":"follow"},
  "init":[
    {"at":0,"op":"set","target":"B.*.gain","value":0},
    {"at":0,"op":"set","target":"B.*.pitch","value":1}
  ],
  "actions":[
    {"at":0,"op":"play","deck":"B","srcBar":16},
    {"at":0,"op":"ramp","target":"A.vocals.gain","to":0,"dur":4,"curve":"equalPower"},
    {"at":0,"op":"ramp","target":"B.vocals.gain","to":1,"dur":4,"curve":"equalPower"},
    {"at":32,"op":"ramp","target":"A.bass.gain","to":0,"dur":1,"curve":"step"},
    {"at":32,"op":"ramp","target":"B.bass.gain","to":1,"dur":1,"curve":"step"},
    {"at":32,"op":"ramp","target":"B.drums.gain","to":1,"dur":8,"curve":"equalPower"},
    {"at":32,"op":"ramp","target":"A.drums.gain","to":0,"dur":8,"curve":"equalPower"},
    {"at":40,"op":"ramp","target":"B.other.gain","to":1,"dur":8,"curve":"equalPower"},
    {"at":40,"op":"ramp","target":"A.other.gain","to":0,"dur":16,"curve":"smooth"},
    {"at":64,"op":"stop","deck":"A"}
  ],
  "safety":{"maxOverlapBassDb":-12,"fallback":"echoOut"},
  "explain":"B's vocal over A's instrumental for 8 bars, then B's bed takes over; B +1 semitone to fit key."}
```

### Example 5: `loopRoll` into a drop (A's last 2 beats rolled, B's drop on the one)

```json
{ "v":1,"id":"tx_roll","technique":"loopRoll","meter":4,"lengthBeats":8,
  "anchor":{"A":{"trackId":"A","bar":112},"B":{"trackId":"B","bar":24}},
  "tempo":[{"at":0,"bpm":126}],"deckRate":{"A":"follow","B":"follow"},"init":[],
  "actions":[
    {"at":-4,"op":"loop","deck":"A","lenBeats":2,"repeat":2},
    {"at":0,"op":"loop","deck":"A","lenBeats":1,"repeat":2},
    {"at":2,"op":"loop","deck":"A","lenBeats":0.5,"repeat":4},
    {"at":0,"op":"ramp","target":"A.*.filter.hp","to":1200,"dur":4,"curve":"exp"},
    {"at":4,"op":"stop","deck":"A","fadeMs":3},
    {"at":4,"op":"play","deck":"B","srcBar":24}
  ],
  "safety":{"maxOverlapBassDb":-12,"fallback":"cut"},"explain":"Roll the last bar 1/2 -> 1/4 -> 1/8 into B's drop."}
```

### Example 6: `tempoRamp` (only the tempo block shown; combine with a short `bassSwapBlend` or `cut`)

```json
"tempo": [ { "at": -64, "bpm": 100 }, { "at": -64, "bpm": 100, "to": 108, "dur": 64, "curve": "lin" } ]
```
8 BPM over 16 bars = 0.5 BPM/bar ~ 0.5%/bar; cap at 0.4%/bar: for larger gaps, ramp both decks toward the meeting tempo, or switch technique. Ramp only while A is the only audible deck, so the ramp is unnoticed except as pitch if key-lock is off (use key-lock; stretch ratio <= 6%).

Lyric handoff, word stutter, meme drop scripts are in sections (e) and (f).

---

## (e) Lyric play

### Data needed (from analysis)

`lyrics.words[]` with `startSec/endSec/conf`, line grouping, `onsetRefinedSec` (snap each word start to the nearest vocal-stem onset within +/-150 ms using spectral flux on the vocals stem; raw/02 s5 expects +/-100-200 ms error from alignment), `isHook` (word repeated >= 3 times in chorus), `lineEmbeddings`.

Index: inverted index `lemma -> [(trackId, wordIdx, conf)]` in Postgres; sentence embeddings (small multilingual encoder, e.g. an Apache-2.0 MiniLM/E5-small class model; verify licence at integration time) in pgvector.

### Matching

Candidate pairs `(A.line_end, B.line_start)` where A's vocal line ends at/near out-point `b` and B's line begins at/near in-point `c`:

```
lyricScore = 0.40*exactWord(lastWordA, firstWordB)          // same lemma: "fire"/"fire", name, "tonight"
           + 0.20*rhyme(lastWordA, firstWordB)              // phoneme-tail match (CMUdict/g2p)
           + 0.30*cos(lineEmbA, lineEmbB)                   // thematic similarity
           + 0.10*isHook(either)
conf gate: min(word.conf) >= 0.7 and lyrics.coverage >= 0.7 for both
```

Search is bounded: only lines whose end is within +/-1 phrase of existing out-candidates and lines starting within +/-1 phrase of in-candidates (a few dozen pairs). For *queue* decisions, a lyric match is a **bonus term** in the set brain (+0.05..0.10 on pair score), never a reason to pick a bad track.

Theme-matching across the library (for "same word/theme" suggestions) uses the inverted index + embedding kNN, restricted to tracks passing tempo/key gates.

### Handoff mechanics (`lyricHandoff`)

1. Align by **bar position**: A's last word onset at bar position `pA` (e.g. beat 3.5 of the bar), B's first matching word at `pB`. Valid if `|pA - pB| <= 0.5 beat` after snapping both to nearest 1/8 beat, so both vocals sit on the grid and B's beat grid still matches the master clock. Otherwise reject (never shift B off-grid to force a word).
2. Duck/stop A's instrumental on the word's last syllable; echo A's word (tempo-synced 1/4-dotted echo, 1-2 repeats) while B's instrumental enters under B's word.
3. B plays from `srcBar` (the bar containing its word, minus pickup), vocals-first: `B.vocals` gain 1, bed rises over 1-2 beats.

```json
{ "v":1,"id":"tx_lyric","technique":"lyricHandoff","meter":4,"lengthBeats":12,
  "anchor":{"A":{"trackId":"A","bar":72},"B":{"trackId":"B","bar":9}},
  "tempo":[{"at":0,"bpm":98}],"deckRate":{"A":"follow","B":"follow"},
  "init":[{"at":0,"op":"set","target":"B.vocals.gain","value":0},{"at":0,"op":"set","target":"B.drums.gain","value":0},
          {"at":0,"op":"set","target":"B.bass.gain","value":0},{"at":0,"op":"set","target":"B.other.gain","value":0}],
  "actions":[
    {"at":-1.5,"op":"fx","target":"A.vocals","type":"echo","params":{"time":"1/4","feedback":0.5},"wet":{"to":0.5,"dur":0.5},"off":3},
    {"at":0,"op":"ramp","target":"A.drums.gain","to":0,"dur":0.5,"curve":"step"},
    {"at":0,"op":"ramp","target":"A.bass.gain","to":0,"dur":0.5,"curve":"step"},
    {"at":0,"op":"ramp","target":"A.other.gain","to":0,"dur":2,"curve":"exp"},
    {"at":0,"op":"play","deck":"B","srcBar":9},
    {"at":0,"op":"set","target":"B.vocals.gain","value":1},
    {"at":0,"op":"ramp","target":"B.drums.gain","to":1,"dur":1,"curve":"equalPower"},
    {"at":0,"op":"ramp","target":"B.bass.gain","to":1,"dur":1,"curve":"equalPower"},
    {"at":0,"op":"ramp","target":"B.other.gain","to":1,"dur":2,"curve":"equalPower"},
    {"at":6,"op":"stop","deck":"A"}
  ],
  "safety":{"maxOverlapBassDb":-12,"fallback":"echoOut"},
  "explain":"A ends on \"fire\" (bar 71.4); B's \"fire\" lands on its bar 9 downbeat."}
```

### Stutter / echo a word safely

Order of preference (most to least error-tolerant):
1. **Echo-throw** (`fx echo` on the vocals stem, gated open only around the word): tolerates +/-150 ms timing error because the tail hides edges. Default.
2. **Loop-roll of a whole beat/bar** of the mix (not word-level): needs only the beat grid.
3. **Word slice-repeat (`slice`)**: only when `onsetRefinedSec` exists, word conf >= 0.8, word duration >= 150 ms. Steps: take `[start-5ms, end+5ms]` from the **vocals stem**, apply 5-10 ms fades to avoid clicks, repeat at 1/8 or 1/16 note subdivisions from a beat position, 4-8 repeats max, with a rising high-pass (200 -> 1000 Hz) on the beat and the full-bed drop on the next downbeat (a classic build). Keep the bed (drums/other) running; mute the original vocal for the slice duration to avoid double-vocal.
4. Never stutter during `A.vocals` > 0.5 on **both** decks, never on words with conf < 0.7, never if the stem residual QA failed.

Fallbacks: if refined onset moves the word > 120 ms from the grid-implied time, demote to echo-throw.

---

## (f) Meme drops

### Library schema

```ts
interface MemeClip {
  id: string; file: string; durationMs: number;
  meaning: string[];            // ["surprise","fail","hype","sad trombone","emotional damage"]
  triggers: { words?: string[]; themes?: string[]; moods?: ("sad"|"hype"|"romantic"|"funny")[] };
  culture: string[];            // ["global","hinglish","bollywood","gaming"]; for locale-aware choice
  kind: "stinger" | "airhorn" | "voice" | "riser" | "rhythmic";   // rhythmic loops need BPM
  bpm?: number;                 // for rhythmic/tempo-synced clips; null for stingers
  hitMs: number;                // offset of the audible "impact" from file start (for beat alignment)
  loudnessLUFS: number; peakDb: number;
  safety: { explicit: boolean; slur: boolean; minAge?: number };
  license: { source: string; spdx: string; commercialOk: boolean; attribution?: string };
  cooldownMin: number;          // per-clip
  embedding: number[];          // CLAP text-audio embedding for semantic retrieval
}
```

Tagging pipeline: curated by hand (initial ~100-200 clips) + CLAP zero-shot suggestions for meaning tags + automatic `hitMs` (first RMS peak) and loudness. Licence-clean sources only: Freesound (per-file CC, check NC), Pixabay, own recordings, generated SFX (ElevenLabs paid plan). **No MyInstants scraping** (raw/05 s6).

### Placement

Beat-align by `startTime = beatTime - hitMs` so the impact lands on a chosen beat; preferred slots: the downbeat of the new phrase (after a lyric match or drop), the pause bar after a vocal ends, or the last beat before a drop. Duck music `-4 to -6 dB` with 30 ms attack / 250 ms release under voice/stingers (`sample.duck`). Never overlay on a lead vocal line or in the first 16 bars after a drop.

### Trigger conditions

| Trigger | Condition | Example |
|---|---|---|
| Lyric/semantic | lyric word/theme in the outgoing line matches `triggers` (cos(lineEmb, clip.embedding) > 0.55 or word hit) | line "I'm falling" -> "oof"/fall SFX |
| Transition punctuation | `dropSwap`, `cut` landing | impact/airhorn on the one |
| Crowd moment | request/vote spikes ("rewind", "again"), a track hitting N likes, first play of a long-wanted request | rewind scratch |
| Mood contrast | sad -> upbeat after breather | sad trombone then drop (opt-in "chaos" level) |

### Frequency caps (keep it funny)

- Per-room "meme budget" token bucket: capacity 2, refill 1 per 10 min (default), higher for "party/chaos" mode (1 per 4 min), 0 if disabled. Hard cap 1 per transition, 6 per hour.
- Per-clip cooldown 60 min (config `cooldownMin`); same *meaning* cooldown 20 min.
- Skip when the last 2 memes got negative feedback (skip/dislike within 30 s) -> halve refill; positive feedback raises it.
- Fire only if match confidence >= 0.7; else do nothing (the "unfunny" miss is worse than silence).
- Host toggle: off / subtle / chaos. Content safety: filter by `explicit` per room.

```json
{ "at": 0, "op": "sample", "id": "vine_boom", "gainDb": -4,
  "duck": { "db": -5, "attackMs": 30, "holdBeats": 1, "releaseMs": 250 } }
```

---

## (g) Set brain

### Energy arc model

Each room has a `target(t)` energy (1-10) curve. Finite sets: piecewise by progress `p in [0,1]`:

```
warm-up  p 0-.15 : 4 -> 5.5
build    p .15-.5 : 5.5 -> 7.5
peak 1   p .5-.7  : 8-8.5     (main peak ~60-70% in; single-source prior, raw/03 s5)
breather p .7-.78 : 6
peak 2   p .78-.92: 9
cool     p .92-1  : 7 -> 5
```

Open-ended rooms: `target(t) = base + A*wave(2*pi*t/T)` with `T ~ 25-35 min`, `A ~ 1.5`, `base` moved by steering requests ("harder" +1.0, "chill" -1.0, with 20-min exponential decay).

### Next-track selection as constrained beam search

State: `(current track, played history, clock, energyTarget)`. Candidates: the queue (with votes) first; plus catalog suggestions when the queue is thin or a request needs a target not in queue. Search: beam width 8, depth 3 tracks (plan ahead so the arc and requests are reachable).

Step score for choosing `B` after `A`:

```
step = 0.35*pair(A,B) + 0.20*arcFit(B) + 0.20*requestFit(B) + 0.15*queueSignal(B) + 0.05*novelty(B) + 0.05*lyricBonus(A,B)
       - penalties
arcFit      = exp(-((energy(B) - target(t_next))/1.8)^2)
requestFit  = cos(delta-direction of request vector, (feat(B)-feat(A)))  // energy, valence, tempo, genre embedding
queueSignal = rank score from votes + submit-age fairness (aging boost so no item waits > 3 plays / ~15 min w/o a reason)
novelty     = 1 - max cos(emb(B), emb(last 5 tracks)) (avoid sameness) but artist repeat within 5 tracks => penalty
penalties   : vibe-kill terms (below), repeat within 2 h = -inf, rights/QA = -inf
```

The queue is a soft order: the brain may reorder within a window of the next 3 items (as a DJ does), but any queued item is guaranteed to play within the fairness bound unless the host overrides.

### Honouring requests without killing the vibe

Parse request -> vector (`dEnergy, dValence, dTempo, genreTarget embedding, strength`). LLM can parse free text ("sadder, more Bollywood") with a JSON schema; deterministic keywords handle presets.
- **Step limit**: energy change per track <= 2 (<= 3 with a cut/drop-swap) unless the host forces.
- **Hold for a better moment**: request is "pending"; the brain waits until a phrase boundary and an exit with `window` score >= threshold, up to ~2 tracks.
- **Bridge track**: if `pair(current, target-ish candidates)` < 0.5, run Dijkstra over the catalog graph (edge cost `1 - pair`) to find a path of depth <= 2 whose intermediates move toward the target. A bridge shares a key/tempo family with A and genre/tempo family with the target (e.g. house 124 -> afrohouse 122 -> amapiano 112).
- Always show the pending request and ETA in the UI ("Dropping Bollywood after this next one").

### Vibe-kill guardrails (hard constraints; any violation prunes the candidate)

1. Energy drop `> 3` in one step right after a peak (>= 8) unless flagged `breather` (max 1 per 20 min) and the next candidate lifts back (>= +1).
2. Negative-valence + low-arousal track at `target >= 8`.
3. Tempo ratio gap > 12% without `cut/echoOut/tempoRamp`.
4. Same genre cluster / same artist repeated > 2 in a row; same track within 2 h.
5. No two "anthems" back to back; anthem flag = top 5% energy & familiarity in room.
6. Explicit content filter, per-room.
7. Vote-bombing: per-user vote weight capped; a single user cannot place > 2 of the next 5 tracks.
8. Silence/gap: never allow > 150 ms of silence between tracks except via an explicit "dramatic stop" (<= 1 beat).
9. Technique legality: only techniques passing preconditions; no `loopRoll` on unstable tempo; stems techniques only when stem QA passed.

### Learned layer (later)

Log `(context, chosen plan, outcome)`: outcomes = skip within 20 s, thumbs, vote, dance-floor proxy (reactions), host overrides. Train a contextual bandit / pairwise ranker over plan features (the scores above) to reweight terms per room (DJ-MC-style online learning, [raw/04 s2](../research/raw/04-prior-art.md); lab result: transition-aware sequencing beat greedy, n=24/23). Only reweights candidates the deterministic layer already deemed valid.

---

## (h) Deterministic rules vs ML/LLM

| Decision | Deterministic | ML / LLM | Why |
|---|---|---|---|
| Beat, downbeat, key, stems, ASR | n/a | **ML models** (perception) | Perception is ML's job |
| Section labels | rules on stem energy for drop/break | ML (All-In-One / own) for verse/chorus | Hybrid |
| Compatibility scores, Camelot, tempo ramps | **Rules** | - | Explainable, cheap, testable |
| Cue candidate generation, phrase alignment, bass/vocal rules | **Rules** | - | Must be provably safe |
| Technique feasibility (preconditions) | **Rules** | - | Same |
| Choosing among top-5 valid plans | scores | **LLM** picks with story/arc context; later learned ranker | Creative tie-breaks; cheap since the set is small and valid |
| Writing the "why" text | template | **LLM** (optional) | UX |
| Parsing free-text requests ("sadder") | keyword presets | **LLM** to vector | NL |
| Lyric theme matching | exact/rhyme rules | **Embeddings** | Semantics |
| Meme relevance | tag match | **Embedding retrieval + LLM check** | Humour is semantic |
| Energy arc shape | template curves | later learned per room | |
| Timing of every audio action | **Rules/DSL** | never ML | Latency, safety |

LLM contract: input = JSON of top-5 validated plans (scores, techniques, energies, keys, lyric/meme flags) + room state + recent history; output = `{choice, reason, confidence}` under JSON schema; timeout 1.5 s; on timeout/invalid -> highest score. Cache per (A,B,context hash). The LLM can never emit script timings. DJustify shows LLM planning is competitive but non-deterministic and needs a verifier ([raw/04](../research/raw/04-prior-art.md)); our verifier is the validator + offline checks below.

---

## (i) Evaluation

### Objective metrics (automated, run in CI on a golden pair set; render each plan to WAV with the same engine graph via `OfflineAudioContext`/Node harness)

| Metric | How | Target |
|---|---|---|
| Beat alignment error | Compare onset times of kick (drums stem) of A and B within overlap: median absolute offset | < 10 ms median, < 25 ms p95 |
| Phase drift over blend | Fit offset vs time; slope in ms/bar | < 1 ms/bar |
| Downbeat alignment | Bar-position difference between decks at t0 | 0 beats |
| Key clash rate | Fraction of overlap beats with chroma dissonance score above threshold (e.g. interval-vector roughness) when both pitched stems active | < 5% of overlap time |
| Bass collision | Fraction of overlap beats with both bass energies within 10 dB and > -20 dB outside swap | < 3% |
| Vocal collision | Fraction of beats with both vocals active > 0.5 | < 5% (non-mashup) |
| Loudness evenness | Max short-term (3 s) LUFS deviation vs track average at the transition | < 2 LU; no dips > 3 LU |
| Peak/clipping | true peak | <= -1 dBTP, no clips |
| Silence gap | gap > -60 dB | none > 150 ms |
| Cut-vocal check | A or B sung line cut mid-word at stop/play points | 0 (DJustify's checker targeted this class) |
| Stem artifacts proxy | stem sum vs mix residual, spectral artifacts in swapped stems | residual < -25 dB |
| Engine health | underruns, scheduling lateness | 0 underruns, < 5 ms late |

Analysis-level accuracy (before any mixing): beats F-measure and downbeat F on a 50-100 track personal set + Harmonix/GiantSteps where licensing allows; key accuracy on GiantSteps key (eval only); section boundary hit-rate vs hand labels on 30 tracks. A fixed **golden set**: 50 track pairs across genres with expected-good and expected-bad pairs (to test rejection).

### Listening tests

1. **A/B vs baselines**: same pairs rendered as (i) plain 8 s crossfade, (ii) Apple AutoMix-like (time-stretch + short blend), (iii) LICDJ plan, (iv) human-made transition if available. 20 listeners x 30 pairs (blind, randomised), 5-point "would this fit in a DJ set" + preference. Target: LICDJ preferred over crossfade >= 75%, within noise of human on the EDM subset.
2. **Failure taxonomy**: listeners tag each failed transition (off-beat, key clash, vocal clash, abrupt energy, bad cut, artifacts); drives backlog.
3. **Set-level**: 30-minute auto set vs shuffle+crossfade vs a human playlist order; rate flow/energy/"would listen longer".
4. **Online**: skip rate within 20 s of a transition, thumbs, host overrides, meme feedback; A/B techniques per room.
5. **Per-genre** results are required before enabling a technique for that genre (default to safe `echoOut`/short blend for unknown genres).

Ground truth for cue behaviour can come from real DJ mixes via Kim et al. 2020's DTW alignment ([raw/04 s2](../research/raw/04-prior-art.md), 20k transitions, scraped from 1001Tracklists: check ToS) to compare chosen out/in points vs human choices (distribution of transition lengths and positions).
