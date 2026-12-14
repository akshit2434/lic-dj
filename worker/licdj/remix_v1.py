"""LICDJ remix v1 — "Heartbreak to Baraat".

Barsaat -> (stem swap onto Chammak drums) -> barsaat stutter build -> Chammak Challo drop
-> tempo ramp + roll + brake -> Tunak alaap (free time) -> Tunak drop + tunaka stutter
-> echo out -> Mundian (same key 5B) -> ramp into Badtameez Dil + stutter -> Barsaat outro.

Hand-authored plan, executed by the beat-grid engine. Every number below is in bars/beats of the
master grid; source positions come from our analysis (beats, downbeats, aligned lyric words).

Usage: uv run python -m licdj.remix_v1
"""
from __future__ import annotations

import json

import numpy as np
import soundfile as sf

from .analyze import DATA, SR
from .engine import Grid, Mix, Song, air_horn, brake, echo_fx, fade, noise_riser, sub_drop

OUT = DATA / "remix"
OUT.mkdir(exist_ok=True)

bars = Song("barsaat")
cham = Song("chammak-challo")
tun = Song("tunak")
mun = Song("mundian")
bad = Song("badtameez-dil")

B = lambda bar, beat=0: bar * 4 + beat  # master beat index

# ---------------------------------------------------------------- master grid (tempo plan)
g = Grid(0.0)
g.add(B(36), 135.98)                 # bars 0-35   Barsaat (+ Chammak drums) + build
g.add(B(12), 135.98)                 # bars 36-47  Chammak chorus drop
g.add(B(8), 135.98, 150.0)           # bars 48-55  tempo ramp 136 -> 150
g.add(B(2), 150.0)                   # bars 56-57  roll + brake
ALAAP_SRC = (tun.beats[18], tun.beats[22])   # Tunak free-time alaap tail into the drop
g.gap(ALAAP_SRC[1] - ALAAP_SRC[0])
g.add(B(16), 150.0)                  # bars 58-73  Tunak drop
g.add(B(1), 150.0)                   # bar 74      tunaka stutter
g.add(B(8), 150.0)                   # bars 75-82  Tunak section 2 (+ echo out)
g.add(B(19), 98.05)                  # bars 83-101 Mundian (cut, same key 5B)
g.add(B(8), 98.05, 105.98)           # bars 102-109 ramp 98 -> 106, Badtameez drums sneak in
g.add(B(19), 105.98)                 # bars 110-128 Badtameez Dil
outro_src0 = 380                     # Barsaat beat index of downbeat #95 (167.7 s)
outro_n = len(bars.beats) - 1 - outro_src0
g.add(outro_n + 8, 135.98)           # bars 129-   Barsaat outro (native tempo)

mix = Mix(seconds=g[g.n] + 20, title="Heartbreak to Baraat (LICDJ v1)")
E = mix.event

# ---------------------------------------------------------------- 1. Barsaat, sad and pure
mix.place(bars, 0, B(16), g, B(0), stems=["drums"], fade_out=0.5, label="Barsaat drums", lyrics=False)
mix.place(bars, 0, B(32), g, B(0), stems=["bass", "other", "vocals"], label="Barsaat (no drums after bar 16)")
E(g[B(0)], "note", "Barsaat: ukulele intro, sad verse", end=g[B(16)], slug="barsaat")

# ---------------------------------------------------------------- 2. stem swap: Barsaat vox on Chammak drums
mix.place(cham, 116 - 4, 4, g, B(15), stems=["drums"], hp=(3000, 40), gain=0.8, label="Chammak drums (filter in)", lyrics=False)
mix.place(cham, 116, B(16), g, B(16), stems=["drums"], gain=0.95, label="Chammak drums under Barsaat", lyrics=False)
E(g[B(15)], "filter", "HPF sweep opens Chammak drums", end=g[B(16)], slug="chammak-challo")
E(g[B(16)], "stem-swap", "STEM SWAP: Barsaat vocals over Chammak Challo drums", end=g[B(32)], slug="barsaat",
  detail="Barsaat 136 BPM, Chammak 134 BPM (1.5% stretch). Drums are keyless, so G maj vs C min doesn't clash.")

# ---------------------------------------------------------------- 3. build: "barsaat" stutter + riser + hold
w_bar = bars.find_word("barsaat")
mix.place(bars, 31 * 4, 4, g, B(31), stems=["vocals"], fx=echo_fx(g.beat_len(B(31))), tail_beats=8, gain=0.55,
          label="Barsaat vocal echo tail", lyrics=False)
mix.place(cham, 116 + 64, 8, g, B(32), stems=["drums"], lp=(16000, 300), gain=0.9, label="Chammak drums (LPF closing)", lyrics=False)
E(g[B(32)], "filter", "LPF closes on drums", end=g[B(34)], slug="chammak-challo")
end = mix.stutter(bars, w_bar, g, B(32), [2, 2, 1, 1, 1, 1, .5, .5, .5, .5, .5, .5, .5, .5, .25, .25, .25, .25, .25, .25, .25, .25,
                                          .125, .125, .125, .125, .125, .125, .125, .125], stems=("vocals",), gain=1.1, pitch_rise=7,
                  label="STUTTER 'bar-bar-barsaat' (rising +7 st)")
mix.add(noise_riser(g[B(35, 3)] - g[B(32)]), g[B(32)])
E(g[B(32)], "riser", "Noise riser", end=g[B(35, 3)])
E(g[B(35, 3)], "note", "HOLD: one beat of silence", end=g[B(36)])

# ---------------------------------------------------------------- 4. DROP: Chammak Challo chorus
mix.place(cham, 116, B(12), g, B(36), label="Chammak Challo chorus")
mix.add(air_horn(), g[B(36)])
mix.add(sub_drop(), g[B(36)])
E(g[B(36)], "drop", "DROP: Chammak Challo 'wanna be my chammak challo' + air horn", slug="chammak-challo")

# ---------------------------------------------------------------- 5. tempo ramp, roll, brake
mix.place(cham, 164, B(8), g, B(48), label="Chammak verse (ramping 136->150)")
E(g[B(48)], "tempo-ramp", "TEMPO RAMP 136 -> 150 BPM", end=g[B(56)], detail="Chammak C min (5A) -> Tunak Eb maj (5B): relative keys")
roll_src = {"start": cham.beats[196], "end": cham.beats[197], "roman": "hey"}
mix.stutter(cham, roll_src, g, B(56), [1, 1, .5, .5, .5, .5, .25, .25, .25, .25, .25, .25, .25, .25, .125, .125, .125, .125, .125, .125, .125, .125],
            stems=None, gain=0.9, label="BEAT ROLL (1 -> 1/2 -> 1/4 -> 1/8)")
seg = cham.audio(None)[int(cham.beats[200] * SR): int((cham.beats[200] + 3) * SR)]
mix.add(brake(seg, 1.1) * cham.gain, g[B(57, 3)])
E(g[B(57, 3)], "brake", "TURNTABLE BRAKE", end=g[B(57, 3)] + 1.1)

# ---------------------------------------------------------------- 6. Tunak: alaap (free time) then DROP
alaap = tun.audio(None)[int(ALAAP_SRC[0] * SR): int(ALAAP_SRC[1] * SR)]
t_alaap = g[B(58)] - len(alaap) / SR
mix.add(fade(alaap, int(0.3 * SR), 0) * tun.gain, t_alaap)
E(t_alaap, "note", "Tunak alaap in free time (no beat)", end=g[B(58)], slug="tunak")
mix.place(tun, 22, B(16), g, B(58), label="Tunak Tunak Tun")
mix.add(air_horn(), g[B(58)])
mix.add(sub_drop(), g[B(58)])
E(g[B(58)], "drop", "DROP: 'tunaka tunaka tun'", slug="tunak")

# bar 74: tunaka machine-gun stutter over Tunak drums
mix.place(tun, 22 + 64, 4, g, B(74), stems=["drums", "bass"], label="Tunak drums", lyrics=False)
w_tun = tun.find_word("tunaka", after=73.0)
mix.stutter(tun, w_tun, g, B(74), [.5, .5] + [.25] * 4 + [.125] * 8, stems=("vocals",), gain=1.2, pitch_rise=3,
            label="STUTTER 'tu-tu-tunaka' machine gun")
E(g[B(74, 3)], "note", "HOLD", end=g[B(75)])
mix.place(tun, 134, B(7), g, B(75), label="Tunak section 2")
mix.place(tun, 134 + 28, 4, g, B(82), fx=echo_fx(g.beat_len(B(82)), feedback=0.6, mix=0.5), tail_beats=10,
          label="Tunak 'da da da' ECHO OUT", fade_out=0)
E(g[B(82)], "echo-out", "ECHO OUT on 'da da da'", end=g[B(83)] + 2, slug="tunak")

# ---------------------------------------------------------------- 7. Mundian (cut, same key 5B)
mix.place(mun, 0, B(19), g, B(83), label="Mundian To Bach Ke")
E(g[B(83)], "cut", "CUT to Mundian tumbi (150 -> 98 BPM, both Eb maj 5B)", slug="mundian")
E(g[B(91)], "note", "Vocals in exactly at bar 8", slug="mundian")

# ---------------------------------------------------------------- 8. ramp into Badtameez Dil
mix.place(mun, 76, B(7), g, B(102), label="Mundian groove (ramping 98->106)")
mix.place(mun, 76 + 28, 4, g, B(109), fx=echo_fx(g.beat_len(B(109))), tail_beats=6, label="Mundian echo out", lyrics=False)
E(g[B(102)], "tempo-ramp", "TEMPO RAMP 98 -> 106 BPM", end=g[B(110)])
mix.place(bad, 128, B(4), g, B(106), stems=["drums"], hp=(2500, 30), gain=0.85, label="Badtameez drums sneak in (HPF)", lyrics=False)
E(g[B(106)], "blend", "Badtameez Dil drums under Mundian (drums only: Eb maj vs D min would clash)", end=g[B(110)], slug="badtameez-dil")
mix.place(bad, 4, B(8), g, B(110), label="Badtameez Dil intro")
mix.add(air_horn(), g[B(110)])
E(g[B(110)], "drop", "'Get up on your feet!'", slug="badtameez-dil")

mix.place(bad, 36, 4, g, B(118), stems=["drums", "bass"], label="Badtameez drums", lyrics=False)
w_bad = bad.find_word("badatamiiz", after=86.0)
mix.stutter(bad, w_bad, g, B(118), [.5, .5] + [.25] * 4 + [.125] * 8, stems=("vocals",), gain=1.2, pitch_rise=2,
            label="STUTTER 'ba-ba-badtameez'")
E(g[B(118, 3)], "note", "HOLD", end=g[B(119)])
mix.place(bad, 128, B(8), g, B(119), label="Badtameez Dil chorus")
mix.add(sub_drop(), g[B(119)])
E(g[B(119)], "drop", "DROP: 'badtameez dil maane na'", slug="badtameez-dil")
mix.place(bad, 160, B(2), g, B(127), lp=(16000, 250), fx=echo_fx(g.beat_len(B(127))), tail_beats=8, label="Badtameez fades (LPF + echo)")
E(g[B(127)], "filter", "LPF closes, echo tail", end=g[B(129)] + 2, slug="badtameez-dil")

# ---------------------------------------------------------------- 9. full circle: Barsaat outro
mix.place(bars, outro_src0, outro_n, g, B(129), fade_in=2, label="Barsaat outro: 'kisa banjaara tha re tu'")
E(g[B(129)], "note", "FULL CIRCLE: back to Barsaat's sad outro", slug="barsaat")

end_t = g[B(129) + outro_n] + 3
y = mix.master(OUT / "remix.wav", end_t)
import subprocess
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(OUT / "remix.wav"), "-b:a", "256k", str(OUT / "remix.mp3")], check=True)

doc = {
    "title": mix.title, "durationSec": round(end_t, 3),
    "tracks": ["barsaat", "chammak-challo", "tunak", "mundian", "badtameez-dil"],
    "grid": {"beats": [round(t, 4) for t in g.t[: g.n + 1]]},
    "segments": mix.segments, "events": sorted(mix.events, key=lambda e: e["t"]), "lyrics": mix.lyrics,
}
(OUT / "remix.json").write_text(json.dumps(doc, indent=1))
print(f"rendered {end_t:.1f}s, {len(mix.segments)} segments, {len(mix.events)} events, {len(mix.lyrics)} lyric lines")
