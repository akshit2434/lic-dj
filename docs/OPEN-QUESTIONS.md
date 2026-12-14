# Open Questions (founder decisions)

Each item: the question, what it affects, my recommendation. The recommendations assume the founder is the only user for now.

## 1. Personal-only, or public/commercial? (decides almost everything)

Affects: sourcing, which models you may use, whether rooms exist, legal exposure, infrastructure.

- **Personal/local** (recommended default): own machine, own library. Non-commercial weights are usable (best-quality tools), no hosting cost, no rights-holder in the loop as long as nothing is distributed or broadcast.
- **Public/commercial**: needs licensed catalog or CC-only catalog, licence-safe weights, performance licences for rooms/streams, legal review.

**Recommendation: build local-first for at least Phases 0-5 of the [ROADMAP](./ROADMAP.md).** Keep the `mode` flag and `SourceAdapter` boundary so going public later is a swap, not a rewrite ([ARCHITECTURE s6](./ARCHITECTURE.md)). Decide public only after the mix quality is proven, since quality is the product and the legal cost is large.

## 2. Music source

Options: (a) own files/purchases; (b) tracks downloaded with yt-dlp/spotDL-style tools; (c) CC catalogs (Audius, Jamendo); (d) licensed B2B catalog.

- Streaming embeds/SDKs cannot be mixed: Spotify's Developer Policy III.7 forbids mixing/overlap (verified); Spotify/Apple streams are DRM-wrapped; the YouTube player doesn't expose audio.
- (b) violates the platforms' ToS and is not legally clean; for private, non-distributed use the practical risk is low. It is your call; keep it behind the `Importer` so no hosted build ever includes it. Quality caveat: YouTube-sourced audio is lossy; stems and beat tracking are slightly worse; Prefer (a) when you can.

**Recommendation:** (a)+(b) for personal mode. (c) as a demo catalogue for public previews. (d) only with a business case. Before relying on Audius: its sample API response showed `license: null`, `is_downloadable: false`; read its API Terms/Open Music License (July 2025).

## 3. Desktop-first or web-first?

Web Audio gives enough for the engine; iOS Safari background audio/context bugs make mobile a controller/listener at most (raw/05 s1). Local mode with a Next.js app in Chrome/Edge on the founder's computer is enough.

**Recommendation:** desktop browser first, localhost. Consider a Tauri shell after Phase 5 for local file access and stable output device.

## 4. Single listener or rooms first?

Rooms add clock sync, voting, fairness, hosting, and licensing exposure. The value (mix quality, set brain, lyric/meme play) is fully testable with one listener.

**Recommendation:** single listener first; "rooms" in v1 means a local queue with pins/likes. Prototype a 3-device room only at Phase 6.

## 5. GPU budget

- Local GPU/Apple Silicon: free, speed varies (CPU-only is minutes per song). Analysing a few hundred tracks overnight is fine.
- Cloud (Modal-like): my unmeasured estimate $0.02-0.06 per song (raw/05 s4); 1,000 songs about $20-60.

**Recommendation:** use the local machine; budget $50-100 cloud for batch analysis of a big library or for benchmarking models. Measure per-song cost in Phase 1 and replace the estimate.

## 6. Which genres matter most?

Defaults in TRANSITION-ENGINE are from house/pop pedagogy; Bollywood, hip-hop, Afrobeats, DnB rules are gaps in the research (raw/03 open gaps). The first target genre determines which techniques you tune.

**Recommendation:** pick 1-2 genres you listen to most (e.g. Bollywood-pop + house/EDM) and build the golden set from them; keep other genres on `echoOut`/short blend defaults.

## 7. Model choices in personal mode

Non-commercial weights are allowed. Question is which wins on quality. **Recommendation:** run bake-offs on 20 of your tracks in Phase 1 for stems (BS-RoFormer vs htdemucs_ft), beats (Beat This! vs madmom), key (Essentia vs chroma/KS); keep results in a bake-off table.

## 8. LLM role and cost

**Recommendation:** LLM only for chooser/narrator/request parsing with a 1.5 s timeout and caching; validate "no difference vs deterministic" in Phase 3 before committing to ongoing cost.

## 9. Meme library

Curate yourself; decide on tone (clean vs chaotic), language (Hinglish/Bollywood clips?), and explicit-content tolerance. For personal use, licensing is a personal-risk call; for public, per-file licences only.

**Recommendation:** start with 100 clips, a "subtle" default, and a host toggle.

## 10. Open facts I could not verify (decide whether they matter)

- htdemucs and All-In-One weight licences (only matters if public).
- LRCLIB lyric-text terms (only matters if lyrics are shown/distributed publicly).
- Audius stream endpoint details and Open Music License text.
- Superpowered/PartyKit status (not in the recommended stack).

## If this ever goes public: checklist

1. Pass a legal review of the activity (transforming and playing copyrighted audio to others).
2. Remove the `Importer`; pick sourcing: licensed catalog contract that allows stretch/stems, or CC-only.
3. Swap non-commercial weights for licence-safe ones (see ARCHITECTURE s4); audit each.
4. Rooms/broadcast: obtain performance/streaming licences or a catalog partner that has them.
5. Add attribution UI, takedown process, and per-track licence enforcement in the planner.
6. Re-check Spotify/YouTube/SoundCloud terms at that time; they change often.
