"""Short transitions and scratching."""
from __future__ import annotations

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb

from ..audio.drums import drum_layer
from ..audio.dsp import apply_fx, short_rms
from ..audio.fx import crash, spinback, whoosh
from ..audio.scratch import PHRASES, best_syllable, cut_sample, scratch
from ..paths import SR
from .listen import B, first_hook, full_beat, hook_line, phrase_at


class Cuts:
    """Short transitions: one song stops, the other comes in. Mixed into SetRenderer."""

    def scratch(self, slug, bar, at_beat, phrase=None, post=False, into="", word=None):
        """One bar of scratching the syllable that cuts best among the lines just sung before source bar `bar`. Dry: it stops dead."""
        mix, g, s, c = self.mix, self.g, self.songs[slug], self.cues[slug]
        lines = [l for l in c["loops"] if bar - 8 <= l["bar"] < bar]
        ln = lines or [l for l in [first_hook(c)] if l]
        if word or ln:
            w = word or best_syllable(s, [w for l in ln for w in l["words"]])
            smp, name = cut_sample(s.audio(["vocals"]), w["start"], self.rng), f"'{w['roman']}'"
        else:       # nothing sung: a hit of the beat is the sample
            smp, name = cut_sample(s.audio(None), s.beats[full_beat(s, bar - 1)] - 0.005, self.rng, breath=0.25), "the beat"
        if phrase is None:
            names = [p for p in PHRASES if p != "crab_build" and p != getattr(self, "last_scratch", None)]
            phrase = self.last_scratch = names[int(self.rng.integers(len(names)))]
        y = scratch(smp, (g[at_beat + 4] - g[at_beat]) / 4, phrase, self.rng)
        i = int(s.beats[self.sbeat(slug, max(0, bar - 4))] * SR)
        ref = np.sqrt(np.mean(s.audio(None)[i: i + 6 * SR] ** 2)) * s.gain
        y *= min(2.0, 1.15 * ref / (np.percentile(short_rms(y), 90) + 1e-6))       # on top of the beat, not over it
        (mix.add_post if post else mix.add)(y, g[at_beat])
        mix.event(g[at_beat], "stutter", f"SCRATCH ({phrase.replace('_', ' ')}) {name}{into}", end=g[at_beat + 4], slug=slug)

    def scratch_vocal(self, a, b):
        """A's word gets scratched, B's line comes in a cappella (with a swell), beat drops."""
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ka = self.sbeat(a.slug, a.exit)
        mix.place(sA, ka, 4, g, B(m), label=f"{cA['title']}")
        mix.place(sA, ka + 4, 4, g, B(m + 1), stems=["drums"], lyrics=False, fade_out=0.03, label=f"{cA['title']} drums")
        mix.place(sA, ka + 4, 4, g, B(m + 1), stems=["bass", "other"], gain=0.55, lyrics=False, fade_out=0.03, label=f"{cA['title']} music stays under the scratch")
        self.scratch(a.slug, a.exit, B(m + 1))
        lead = b.pay - b.enter
        drum_layer(mix, g, B(m + 2), lead, self.style_for(b.slug), level=0.65, fade_bars=0, label="DJ DRUMS, light, so the a cappella never hangs in nothing")
        got = self.vocal_in(b, m + 2 + lead, lead, 0, gain=1.1, label=f"{cB['title']} a cappella")
        if got is None:
            mix.place(sB, self.sbeat(b.slug, b.enter), B(lead), g, B(m + 2), stems=["vocals", "bass", "other"], hp=(700, 100), label=f"{cB['title']} build (filtered)")
        else:
            mix.place(sB, self.sbeat(b.slug, b.enter), B(lead), g, B(m + 2), stems=["other"], hp=(1500, 300), gain=0.85, fade_in=0.5, lyrics=False, label=f"{cB['title']} music hint")
            self.riser(b.slug, g[B(m + lead)], g[B(m + 2 + lead)], 0.14)
        # the scratch stops dead, so a real beat has to be there the moment it does
        d = sB.audio(["drums"])
        level = lambda bar, n: float(np.percentile(short_rms(d[int(sB.beats[self.sbeat(b.slug, bar)] * SR): int(sB.beats[self.sbeat(b.slug, bar) + 4 * n] * SR)]), 30))
        lab = f"{cB['title']} drums under the line"
        if level(b.enter, 1) > 0.4 * level(b.pay, 2):
            self.beats_only(b.slug, b.enter, lead, B(m + 2), hp=(200, 100), env=((0, 0.75), (1, 0.95)), label=lab)
        else:       # few or no drums there yet: borrow the ones from its drop, thinned out so the drop still lands
            for k in range(0, lead, 2):
                n = min(2, lead - k)
                mix.place(sB, self.sbeat(b.slug, b.pay), 4 * n, g, B(m + 2 + k), stems=["drums"], hp=(200, 150), gain=0.7 + 0.15 * k / lead,
                          lyrics=False, label=lab)
        mix.event(g[B(m + 2)], "blend", f"SCRATCH + VOCAL: {cB['title']}'s line comes in a cappella", end=g[B(m + 2 + lead)], slug=b.slug)
        self.payoff(m + 2 + lead, b.slug)

    def rewind(self, a, b):
        mix, g = self.mix, self.g
        sA, cA, cB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ka = self.sbeat(a.slug, a.exit)
        seg = mix.place(sA, ka, 6, g, B(m), fade_out=0.05, label=f"{cA['title']} (before the rewind)").result()
        t0 = g[B(m, 6)]
        sp = spinback(seg, seconds=g[B(m + 2)] - t0)
        mix.add(sp, t0, sA.gain)
        mix.event(t0, "rewind", "REWIND: vinyl spin-back", end=g[B(m + 2)], slug=a.slug)
        lead = b.pay - b.enter
        if phrase_at(cB, b.enter)["energy"] < 0.45:     # a nearly empty build after a hard cut needs a pulse to hold on to
            drum_layer(mix, g, B(m + 2), lead, self.style_for(b.slug), level=0.45, fade_bars=0, label="DJ DRUMS carry the quiet build")
        mix.add(crash(gain=0.16), g[B(m + 2)])
        mix.place(self.songs[b.slug], self.sbeat(b.slug, b.enter), B(lead), g, B(m + 2), label=f"{cB['title']} build")
        mix.event(g[B(m + 2)], "cut", f"CUT to the build in front of {cB['title']}'s {b.land}", slug=b.slug)
        self.payoff(m + 2 + lead, b.slug)

    def echo_cut(self, a, b):
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        mix.place(sA, self.sbeat(a.slug, a.exit), 8, g, B(m), lp=(14000, 1200), label=f"{cA['title']} last 2 bars (LPF)")
        ln = hook_line(cA, a.exit - 4, a.exit)
        beatB = 60 / cB["bpm"]
        t_cut = g[B(m + 2)]
        if ln is None:
            t_src = sA.a["bars"][a.exit + 1]["start"] + 2 * 60 / cA["bpm"]
            w = {"start": t_src, "end": t_src + 0.4, "roman": "(last beat)"}
            t_at = g[B(m + 1, 2)]
        else:
            w = sA.refine_onset(dict(ln["words"][0]))
            t_at = g[B(m + 1)]
        v = sA.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.4, w["end"] - w["start"] + 0.08)) * SR)]
        tail = apply_fx(v, Pedalboard([Delay(delay_seconds=beatB, feedback=0.5, mix=0.6), Reverb(room_size=0.8, wet_level=0.4, dry_level=0.8)]))
        mix.add_post(tail, t_at, sA.gain * 0.85)
        mix.event(t_at, "echo-out", f"ECHO THROW '{w['roman']}' on {cB['title']}'s tempo", end=t_at + len(tail) / SR, slug=a.slug)
        wh = whoosh(2 * beatB * 2, gain=0.2)
        mix.add(wh, t_cut - len(wh) / SR)
        lead = b.pay - b.enter
        if phrase_at(cB, b.enter)["energy"] < 0.45:     # a nearly empty build after a hard cut needs a pulse to hold on to
            drum_layer(mix, g, B(m + 2), lead, self.style_for(b.slug), level=0.45, fade_bars=0, label="DJ DRUMS carry the quiet build")
        mix.place(sB, self.sbeat(b.slug, b.enter), B(lead), g, B(m + 2), fade_in=0.5, label=f"{cB['title']} build")
        mix.event(t_cut, "cut", f"CUT to {cB['title']}'s build ({cA['bpm']:.0f} -> {cB['bpm']:.0f} BPM)", slug=b.slug)
        self.payoff(m + 2 + lead, b.slug, gap=self.rng.random() < 0.6)
