# 00 - Synthesis: how DJing actually works and how LICDJ will do it

Status: lead-researcher synthesis, 2026-12-14. Built on the five raw notes in [`raw/`](./raw/) plus a fact-check pass (section 8). Not legal advice.

Reading order: this file, then [`../ARCHITECTURE.md`](../plan/ARCHITECTURE.md), then [`../TRANSITION-ENGINE.md`](../plan/TRANSITION-ENGINE.md) (the core).

---

## 1. Founder's questions, answered directly

### Do DJs have all songs downloaded?

Mostly yes. Working DJs play **local files** (MP3/AAC/WAV/FLAC/AIFF) that they bought (Beatport, Beatsource, Bandcamp) or pulled from **record pools** (BPM Supreme, DJcity, ZIPDJ; roughly $20-40/month), which also supply DJ-friendly edits: long intros/outros, acapellas, instrumentals. See [raw/01 s1](./raw/01-how-djs-work.md).

Streaming inside DJ software exists but is a second-class path:
- Spotify Premium libraries came back to rekordbox, Serato and djay on **2025-09-24** (51 markets), mobile rekordbox/djay on 2025-12-11, and VirtualDJ/Cross DJ/Edjing on 2026-09-15 (verified on Spotify's newsroom). Streamed tracks: no offline copy, not exportable, **not compatible with Serato Stems** (MusicRadar via raw/01).
- Apple Music, TIDAL, SoundCloud Go+, Beatport/Beatsource streaming exist in various apps with similar limits.
- For a request the DJ does not own, the real-world answer is "buy it on the spot, let the software analyse it, then play it." Analysis, not playback, is the bottleneck.

Implication: **a good mix needs the audio bytes locally (to stretch, EQ, loop, separate)**. Any source that only gives you an opaque DRM player cannot be mixed. That single fact drives the sourcing strategy (section 6).

### Is music stored as plain audio or decomposed?

Plain compressed audio plus a **sidecar of analysis metadata**. The file on disk is an ordinary MP3/FLAC. The "decomposition" is data about the file, kept in the app's database or in file tags:
- BPM + **beatgrid** (beat and downbeat positions), musical key (Camelot/Open Key), waveform/overview, cue points, loops, and in rekordbox **phrase analysis** (Intro/Up/Down/Chorus/Bridge/Verse/Outro labels from a HIGH/MID/LOW mood classifier). rekordbox keeps a local SQLite `master.db` + XML export; Serato writes into file tags and crates. Formats are app-specific (raw/01 s2).
- Stems are a separate, derived layer (below). The one exception is the **NI Stems** container (`.stem.mp4`: a normal MP4 with the mixdown plus four stem tracks), which ships pre-decomposed from the label/producer (raw/05 s4; byte-level detail unverified).

LICDJ should copy this model exactly: keep source audio opaque, store a versioned `TrackAnalysis` JSON next to it (see ARCHITECTURE s3).

### How do DJ apps analyse tracks?

One-time background analysis on import, results cached. Typical outputs: BPM, beatgrid aligned to first downbeat, key, waveform (often frequency-coloured), energy/"mood" class, phrase/section map, vocal-presence map (rekordbox has a `[Vocal]` analysis option), and optionally stems. Algorithms are not public in detail. Mixed In Key's 1-10 Energy Level is content-based (hi-hats, white noise etc.) with an unpublished formula (raw/03 s5). Beatgrid errors (half/double-time, drifting live recordings) are common and DJs fix them manually, so **LICDJ must carry a confidence score and a manual-fix path**.

### How are stems made: precomputed or realtime?

Both exist; the trend and the safe choice is **precomputed**.
- **Serato Stems** (DJ Pro 3.0, free): generates four stem files per track in the background, so playback needs no heavy compute (DigitalDJTips via raw/01 s3).
- **rekordbox 7.2.8**: 4-stem separation with a cloud set-up wizard; users report stutters on weak machines while separating.
- **VirtualDJ Stems 2.0**: real-time separation on a modern Nvidia GPU or Apple Silicon; the manual itself advises against high-quality real-time separation without a strong GPU. Forum figures: ~1 min of audio in ~5 s on RTX, ~15 s CPU-only (unofficial).
- **djay Neural Mix**: native stems, details unresearched.
- No DJ app publishes its model. Open models are Demucs (Meta) and BS/Mel-RoFormer families.

For LICDJ: separate **once, on a GPU worker, at ingest**; stream stems to the browser as Opus. Browser-side Demucs via ONNX Runtime Web + WebGPU exists (demucs-web, demucs-js, ~3x realtime on one author's GPU, unverified elsewhere) but is a download-heavy fallback, not the primary path.

### How could an algorithm decide where and how to transition?

Human DJs do this in four moves; each maps to a computable step (details in TRANSITION-ENGINE):
1. **Pick a compatible next track**: tempo within a few %, key on the Camelot wheel, energy in the intended direction, similar mood/genre, no vocal-vs-vocal collision. Pair score, formulas in TE s2.
2. **Find the exit and entry**: leave A at a phrase boundary where it is thin (outro, breakdown, vocal gap); enter B at its phrase "one" (intro start or the section after a break). Candidates are 8/16/32-bar phrase starts; scored by structure, vocal activity and energy. TE s3.
3. **Pick a technique** whose preconditions are met: long EQ bass-swap blend if tempo and key are close and both have instrumental room; echo-out or cut if not; stem swap if keys clash but drums can overlap; etc. TE s4.
4. **Execute with automation**: tempo-match (time-stretch), align beat phase, and move gain/EQ/filter/FX per beat on a script. TE s5.

The state of the art agrees on the shape: DJustify (arXiv 2610.33434, Oct 2026; verified to exist) has an LLM propose next track + cue points + technique, renders candidates, and an acoustic checker repairs failures; the authors attribute most of the gain over a cue baseline to **cue placement**. We use the same propose-verify-repair loop but with a deterministic candidate generator and LLM only as chooser and narrator (TE s8).

### What is realistic legally for music sourcing?

**Default assumption (founder decision): personal/local use only.** In that mode the practical path is your own library plus tracks downloaded locally with yt-dlp/spotDL-style tools (streams from Spotify/Apple are DRM-wrapped and can't be processed, so files are needed). That breaks platform ToS and is not legally clean, but private, non-distributed use on one's own machine is low practical risk; it is a personal-risk call and stays isolated behind an importer boundary. Non-commercial model weights are acceptable in this mode. Everything below about licences applies when the project goes public, with rooms/streaming being where licensing really bites.

(Not legal advice; see OPEN-QUESTIONS.)
- **Streaming-service audio is out.** Spotify's Developer Policy (III.7) says: "Do not permit any device or system to segue, mix, re-mix, or overlap any Spotify Content with any other audio content" (verified; the page shows an effective date of 7 Jan 2027, so confirm the in-force text, but the clause predates it per raw/01). The DJ-app integrations are bilateral partnerships, not something an API developer can replicate. YouTube's player does not expose audio and its terms bar download/extraction. Apple MusicKit and SoundCloud streams are DRM/ToS-gated.
- **User-owned files** are the lowest-risk path for a prototype or personal project: the user brings their library, stems/analysis stay private to them. It becomes legally murkier the moment you host copies, share stems across users, or broadcast the mix publicly.
- **Open/CC catalogs** (Audius, Jamendo, Free Music Archive, Internet Archive) are the only catalog you can mix without a deal, **per-track licence checked**: exclude NoDerivatives (a mix with stretch/stems is arguably an adaptation), honour NC if the project is commercial, credit artists. The breadth is thin (little mainstream or Bollywood).
- **A licensed B2B catalog** (Feed.fm, 7digital, Songtradr, Tuned Global, Epidemic Sound) is the only route to mainstream music in a commercial product, and it needs a contract that explicitly permits transformation (stretch/stems). Quote-based; unresearched here.
- **Public/streamed output** (rooms broadcasting a mix) additionally needs performance/sync-style licences; defer.
- **Meme/SFX clips** need their own clearance: Freesound per-file CC, Pixabay licence, generated SFX (ElevenLabs paid plan). Do not scrape MyInstants.

---

## 2. What the research says about quality

- Phrase discipline is most of what makes a mix feel human: changes land on 8/16/32-bar boundaries (djtechtools, djclass, raw/03 s1).
- Bass management is the second: never two basses at once except during the swap (raw/03 s4).
- Consumer automix (Apple AutoMix, Spotify Mix, djay) is judged "good FM radio simulator": it cuts intros/outros, time-stretches to force fits, offers on/off control only (raw/04 s1). LICDJ's differentiation: phrase-aware cues, stems, audience steering, explainability.
- Prior art has **no** product combining crowd-voted queue + automatic expressive transitions + lyric/meme play (raw/04 s5). Open ground, but also unvalidated demand.

## 3. Recommended direction in one paragraph

Precompute everything heavy on a Python GPU worker (stems, beats/downbeats, key, structure, lyric word timings, energy, embeddings, loudness) into a versioned `TrackAnalysis` JSON + Opus stems. Run a deterministic, explainable planner (compatibility scoring, phrase-aligned cue search, technique templates) that emits a **transition script** in a small beat-time DSL. A browser audio engine (Web Audio + AudioWorklet with Signalsmith Stretch) executes scripts with a lookahead scheduler on a per-deck, per-stem graph. A set brain does beam search over the queue under an energy-arc model and user requests, with an LLM only choosing among pre-validated candidates and writing the "why". Start with user-supplied files and CC catalogs; treat licensed catalog and public broadcast as later, separately funded decisions.

## 4. Biggest technical uncertainties (see ROADMAP for experiments)

1. Downbeat/phrase accuracy on non-EDM material (pop, Bollywood, hip-hop with live-ish feel). Everything depends on it.
2. Stem-separation artifacts audible in exposed transitions (acapella over instrumental).
3. Browser CPU/memory with 2 decks x 4 stems x live time-stretch; iOS Safari audio-context bugs.
4. Word-timing accuracy on sung vocals (+/-100-200 ms expected) limiting lyric play.
5. Weight licences for separation and structure models if the project becomes commercial.

## 5. Tool licence map (commercial-safe vs not)

| Need | Pick | Licence status after checking |
|---|---|---|
| Beats/downbeats | Beat This! (CPJKU) | Code and weights MIT, verified in README; training data partly copyrighted/CC, user must assess |
| Structure | All-In-One (mir-aidj) for dev; own novelty+energy segmenter for production | Code MIT; **weights licence not stated**; trained on Harmonix Set |
| Stems | htdemucs_ft (dev); BS-RoFormer checkpoints (eval) | Code MIT; **weights licence unclear/disputed**, see s8 |
| Key | Own chroma + Krumhansl/Temperley (librosa ISC) | Clean |
| Lyrics | LRCLIB first, WhisperX (BSD-2) + Whisper (MIT) fallback, forced alignment | LRCLIB data terms undocumented |
| Embeddings | CLAP `laion/larger_clap_music` | Apache-2.0 on its HF card |
| Time-stretch | Signalsmith Stretch (npm `signalsmith-stretch`) | MIT, verified |
| Loudness | pyloudnorm / libebur128 | MIT |
| Avoid for commercial | Essentia (AGPL + CC BY-NC-SA models), madmom weights (CC BY-NC-SA), MuQ (CC BY-NC), Spleeter weights (ambiguous), Rubber Band (GPL/commercial) | |

## 6. Sourcing decision, short form

| Phase | Sourcing | Why |
|---|---|---|
| 0-2 | Local files the developer owns | Fastest, no legal surface |
| 3-4 | + user uploads (private lockers), + Audius/Jamendo with licence filter | Real users, no label deals |
| 5+ | + licensed catalog only if there is a business case and budget | Mainstream music requires contracts |

## 7. Unresolved gaps in the raw notes (not filled here)

DnB/hip-hop/Afrobeats/Bollywood phrasing defaults, half-time mixing rules, dancehall/Indian-wedding call-and-response culture, MixesDB, per-song GPU timing. The defaults in TRANSITION-ENGINE are therefore marked as **tunable priors**, to be calibrated on a real eval set.

---

## 8. Verified corrections (fact-check pass)

Checked by fetching primary pages on 2026-12-14.

| Claim in raw notes | Status | Detail |
|---|---|---|
| DJustify arXiv:2610.33434 | **Confirmed real** | "DJustify: Reason-and-Verify DJ Planning for Pop Transitions and Story-Driven Sets", Hsu, Lin, Lai, Huang, Liu, Su, Yang; submitted 2026-10-24, cs.SD. Abstract matches raw/04 summary (LLM chooses track/cues/technique; acoustic checker; beat Mosaikbox, crossfade, cue baseline; story ablation; no measurable gap vs human DJ within a set; non-deterministic). |
| Spotify returned to DJ apps Sept 2025 | **Confirmed, with additions** | Announced 2025-09-24 for rekordbox, Serato, djay (51 markets, Premium required). Updated 2025-12-11 (mobile rekordbox/djay) and **2026-09-15 (VirtualDJ, Cross DJ, Edjing Mix)**; the later update is new to the raw notes. |
| Spotify policy forbids mixing/overlap | **Confirmed** | Developer Policy item III.7 quoted above; III.6 also bars synchronising recordings with visual media. Page displays effective date 7 Jan 2027 and no version label; treat as the current/upcoming text and re-read before relying on it. DJ-app deals are separate partnerships. |
| Beat This! weights licence | **Confirmed MIT** | README: "The code and the published model weights are released under the MIT license." Caveat in README: some training files are copyrighted/limited CC; users assess impact. Upgrades raw/02's "unverified". |
| htdemucs licence "MIT" | **Downgraded to disputed** | Demucs repo code is MIT (verified; repo archived 2025-01-01, fork adefossez/demucs). The repo does **not** state a licence for pretrained weights. Search shows the upstream README saying the weights' licence is unclear because MUSDB data was research-only, a Hugging Face discussion questioning the `license: mit` tag, and re-uploaders mostly echoing MIT. Treat weights as **research/non-commercial until resolved**; ask the maintainer or get counsel before a commercial launch. |
| All-In-One licence | **Code MIT, weights unstated** | README shows MIT for code; says models are trained on Harmonix Set with 8-fold CV; no weight/data licence given (TRAINING.md not read). Same risk class as above. |
| Signalsmith Stretch MIT + JS/WASM | **Confirmed** | LICENSE is MIT (c) Geraint Luff / Signalsmith Audio; README documents a Web Audio release in `web/` (WASM/AudioWorklet) published on npm as `signalsmith-stretch`. |
| Audius raw stream availability | **Partly confirmed, mostly unconfirmed** | Public API is free and returns track metadata; a sample trending track showed `is_streamable: true`, `is_downloadable: false`, `license: null`, no original-quality file (`is_original_available: false`), with a conflicting `access.download: true` flag. Docs page for the stream endpoint did not load its details here. Audius updated its ToS in July 2025 with new **API Terms and an Open Music License**, asks for an `app_name` parameter and artist credit, and tracks are API-accessible unless artists opt out (search summary; terms text not read). So: you get compressed streams (MP3-class), not lossless; licence is not machine-readable per track; **read the API Terms/OML before building**. |
| LRCLIB API terms | **Partly confirmed** | `lrclib.net/docs.md`: no API key required (optional app registration headers); required identifying User-Agent; rate limits roughly 45 req/min generic, 90 identified, up to 180/min registered client-side app, 429 with Retry-After and ban for ignoring it; `/api/get` by track+artist(+album+duration), `/api/search` max 20 results; publish endpoints are experimental. **No licence/terms for lyric data in the docs**, so keep lyric text private/internal (alignment use), do not redistribute, and check the site for terms before any public product. |
| Apple AutoMix behaviour | **Confirmed at high level; internals unpublished** | Press consistently: time-stretch + beat-matching, tempo and key analysis, not a plain crossfade; Apple's guide says it picks the best transition for the music, may trim silence, and falls back to simple crossfade when a complex transition is unsuitable. Sources disagree on "Apple Intelligence" (Mixmag yes, MacRumors no) and on local files/AirPlay behaviour. Apple publishes no technical detail. |
| CLAP licence conflict | **Resolved for one checkpoint** | `laion/larger_clap_music` HF card: Apache-2.0. Other checkpoints still unverified. |
| "Superpowered sunsetting", "PartyKit shut down Oct 2026" | **Not re-checked; treat as unreliable** | Superpowered flagged by its own pricing page (raw/05); PartyKit claim is a single low-quality source. We avoid both in the recommended stack. |
| arXiv IDs 2603.09187 (SDR table) and 2609.32396 (FA-Bench) | **Not re-checked** | IDs are date-consistent with Dec 2026, but raw/02 itself marks them secondary. Re-read before quoting SDR/word-timing numbers. |
| Raw/04 "Not found: DJ.Studio as AI DJ product" | **Contradicted in raw/01-03** | DJ.Studio is cited as a vendor blog on stems and transitions (it exists as DJ-mix software). Treat raw/04's note as a search miss. |

Other defaults in raw/03 tagged [U] (BPM delta thresholds, bars per technique, banger frequency) are **priors, not facts**; they are carried into TRANSITION-ENGINE as tunable parameters.
