"""LICDJ remix v3 — v2 plus Gemini critique-v2 fixes (min 1/2-beat stutters, whole-word chops, Mundian drums under intro, full drum swap).

Changes vs v1:
- Stutters: slices snap to real vocal onsets, never shorter than 1/4 beat, no chipmunk pitch ramp.
- Stem swap: 8 bars (was 16), Barsaat bass muted, 'other' high-passed at 180 Hz.
- Hold before drops is true silence (master mute); air horn replaced by crash + sub drop.
- Chammak -> Tunak: ramp to 146 (not 150), 'hey' stutter + echo throw instead of glitchy roll + brake.
- Tunak -> Mundian: echo tail decays in a gap before Mundian (no 150-over-98 overlap); Mundian intro 4 bars.
- Mundian -> Badtameez: Mundian high-passed at 250 Hz while Badtameez drums come in.
- Tunak -1.5 dB; Barsaat outro plays to the real end of the song after a clean gap.
"""
from __future__ import annotations

import json
import subprocess

import numpy as np
from pedalboard import Delay, HighpassFilter, Pedalboard, Reverb

from .analyze import DATA, SR
from .engine import Grid, Mix, Song, crash, echo_fx, fade, noise_riser, sub_drop

OUT = DATA / "remix"
VER = "v3"

bars = Song("barsaat")
cham = Song("chammak-challo")
tun = Song("tunak")
tun.gain *= 10 ** (-1.5 / 20)
mun = Song("mundian")
bad = Song("badtameez-dil")
B = lambda bar, beat=0: bar * 4 + beat

# ---------------------------------------------------------------- grid
g = Grid(0.0)
g.add(B(24), 135.98)            # 0-11 Barsaat, 12-19 swap, 20-23 build
g.add(B(12), 135.98)            # 24-35 Chammak chorus
g.add(B(8), 135.98, 146.0)      # 36-43 ramp
g.add(B(2), 146.0)              # 44 hey stutter, 45 echo throw
ALAAP = (tun.beats[18], tun.beats[22])
g.gap(ALAAP[1] - ALAAP[0])
g.add(B(16), 150.0)             # 46-61 Tunak drop
g.add(B(1), 150.0)              # 62 tunaka stutter
g.add(B(8), 150.0)              # 63-70 Tunak section 2 (+ echo out at 70)
g.gap(2.2)                      # echo tail decays, no tempo overlap
g.add(B(15), 98.05)             # 71-85 Mundian (from its bar 4)
g.add(B(8), 98.05, 105.98)      # 86-93 ramp, Badtameez drums under HPF'd Mundian
g.add(B(19), 105.98)            # 94-101 Badtameez intro, 102 stutter, 103-110 chorus, 111-112 fade
g.gap(1.5)
outro_src0 = 380
outro_n = len(bars.beats) - 1 - outro_src0
g.add(outro_n, 135.98)          # 113- Barsaat outro

mix = Mix(seconds=g[g.n] + 25, title="Heartbreak to Baraat (LICDJ v3)")
E = mix.event

# ---------------------------------------------------------------- 1. Barsaat (from its bar 4)
mix.place(bars, B(4), B(12), g, B(0), label="Barsaat")
E(g[B(0)], "note", "Barsaat: ukulele + sad verse", end=g[B(12)], slug="barsaat")

# ---------------------------------------------------------------- 2. stem swap (8 bars)
mix.place(cham, 112, 4, g, B(11), stems=["drums"], hp=(3000, 40), gain=0.8, label="Chammak drums (HPF opens)", lyrics=False)
mix.place(bars, B(16), B(8), g, B(12), stems=["vocals"], label="Barsaat vocals")
mix.place(bars, B(16), B(8), g, B(12), stems=["other"], hp=(180, 180), gain=0.9, label="Barsaat ukulele/synth (HPF 180)", lyrics=False)
mix.place(cham, 116, B(8), g, B(12), stems=["drums"], label="Chammak drums", lyrics=False)
E(g[B(11)], "filter", "HPF sweep opens Chammak drums", end=g[B(12)], slug="chammak-challo")
E(g[B(12)], "stem-swap", "STEM SWAP: Barsaat vocal + ukulele over Chammak Challo drums (Barsaat bass muted)",
  end=g[B(20)], slug="barsaat")

# ---------------------------------------------------------------- 3. build
mix.place(bars, B(24), 4, g, B(20), stems=["vocals"], fx=echo_fx(g.beat_len(B(20)), feedback=0.45), tail_beats=6, gain=0.6,
          label="Barsaat 'aavegi' echo", lyrics=False)
mix.place(cham, 148, 8, g, B(20), stems=["drums"], lp=(16000, 300), gain=0.9, label="Chammak drums (LPF closing)", lyrics=False)
w = bars.refine_onset(bars.find_word("barsaat"))
mix.stutter(bars, w, g, B(20), [2, 2, 1, 1, 1, 1] + [.5] * 8 + [1, 1, 1], stems=("vocals",), gain=1.1, pitch_rise=3,
            label="STUTTER 'barsaat... barsa-barsa-bar-bar'")
mix.add(noise_riser(g[B(23, 3)] - g[B(20)]), g[B(20)])
E(g[B(20)], "riser", "Noise riser + LPF build", end=g[B(23, 3)])
mix.mute(g[B(23, 3)], g[B(24)])
E(g[B(23, 3)], "note", "HOLD: one beat of true silence", end=g[B(24)])

# ---------------------------------------------------------------- 4. Chammak drop
mix.place(cham, 116, B(12), g, B(24), label="Chammak Challo chorus")
mix.add(crash(), g[B(24)])
mix.add(sub_drop(), g[B(24)])
E(g[B(24)], "drop", "DROP: Chammak Challo chorus", slug="chammak-challo")

# ---------------------------------------------------------------- 5. ramp, hey stutter, echo throw
mix.place(cham, 164, B(8), g, B(36), label="Chammak verse (ramp 136->146)")
E(g[B(36)], "tempo-ramp", "TEMPO RAMP 136 -> 146", end=g[B(44)], detail="C min (5A) -> Eb maj (5B): relative keys")
mix.place(cham, 196, 4, g, B(44), stems=["drums", "bass"], label="Chammak drums", lyrics=False)
hey = cham.refine_onset(cham.find_word("hey", after=68.4))
hey = {**hey, "end": hey["start"] + 0.32}
mix.stutter(cham, hey, g, B(44), [1, 1, 1, 1], stems=("vocals",), gain=1.2, label="'HEY! HEY! HEY! HEY!'")
s = cham.audio(["vocals"])[int(hey["start"] * SR): int((hey["start"] + 0.35) * SR)]
s = fade(s, 0, int(0.03 * SR))
beat = g.beat_len(B(45))
throw = Pedalboard([Delay(delay_seconds=beat, feedback=0.55, mix=0.6), Reverb(room_size=0.9, wet_level=0.5, dry_level=0.8)])
tail = throw(np.concatenate([s, np.zeros((int(3.5 * SR), 2), np.float32)]).T, SR).T
mix.add(tail * cham.gain * 1.2, g[B(45)])
E(g[B(45)], "echo-out", "ECHO THROW on 'HEY!' into reverb wash", end=g[B(45)] + 3, slug="chammak-challo")

# ---------------------------------------------------------------- 6. Tunak
alaap = tun.audio(None)[int(ALAAP[0] * SR): int(ALAAP[1] * SR)]
t_al = g[B(46)] - len(alaap) / SR
mix.add(fade(alaap, int(0.4 * SR), 0) * tun.gain, t_al)
E(t_al, "note", "Tunak alaap in free time", end=g[B(46)], slug="tunak")
mix.place(tun, 22, B(16), g, B(46), label="Tunak Tunak Tun")
mix.add(crash(), g[B(46)])
mix.add(sub_drop(), g[B(46)])
E(g[B(46)], "drop", "DROP: 'tunaka tunaka tun'", slug="tunak")
mix.place(tun, 86, 4, g, B(62), stems=["drums", "bass"], label="Tunak drums", lyrics=False)
wt = {"start": tun.beats[134] - 0.03, "end": tun.beats[134] + 0.8, "roman": "tunaka"}  # chop whole 'tunaka' units on the beat
mix.stutter(tun, wt, g, B(62), [2, 1, 1], stems=("vocals",), gain=1.2, label="STUTTER 'tunaka tunaka, tunaka, tunaka'")
mix.place(tun, 134, B(7), g, B(63), label="Tunak section 2")
mix.place(tun, 162, 4, g, B(70), fx=echo_fx(g.beat_len(B(70)), feedback=0.5, mix=0.5), tail_beats=5, label="Tunak ECHO OUT")
E(g[B(70)], "echo-out", "ECHO OUT, tail decays before Mundian (no tempo overlap)", end=g[B(71)], slug="tunak")

# ---------------------------------------------------------------- 7. Mundian (same key 5B), 4-bar tumbi intro
mix.place(mun, 16, B(15), g, B(71), label="Mundian To Bach Ke")
mix.place(mun, 76, B(4), g, B(71), stems=["drums"], gain=0.75, fade_in=0.25, label="Mundian groove drums under tumbi intro", lyrics=False)
mix.add(sub_drop(), g[B(71)])
mix.add(crash(), g[B(71)])
E(g[B(71)], "cut", "Mundian tumbi riff (98 BPM, Eb maj like Tunak)", slug="mundian")

# ---------------------------------------------------------------- 8. ramp into Badtameez
mix.place(mun, 76, B(4), g, B(86), label="Mundian groove (ramp 98->106)")
mix.place(mun, 92, B(3), g, B(90), stems=["vocals", "other"], label="Mundian tumbi + vocals only (drums/bass muted)")
mix.place(mun, 104, 4, g, B(93), stems=["vocals", "other"], fx=echo_fx(g.beat_len(B(93))), tail_beats=4, label="Mundian echo out", lyrics=False)
E(g[B(86)], "tempo-ramp", "TEMPO RAMP 98 -> 106", end=g[B(94)])
mix.place(bad, 128, B(4), g, B(90), stems=["drums"], hp=(1500, 30), gain=0.9, label="Badtameez drums (HPF opens)", lyrics=False)
E(g[B(90)], "blend", "Drum swap: Mundian drums+bass muted, Badtameez drums in", end=g[B(94)], slug="badtameez-dil")
mix.place(bad, 4, B(8), g, B(94), label="Badtameez Dil intro")
mix.add(crash(), g[B(94)])
E(g[B(94)], "drop", "'Get up on your feet!'", slug="badtameez-dil")
mix.place(bad, 36, 4, g, B(102), stems=["drums", "bass"], label="Badtameez drums", lyrics=False)
wb = bad.refine_onset(bad.find_word("badatamiiz", after=86.0))
wb = {**wb, "end": wb["start"] + 0.78}  # full word 'badtameez'
mix.stutter(bad, wb, g, B(102), [2, 1, .5, .5], stems=("vocals",), gain=1.2,
            label="STUTTER 'badtameez, badta, bad, bad'")
mix.place(bad, 128, B(8), g, B(103), label="Badtameez Dil chorus")
mix.add(crash(), g[B(103)])
mix.add(sub_drop(), g[B(103)])
E(g[B(103)], "drop", "DROP: 'badtameez dil maane na'", slug="badtameez-dil")
mix.place(bad, 160, B(2), g, B(111), lp=(16000, 250), fx=echo_fx(g.beat_len(B(111))), tail_beats=6, label="Badtameez fades (LPF + echo)")
E(g[B(111)], "filter", "LPF closes, echo decays fully", end=g[B(113)], slug="badtameez-dil")

# ---------------------------------------------------------------- 9. Barsaat outro to the real end
mix.place(bars, outro_src0, outro_n, g, B(113), label="Barsaat outro: 'kisa banjaara tha re tu'")
rest = bars.audio(None)[int(bars.beats[-1] * SR):]
end_beat = g[B(113) + outro_n]
mix.add(fade(rest, 0, int(min(1.5, len(rest) / SR / 2) * SR)) * bars.gain, end_beat)
E(g[B(113)], "note", "FULL CIRCLE: Barsaat's sad outro", slug="barsaat")
end_t = end_beat + len(rest) / SR + 0.5

mix.master(OUT / f"remix-{VER}.wav", end_t)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(OUT / f"remix-{VER}.wav"), "-b:a", "256k", str(OUT / f"remix-{VER}.mp3")], check=True)
doc = {"title": mix.title, "version": VER, "durationSec": round(end_t, 3),
       "tracks": ["barsaat", "chammak-challo", "tunak", "mundian", "badtameez-dil"],
       "grid": {"beats": [round(t, 4) for t in g.t[: g.n + 1]]},
       "segments": mix.segments, "events": sorted(mix.events, key=lambda e: e["t"]), "lyrics": mix.lyrics}
(OUT / f"remix-{VER}.json").write_text(json.dumps(doc, indent=1))
print(f"rendered {end_t:.1f}s, {len(mix.segments)} segments, {len(mix.events)} events")
