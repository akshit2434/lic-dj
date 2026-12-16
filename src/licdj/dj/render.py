"""From plan to sound."""
from __future__ import annotations

import numpy as np

from ..audio.drums import drum_layer, fill
from ..audio.fx import crash, noise_riser, reverse_cymbal, reverse_swell, sub_drop
from .bigs import BigMoments
from .blends import Blends
from .body import SongBody
from .catalog import MELT, OVERLAP, SOLO_BARS
from .cuts import Cuts
from .flow import heat
from .listen import B, best_loop, drums_at, holes, line_head, phrase_at, punjabi
from .plan import melt_tail_bars, roll_melt
from ..grid import Grid
from ..mix import Mix
from ..paths import SR
from ..song import Song


class SetRenderer(SongBody, Blends, Cuts, BigMoments):
    """Lays a list of planned songs (legs) out on one beat grid and renders them."""

    def __init__(self, legs, cues, rng):
        self.legs, self.cues, self.rng = legs, cues, rng
        self.songs = {l.slug: Song(l.slug) for l in legs}
        self.g = Grid(0.0)
        self.m = {}
        self.last_style = None
        self.spec = {}

    def sbeat(self, slug, bar):
        s = self.songs[slug]
        return s.beat_index(s.a["bars"][min(bar, len(s.a["bars"]) - 1)]["start"])

    def layout(self):
        g = self.g
        L0, c0 = self.legs[0], self.cues[self.legs[0].slug]
        g.add(B(L0.pay - L0.enter), c0["bpm"])
        self.m[L0.slug] = {"pay": L0.pay - L0.enter}
        mb = L0.pay - L0.enter
        for i, leg in enumerate(self.legs):
            c = self.cues[leg.slug]
            body_bars = sum(n for _, n, _ in leg.body)
            g.add(B(body_bars), c["bpm"])
            self.m[leg.slug]["exit"] = mb + body_bars
            mb += body_bars
            if leg.device == "hold":  # stop at the exit, the next block continues from here
                break
            nxt = self.legs[i + 1]
            cb = self.cues[nxt.slug]
            if leg.device == "dj_solo":
                a1, a2, b1 = SOLO_BARS
                g.add(B(a1), c["bpm"]); g.add(B(a2), c["bpm"], cb["bpm"]); g.add(B(b1), cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + a1 + a2 + b1}
                mb += a1 + a2 + b1
            elif leg.device == "medley":
                g.add(B(nxt.med // 2), c["bpm"], cb["bpm"]); g.add(B(nxt.med - nxt.med // 2), cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + nxt.med}
                mb += nxt.med
            elif leg.device == "word_loop":
                g.add(B(4), c["bpm"], cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + 4}
                mb += 4
            elif leg.device == "dissolve":
                g.add(B(4), c["bpm"])
                g.gap(0.0)
                g.add(B(nxt.pay - nxt.enter), cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + 4 + nxt.pay - nxt.enter}
                mb += 4 + nxt.pay - nxt.enter
            elif leg.device in MELT:
                self.spec[nxt.slug] = sp = roll_melt(leg.device, self.rng)
                tail = melt_tail_bars(leg.device, sp)
                g.add(B(sp["bars"]), c["bpm"])
                g.gap(0.0)
                g.add(B(tail), cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + sp["bars"] + tail}
                mb += sp["bars"] + tail
            elif leg.device in OVERLAP:
                T = OVERLAP[leg.device]
                if T == 16:
                    g.add(B(8), c["bpm"]); g.add(B(4), c["bpm"], cb["bpm"]); g.add(B(4), cb["bpm"])
                else:
                    g.add(B(T // 2), c["bpm"], cb["bpm"]); g.add(B(T // 2), cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + T}
                mb += T
            else:
                g.add(B(2), c["bpm"])
                g.gap(0.0)
                lead = nxt.pay - nxt.enter
                g.add(B(lead), cb["bpm"])
                self.m[nxt.slug] = {"pay": mb + 2 + lead}
                mb += 2 + lead

    def run(self, continuing=False):
        self.layout()
        g = self.g
        self.mix = mix = Mix(seconds=g[g.n] + 30)
        L0 = self.legs[0]
        s0, c0 = self.songs[L0.slug], self.cues[L0.slug]
        if not continuing:
            mix.place(s0, self.sbeat(L0.slug, L0.enter), B(L0.pay - L0.enter), g, 0, fade_in=2, label=f"{c0['title']} intro/build")
            mix.event(0, "note", f"OPEN: {c0['title']} from its {phrase_at(c0, L0.enter)['label']}", slug=L0.slug)
            self.payoff(self.m[L0.slug]["pay"], L0.slug, bars=2, fill_kind="snare" if L0.pay - L0.enter >= 2 else None)
        for i, leg in enumerate(self.legs):
            self.body(leg, self.legs[i + 1] if i + 1 < len(self.legs) else None)
            if leg.device == "hold":
                self.end_t = g[B(self.m[leg.slug]["exit"])]
                break
            getattr(self, "melt_device" if leg.device in MELT else leg.device)(leg, self.legs[i + 1])
        return mix

    def style_for(self, slug):
        c = self.cues[slug]
        opts = ["bhangra", "stomp", "four", "bhangra"] if punjabi(c) else ["four", "garage", "trap", "stomp"]
        opts = [o for o in opts if o != self.last_style] or opts
        st = opts[int(self.rng.integers(len(opts)))]
        self.last_style = st
        return st

    def hot(self, slug):
        l = next(l for l in self.legs if l.slug == slug)
        return l.land != "verse" and not l.soft

    def groove(self, a, bars=4):
        """Source bar for A's groove under a transition: straight on from its exit, or, if the song goes quiet there, the last 8 bars again."""
        c = self.cues[a.slug]
        return a.exit if a.exit < 8 or (drums_at(c, a.exit, a.exit + bars) >= 0.4 and holes(self.songs[a.slug], a.exit, bars, ["drums", "bass", "other"]) < 0.3) else a.exit - 8

    def beats_only(self, slug, bar, bars, at, hp=None, env=((0, 1), (1, 1)), label=None):
        """A song's drums alone for `bars` bars. If its drummer drops out in there, a full 2-bar loop of the same kit keeps the beat going.
        hp: high-pass sweep over the whole stretch; env: (start, end) as (fraction, gain)."""
        song = self.songs[slug]
        whole = holes(song, bar, bars, ["drums"]) < 0.5 or bars < 2
        step = bars if whole else 2
        src = bar if whole else best_loop(song, bar, ["drums"], back=6, ahead=16)
        lv = lambda x: float(np.interp(x, [e[0] for e in env], [e[1] for e in env]))
        for k in range(0, bars, step):
            n = min(step, bars - k)
            x0, x1 = k / bars, (k + n) / bars
            f = (hp[0] * (hp[1] / hp[0]) ** x0, hp[0] * (hp[1] / hp[0]) ** x1) if hp else None
            self.mix.place(song, self.sbeat(slug, src), B(n), self.g, at + B(k), stems=["drums"], hp=f, env=[(0, lv(x0)), (B(n), lv(x1))],
                           lyrics=False, label=label or f"{self.cues[slug]['title']} drums")

    def riser(self, slug, t0, t1, gain):
        """Noise riser, only when there is something to rise to."""
        if self.hot(slug):
            self.mix.add(noise_riser(t1 - t0, gain=gain), t0)

    def payoff(self, m_bar, slug, bars=4, fill_kind="auto", gap=False):
        mix, g, rng = self.mix, self.g, self.rng
        t = g[B(m_bar)]
        c = self.cues[slug]
        hot = self.hot(slug)
        if not hot:                 # landing on a verse: just slide in, no snare riser and no boom
            fill_kind = gap = None
        if fill_kind == "auto":
            kinds = ["snare", "triplet", "toms"] + (["dhol", "dhol"] if punjabi(c) else [])
            fill_kind = kinds[int(rng.integers(len(kinds)))]
        if fill_kind:
            fill(mix, g, B(m_bar), fill_kind, n_beats=8)
        if gap:
            t0 = g[B(m_bar) - 2]        # the riser keeps going right into the drop; only the bass leaves
            mix.thin(t0, t, label="BASS OUT: riser runs straight into the drop")
            rc = reverse_cymbal(t - t0, gain=0.3)
            mix.add_post(rc, t - len(rc) / SR)
        if hot and (fill_kind or gap):      # energy peaks exactly on the drop, whatever the songs are doing
            mix.add_post(noise_riser(t - g[B(m_bar) - 4], gain=0.32), g[B(m_bar) - 4])
        mix.add(crash(gain=0.18 if hot else 0.12), t)
        if hot:
            mix.add(sub_drop(), t)
        leg = next(l for l in self.legs if l.slug == slug)
        if hot or not leg.soft or heat(c) >= 0.7:
            drum_layer(mix, g, B(m_bar), bars, self.style_for(slug), level=1.0 if hot else 0.4 if leg.soft else 0.6)
        mix.event(t, "drop", f"LAND: {c['title']} {leg.land}", slug=slug)

    def vocal_in(self, b, m_pay, bars_lo, bars_hi, gain=1.05, label=None):
        """B's vocals from the head of its first line in [pay-bars_lo, pay-bars_hi) up to the payoff, with a reverse swell.
        Returns the master time the line starts, or None if B has no line there."""
        mix, g = self.mix, self.g
        sB, cB = self.songs[b.slug], self.cues[b.slug]
        ln = line_head(sB, b.pay - bars_lo, b.pay - bars_hi)
        if ln is None:
            return None
        k0 = sB.beat_index(ln["start"])
        if sB.beats[k0] > ln["start"] + 0.02:
            k0 -= 1
        k_pay = self.sbeat(b.slug, b.pay)
        nbeats = k_pay - k0
        at = B(m_pay) - nbeats
        if at < 0:      # the line has a pick-up that would fall before this block
            k0, nbeats, at = k0 - at, nbeats + at, 0
        if nbeats <= 0:
            return None
        mix.place(sB, k0, nbeats, g, at, stems=["vocals"], gain=gain, fade_in=0.1, label=label or f"{cB['title']} vocals (from the top of a line)")
        t_line = float(np.interp(max(ln["start"], sB.beats[k0]), sB.beats[k0:k_pay + 1], [g[at + k] for k in range(nbeats + 1)]))
        v = sB.audio(["vocals"])[int(ln["start"] * SR): int((ln["start"] + 0.8) * SR)]
        sw = reverse_swell(v, seconds=min(1.4, 2 * g.beat_len(at)))
        mix.add(sw, t_line - len(sw) / SR, sB.gain * 1.2)
        return t_line, ln

    def a_vocal_fade(self, a, m_from, n_beats, label=None):
        """A's vocals only, fading out (so A's singer leaves gently instead of being cut)."""
        sA, cA = self.songs[a.slug], self.cues[a.slug]
        src = self.sbeat(a.slug, a.exit) + (B(m_from) - B(self.m[a.slug]["exit"]))
        self.mix.place(sA, src, n_beats, self.g, B(m_from), stems=["vocals"], env=[(0, 1), (n_beats, 0)], lyrics=False,
                       label=label or f"{cA['title']} vocals fading")
