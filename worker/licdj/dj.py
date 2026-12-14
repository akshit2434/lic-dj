"""LICDJ v2: short 3-4 song sets with DJ moves. Deterministic per seed, no LLM at mix time.

Lessons from the Mix A / Mix B review (docs/research/01-first-experiment.md):
  - songs play ~40-70 s as lead (best part: payoff -> next phrase), verses get skipped
  - something changes every phrase (drum cut, filter rise, gap hold, hook stutter)
  - drops get reinforced: snare roll, optional half-beat gap, extra kick + clap, crash, sub
  - every echo/reverb tail rings out fully and fades
Transition devices:
  loop_tease  the line just heard loops (2 bar -> 1 bar -> stutter) while B's riff teases in, tempo ramps, slam
  vocal_first B's vocals come in over A's instrumental for 4 bars, then B's beat drops
  echo_cut    big tempo gap: A's last word echo-throws on B's tempo, B's build plays, drop

Usage: uv run python -m licdj.dj --songs a,b,c --seed 1 --name mixC [--title "..."]
"""
from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass, field

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb

from .analyze import DATA, SR
from .engine import (Grid, Mix, Song, apply_fx, crash, echo_fx, noise_riser, reinforce, reverse_cymbal, scratch, snare_roll,
                     sub_drop, whoosh)
from .planner import cue, key_score, tempo_ratio


def B(bar, beat=0):
    return bar * 4 + beat


def bar_s(c, n):
    return n * 240 / c["bpm"]


def phrase_at(c, bar):
    for p in c["phrases"]:
        if p["startBar"] <= bar < p["endBar"]:
            return p
    return c["phrases"][-1]


@dataclass
class Leg:
    slug: str
    enter: int = 0                                  # source bar where it first sounds
    pay: int = 0                                    # source bar where it becomes the lead (its payoff)
    body: list = field(default_factory=list)        # [(src_bar, n_bars, tag)] played as lead, tag "skip" = jumped here
    exit: int = 0                                   # source bar where the outgoing transition starts
    device: str = ""
    T: int = 0                                      # transition length in bars (master)
    moves: dict = field(default_factory=dict)       # body index j -> move on the last bar(s) of chunk j


# ----------------------------------------------------------------------------- planning
def pick_payoff(c, rng, min_lead=4):
    ents = [e for e in c["entries"] if e["leadBars"] >= min_lead and e["payoffBar"] >= 8]
    if not ents:
        ph = [p for p in c["phrases"] if p["label"] in ("chorus", "drop") and p["startBar"] >= 8]
        pay = ph[0]["startBar"] if ph else 16
        return {"bar": pay - 8, "payoffBar": pay, "leadBars": 8, "type": "forced"}
    ents = sorted(ents, key=lambda e: (-e["score"], e["payoffBar"]))
    # prefer an early payoff (don't burn the song's start), RNG picks among the top 2
    early = sorted(ents[:3], key=lambda e: e["payoffBar"])
    return early[0] if len(early) == 1 or rng.random() < 0.65 else early[1]


def make_body(c, pay, target_s, rng):
    ph = c["phrases"]
    nb = ph[-1]["endBar"]
    body, t, skipped, cur = [], 0.0, False, pay
    tag = ""
    while cur < nb:
        p = phrase_at(c, cur)
        n = p["endBar"] - cur
        body.append((cur, n, tag))
        tag = ""
        t += bar_s(c, n)
        k = p["i"] + 1
        if k >= len(ph) or t >= target_s:
            break
        q = ph[k]
        if t + bar_s(c, q["endBar"] - q["startBar"]) > target_s + 10 and t >= target_s - 14:
            break
        if not skipped and q["label"] in ("verse", "breakdown", "intro") and q["energy"] < p["energy"] - 0.1:
            later = [r for r in ph[k + 1:] if r["label"] in ("chorus", "drop") and r["energy"] >= 0.5]
            if later and later[0]["endBar"] + 8 < nb:
                cur, skipped, tag = later[0]["startBar"], True, "skip"
                continue
        cur = q["startBar"]
    return body, body[-1][0] + body[-1][1]


def has_vocals(c, b0, b1):
    return any(p["vocals"] >= 0.35 for p in c["phrases"] if p["startBar"] < b1 and p["endBar"] > b0)


def choose_device(ca, cb, leg_a, leg_b, rng):
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    if r > 0.13:
        return "echo_cut"
    bed = phrase_at(ca, leg_a.exit + 4)
    key_ok = key_score(ca["key"]["camelot"], cb["key"]["camelot"]) >= 0.85
    bed_ok = bed["drums"] >= 0.5 and (key_ok or bed["drums"] >= 0.7)  # B's voice needs a real groove under it
    if r <= 0.07 and bed_ok and has_vocals(cb, leg_b.pay - 4, leg_b.pay) and rng.random() < 0.55:
        return "vocal_first"
    return "loop_tease"


def plan(order, rng):
    cues = {s: cue(s) for s in order}
    legs = []
    n = len(order)
    for i, s in enumerate(order):
        c = cues[s]
        e = pick_payoff(c, rng)
        leg = Leg(s, pay=e["payoffBar"])
        leg.enter = max(e["bar"], leg.pay - 16) if i == 0 else e["bar"]
        target = rng.uniform(40, 52) if i < n - 1 else rng.uniform(50, 65)
        leg.body, leg.exit = make_body(c, leg.pay, target, rng)
        nb = c["phrases"][-1]["endBar"]
        while leg.exit > nb - 9 and len(leg.body) > 1:  # keep room for the transition / outro
            leg.body.pop()
            leg.exit = leg.body[-1][0] + leg.body[-1][1]
        legs.append(leg)
    for i in range(n - 1):
        a, b = legs[i], legs[i + 1]
        ca, cb = cues[a.slug], cues[b.slug]
        a.device = choose_device(ca, cb, a, b, rng)
        nbA = ca["phrases"][-1]["endBar"]
        if a.device == "vocal_first" and a.exit + 8 > nbA:
            a.device = "loop_tease"
        if a.device == "echo_cut":
            lead = min(b.pay - b.enter, 16)
            lead = 8 if lead < 8 else lead
            b.enter = b.pay - lead
            a.T = 2
        else:
            a.T = 8
            b.enter = b.pay - 4
    legs[-1].device = "ending"
    # in-song moves: one per phrase boundary (75%), always on a skip seam, never the same twice in a row
    for leg in legs:
        c = cues[leg.slug]
        last = None
        for j in range(len(leg.body) - 1):
            seam = leg.body[j + 1][2] == "skip"
            if not seam and rng.random() > 0.75:
                last = None
                continue
            opts = ["drum_cut", "filter_rise", "gap_hold"]
            src, nbar, _ = leg.body[j]
            end_bar = src + nbar
            if hook_line(c, end_bar - 2, end_bar):
                opts.append("hook_stutter")
                opts.append("hook_stutter")
            opts = [o for o in opts if o != last] or opts
            mv = opts[int(rng.integers(len(opts)))]
            leg.moves[j] = mv
            last = mv
    return legs, cues


def hook_line(c, b0, b1):
    """A trusted line (hook first) that starts inside source bars [b0, b1)."""
    cands = [l for l in c["loops"] if b0 <= l["bar"] < b1]
    cands.sort(key=lambda l: (not l["hook"], -l["bar"]))
    return cands[0] if cands else None


# ----------------------------------------------------------------------------- execution
class Set:
    def __init__(self, legs, cues, rng, title):
        self.legs, self.cues, self.rng, self.title = legs, cues, rng, title
        self.songs = {l.slug: Song(l.slug) for l in legs}
        self.g = Grid(0.0)
        self.m = {}  # slug -> dict of master bars

    def sbeat(self, slug, bar):
        s = self.songs[slug]
        return s.beat_index(s.a["bars"][min(bar, len(s.a["bars"]) - 1)]["start"])

    def layout(self):
        g, mb = self.g, 0
        L0, c0 = self.legs[0], self.cues[self.legs[0].slug]
        g.add(B(L0.pay - L0.enter), c0["bpm"])
        self.m[L0.slug] = {"enter": 0, "pay": L0.pay - L0.enter}
        mb = L0.pay - L0.enter
        for i, leg in enumerate(self.legs):
            c = self.cues[leg.slug]
            body_bars = sum(n for _, n, _ in leg.body)
            g.add(B(body_bars), c["bpm"])
            self.m[leg.slug]["exit"] = mb + body_bars
            mb += body_bars
            if leg.device == "ending":
                g.add(B(8), c["bpm"])
                self.end_bar = mb + 8
                break
            nxt = self.legs[i + 1]
            cb = self.cues[nxt.slug]
            if leg.device == "echo_cut":
                g.add(B(2), c["bpm"])
                g.gap(0.0)
                lead = nxt.pay - nxt.enter
                self.m[nxt.slug] = {"enter": mb + 2, "pay": mb + 2 + lead}
                g.add(B(lead), cb["bpm"])
                mb += 2 + lead
            else:
                g.add(B(4), c["bpm"], cb["bpm"])
                g.add(B(4), cb["bpm"])
                self.m[nxt.slug] = {"enter": mb + 4, "pay": mb + 8}
                mb += 8

    def run(self):
        self.layout()
        g = self.g
        self.mix = mix = Mix(seconds=g[g.n] + 30, title=self.title)
        L0 = self.legs[0]
        s0, c0 = self.songs[L0.slug], self.cues[L0.slug]
        mix.place(s0, self.sbeat(L0.slug, L0.enter), B(L0.pay - L0.enter), g, 0, fade_in=2, label=f"{c0['title']} intro/build")
        mix.event(0, "note", f"OPEN: {c0['title']} from its {phrase_at(c0, L0.enter)['label']}", slug=L0.slug)
        self.payoff(self.m[L0.slug]["pay"], L0.slug, bars=2, roll=True)
        for i, leg in enumerate(self.legs):
            self.body(leg)
            if leg.device == "ending":
                self.ending(leg)
                break
            getattr(self, leg.device)(leg, self.legs[i + 1])
        return mix

    # ------------------------------------------------------------------ body + in-song moves
    def body(self, leg):
        mix, g, rng = self.mix, self.g, self.rng
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        mb = self.m[leg.slug]["pay"]
        for j, (src, n, tag) in enumerate(leg.body):
            mv = leg.moves.get(j)
            tail = {"drum_cut": 1, "filter_rise": 2, "gap_hold": 0, "hook_stutter": 1}.get(mv, 0)
            if tag == "skip":
                mix.event(g[B(mb)], "edit", f"SKIP THE VERSE: jump to the next {phrase_at(c, src)['label']}", slug=leg.slug)
            mix.place(s, self.sbeat(leg.slug, src), B(n - tail), g, B(mb), fade_in=0.03 if tag == "skip" else 0,
                      fade_out=0.08 if mv in ("drum_cut", "hook_stutter") else
                      0.03 if tail == 0 and j + 1 < len(leg.body) and leg.body[j + 1][2] == "skip" else 0,
                      label=f"{c['title']} {phrase_at(c, src)['label']}")
            t_end = B(mb + n)  # master beat of the next downbeat
            sb_tail = self.sbeat(leg.slug, src + n - tail)
            if mv == "drum_cut":
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["other", "vocals"], fade_in=0.08, label=f"{c['title']} drums out (1 bar)")
                mix.add(crash(gain=0.16), g[t_end])
                reinforce(mix, g, t_end, bars=2, kick_gain=0.45, fade_bars=1)
                mix.event(g[t_end - 4], "move", "DRUM CUT: beat drops out for a bar, slams back", end=g[t_end], slug=leg.slug)
            elif mv == "filter_rise":
                mix.place(s, sb_tail, 8, g, t_end - 8, hp=(30, 1400), label=f"{c['title']} filter rise")
                for y, t in snare_roll(g, t_end - 8, 8, gain1=0.3):
                    mix.add(y, t)
                mix.add(crash(gain=0.18), g[t_end])
                mix.add(sub_drop(gain=0.5), g[t_end])
                mix.event(g[t_end - 8], "move", "FILTER RISE + SNARE ROLL into the next phrase", end=g[t_end], slug=leg.slug)
            elif mv == "gap_hold":
                t0 = g[t_end - 1] + 0.5 * g.beat_len(t_end - 1)
                mix.gap(t0, g[t_end], "HOLD: half-beat cut before the phrase")
                rc = reverse_cymbal(g[t_end] - t0 + 0.4, gain=0.35)
                mix.add_post(rc, g[t_end] - len(rc) / SR)
                mix.add(crash(gain=0.16), g[t_end])
            elif mv == "hook_stutter":
                ln = hook_line(c, src + n - 2, src + n)
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["drums", "bass", "other"], fade_in=0.08, label=f"{c['title']} (vocals to stutter)", lyrics=False)
                w = s.refine_onset(dict(ln["words"][0]))
                mix.stutter(s, w, g, t_end - 4, [1, 1, 0.5, 0.5, 1], stems=("vocals",), gain=1.05,
                            label=f"STUTTER '{w['roman']}' (hook just heard)")
                mix.add(crash(gain=0.14), g[t_end])
            mb += n

    # ------------------------------------------------------------------ drops
    def payoff(self, m_bar, slug, bars=4, roll=False, gap=False):
        mix, g = self.mix, self.g
        t = g[B(m_bar)]
        if roll:
            for y, tt in snare_roll(g, B(m_bar) - 8, 8):
                mix.add(y, tt)
        if gap:
            t0 = g[B(m_bar) - 1] + 0.5 * g.beat_len(B(m_bar) - 1)
            mix.gap(t0, t, "DROP GAP: half a beat of silence")
            rc = reverse_cymbal(t - t0 + 0.6, gain=0.3)
            mix.add_post(rc, t - len(rc) / SR)
        mix.add(crash(), t)
        mix.add(sub_drop(), t)
        reinforce(mix, g, B(m_bar), bars=bars)
        c = self.cues[slug]
        mix.event(t, "drop", f"PAYOFF: {c['title']} {phrase_at(c, next(l.pay for l in self.legs if l.slug == slug))['label']}", slug=slug)

    def last_line(self, leg):
        c, s = self.cues[leg.slug], self.songs[leg.slug]
        ln = hook_line(c, leg.exit - 4, leg.exit)
        if ln is None:
            return None, None, leg.exit - 2
        src = min(max(ln["bar"], leg.exit - 4), leg.exit - 2)
        return ln, s.refine_onset(dict(ln["words"][0])), src

    # ------------------------------------------------------------------ devices
    def loop_tease(self, a, b):
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ln, w, loop_src = self.last_line(a)
        for r in range(2):
            mix.place(sA, self.sbeat(a.slug, loop_src), 8, g, B(m + 2 * r), lyrics=(r == 0), label=f"{cA['title']} LOOP 2 bars")
        mix.event(g[B(m)], "loop", f"LOOP the line just heard: '{ln['roman'] if ln else 'last 2 bars'}'"
                  + (f" ({cA['bpm']:.0f} -> {cB['bpm']:.0f} BPM)" if tempo_ratio(cA['bpm'], cB['bpm']) > 0.01 else ""),
                  end=g[B(m + 4)], slug=a.slug)
        for r in range(3):
            mix.place(sA, self.sbeat(a.slug, loop_src + 1), 4, g, B(m + 4 + r), stems=["other", "vocals"],
                      lp=(8000 / (r + 1), 8000 / (r + 2)), lyrics=False, label=f"{cA['title']} LOOP 1 bar")
        if w is not None:
            mix.stutter(sA, w, g, B(m + 7), [1, 1, 0.5, 0.5, 1], stems=("vocals",), gain=1.1, label=f"STUTTER '{w['roman']}' (line just heard)")
        else:
            src = sA.audio(None)[int(sA.a["bars"][loop_src]["start"] * SR):]
            mix.add(scratch(src, g.beat_len(B(m + 7))) * sA.gain, g[B(m + 7)])
            mix.event(g[B(m + 7)], "stutter", "SCRATCH", end=g[B(m + 8)], slug=a.slug)
        # B teases: its own riff from the 4 bars before its payoff, drums high-passed opening up, bass on the last bar
        sb = self.sbeat(b.slug, b.pay - 4)
        mix.place(sB, sb, 16, g, B(m + 4), stems=["other"], env=[(0, 0.55), (16, 1)], label=f"{cB['title']} riff tease", lyrics=False)
        mix.place(sB, sb, 16, g, B(m + 4), stems=["drums"], hp=(2500, 150), env=[(0, 0.4), (16, 0.9)], label=f"{cB['title']} drums tease (HPF)", lyrics=False)
        mix.place(sB, self.sbeat(b.slug, b.pay - 1), 4, g, B(m + 7), stems=["bass"], fade_in=2, label=f"{cB['title']} bass", lyrics=False)
        mix.event(g[B(m + 4)], "blend", f"TEASE: {cB['title']}'s riff under the loop", end=g[B(m + 8)], slug=b.slug)
        mix.add(noise_riser(g[B(m + 8)] - g[B(m + 4)], gain=0.16), g[B(m + 4)])
        self.payoff(m + 8, b.slug, roll=True, gap=rng.random() < 0.5)

    def vocal_first(self, a, b):
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        key_ok = key_score(cA["key"]["camelot"], cB["key"]["camelot"]) >= 0.85
        mix.place(sA, self.sbeat(a.slug, a.exit), 16, g, B(m), label=f"{cA['title']} (tempo ramps)")
        inst = ["drums", "bass", "other"] if key_ok else ["drums"]
        mix.place(sA, self.sbeat(a.slug, a.exit + 4), 16, g, B(m + 4), stems=inst, label=f"{cA['title']} instrumental", lyrics=False,
                  lp=(16000, 2500) if key_ok else None)
        if not key_ok:  # keep some body under the vocal without a key clash: A's bass filtered to a thump
            mix.place(sA, self.sbeat(a.slug, a.exit + 4), 8, g, B(m + 4), stems=["bass"], lp=(220, 120), fade_out=4, label=f"{cA['title']} sub", lyrics=False)
        wh = whoosh(2 * g.beat_len(B(m + 3)), gain=0.15)
        mix.add(wh, g[B(m + 4)] - len(wh) / SR)
        mix.place(sB, self.sbeat(b.slug, b.pay - 4), 16, g, B(m + 4), stems=["vocals"], gain=1.05, label=f"{cB['title']} VOCALS FIRST")
        mix.event(g[B(m + 4)], "blend", f"VOCALS FIRST: {cB['title']}'s voice over {cA['title']}'s {'instrumental' if key_ok else 'drums'}",
                  end=g[B(m + 8)], slug=b.slug)
        self.payoff(m + 8, b.slug, roll=True, gap=rng.random() < 0.6)

    def echo_cut(self, a, b):
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        mix.place(sA, self.sbeat(a.slug, a.exit), 8, g, B(m), lp=(14000, 1200), label=f"{cA['title']} last 2 bars (LPF)")
        ln, w, _ = self.last_line(a)
        beatB = 60 / cB["bpm"]
        t_cut = g[B(m + 2)]
        if w is None:  # no line: throw the vocal of A's last beat
            t_src = sA.a["bars"][a.exit + 1]["start"] + 2 * 60 / cA["bpm"]
            w = {"start": t_src, "end": t_src + 0.4, "roman": "(last beat)"}
            t_at = g[B(m + 1, 2)]
        else:
            # the hook word lands where A's loop would have played it, inside A's last 2 bars
            t_at = g[B(m + 1)]
        v = sA.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.4, w["end"] - w["start"] + 0.08)) * SR)]
        throw = Pedalboard([Delay(delay_seconds=beatB, feedback=0.5, mix=0.6), Reverb(room_size=0.8, wet_level=0.4, dry_level=0.8)])
        tail = apply_fx(v, throw)
        mix.add_post(tail, t_at, sA.gain * 0.85)
        mix.event(t_at, "echo-out", f"ECHO THROW '{w['roman']}' on {cB['title']}'s tempo", end=t_at + len(tail) / SR, slug=a.slug)
        wh = whoosh(2 * beatB * 2, gain=0.2)
        mix.add(wh, t_cut - len(wh) / SR)
        mix.add(crash(gain=0.12), t_cut)
        lead = b.pay - b.enter
        mix.place(sB, self.sbeat(b.slug, b.enter), B(lead), g, B(m + 2), fade_in=0.5, label=f"{cB['title']} build")
        mix.event(t_cut, "cut", f"CUT to {cB['title']}'s build ({cA['bpm']:.0f} -> {cB['bpm']:.0f} BPM)", slug=b.slug)
        self.payoff(m + 2 + lead, b.slug, roll=True, gap=rng.random() < 0.6)

    def ending(self, leg):
        mix, g = self.mix, self.g
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        m = self.m[leg.slug]["exit"]
        n = min(8, len(s.a["bars"]) - leg.exit - 1)
        mix.place(s, self.sbeat(leg.slug, leg.exit), B(n), g, B(m), env=[(0, 1), (B(n // 2), 1), (B(n), 0)], lp=(16000, 700),
                  label=f"{c['title']} outro")
        ln = hook_line(c, leg.exit - 8, leg.exit)
        if ln is not None:
            w = s.refine_onset(dict(ln["words"][0]))
            v = s.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.45, w["end"] - w["start"] + 0.1)) * SR)]
            tail = apply_fx(v, Pedalboard([Delay(delay_seconds=60 / c["bpm"], feedback=0.45, mix=0.6), Reverb(room_size=0.6, wet_level=0.4, dry_level=0.8)]),
                            tail_s=4.0)
            t = g[B(m + n - 2)]
            mix.add(tail, t, s.gain * 0.8)
            mix.event(t, "echo-out", f"FINAL ECHO '{w['roman']}'", end=t + len(tail) / SR, slug=leg.slug)
            self.end_t = min(max(g[B(m + n)] + 1.0, t + len(tail) / SR), g[B(m + n)] + 3.0)
        else:
            self.end_t = g[B(m + n)] + 1.0
        mix.event(g[B(m)], "filter", "OUTRO: filter closes and fades", end=g[B(m + n)])


# ----------------------------------------------------------------------------- checks + render
def cut_check(y, gaps, end_t):
    """Flag abrupt level collapses (> 30 dB within 20 ms, staying down 120 ms) that aren't planned gaps or the end."""
    m = y.mean(1)
    hop = int(0.01 * SR)
    n = len(m) // hop
    db = 10 * np.log10(np.mean(m[: n * hop].reshape(n, hop) ** 2, 1) + 1e-10)
    bad = []
    for i in range(5, n - 12):
        if db[i - 3] > -35 and db[i - 3] - db[i] > 30 and np.all(db[i:i + 12] < db[i - 3] - 25):
            t = i * 0.01
            if any(t0 - 0.05 <= t <= t1 + 0.05 for t0, t1 in gaps) or t > end_t - 1.5:
                continue
            if not bad or t - bad[-1] > 0.5:
                bad.append(round(t, 2))
    return bad


def render(order, seed, name, title):
    rng = np.random.default_rng(seed)
    legs, cues = plan(order, rng)
    st = Set(legs, cues, rng, title)
    mix = st.run()
    out = DATA / "remix"
    mix.master(out / f"{name}.wav", st.end_t)
    import soundfile as sf
    y, _ = sf.read(out / f"{name}.wav", dtype="float32")
    cuts = cut_check(y, mix.gaps, st.end_t)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out / f"{name}.wav"), "-b:a", "256k", str(out / f"{name}.mp3")], check=True)
    (out / f"{name}.wav").unlink()
    doc = {"title": title, "seed": seed, "durationSec": round(st.end_t, 3), "tracks": order,
           "plan": [{"slug": l.slug, "enterBar": l.enter, "payBar": l.pay, "exitBar": l.exit, "device": l.device,
                     "body": l.body, "moves": {str(k): v for k, v in l.moves.items()},
                     "leadSec": round(sum(bar_s(cues[l.slug], n) for _, n, _ in l.body), 1)} for l in legs],
           "grid": {"beats": [round(t, 4) for t in st.g.t[: st.g.n + 1]]}, "cutCheck": cuts,
           "segments": mix.segments, "events": sorted(mix.events, key=lambda e: e["t"]), "lyrics": mix.lyrics}
    (out / f"{name}.json").write_text(json.dumps(doc, indent=1))
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--songs", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--name", required=True)
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    order = a.songs.split(",")
    doc = render(order, a.seed, a.name, a.title or f"LICDJ {a.name}")
    for p in doc["plan"]:
        print(f"  {p['slug']:20s} enter {p['enterBar']:3d} pay {p['payBar']:3d} exit {p['exitBar']:3d} lead {p['leadSec']:5.1f}s "
              f"-> {p['device']:11s} moves {p['moves']} body {[(b[0], b[1], b[2]) for b in p['body']]}")
    print(f"{a.name}: {doc['durationSec']:.0f}s, {len(doc['events'])} events, cut-check flags: {doc['cutCheck']}")
