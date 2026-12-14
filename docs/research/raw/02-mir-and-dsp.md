# 02 - MIR and DSP building blocks for LICDJ (state of the art, 2025-2026)

Scope: the tools LICDJ needs to decompose and manipulate songs (beats, structure, key, stems, lyrics, mood/embeddings, time-stretch, loudness, fingerprinting). For each: best open-source option, license, published accuracy where found, runtime cost, and browser feasibility.

Conventions:
- **[verified]** means the claim was read on a primary or near-primary page during this research.
- **[unverified]** means the claim came from a secondary source, a third-party listing, a single forum post, or my background knowledge, and must be checked before it drives a decision.
- Licenses are stated for code and for pretrained weights separately, because they often differ. This matters more for LICDJ than any accuracy number: the most common trap is a permissive code license wrapping non-commercial weights.

## Licensing summary (read this first)

| Component | Code license | Weights / data license | Commercial use? |
|---|---|---|---|
| Beat This! (CPJKU) | MIT [verified] | MIT per package listing [unverified for weights file] | Likely yes; confirm weights LICENSE |
| All-In-One (mir-aidj) | MIT [verified] | Trained on Harmonix Set; weight license not stated [unverified] | Code yes; weights unclear |
| madmom | BSD [verified] | CC BY-NC-SA 4.0 [verified] | No without author permission |
| Essentia (library) | AGPL v3 + proprietary on request [verified] | CC BY-NC-SA 4.0 for MTG models [verified] | Only with MTG commercial license |
| essentia.js | AGPL v3 [verified] | Same as Essentia models | Same as Essentia |
| Demucs (htdemucs, htdemucs_ft, 6s) | MIT [verified, repo archived Jan 2025] | MIT per derivative model cards [unverified against primary] | Likely yes |
| BS-RoFormer (ZFTurbo checkpoints) | MIT per ZFTurbo checkpoint note [unverified] | Training data not fully disclosed | Check per checkpoint |
| Spleeter | MIT [verified] | Pretrained model license ambiguous; open issue unanswered [verified] | Risky |
| Open-Unmix | MIT [unverified, secondary source] | Trained on MUSDB18 | Probably yes |
| MuQ | Repo license not stated in search | CC BY-NC 4.0 for released weights [verified] | No |
| MERT | Not found | Not found | Unknown |
| LAION CLAP | Repo cc0 per listing; repo README warns "your own risk" | Conflicting: CC0 (lukewys mirror), Apache-2.0 (laion/larger_clap_music), CC-BY-4.0 (a mirror) [verified conflict] | Resolve per checkpoint |
| BeatNet | Not verified | Paper CC BY 4.0 [verified] | Unknown |
| MSAF | Not verified (BSD suspected) | n/a | Check LICENSE |
| Rubber Band | GPL v2+ or commercial license [verified] | n/a | Commercial license needed for closed distribution |
| SoundTouch / @soundtouchjs | LGPL-2.1 [verified] | n/a | LGPL, with JS-specific ambiguity (see section 7) |
| Signalsmith Stretch | MIT [verified] | n/a | Yes |
| pyloudnorm | MIT [third-party listing] | n/a | Yes |
| libebur128 | MIT [verified via listing] | n/a | Yes |
| Chromaprint | MIT for own code; bundled FFmpeg parts LGPL-2.1 [verified via packagers] | n/a | Yes with care; fpcalc GPL if built with FFTW |
| LRCLIB | Server/code MIT per listings [unverified] | Lyrics data terms not found | Check terms |

Implication: for a commercial LICDJ, the defensible open stack is MIT/BSD/Apache-licensed code **and** weights, plus a verified weights license for each model. Essentia/madmom/MuQ/Discogs-EffNet are non-starters for a commercial product unless LICDJ buys a license.

---

## 1. Beat and downbeat tracking

### Candidates
| Tool | Year | Method | License (code / weights) | Output | Runtime | Browser |
|---|---|---|---|---|---|---|
| **Beat This!** (CPJKU) | ISMIR 2024 | Transformer on spectrogram, no DBN postprocessing | MIT / MIT [verified code; weights per package listing] | beats + downbeats | PyTorch; CPU feasible, GPU faster [unverified timing] | ONNX and WebGPU builds exist on Hugging Face (e.g. `musetric/beat-this-onnx`) [verified existence, unverified quality]; Core ML and MLX ports also exist |
| madmom | 2016-2018 | RNN activations + DBN | BSD / CC BY-NC-SA 4.0 [verified] | beats, downbeats, tempo, key (CNN) | CPU, lightweight | Not practical (Python) |
| BeatNet / BeatNet+ | ISMIR 2021; TISMIR 2024 | CRNN + particle filter, causal (real-time) | License not verified; paper CC BY 4.0 [verified] | beats, downbeats, tempo, meter | PyTorch, real-time capable | Not verified |
| All-In-One | WASPAA 2023 | Joint beat/downbeat/structure model | MIT / Harmonix-trained weights, license not stated [unverified] | beats, downbeats, tempo, segments | PyTorch + NATTEN; GPU recommended | No |
| librosa beat_track | long-standing | onset envelope + DP | ISC | beats, tempo | CPU, trivial | Via JS ports only; weak on DJ material |
| Essentia RhythmExtractor2013 / BeatTrackerMultiFeature | - | classic DSP | AGPL v3 [verified library] | beats, BPM | CPU | essentia.js (AGPL) |

### Accuracy
- Beat This! reports new SOTA F1 without DBN postprocessing on the standard sets; GTZAN is held out for testing and other datasets use 8-fold CV [verified, arXiv 2407.21658 summary]. I could not extract the exact per-dataset table. Read Table 2 of the paper before quoting numbers. The paper's abstract says it performs worse on continuity metrics than some baselines [verified].
- Beat This! package notes version 1.0 reproduces paper annotations exactly [verified, PyPI/README].
- I did not obtain BeatNet or madmom numbers from this run. [gap]

### Recommendation for LICDJ
Use **Beat This!** as the primary beat/downbeat tracker. It is the only candidate with an MIT license, a 2024 SOTA claim, and existing ONNX/WebGPU exports. Verify the weights LICENSE file in the CPJKU repo before shipping. Keep a server-side fallback. For DJ-grade phrase alignment, downbeat accuracy matters more than raw beat F1, so validate on a handful of your own electronic and pop tracks.

Sources:
- https://github.com/CPJKU/beat_this
- https://arxiv.org/abs/2407.21658
- https://pypi.org/project/beat-this/
- https://huggingface.co/musetric/beat-this-onnx
- https://github.com/CPJKU/madmom (license per README; model non-commercial clause)
- https://arxiv.org/abs/2108.03576 (BeatNet)

---

## 2. Song structure and section segmentation

Target labels for LICDJ: intro, verse, chorus, drop, breakdown, outro. Note that most public models output generic labels (A/B/C or "chorus"/"verse"), not "drop" or "breakdown". Drop and breakdown likely need a custom classifier on top of energy and onset-density features. [inference]

### Candidates
| Tool | License | Output | Notes |
|---|---|---|---|
| **All-In-One Music Structure Analyzer** (mir-aidj/all-in-one) | MIT [verified] | tempo, beats, downbeats, segment boundaries, segment labels (function labels such as intro/chorus style) | Default `harmonix-all` is an 8-fold ensemble; single folds `harmonix-fold0..7` available [verified] |
| MSAF | Likely BSD [unverified] | boundaries + labels via 7 boundary and 5 labeling algorithms | Classical (CNMF, SF, etc.); no deep model; CPU; good for baselines [verified feature list] |
| Harmonix-trained models (other) | varies | segment labels | Check dataset terms |

### Runtime and accuracy
- All-In-One README: on an RTX 4090 with an i9-10940X, `harmonix-all` processed 10 songs (33 min of audio) in 73 seconds [verified]. This implies roughly 27x realtime on a high-end GPU; CPU speed is not stated.
- The README gives **no** boundary F-measure or HR.5F numbers. Accuracy must come from the paper (arXiv 2307.16425) [verified exists; numbers not extracted].
- Requires PyTorch and NATTEN (auto on macOS, manual on Linux/Windows) [verified]. Not browser-runnable.

### Recommendation for LICDJ
Use **All-In-One** as the offline analysis step (server or a precompute job), because it is MIT and gives both beats and segment labels in one pass. Treat its labels as a starting point, and add a rule-based drop/breakdown detector on RMS energy and low-band onset density in the beat grid. Do not assume the Harmonix training data license permits commercial use of the weights; check that. MSAF is a useful CPU fallback or baseline for evaluation.

Sources:
- https://github.com/mir-aidj/all-in-one
- https://arxiv.org/abs/2307.16425
- https://github.com/urinieto/msaf
- https://msaf.readthedocs.io

---

## 3. Key and chord detection

### Candidates
| Tool | License | Output | Accuracy | Runtime | Browser |
|---|---|---|---|---|---|
| Essentia `KeyExtractor` (edma/temperley/bgate profiles) | AGPL v3 [verified] | key, scale, strength | **Conflicting** numbers found (see below) | CPU, fast | essentia.js (AGPL) |
| madmom key CNN | BSD code, CC BY-NC-SA weights [verified] | key | Not extracted | CPU | No |
| Krumhansl-Schmuckler on chroma (DIY) | your code | key | Literature-typical; not verified here | Trivial | Yes, pure JS |
| Mixed In Key | Commercial | key + Camelot | Vendor claims only | Desktop app | No API for this use [unverified] |
| Chord recognition (CNN/CRNN, e.g., BTC, Chordino) | varies (Chordino = GPL-ish via Vamp; BTC MIT [unverified]) | chord sequence | Not gathered | GPU optional | Not verified |

### Accuracy notes
- Two sources disagree on Essentia's GiantSteps key accuracy: one third-party package reports about 30.5% exact-match on original GiantSteps labels, while a commercial vendor page reports about 72% for "essentia tonal/key". Neither is cited to a primary evaluation. Treat **both as unverified**; the GiantSteps evaluation in Knees et al. (ISMIR 2015) is the reference to check. [unverified conflict]
- I found no MIREX chord recognition figures from 2025 in this run. [gap]

### Recommendation for LICDJ
For a commercial product, avoid Essentia (AGPL and non-commercial models). Build key detection as: chroma (e.g., CQT-based, with a librosa-compatible or Essentia-free implementation) plus Krumhansl-Schmuckler profile correlation, run in JS or Python, with confidence from the correlation margin. Keep the Camelot mapping as a trivial lookup. Calibrate on a labeled set of electronic tracks (the GiantSteps key dataset is useful for evaluation only, check its terms). Accept that key detection on dense EDM is error-prone; use a confidence threshold to skip harmonic matching when unsure.

Sources:
- https://essentia.upf.edu/reference/std_KeyExtractor.html
- https://essentia.upf.edu/models.html (model license)
- https://github.com/angelfaraldo/edmkey (replication scripts for key detection papers)
- https://pypi.org/project/keysh/ (third-party figures, unverified)

---

## 4. Source and stem separation

### Candidates and reported SDR
Metric: SDR in dB on MUSDB18-HQ unless noted. Higher is better. Caution: numbers differ by training data (MUSDB-only vs. extra data), and the MUSDB18-HQ score is a median-of-chunks metric.

| Model | Vocals | Bass | Drums | Other | Avg | Notes |
|---|---|---|---|---|---|---|
| HT-Demucs (MUSDB-only) | 7.93 | 8.48 | 7.94 | 5.72 | 7.52 | per 2603.09187 table [verified secondary] |
| HT-Demucs (with extra data) | - | - | - | - | 9.27 | same table [verified secondary] |
| BS-RoFormer (MUSDB-only) | 10.66 | 11.31 | 9.49 | 7.73 | 9.80 | same table [verified secondary] |
| BS-RoFormer (extra data) | - | - | - | - | 11.99 | same table [verified secondary] |
| ZFTurbo BS-RoFormer 4-stem, `model_bs_roformer_ep_17_sdr_9.6568` | - | - | - | - | 9.66 (self-reported in filename) | MIT checkpoint per note [unverified] |
| ZFTurbo BS-RoFormer vocals, MVSEP quality checker entry 7762 | 9.19 (vocals) | - | - | - | - | MVSEP page [verified] |
| Mel-RoFormer | - | - | - | - | not cleanly extracted | Mel-Band RoFormer paper claims gains on drums/other [verified claim, arXiv 2310.01809] |
| Viperx vocal BS-RoFormer | 12.97 vocal SDR | | | | | Hugging Face README; different eval [unverified] |

No single 2025 leaderboard gives all of these on one dataset. The MVSEP SDR average 13.67 (v. 2025.06.30) is on an unnamed model and cannot be attributed [unverified].

### Architectures and licenses
| Tool | License | Notes |
|---|---|---|
| Demucs v4 (`htdemucs`, `htdemucs_ft`, `htdemucs_6s`) | MIT code; MIT weights per derivative model cards [verified/unverified] | Repo archived by owner Jan 1, 2025; fork at adefossez/demucs [verified]. `htdemucs_ft` is 4-stem (fine-tuned, bag of 4); `htdemucs_6s` adds guitar and piano (piano weak per repo) [verified] |
| BS-RoFormer / Mel-RoFormer | Architecture papers on arXiv; weights are community (ZFTurbo, viperx, MVSEP) with varying licenses | Check per checkpoint |
| MDX-Net (UVR) | UVR model licenses vary; not verified | Widely used, lower SDR than RoFormer family |
| Open-Unmix | MIT [unverified, secondary] | Older (2019), lower SDR; WASM demo exists |
| Spleeter | Code MIT; pretrained model license ambiguous, issue #898 open since Apr 2024 [verified] | Avoid for commercial |

### Speed and browser
- Hard speed numbers were not gathered for GPU vs. CPU. Qualitative: HT-Demucs on CPU is minutes per song; GPU is much faster. [unverified, needs benchmark on LICDJ hardware]
- Browser ports exist: `demucs-js` (bakkot) uses ONNX Runtime Web with WebGPU and the author reports about 3x realtime on their machine (single-user claim, unverified); `demucs-web` (timcsy) uses ONNX Runtime Web; `htdemucs-web-onnx` and `htdemucs-ft-webgpu` model cards on Hugging Face; `demucs-rs` compiles to WASM with WebGPU [verified existence, unverified performance and licenses]. Several Hugging Face ONNX exports are CUDA/CPU-only and fail on the WebGPU execution provider, so test the exact file [verified caveat].
- `free-music-demixer` (sevagh) is a client-side Demucs site on Cloudflare Pages; a different repo with the same name (olilarkin) uses Open-Unmix with WASM [verified].

### Recommendation for LICDJ
- **Browser path:** HT-Demucs `htdemucs_ft` (4-stem) as ONNX with WebGPU, using a verified ONNX export. MIT weights make it the safest choice. Expect a multi-minute first-run download.
- **Server path (quality):** BS-RoFormer checkpoint with a verified permissive license for vocals, and HT-Demucs for the other stems. Verify each checkpoint's license.
- Avoid Spleeter for commercial use. Benchmark on your own catalog before choosing.

Sources:
- https://github.com/facebookresearch/demucs (archived)
- https://arxiv.org/pdf/2603.09187 (SDR table, secondary compilation)
- https://arxiv.org/pdf/2310.01809 (Mel-Band RoFormer)
- https://github.com/ZFTurbo/Music-Source-Separation-Training
- https://mvsep.com/quality_checker/entry/7762
- https://github.com/bakkot/demucs-js
- https://github.com/timcsy/demucs-web
- https://huggingface.co/monteslu/htdemucs-ft-webgpu
- https://github.com/sevagh/free-music-demixer
- https://github.com/deezer/spleeter (MIT code)

---

## 5. Vocals, lyrics, and lyric alignment

### Components
- **Vocal activity detection (VAD):** Use the vocals stem from separation, then a simple energy + spectral-flatness gate, or a small learned VAD (Silero VAD, MIT [unverified]). Run in browser (ONNX).
- **Lyrics transcription (ASR):** Whisper (MIT code and weights per OpenAI release [unverified, background knowledge]). Whisper large-v3-turbo has an ONNX timestamped build (`onnx-community/whisper-large-v3-turbo_timestamped`), usable with transformers.js and WebGPU [verified existence]. **Known gap:** transformers.js WebGPU word-level timestamps were not supported in the release line checked; a partial fork and one reported bug (single segment spanning full duration in 4.0.0-next.7) were found [verified issue reports]. Model download is large (hundreds of MB to ~1.6 GB for fp16 variants [unverified]).
- **WhisperX:** Whisper ASR + VAD segmentation + wav2vec2 phoneme forced alignment for word timestamps (BSD-2 license [unverified, background]). Server only (PyTorch).
- **Forced alignment against known lyrics:** WhisperX-style CTC forced alignment, or MMS/wav2vec2 aligners, against known text. This is the best route for LICDJ because lyrics are known from LRCLIB.
- **Lyrics source:** **LRCLIB** (lrclib.net) provides synced (LRC) lyrics via a public JSON API with no key required, described by third parties as free and MIT-licensed for the code [verified via third-party listings]. The **lyrics text** license is not stated and must be checked before commercial use. Musixmatch's API is commercial and restrictive [unverified, background].

### Accuracy on singing
- No source found measures WhisperX or Whisper word-timestamp accuracy on sung vocals. FA-Bench (2025) covers clean and noisy speech only; it reports Whisper timestamps about 150 ms early and 7 of 19 systems more than 50 ms off at word starts [verified, arXiv 2609.32396]. Expect worse on singing.
- A 2025 paper (arXiv 2506.15514) finds source separation before Whisper helps automatic lyrics transcription, and notes WhisperX long-form lyrics transcription had not been evaluated [verified].
- UltraSinger PR 55 reports ~100% coverage with LRCLIB-synced lyrics plus wav2vec2 alignment vs. ~50% with pure Whisper ASR; this is a self-reported engineering result, not a benchmark [verified claim, unverified accuracy].

### Recommendation for LICDJ
1. Look up synced LRC from LRCLIB first (cheap, no model).
2. If absent, run Whisper on the vocals stem and align with wav2vec2 forced alignment (server).
3. Treat word timing as ±100-200 ms and expose a manual nudge. Use line-level timing for lyric drops, word-level only where needed.
4. Check LRCLIB and lyric-text terms before any commercial release.

Sources:
- https://lrclib.net/docs and https://lrclib.net/api (per third-party descriptions)
- https://arxiv.org/abs/2303.00747 (WhisperX)
- https://arxiv.org/html/2506.15514v1 (separation + Whisper lyrics)
- https://arxiv.org/pdf/2609.32396 (FA-Bench)
- https://huggingface.co/onnx-community/whisper-large-v3-turbo_timestamped
- https://github.com/huggingface/transformers.js/issues/820 (WebGPU word timestamps)
- https://github.com/MrDix/UltraSinger/pull/55

---

## 6. Mood, energy, danceability, and embeddings

### Feature models
| Tool | Targets | License (code / weights) | Runtime | Browser |
|---|---|---|---|---|
| Essentia TensorFlow models (MusiCNN / Discogs-EffNet) | genre (400 Discogs styles), mood, danceability, arousal/valence | AGPL library; MTG models CC BY-NC-SA 4.0, commercial license on request [verified] | CPU (TF) | essentia.js (AGPL) with TF.js/ONNX-converted models [unverified] |
| Discogs-EffNet embeddings | music embeddings used for classifiers | CC BY-NC-SA 4.0 family [verified] | CPU, light | Possibly via ONNX |
| Spotify audio features / analysis | danceability, energy, valence, tempo | Closed API | n/a | n/a |

**Spotify status (confirmed):** Spotify's developer blog (2024-11-27) deprecated Audio Features, Audio Analysis, Recommendations, Related Artists, and Featured Playlists. Apps in development mode without a pending extension, and any new app registered on or after that date, lose access. Extended-mode approval does not restore the endpoints. No official replacement was named [verified]. LICDJ cannot rely on Spotify features for new apps.

### Embeddings
| Model | License | Size | Notes |
|---|---|---|---|
| CLAP (LAION) music checkpoints | Conflicting: repo listing cc0-1.0; `laion/larger_clap_music` apache-2.0; a mirror says CC-BY-4.0 [verified conflict] | `larger_clap_music` is a Transformers model; `.pt` music checkpoints available | Text-to-music retrieval is its strength; CPU feasible for embedding a catalog offline; ONNX conversion likely |
| MuQ | Weights CC BY-NC 4.0 [verified] | 310M params [verified] | Non-commercial; not usable for LICDJ release |
| MERT (-v1-95M / -330M) | Not found in this run [gap] | 95M / 330M [verified] | Check the model card before use |
| MARBLE benchmark | Per-dataset commercial status in Table 1 [verified] | n/a | Use for evaluation, not as a model license |

### Recommendation for LICDJ
- Do not build mood/energy from Essentia or MuQ for a commercial product. Build energy from **your own features**: RMS loudness per section, spectral centroid, onset density, and low-band energy, all computable in JS. Derive "danceability" proxies from beat-grid regularity (beat-strength variance) and onset density, and label them as heuristics.
- For text-to-vibe search, use CLAP after confirming the checkpoint license, or ship a small hand-tagged vocabulary and cosine-match on CLAP embeddings.

Sources:
- https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api
- https://essentia.upf.edu/models.html
- https://github.com/tencent-ailab/MuQ (CC BY-NC 4.0 weights, per search summary)
- https://github.com/LAION-AI/CLAP
- https://huggingface.co/laion/larger_clap_music
- https://arxiv.org/pdf/2306.10548 (MARBLE)

---

## 7. Time-stretching and pitch-shifting

### Candidates
| Library | License | Web/WASM | Quality notes | Latency |
|---|---|---|---|---|
| **Signalsmith Stretch** | MIT [verified] | Yes: WASM + AudioWorklet, npm `signalsmith-stretch` v1.3.2 with UMD and ESM [verified] | Good for modest stretch (0.75x-1.5x); pitch shift several octaves; formant handling less sharp than PSOLA [verified] | Input/output latency reported separately; no web numbers given [gap] |
| Rubber Band (libRubberBand) | GPL v2+ or commercial [verified] | `rubberband-wasm` exists [verified existence]; inherits GPL, must confirm [unverified] | Often top quality for music; higher CPU | Higher |
| SoundTouch | LGPL-2.1 [verified via npm] | `@soundtouchjs/audio-worklet` (LGPL-2.1), `@soundtouchjs/core` (TypeScript) [verified]; the older `soundtouchjs` is 0.2.x | Classic WSOLA-style; artifacts at large ratios; fine for tempo nudges | Low |
| Elastique (Zplane) | Commercial only [background knowledge, unverified] | Not open | Commercial DJ standard | n/a |
| Phase vocoder (DIY) | your code | Yes | Transient smearing without phase locking [background] | Depends |

### Recommendation for LICDJ
- **Default: Signalsmith Stretch** (MIT, WASM/AudioWorklet, fits the browser pipeline and a commercial product without copyleft concerns).
- **Quality fallback for hard tempo changes:** Rubber Band, only with a commercial license, or on the server under GPL terms if LICDJ does not distribute the binary.
- Keep SoundTouch only if its LGPL obligations (relinkable library in the bundle) can be met; the JS-specific LGPL reading is contested (see the soundtouchjs README caveat in the search results).

Sources:
- https://github.com/Signalsmith-Audio/signalsmith-stretch
- https://npmjs.com/package/signalsmith-stretch
- https://breakfastquay.com/rubberband/license.html
- https://www.npmjs.com/package/soundtouchjs
- https://npmjs.com/package/@soundtouchjs/audio-worklet

---

## 8. Loudness normalization and EQ

### Loudness (EBU R128 / ITU-R BS.1770-4)
- **pyloudnorm** (csteinmetz1): Python implementation of BS.1770-4 with a Meter class and loudness range (EBU Tech 3342) [verified]; MIT per third-party listings [unverified against LICENSE]. Server-side mastering and analysis.
- **libebur128** (jiixyj): C library, MIT [verified via listing]. Good for compiling to WASM. Rust port `ebur128` also MIT.
- **Browser:** No WebAudio BS.1770 implementation was found in this run [gap]. The algorithm is small: two K-weighting biquads, 400 ms blocks with 75% overlap, and two-stage gating. Implement it in an AudioWorklet (roughly 200-300 lines) or compile libebur128 to WASM. Both are MIT-compatible.
- LICDJ practical use: normalize each track to a target integrated LUFS (for example -14 LUFS) at load time, then ride gain during crossfades. Use true-peak limiting (BS.1770 true-peak, 4x oversampling) to avoid clipping on the output bus.

### EQ and filters
- Web Audio API `BiquadFilterNode` covers low-shelf, high-shelf, peaking, low-pass, high-pass, and all-pass. It is native, zero-dependency, and sufficient for DJ-style EQ kills and filter sweeps [background knowledge, standard API].
- For a 3-band DJ EQ with isolator-style kills, use cascaded biquads; no external DSP license is needed.

Sources:
- https://github.com/csteinmetz1/pyloudnorm
- https://github.com/jiixyj/libebur128
- https://github.com/nonull/libebur128 (fork listing)
- https://www.itu.int/rec/R-REC-BS.1770 (standard, background)
- https://tech.ebu.ch/publications/ebu_r128 (background)

---

## 9. Audio identification and dedup

- **Chromaprint** (AcoustID): fingerprinting library. Source is MIT, but it bundles parts of FFmpeg under LGPL-2.1, so distributions treat the library as LGPL-2.1 [verified via packagers]. `fpcalc` is the recommended CLI. If built with FFTW (GPL), the binary becomes GPL [verified]. Build with KissFFT (BSD-3) for a permissive binary [verified].
- **AcoustID lookup** requires a free API key from the AcoustID service; check its terms for commercial use [unverified].
- **Browser:** No mainstream browser build verified. Chromaprint is C; WASM compile is feasible but unverified. Alternatively, compute a simple chroma-based hash in JS for dedup of user uploads and rely on fingerprint lookups server-side.
- **Recommended:** Server-side `fpcalc` (built with KissFFT) for dedup and metadata; skip browser fingerprinting.

Sources:
- https://github.com/acoustid/chromaprint
- https://github.com/acoustid/chromaprint/blob/master/README.md
- https://sources.debian.org/src/chromaprint/1.6.0-2/debian/copyright

---

## Stack recommendation (one line per item)

1. Beats/downbeats: Beat This! (MIT); verify weights license; ONNX/WebGPU port exists.
2. Structure: All-In-One (MIT code) offline on server or precompute; add rule-based drop/breakdown detection.
3. Key: own chroma + Krumhansl-Schmuckler in JS; avoid Essentia (AGPL, NC models).
4. Stems: HT-Demucs `htdemucs_ft` via ONNX/WebGPU in browser; BS-RoFormer on server after license check.
5. Lyrics: LRCLIB synced lyrics first, then Whisper + wav2vec2 forced alignment on server; check lyric text terms.
6. Mood/embeddings: own energy/danceability heuristics; CLAP only after checkpoint license resolved; avoid MuQ and Spotify features.
7. Time-stretch: Signalsmith Stretch (MIT, WASM/AudioWorklet); Rubber Band only with commercial license.
8. Loudness: BS.1770-4 K-weighting + gating in an AudioWorklet (or libebur128 WASM); native BiquadFilterNode for EQ.
9. Fingerprinting: fpcalc server-side built with KissFFT; no browser fingerprinting.

## Gaps and unverified items (do not ship on these without checking)

- Beat This! exact per-dataset F1 table and browser ONNX output quality.
- BeatNet and madmom accuracy numbers, and BeatNet code license.
- All-In-One and Harmonix training-data license, and any published F-measure.
- Key-detection accuracy for Essentia (conflicting sources) and any chord-recognition benchmark from 2025.
- Demucs and BS-RoFormer GPU vs. CPU runtime on LICDJ-class hardware; none gathered.
- Browser Demucs performance claims (single author).
- MERT license; MuQ code license.
- LAION CLAP checkpoint license conflict.
- WhisperX word-timing accuracy on singing; no benchmark found.
- LRCLIB lyric-text terms; Musixmatch terms.
- Rubber Band `rubberband-wasm` license; `soundtouchjs` JS-LGPL reading.
- Browser WASM ports for BS.1770 loudness and Chromaprint.
- Elastique terms (background knowledge, not searched).

Search coverage note: this run used web search on each topic and fetched the All-In-One README, the Beat This! arXiv abstract (abstract only, no tables), and the Signalsmith Stretch README. Most numbers are from search-result summaries, not from reading full papers. Re-check any number before quoting it externally.
