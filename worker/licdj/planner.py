"""Deterministic set planner + executor. No LLM at mix time.

Reads only precomputed cue sheets (data/cues/<slug>.json) + analysis/stems. A seed drives every
random choice, so the same seed always gives the same mix.

Hard rules (from the founder's review of remix v3, docs/research/01-first-experiment.md):
  R1 transitions overlap 8-16 bars with a tease; never an instant switch
  R2 B enters on its build/intro so the overlap ends exactly on B's payoff (chorus/drop)
  R3 wordplay only from A's line the crowd just heard (loop/stutter), slices >= 1/2 beat
  R4 no bare silence: every gap or downbeat slam gets an FX gesture
  R5 big arousal drops use a long wind-down template
  R6 only one drum kit + one bassline at a time (B's drums stay high-passed until the swap)
  R7 every song plays >= ~70 s and delivers at least one payoff before handing over

Usage: uv run python -m licdj.planner --seed 7 [--songs a,b,c] [--name mixA]
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import subprocess
from dataclasses import dataclass, field

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb

from .common import DATA, SR
from .engine import (Grid, Mix, Song, crash, echo_fx, fade, noise_riser, reverse_cymbal, sub_drop, whoosh)
from .scratch import cut_sample, scratch

CAMELOT_OK = {0: 1.0, 1: 0.9}


def cue(slug):
    return json.loads((DATA / "cues" / f"{slug}.json").read_text(encoding="utf-8"))


def camelot_dist(a: str, b: str) -> tuple[int, bool]:
    na, la, nb, lb = int(a[:-1]), a[-1], int(b[:-1]), b[-1]
    d = min((na - nb) % 12, (nb - na) % 12)
    return d, la == lb


def key_score(a, b):
    d, same = camelot_dist(a, b)
    if d == 0:
        return 1.0 if same else 0.9  # identical or relative major/minor
    if d == 1 and same:
        return 0.85
    if d == 2 and same:
        return 0.5
    return 0.25


def tempo_ratio(a, b):
    return abs(math.log(b / a))


# ----------------------------------------------------------------------------- planning
@dataclass
class SongPlan:
    slug: str
    start: int            # source bar where this song becomes the lead (after the incoming overlap)
    enter: int            # source bar where it first appears (tease start)
    exit: int = 0         # source bar where the outgoing transition begins
    template: str = ""    # transition template to the NEXT song
    overlap: int = 0      # bars of overlap with the next song
    notes: list = field(default_factory=list)


def choose_order(slugs, rng, n, arc):
    cues = {s: cue(s) for s in slugs}
    best, best_score = None, -1e9
    perms = list(itertools.permutations(slugs, n))
    rng.shuffle(perms)
    for order in perms[:4000]:
        sc = 0.0
        for i, s in enumerate(order):
            ar = cues[s]["mood"]["arousal"] or 0.7
            sc -= 2.0 * abs(ar - arc[i])
        for a, b in zip(order, order[1:]):
            ca, cb = cues[a], cues[b]
            r = tempo_ratio(ca["bpm"], cb["bpm"])
            sc += 1.0 if r <= 0.065 else 0.6 if r <= 0.13 else 0.2
            sc += 0.8 * key_score(ca["key"]["camelot"], cb["key"]["camelot"])
            da = (cb["mood"]["arousal"] or 0.7) - (ca["mood"]["arousal"] or 0.7)
            sc -= 1.5 * max(0, -da - 0.2)  # discourage big drops (R5 handles them but they cost)
        sc += rng.normal(0, 0.25)  # RNG taste
        if sc > best_score:
            best, best_score = order, sc
    return list(best), best_score


def pick_template(ca, cb, rng):
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    da = (cb["mood"]["arousal"] or 0.7) - (ca["mood"]["arousal"] or 0.7)
    if da < -0.25:
        return "winddown"
    if r <= 0.065:
        return "loopbuild" if (da > 0.08 and rng.random() < 0.5) else "blend"
    if r <= 0.13:
        return "loopbuild"
    return "echocut"


def bar_seconds(c, bars):
    return bars * 4 * 60 / c["bpm"]


def plan_set(order, rng):
    cues = {s: cue(s) for s in order}
    plans: list[SongPlan] = []
    # first song: start on its intro/first entry
    c0 = cues[order[0]]
    e0 = min(c0["entries"], key=lambda e: e["bar"]) if c0["entries"] else {"bar": 0}
    plans.append(SongPlan(order[0], start=e0["bar"], enter=e0["bar"]))
    for i, s in enumerate(order):
        ca = cues[s]
        p = plans[i]
        nbars = len(ca["phrases"]) and ca["phrases"][-1]["endBar"]
        last = i == len(order) - 1
        # first payoff after start
        payoffs = [ph["startBar"] for ph in ca["phrases"] if ph["label"] in ("chorus", "drop") and ph["startBar"] >= p.start]
        first_pay = payoffs[0] if payoffs else p.start
        if last:
            outro = [x for x in ca["exits"] if x["type"] in ("outro", "post-payoff") and x["bar"] >= first_pay + 8]
            p.exit = (outro[-1]["bar"] if outro else nbars - 8)
            p.template = "ending"
            break
        cb = cues[order[i + 1]]
        tpl = pick_template(ca, cb, rng)
        # exit: after >= 1 payoff and >= 70 s of lead time (R7), prefer post-payoff/breakdown
        cands = [x for x in ca["exits"] if x["bar"] >= first_pay + 8 and bar_seconds(ca, x["bar"] - p.start) >= 70]
        if tpl == "winddown":
            cands = [x for x in cands if x["type"] in ("breakdown", "outro", "post-payoff")] or cands
        if not cands:
            cands = [x for x in ca["exits"] if x["bar"] > p.start + 8] or [{"bar": nbars - 16, "type": "forced", "score": 0, "lastLine": None}]
        # prefer exits inside the 70-110 s window, best score first, earliest on ties; RNG takes the runner-up 25% of the time
        window = [x for x in cands if bar_seconds(ca, x["bar"] - p.start) <= 110] or sorted(cands, key=lambda x: x["bar"])[:1]
        ranked = sorted(window, key=lambda x: (-x["score"], x["bar"]))
        ex = ranked[1] if len(ranked) > 1 and rng.random() < 0.25 else ranked[0]
        # incoming entry: build/intro paying off; overlap = bars from entry to payoff (8 or 16)
        ents = [e for e in cb["entries"] if e["leadBars"] >= 8] or cb["entries"]
        if tpl == "winddown":
            ents = [e for e in ents if e["type"] in ("intro", "breakdown")] or ents
        ent = ents[0] if rng.random() < 0.7 or len(ents) == 1 else ents[1]
        lead = ent["leadBars"]
        ov = 16 if lead >= 16 else 8
        if tpl == "echocut":
            ov = 0
        if tpl == "blend" and ex["bar"] + ov > nbars:
            tpl = "loopbuild"
        p.exit, p.template, p.overlap = ex["bar"], tpl, ov
        p.notes.append({"exit": ex, "entry": ent})
        if tpl == "echocut":  # B's build plays solo from its entry to its payoff
            plans.append(SongPlan(order[i + 1], start=ent["payoffBar"], enter=ent["bar"]))
        else:
            enter = ent["payoffBar"] - ov
            plans.append(SongPlan(order[i + 1], start=enter + ov, enter=enter))
    return plans, cues


# ----------------------------------------------------------------------------- execution
class Executor:
    def __init__(self, plans, cues, rng, title):
        self.plans, self.cues, self.rng = plans, cues, rng
        self.songs = {p.slug: Song(p.slug) for p in plans}
        self.g = Grid(0.0)
        self.mix = None
        self.title = title
        self.bar0 = {}  # slug -> master beat index where source bar `enter` sits

    def src_beat(self, slug, bar):
        s = self.songs[slug]
        return s.beat_index(s.a["bars"][min(bar, len(s.a["bars"]) - 1)]["start"])

    def build_grid(self):
        """Lay out the master grid: solo regions at each song's own tempo, ramps inside overlaps."""
        g = self.g
        self.layout = []
        mb = 0  # master bar
        for i, p in enumerate(self.plans):
            c = self.cues[p.slug]
            if i == 0:
                self.bar0[p.slug] = 0
            solo = p.exit - p.start
            g.add(solo * 4, c["bpm"])
            self.layout.append(("solo", p.slug, mb, mb + solo))
            mb += solo
            if p.template == "ending":
                g.add(16 * 4, c["bpm"])  # outro room
                self.end_bar = mb + 16
                break
            nxt = self.plans[i + 1]
            cb = self.cues[nxt.slug]
            if p.template == "echocut":
                g.add(2 * 4, c["bpm"])            # A's last 2 bars: echo throw
                g.gap(0.0)
                self.layout.append(("echocut", p.slug, mb, mb + 2))
                mb += 2
                self.bar0[nxt.slug] = mb
                # B's build plays solo from its entry until its payoff
                g.add((nxt.start - nxt.enter) * 4, cb["bpm"])
                mb += nxt.start - nxt.enter
            else:
                ov = p.overlap
                half = ov // 2
                if p.template == "winddown" and tempo_ratio(c["bpm"], cb["bpm"]) > 0.08:
                    g.add(ov * 4, c["bpm"], cb["bpm"])
                else:
                    g.add(half * 4, c["bpm"], cb["bpm"])
                    g.add((ov - half) * 4, cb["bpm"])
                self.layout.append((p.template, p.slug, mb, mb + ov))
                self.bar0[nxt.slug] = mb
                mb += ov
        self.total_bars = self.end_bar

    def B(self, bar, beat=0):
        return bar * 4 + beat

    def run(self):
        self.build_grid()
        g = self.g
        self.mix = mix = Mix(seconds=g[g.n] + 30, title=self.title)
        E = mix.event
        for i, p in enumerate(self.plans):
            s, c = self.songs[p.slug], self.cues[p.slug]
            m_enter = self.bar0[p.slug]                          # master bar of source bar p.enter
            m_lead = m_enter + (p.start - p.enter)               # master bar where it becomes lead
            m_exit = m_lead + (p.exit - p.start)                 # master bar where outgoing transition starts
            # --- solo body (full mix) from p.start to p.exit
            if p.exit > p.start:
                mix.place(s, self.src_beat(p.slug, p.start), (p.exit - p.start) * 4, g, self.B(m_lead), label=c["title"])
            if p.template == "ending":
                self._ending(p, s, c, m_exit)
                break
            nxt = self.plans[i + 1]
            getattr(self, "_t_" + p.template)(p, nxt, m_exit)
        return mix

    # --------------------------------------------------------------- templates
    def _incoming_tease(self, nxt, m_from, ov, key_ok, E):
        """B from its entry for `ov` bars: drums high-passed (hats only) -> full at swap; melody per key rule."""
        sB, cB = self.songs[nxt.slug], self.cues[nxt.slug]
        mix, g = self.mix, self.g
        half = ov // 2
        sb = self.src_beat(nxt.slug, nxt.enter)
        mix.place(sB, sb, half * 4, g, self.B(m_from), stems=["drums"], hp=(900, 250), fade_in=4, label=f"{cB['title']} drums tease (HPF)", lyrics=False)
        sb2 = self.src_beat(nxt.slug, nxt.enter + half)
        mix.place(sB, sb2, (ov - half) * 4, g, self.B(m_from + half), stems=["drums", "bass"], label=f"{cB['title']} drums+bass (swap)", lyrics=False)
        mel_from = 0 if key_ok else half
        sb3 = self.src_beat(nxt.slug, nxt.enter + mel_from)
        mix.place(sB, sb3, (ov - mel_from) * 4, g, self.B(m_from + mel_from), stems=["other", "vocals"],
                  hp=(400, 30) if key_ok else None, fade_in=4 if key_ok else 0.5, label=f"{cB['title']} melody/vocals in")
        mix.event(g[self.B(m_from)], "blend", f"TEASE: {cB['title']} build enters (drums high-passed)", end=g[self.B(m_from + ov)], slug=nxt.slug)
        mix.event(g[self.B(m_from + half)], "stem-swap", "BASS+DRUM SWAP on the phrase", slug=nxt.slug)

    def _payoff_fx(self, m_bar, slug, kind=None):
        """R4: gesture into B's payoff downbeat + crash/sub on it."""
        mix, g, rng = self.mix, self.g, self.rng
        t = g[self.B(m_bar)]
        beat = g.beat_len(self.B(m_bar) - 1)
        kind = kind or rng.choice(["reverse_cymbal", "whoosh"])
        if kind == "reverse_cymbal":
            rc = reverse_cymbal(4 * beat)
            mix.add(rc, t - len(rc) / SR)
        else:
            w = whoosh(4 * beat)
            mix.add(w, t - len(w) / SR)
        mix.add(crash(), t)
        mix.add(sub_drop(), t)
        mix.event(t - 4 * beat, "riser", f"{kind.replace('_', ' ').upper()} into the payoff", end=t)
        mix.event(t, "drop", f"PAYOFF: {self.cues[slug]['title']} {self._label_at(slug)}", slug=slug)

    def _label_at(self, slug):
        p = next(p for p in self.plans if p.slug == slug)
        ph = next((x for x in self.cues[slug]["phrases"] if x["startBar"] == p.start), None)
        return ph["label"] if ph else ""

    def _last_line_word(self, p):
        """R3: the line the crowd just heard at A's exit, and its stutter word."""
        c, s = self.cues[p.slug], self.songs[p.slug]
        ex = p.notes[0]["exit"] if p.notes else None
        exit_t = s.a["bars"][p.exit]["start"]
        cands = [l for l in c["loops"] if l["words"] and l["words"][0]["start"] < exit_t]
        if not cands:
            return None, None
        ln = max(cands, key=lambda l: l["words"][0]["start"])
        if exit_t - ln["words"][0]["start"] > 25:  # too long ago, the crowd won't connect it
            return None, None
        w = s.refine_onset(dict(ln["words"][0]))
        return ln, w

    def _t_blend(self, p, nxt, m_exit):
        sA, cA = self.songs[p.slug], self.cues[p.slug]
        mix, g = self.mix, self.g
        ov, half = p.overlap, p.overlap // 2
        key_ok = key_score(cA["key"]["camelot"], self.cues[nxt.slug]["key"]["camelot"]) >= 0.85
        sa = self.src_beat(p.slug, p.exit)
        # A: full until the swap, then melody/vocals only with LPF closing, out by the payoff
        mix.place(sA, sa, half * 4, g, self.B(m_exit), label=f"{cA['title']} (blend out)")
        sa2 = self.src_beat(p.slug, p.exit + half)
        mel_bars = (ov - half) if key_ok else 1
        mix.place(sA, sa2, mel_bars * 4, g, self.B(m_exit + half), stems=["other", "vocals"], lp=(12000, 500),
                  fade_out=mel_bars * 4 * 0.6, label=f"{cA['title']} melody fading (LPF)")
        if not key_ok:
            mix.place(sA, sa2, 4, g, self.B(m_exit + half), stems=["vocals"], fx=echo_fx(g.beat_len(self.B(m_exit + half))),
                      tail_beats=6, gain=0.5, label=f"{cA['title']} vocal echo", lyrics=False)
        self._incoming_tease(nxt, m_exit, ov, key_ok, None)
        mix.event(g[self.B(m_exit)], "note", f"LONG BLEND {ov} bars ({'keys compatible' if key_ok else 'key clash: melodies never overlap'})",
                  end=g[self.B(m_exit + ov)])
        self._payoff_fx(m_exit + ov, nxt.slug)

    def _t_loopbuild(self, p, nxt, m_exit):
        """A loops the line just heard (2 bars -> 1 bar -> stutter) under a riser while B's build plays."""
        sA, cA = self.songs[p.slug], self.cues[p.slug]
        mix, g, rng = self.mix, self.g, self.rng
        ov, half = p.overlap, p.overlap // 2
        ln, w = self._last_line_word(p)
        # loop source: the 2 bars ending at the exit (contains the line just heard)
        loop_src = p.exit - 2
        if ln is not None:
            line_bar = max(b["i"] for b in sA.a["bars"] if b["start"] <= ln["words"][0]["start"] + 0.05)
            loop_src = min(line_bar, p.exit - 1)
            loop_src = max(loop_src - (loop_src - p.start) % 1, p.start)
        reps_2 = max(1, (half) // 2)
        mb = m_exit
        for r in range(reps_2):  # 2-bar loops, full A
            mix.place(sA, self.src_beat(p.slug, loop_src), 8, g, self.B(mb), lyrics=(r == 0), label=f"{cA['title']} LOOP 2 bars")
            mb += 2
        mix.event(g[self.B(m_exit)], "loop", f"LOOP the line just heard: '{ln['roman'] if ln else 'last 2 bars'}'", end=g[self.B(mb)], slug=p.slug)
        # 1-bar loops, melody+vocals only, LPF closing (B drums now carry the beat)
        one = ov - half - 1
        for r in range(one):
            mix.place(sA, self.src_beat(p.slug, loop_src), 4, g, self.B(mb), stems=["other", "vocals"], lp=(9000 / (r + 1), 9000 / (r + 2)),
                      lyrics=False, label=f"{cA['title']} LOOP 1 bar")
            mb += 1
        # final bar: stutter A's word (>= 1/2 beat) or a scratch, then B's payoff
        if w is not None:
            pat = [1, 1, .5, .5] if rng.random() < 0.6 else [2, .5, .5, .5, .5]
            mix.stutter(sA, w, g, self.B(mb), pat, stems=("vocals",), gain=1.1, label=f"STUTTER '{w['roman']}' (from the line just heard)")
        else:
            smp = cut_sample(sA.audio(None), sA.a["bars"][loop_src]["start"], rng, breath=0.25)
            sc = scratch(smp, g.beat_len(self.B(mb)), "baby", rng)
            mix.add(sc * sA.gain, g[self.B(mb)])
            mix.event(g[self.B(mb)], "stutter", "SCRATCH", end=g[self.B(mb + 1)], slug=p.slug)
        mix.add(noise_riser(g[self.B(m_exit + ov)] - g[self.B(m_exit + half)], gain=0.2), g[self.B(m_exit + half)])
        # B: build underneath, tempo ramps on the grid
        self._incoming_tease(nxt, m_exit, ov, key_ok=False, E=None)
        mix.event(g[self.B(m_exit)], "tempo-ramp" if tempo_ratio(cA["bpm"], self.cues[nxt.slug]["bpm"]) > 0.01 else "note",
                  f"LOOP-BUILD HANDOVER {ov} bars ({cA['bpm']:.0f} -> {self.cues[nxt.slug]['bpm']:.0f} BPM)", end=g[self.B(m_exit + ov)])
        self._payoff_fx(m_exit + ov, nxt.slug, kind=rng.choice(["reverse_cymbal", "whoosh"]))

    def _t_echocut(self, p, nxt, m_exit):
        """Big tempo gap: A's line echo-throws (delay synced to B's tempo) + whoosh into B's build on the downbeat."""
        sA, cA, cB = self.songs[p.slug], self.cues[p.slug], self.cues[nxt.slug]
        mix, g, rng = self.mix, self.g, self.rng
        sa = self.src_beat(p.slug, p.exit)
        mix.place(sA, sa, 8, g, self.B(m_exit), lp=(14000, 1200), label=f"{cA['title']} last 2 bars (LPF)")
        ln, w = self._last_line_word(p)
        beatB = 60 / cB["bpm"]
        t_cut = g[self.B(m_exit + 2)]
        if w is not None:
            v = sA.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.35, w["end"] - w["start"] + 0.05)) * SR)]
            throw = Pedalboard([Delay(delay_seconds=beatB, feedback=0.5, mix=0.6), Reverb(room_size=0.85, wet_level=0.45, dry_level=0.8)])
            tail = throw(np.concatenate([fade(v, 0, int(0.03 * SR)), np.zeros((int(4 * beatB * 4), 2), np.float32)]).T, SR).T
            mix.add(tail * sA.gain, t_cut - 2 * g.beat_len(self.B(m_exit + 1)))
            mix.event(t_cut - 2 * g.beat_len(self.B(m_exit + 1)), "echo-out", f"ECHO THROW '{w['roman']}' (delay synced to next song's tempo)",
                      end=t_cut + 4 * beatB * 4, slug=p.slug)
        wh = whoosh(2 * beatB * 4 / 2, up=True)
        mix.add(wh, t_cut - len(wh) / SR)
        mix.add(crash(gain=0.12), t_cut)
        mix.event(t_cut, "cut", f"CUT to {cB['title']} build ({cA['bpm']:.0f} -> {cB['bpm']:.0f} BPM)", slug=nxt.slug)
        # B's build plays solo to its payoff
        sb = self.src_beat(nxt.slug, nxt.enter)
        mix.place(self.songs[nxt.slug], sb, (nxt.start - nxt.enter) * 4, g, self.B(m_exit + 2), label=f"{cB['title']} build")
        self._payoff_fx(m_exit + 2 + (nxt.start - nxt.enter), nxt.slug)

    def _t_winddown(self, p, nxt, m_exit):
        """R5: A's energy steps down over the overlap (drums out, then bass, LPF), B's intro rises softly."""
        sA, cA, cB = self.songs[p.slug], self.cues[p.slug], self.cues[nxt.slug]
        mix, g = self.mix, self.g
        ov = p.overlap
        sa = self.src_beat(p.slug, p.exit)
        mix.place(sA, sa, (ov // 4) * 4, g, self.B(m_exit), stems=["drums"], fade_out=4, label=f"{cA['title']} drums out", lyrics=False)
        mix.place(sA, sa, (ov // 2) * 4, g, self.B(m_exit), stems=["bass"], fade_out=8, label=f"{cA['title']} bass out", lyrics=False)
        mix.place(sA, sa, ov * 4, g, self.B(m_exit), stems=["other", "vocals"], lp=(14000, 350),
                  env=[(0, 1), (ov * 2, 0.8), (ov * 4, 0)], label=f"{cA['title']} melody winding down")
        sB = self.songs[nxt.slug]
        mix.place(sB, self.src_beat(nxt.slug, nxt.enter), ov * 4, g, self.B(m_exit), env=[(0, 0), (ov * 2, 0.6), (ov * 4, 1)],
                  label=f"{cB['title']} intro rising")
        mix.event(g[self.B(m_exit)], "blend", f"WIND-DOWN {ov} bars: {cA['title']} strips away, {cB['title']} rises", end=g[self.B(m_exit + ov)])

    def _ending(self, p, s, c, m_exit):
        mix, g = self.mix, self.g
        sa = self.src_beat(p.slug, p.exit)
        n = min(16, len(s.a["bars"]) - p.exit)
        mix.place(s, sa, n * 4, g, self.B(m_exit), env=[(0, 1), (n * 2, 1), (n * 4, 0)], lp=(16000, 600), label=f"{c['title']} outro")
        mix.place(s, sa + (n - 1) * 4, 4, g, self.B(m_exit + n - 1), stems=["vocals"], fx=echo_fx(g.beat_len(self.B(m_exit))), tail_beats=10,
                  gain=0.5, label="final echo", lyrics=False)
        mix.event(g[self.B(m_exit)], "filter", "OUTRO: LPF + fade, final echo", end=g[self.B(m_exit + n)] + 4)
        self.end_t = g[self.B(m_exit + n)] + 5


def render(order, seed, name, title):
    rng = np.random.default_rng(seed)
    plans, cues = plan_set(order, rng)
    ex = Executor(plans, cues, rng, title)
    mix = ex.run()
    out = DATA / "remix"
    mix.master(out / f"{name}.wav", ex.end_t)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out / f"{name}.wav"), "-b:a", "256k", str(out / f"{name}.mp3")], check=True)
    doc = {"title": title, "seed": seed, "durationSec": round(ex.end_t, 3), "tracks": order,
           "plan": [{"slug": p.slug, "enterBar": p.enter, "leadBar": p.start, "exitBar": p.exit, "template": p.template, "overlapBars": p.overlap,
                     "exit": p.notes[0]["exit"]["type"] if p.notes else None, "entryOfNext": p.notes[0]["entry"]["type"] if p.notes else None} for p in plans],
           "grid": {"beats": [round(t, 4) for t in ex.g.t[: ex.g.n + 1]]},
           "segments": mix.segments, "events": sorted(mix.events, key=lambda e: e["t"]), "lyrics": mix.lyrics}
    (out / f"{name}.json").write_text(json.dumps(doc, indent=1))
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--songs", default="")
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--name", default="mixA")
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    lib = a.songs.split(",") if a.songs else ["barsaat", "desi-boyz", "chammak-challo", "laavan", "badtameez-dil", "mundian", "tunak"]
    n = a.n or int(rng.integers(4, 6))
    # emotional arc: open warm, climb, peak (seeded jitter)
    base = np.linspace(0.45, 0.97, n)
    arc = np.clip(base + rng.normal(0, 0.04, n), 0, 1)
    order, sc = choose_order(lib, rng, n, arc)
    doc = render(order, a.seed, a.name, f"LICDJ auto mix (seed {a.seed})")
    print("order:", order, "arc:", np.round(arc, 2))
    for p in doc["plan"]:
        print(f"  {p['slug']:15s} enter {p['enterBar']:3d} lead {p['leadBar']:3d} exit {p['exitBar']:3d}  -> {p['template']:9s} ov {p['overlapBars']:2d}  ({p['exit']} -> {p['entryOfNext']})")
    print(f"duration {doc['durationSec']:.0f}s, {len(doc['events'])} events")
