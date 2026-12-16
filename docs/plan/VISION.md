# LICDJ — Vision

> **LIC** = *Let It Cook*. **DJ** = a DJ.
> A web-based DJ that mixes like a really, really good human DJ, while the room decides what plays next.

## The one-liner

You pick the songs. LICDJ decides how they flow together: beat-matched, in key, on the phrase, with the right energy. When it fits, it adds a lyric callback, a vocal chop, or a meme drop that makes the room laugh.

## What "a really good DJ" means here

A decent DJ fades from one song to the next. A great DJ:

| Skill | What it means for LICDJ |
|---|---|
| **Beatmatching** | Tempos are matched and beats/downbeats are locked before any overlap. No train-wreck mixes. |
| **Phrasing** | Transitions start and land on phrase boundaries (8/16/32 bars), so the next song's chorus/drop arrives when the ear expects it. |
| **Harmonic mixing** | Songs are in compatible keys (Camelot wheel), or get pitch-shifted slightly so they are. |
| **Reading the vibe** | Energy, mood and emotion are tracked across the set. No sad ballad straight after a banger unless it's a deliberate move. |
| **Emotional arc** | The set has a shape: warm-up, build, peak, breathe, peak again. |
| **Playing with lyrics** | It notices words and themes ("tonight", "fire", a name) and can loop, echo or stutter a word, or end one song's line and start the next song on a matching lyric. |
| **Playing with beats** | Loops, drum-only sections, stem swaps (drums of A under vocals of B), filter sweeps, echo-outs, drops. |
| **Humour and culture** | Meme audio and viral sounds dropped *where relevant*, at the right beat, not randomly. |
| **Never killing the vibe** | Every decision gets scored against "does the room stay engaged?" |

## Audience control

- See the queue, add songs, reorder, vote.
- Steer the set: "more Bollywood", "something sadder", "go harder", "throwbacks", "switch genre".
- The DJ honours requests **but keeps the flow**: it may hold a request for a better transition point, or add a bridge song to get there smoothly. A good DJ does the same.
- Later: shared rooms where many people listen in sync and vote together.

## Product principles

1. **The mix is the product.** UI matters, but transition quality is what makes or breaks LICDJ.
2. **Music theory first, ML where it earns its place.** Use deterministic, explainable rules for beat, key, phrase and energy. Use ML for perception (stems, beats, lyrics, mood) and for creative choices among valid options.
3. **Precompute heavy, perform light.** Analyse each song once (stems, beats, sections, lyrics, mood) and cache it. Live playback is a cheap scheduling job.
4. **Explainable DJ.** The app can show *why* it chose a transition ("8A→9A, +2.1% tempo, 16-bar bass swap at chorus 2").
5. **Respect the music.** Licensing is a design constraint, not an afterthought (see research docs).

## Non-goals (for now)

- Replacing pro DJ software (rekordbox/Serato) for club DJs.
- Producing original music.
- Live-streaming copyrighted mixes publicly before licensing is sorted.

## Layers of the system

```
┌─────────────────────────────────────────────────────────────┐
│ 5. Experience: queue, voting, vibe steering, rooms, visuals │
├─────────────────────────────────────────────────────────────┤
│ 4. Set brain: what plays next (energy arc, mood, requests)  │
├─────────────────────────────────────────────────────────────┤
│ 3. Transition planner: how A becomes B (technique, timing)  │
├─────────────────────────────────────────────────────────────┤
│ 2. Track understanding: beats, key, sections, stems, lyrics,│
│    mood, energy (precomputed, cached)                       │
├─────────────────────────────────────────────────────────────┤
│ 1. Sourcing + audio engine: get audio, decode, time-stretch,│
│    EQ/filters/FX, sample-accurate scheduling                │
└─────────────────────────────────────────────────────────────┘
```

See [`docs/README.md`](../README.md) for the research and plans behind each layer.
