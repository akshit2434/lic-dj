# 04 - Prior Art: Automatic DJ Systems, Products, Research

Scope: commercial automix products, academic work, open-source projects, datasets, and lessons for LICDJ.
Search date context: December 2026. Items marked **[unverified]** were not confirmed from a primary source in this pass.

## 1. Commercial products

### Apple Music AutoMix (iOS 26 / iPadOS 26 / macOS Tahoe / visionOS 26, June 2025)
- Transitions one song into the next as the current track ends. Reviews describe it as time-stretching plus beat matching, and analysing tempo and key. [9to5Mac: https://9to5mac.com/2025/06/16/automix-apple-music-ios-26/] [MacRumors: https://www.macrumors.com/2025/06/12/ios-26-automix-apple-music/] [iGeeks: https://www.igeeksblog.com/apple-music-automix-in-ios-26/]
- Works on Apple Music catalog content; albums and some genres play without transitions. On by default. [Apple support, via search: https://support.apple.com/guide/iphone/aside/iphcba31c44b/ios]
- Quality verdicts: AppleInsider calls it "a good FM radio simulator", not a house DJ. [https://appleinsider.com/articles/25/06/10/apples-automix-in-macos-26-isnt-a-house-dj-but-is-a-good-fm-radio-simulator] iGeeks says it does not aim to replace DJ software and will not match hand-picked transitions.
- Applesfera (Spanish, ~8 months later) calls it "one of the best things in iOS 26... and also one of the worst." Strengths it names: works for energetic genres (reggaeton, dance), background listening, removes silences. Weaknesses: harms album/narrative listening, cuts epic endings and intros, can time-stretch or skip material to force transitions, no meaningful user control beyond on/off (Fade option exists as the alternative). [https://www.applesfera.com/ios/automix-apple-music-ocho-meses-despues-mejor-ios-26-tambien-peor] (Read via WebFetch summary; verify quotes against the original.)
- Gap vs human DJs (reviewer consensus): no phrase-aware intent, no user curation of the transition, transitions sometimes destroy song structure, cannot be steered live.

### Spotify Mix (Premium, beta Aug 2025, broad rollout later)
- Not an AI DJ and not live. Premium users set transitions inside playlists they create: Auto (AI-generated) or Custom (Fade, Rise, Blend presets; EQ, volume, effects). Shows BPM and key; suggests similar-tempo, compatible-Camelot songs. [TechCrunch 2025-08-19: https://techcrunch.com/2025/08/19/spotifys-latest-feature-lets-you-add-your-own-transitions-to-playlists] [Spotify Newsroom tag: https://newsroom.spotify.com/tag/playlist-mixing] [Tom's Guide: https://www.tomsguide.com/entertainment/music-streaming/spotifys-new-mixing-feature-lets-you-dj-your-own-playlists-heres-how-it-works]
- Premium library also feeds rekordbox, Serato, djay for live mixing (desktop; mobile added Dec 11, 2025 per search summary) [unverified date]. Source: Spotify newsroom summary via search results.
- Lesson: "pre-baked transition per pair" is a product-safe model; it avoids real-time failure.

### djay (Algoriddim) - Automix / Automix AI / TrackSense
- djay Pro 2 (Dec 2017) introduced AI automix: scans current and upcoming track to pick outro/intro overlap. Early reviews: works on simple 4/4 techno, falters on complex or orchestrated tracks; starts to falter outside dance music. [Engadget 2017: https://www.engadget.com/2017/12/12/algoriddims-djay-pro-2-adds-ai-for-dj-cruise-control/] [MacRumors hands-on: https://www.macrumors.com/2017/12/12/djay-pro-2-mac-launch/]
- 2021 update: Automix engine rewritten, curated tracklists, new transition modes. [MusicTech: https://musictech.net/news/gear/algoriddim-free-dj-software-djay-pro-ai-automix-and-neural-mix/] [DJ Mag: https://djmag.com/news/new-djay-ai-ios-adds-improved-ai-mixing]
- djay Pro 6 adds TrackSense: on-device structure detection (verse, chorus, buildup, drop) mapped to live performance controls. [Magica: https://magica.com/news/djay-pro-6-ai-song-structure-live-mixing] Neural Mix stems also present.
- Pricing: DJ Mag reports optional Pro subscription $6.99/month (date of that article not confirmed) [unverified current price].
- No 2025-26 hands-on review of Automix AI was found in this pass [gap].

### Pacemaker (iOS, 2015-)
- Auto DJ called "Mållgan" suggests and sequences tracks. [Engadget 2015: https://www.engadget.com/2015-12-17-pacemaker-dj-app-reinvents-playlist.html]
- TapSmart review: suits casual listeners; a professional would find mixes "average." Paid Pacemaker+ tier for fade editing. [https://www.tapsmart.com/apps/review-pacemaker-make-music-mixes-ai-dj/]
- Digital DJ Tips: party tool, not pro instrument. [https://www.digitaldjtips.com/reviews/pacemaker/]

### Other products (2026 launches, mostly from search snippets - verify before citing)
- **MEJay** - "Intelligent Auto-DJ," Product Hunt launch Feb 14, 2026 [https://www.producthunt.com/products/mejay/launches] [unverified details].
- **Sonicite** - library analysis, tags, mixing suggestions, Feb 6, 2026 [https://www.producthunt.com/products/sonicite/launches] [unverified].
- **Offtrack** - "Smart Mix" API licensing an automix engine to platforms; founded 2018 [https://aijourn.com/offtrack-launches-dj-as-a-service-api-to-license-ai-powered-mixing-to-every-music-platform/] [unverified date].
- **automixer.ai** - web service: neural beat detection, phase alignment, Camelot matching, seven mix styles, stem-based transitions [https://www.itechguides.com/products/automixer-ai/] [unverified].
- **Mixy** (YC) - mashup-maker for non-DJs [https://www.ycombinator.com/companies/mixy] [unverified].
- **BeatSeam** - browser, one-click beat-matched mix of your own songs [https://www.producthunt.com/products/beatseam?launch=beatseam] [unverified].
- **Harmovio** - "AI copilot for DJs" iOS app [https://apps.apple.com/us/app/id6752530143] [unverified].
- Not found: "Mixo", "DJ.Studio", "Hydra" as AI DJ products. Treat those names as unconfirmed.
- Not found in this pass: Mixed In Key auto-mix, rekordbox auto-mix, Serato Autoplay, VirtualDJ automix, YouTube Music mixing [gap - needs a targeted follow-up].

### What reviewers say is missing vs human DJs
- Phrase/structure awareness: cuts intros, outros, epic endings.
- Musical intent: no set arc or energy planning (partly addressed by DJustify research below).
- Control: only on/off or fade-length; no per-transition editing or live override.
- Artifacts: time-stretch and silence-removal changes to the music itself.
- Genre limits: strong on 4/4 dance and reggaeton, weak on orchestral, vocal-heavy, or narrative material.

## 2. Academic research

### Vande Veire & De Bie 2018 - automated DJ for drum and bass
- "From raw audio to a seamless mix: creating an automated DJ system for Drum and Bass." **EURASIP JASMP 2018**, no. 1, DOI 10.1186/s13636-018-0134-8. Open access (CC BY). **Not on arXiv.** [https://link.springer.com/article/10.1186/s13636-018-0134-8] [https://imec-publications.be/handle/20.500.12860/32120?show=full]
- Pipeline: beat/downbeat/structure analysis (MIR), then mixing. Single genre (DnB) used to exploit genre priors.
- Evaluation: 160 songs + 220-song hold-out; analysis fully correct for 91% of songs; 18-listener test rated mixes high quality. Claims the system surpasses prior automatic DJ systems in accuracy and completeness (authors' claim).
- Code: Python 3 port lenvdv/dnb-autodj-3, **AGPLv3** [https://github.com/lenvdv/dnb-autodj-3]. Note AGPL constraints if LICDJ reuses code.

### Kim et al. 2020 - Mix-to-track subsequence alignment (ISMIR 2020)
- Taejun Kim, Minsuk Choi, Evan Sacks, Yi-Hsuan Yang, Juhan Nam. arXiv:2008.10267. [https://arxiv.org/abs/2008.10267] ISMIR pp. 764-770.
- Method: align each mix to its source tracks with subsequence DTW over beat-synchronous chroma and MFCC; yields cue points, transition lengths, segmentation, tempo changes.
- Data: 1,557 mixes, 13,728 tracks, 20,765 transitions from 1001Tracklists.
- Code: https://github.com/mir-aidj/djmix-analysis
- Useful to LICDJ as an **evaluation tool** (how humans actually cue transitions) and as a source of cue-point ground truth.

### Chen et al. 2022 - DJtransGAN (ICASSP 2022)
- "Automatic DJ Transitions with Differentiable Audio Effects and GANs." arXiv:2110.06525 (submitted Oct 2021, revised Feb 2022). [https://arxiv.org/abs/2110.06525] [https://arxiv.org/pdf/2110.06525]
- GAN whose generator is a differentiable EQ + fader (DDSP-style). Trained with real DJ mixes as "real" data and unpaired song pairs. Listening test: competitive with baselines.
- No public code confirmed in this pass [unverified].

### Music Mixing Style Transfer (Koo et al., arXiv:2211.02247, ICASSP 2023)
- Note: date is 2022 (v1 Nov 4 2022), not 2021. Multitrack studio mixing, not DJ transitions. Contrastive encoder for FX style, reference-matching mix. [https://arxiv.org/abs/2211.02247] Code: https://github.com/jhtonykoo/music_mixing_style_transfer
- Related: Diff-MST (arXiv:2407.08889, ISMIR 2024) - differentiable mixing console. Relevant for "make a mix sound like X" features, not transition planning.

### AutoMashUpper (Davies, Hamel, Yoshii, Goto)
- ISMIR 2013 paper; IEEE/ACM TASLP vol. 22 no. 12, 2014, pp. 1726-1737, DOI 10.1109/TASLP.2014.2347135. [https://archives.ismir.net/ismir2013/paper/000077.pdf] [https://staff.aist.go.jp/m.goto/PAPER/IEEETASLP201412davies.pdf]
- "Mashability" score: harmonic + rhythmic similarity + spectral balance; allows pitch-shifting.
- **No public code found** in this pass.
- Different 2025 work named "AutoMashup" (arXiv:2508.06516) uses Demucs + Allin1 and has companion GitHub code. Do not conflate. [https://arxiv.org/pdf/2508.06516]

### DJ-MC (Liebman, Saar-Tsechansky, Stone; AAMAS 2015; MIS Quarterly 2019)
- Playlist sequencing as sequential decision problem; RL over song preference and transitions; learns online per listener from feedback.
- Lab study: 24 subjects (greedy baseline) vs 23 (DJ-MC); transition-aware sequences significantly better. [https://arxiv.org/abs/1401.1880] [https://www.cs.utexas.edu/~pstone/Papers/bib2html/b2hd-AAMAS2015-eladlieb.html]
- Directly relevant to LICDJ's audience-queue feature: online learning from crowd feedback.

### 2025-2026 neural and LLM work
- **DJustify** (arXiv:2610.33434, submitted **24 Oct 2026**, targeting ICASSP 2027). Note: this is 2026, not 2025. [https://arxiv.org/pdf/2610.33434]
  - LLM proposes next track, cue points, overlap length, technique; samples several plans; an acoustic checker scores rendered audio; repair loop on failure.
  - Compared against Mosaikbox, a reimplemented crossfade, and a cue-only baseline. Cue placement accounts for much of the margin.
  - Story-driven planner beats a no-story ablation on coherence; reported no measurable gap from a human DJ in blind tests (abstract only; no numeric win rates in abstract).
  - Limitations: non-deterministic planner; checker mostly for reliability (cut vocals); focused on vocal-rich pop.
  - Single most architecture-relevant paper for LICDJ.
- **DJ AI** (Kınay et al., Audio Mostly 2025, Sabancı Univ.) - graph-based playlist sequencing; MusicGen + MERT embeddings for generated transitions. Reports better than traditional crossfades. Not an LLM planner. [https://research.sabanciuniv.edu/id/eprint/52373/] [unverified details]
- **Williams et al. (TIME 2025)** - temporal challenges in automatic DJ mixing; survey-style background. [https://drops.dagstuhl.de/storage/00lipics/lipics-vol355-time2025/html/LIPIcs.TIME.2025.20/LIPIcs.TIME.2025.20.html]
- AiJockey - hackathon project, five-agent pipeline, beam search planner [https://lablab.ai/ai-hackathons/amd-developer/vibemix/aijockey-multimodal-ai-dj] [not peer-reviewed].
- Not found: a peer-reviewed LLM DJ paper from 2025 besides the above [gap].

## 3. Open-source projects (GitHub / npm)

Star counts and activity were not retrieved in this pass; check each repo before relying on it.

| Project | What | License | Notes |
|---|---|---|---|
| lenvdv/dnb-autodj-3 | Python 3 port of the 2018 DnB auto-DJ | AGPLv3 | Most complete academic-grade automix code found [https://github.com/lenvdv/dnb-autodj-3] |
| mir-aidj/djmix-analysis | Mix-to-track alignment code | not checked | Research code [https://github.com/mir-aidj/djmix-analysis] |
| mir-aidj/djmix-dataset | Dataset repo | not checked | Last update Sep 2022 per org page [https://github.com/mir-aidj] |
| mixi (fabriziosalmi/mixi) | Browser dual-deck DJ, Rust/Wasm DSP, automixer, beatmatching, MIDI | not checked | ~3 stars at indexing [https://awesome.ecosyste.ms/projects/github.com%2Ffabriziosalmi%2Fmixi] |
| auto-dj (npm) | Browser module, decision process from audio analysis | ISC | [https://npmjs.com/package/auto-dj] |
| Web Audio Mixer (webaudiomixer) | Automatic mixing on Web Audio, beat detection (Sullivan) | not checked | Demo wam.dj [https://npmjs.com/package/webaudiomixer] |
| browserdj (sl2/browserdj) | Browser DJ mixer | MIT (per search) | [https://github.com/sl2/browserdj] |
| byronxu99/AutoDJ, rdircio/autodj | Auto DJ repos | not checked | Surfaced in search; not reviewed [https://github.com/byronxu99/AutoDJ] |
| Web-Audio-DJ (Rintel) | Browser DJ | not checked | [https://www.github.com/Rintel/Web-Audio-DJ] |
| Mixpoint (jgentes) | Browser multitrack mixing, Demucs stems | not checked | [https://awesome.ecosyste.ms/projects/github.com%2Fjgentes%2Fmixpoint] |
| Music Mixing Style Transfer | Research code (Koo et al.) | not checked | [https://github.com/jhtonykoo/music_mixing_style_transfer] |

Takeaway: no polished, widely starred open-source browser automix with stems + beat-synced transitions was identified. The 2018 DnB code is the strongest algorithmic reference, but it is AGPL and genre-specific.

## 4. Datasets

- **djmix-dataset / djmix-analysis (mir-aidj)** - 1,557 mixes, 13,728 tracks, 20,765 transitions scraped from 1001Tracklists; boundary timestamps and genre per entry; audio fetched separately. Scraping this site raises ToS concerns; check terms before use. [https://github.com/mir-aidj/djmix-analysis] [https://mir-aidj.github.io/djmix-analysis]
- **Raveform** (mir-aidj, journal, 2026 per search) - 4,902 DJ mix links, 56,873 track links, 1,423 tracks with structural annotations. [https://mir-aidj.github.io/raveform/] [unverified details]
- **UnmixDB** (IRCAM/Schwarz & Fourer, ISMIR 2018 LBD) - generated mixes with ground truth from CC-licensed EDM tracks; ASCII label format. [https://zenodo.org/records/1422385]
- **Harmonix Set** - 912 Western pop tracks, beat, downbeat, functional structure annotations; plus madmom/librosa beat outputs. [https://github.com/urinieto/harmonixset]
- **GiantSteps tempo** - ISMIR 2015 EDM tempo annotations; download scripts. [https://github.com/GiantSteps/giantsteps-tempo-dataset]
- **GiantSteps key** - ~500-600 two-minute EDM excerpts; later revision with key changes. Counts vary by version (mirdata lists 500-604). [https://www.cp.jku.at/datasets/giantsteps/] [https://mirdata.readthedocs.io/en/latest/_modules/mirdata/datasets/giantsteps_key.html]
- **MixesDB** - not verified in this pass [gap].
- mirdata library provides loaders for many of these: https://mirdata.readthedocs.io

## 5. Lessons

### What worked
- Beat/downbeat + structure analysis as a precondition (2018 DnB system; Harmonix-style annotations).
- Per-pair transition plans with cue points carry most of the quality (DJustify ablation: cue placement dominates).
- Genre-specific tuning: DnB system; djay/Apple good on 4/4 dance.
- Learning from user feedback online (DJ-MC) beat greedy sequencing in lab tests (24 vs 23 subjects).
- Listening tests with 18-24 subjects as the standard evaluation, but small.

### What failed or was criticized
- Generic AutoMix on mixed-genre or narrative material: cuts intros/outros, destroys album flow (Applesfera; djay 2017 reviews).
- Time-stretch artifacts and silence removal to force transitions.
- No user control beyond on/off in consumer products.
- Pacemaker-style "average" mixes for pros.

### Quantitative evaluations found
- Vande Veire 2018: 91% fully correct analysis; 18-listener quality rating (no numbers reported in search).
- Kim 2020: dataset-scale alignment, no listening test.
- Chen 2022: listening test vs baselines, competitive (no numbers captured).
- DJ-MC: significant improvement over greedy, n=24/23.
- DJustify 2026: blind tests, cue baseline and no-story ablation; numbers not in abstract.

### Still unsolved (potential LICDJ gaps)
1. **Live, audience-driven queue + automix**: no product found that combines a crowd-voted queue with automatic transitions. DJ-MC supports online learning but was not a live system.
2. **Expressive control**: consumer tools offer on/off; no product exposes a "DJ's intent" layer (energy arc, cue choice, drop timing) with safe defaults.
3. **Meme and lyric play**: no prior art found for lyric-aware or meme-drop transitions. Vocal clashes are a known hard problem (DJustify cut-vocal repair).
4. **Stem-aware transitions in the browser**: djay has Neural Mix stems but is native and paid; no open browser equivalent confirmed.
5. **Evaluation**: no public benchmark for "DJ quality" beyond small listening tests; Kim 2020 cue data could provide ground truth.
6. **Licensing**: 2018 code is AGPL; AutoMashUpper has no released code. Plan clean-room implementation or permissive dependencies.

## Follow-ups (not completed)
- Mixed In Key, rekordbox auto-mix, Serato Autoplay, VirtualDJ automix, YouTube Music: not reviewed.
- Current star counts and last-commit dates for all GitHub repos.
- MixesDB dataset details.
- Full text reading of DJustify and Kim 2020 for exact numbers.
