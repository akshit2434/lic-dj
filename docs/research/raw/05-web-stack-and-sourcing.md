# 05 - Web stack, audio engine, ML and music sourcing for LICDJ

Research date context: 2026-12-14. Claims are sourced from web search results or fetched pages unless marked **(unverified)**. Several pricing and policy pages disagree between sources; those are flagged. Nothing here is legal advice.

## 1. Web Audio API capabilities

- **Clock and scheduling.** All Web Audio times are in seconds on the AudioContext timeline. Scheduling with `start(when)` is sample-accurate in Chrome and Safari per a 2013 W3C list post, but the spec is silent on non-integer start times, and WebKit and Firefox have had sub-sample scheduling bugs/tests. Source: https://lists.w3.org/Archives/Public/public-audio/2013AprJun/0571.html , https://arai.searchfox.org/firefox-main/source/testing/web-platform/tests/webaudio/the-audio-api/the-audiobuffersourcenode-interface/sub-sample-scheduling.html
- **Block processing.** Audio is processed in 128-frame render quanta (about 2.9 ms at 44.1 kHz). Practical JS-side scheduling uses a lookahead timer: a `setTimeout`/`setInterval` wakes every ~25 ms and schedules notes 100-200 ms ahead. Source: https://web.dev/articles/audio-scheduling.md.txt (Chris Wilson's pattern; cited via Tone.js docs).
- **Latency.** `AudioContext.baseLatency` (internal buffering) plus `outputLatency` (OS/hardware) gives total output latency; typically tens of ms on desktop and more on Bluetooth. Source: https://web.dev/articles/audio-output-latency.md.txt
- **playbackRate has no time-stretch.** `AudioBufferSourceNode.playbackRate` changes pitch with speed (resampling). Keeping key while changing tempo needs a time-stretch algorithm run in JS/WASM or offline. (Standard Web Audio behavior; see https://developer.mozilla.org/docs/Web/API/AudioBufferSourceNode.)
- **BiquadFilterNode** (lowpass/highpass/peaking/shelf) is native and cheap, enough for DJ-style filter sweeps and EQ kills. No native EQ-isolation for stems beyond what the stems already give you.
- **AudioWorklet** runs custom DSP on the audio render thread. It is the correct place for a custom mixer, crossfader curves, or a WASM time-stretcher. Latency is governed by render quanta plus the AudioContext's base latency; there is no sub-quantum control. (AudioWorklet scheduling specifics were not confirmed by search; **unverified** beyond the above.)
- **Memory.** Decoded PCM is float32 per channel. 5 min stereo at 44.1 kHz = 300 s x 44 100 x 2 ch x 4 B = **~106 MB**. A 4-stem track of the same length is ~424 MB decoded. For a set of 20 tracks, you must not keep everything decoded. Plan on: decode only the current and next track (or the next 1-2 stems sets), and keep compressed sources cached. Mobile Safari is the tightest budget. (Arithmetic is exact; per-tab limits on iOS are **unverified**.)
- **Autoplay and resume.** `AudioContext` must be created or resumed from a user gesture. Tone.js explicitly requires `Tone.start()` from a gesture before anything schedules; scheduling before the context is running produces silence or wrong timing. Source: https://tonejs.github.io/docs/14.7.77/Context
- **iOS Safari quirks (important).** WebKit bug reports describe the context going to a non-standard "interrupted" state on backgrounding, `resume()` never resolving, and the context staying stuck after returning to foreground, including reports on iOS 26. Workarounds reported by users: resume on `visibilitychange`, resume from a gesture, and as a last resort create a new AudioContext. Several bugs are unresolved as of the search. Sources: https://bugs.webkit.org/show_bug.cgi?id=273511 , https://bugs.webkit.org/show_bug.cgi?id=281955 , https://bugs.webkit.org/show_bug.cgi?id=291892 , https://bugs.webkit.org/show_bug.cgi?id=276016
- **Background audio.** A web page's audio generally stops when the tab is backgrounded or the phone locks, unless you use a Media Session / `<audio>`-element path or a native wrapper. A DJ that must keep mixing on a locked phone is **not feasible in a plain mobile web page**; a PWA with the wake-lock/Media Session approach is partial and **unverified** for Web Audio graphs. Plan a desktop-first web app; treat phones as listeners-only controllers.

## 2. Libraries

| Library | What it gives | Notes |
|---|---|---|
| Tone.js (v15.x) | Transport, scheduling, synths, effects on Web Audio | `now()` adds lookAhead; `immediate()` is raw context time; total latency ~ `updateInterval + lookAhead`. No time-stretch. https://tonejs.github.io/docs/14.7.58/Transport , https://github.com/Tonejs/Tone.js . Good for beat-grid scheduling. |
| Superpowered Web Audio SDK (JS/WASM) | Low-latency time-stretch and pitch shift in browser | **Pricing page says "Superpowered is sunsetting" and points to Yuby as an alternative.** Licensing via licensing@superpowered.com; npm page says it may not launch publicly without a license. Do not build on it without confirming status. Sources: https://superpowered.com/pricing , https://www.npmjs.com/package/@superpoweredsdk/web |
| signalsmith-stretch (npm 1.3.2) | Official JS/WASM port of Signalsmith Stretch; AudioWorklet; rate, pitch semitones, formant control | Best current candidate for time-stretch in an AudioWorklet. Open-source (MIT per upstream repo, **unverified** here). https://npmjs.com/package/signalsmith-stretch , https://unpkg.com/signalsmith-stretch@1.3.2/README.md |
| rubberband-wasm | WASM build of Rubber Band (high quality, heavier) | Quality reference; GPL/commercial licensing of Rubber Band itself must be checked (**unverified**). https://www.github.com/Daninet/rubberband-wasm |
| soundtouch-js | Older WebAudio time-stretch port | Lower quality, lightweight; useful fallback. https://github.com/ZVK/soundtouch-js |
| Elementary Audio | Declarative functional audio graphs | Not researched in depth; **unverified** fit for a DJ engine. |
| essentia.js | WASM build of Essentia: RhythmExtractor2013, PercivalBpmEstimator, KeyExtractor, TonalExtractor (key, chords) | Official page warns some algorithms are not manually tested in JS. Beat/key profiles (edma for electronic) come from desktop docs; JS availability per algorithm must be checked in the API docs. https://essentia.upf.edu/essentiajs , https://essentia.upf.edu/algorithms_overview.html |
| meyda | Real-time feature extraction (RMS, spectral centroid, MFCC) | Good for live meters and sync features; not for beat grids. **Unverified** details. |
| wavesurfer.js / peaks.js | Waveform rendering from peaks | Use precomputed peaks JSON, not decoding in main thread. **Unverified** versions. |

**Recommendation for the engine:** Tone.js (or raw Web Audio) for scheduling and graph; signalsmith-stretch inside an AudioWorklet for tempo matching; essentia.js or a server analyzer for BPM/key; a server-produced beat grid stored as JSON so the browser does not run analysis at playback time.

## 3. In-browser ML

- **Demucs in the browser works, with caveats.** Several community projects run HT-Demucs through onnxruntime-web on WebGPU with a WASM fallback, no upload:
  - `demucs-web` (timcsy): npm package, ONNX Runtime Web, WebGPU or WASM, four stems. https://github.com/timcsy/demucs-web
  - `demucs-js` (bakkot): reports roughly **3x realtime on the author's machine with WebGPU**; slower without. https://github.com/bakkot/demucs-js
  - `demucs-rs` (nikhilunni): Rust port to WASM with WebGPU. https://github.com/nikhilunni/demucs-rs
  - `demucs-onnx` (PyPI, StemSplit): exports htdemucs, htdemucs_ft, htdemucs_6s to ONNX with browser scaffolding. https://pypi.org/project/demucs-onnx/
  - Hugging Face ONNX exports (e.g. monteslu/htdemucs-ft-webgpu, kramp/htdemucs-6s-webgpu-onnx). https://huggingface.co/monteslu/htdemucs-ft-webgpu
- **Known blocker:** in-graph STFT/iSTFT ops (ConstantOfShape, ScatterND) are not all supported by onnxruntime-web's WebGPU backend; working exports move STFT out of the graph. Sources are community posts, not Meta/ORT docs. (**unverified**)
- **Speed.** Community numbers only: ~3x realtime on one GPU (demucs-js). A 3-minute song in-browser at that rate is ~60 s on a good desktop GPU; mobile and integrated GPUs will be far slower. Memory: model weights are hundreds of MB; expect a large first-load download (**unverified** size).
- **BS-RoFormer vs htdemucs.** Sources disagree. A 30 s benchmark shows BS-RoFormer ~1.55 s vs htdemucs_ft ~5.43 s; a DEV benchmark gives the reverse for whole songs; reported SDR is about 9.8 dB (BS-RoFormer) vs ~9.3 dB (HT Demucs) in one arXiv table, inconsistent across versions. Conclusion: benchmark on your own GPU. Sources: https://tts-agi-moss-voice-profiles.static.hf.space/song_models.html (benchmark), https://dev.to/codesugar_lin_037a57b06a4/htdemucs-vs-bs-roformer-vs-spleeter-a-2026-audio-source-separation-benchmark-2ll8 , https://arxiv.org/html/2603.09187v1
- **Whisper in browser.** Transformers.js runs Whisper via an ASR pipeline with WebGPU and falls back to WASM; quantized `q4` weights reduce download and speed up inference; expects 16 kHz mono Float32. Firefox and Safari need feature flags for WebGPU (per source). No authoritative benchmark found. Source: https://github.com/xenova/whisper-web , https://huggingface.co/docs/transformers.js/en/guides/webgpu . For lyric timing, prefer server-side WhisperX (forced alignment) which is more accurate; browser Whisper is fine for "is there vocal" detection and offline demos.

## 4. Server-side processing

- **Architecture.** Next.js (UI + API routes) enqueues jobs to a Python worker. Worker pipeline: decode -> separate (Demucs/BS-RoFormer) -> analyze (beat grid, downbeats, key, energy/sections via madmom/essentia/librosa) -> WhisperX (lyrics + word timings) -> encode stems -> write analysis JSON.
- **Queue options.** FastAPI + Celery or RQ with Redis on a small VM plus GPU worker pool; or Modal / Replicate / RunPod serverless GPUs which avoid idle cost.
- **GPU cost.** Modal lists per-second billing. Reported list rates (sources disagree, verify on modal.com/pricing): A100 80 GB ~$0.000694/s (~$2.50/hr); H100 ~$0.001097/s (~$3.95/hr); a newer snapshot shows higher rates (~$0.00119/s H100). CPU and memory are billed separately. Sources: https://dupple.com/learn/modal-pricing , https://modal.com/pricing
- **Per-song estimate (my arithmetic, unverified runtimes):** if a 3-min song takes ~20-40 s of GPU time for htdemucs on an A10/A100-class card, separation costs ~$0.01-0.03 per song at the rates above, plus analysis and WhisperX (another ~$0.01-0.02 on a GPU, longer on CPU). Budget **~$0.02-0.06 per song** all-in, excluding storage/egress. Treat as an order-of-magnitude estimate until measured.
- **Storage formats.**
  - Stems: Opus at 128-192 kbps per stem (good for streaming and small), or AAC/FLAC for quality masters. FLAC for archive, Opus or AAC for playback; decode cost in browser is the same order.
  - NI Stems `.stem.mp4`: an MP4 container (ISO/IEC 14496-12/-14) with four AAC stem tracks; plays as a normal file in MP4 players. Upside: interop with Traktor and DJ tools. Full byte-level spec and current public availability **unverified**. Sources: https://www.ismir2015.uma.es/LBD/LBD39.pdf , https://djtechtools.com/2015/03/30/stems-a-new-multi-channel-audio-format-for-djing/
  - Analysis: JSON per track (bpm, beat/downbeat times, key/camelot, sections, energy curve, lyric word timings, loudness). Keep it small (<100 KB) and version it.
- **Cache key.** Hash the decoded PCM or the file bytes with a fast hash (e.g. xxhash of the first + last MB + duration as a cheap fingerprint, or full SHA-256 for uploads). Use audio fingerprinting (Chromaprint/AcoustID) to recognize the same recording across uploads (**unverified** details).

## 5. Music sourcing

| Source | Raw audio to browser? | Mixing/overlap allowed? | Notes / status |
|---|---|---|---|
| User uploads (own files) | Yes | Yes, for personal use | Lowest legal risk; main V1 path. Stems are derived works; keep them private. |
| YouTube IFrame API | No (player only) | Not as a mixing source | The IFrame player does not expose PCM. yt-dlp-style downloads conflict with YouTube's terms (no download unless YouTube shows a download link; anti-circumvention clause). Do not build on it. Sources: https://web-wp.archive.org/web/20170811164130/https://www.youtube.com/t/terms , https://www.youtube.com/terms |
| Spotify Web Playback SDK | No PCM access (DRM/EME) | **No.** Developer Policy bars any device or system from "segue, mix, re-mix, or overlap any Spotify Content with any other audio content." Also bars syncing recordings with other recordings/visual media. Verified on https://developer.spotify.com/policy/complying/ . That page shows effective date 7 Jan 2027 (future relative to today) and no version number, so confirm the text in force. Do not use for LICDJ's core. |
| Apple MusicKit JS | No (DRM) | Not researched in detail | Playback only; same class of restriction. **Unverified** terms. |
| SoundCloud API | Stream endpoint needs OAuth; 401 without it | Commercial use restricted; public APIs generally not for commercial use per help center | Self-serve keys reopened in May 2026 for Artist Pro subscribers (per SoundCloud blog). Streams are MP3-ish, not raw. Source: https://developers.soundcloud.com/docs/llm-context , https://help.soundcloud.com/hc/en-us/articles/115003446727 |
| Audius API | Stream endpoint returns MP3 with HTTP Range support; free | Under artist-license terms; credit artists | Best open option for a prototype with real, legal-ish streaming. Not raw/lossless. Source: https://docs.audius.org/developers/api/stream-track , https://docs.audius.org/developers/guides/rest-api |
| Jamendo API | Preview/stream URLs; free read | Per-track CC license governs; commercial use may need agreement | Free non-commercial tier reportedly 35,000 requests/month (aggregator claim). Terms page last modified 2013 (**unverified currency**). Source: https://devportal.jamendo.com/api_terms_of_use |
| Free Music Archive | Downloads per CC license | Per track | Archive status not checked (**unverified**). |
| Epidemic Sound API | Licensed content via API | Yes under the API agreement; free key is prototype-only | No public per-call price. Partner Content API is custom-priced. Source: https://www.epidemicsound.com/tools/api/ , https://apis.io/plans/epidemic-sound/epidemic-sound-plans-pricing/ (aggregator) |
| Feed.fm, 7digital, Songtradr, Tuned Global | Licensed catalog APIs for apps | Yes under B2B contracts | Quote-based; not researched in detail (**unverified**). This is the realistic path to a commercial legal catalog. |

**Bottom line on sourcing.** For an app whose point is mixing arbitrary songs, the only clean paths are (a) user-supplied files, (b) CC/open catalogs such as Jamendo and Audius with per-track license checks, and (c) a negotiated licensed catalog. Streaming-service SDKs are a dead end for mixing.

## 6. Meme and sound-effect sources

- **Freesound API.** Originals need OAuth2; previews do not (`/sounds/{id}/preview` style URLs from search results). Standard limit 60 req/min and 2,000 req/day; originals/uploads 30 req/min and 500 req/day. Each sound has its own CC license, and some forbid commercial use; check per sound. Source: https://freesound.org/docs/api/overview.html , https://freesound.org/docs/api/terms_of_use.html
- **MyInstants.** No public API found in this search; scraping likely violates ToS (**unverified** ToS text). Do not scrape; ask for user-submitted clips or license-cleared sets.
- **Pixabay sounds.** Pixabay content license allows free use including commercial, no attribution required, with restrictions on redistribution as a standalone (**unverified**; check current terms).
- **ElevenLabs Sound Effects.** Listed at $0.12 per minute of generated audio on the API pricing page, marked royalty-free; per-generation credit accounting conflicts across sources; commercial use requires a paid plan (Starter ~$6/mo per third-party sources). Source: https://elevenlabs.io/pricing/api
- **Stable Audio Open.** Launch-era coverage said non-commercial; later Stability sources describe a Community License allowing commercial use under about $1M annual revenue, with enterprise terms above that. Read the LICENSE on the Hugging Face model page before shipping. Sources: https://stability.ai/news/stable-audio-open-research-paper , https://huggingface.co/stabilityai/stable-audio-open-1.0

## 7. Realtime multi-user rooms

- **Architecture A: client-side mixing, server-synced clock.** Server holds room state (queue, current track id, start-time `t0` on a server clock, offset). Clients sync clocks (NTP-like ping/pong, median offset) and each client renders the same mix locally from the shared plan. Pros: cheap server, low latency, the listener's own audio. Cons: every client must have the same stems/cache, and drift across devices (phones on Bluetooth) makes exact sync hard. Good default for a "room" where people hear through their own speakers or a shared PA via one host.
- **Architecture B: server-rendered stream.** Render the mix on the server (or GPU worker) and stream via HLS or WebRTC to all listeners. Pros: identical audio for all, simple clients, no browser DSP limits. Cons: server cost per room per listener, a few seconds of unavoidable latency (HLS segments 2-6 s; low-latency WebRTC ~<1 s), and you pay for egress. Good for "one shared speaker/live stream."
- **Realtime transport.** WebSocket via Liveblocks (React hooks, presence, rooms; pricing sources conflict, check liveblocks.io/pricing) or a self-hosted `ws`/Socket.IO on the server. PartyKit: one source claims it shut down in October 2026; this is **unverified and low-quality**; check partykit.io before choosing it. Source: https://liveblocks.io/pricing
- **Recommendation.** Start with B-lite for V1 (server-owned queue, clients render local mix from a server-generated transition plan with a shared clock); move to full server rendering only if users need identical sync across devices.

## 8. Next.js fit and alternatives

- **Next.js** is a reasonable UI + API shell: App Router, API routes or route handlers for queue/room endpoints, and easy deployment. It is not a good home for audio processing or long-running GPU jobs. Keep those in Python workers.
- **Must live outside Next.js:** Demucs/BS-RoFormer, WhisperX, analysis (librosa/madmom/essentia Python), stem encoding, and any stateful WebSocket/room server if serverless hosting is used.
- **Alternatives.**
  - SvelteKit: lighter client bundle, similar SSR; fine, but the ecosystem for this specific app is thinner. No clear win.
  - Tauri or Electron desktop: better for real DJ use (system audio, low-latency output, no mobile Safari issues, local stem cache). Tauri is lighter; Electron has the bigger audio ecosystem. Consider after a web prototype.
  - Plain Vite + a Node/Fastify backend: simpler if SSR is not needed; the audio app is largely client-side.

## Recommended architecture (summary)

1. **Web app (Next.js App Router):** UI, room/queue API, auth, Liveblocks or own WebSocket for presence and queue.
2. **Audio engine (browser):** Web Audio + AudioWorklet with signalsmith-stretch for tempo, BiquadFilter for FX, Tone.js-style lookahead scheduler; decode only current and next track.
3. **Python GPU worker (Modal or RunPod, queue via Celery/RQ or Modal functions):** Demucs or BS-RoFormer stems, madmom/essentia beat/key, WhisperX lyrics; ~$0.02-0.06/song target, to be measured.
4. **Storage:** S3/R2 for Opus or AAC stems per track, analysis JSON per track, cache keyed by content hash plus Chromaprint fingerprint.
5. **Sourcing for V1:** user uploads plus Audius and CC-licensed Jamendo; SFX from Freesound (per-file license check) and generated SFX (ElevenLabs paid plan); no Spotify/YouTube audio.
6. **Rooms:** server-owned queue and clock; clients render locally in V1; server-rendered HLS as a later "shared stream" mode.
7. **Desktop first:** treat iOS Safari as listener/controller only until the interrupted-state bugs are verified fixed.

## Open items to verify before committing

- Superpowered sunset status (pricing page says sunsetting).
- Current Spotify Developer Policy version/effective date (page shows 2027 effective date).
- Modal current GPU rates (sources conflict; one reports a late-2026 increase).
- Stable Audio Open license text and revenue threshold.
- PartyKit shutdown claim.
- essentia.js WASM algorithm coverage for beat and key.
- BS-RoFormer vs htdemucs speed on your own hardware.
