"""Long transitions."""
from __future__ import annotations

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb

from ..audio.drums import drum_layer
from ..audio.dsp import apply_fx, fade, sweep_filter
from ..audio.fx import boom, crash, noise_riser, reverse_cymbal
from ..paths import SR
from ..theory import key_score
from .listen import B, best_loop, drums_at, first_hook, full_beat, glue, holes, hook_line, punjabi, tonic_hz


class Blends:
    """Long transitions: both songs share the floor for a while. Mixed into SetRenderer."""

    def medley(self, a, b):
        """Mashup: A's singer is done, its music plays on, and B's singer takes it over for a verse or two. Half way the rhythm sections
        swap on the phrase, A's melody closes while B's opens, and by the landing it is simply B's song."""
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m, V = self.m[a.slug]["exit"], b.med
        half = V // 2
        key_ok = key_score(cA["key"]["camelot"], cB["key"]["camelot"]) >= 0.85
        # A's music: straight on while the song has it, otherwise its best two bars round and round
        straight = a.exit + V <= len(sA.a["bars"]) - 1 and holes(sA, a.exit, V, ["drums", "bass", "other"]) < 0.3 and drums_at(cA, a.exit, a.exit + half) >= 0.4
        lp = None if straight else best_loop(sA, a.exit, ["drums", "bass", "other"])
        for k in range(0, V, 2):
            src = self.sbeat(a.slug, a.exit + k if straight else lp)
            x0, x1 = k / V, (k + 2) / V
            if k < half:
                mix.place(sA, src, 8, g, B(m + k), stems=["drums", "bass"] if key_ok or k < 2 else ["drums"], lyrics=False, label=f"{cA['title']} beat")
            lv = [float(np.interp(x, [0, 0.5, 1], [1, 0.9, 0] if key_ok else [1, 0, 0])) for x in (x0, x1)]
            if max(lv) > 0.02:
                f = [float(np.interp(x, [0, 0.5, 1], [16000, 12000, 700])) for x in (x0, x1)]
                mix.place(sA, src, 8, g, B(m + k), stems=["other"], lp=tuple(f), env=[(0, lv[0]), (8, lv[1])], lyrics=False, label=f"{cA['title']} music")
        self.a_vocal_fade(a, m, 4)
        # B's voice, from the head of its line
        got = self.vocal_in(b, m + V, V, 0, gain=1.1, label=f"{cB['title']} vocals over {cA['title']}")
        kb = self.sbeat(b.slug, b.enter)
        # B's band: a hint of the melody first (it carries the harmony if the keys differ), the rhythm section at half way
        mix.place(sB, kb, B(half), g, B(m), stems=["other"], hp=(900, 350), env=[(0, 0.0), (B(half), 0.3 if key_ok else 0.85)], lyrics=False,
                  label=f"{cB['title']} melody creeping in")
        mix.place(sB, kb + B(half), B(V - half), g, B(m + half), stems=["other"], hp=(350, 40), env=[(0, 0.3 if key_ok else 0.85), (B(V - half) * 0.7, 1), (B(V - half), 1)],
                  lyrics=False, label=f"{cB['title']} melody")
        self.beats_only(b.slug, b.enter + half, V - half, B(m + half), label=f"{cB['title']} drums take over")
        mix.place(sB, kb + B(half), B(V - half), g, B(m + half), stems=["bass"], fade_in=0.2, lyrics=False, label=f"{cB['title']} bass")
        mix.add(crash(gain=0.1), g[B(m + half)])
        mix.event(g[B(m)], "blend", f"MEDLEY: {cB['title']}'s voice over {cA['title']}'s music ({V} bars)" + (f" ('{got[1]['roman']}')" if got else ""),
                  end=g[B(m + half)], slug=b.slug)
        mix.event(g[B(m + half)], "blend", f"BANDS SWAP: {cB['title']}'s drums and bass take over underneath", end=g[B(m + V)], slug=b.slug)
        self.payoff(m + V, b.slug, gap=True)

    def dissolve(self, a, b):
        """Soft handover that works across any tempo: A loses its drums and melts into reverb, B's melody and voice step out of the haze."""
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ka, kb, lead = self.sbeat(a.slug, a.exit), self.sbeat(b.slug, b.enter), b.pay - b.enter
        mix.place(sA, ka, 8, g, B(m), stems=["drums", "bass"], lp=(9000, 250), env=[(0, 1), (8, 0)], lyrics=False, label=f"{cA['title']} beat leaves")
        mix.place(sA, ka, 16, g, B(m), stems=["other"], lp=(12000, 900), env=[(0, 1), (16, 0.3)], lyrics=False, label=f"{cA['title']} melts away")
        self.a_vocal_fade(a, m, 8)
        i0, i1 = int(sA.beats[ka] * SR), int(sA.beats[ka + 8] * SR)
        wash = apply_fx(fade(sA.audio(["other", "vocals"])[i0:i1], int(0.3 * SR), int(1.0 * SR)),
                        Pedalboard([Reverb(room_size=0.97, wet_level=0.8, dry_level=0.0)]), tail_s=6.0)
        mix.add(sweep_filter(wash, "lp", 6000, 900), g[B(m + 1)], sA.gain * 0.8)
        mix.event(g[B(m)], "blend", f"DISSOLVE: {cA['title']} melts into reverb", end=g[B(m + 4)], slug=a.slug)
        mix.place(sB, kb, B(lead), g, B(m + 4), stems=["other", "vocals"], fade_in=3, label=f"{cB['title']} steps out of it")
        mix.place(sB, kb, B(lead), g, B(m + 4), stems=["drums", "bass"], hp=(700, 30), env=[(0, 0), (B(lead), 1)], lyrics=False, label=f"{cB['title']} beat fades in")
        mix.event(g[B(m + 4)], "blend", f"{cB['title']} steps out of the haze, drums last", end=g[B(m + 4 + lead)], slug=b.slug)
        self.payoff(m + 4 + lead, b.slug, fill_kind=None)

    def loop_recipe(self, a, src_bar, m_from, bars, stems, label, end_roll=True):
        """A diverse loop over `bars` master bars: 2-bar -> 1-bar -> half-bar roll (or a pitch-rising 1-bar loop)."""
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA = self.songs[a.slug], self.cues[a.slug]
        recipes = {
            4: [[2, 1, 1], [2, 2], [1, 1, 1, 1], [2, 1, "roll"]],
            6: [[2, 2, 1, 1], [2, 1, 1, 1, "roll"], [2, 2, 1, "roll"]],
            8: [[2, 2, 2, 1, 1], [2, 2, 1, 1, 1, "roll"], [2, 2, 2, 1, "roll"]],
        }[bars]
        if not end_roll:
            recipes = [r for r in recipes if "roll" not in r] or recipes
        rec = recipes[int(rng.integers(len(recipes)))]
        mb = m_from
        src_bar = best_loop(sA, src_bar, stems)
        for step in rec:
            if step == "roll":
                kr = full_beat(sA, src_bar + 1, stems)
                w = {"start": sA.beats[kr], "end": sA.beats[kr] + g.beat_len(B(mb)), "roman": "(beat)"}
                mix.stutter(sA, w, g, B(mb), [1, 1, 0.5, 0.5, 0.25, 0.25, 0.25, 0.25], stems=tuple(stems) if stems else None, gain=1.0,
                            label="BEAT ROLL: 1 -> 1/2 -> 1/4 beat")
                mb += 1
                continue
            mix.place(sA, self.sbeat(a.slug, src_bar + (2 - step if step < 2 else 0)), B(step), g, B(mb), stems=stems, lyrics=False, fx=glue(),
                      label=f"{cA['title']} LOOP {step} bar{'s' if step > 1 else ''}")
            mb += step
        mix.event(g[B(m_from)], "loop", f"{label}: {' -> '.join(str(x) for x in rec)}", end=g[B(m_from + bars)], slug=a.slug)

    def loop_vocal(self, a, b):
        """Favourite: A's music loops (vocals out), B's line comes in over the loop, B's beat drops."""
        mix, g, rng = self.mix, self.g, self.rng
        cA, cB = self.cues[a.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        sA = self.songs[a.slug]
        key_ok = key_score(cA["key"]["camelot"], cB["key"]["camelot"]) >= 0.85
        mix.place(sA, self.sbeat(a.slug, self.groove(a, 2)), 8, g, B(m), stems=["drums", "bass", "other"], lyrics=False, label=f"{cA['title']} music")
        self.a_vocal_fade(a, m, 8)
        self.loop_recipe(a, self.groove(a, 2), m + 2, 6, ["drums", "bass", "other"] if key_ok else ["drums"], f"LOOP {cA['title']}'s music")
        if not key_ok:      # the keys clash, so A's melody leaves as B's arrives: there is always one of them on top of the drums
            lo = best_loop(sA, self.groove(a, 2), ["bass", "other"])
            mix.place(sA, self.sbeat(a.slug, lo), 8, g, B(m + 2), stems=["bass", "other"], lp=(14000, 500), env=[(0, 1), (8, 0)], lyrics=False, label=f"{cA['title']} melody leaves")
            k0 = min(6, b.pay)
            mix.place(self.songs[b.slug], self.sbeat(b.slug, b.pay - k0), B(k0), g, B(m + 8 - k0), stems=["other"], hp=(700, 150), env=[(0, 0.2), (8, 0.8), (B(k0), 1)],
                      lyrics=False, label=f"{cB['title']} melody arrives")
            drum_layer(mix, g, B(m + 2), 6, "four", level=0.3, fade_bars=0, label="PULSE keeps the loop moving")
        got = self.vocal_in(b, m + 8, 4, 0)
        mix.event(g[B(m)], "blend", f"LOOP + VOCAL: {cA['title']}'s music loops, {cB['title']}'s voice comes in"
                  + (f" ('{got[1]['roman']}')" if got else ""), end=g[B(m + 8)], slug=b.slug)
        self.riser(b.slug, g[B(m + 4)], g[B(m + 8)], 0.12)
        self.payoff(m + 8, b.slug, gap=rng.random() < 0.4)

    def loop_tease(self, a, b):
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ln = hook_line(cA, a.exit - 4, a.exit)
        loop_src = a.exit - 2 if ln is None else min(max(ln["bar"], a.exit - 4), a.exit - 2)
        if holes(sA, loop_src, 2) > 0.15:
            loop_src = best_loop(sA, loop_src, back=8)
        for r in range(2):
            mix.place(sA, self.sbeat(a.slug, loop_src), 8, g, B(m + 2 * r), lyrics=(r == 0), label=f"{cA['title']} LOOP 2 bars")
        mix.event(g[B(m)], "loop", f"LOOP the line just heard: '{ln['roman'] if ln else 'last 2 bars'}'", end=g[B(m + 4)], slug=a.slug)
        for r in range(3):
            mix.place(sA, self.sbeat(a.slug, loop_src + 1), 4, g, B(m + 4 + r), stems=["other", "vocals"],
                      lp=(8000 / (r + 1), 8000 / (r + 2)), lyrics=False, label=f"{cA['title']} LOOP 1 bar")
        if ln is not None:
            w = sA.refine_onset(dict(ln["words"][0]))
            mix.stutter(sA, w, g, B(m + 7), [1, 1, 0.5, 0.5] + [0.25] * 4, stems=("vocals",), gain=1.1, label=f"STUTTER '{w['roman']}' (line just heard)")
        else:
            self.scratch(a.slug, a.exit, B(m + 7))
        sb = self.sbeat(b.slug, b.pay - 4)
        mix.place(sB, sb, 16, g, B(m + 4), stems=["other"], env=[(0, 0.55), (16, 1)], label=f"{cB['title']} riff tease", lyrics=False)
        self.beats_only(b.slug, b.pay - 4, 4, B(m + 4), hp=(2500, 150), env=((0, 0.4), (1, 0.9)), label=f"{cB['title']} drums tease (HPF)")
        mix.event(g[B(m + 4)], "blend", f"TEASE: {cB['title']}'s riff under the loop", end=g[B(m + 8)], slug=b.slug)
        self.riser(b.slug, g[B(m + 4)], g[B(m + 8)], 0.16)
        self.payoff(m + 8, b.slug, gap=rng.random() < 0.5)

    def vocal_first(self, a, b):
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, cB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        key_ok = key_score(cA["key"]["camelot"], cB["key"]["camelot"]) >= 0.85
        mix.place(sA, self.sbeat(a.slug, self.groove(a, 8)), 32, g, B(m), stems=["drums", "bass", "other"] if key_ok else ["drums"], lyrics=False,
                  lp=(16000, 3000) if key_ok else None, label=f"{cA['title']} groove")
        if not key_ok:
            mix.place(sA, self.sbeat(a.slug, self.groove(a, 8)), 16, g, B(m), stems=["bass", "other"], fade_out=8, label=f"{cA['title']} music fading", lyrics=False)
        self.a_vocal_fade(a, m, 12)
        drum_layer(mix, g, B(m + 4), 4, self.style_for(b.slug), level=0.45, fade_bars=0, label="DJ DRUMS lift the groove under the voice")
        self.vocal_in(b, m + 8, 4, 0, gain=1.1)
        mix.event(g[B(m)], "blend", f"VOCALS FIRST: {cB['title']}'s voice rides {cA['title']}'s groove", end=g[B(m + 8)], slug=b.slug)
        self.payoff(m + 8, b.slug, gap=rng.random() < 0.6)

    def beat_bridge(self, a, b):
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ka = self.sbeat(a.slug, self.groove(a, 5))
        self.beats_only(a.slug, self.groove(a, 5), 4, B(m))
        mix.place(sA, ka + 16, 4, g, B(m + 4), stems=["drums"], fade_out=3, lyrics=False, label=f"{cA['title']} drums out")
        mix.place(sA, ka, 16, g, B(m), stems=["bass", "other", "vocals"], lp=(9000, 300), env=[(0, 1), (12, 0.6), (16, 0)],
                  label=f"{cA['title']} music strips away")
        kb = self.sbeat(b.slug, b.pay - 4)
        mix.place(sB, kb - 8, 8, g, B(m + 2), stems=["drums"], hp=(1500, 200), fade_in=2, lyrics=False, label=f"{cB['title']} drums creep in")
        self.beats_only(b.slug, b.pay - 4, 4, B(m + 4))
        mix.place(sB, kb + 8, 8, g, B(m + 6), stems=["bass"], fade_in=2, lyrics=False, label=f"{cB['title']} bass")
        mix.place(sB, kb + 8, 8, g, B(m + 6), stems=["other"], hp=(1200, 60), lyrics=False, label=f"{cB['title']} music rises")
        self.vocal_in(b, m + 8, 2, 0)
        mix.event(g[B(m)], "blend", f"BEAT BRIDGE: both strip to drums, {cA['title']}'s kit hands over to {cB['title']}'s, music rebuilds",
                  end=g[B(m + 8)], slug=b.slug)
        self.payoff(m + 8, b.slug, fill_kind=["toms", "dhol"][int(punjabi(cB))])

    def long_tease(self, a, b):
        """16 bars that promise the next song out loud: A and B trade bars (A stops, B's hook answers), then A loops while B's beat and
        riff take over, then everything climbs in pitch into the drop."""
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        src = self.groove(a, 8)
        ka, kb = self.sbeat(a.slug, src), self.sbeat(b.slug, b.pay)
        riff = ["other"] if holes(sB, b.pay, 2, ["other"]) < 0.4 else ["other", "vocals"]
        # 8 bars of question and answer: A plays 2 bars, its music steps back for 2 and B's hook answers over A's drums
        for r in range(2):
            q, at = ka + 16 * r, B(m + 4 * r)
            mix.place(sA, q, 8, g, at, label=f"{cA['title']} plays on")
            self.beats_only(a.slug, src + 4 * r + 2, 2, at + 8, label=f"{cA['title']} drums only")
            mix.place(sA, q + 8, 4, g, at + 8, stems=["bass", "other", "vocals"], env=[(0, 1), (1, 0.0), (4, 0.0)], lp=(6000, 400), lyrics=False,
                      label=f"{cA['title']} steps back")
            mix.place(sB, kb, 8, g, at + 8, stems=riff, hp=((700, 250), (350, 120))[r], gain=(0.9, 1.05)[r], fade_in=0.1, fade_out=0.5, lyrics=False,
                      label=f"{cB['title']}'s hook answers")
            rc = reverse_cymbal(2 * g.beat_len(at + 7), gain=0.22)
            mix.add(rc, g[at + 8] - len(rc) / SR)
            mix.event(g[at + 8], "tease", f"TEASE {r + 1}: the music steps back, {cB['title']}'s hook answers", end=g[at + 16], slug=b.slug)
        h = first_hook(cB)
        if h:       # B's hook word thrown across the gap at the end of each answer
            w = sB.refine_onset(dict(h["words"][0]))
            v = sB.audio(["vocals"])[int((w["start"] - 0.01) * SR): int((w["start"] + min(0.8, max(0.35, w["end"] - w["start"] + 0.05))) * SR)]
            for at in (B(m + 8) - 2, B(m + 12) - 2):
                shout = apply_fx(fade(v, 0, int(0.03 * SR)), Pedalboard([Delay(delay_seconds=g.beat_len(at) / 2, feedback=0.4, mix=0.4),
                                                                        Reverb(room_size=0.7, wet_level=0.3, dry_level=0.9)]))
                mix.add(shout, g[at], sB.gain * 0.95)
                mix.event(g[at], "echo-out", f"SHOUT: {cB['title']}'s '{w['roman']}' thrown in", end=g[at + 2], slug=b.slug)
        # 4 bars: A is down to a loop, B's kit and riff come up over it
        self.loop_recipe(a, a.exit - 2, m + 8, 4, ["drums", "bass", "other"], f"LOOP {cA['title']}", end_roll=False)
        self.beats_only(b.slug, b.pay, 4, B(m + 8), hp=(2000, 120), env=((0, 0.6), (1, 1)), label=f"{cB['title']} drums opening")
        mix.place(sB, kb, 16, g, B(m + 8), stems=["other"], hp=(900, 150), env=[(0, 0.6), (16, 1.0)], lyrics=False, label=f"{cB['title']} riff")
        # 4 bars: the climb
        kl = self.sbeat(a.slug, best_loop(sA, a.exit - 2, ["drums", "bass", "other"]))
        kr = full_beat(sA, a.exit - 1, ["drums", "bass", "other"], back=7)
        for r in range(2):
            mix.place(sA, kl + 4 * r, 4, g, B(m + 12 + r), stems=["drums", "bass", "other"], fx=glue(), pitch=2.0 * (1 + r), lyrics=False, label=f"{cA['title']} loop (+{2 + 2 * r} st)")
        w = {"start": sA.beats[kr], "end": sA.beats[kr] + g.beat_len(B(m + 14)), "roman": "(beat)"}
        mix.stutter(sA, w, g, B(m + 14), [1, 1, 0.5, 0.5, 0.5, 0.5] + [0.25] * 8 + [0.125] * 16, stems=("drums", "bass", "other"),
                    pitch_rise=12.0, label="PITCH-RISING ROLL")
        drum_layer(mix, g, B(m + 12), 4, "four", level=0.45, fade_bars=0, label="PULSE under the climb")
        mix.place(sB, kb, 16, g, B(m + 12), stems=["other"], hp=(400, 1800), env=[(0, 0.5), (16, 0.7)], lyrics=False, label=f"{cB['title']} riff rising with it")
        self.vocal_in(b, m + 16, 2, 0)
        mix.add(noise_riser(g[B(m + 16)] - g[B(m + 8)], gain=0.25), g[B(m + 8)])
        mix.event(g[B(m + 12)], "riser", f"RISER: {cA['title']}'s loop climbs a whole octave", end=g[B(m + 16)], slug=b.slug)
        self.payoff(m + 16, b.slug, gap=True, bars=4)
        mix.add(boom(tonic_hz(cB, 32.7), 2.0, 0.6), g[B(m + 16)])
