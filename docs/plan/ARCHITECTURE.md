# LICDJ Architecture

Companion docs: [VISION](./VISION.md), [Synthesis](../research/00-synthesis.md), [Transition engine](./TRANSITION-ENGINE.md), [Roadmap](./ROADMAP.md).

**Default mode: personal/local.** LICDJ is designed first as a single-user app the founder runs on their own machine with their own library. In that mode licence constraints on model weights are relaxed (pick the best tool for quality), sourcing is files on disk, and rooms/public streaming are off. A public/commercial mode is a later option with a different tool list and sourcing; see section 6.

Principle: **precompute heavy, perform light.** The browser never runs analysis or separation in the hot path; it fetches a `TrackAnalysis` JSON + stems and executes a transition script.

## 1. System diagram

```
                       ┌──────────────────────── Next.js app (Vercel/Node) ───────────────────────┐
  Listener / host      │  UI: queue, voting, vibe steering, now-playing + "why", waveforms        │
  browser  ───────────►│  Route handlers: auth, library, queue, requests, signed URLs             │
   │                   └───────┬───────────────────────────────────────────┬──────────────────────┘
   │                           │ SQL                                       │ enqueue jobs
   │                   ┌───────▼────────┐                          ┌───────▼───────────────────────┐
   │                   │ Postgres       │                          │ Job queue (Redis/pg-boss)     │
   │                   │ tracks, rooms, │◄─────── status ──────────│                               │
   │                   │ queue, votes,  │                          └───────┬───────────────────────┘
   │                   │ analysis idx,  │                                  │
   │                   │ feedback       │                  ┌───────────────▼─────────────────────────┐
   │                   └───────▲────────┘                  │ Python GPU worker (Modal / RunPod)       │
   │                           │                           │ 1 decode+fingerprint (ffmpeg, fpcalc)    │
   │   WebSocket               │                           │ 2 stems (htdemucs_ft / BS-RoFormer)      │
   │   ┌───────────────────────┴──┐                        │ 3 beats+downbeats (Beat This!)           │
   ├──►│ Room service (Node WS)   │                        │ 4 structure (All-In-One → own segmenter) │
   │   │ queue state, clock,      │                        │ 5 key (chroma+KS), loudness (BS.1770)    │
   │   │ transition plans, votes  │                        │ 6 lyrics (LRCLIB → WhisperX+align)       │
   │   └───────────┬──────────────┘                        │ 7 energy/mood/embeddings (CLAP+features) │
   │               │ plan requests                         │ 8 write analysis.json + Opus stems       │
   │   ┌───────────▼──────────────┐                        └───────────────┬─────────────────────────┘
   │   │ Set brain + Planner      │  (TypeScript, runs in room service      │
   │   │ next-track search,       │   or edge fn; pure functions on         │
   │   │ cue search, technique →  │   TrackAnalysis → TransitionScript)     │
   │   │ TransitionScript, LLM    │                                         │
   │   │ chooser/narrator         │                                         │
   │   └───────────┬──────────────┘                                         │
   │               │ scripts (JSON)                                         │
   │   ┌───────────▼────────────────────────────────┐        ┌──────────────▼───────────────┐
   └──►│ Browser audio engine (Web Audio)           │◄───────│ Object storage (R2/S3)       │
       │ decoders → Deck A/B → per-stem chain       │ Opus   │ /tracks/{id}/mix.opus        │
       │ (Signalsmith worklet → gain → EQ → filter  │ stems  │ /tracks/{id}/stems/*.opus    │
       │  → FX send) → master (duck, limiter)       │ + JSON │ /tracks/{id}/analysis.v1.json│
       │ lookahead scheduler runs the script        │        │ /samples/* (memes, SFX)      │
       └────────────────────────────────────────────┘        └──────────────────────────────┘
```

## 2. Components

### 2.1 Ingestion and sourcing
- `SourceAdapter` interface: `resolve(ref) -> {bytes|stream, license, attribution}`.
  - **Personal mode (default):** `LocalFolder` (watch a music directory; MP3/FLAC/WAV/M4A) and `Importer` (shells out to a user-installed downloader such as yt-dlp or spotDL-style tools to fetch a track by URL/search into the local library, then treats it like any local file). Streaming-service players (Spotify/Apple/YouTube embeds) cannot be mixed because audio is DRM-wrapped or not exposed, so **downloaded files are required**. Honest note: such downloaders violate the platforms' ToS and the result is not legally clean; for private, non-distributed use on one's own machine the practical enforcement risk is low, but it is the founder's call and it must stay behind the importer boundary (not part of any hosted build). Prefer buying/ripping where quality matters: YouTube-sourced audio is lossy (~128-160 kbps Opus/AAC) and stems/beat accuracy degrade on it; store the source bitrate in `TrackAnalysis.qa`.
  - **Public mode (later):** `LocalUpload` to private lockers, `Audius`, `Jamendo`, `LicensedCatalog`. **No Spotify/YouTube/Apple adapters** in any hosted build (synthesis s1; Spotify Developer Policy III.7, verified).
- On ingest: hash bytes (SHA-256) and fingerprint (Chromaprint `fpcalc` built with KissFFT) for dedup. Analysis JSON (facts: BPM, beats, key) may be shared across users for the same recording; **audio and stems are never shared across users** unless the source licence allows it.
- Store `license`, `attribution`, `allowsDerivatives`, `commercialOk` on every track row; the planner filters on them.

### 2.2 Analysis worker (Python, GPU)
Stages are idempotent and cached by `(contentHash, stageVersion)`. The worker runs **locally** in personal mode (Apple Silicon via MPS/MLX ports, or an NVIDIA GPU; a CPU-only run is minutes per song) or on Modal in hosted mode; same code, different launcher. The "Personal mode pick" column below is the quality-first choice when licences don't constrain you; the "Tool" column is the licence-safe default. Target <= 60 s wall time per 4-min song on one A10/A100-class GPU (unmeasured; Phase 1 exit criterion).

| Stage | Tool | Output | Licence note |
|---|---|---|---|
| decode | ffmpeg -> 44.1 kHz stereo float | wav | LGPL build ok |
| stems | `htdemucs_ft` (4-stem) default; evaluate BS-RoFormer | vocals/drums/bass/other | Code MIT; **weights licence unresolved**, gate before commercial |
| beats/downbeats | Beat This! | beat times + downbeat flags | MIT code+weights (verified) |
| tempo | derive from beats (median IBI, robust fit); resolve half/double with prior 80-180 | bpm, stability | n/a |
| structure | All-In-One (dev) -> own segmenter (self-similarity on beat-sync chroma+MFCC + energy novelty) | sections with labels | AIO weights licence unstated |
| drop/break detect | rule-based on stem energies (drums/bass RMS per bar, low-band onset density) | `drop`/`breakdown` tags | own code |
| key | librosa CQT chroma on bass+other stems, Temperley/KS profiles, windowed (8 bars) to detect key changes | key, camelot, confidence, per-section key | clean |
| vocals | vocals-stem RMS + spectral flatness gate per beat | `vocalActivity` per beat | own code |
| lyrics | LRCLIB (track+artist+duration) synced LRC -> forced alignment (WhisperX/wav2vec2 CTC) on vocals stem; fallback Whisper ASR on vocals | words with start/end/conf | Whisper MIT, WhisperX BSD-2; LRCLIB data terms undocumented |
| loudness | pyloudnorm / libebur128: integrated LUFS, true peak, short-term curve per bar | LUFS, gain-to-target | MIT |
| energy/mood | own features per bar: stem-weighted RMS, spectral centroid, onset density, drum/bass presence; map to 1-10 energy; valence from mode+tempo (+ CLAP zero-shot) | energy curve, valence/arousal | clean |
| embedding | CLAP `laion/larger_clap_music` (Apache-2.0 card) on 10 s windows, mean-pooled; plus text-label zero-shot for genre/mood | 512-d vector | verify checkpoint |
| encode | Opus 160 kbps per stem, 192 kbps mix, 48 kHz; keep FLAC master private | `.opus` | n/a |

**Personal-mode quality picks (non-commercial weights allowed).** Choose by quality; benchmark each on 20 of your own tracks before locking in:

| Need | Personal-mode pick | Replaces | Note |
|---|---|---|---|
| Stems | BS-RoFormer / Mel-RoFormer checkpoints (higher reported SDR than htdemucs, ~9.8 vs ~9.3 dB MUSDB-only, raw/02) vs `htdemucs_ft`; run both, listen | htdemucs only | Speed comparisons conflict in raw/05; measure on your GPU. Use `htdemucs_ft` as the fast default. |
| Beats/downbeats | Beat This! primary; madmom DBN as a cross-check ensemble | Beat This! only | Disagreement between the two flags `needsReview` |
| Structure | All-In-One | own segmenter | Use directly; add drop/breakdown rules |
| Key | Essentia `KeyExtractor` (edma profile) + own chroma/KS, take agreement or higher confidence | own only | Raw/02 reports conflicting Essentia accuracy; validate on GiantSteps key |
| Mood/energy/danceability | Essentia TF models (Discogs-EffNet heads) blended with own features | own heuristics | CC BY-NC-SA, fine for private use |
| Embeddings | CLAP music checkpoint (any), MuQ/MERT as alternatives; keep whichever retrieves best on your library | `larger_clap_music` | MuQ is CC BY-NC 4.0 |
| Time-stretch | Signalsmith Stretch default; Rubber Band (R3 engine, WASM) as high-quality alternative for offline prerender | Signalsmith only | GPL is fine if you never distribute |
| Lyrics | LRCLIB + WhisperX/Whisper large-v3 on the vocals stem | same | |

Quality gates before a track is `ready`: beat confidence >= 0.8 (else flag for manual grid fix), key confidence recorded, stem sum vs mix residual < -25 dB, lyrics coverage recorded.

### 2.3 Storage
- **Postgres**: `tracks`, `analysis_index` (bpm, camelot, energy mean, duration, embedding via pgvector), `rooms`, `queue_items`, `votes`, `requests`, `plays` (what played, plan used, feedback events).
- **Object storage (R2 preferred: no egress fee)**: audio, stems, full analysis JSON (versioned, <200 KB gzip; per-beat arrays quantised).
- Browser caches stems/analysis in Cache Storage/IndexedDB with LRU.

### 2.4 Analysis schema (`TrackAnalysis` v1)

```ts
type Sec = number;            // seconds in the *source* file timeline
type BeatIdx = number;        // index into beats[]
type Conf = number;           // 0..1

interface TrackAnalysis {
  schema: 1;
  trackId: string;            // content hash
  analyzerVersion: string;    // e.g. "beatthis1.0+aio0.3+demucs-ft+..."; bump invalidates cache
  durationSec: Sec;
  sampleRate: 44100 | 48000;

  // --- rhythm ---
  tempo: { bpm: number; confidence: Conf; stable: boolean;      // stable=false => live/drifting; use per-beat grid
           halfDoubleAmbiguous: boolean; alt?: number[] };
  beats: Sec[];                         // every beat, ascending
  downbeats: BeatIdx[];                 // indices into beats[] that are bar "ones"
  meter: { beatsPerBar: 3 | 4 | 6; confidence: Conf };
  bars: { startBeat: BeatIdx }[];       // derived from downbeats; bars[i].startBeat
  firstDownbeatSec: Sec;
  gridOffsetEditedByUser?: Sec;         // manual correction layer

  // --- structure ---
  phrases: { startBar: number; lenBars: 4 | 8 | 16 | 32; conf: Conf }[];   // phrase grid inferred from sections+energy
  sections: {
    startBar: number; endBar: number;
    label: "intro" | "verse" | "prechorus" | "chorus" | "drop" | "breakdown" | "bridge" | "outro" | "other";
    conf: Conf;
    energy: number;                     // 1..10 mean
    hasVocals: boolean; hasDrums: boolean; hasBass: boolean;
  }[];
  mixPoints: {                          // precomputed candidates, see TRANSITION-ENGINE s3
    outCandidates: { bar: number; kind: string; score: number }[];
    inCandidates:  { bar: number; kind: string; score: number }[];
  };

  // --- tonal ---
  key: { camelot: string; pitchClass: number; mode: "major" | "minor"; confidence: Conf };  // e.g. "8A"
  keyBySection?: { startBar: number; camelot: string; confidence: Conf }[];
  tuningCents: number;                  // deviation from A440, used when pitch-shifting

  // --- energy / mood ---
  energy: { perBar: number[];           // 1..10 smoothed, length = bars.length
            mean: number; peak: number; };
  mood: { valence: number; arousal: number; tags: string[] };   // valence/arousal in -1..1
  embedding: number[];                  // 512 floats, L2-normalised
  genreGuess: { tag: string; p: number }[];

  // --- vocals / lyrics ---
  vocalActivity: { perBeat: number[];   // 0..1 per beat, from vocals stem
                   gapsBars: [number, number][];                      // bar ranges with no vocal
                   firstVocalBar: number; lastVocalBar: number };
  lyrics?: {
    source: "lrclib" | "asr" | "user";
    language: string;
    lines: { startSec: Sec; endSec: Sec; text: string; wordIdx: [number, number] }[];
    words: { text: string; lemma: string; startSec: Sec; endSec: Sec; conf: Conf;
             onsetRefinedSec?: Sec;     // snapped to vocal-stem onset
             isHook?: boolean }[];
    lineEmbeddings?: number[][];        // small text-embedding per line (optional)
    coverage: number;                   // fraction of vocal time with aligned words
  };

  // --- loudness ---
  loudness: { integratedLUFS: number; truePeakDb: number; lra: number;
              gainToTargetDb: number;   // to reach -14 LUFS
              shortTermPerBar: number[] };

  // --- assets ---
  assets: {
    mix: string;                        // URL, opus
    stems?: { vocals: string; drums: string; bass: string; other: string };
    stemSumResidualDb?: number;
    peaks?: string;                     // waveform peaks JSON
  };
  rights: { license: string; allowsDerivatives: boolean; commercialOk: boolean; attribution?: string };
  qa: { needsReview: boolean; issues: string[] };
}
```

Sizes: beats (~500 floats) + per-bar arrays + words are well under 200 KB. Embedding is stored in Postgres/pgvector too.

### 2.5 Browser audio engine

Goals: sample-accurate beat alignment, per-stem control, no glitches on the main thread, <20 ms control latency for manual overrides.

```
 per Deck (x2, ping-pong):
   Opus fetch -> decodeAudioData (windowed) -> BufferStore
   for stem in {vocals, drums, bass, other} (or "mix" outside transition windows):
       StretchWorklet (Signalsmith) -> GainNode -> 3x BiquadFilter (lowshelf/peaking/highshelf)
         -> BiquadFilter (HP/LP "filter knob") -> FX send (shared delay/reverb bus) -> StemBus
   StemBus -> DeckGain -> MasterBus
 MasterBus: sample player (memes) + duck gain, -> true-peak limiter -> destination
```

Key design choices:
1. **Master beat clock.** One `MasterClock` owns `beatPosition(ctx.currentTime)` via a tempo map (supports ramps). Decks are slaved: deck rate = masterBpm / trackBpm; each deck tracks `srcBeat -> ctx time` through the stretch worklet's reported position. All scheduling is in beats; conversion happens in one place.
2. **Time-stretch**: `signalsmith-stretch` (MIT) in an AudioWorklet, one instance per active stem. Budget: 8 instances worst case (2 decks x 4); measure CPU in Phase 0. Mitigation: only instantiate stretchers for stems audible in the transition window; when tempo ratio is within ~0.2%, bypass and use `AudioBufferSourceNode.playbackRate`.
3. **Memory control**: decoded float32 stereo 5 min @44.1k = ~106 MB; four stems = ~424 MB. So: play the **mix** file for the bulk of a track (one buffer) and switch to stems only for the transition window (default: from 16 bars before out-point to 8 bars after, plus loop sources). Crossfade mix->stems-sum over 1-2 beats at a quiet moment; verified by the stem residual QA gate. Decode in chunks (e.g. 30 s) via `decodeAudioData` on segmented files, or stream through WebCodecs `AudioDecoder` (Chromium, Safari 16.4+).
4. **Scheduler**: Chris Wilson lookahead pattern: a 25 ms timer (in a Worker, immune to tab throttling as far as possible) schedules everything due in the next 150 ms using `AudioParam.setValueAtTime/linearRamp/setValueCurveAtTime`. Script actions become AudioParam automation; the worklet receives rate changes via `port` messages with target ctx time + a parameter (`AudioParam`) for rate to stay sample-accurate.
5. **Latency compensation**: apply `outputLatency` when drawing the UI playhead; never when scheduling audio.
6. **Prerender fallback**: because a transition script is deterministic, an `OfflineAudioContext` can render the transition window ahead of time into a single buffer; playback becomes one `AudioBufferSourceNode`. Use on low-power devices or when live CPU underruns are detected. Cost: loses sub-second manual intervention in the window.
7. **Autoplay/iOS**: AudioContext created on first user gesture; `visibilitychange` resume; iOS Safari "interrupted" state bugs mean mobile web is **listener/controller only** (raw/05 s1). Desktop Chrome/Edge/Firefox first.
8. **Loudness**: per-track `gainToTargetDb` on the deck input; master limiter ceiling -1 dBTP; during overlap, sum-aware trim (-1.5 dB per extra source) to avoid sum peaks.
9. **Observability**: engine emits events (`underrun`, `driftMs`, `scheduledLateMs`) used by the eval harness and by telemetry.

Libraries: own scheduler on raw Web Audio (Tone.js is optional for convenience but its Transport is not tempo-ramp-aware enough for a master clock we want to control); `signalsmith-stretch`; `wavesurfer.js` or custom canvas for waveforms from precomputed peaks.

### 2.6 Planner and set brain
Pure TypeScript library (`@licdj/brain`) with no I/O so it runs in the room service, in the browser (offline demo), and in CI. Inputs: `TrackAnalysis[]`, room state, requests, profile. Outputs: `Plan{nextTrack, transition: TransitionScript, explanation}`. Full design in [TRANSITION-ENGINE](./TRANSITION-ENGINE.md). LLM calls are optional, bounded, and cached.

### 2.7 Rooms and realtime
- **Authoritative state** in the room service (Node + `ws`/uWebSockets, or Cloudflare Durable Objects): queue, votes, current plan, clock origin.
- **Sync model (V1): client-side rendering, server-owned plan.** Room service sends `{planId, t0ServerTime, script, trackIds}`; clients sync clocks (ping-pong, median offset of 8 samples, re-sync every 30 s) and render locally. Drift across devices is audible only if multiple speakers share a room; one "host" device is the audio source of truth for a physical room.
- **Later:** server-rendered HLS/WebRTC stream for identical audio (needs a licensed catalog anyway for public streams).
- Avoid PartyKit/Liveblocks lock-in until their status/pricing is checked (raw/05 flags conflicting reports); a plain WS service is ~300 lines.

## 3. Stack recommendation

**Personal mode (default) deployment:** everything on one machine. Next.js (`next dev`/`start`) + SQLite (Drizzle) or local Postgres with pgvector + local filesystem for audio/stems/analysis (`~/LICDJ/library/{hash}/...`) + a Python worker process fed by a simple local job table (no Redis, no Modal) + the room service collapsed into the Next.js process (single listener). Optional Tauri shell later. Cost: electricity. Hosted mode below is the table that follows.

| Layer | Pick | Why | Alternatives considered |
|---|---|---|---|
| Web app | **Next.js (App Router) + TypeScript + Tailwind** | Founder's choice; good for UI/auth/queue API | SvelteKit (no clear win); Vite+Fastify (simpler if no SSR) |
| Audio engine | **Own TS engine on Web Audio + AudioWorklet**, `signalsmith-stretch` | Control of master clock and stem graph | Tone.js (scheduling only, no stretch), Superpowered (sunsetting per its pricing page), Rubber Band WASM (GPL/commercial), SoundTouch (LGPL, lower quality) |
| Analysis worker | **Python 3.11 + PyTorch on Modal** (per-second billing) | Ecosystem for Demucs/Beat This!/WhisperX; no idle GPU cost | RunPod serverless (cheaper, more ops), own GPU box for dev, browser ONNX/WebGPU (fallback only) |
| DB | **Postgres + pgvector** (Neon/Supabase) | Embedding search for candidate generation, relational queue | SQLite for local desktop mode |
| Object storage | **Cloudflare R2** | Zero egress; stems are bandwidth-heavy (~4x160 kbps per track) | S3 |
| Realtime | **Node WebSocket room service** (or Durable Objects) | Small, own the protocol | Liveblocks (cost/lock-in), PartyKit (status unverified) |
| Jobs | **pg-boss or Redis/BullMQ** -> Modal function calls | Simple | Celery (extra Python surface) |
| LLM | Claude API for chooser/narrator/request parsing with JSON schema output and caching | Quality of reasoning about requests/mood | Local small model for request parsing later |
| Packaging | Web first; **Tauri desktop wrapper later** | Local stem cache, no iOS limits, optional low-latency audio | Electron |

Cost sketch (unmeasured; order of magnitude from raw/05 s4): ~$0.02-0.06 per analysed song on Modal GPU + storage ~ 8-10 MB/song (stems 4x160 kbps x 4 min = ~19 MB; use 128 kbps Opus for non-vocal stems -> ~12-15 MB). 1,000 songs ~ $20-60 compute, ~15 GB storage. Measure in Phase 1.

## 4. Licence-safe choices summary

- **Safe to ship commercially (verified or standard)**: Signalsmith Stretch (MIT), Beat This! code+weights (MIT), librosa (ISC), pyloudnorm/libebur128 (MIT), Whisper (MIT), WhisperX (BSD-2), CLAP `larger_clap_music` (Apache-2.0 card), Web Audio native nodes.
- **Needs a gate before commercial**: Demucs/htdemucs weights (unclear), All-In-One weights (unstated), BS-RoFormer community checkpoints (per checkpoint), LRCLIB lyric text terms, Audius API Terms/OML, Jamendo licensing agreement, any CC catalogue.
- **Research/non-commercial only or copyleft**: Essentia (AGPL + CC BY-NC-SA models), madmom weights (CC BY-NC-SA), MuQ (CC BY-NC), Rubber Band (GPL unless licensed), dnb-autodj-3 (AGPL; reference only), Spleeter weights (ambiguous).
- If the project stays **personal/open-source non-commercial**, the "gate" items collapse to "attribute and don't redistribute weights"; see OPEN-QUESTIONS #2.

## 5. Failure handling and invariants

- Planner must always return a **safe fallback script** (phrase-aligned 8-bar EQ blend, or echo-out + cut) validated by the same checks; never throw mid-set.
- If B is not decoded by T-30 s, fall back to the already-decoded alternate from the candidate list.
- If engine reports underruns during a transition, switch the next transition to prerender mode and reduce stem count.
- Every plan stores its inputs (analysis versions, weights) so a bad mix can be replayed offline from logs.

## 6. If this ever goes public

Personal mode is not a prototype of the public product; it is a different legal posture. Switching a build to public/commercial requires, in order:
1. **Sourcing**: remove `Importer`; only user-private uploads, CC catalogs with per-track licence filtering, or a licensed B2B catalog whose contract allows stretch/stems/transformation.
2. **Weights**: swap non-commercial models for the licence-safe column (section 4): drop Essentia/madmom/MuQ; get written clarity on htdemucs and All-In-One weights or retrain/replace; check CLAP checkpoint licence.
3. **Rooms/streaming**: any multi-user playback or broadcast of a mix is public performance/communication of copyrighted works: needs label + publisher + PRO licences or a licensed-catalog partner. Client-side rendering from private lockers does not avoid this if the same recordings are served to many users.
4. **Data**: LRCLIB lyric text terms, Audius API Terms/Open Music License, Jamendo agreement, meme-clip licences (per-file).
5. **Derived data sharing**: facts (BPM, beats, key) may be cached across users; audio and stems may not.
Architecture is already split for this: the `SourceAdapter` boundary, a licence field on every track, a `mode: "personal" | "public"` flag in config that filters model/adapter registries, and the planner/engine being source-agnostic.
