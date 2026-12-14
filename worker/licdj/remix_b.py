"""LICDJ Mix B — "Baarish to Baraat" (curated: cue sheets + lyric bridges + hand-picked moves).

Story told through lyrics (bridges from data/annotations/_bridges.json):
  Barsaat "jab barsaat aavegi" (when the rain comes, heartbreak)
    -> Laavan "saath sade saawan da" (our monsoon together, romance)        [contrast bridge]
  Laavan "pakad meri baah sohniye" loop -> Mundian tumbi                       [same-word: sohniye/sohani]
  Mundian "munday ton bach ke rahi... OYE" (beware of the boys)
    -> Desi Boyz "MAKE SOME NOISE FOR THE DESI BOYZ"                          [answer bridge]
  Desi Boyz "un dos tres GO!" -> Tunak drop (drop swap)
Rules from the v3 review applied: long teased overlaps, enter on builds, wordplay only from the line
just heard, every gap has an FX gesture, no sad ending.
"""
from __future__ import annotations

import json
import subprocess

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb
from scipy.signal import butter, sosfilt

from .analyze import DATA, SR
from .engine import (Grid, Mix, Song, crash, echo_fx, fade, noise_riser, reverse_cymbal, sub_drop, sweep_filter, whoosh)

OUT = DATA / "remix"
NAME = "mixB"

bar_ = Song("barsaat"); laa = Song("laavan"); mun = Song("mundian"); des = Song("desi-boyz"); tun = Song("tunak")


def sb(s: Song, bar: int) -> int:
    """source beat index of a source bar"""
    return s.beat_index(s.a["bars"][bar]["start"])


def word(s: Song, line: int, roman: str) -> dict:
    w = next(w for w in s.a["lyrics"]["lines"][line]["words"] if w["roman"].startswith(roman))
    return s.refine_onset(dict(w))


def rain(seconds: float, gain: float = 0.06) -> np.ndarray:
    """Synth rain: soft filtered noise bed + random droplet ticks."""
    n = int(seconds * SR)
    rng = np.random.default_rng(42)
    bed = rng.standard_normal((n, 2)).astype(np.float32)
    bed = sosfilt(butter(2, [800, 6000], btype="bandpass", fs=SR, output="sos"), bed, axis=0) * 0.35
    drops = np.zeros((n, 2), np.float32)
    for t in rng.integers(0, n - 2000, size=int(seconds * 70)):
        L = int(rng.integers(150, 600))
        d = rng.standard_normal(L) * np.exp(-np.arange(L) / (L / 5))
        ch = int(rng.integers(0, 2))
        drops[t:t + L, ch] += d * rng.uniform(0.2, 1.0)
    drops = sosfilt(butter(2, 2500, btype="highpass", fs=SR, output="sos"), drops, axis=0)
    y = bed + drops * 0.5
    env = np.minimum(1, np.minimum(np.arange(n) / (2 * SR), (n - np.arange(n)) / (3 * SR)))
    return (y / (np.abs(y).max() + 1e-9) * gain * env[:, None]).astype(np.float32)


B = lambda bar, beat=0: bar * 4 + beat
g = Grid(0.0)
# master bars: [0,50) Barsaat | [50,78) Laavan 32..60 | [78,86) loop-build to Mundian | [86,122) Mundian 4..40
# | [122,195) Desi 0..73 (ramp in last 8) | [195,223) Tunak 5..33 | juggle 2+1 bars | Tunak 33..58 | ending 16
g.add(B(50), 135.98)
g.add(B(28), 106.99)
g.add(B(4), 106.99, 98.05)
g.add(B(4), 98.05)
g.add(B(36), 98.05)
g.add(B(65), 141.98)
g.add(B(8), 141.98, 150.0)
g.add(B(28), 150.0)
g.add(B(3), 150.0)
g.add(B(25), 150.0)
g.add(B(16), 150.0)
mix = Mix(seconds=g[g.n] + 30, title="Baarish to Baraat (LICDJ mix B)")
E = mix.event

# ---------------------------------------------------------------- 1. Barsaat: the heartbreak, given real time
mix.place(bar_, 0, B(46), g, B(0), label="Barsaat")
E(g[B(0)], "note", "Barsaat plays whole: intro, verse, chorus 'tanne meri yaad aavegi'", end=g[B(46)], slug="barsaat")
mix.place(bar_, sb(bar_, 46), B(4), g, B(46), stems=["vocals"], label="Barsaat vocal 'jab barsaat aavegi'")
mix.place(bar_, sb(bar_, 46), B(4), g, B(46), stems=["bass", "other"], lp=(9000, 900), fade_out=6, label="Barsaat music thins out (LPF)", lyrics=False)
E(g[B(46)], "filter", "Drums drop out, music filters away: only the voice and the rain", end=g[B(50)], slug="barsaat")
mix.add(rain(g[B(58)] - g[B(44)]), g[B(44)])
E(g[B(44)], "sample", "RAIN texture fades in", end=g[B(58)])
# echo throw on "barsaat", delay synced to Laavan's beat, pitched +1 st into Laavan's key (G -> Ab)
w = word(bar_, 17, "barsaat")
t_w = g[B(46)] + (w["start"] - bar_.a["bars"][46]["start"])  # Barsaat is near native tempo here
v = bar_.audio(["vocals"])[int(w["start"] * SR): int((w["end"] + 0.15) * SR)]
import pyrubberband as prb
v = prb.pitch_shift(v, SR, 1, rbargs={"--formant": ""}).astype(np.float32)
beatL = 60 / 106.99
throw = Pedalboard([Delay(delay_seconds=beatL * 2, feedback=0.55, mix=0.55), Reverb(room_size=0.95, wet_level=0.5, dry_level=0.0)])
tail = throw(np.concatenate([fade(v, 0, int(0.05 * SR)), np.zeros((int(9 * SR), 2), np.float32)]).T, SR).T
mix.add(tail * bar_.gain * 0.8, t_w)
E(t_w, "echo-out", "ECHO THROW 'barsaat...' (pitched +1 into Laavan's key, delay on Laavan's beat)", end=t_w + 8, slug="barsaat")
rest = bar_.audio(["vocals"])[int(bar_.a["bars"][50]["start"] * SR): int((bar_.a["bars"][50]["start"] + 2.2) * SR)]
mix.add(fade(rest, 0, int(1.2 * SR)) * bar_.gain, g[B(50)])

# ---------------------------------------------------------------- 2. Laavan: the monsoon answers
mix.place(laa, sb(laa, 32), B(8), g, B(50), env=[(0, 0), (12, 0.7), (32, 1)], label="Laavan 'sohniye ve sohniye' (dreamy breakdown)")
E(g[B(50)], "blend", "Laavan rises out of the rain: 'sohniye ve sohniye'", end=g[B(58)], slug="laavan")
mix.place(laa, sb(laa, 40), B(20), g, B(58), label="Laavan: 'paani dariyaon da... saath sade saawan da'")
mix.add(reverse_cymbal(4 * beatL), g[B(58)] - 4 * beatL)
mix.add(sub_drop(gain=0.5), g[B(58)])
E(g[B(58)], "drop", "LYRIC BRIDGE: rain of heartbreak -> 'saath sade saawan da' (our monsoon together)", slug="laavan")

# ---------------------------------------------------------------- 3. Laavan -> Mundian: loop 'sohniye', tumbi teases in
for r in range(2):
    mix.place(laa, sb(laa, 58), B(2), g, B(78 + 2 * r), lyrics=(r == 0), label="Laavan LOOP 'pakad meri baah sohniye' (2 bars)")
E(g[B(78)], "loop", "LOOP the line just heard: 'pakad meri baah sohniye' (tempo ramps 107 -> 98)", end=g[B(82)], slug="laavan")
for r in range(3):
    mix.place(laa, sb(laa, 59), B(1), g, B(82 + r), stems=["other", "vocals"], lp=(8000 / (r + 1), 8000 / (r + 2)), lyrics=False, label="Laavan LOOP 1 bar")
ws = word(laa, 25, "sohniye")
mix.stutter(laa, {**ws, "end": ws["start"] + 0.5}, g, B(85), [1, 1, .5, .5, 1], stems=("vocals",), gain=1.1, label="STUTTER 'sohniye, sohniye, soh-soh, SOHNIYE'")
mix.place(mun, sb(mun, 0), B(4), g, B(82), env=[(0, 0.5), (4, 1)], label="Mundian tumbi riff teases in (5B next to Laavan's 4B)")
E(g[B(82)], "blend", "TEASE: Mundian's iconic tumbi riff under the looping 'sohniye' (same word: sohniye -> sohani)", end=g[B(86)], slug="mundian")
mix.add(noise_riser(g[B(86)] - g[B(82)], gain=0.18), g[B(82)])
mix.add(crash(), g[B(86)]); mix.add(sub_drop(), g[B(86)])
E(g[B(86)], "drop", "PAYOFF: Mundian's 808 + dhol slam", slug="mundian")

# ---------------------------------------------------------------- 4. Mundian, then the "OYE" -> "make some noise" answer
mix.place(mun, sb(mun, 4), B(35), g, B(86), label="Mundian To Bach Ke")
mix.place(mun, sb(mun, 39), B(1), g, B(121), lp=(12000, 1500), label="Mundian 'munday ton bach ke rahi OYE'")
wo = word(mun, 21, "oye")
beatD = 60 / 141.98
vo = mun.audio(["vocals"])[int(wo["start"] * SR): int((wo["end"] + 0.05) * SR)]
throw = Pedalboard([Delay(delay_seconds=beatD, feedback=0.45, mix=0.5), Reverb(room_size=0.7, wet_level=0.35, dry_level=0.9)])
tail = throw(np.concatenate([vo, np.zeros((int(3 * SR), 2), np.float32)]).T, SR).T
t_o = g[B(121)] + (wo["start"] - mun.a["bars"][39]["start"]) * (g.beat_len(B(121)) / (60 / 98.05))
mix.add(tail * mun.gain, t_o)
wh = whoosh(g[B(122)] - t_o + 0.05)
mix.add(wh, g[B(122)] - len(wh) / SR)
E(t_o, "echo-out", "ECHO THROW 'OYE!' (beware of the boys...)", end=g[B(122)] + 1.5, slug="mundian")

mix.place(des, 0, B(65), g, B(122), label="Desi Boyz")
mix.add(crash(gain=0.12), g[B(122)])
E(g[B(122)], "cut", "ANSWER: '...MAKE SOME NOISE FOR THE DESI BOYZ!' (98 -> 142 BPM, cut on the downbeat)", slug="desi-boyz")
# ---------------------------------------------------------------- 5. Desi Boyz countdown -> Tunak drop swap
mix.place(des, sb(des, 65), B(8), g, B(187), label="Desi Boyz pre-chorus: 'make some noise... un dos tres GO!' (ramp 142 -> 150)")
mix.place(tun, sb(tun, 5), B(8), g, B(187), stems=["drums"], hp=(2500, 500), env=[(0, 0), (16, 0.6), (32, 0.9)], label="Tunak dhol tease (HPF)", lyrics=False)
E(g[B(187)], "tempo-ramp", "Desi countdown while Tunak's dhol creeps in high-passed (142 -> 150)", end=g[B(195)], slug="tunak")
mix.add(reverse_cymbal(4 * 0.4), g[B(195)] - 1.6)
mix.add(crash(), g[B(195)]); mix.add(sub_drop(), g[B(195)])
E(g[B(195)], "drop", "DROP SWAP: '...GO!' -> 'TUNAK TUNAK TUN'", slug="tunak")

# ---------------------------------------------------------------- 6. Tunak + juggle on the chant that's playing
mix.place(tun, sb(tun, 5), B(28), g, B(195), label="Tunak Tunak Tun")
mix.place(tun, sb(tun, 33), B(1), g, B(223), label="Tunak chant (repeat 1)")
mix.place(tun, sb(tun, 33), B(1), g, B(224), label="Tunak chant (repeat 2)", lyrics=False)
E(g[B(223)], "loop", "JUGGLE: 'tunaka tunaka tuna' bar repeated", end=g[B(225)], slug="tunak")
mix.place(tun, sb(tun, 33), B(1), g, B(225), stems=["drums", "bass"], label="Tunak drums", lyrics=False)
wt = {"start": tun.beats[sb(tun, 33)] - 0.03, "end": tun.beats[sb(tun, 33)] + 0.8, "roman": "tunaka"}
mix.stutter(tun, wt, g, B(225), [1, 1, .5, .5, .5, .5], stems=("vocals",), gain=1.15, label="STUTTER 'tunaka tunaka, tuna-tuna-tuna-tuna'")
mix.add(reverse_cymbal(1.6), g[B(226)] - 1.6)
mix.place(tun, sb(tun, 33), B(25), g, B(226), label="Tunak (chant 2 onwards)")
mix.add(crash(), g[B(226)])
# ---------------------------------------------------------------- 7. ending on a high: the instrumental dhol break, then echo
mix.place(tun, sb(tun, 58), B(16), g, B(251), env=[(0, 1), (40, 1), (64, 0)], lp=(18000, 1200), label="Tunak dhol break outro")
mix.place(tun, sb(tun, 58) + 60, 4, g, B(266), stems=["drums"], fx=echo_fx(0.4, feedback=0.5), tail_beats=12, gain=0.5, label="final echo", lyrics=False)
E(g[B(251)], "filter", "OUTRO: dhol break, filter closes, echo to silence", end=g[B(267)] + 4)
end_t = g[B(267)] + 5

mix.master(OUT / f"{NAME}.wav", end_t)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(OUT / f"{NAME}.wav"), "-b:a", "256k", str(OUT / f"{NAME}.mp3")], check=True)
doc = {"title": mix.title, "durationSec": round(end_t, 3), "tracks": ["barsaat", "laavan", "mundian", "desi-boyz", "tunak"],
       "grid": {"beats": [round(t, 4) for t in g.t[: g.n + 1]]}, "segments": mix.segments,
       "events": sorted(mix.events, key=lambda e: e["t"]), "lyrics": mix.lyrics}
(OUT / f"{NAME}.json").write_text(json.dumps(doc, indent=1))
print(f"rendered {end_t:.0f}s, {len(mix.segments)} segments, {len(mix.events)} events")
