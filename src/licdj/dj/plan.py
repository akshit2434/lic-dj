"""Deciding: where to land in the next song, which transition, where to leave the current song, which small moves in between."""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

from ..theory import key_score, tempo_ratio
from .catalog import BIG, IMPACT, MELT, OVERLAP, SING_OVER, WORDY
from .flow import heat
from .listen import (
    bar_s,
    drums_at,
    first_hook,
    holes,
    hook_line,
    instr_ok,
    is_hit,
    lead_in,
    line_head,
    lines_ok,
    medley_bars,
    phrase_at,
    sung,
)

TENDER = 0.7        # songs below this heat (flow.heat) are soft: no big tricks with them


def roll_melt(device, rng):
    """Pick this transition's version of a melt device."""
    spec = {k: v[int(rng.integers(len(v)))] for k, v in MELT[device].items()}
    spec["bars"] = 4 if rng.random() < 0.7 else 2
    return spec


def melt_tail_bars(device, spec):
    return int(sum(spec["tail"])) // 4 + (1 if device == "fake_drop" else 0)


@dataclass
class Leg:
    slug: str
    enter: int = 0
    pay: int = 0                                   # source bar where it lands (becomes the lead)
    land: str = ""                                 # label of the landing phrase
    body: list = field(default_factory=list)       # [(src_bar, n_bars, tag)]
    exit: int = 0
    device: str = ""
    moves: dict = field(default_factory=dict)      # body chunk j -> move on its last bar(s)
    soft: bool = False                             # lands without a drop: no fill, no riser, no boom
    med: int = 0                                   # medley: how many bars B's voice rides before it lands
    egg: dict | None = None                        # easter egg teasing the NEXT song, placed in this leg's body


def landings(c, song):
    """Where a song can land: its payoffs (chorus/drop) and the head of a sung verse after an intro/build."""
    out = []
    ph = c["phrases"]
    for k, p in enumerate(ph):
        if p["startBar"] < 8 or p["startBar"] + 40 * c["bpm"] / 240 + 18 > ph[-1]["endBar"]:
            continue
        prev = ph[k - 1]["label"] if k else "intro"
        if is_hit(p) and not (k and is_hit(ph[k - 1])):
            out.append((p["startBar"], p["label"]))
        elif p["label"] == "verse" and p["vocals"] >= 0.45 and prev in ("intro", "build", "breakdown", "drop"):
            out.append((p["startBar"], "verse"))
    return out


def pick_landing(c, song, rng, avoid_chorus, hot=False):
    cands = landings(c, song)
    if hot or not cands:
        cands = [x for x in cands if x[1] != "verse"]
    if not cands:   # no loud chorus with enough song left after it: the loudest section that has room
        ph = [p for p in c["phrases"] if p["startBar"] >= 8 and p["startBar"] + 32 <= c["phrases"][-1]["endBar"]]
        return max(ph, key=lambda p: p["energy"])["startBar"], "drop"
    w = []
    seen = {}
    for bar, lab in cands:
        seen[lab] = seen.get(lab, 0) + 1
        base = {"chorus": 1.0, "drop": 0.9, "verse": 0.7}[lab]
        if avoid_chorus and lab in ("chorus", "drop"):
            base *= 0.3
        w.append(base * (1.0 if seen[lab] == 1 else 0.35) * (1.0 if bar < 48 else 0.5))
    w = np.array(w) / sum(w)
    return cands[int(rng.choice(len(cands), p=w))]


def make_body(c, pay, target_s):
    ph = c["phrases"]
    nb = ph[-1]["endBar"]
    body, t, skipped, cur, tag = [], 0.0, False, pay, ""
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
        if not skipped and q["label"] in ("verse", "breakdown", "intro") and q["energy"] < p["energy"] - 0.1 and p["label"] in ("chorus", "drop"):
            later = [r for r in ph[k + 1:] if r["label"] in ("chorus", "drop") and r["energy"] >= 0.5]
            if later and later[0]["endBar"] + 18 <= nb:
                cur, skipped, tag = max(q["startBar"], later[0]["startBar"] - 4), True, "skip"  # cut to the build, not onto the hit
                continue
        cur = q["startBar"]
    return body, body[-1][0] + body[-1][1]


def device_weights(ca, cb, a, b, sB, used, i, n, want=None):
    """Which devices work between these two spots, and how well. want: how hard it should hit right now (flow.py)."""
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    key_ok = key_score(ca["key"]["camelot"], cb["key"]["camelot"]) >= 0.85
    head4 = line_head(sB, b.pay - 4, b.pay) is not None
    bed = phrase_at(ca, a.exit + 2)
    w = {}
    if r <= 0.13:
        w["loop_vocal"] = 3.0 if head4 and drums_at(ca, a.exit, a.exit + 2) >= 0.6 else 0
        w["loop_tease"] = 1.4
        if r <= 0.1 and drums_at(ca, a.exit, a.exit + 5) >= 0.6 and drums_at(cb, b.pay - 6, b.pay) >= 0.6:
            w["beat_bridge"] = 1.3
        if r <= 0.07 and head4 and bed["drums"] >= 0.5 and (key_ok or bed["drums"] >= 0.7):
            w["vocal_first"] = 1.3
        if r <= 0.1 and i >= 1 and b.pay >= 16 and "long_tease" not in used and (cb["mood"]["arousal"] or 0.8) >= (ca["mood"]["arousal"] or 0.8) - 0.05:
            w["long_tease"] = 2.2
        if r <= 0.1 and b.med:
            w["medley"] = (7.0 if key_ok else 3.5) * (1.0 if bed["drums"] >= 0.4 else 0.6)
    w["dissolve"] = 1.4 if r > 0.1 else 0.5
    if hook_line(ca, a.exit - 8, a.exit):
        w["word_loop"] = 2.8 if hook_line(ca, a.exit - 4, a.exit) else 1.0
    w["scratch_vocal"] = 2.4 if head4 else 0.8
    if b.land in ("chorus", "drop") and "rewind" not in used:
        w["rewind"] = 1.2 if r > 0.07 else 0.6
    w["echo_cut"] = 1.0 if r > 0.13 else 0.25
    if "dj_solo" not in used and hook_line(ca, a.exit - 8, a.exit) and drums_at(ca, a.exit - 2, a.exit) >= 0.5 and drums_at(cb, b.pay, b.pay + 4) >= 0.6:
        w["dj_solo"] = 1.1 if i >= 1 else 0.4
    # insane drops: more likely when the tempos are too far apart to blend, never two in a row
    had = [d for d in used if d in MELT]
    if drums_at(cb, b.pay, b.pay + 4) >= 0.5 and not (used and used[-1] in MELT):
        scale = (0.75 if r > 0.13 else 0.5) * (0.5 if had else 1.0)
        has_word = bool(hook_line(ca, a.exit - 8, a.exit) or first_hook(ca))
        for d in MELT:
            w[d] = scale * (1.0 if has_word or d == "beat_melt" else 0.4)
    if want is not None:
        w = {d: x * math.exp(-((IMPACT[d] - want) / 1.1) ** 2) for d, x in w.items()}
    if heat(ca) < TENDER:       # a tender song is not a playground
        w = {d: x for d, x in w.items() if d != "dj_solo" and d not in MELT}
    if b.land == "verse":       # nothing to build up to: no big wind-ups into a verse
        w = {d: x for d, x in w.items() if d not in BIG}
    for d in list(w):
        if d in used:
            w[d] *= 0.15 if d not in ("long_tease", "dj_solo") else 0
        if used and used[-1] == d:
            w[d] = 0
    return {d: x for d, x in w.items() if x > 0}


def set_enter(b, device, c):
    """Where the incoming song's audio starts, given the device that brings it in."""
    if device in OVERLAP:
        b.enter = b.pay - OVERLAP[device] // 2
    elif device == "medley":
        b.med = b.med or min(8, b.pay)
        b.enter = b.pay - b.med
    elif device in ("echo_cut", "rewind", "dissolve"):
        b.enter = b.pay - lead_in(c, b.pay)
    elif device == "scratch_vocal":
        b.enter = b.pay - min(4, b.pay)
    else:  # dj_solo / melts: they are the build-up, B's material is taken from its landing onwards
        b.enter = b.pay


def make_leg(slug, c, song, rng, prev_land=None, first=False, target=(40, 52), hot=False):
    pay, land = pick_landing(c, song, rng, avoid_chorus=(prev_land in ("chorus", "drop") and rng.random() < 0.7), hot=hot)
    leg = Leg(slug, pay=pay, land=land)
    if first:
        leg.enter = max(0, pay - 16)
    leg.body, leg.exit = make_body(c, pay, rng.uniform(*target))
    nb = c["phrases"][-1]["endBar"]
    while leg.exit > nb - 18 and len(leg.body) > 1:  # room for a 16-bar transition or the outro
        leg.body.pop()
        leg.exit = leg.body[-1][0] + leg.body[-1][1]
    return leg


def fit_exit(leg, c, song, device, want_s):
    """Choose how much of the song plays and where exactly it is left, for the transition that comes next (None = not known).

    Every phrase end (and the middle of each phrase) is scored: near the length this moment of the set calls for, not in the middle of a
    line, not right before a chorus everyone is waiting for, and right for the device: a stretch without singing if the next voice comes
    in over it, a strong last word if that word gets repeated, the top of the energy if it ends in a slam."""
    full, _ = make_body(c, leg.pay, 2.2 * want_s)
    nb = c["phrases"][-1]["endBar"]
    bars, lines = song.a["bars"], lines_ok(song)
    room = {"long_tease": 18, "vocal_first": 12, "beat_bridge": 12}.get(device, 8)
    best, played = None, 0.0
    for j, (src, n, tag) in enumerate(full):
        for cut in ([4] if n >= 8 else []) + [n]:
            end = src + cut
            secs = played + bar_s(c, cut)
            if secs < 17 or nb - end < room or (tag == "skip" and cut < n) or (j == 0 and cut < 8):
                continue
            s = -3.0 * abs(math.log(secs / want_s)) + (0.6 if cut == n else -0.3)
            t = bars[min(end, len(bars) - 1)]["start"]
            if any(l["start"] < t - 0.4 and l["end"] > t + 0.5 for l in lines):
                s -= 1.5
            here, nxt = phrase_at(c, end - 1), phrase_at(c, end)
            if is_hit(nxt) and not is_hit(here):
                s -= 1.2
            if device in SING_OVER:
                s += 1.0 * (1 - sung(song, end, end + 8)) + 0.5 * min(1.0, drums_at(c, end, end + 4))
            elif device in WORDY:
                s += 1.1 if hook_line(c, end - 2, end) else 0.5 if hook_line(c, end - 4, end) else 0.0
            elif device:
                s += 0.9 * here["energy"]
            if best is None or s > best[0]:
                best = (s, j, cut)
        played += bar_s(c, n)
    if best:
        _, j, cut = best
        src, _, tag = full[j]
        leg.body = full[:j] + [(src, cut, tag)]
        leg.exit = src + cut
    return leg


def plan_transition(a, ca, sA, b_slug, cb, sB, rng, used, want, device=None, played=()):
    """Choose where song B lands and which device takes it there, together: each needs the other. Returns (leg of B, device)."""
    opts, lands = [], landings(cb, sB)
    if not lands or ((want > 3.8 or device in BIG) and all(l == "verse" for _, l in lands)):
        lands = lands + [pick_landing(cb, sB, rng, False, hot=True)]       # a big moment needs something big to land on
    for pay, land in lands:
        b = Leg(b_slug, pay=pay, land=land)
        fresh = 0.15 if pay in played else 1.0      # second time around, show another part of the song
        early = 1.0 if pay < 48 else 0.6
        b.med = medley_bars(sB, pay, 24 if want < 2 else 16)
        w = device_weights(ca, cb, a, b, sB, used, 1, 99, want)
        if device:
            if device in BIG and land == "verse":
                continue
            if device == "medley" and not b.med:
                b.med, fresh = min(8, pay), 0.05 * fresh
            w = {device: 1.0}
        opts += [(b, d, x * fresh * early) for d, x in w.items()]
    if not opts:                                    # asked for a big one, and this song has no listed chorus with room behind it
        pay, land = pick_landing(cb, sB, rng, False, hot=True)
        opts = [(Leg(b_slug, pay=pay, land=land), device or "echo_cut", 1.0)]
    p = np.array([o[2] for o in opts])
    b, d, _ = opts[int(rng.choice(len(opts), p=p / p.sum()))]
    b = copy.deepcopy(b)
    b.soft = IMPACT[d] < 2.7 and want < 2.7
    set_enter(b, d, cb)
    b.body, b.exit = make_body(cb, b.pay, 46)
    return b, d


def builds_up(c, leg, j):
    """Does body chunk j lead into a real lift (chorus or drop, coming from something else)? Only then does a riser make sense."""
    p, q = phrase_at(c, leg.body[j][0]), phrase_at(c, leg.body[j + 1][0])
    return is_hit(q) and not is_hit(p)


def assign_moves(leg, c, song, rng):
    calm = heat(c) < TENDER        # a tender song is not a playground
    """In-song moves on 60% of phrase boundaries (always on a skip seam, never the same twice in a row).
    Build-ups (risers, rolls, speed-up, hold) only go in front of a chorus or drop; mid-section gets light moves."""
    last = None
    leg.moves = {}
    for j in range(len(leg.body) - 1):
        seam = leg.body[j + 1][2] == "skip"
        if not seam and rng.random() > (0.2 if calm else 0.6):
            last = None
            continue
        src, nbar, _ = leg.body[j]
        last_bar = src + nbar - 1
        opts = ["drum_cut"] if instr_ok(song, last_bar) and holes(song, last_bar, 1, ["other", "vocals"]) < 0.15 else []
        if builds_up(c, leg, j):
            opts += ["filter_rise", "bass_out", "beat_roll"] + (["speed_up"] if "speed_up" not in leg.moves.values() and nbar >= 4 else [])
        if hook_line(c, src + nbar - 2, src + nbar) and instr_ok(song, last_bar):
            opts += ["hook_stutter", "hook_stutter", "scratch_fill"]
        opts = [o for o in opts if o != last and not (calm and o in ("speed_up", "scratch_fill", "beat_roll"))]
        if not opts and seam:
            opts = ["beat_roll"]    # a jump inside the song is never left bare
        if not opts:
            last = None
            continue
        mv = opts[int(rng.integers(len(opts)))]
        leg.moves[j] = mv
        last = mv


def assign_egg(a, ca, cb, rng):
    """Easter egg: a bar of the NEXT song slipped into this one, >= 12 bars before the handover."""
    if a.device == "long_tease" or rng.random() > 0.6:
        return
    bar, slots = 0, []
    for j, (src, nbar, _) in enumerate(a.body):
        bar += nbar
        if j not in a.moves and sum(x[1] for x in a.body) - bar >= 12 and j + 1 < len(a.body) and a.body[j + 1][2] != "skip":
            slots.append(j)
    if not slots:
        return
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    ks = key_score(ca["key"]["camelot"], cb["key"]["camelot"])
    kinds = (["riff"] if r <= 0.1 and ks >= 0.5 else []) + (["drums"] if r <= 0.13 else []) + (["shout"] if first_hook(cb) else [])
    if kinds:
        a.egg = {"chunk": slots[-1], "kind": kinds[int(rng.integers(len(kinds)))]}
