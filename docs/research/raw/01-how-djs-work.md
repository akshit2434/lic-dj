# How real DJs and DJ software work: sourcing to playback

Research notes for LICDJ. Sources are inline. Items marked (unverified) rest on a single weak source, a forum post, or my general knowledge without a fetched citation. Search snapshot date: December 2026.

## 1. Where DJs get music

**Local files.** Pro DJs mostly play local files. Common formats are MP3, AAC/M4A, WAV, FLAC and AIFF. Rekordbox and Serato both import these directly (see rekordbox 7.2.8 manual, https://cdn.rekordbox.com/files/20251202174516/rekordbox7.2.8_manual_EN.pdf). Files are usually bought or downloaded, then analysed into the library.

**Record pools.** Subscription services supply clean intros, extended mixes, edits and acapellas/instrumentals.
- BPM Supreme: about $19–29/month per the DigitalDJTips review (https://www.digitaldjtips.com/reviews/bpm-supreme-record-pool/). Prices vary across guides (one lists $19.99–$39.99), so verify.
- DJcity and ZIPDJ are the other major pools. ZIPDJ is described as having the largest electronic catalogue (https://digitaldjpool.com/blog/where-do-djs-get-their-music/, https://www.digitaldjtips.com/best-dj-download-pools/).
- One review says DJcity licences cover only promotion of new music (single source, possibly dated). Pool licence scope for personal versus public performance is not verified; read each pool's terms.

**Stores.** Beatport and Beatsource are the main electronic-music stores. Beatport says it is carrying Beatsource metadata (cue points, beatgrids) into Serato, rekordbox and VirtualDJ, and a DigitalDJTips piece reports Beatsource is merging into Beatport (https://www.digitaldjtips.com/beatport-beatsource-merge/, https://www.digitaldjtips.com/?p=2797404). Treat the merge as reported, not confirmed.

**Streaming inside DJ software (as of 2025–2026).**
- Serato DJ Pro lists Apple Music, Beatport, Beatsource, SoundCloud, Spotify and TIDAL (https://serato.com/dj/pro/music-streaming). One third-party guide says Spotify is not available in Serato DJ Lite (unverified).
- rekordbox: third-party guides list Apple Music, Beatport, Beatsource, TIDAL, SoundCloud and Spotify. Streamed tracks cannot be recorded or exported to USB (third-party guide; the exact service list is unverified against rekordbox's own pages).
- djay (Algoriddim): Spotify, Apple Music, TIDAL, SoundCloud, Beatport and Beatsource (https://help.algoriddim.com/hc/en-us/articles/360012493060-What-streaming-service-options-are-available-in-djay). TIDAL needs a subscription with the DJ add-on; Beatport/Beatsource needs an Advanced or Professional djay tier.
- Traktor: Beatport and Beatsource; no official Apple Music or TIDAL support per one source (unverified).
- Apple Music: reported as integrated with rekordbox, Serato and Engine DJ in March 2025 with no extra fee (https://www.musicradar.com/music-tech/dj-gear/dj-with-apple-music; date unverified).

**Spotify's return.** Spotify was removed from DJ software around 2020 (MusicRadar framed the return as "After 5 years", https://www.musicradar.com/music-tech/dj-software/after-5-years-spotify-streaming-returns-to-dj-software-but-theres-a-catch). On 24 September 2025 Spotify announced Premium users can access their libraries and playlists in rekordbox, Serato and djay across 51 markets (https://newsroom.spotify.com/2025-09-24/dj-software-integration-premium). Constraints reported by MusicRadar: no offline storage of streamed tracks, and streamed Spotify tracks are not compatible with Serato Stems. In rekordbox, streaming works in Performance mode only. Spotify's newsroom reports a later extension (11 Dec 2025) to mobile rekordbox and djay (https://newsroom.spotify.com/tag/dj-software-integration).

**Live requests the DJ does not own.** Practical options, based on the streaming constraints above:
- Stream the track from an integrated service, if the service is in the DJ app and the DJ has a subscription. The track is not analysed for stems and cannot be exported.
- Buy and download it on the spot from Beatport, Beatsource, Bandcamp or similar, then analyse it. This is how most working DJs handle a request they can't stream.
- Use a pool track already in the library. Pools are the main tool for requests that need an edit.
- Use a cue-and-drop from a pre-analysed library. Analysis is the bottleneck, not playback.

## 2. Track preparation and library analysis

Each track is analysed once, then the results are stored with the track or in the library database.

**What the software computes (typical set):**
- BPM and beatgrid. Beatgrid is the set of detected beats and downbeats. Software aligns it to the first downbeat. Manual correction is common for live and non-quantised tracks (unverified details; general practice).
- Musical key. Shown in Camelot or Open Key notation in most apps (general practice; not verified against a fetched source here).
- Waveform: full-track overview and scrolling detail. Frequency-coloured waveforms show low, mid and high bands in colour (general practice; the Serato Stems page describes its coloured waveforms changing when separation is triggered, https://serato.com/dj/pro/stems).
- Cue points, hot cues, memory cues and loops. Stored per track.
- Phrase analysis. rekordbox classifies tracks into HIGH / MID / LOW moods based on tempo, rhythm, kick and sound density, then detects phrases. Phrase types in the lighting guide are Intro, Up, Down, Chorus, Bridge, Verse and Outro. Only HIGH-mood tracks get UP/DOWN phrases (https://manuals.plus/rekordbox/alphatheta-phrase-analysis-manual; mood details from a Pioneer forum reply, https://forums.pioneerdj.com/hc/en-us/community/posts/360000012063/comments/360000018943). Phrase results can be cleared and edited by the user; clearing removes all results except Intro (https://thediscdjstore.com/blog/phrase-analysis.html, dated 2018; the newer manual wording is more granular).
- Analysis options in rekordbox 5 include [BPM / Grid], [KEY], [Phrase] and [Vocal] (manual excerpt via https://manualmachine.com/pioneerdj/rekordbox/20580210-operation-manual; version differences likely).
- Rekordbox cloud analysis advertises BPM/Grid/Key/Phrase (https://rekordbox.com/en/feature/djing/).

**Where it is stored.**
- rekordbox: local database (master.db, SQLite in rekordbox 6/7) plus XML export for other software. Specific file names and XML schema not verified in this session.
- Serato: analysis stored in file tags (ID3 / MP4 atoms) and in Serato library crates. Not verified in this session.
- Engine DJ and Traktor keep their own databases (unverified).
- The practical point for LICDJ: analysis data is app-specific. A web app would store its own per-track record (BPM, beatgrid offset, key, cue times, phrase boundaries) in its own database.

## 3. Stems: real-time vs. pre-computed

**Serato Stems.** Added in Serato DJ Pro 3.0 and Lite 3.0, free in both (https://serato.com/dj/pro/stems). Serato calls its technology "Serato Audio Research" and describes machine learning. A DigitalDJTips report says Serato creates four stem files per track in the background, so the software does not need heavy real-time processing (https://www.digitaldjtips.com/?p=2774937). The stems are not separately accessible to the user, per that article. Latency and model architecture are not published (unverified).

**rekordbox Stems.** Stem separation arrived in rekordbox 7.2.8 with 4-stem separation (vocal / drums / bass / other) and a cloud set-up wizard (https://www.digitaldjtips.com/?p=2794977). Settings are under Preferences, Controller, Deck, in Performance mode (one vendor blog, unverified). A rekordbox FAQ references a STEMS analysis process. Reports: stutters on low-spec machines when separation runs, and brief audio dropouts while new tracks analyse (unverified, forum-sourced). Stems and streaming do not mix: streamed Spotify tracks are not compatible with Serato Stems (MusicRadar, link above).

**VirtualDJ Stems 2.0.** VirtualDJ 2023 introduced Stems 2.0 (https://www.musictech.com/news/gear/virtualdj-2023-software-stem-separation-stems-2-0/). The manual says modern Nvidia cards and Apple Silicon run high-quality separation on the GPU in real time; without a high-end GPU, the manual advises against real-time high-quality separation during live use (https://www.virtualdj.com/manuals/virtualdj/interface/stems2/index.html). A faster lower-quality mode exists (manual / help page). Forum-reported speeds (not official): about one minute of track in 5 seconds on RTX, about 15 seconds on CPU only (https://virtualdj.com/forums/249163/VirtualDJ_Technical_Support/VirtualDJ_2023_%26_Stems_2.0_-_FAQ.html). Users also report fallback to CPU on supported cards.

**djay Neural Mix and Traktor.** Not researched in this session. Neural Mix is djay's stem feature (unverified details). Traktor stem handling (Stems 2.0 / "Stems" in Traktor Pro 3 / 4) not verified.

**Models.** No DJ software in these sources publishes its model architecture. Open-source references widely used in the field are Demucs (Meta) and Spleeter (Deezer); whether any commercial DJ app uses them is unverified. Treat any claim of a specific model as unverified.

**Quality, latency and CPU tradeoffs.**
- Pre-computed (Serato, rekordbox): no live latency concern, slower to first use, storage needed per track.
- Real-time (VirtualDJ on GPU): zero prep, depends on hardware, risks dropouts under load.
- Stem quality is a known problem: bleed between vocal and other stems, and artifacts on cymbals and hi-hats. The DJ.Studio benchmark (https://dj.studio/blog/stem-separation-djs-methods-benchmarks) compares methods; it is a vendor blog, so weigh it accordingly.

**Acapellas and instrumentals from pools.** Pools (BPM Supreme, DJcity, ZIPDJ) distribute acapella and instrumental edits made by the label or edit producer. These are cleaner than separated stems and carry the rights attached to the edit. Licence terms for redistribution are not verified.

## 4. Mixing workflow in practice

- **Pitch fader and tempo sync.** A pitch fader changes playback speed (typically ±6–8% on standard decks, wider range optional; unverified figure). Sync matches BPM and beat phase using the beatgrid.
- **Key lock (master tempo).** Changes tempo without changing pitch. Needed for harmonic mixing when BPM differs.
- **Three-band EQ.** Low, mid and high (kill switches are common). Used to bring one track's bass out while the other's kick is in.
- **Filters.** High/low pass sweeps, often a single knob per deck.
- **FX.** Echo, reverb, delay, flanger, filter and roll. Typically assigned to a beat-synced length.
- **Loops and cue juggling.** Hot cues and auto-loops. Used to extend intros or outros and to hold a section while the other track is brought in.
- **Mixer role.** Crossfader, channel faders, gain (trim), and the monitor/cue bus for headphone pre-listen. Software replicates this, and a controller provides the physical version.
- **Phrase-aware mixing.** Modern software (rekordbox phrase data, Serato and Engine equivalents) lets the DJ cue to phrase boundaries (e.g. outro to intro). This is the basis for an automated mixer like LICDJ's: align the beatgrid, align phrase boundaries, then EQ-swap bass.

## 5. Legal and licensing

**Live mixes on public platforms.**
- Mixcloud: its own licensing claim is a blanket licensing deal with music publishers, marketed as Mixcloud Live (https://www.mixcloud.com/blog/2024/03/28/how-to-live-stream-music-without-copyright-takedown-issues). This is self-reported. Mixcloud Live requires a PRO membership, reported at £9/month (via a DJ review; unverified). Mixcloud does not archive live video (same sources).
- SoundCloud: a Creative Commons licence on a track does not clear it inside someone else's mix; the original rights holder still owns that part (https://help.soundcloud.com/hc/en-us/articles/115003447327).
- YouTube: has agreements with major labels and publishers, but Content ID claims and monetisation rules still apply (sources describe it as a gray area; unverified in detail).
- Twitch: not researched in this session.
- DMCA: a takedown notice from a rights holder triggers removal. A platform's safe-harbour depends on handling notices; not researched in detail here.
- Public performance: PRO organisations (ASCAP, BMI, SESAC, GMR, SoundExchange for recordings) license public performance. Venues often hold the licence; an online broadcaster usually does not (unverified; jurisdiction-specific).

**What is realistic for LICDJ.**
- **User-provided files.** The user owns the files. Playback is private, which is the lowest legal risk. Processing (beatgrid, key, stems) on the user's own copy is also a lower-risk basis, but the output (a mix) is still a derivative use if shared publicly.
- **YouTube embeds.** YouTube's embed player is the route to playback. Its Terms restrict downloading and audio extraction, and the player cannot be sent into a mixing engine. Mixing YouTube audio to a stream is the risky path. Not verified against current YouTube Terms in this session.
- **Spotify Web Playback SDK.** Spotify's developer terms prohibit DJ-style mixing and overlapping of Spotify content with other audio (https://developer.spotify.com/documentation/web-playback-sdk and the Developer Policy, https://developer.spotify.com/business/documentation/policy.md). The SDK is a client-side Spotify Connect device, requires Premium, and does not expose the audio stream for processing. The SDK is not permitted in commercial projects without written approval. Beat-matching or crossfading Spotify audio is therefore not allowed under this policy (inference from the policy text; not legal advice).
- **Audius API.** Free, public, with a stream endpoint and an SDK (https://docs.audius.org, https://docs.audius.org/developers/api/stream-track). Licence per track is not verified; Audius content rights sit with each uploader.
- **Jamendo.** Creative Commons catalogue. Licences differ by track: some allow commercial use, some do not (CC-BY-NC-ND excludes commercial use), some require share-alike. The API terms page is dated 2013 in the snippet and should be re-read; commercial apps need a Jamendo licensing agreement (https://devportal.jamendo.com/api_terms_of_use, https://licensing.jamendo.com/en/legal/termsofuse). Per-API rate limits: one aggregator claims 35,000 requests per month for non-commercial apps (unverified).
- **SoundCloud API.** Access is gated. A May 2026 SoundCloud developer blog post says self-serve keys are available to Artist-Pro subscribers, after a period when new app registration was effectively closed (https://developers.soundcloud.com/blog/vibe-coding-ai-agent-docs-self-serve-api-keys). Terms bar ripping or copying User Content and bar access to SoundCloud Go-only content (https://developers.soundcloud.com/policies). Streaming to a mixing engine is not clearly permitted; check the current terms.
- **Free Music Archive.** Not researched in this session; the search returned nothing usable.

**Honest constraints.**
1. Any commercial or public DJ-style product on copyrighted catalogue needs label and publisher licences (and PRO licences for public performance). A web app cannot get those from a hobby project.
2. The major streaming APIs (Spotify, SoundCloud) forbid mixing or extraction in their terms. Building on their audio is off the table.
3. The legal path that works without deals is catalogue-based: Audius, Jamendo, Free Music Archive, Internet Archive, and user-uploaded files. Confirm licence per track.
4. A "meme audio drop" or clip inserted into a public mix is a separate rights question from the base track. Treat every clip as needing its own licence or a CC or public-domain source.

## Open questions for follow-up

- Exact rekordbox and Serato analysis storage formats (rekordbox master.db schema; Serato tag fields).
- Whether any commercial DJ app uses a named open-source stem model.
- Current YouTube Terms on audio processing and embedding.
- Free Music Archive API status.
- Current Spotify Developer Terms version (two conflicting version labels seen: v10 May 2025, and a "v11" dated January 2027, which is inconsistent with today's date).

## Sources

- https://cdn.rekordbox.com/files/20251202174516/rekordbox7.2.8_manual_EN.pdf
- https://serato.com/dj/pro/music-streaming
- https://serato.com/dj/pro/stems
- https://help.algoriddim.com/hc/en-us/articles/360012493060-What-streaming-service-options-are-available-in-djay
- https://newsroom.spotify.com/2025-09-24/dj-software-integration-premium
- https://www.musicradar.com/music-tech/dj-software/after-5-years-spotify-streaming-returns-to-dj-software-but-theres-a-catch
- https://www.musicradar.com/music-tech/dj-gear/dj-with-apple-music
- https://www.digitaldjtips.com/?p=2774937
- https://www.digitaldjtips.com/?p=2794977
- https://www.musictech.com/news/gear/virtualdj-2023-software-stem-separation-stems-2-0/
- https://www.virtualdj.com/manuals/virtualdj/interface/stems2/index.html
- https://virtualdj.com/forums/249163/VirtualDJ_Technical_Support/VirtualDJ_2023_%26_Stems_2.0_-_FAQ.html
- https://dj.studio/blog/stem-separation-djs-methods-benchmarks
- https://rekordbox.com/en/feature/djing/
- https://manuals.plus/rekordbox/alphatheta-phrase-analysis-manual
- https://thediscdjstore.com/blog/phrase-analysis.html
- https://manualmachine.com/pioneerdj/rekordbox/20580210-operation-manual
- https://digitaldjpool.com/blog/where-do-djs-get-their-music/
- https://www.digitaldjtips.com/best-dj-download-pools/
- https://www.digitaldjtips.com/reviews/bpm-supreme-record-pool/
- https://www.digitaldjtips.com/beatport-beatsource-merge/
- https://www.mixcloud.com/blog/2024/03/28/how-to-live-stream-music-without-copyright-takedown-issues
- https://help.soundcloud.com/hc/en-us/articles/115003447327
- https://developer.spotify.com/documentation/web-playback-sdk
- https://developer.spotify.com/business/documentation/policy.md
- https://docs.audius.org/developers/api/stream-track
- https://devportal.jamendo.com/api_terms_of_use
- https://licensing.jamendo.com/en/legal/termsofuse
- https://developers.soundcloud.com/blog/vibe-coding-ai-agent-docs-self-serve-api-keys
- https://developers.soundcloud.com/policies
