# 03 - Transition Craft and Set Programming (raw research notes)

Status key: **[V]** = supported by a fetched/search-excerpt source. **[U]** = unverified (general knowledge or a single forum/vendor claim; treat as a starting default, not a fact). Search results were mostly excerpts; full articles were not fetched, so numbers marked [V] should be re-checked before being hard-coded.

---

## 1. Phrasing and song structure

- **[V] Phrases are 8/16/32 bars.** Western electronic and pop music is built in 8-, 16-, and 32-count phrases, and producers signal changes on those boundaries. Source: https://djtechtools.com/2014/11/16/how-to-dj-101-why-you-must-understand-phrasing/ ; https://cursa.app/en/page/dj-mixing-foundations-bars-phrasing-and-starting-on-the-one
- **[V] Start the incoming track one phrase early.** Common tip: bring Track B in 16 bars before the handoff point. Source: https://cursa.app/en/page/dj-mixing-foundations-bars-phrasing-and-starting-on-the-one
- **[V] Big changes go on the phrase.** Bass swaps, hook drops and breakdown changes should land on phrase boundaries; mid-phrase changes can make a clean beatmatch feel "off." Source: https://djclass.net/learn/phrasing-and-song-structure
- **[V] Cue detection:** listen for risers, snare rolls, filter sweeps, crash cymbals, then confirm by counting bars. Sources: https://djclass.net/learn/phrasing-and-song-structure ; https://forum.djtechtools.com/t/tips-on-phrase-matching/49511
- **[V] Typical club edit lengths:** a house/dance/trance remix often has a 16-bar intro and 16-bar outro; record-pool intro/outro edits add 8, 16 or 32 bars of instrumental. Mainstream house intros of 24 bars (first 8 very simple, for DJs) were described by one producer. Source: https://forum.djtechtools.com/t/how-do-you-remember-how-many-bars-the-intro-or-outro-of-a-song-has/42151 ; https://djtechtools.com/2017/09/11/mixing-songs-dont-dj-intro-4-common-techniques/ ; https://digitaldjpool.com/blog/dj-edits-explained/
- **[V] Extended vs radio:** radio edits trim intros/outros; extended mixes keep the 16–32 bar DJ-friendly sections. Progressive/festival EDM is often *not* built with intro/outro in mind (one forum view; the same guidance says rush-oriented EDM may not suit neat intro/outro mixing). Source: same as above.
- **[U] Genre defaults (for the engine's defaults table, pending verification):**
  - House / techno: 32-bar intro and outro, mix-in on the 16 bars before the first kick-only break; long blends (32–64 bars). Techno intros often 32–64 bars.
  - Pop / hip-hop: intros 8–16 bars, often with a vocal hook early; outros often end on the vocal; blends are usually short (8 bars) or cuts.
  - EDM / festival: short intros (8–16); drops are the transition points; use drop-swap or cut.
  - Drum & bass: 16–32 bar intros with breaks; DnB transitions often happen on the break/drop boundary of 32 bars. No source fetched for DnB specifically (search returned nothing) - **needs a DnB-specific source**.
  - Afrobeats / Amapiano / Bollywood: long loop-based intros and grooves; dance sections often 8-bar hooks. Not verified.
- **[U] Phrase-count heuristic:** assume an 8-bar grid, verify 16 and 32 boundaries with a downbeat/section detector. Structure detection (intro/verse/chorus/drop) is what a machine needs; Mixed In Key and Algoriddim expose beatgrids and cue points (see Section 2).

---

## 2. Beatmatching and tempo

- **[V] Percentage vs BPM:** tempo changes are percentages; +1% on 128 BPM is about 1.3 BPM. Pitch moves with speed when pitch-fader tempo is used (a 5% speed change raises pitch ~5%). Sources: https://forum.djtechtools.com/t/regarding-tempo-range-for-beatmatching/36786 ; https://forum.djtechtools.com/t/beatmatching-and-temp-fader-help/31169
- **[V] Practical tempo range:** forum consensus is that a 20% range is hard to control precisely; ~2–6% is workable; ±6% or ±10% is the common default range for practice. Fader resolution is ~0.02–0.05% at ±6% on hardware. Source: https://forum.djtechtools.com/t/regarding-tempo-range-for-beatmatching/36786 ; https://help.algoriddim.com/user-manual/djay-pro-mac/dj-tools/beatgrids-bpm-sync/sync
- **[V] Sound quality:** one forum user reported 25% range degraded quality. Not verified on modern hardware.
- **[U] Acceptable BPM delta (engine defaults):**
  - Delta ≤ 2% (≈ ≤3 BPM at 128): seamless, no pitch correction needed.
  - 2–6%: acceptable with a gradual tempo ramp across the blend (use the full blend to ramp).
  - 6–8%: usable only with a short blend or a cut/echo out; pitch shift noticeable.
  - > 8%: do not beatmatch; use a cut, echo-out, or a tempo ramp over 1–2 phrases, or pick a different track. (Working thresholds from practice folklore - the "+/-6%" number in the brief is a common forum default, not an academic result.)
- **[V] Pitch-fader rule of thumb:** one blog says ~4 BPM is the practical limit before a pitch-fader move sounds bad. Source: https://www.digitaldjtips.com/?p=20016 (single source; treat as [U]).
- **[V] Half/double time:** auto-BPM detection often returns 2x or 0.5x; Algoriddim lets you correct them manually. Source: https://help.algoriddim.com/user-manual/djay-ios/dj-tools/beatgrids-bpm-sync/adjusting-bpm . Musical handling of half-time mixing (e.g., 70 BPM dubstep against 140 BPM house) was **not** found in sources - [U]: treat 2:1 pairs as compatible for beatmatching but use a filter/cut, not a long blend, because the rhythmic grids interlock poorly.
- **[U] Tempo ramps between very different BPMs:** ramp the incoming track's rate over 1-2 phrases (8-16 bars) from its own tempo to the target, or ramp the outgoing track down; keep ramp under ~3% per 8 bars to avoid audible "drift."
- **[U] Cut transitions:** if BPM gap > ~8% or key clash is strong, use a hard cut on a phrase boundary (Track A drops out on the 1, Track B enters on the 1 of its own phrase), usually with a short echo tail on A.
- **[V] Key lock artifacts:** key lock (time-stretch) introduces artifacts that grow the further you move from the original key; bass-heavy material shows phasing/smearing. Source: https://community.enginedj.com/t/playback-hiccups-with-key-lock-on/15420 ; https://community.enginedj.com/t/key-lock-background-phased-sound/28737
- **[V] Keep pitch shifts small:** a vendor blog says ±1–3 semitones avoids robotic artifacts. Source: https://dj.studio/blog/music-pitch-changer (treat as [U]: a rule of thumb).
- **[U] Engine rule:** use time-stretch (key lock) for tempo <= ~6%; use pitch-shift only within ±2 semitones; for bigger key moves, prefer a different transition rather than shifting.

---

## 3. Harmonic mixing (Camelot wheel)

- **[V] Basic moves:** from 8A, the safest matches are 8A (same), 7A and 9A (±1 on the wheel, same letter), and 8B (relative major/minor, same number). Source: https://mixedinkey.com/workflows/how-to-use-the-camelot-wheel/ (also https://mixedinkey.com/?p=324 ; https://mixedinkey.com/Book/How-To-Use-Harmonic-Mixing-2)
- **[V] Wheel is based on the circle of fifths**: +1 = up a fifth (+7 semitones); -1 = down a fifth (-5 semitones / +7 down). Source: https://en.wikipedia.org/wiki/Harmonic_mixing
- **[U] Energy boost:** Mixed In Key lists "Energy Boost" as an advanced technique; common usage is +1 number on the same letter (for example 8A to 9A) or moving two steps on the wheel in the direction that raises energy. Exact definition **not** verified; check Mixed In Key's tutorial.
- **[U] "+2" / "Power" moves:** a +2 step (e.g., 8A to 10A) is sometimes called an energy boost; it's a larger jump (two fifths) and sounds like a deliberate lift, usually paired with a drop or a filter.
- **[U] Relative major/minor (8A to 8B)** is the minor-to-major (or vice versa) switch that keeps all notes in common; it sounds like a mood shift, so use it for an emotional lift at a drop.
- **[V] Mixed In Key is a key-analysis product**; its own docs say key matches are guidelines, not guarantees. Source: https://www.digitaldjtips.com/5-reasons-every-digital-dj-mix-key/ (context), https://mixedinkey.com/?p=830
- **[V] Internal key changes** (e.g., chorus in a different key) cause clashes even when the overall key matches. Source: https://mixedinkey.com/?p=830 (mashup article).
- **[U] Clash handling engine rules:**
  - Same key or ±1: blend freely.
  - Relative (8A/8B): blend freely; it's a mood shift.
  - ±2 steps / +7 semitones / -7 semitones: blend with a short blend (≤ 8 bars) or on drums-only sections.
  - Dissonant (e.g., ±3 or tritone): use drums-only (bass-off, vocal-off) or a cut.
  - Pitch-shift to fix a clash only when within ±2 semitones (see Section 2).
- **[U] Clashing OK:** drums-only sections (no pitched content), an acapella with no harmonic bed, or a kick-only intro. Stem-based drums-only blends are not covered in the sources found.

---

## 4. Transition techniques catalogue

Each row: when to use, typical bar length, EQ/FX moves per phrase. Sources for general moves: https://digitaldjpool.com/blog/dj-transitions-for-beginners/ ; https://dj.studio/blog/basic-transition-techniques ; https://www.digitaldjtips.com/the-only-five-dj-transitions-youll-ever-need/ ; https://wearecrossfader.co.uk/blog/12-high-energy-dj-transitions/ . Lengths marked [U] are conventional defaults.

| Transition | When | Length [U] | Per-phrase moves |
|---|---|---|---|
| **Long blend / EQ bass swap** [V] | Default for matching-key, matching-tempo tracks | 16–32 bars | Bars 1-8: B's low EQ cut, B fader up; ~bar 4-8 of blend: A's lows cut, B's lows up (swap "around 4 bars into an 8-bar mix"). Lower A's fader before the filter becomes harsh. |
| **Filter sweep** [V] | Transition with bass swap when mids are busy | 8–16 bars | A's HPF sweeps up over 8 bars; B enters with lows cut; bass swap at end of sweep. |
| **Echo out** [V] | Ending a track on a vocal/hook or into a hard change | 1-2 bars of echo tail, 4 bars total | Apply echo send on last beat/vocal; fader down while echo rings; cut lows on A so the echo doesn't turn into rumble; B enters from its intro/break. One source calls it a dead-end move: it gives up control once echo starts. |
| **Cut / slam** [V] | Big BPM or key gap; a drop change | 0–1 bar | Hard cut on phrase boundary, B's drop/kick on the 1. Often paired with a hot cue at the drop. |
| **Loop-and-roll / loop blend** [V] | Extend a clean section to buy time to beatmatch or swap bass | 4–8 bar loop | Loop A's clean 4-8 bars; release on the phrase; used as a repair move. |
| **Spinback / brake** [V] (thin sources) | Exit to a break/cut; end a track with a flourish | 1-2 bars | Release tempo/brake on A at the phrase; B cut in on 1. |
| **Acapella over instrumental** [V] | Mashups; vocal hooks | 8–16 bars | Instrumental lows cut when vocal's bass starts; keep acapella's structure intact (don't cut/repeat lines). Sources: https://www.digitaldjtips.com/how-to-dj-with-acapellas/ ; https://djbooth.net/pro-audio/how-to-make-the-perfect-mashup/ |
| **Drop-swap** [U] | Two peaks; "switch" at drops | 1-8 bars | Cut A out at its drop-approach, B drop in on 1 of phrase. |
| **Double drop** [U] | Festival/peak EDM; hype | 1-2 bars | A's drop and B's drop align on the same bar; cut lows of one. Needs same tempo and phrase. |
| **Stem blend (drums of A under vocal of B)** [U] | Mashups; avoid key clash | 8–32 bars | Stem mixer: A drums up, A vocals/harmony off, B vocals up over A's beat; bass from one only. (No sourced article; use as design idea.) |
| **Word-play / lyric transition** [U] | Bonus "wow" moment | Ending word + 1 bar | Finish A's last word; B's first word/lyric matches the theme or the same word. Requires lyric alignment data. |
| **Vocal chops / stutter** [U] | Build-ups | 1-4 bars | Stutter/gate the vocal in the last bar before the drop. |
| **Scratch / tool FX** [U] | Hip-hop/house crowd moments | 1-2 bars | Scratch/transform or FX on the 4 bars before the phrase boundary. |
| **Riser / build-up / tension** [U] | Before drops; 8–16 bars | 8–16 bars | Riser or white noise (energy cue; see Section 5); filter open; lows off until drop. |
| **Sound effects / air horns / meme drops** [U] | Crowd moments | 1-2 bars | One-shot on phrase boundary; cut or duck the music by ~3-6 dB under it. |

- **[V] General order of learning:** fader/cut, bass swap, then filter/echo/loop/spinback. Source: https://digitaldjpool.com/blog/dj-transitions-for-beginners/
- **[V] Bass rule:** two kicks and two bass lines together sound worse, not better. Source: https://www.digitaldjtips.com/the-only-five-dj-transitions-youll-ever-need/ ; https://wearecrossfader.co.uk/blog/12-high-energy-dj-transitions/
- **[U] Engine rule:** never allow two bass sources above ~-12 dB at once for more than one phrase; the bass swap is the only exception.

---

## 5. Set programming and energy management

- **[V] Energy scale:** Mixed In Key Energy Level 1–10 (1 lowest, 10 highest). Based on track content (not just tempo); the company says it listens for elements such as hi-hat patterns and white noise. Level 5 is described as lounge/steady groove; 9–10 as club/festival peak. Source: https://mixedinkey.com/workflows/use-energy-level-detection/ ; https://www.digitaldjtips.com/mixed-in-key-5-5-helps-you-control-dancefloor-energy/ . Exact formula not published in sources (patent mentioned, not read).
- **[V] Set arc:** most guides describe warm-up, build, peak, cool-down; energy rises and falls in waves (peak, breathe, peak). Sources: https://zipdj.com/blog/how-to-structure-a-dj-set ; https://dj.studio/blog/anatomy-great-dj-mix-structure-energy-flow-transition-logic ; https://djclass.net/learn/how-to-build-a-dj-set
- **[V, single source] Main peak position:** the single highest-energy moment is around 60–70% through the set; peaking too early leaves nowhere to go. Source: https://virtualdj.com/articles/dj-set-planning-guide (treat as [U]).
- **[V, single source] Warm-up tempo:** roughly 90–115 BPM, moderate intensity. Source: https://djwillgill.com/?p=33677 (single source, [U]).
- **[V, single source] Track length:** one-hour club set ~12–15 tracks, ~4–5 min average; longer tracks in warm-up, shorter at peak; blends slower in warm-up, faster at peak. Source: search excerpts from https://zipdj.com/blog/how-to-structure-a-dj-set and https://dj.studio/blog/make-a-dj-set (treat as [U]).
- **[U] Track length per phase (engine defaults):**
  - Warm-up: 4–6 min per track, blends 32–64 bars.
  - Build: 3–4 min, blends 16–32 bars.
  - Peak: 2–3 min, blends 8–16 bars, more cuts and drop-swaps.
  - Cool-down: 4–6 min, slower blends and familiar tracks.
  - Club sets in general: 1.5–3 min per track is a dance-floor-driven reality (brief figure; not verified in the sources found).
- **[U] Banger frequency:** one "anthem" per 20–30 min at peak; never two in a row, never more than one per 3 tracks in warm-up.
- **[U] Vibe kill avoidance:** do not follow a peak track (energy ≥ 8) with a track ≤ 4 unless the transition is a long decay (≥ 2 tracks in between at 5–6) or a deliberate break.
- **[U] Familiarity vs surprise:** about 1 unfamiliar per 2 familiar in peak sets; use familiar hooks as anchors for new tracks.
- **[U] Reading the crowd:** no source fetched. Typical signals: dance floor fill, drink/phone rates, reaction to hook; engine has no direct input, so make it a manual override.

---

## 6. Mashup theory

- **[V] Key compatibility:** acapella and instrumental should share key or related key; use key matching tools. Sources: https://www.digitaldjtips.com/how-to-make-a-mashup/ ; https://mixedinkey.com/?p=830
- **[V] Tempo:** keep BPMs within ~5 of each other (DJ Tips guide). Source: https://www.digitaldjtips.com/how-to-make-a-mashup/ (treat as [U]).
- **[V] Structural alignment:** trim or extend the instrumental in a DAW so sections line up with vocal phrases; do not cut or repeat acapella lines. Source: https://djbooth.net/pro-audio/how-to-make-the-perfect-mashup/
- **[V] Vocal placement:** start the acapella at an obvious point (breakdown or drop); songs with clear verse/chorus structure are easier to place. Source: https://dj.studio/blog/how-to-mashup
- **[V] Stems:** if no clean acapella exists, stem separation is the workaround. Source: https://www.lalal.ai/blog/harmonic-mixing-for-djs/ (vendor, [U]).
- **[V] Caveat:** key-matched pairs may still fail; ears matter.

---

## 7. Emotion and mood in music theory

- **[V] Dimensional model:** valence (positive vs negative) and arousal (activation intensity) are the standard axes; Russell's Circumplex Model is widely used. Sources: https://sites.utm.utoronto.ca/sites/sites.utm.utoronto.ca.glenn_website/files/download/HunterSchellenberg2010.pdf ; https://arxiv.org/html/2406.08809v3
- **[V] Tempo and mode:** a 2020 comparative study found tempo raised both valence and arousal; major mode associated with positive valence, minor with negative valence; interval size also correlated with valence. Source: https://scholar.sun.ac.za/bitstream/10019.1/108183/2/frank_comparative_2020.pdf
- **[V] Mode perception varies:** systematic review (Carraturo et al.) notes individual differences in major/minor perception remain variable; the picture is not settled. Source: https://www.biorxiv.org/content/10.1101/2023.03.16.532764.full.pdf
- **[V] Cultural caveat:** major/minor-emotion associations are culture-specific in Western music and appear after ~6 years of age. Source: https://sites.utm.utoronto.ca/sites/sites.utm.utoronto.ca.glenn_website/files/download/SwaminathanSchellenberg2015.pdf (Swaminathan & Schellenberg 2015, Emotion Review).
- **[U] Engine mapping (design default):**
  - Energy/arousal from Mixed In Key energy level (1–10) and BPM.
  - Valence from mode (major = +) and key (minor = -); a relative-key switch (8A to 8B) is a valence shift.
  - Emotional arc: low-arousal, positive start; mid-arousal build; high-arousal peak; a brief negative-valence (minor) dip is a deliberate "breather," not a vibe kill, if followed by a lift.
  - Avoid negative-valence, low-arousal tracks at peak; they're "sad slow song after a banger" (vibe kill).

---

## 8. Crowd interaction and meme culture

- **[V] Viral sounds:** DJs remix trending sounds into viral edits (one source on TikTok DJs). Source: https://gopher-walrus-bjga.squarespace.com/the-playlist/djs-tiktok (low-quality source; [U]).
- **[V] Meme audio sources:** a DJ-meme search surfaced rewind/record-scratch SFX libraries and meme formats (Fetty Wap JBL speaker, DJ Khaled dancing, "What the F*** Do DJs Actually Do?"). Sources: https://uppbeat.io/sfx/rewind-dj-spin-voice/165811/54963 ; https://knowyourmeme.com/memes/dj-khaled-dancing ; https://knowyourmeme.com/memes/what-the-fuck-do-djs-actually-do
- **[U, NOT FOUND] Dancehall/jungle "rewind/pull up" culture, call-and-response, Indian wedding DJ style:** the search returned nothing relevant. These are real practices (dancehall "pull up"/"rewind" as call-and-response; jungle/DnB MC call-and-response; Indian wedding DJs using dhol/rewind shouts and Bollywood remix transitions), but **no sourced claims** were gathered. Needs a dedicated source pass (Red Bull Music Academy, Resident Advisor interviews, Indian wedding DJ blogs).
- **[U] Engine design:** sound-effect/meme drops should be placed on phrase boundaries, ducked under the music, and capped (e.g., max one per 10 minutes) to avoid novelty fatigue.

---

## Open gaps (to fill in next pass)

1. DnB, hip-hop, afrobeats and Bollywood phrasing and intro/outro lengths (only general house/pop found).
2. Half/double-time mixing musical rules.
3. Loop roll and spinback mechanics (thin sources).
4. Energy formula (Mixed In Key patent/docs), and the exact "Energy Boost" definition.
5. Dancehall/jungle call-and-response and Indian wedding DJ practice.
6. Full-text reads of Digital DJ Tips "Only Five DJ Transitions", Native Instruments "phrase mixing", and Pioneer DJ "genre mixing techniques" (https://blog.pioneerdj.com/?p=6295), which were surfaced but not fetched.
