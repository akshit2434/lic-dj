"""LICDJ v3: short 3-4 song sets with a wide transition vocabulary. Deterministic per seed, no LLM at mix time.

Founder feedback driving this version (docs/research/01-first-experiment.md):
  - songs lead ~40-55 s from where they land; low-energy verses after a chorus get skipped
  - something changes every phrase or two (drum cut, filter rise, bass out, hook stutter, beat roll)
  - more transition types, chosen by what fits the pair, never the same one twice in a row
  - favourite: loop the music, then the next song's vocals come in (or scratch, then vocal)
  - long anticipation teases (max one per set) and easter-egg teases (a bar of the next song slipped in early)
  - don't always land chorus -> chorus; incoming vocals start at the head of a line, with a swell, never mid-line
  - varied loops (2/1/half-bar, rolls, pitch risers) and varied drums (four/stomp/bhangra/trap/garage, fills)

Transition devices (overlap = both songs share a beat grid; cut = free time between them):
  loop_vocal    overlap 8   A's instrumental loops, B's vocal line comes in over it, B's beat drops
  loop_tease    overlap 8   A's line loops (2 -> 1 bar -> stutter), B's riff teases under it, slam
  vocal_first   overlap 8   B's voice rides A's groove for a few bars, then B's beat drops
  beat_bridge   overlap 8   both songs strip to drums, kits swap, B's music + voice rebuild on top
  long_tease    overlap 16  A and B's hook trade bars, A loops while B's beat takes over, pitch climbs, drop
  scratch_vocal cut         A's word gets scratched, B's line comes in a cappella, beat drops
  rewind        cut         A spins back like a vinyl rewind, B's build plays, drop
  echo_cut      cut         A's last word echo-throws on B's tempo, B's build plays, drop
  medley        8-24 bars   mashup: B's singer takes over A's music for a verse or two, then the bands swap underneath, B plays on
  dissolve      4 + 4-8     soft handover across any tempo: A melts into reverb, B's voice and melody step out of it, drums last
  word_loop     4 bars      one strong word just heard: full, full, half, half, chopped up while the beat closes, said once alone, DROP
  dj_solo       15 bars     tension break: A tones down to one word repeating faster and faster, B's riff rises,
                            drums only, then the drop
  MELT family   5-6 bars    a word / the beat / the riff repeats faster and faster until it fuses into one note
                            (tuned to B's key), which climbs, dives or holds; straight into the DROP (or a scratch first)

Usage: uv run python -m licdj.dj --songs a,b,c --seed 1 --name mixC [--title "..."]
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import subprocess
from dataclasses import dataclass, field

import numpy as np
from pedalboard import Delay, Pedalboard, Reverb

from .common import DATA, SR
from .engine import (MELT_CURVES, Grid, Mix, Song, _at, apply_fx, boom, crash, drum_layer, fade, fill, kick, melt,
                     noise_riser, reverse_cymbal, reverse_swell, short_rms, spinback, sub_drop, sweep_filter, whoosh)
from .flow import IMPACT, Flow, heat
from .planner import cue, key_score, tempo_ratio
from .scratch import PHRASES, best_syllable, cut_sample, scratch

OVERLAP = {"loop_vocal": 8, "loop_tease": 8, "vocal_first": 8, "beat_bridge": 8, "long_tease": 16}
CUT = {"scratch_vocal", "rewind", "echo_cut"}
SOLO_BARS = (4, 4, 7)  # dj_solo: A tones down | single word repeats (tempo ramps) | silence, B rises, beats only
DEVICES = ("loop_vocal", "loop_tease", "vocal_first", "beat_bridge", "long_tease", "scratch_vocal", "rewind", "echo_cut", "dj_solo",
           "medley", "dissolve", "word_loop", "word_spiral", "beat_melt", "dive_bomb", "crab_drop", "fake_drop")

# The melt family: one engine (Set.melt_device), five characters. Everything in a tuple is rolled per transition.
#   src   what repeats: a word just heard, the full beat, or the riff
#   bed   what happens behind it: music vanishes / a muffled loop stays under it / everything gets louder with it
#   path  where the note goes once the repeats have fused
#   tail  (beats of note, beats of scratching) after the repeats, on B's tempo. Never silence: energy has to peak at the drop
MELT = {
    "word_spiral": {"src": ("word",), "bed": ("vanish", "under"), "path": ("up", "up", "hold"), "curve": tuple(MELT_CURVES),
                    "climb": (5, 9, 12), "tail": ((4, 0), (8, 0)), "drop": ("plain", "bass")},
    "beat_melt": {"src": ("mix",), "bed": ("loud",), "path": ("up",), "curve": ("halving", "triplets", "yoyo"),
                  "climb": (0, 5, 7), "tail": ((4, 0),), "drop": ("plain", "bass")},
    "dive_bomb": {"src": ("word", "riff"), "bed": ("vanish", "loud"), "path": ("down",), "curve": ("halving", "triplets", "bouncing"),
                  "climb": (-5, 0, 7), "tail": ((4, 0), (8, 0)), "drop": ("bass",)},
    "crab_drop": {"src": ("word", "mix"), "bed": ("vanish", "under"), "path": ("up", "hold"), "curve": ("halving", "triplets", "yoyo"),
                  "climb": (0, 7), "tail": ((4, 4),), "drop": ("plain", "bass")},
    "fake_drop": {"src": ("word", "mix"), "bed": ("under", "loud"), "path": ("up",), "curve": ("halving", "bouncing"),
                  "climb": (5, 9), "tail": ((4, 0),), "drop": ("bass",)},
}
BIG = {"long_tease", "rewind", "dj_solo", "word_loop", *MELT}     # wind-ups that need a real chorus or drop to land on
TONICS = {n: i for i, ns in enumerate(("C", "C# Db", "D", "D# Eb", "E", "F", "F# Gb", "G", "G# Ab", "A", "A# Bb", "B")) for n in ns.split()}


def tonic_hz(c, lo=261.6):
    """The song's home note in the octave starting at lo (a C)."""
    return lo * 2 ** (TONICS.get(c["key"]["tonic"].replace("♯", "#").replace("♭", "b"), 0) / 12)


def roll_melt(device, rng):
    """Pick this transition's version of a melt device."""
    spec = {k: v[int(rng.integers(len(v)))] for k, v in MELT[device].items()}
    spec["bars"] = 4 if rng.random() < 0.7 else 2
    return spec


def melt_tail_bars(device, spec):
    return int(sum(spec["tail"])) // 4 + (1 if device == "fake_drop" else 0)


def B(bar, beat=0):
    return bar * 4 + beat


def bar_s(c, n):
    return n * 240 / c["bpm"]


def phrase_at(c, bar):
    for p in c["phrases"]:
        if p["startBar"] <= bar < p["endBar"]:
            return p
    return c["phrases"][-1]


def is_hit(p):
    """A section worth building up to: a chorus or drop that is actually loud (some are labelled so but are nearly empty)."""
    return p["label"] in ("chorus", "drop") and p["energy"] >= 0.5


def lead_in(c, pay):
    """How many bars before the hit a hard cut should come in: the build in front of it, 4 to 8 bars."""
    if pay < 4:
        return pay
    p = phrase_at(c, pay - 1)
    return min(8, max(4, pay - p["startBar"]), pay)


def punjabi(c):
    labs = " ".join((c["mood"].get("labels") or []) + [c["mood"].get("summary") or ""]).lower()
    return any(k in labs for k in ("bhangra", "punjabi", "dhol"))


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


# ----------------------------------------------------------------------------- lyric helpers
def lines_ok(song):
    return [l for l in song.a.get("lyrics", {}).get("lines", []) if l.get("words") and l.get("ok", True)]


def line_head(song, b_lo, b_hi):
    """First trusted lyric line that STARTS inside source bars [b_lo, b_hi) (a beat of pickup allowed)."""
    bars = song.a["bars"]
    if b_lo < 0 or b_hi > len(bars):
        return None
    beat = 60 / song.a["tempo"]["bpm"]
    t_lo, t_hi = bars[b_lo]["start"] - 0.5 * beat, bars[min(b_hi, len(bars) - 1)]["start"] - 0.25 * beat
    for ln in lines_ok(song):
        if t_lo <= ln["start"] < t_hi:
            return ln
    return None


def instr_ok(song, bar):
    bars = song.a["bars"]
    return 0 <= bar < len(bars) and bars[bar].get("vocalRatio", 0) < 0.95


_DRUMS = {}


def drums_at(c, b0, b1, song=None):
    """Weakest bar's drum level in [b0, b1), relative to the song's typical drum bar (1.0 = normal groove)."""
    slug = c["slug"]
    if slug not in _DRUMS:
        sg = song or Song(slug)
        d = sg.audio(["drums"]).mean(1)
        rms = np.array([np.sqrt(np.mean(d[int(b["start"] * SR): int(b["end"] * SR)] ** 2) + 1e-12) for b in sg.a["bars"]])
        _DRUMS[slug] = rms / np.median(rms)
    r = _DRUMS[slug][max(0, b0): max(b0 + 1, b1)]
    return float(r.min()) if len(r) else 0.0


_HOLES = {}


def holes(song, bar, n_bars, stems=None):
    """Longest stretch (seconds) of near-silence in these stems over [bar, bar + n_bars): songs stop for a breath more often than you'd think,
    which is fine once but becomes a hole in the mix when that bar is looped or stripped further."""
    key = (song.slug, bar, n_bars, tuple(stems or ()))
    if key not in _HOLES:
        bars = song.a["bars"]
        if bar < 0 or bar + n_bars > len(bars):
            return 99.0
        full = song.audio(None)
        h = int(0.02 * SR)
        lv = lambda y: np.sqrt((y[: len(y) // h * h].reshape(-1, h * 2) ** 2).mean(1))
        ref = np.median(lv(full[int(bars[max(0, bar - 8)]["start"] * SR): int(bars[bar + n_bars - 1]["end"] * SR)]))
        x = lv(song.audio(stems)[int(bars[bar]["start"] * SR): int(bars[bar + n_bars - 1]["end"] * SR)])
        run = best = 0
        for q in x < ref * 0.12:        # about 18 dB under the groove
            run = run + 1 if q else 0
            best = max(best, run)
        _HOLES[key] = best * 0.02
    return _HOLES[key]


_LOOPS = {}


def best_loop(song, bar, stems=None, back=12, ahead=0):
    """The 2 bars around source bar `bar` that loop best: full sound, no hole (least of all in the last beat), and the song's own
    next bar resembles the loop's first one, so the jump back is not noticed. Recent bars win ties."""
    key = (song.slug, bar, tuple(stems or ()), back, ahead)
    if key in _LOOPS:
        return _LOOPS[key]
    bars, y = song.a["bars"], song.audio(stems)
    lo, hi = max(0, bar - back), min(bar + ahead, len(bars) - 3)

    def env(b0, n, cells):          # level of `cells` equal slices over n bars
        a, z = int(bars[b0]["start"] * SR), int(bars[b0 + n - 1]["end"] * SR)
        e = np.interp(np.linspace(0, 1, cells * 64), np.linspace(0, 1, z - a), (y[a:z] ** 2).mean(1))
        return 10 * np.log10(e.reshape(cells, 64).mean(1) + 1e-7)

    def quiet(b):                   # share of the loop that is (nearly) nothing: what makes a loop sound like it stops and starts
        a, z = int(bars[b]["start"] * SR), int(bars[b + 1]["end"] * SR)
        h = int(0.02 * SR)
        x = 10 * np.log10((y[a: a + (z - a) // h * h].reshape(-1, h * 2) ** 2).mean(1) + 1e-9)
        return float(np.mean(x < np.percentile(x, 80) - 14))

    ref = np.percentile([np.mean(env(b, 1, 8)) for b in range(max(0, lo - 8), hi + 2)], 75)
    best, best_s = min(bar, max(hi, 0)), 1e9
    for b in range(lo, hi + 1):
        e = env(b, 2, 16)           # eighth notes
        thin = max(0.0, ref - np.mean(e))
        tail = max(0.0, max(np.mean(e) - np.mean(e[14:]), np.mean(e[8:]) - np.mean(e[14:])) - 2)
        seam = np.mean(np.abs(env(b + 2, 1, 16) - env(b, 1, 16)))
        s = 40 * max(0.0, holes(song, b, 2, stems) - 0.06) + 25 * quiet(b) + thin + tail + 0.5 * seam + 0.15 * abs(bar - b) + (1.0 if (bar - b) % 2 else 0)
        if s < best_s:
            best, best_s = b, s
    _LOOPS[key] = best
    return best


def hook_line(c, b0, b1):
    cands = [l for l in c["loops"] if b0 <= l["bar"] < b1]
    cands.sort(key=lambda l: (not l["hook"], -l["bar"]))
    return cands[0] if cands else None


def full_beat(song, bar, stems=None, back=3):
    """Index of the beat near the end of source bar `bar` that stays loud all the way through: rolls and risers repeat one beat dozens
    of times, so a beat that is a hit followed by nothing turns into a stutter of silences."""
    y, k1 = song.audio(stems), song.beat_index(song.a["bars"][min(bar, len(song.a["bars"]) - 1)]["start"]) + 4
    best, best_s = max(0, k1 - 4), -1e9
    h = int(0.02 * SR)
    for k in range(max(0, k1 - 4 * (back + 1)), min(k1, len(song.beats) - 1)):
        s = y[int(song.beats[k] * SR): int(song.beats[k + 1] * SR)]
        x = 10 * np.log10((s[: len(s) // h * h].reshape(-1, h * 2) ** 2).mean(1) + 1e-9)
        sc = np.percentile(x, 15) + 0.5 * x.max() + (1.5 if (k1 - k) % 4 == 0 else 0)      # a downbeat if it is about as good
        if sc > best_s:
            best, best_s = k, sc
    return best


def glue():
    """A little room sound: fills the cracks between drum hits and carries each pass of a loop into the next."""
    return Pedalboard([Reverb(room_size=0.45, damping=0.4, wet_level=0.16, dry_level=0.92)])


def strong_word(song, ln):
    """The word of this line worth repeating: long enough to be understood, sung loud, and as late in the line as possible."""
    v = song.audio(["vocals"])
    best, best_s = ln["words"][0], -1e9
    for k, w in enumerate(ln["words"]):
        d = w["end"] - w["start"]
        y = v[int(w["start"] * SR): int(max(w["end"], w["start"] + 0.2) * SR)]
        s = min(d, 0.7) * 3 + 0.12 * min(len(w["roman"]), 7) + 0.25 * 20 * np.log10(np.sqrt(np.mean(y ** 2)) + 1e-5) / 6 + 0.1 * k
        if s > best_s:
            best, best_s = w, s
    return best


def sung(song, b0, b1):
    """Share of bars in [b0, b1) with someone singing."""
    bars = song.a["bars"][max(0, b0): max(0, b1)]
    return float(np.mean([b.get("vocalRatio", 0) > 0.35 for b in bars])) if bars else 0.0


def medley_bars(song, pay, longest=24):
    """How many bars before its landing B's voice can ride on A's music: it has to start on the head of a line and keep singing."""
    for v in (24, 16, 12, 8):
        if v > longest or pay < v or sung(song, pay - v, pay) < 0.65:
            continue
        ln = line_head(song, pay - v, pay - v + 3)
        if ln is not None and ln["start"] > song.a["bars"][pay - v]["start"] - 0.08:     # no pick-up cut off
            return v
    return 0


def first_hook(c):
    hs = [l for l in c["loops"] if l["hook"]] or c["loops"]
    return hs[0] if hs else None


# ----------------------------------------------------------------------------- planning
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
    if "dj_solo" not in used and (first_hook(ca) or hook_line(ca, a.exit - 8, a.exit)) and drums_at(cb, b.pay, b.pay + 4) >= 0.6:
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


def choose_device(ca, cb, a, b, sB, used, i, n, rng):
    w = device_weights(ca, cb, a, b, sB, used, i, n)
    ds = list(w)
    p = np.array([w[d] for d in ds]) / sum(w.values())
    return ds[int(rng.choice(len(ds), p=p))]


SING_OVER = {"medley", "vocal_first", "loop_vocal", "beat_bridge", "dissolve"}      # B sings over A: A should be done singing
WORDY = {"word_loop", "word_spiral", "crab_drop", "fake_drop", "loop_tease", "echo_cut", "scratch_vocal", "dj_solo"}   # needs a last word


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
    calm = heat(c) < 0.7        # a tender song is not a playground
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


def plan(order, rng):
    cues = {s: cue(s) for s in order}
    songs = {s: Song(s) for s in order}
    flow = Flow(cues, [(order[0], None)])
    a = make_leg(order[0], cues[order[0]], songs[order[0]], rng, first=True)
    legs, used = [a], []
    for s in order[1:]:
        want = flow.want(s)
        b, d = plan_transition(a, cues[a.slug], songs[a.slug], s, cues[s], songs[s], rng, used[-3:], want)
        fit_exit(a, cues[a.slug], songs[a.slug], d, flow.seconds(rng))
        a.device = d
        used.append(d)
        flow.push(s, d)
        legs.append(b)
        a = b
    fit_exit(a, cues[a.slug], songs[a.slug], None, 58)
    a.device = "ending"
    for leg in legs:
        assign_moves(leg, cues[leg.slug], songs[leg.slug], rng)
    for x, y in zip(legs, legs[1:]):
        assign_egg(x, cues[x.slug], cues[y.slug], rng)
    return legs, cues


# ----------------------------------------------------------------------------- execution
class Set:
    def __init__(self, legs, cues, rng, title):
        self.legs, self.cues, self.rng, self.title = legs, cues, rng, title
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
            if leg.device == "ending":
                g.add(B(8), c["bpm"])
                break
            if leg.device == "hold":  # live mode: stop at the exit, the next block continues from here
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
        self.mix = mix = Mix(seconds=g[g.n] + 30, title=self.title)
        L0 = self.legs[0]
        s0, c0 = self.songs[L0.slug], self.cues[L0.slug]
        if not continuing:
            mix.place(s0, self.sbeat(L0.slug, L0.enter), B(L0.pay - L0.enter), g, 0, fade_in=2, label=f"{c0['title']} intro/build")
            mix.event(0, "note", f"OPEN: {c0['title']} from its {phrase_at(c0, L0.enter)['label']}", slug=L0.slug)
            self.payoff(self.m[L0.slug]["pay"], L0.slug, bars=2, fill_kind="snare" if L0.pay - L0.enter >= 2 else None)
        for i, leg in enumerate(self.legs):
            self.body(leg, self.legs[i + 1] if i + 1 < len(self.legs) else None)
            if leg.device == "ending":
                self.ending(leg)
                break
            if leg.device == "hold":
                self.end_t = g[B(self.m[leg.slug]["exit"])]
                break
            getattr(self, "melt_device" if leg.device in MELT else leg.device)(leg, self.legs[i + 1])
        return mix

    # ------------------------------------------------------------------ shared pieces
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

    # ------------------------------------------------------------------ body + moves + easter eggs
    def body(self, leg, nxt):
        mix, g = self.mix, self.g
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        mb = self.m[leg.slug]["pay"]
        for j, (src, n, tag) in enumerate(leg.body):
            mv = leg.moves.get(j)
            egg = leg.egg if leg.egg and leg.egg["chunk"] == j else None
            tail = {"drum_cut": 1, "filter_rise": 2, "hook_stutter": 1, "beat_roll": 1, "speed_up": 2}.get(mv, 0)
            if egg and egg["kind"] == "drums":
                tail = 1
            if tag == "skip":
                mix.event(g[B(mb)], "edit", f"SKIP THE VERSE: jump to the next {phrase_at(c, src)['label']}", slug=leg.slug)
            mix.place(s, self.sbeat(leg.slug, src), B(n - tail), g, B(mb), fade_in=0.03 if tag == "skip" else 0,
                      fade_out=0.08 if tail else (0.03 if j + 1 < len(leg.body) and leg.body[j + 1][2] == "skip" else 0),
                      label=f"{c['title']} {phrase_at(c, src)['label']}")
            t_end = B(mb + n)
            sb_tail = self.sbeat(leg.slug, src + n - tail)
            if mv == "drum_cut":
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["other", "vocals"], fade_in=0.08, label=f"{c['title']} drums out (1 bar)")
                mix.add(crash(gain=0.16), g[t_end])
                drum_layer(mix, g, t_end, 1, self.style_for(leg.slug), level=0.9, fade_bars=1, label="DJ DRUMS slam back (1 bar)")
                mix.event(g[t_end - 4], "move", "DRUM CUT: beat drops out for a bar, slams back", end=g[t_end], slug=leg.slug)
            elif mv == "filter_rise":
                mix.place(s, sb_tail, 8, g, t_end - 8, hp=(30, 1400), label=f"{c['title']} filter rise")
                fill(mix, g, t_end, ["snare", "triplet"][int(self.rng.integers(2))], n_beats=8, gain=0.75)
                mix.add(crash(gain=0.18), g[t_end])
                mix.add(sub_drop(gain=0.5), g[t_end])
                mix.event(g[t_end - 8], "move", "FILTER RISE into the next phrase", end=g[t_end], slug=leg.slug)
            elif mv == "bass_out":
                t0 = g[t_end - 4]
                mix.thin(t0, g[t_end], 400, label="BASS OUT: one bar, then it slams back")
                rc = reverse_cymbal(g[t_end] - t0, gain=0.3)
                mix.add_post(rc, g[t_end] - len(rc) / SR)
                mix.add(crash(gain=0.16), g[t_end])
            elif mv == "beat_roll":
                kr = full_beat(s, src + n - 1)
                w = {"start": s.beats[kr], "end": s.beats[kr] + g.beat_len(t_end - 4), "roman": "(beat)"}
                mix.stutter(s, w, g, t_end - 4, [1, 1, 0.5, 0.5, 0.25, 0.25, 0.25, 0.25], stems=None, gain=1.0, label="BEAT ROLL into the next phrase")
                mix.add(crash(gain=0.16), g[t_end])
            elif mv == "speed_up":
                self.speed_up(leg, src + n, t_end, sb_tail)
            elif mv == "scratch_fill":
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["drums", "bass"], fade_in=0.08, label=f"{c['title']} (beat under the scratch)", lyrics=False)
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["other"], fade_in=0.08, gain=0.6, label=f"{c['title']} (music under the scratch)", lyrics=False)
                self.scratch(leg.slug, src + n, t_end - 4)
                mix.add(crash(gain=0.14), g[t_end])
            elif mv == "hook_stutter":
                ln = hook_line(c, src + n - 2, src + n)
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["drums", "bass", "other"], fade_in=0.08, label=f"{c['title']} (vocals to stutter)", lyrics=False)
                w = s.refine_onset(dict(ln["words"][0]))
                mix.stutter(s, w, g, t_end - 4, [1, 1, 0.5, 0.5, 1], stems=("vocals",), gain=1.05, label=f"STUTTER '{w['roman']}' (hook just heard)")
                mix.add(crash(gain=0.14), g[t_end])
            if egg:
                self.easter_egg(leg, nxt, egg, t_end, sb_tail)
            mb += n

    def easter_egg(self, a, b, egg, t_end, sb_tail):
        """One bar of the next song slipped in early: its riff, its drums, or its hook word echoing."""
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        kind = egg["kind"]
        if kind == "drums" and holes(sB, b.pay, 1, ["drums"]) > 0.3:
            kind = "riff"
        if kind == "riff":
            mix.place(sB, self.sbeat(b.slug, b.pay), 4, g, t_end - 4, stems=["other"], hp=(400, 250), gain=0.55, fade_in=0.5, fade_out=1,
                      lyrics=False, label=f"EGG: {cB['title']} riff")
            label = f"EASTER EGG: a bar of {cB['title']}'s riff slips in"
        elif kind == "drums":
            mix.place(sA, sb_tail, 4, g, t_end - 4, stems=["bass", "other", "vocals"], fade_in=0.08, label=f"{cA['title']} (drums swapped out)")
            mix.place(sB, self.sbeat(b.slug, b.pay), 4, g, t_end - 4, stems=["drums"], gain=0.9, fade_in=0.05, lyrics=False,
                      label=f"EGG: {cB['title']} drums")
            label = f"EASTER EGG: {cB['title']}'s beat plays under {cA['title']} for one bar"
        else:
            h = first_hook(cB)
            w = sB.refine_onset(dict(h["words"][0]))
            v = sB.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.35, w["end"] - w["start"] + 0.08)) * SR)]
            beatA = g.beat_len(t_end - 1)
            tail = apply_fx(fade(v, 0, int(0.03 * SR)), Pedalboard([Delay(delay_seconds=beatA, feedback=0.45, mix=0.55),
                                                                    Reverb(room_size=0.7, wet_level=0.35, dry_level=0.9)]))
            mix.add(tail, g[t_end - 2], sB.gain * 0.7)
            label = f"EASTER EGG: '{w['roman']}' from {cB['title']} echoes over {cA['title']}"
        mix.event(g[t_end - 4], "egg", label, end=g[t_end], slug=b.slug)

    # ------------------------------------------------------------------ devices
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

    WORD_LOOPS = (("{w}... {w}... {h}-{h}-{q}-{q}", [2, 2, 1, 1, 1, 1] + [0.5] * 8 + [1, 1]),
                  ("{w} {w} {w}!  {h}-{h} {w}!", [1, 1, 2, 1, 1, 2, 0.5, 0.5, 1, 0.5, 0.5, 1, 1, 1]),
                  ("{w}... {w}, {w}, {q}-{q}-{q}", [2, 2, 2, 2, 1, 1] + [1 / 3] * 6 + [0.25] * 8))

    def word_loop(self, a, b):
        """The word the crowd just heard, again and again: whole, then halves, then chopped, climbing three semitones while the beat closes
        down underneath. For the last two beats the music is gone and the word is said once, alone. Then the drop."""
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, cB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        ln = hook_line(cA, a.exit - 4, a.exit) or hook_line(cA, a.exit - 8, a.exit) or first_hook(cA)
        if ln:
            w, stems = sA.refine_onset(dict(strong_word(sA, ln))), ("vocals",)
            w["end"] = min(max(w["end"], w["start"] + 0.35), w["start"] + 1.1)
        else:
            k = self.sbeat(a.slug, a.exit - 1)
            w, stems = {"start": sA.beats[k], "end": sA.beats[k + 1], "roman": "(beat)"}, None
        name, pattern = self.WORD_LOOPS[int(rng.integers(len(self.WORD_LOOPS)))]
        r = w["roman"]
        text = name.format(w=r, h=r[: max(3, len(r) * 2 // 3)], q=r[: max(2, len(r) // 3)])
        # the beat stays for two bars behind a closing filter, then only a pulse and the snares
        bed = best_loop(sA, a.exit - 2, ["drums"])
        near = tempo_ratio(cA["bpm"], cB["bpm"]) <= 0.2
        if near:
            mix.place(sA, self.sbeat(a.slug, bed), 8, g, B(m), stems=["drums"], lp=(14000, 400), gain=0.9, lyrics=False, label=f"{cA['title']} drums closing")
        mix.place(sA, self.sbeat(a.slug, a.exit), 8, g, B(m), stems=["bass", "other"], lp=(5000, 250), env=[(0, 0.7), (8, 0)], lyrics=False, label=f"{cA['title']} music leaves")
        for q in range(0 if not near else 8, 14):
            mix.add(kick(0.28 + 0.015 * q, f0=110, f1=44, decay=0.35), g[B(m) + q])
        fill(mix, g, B(m + 4), "snare", n_beats=8, gain=0.8)
        # level: the word carries this alone, so it sits where the song was
        v = sA.audio(list(stems) if stems else None)[int(w["start"] * SR): int(w["end"] * SR)]
        i = int(sA.beats[self.sbeat(a.slug, max(0, a.exit - 4))] * SR)
        ref = np.sqrt(np.mean(sA.audio(None)[i: i + 6 * SR] ** 2))
        gain = float(np.clip(0.95 * ref / (np.percentile(short_rms(v), 85) + 1e-6), 0.7, 2.6))
        mix.stutter(sA, w, g, B(m), pattern, stems=stems, gain=gain, pitch_rise=3.0, label=f"WORD LOOP: '{text}' (just heard)")
        hall = Pedalboard([Reverb(room_size=0.9, wet_level=0.35, dry_level=0.0)])
        say = fade(v, int(0.004 * SR), int(0.04 * SR))
        for q in (0, 4):
            mix.add(apply_fx(say, hall, tail_s=2.0), g[B(m) + q], sA.gain * gain * 0.6)
        mix.add(noise_riser(g[B(m + 4)] - g[B(m)], gain=0.3), g[B(m)])
        # last two beats: just the word, big and in the clear
        p = g[B(m + 4) - 2]
        mix.gap(p, g[B(m + 4)], f"ALONE: '{r}', then the drop")
        mix.add_post(apply_fx(say, Pedalboard([Reverb(room_size=0.8, wet_level=0.3, dry_level=1.0)]), tail_s=1.5), p - 0.004, sA.gain * gain * 1.05)
        rc = reverse_cymbal(g[B(m + 4)] - p, gain=0.28)
        mix.add_post(rc, g[B(m + 4)] - len(rc) / SR)
        self.payoff(m + 4, b.slug, fill_kind=None)
        mix.add(boom(tonic_hz(cB, 32.7), 2.0, 0.6), g[B(m + 4)])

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
        got = self.vocal_in(b, m + 8, 4, 0, gain=1.1)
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

    def dj_solo(self, a, b):
        """Tension break: A tones down, one word repeats faster and faster, B's riff rises,
        drums only, then the drop."""
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        a1, a2, b1 = SOLO_BARS
        m = self.m[a.slug]["exit"]
        ka, kb = self.sbeat(a.slug, a.exit), self.sbeat(b.slug, b.pay)
        mix.place(sA, ka, 8, g, B(m), stems=["drums", "bass"], fade_out=8, lyrics=False, label=f"{cA['title']} beat leaves")
        mix.place(sA, ka, B(a1), g, B(m), stems=["other", "vocals"], lp=(12000, 600), env=[(0, 1), (B(a1), 0.55)], label=f"{cA['title']} tones down")
        mix.event(g[B(m)], "solo", f"DJ SOLO: {cA['title']} tones down", end=g[B(m + a1)], slug=a.slug)
        ln = hook_line(cA, a.exit - 8, a.exit) or first_hook(cA)
        w = sA.refine_onset(dict(ln["words"][0]))
        w = {**w, "end": max(w["end"], w["start"] + 0.35)}
        for k in range(a2):  # a low drone holds the floor under the word (1 bar of A's music, looped, filter closing)
            mix.place(sA, ka + B(a1) - 4, 4, g, B(m + a1 + k), stems=["other"], lp=(600 - 100 * k, 500 - 100 * k), gain=0.4,
                      fade_in=0.1, fade_out=0.1, lyrics=False, label="drone")
        v = sA.audio(["vocals"])[int(w["start"] * SR): int(w["end"] * SR)]
        f_low = tonic_hz(cB, 65.4)      # the next song's home note hums underneath and swells, so the word never hangs in nothing
        n = int((g[B(m + a1 + a2)] - g[B(m + a1)]) * SR)
        tt = np.arange(n) / SR
        hum = np.tanh(1.5 * sum(np.sin(2 * np.pi * f_low * h * d * tt) / h for h in (1, 2, 3) for d in (1, 1.004))) * np.linspace(0.09, 0.2, n)
        mix.add(fade(np.stack([hum, hum], 1).astype(np.float32), int(0.5 * SR), int(0.05 * SR)), g[B(m + a1)])
        wash = apply_fx(fade(v, int(0.005 * SR), int(0.03 * SR)), Pedalboard([Reverb(room_size=0.92, wet_level=0.6, dry_level=0.0)]), tail_s=2.5)
        for k in range(4):  # the sparse repeats ring out into a wash
            mix.add(wash, g[B(m + a1, 2 * k)], sA.gain * 0.6)
        mix.stutter(sA, w, g, B(m + a1), [2, 2, 2, 2, 1, 1, 1, 1] + [0.5] * 8, stems=("vocals",), gain=1.1, pitch_rise=2.0,
                    label=f"ONE WORD: '{w['roman']}' repeating, faster and faster")
        for k in range(a2):
            mix.add(kick(0.22 + 0.06 * k, f0=110, f1=42, decay=0.4), g[B(m + a1 + k)])
            if k >= 2:
                mix.add(kick(0.18 + 0.05 * k, f0=110, f1=42, decay=0.4), g[B(m + a1 + k, 2)])
        mb = m + a1 + a2 + 1     # one bar of utter silence, only the last word ringing out
        mix.gap(g[B(mb - 1)], g[B(mb)], "UTTER SILENCE (1 bar)")
        mix.add_post(wash, g[B(mb - 1)], sA.gain * 0.5)
        b1 -= 1
        mix.add(kick(0.4), g[B(mb)])
        drum_layer(mix, g, B(mb), 2, "four", level=0.35, fade_bars=0, label="PULSE under the riff")
        mix.place(sB, kb, 8, g, B(mb), stems=["other"], hp=(1500, 200), env=[(0, 0.5), (8, 0.9)], lyrics=False, label=f"{cB['title']} riff rising")
        mix.add(noise_riser(g[B(mb + 2)] - g[B(mb)], gain=0.2), g[B(mb)])
        mix.thin(g[B(mb + 1, 2)], g[B(mb + 2)])
        mix.add(crash(gain=0.16), g[B(mb + 2)])
        self.beats_only(b.slug, b.pay, b1 - 2, B(mb + 2), env=((0, 0.8), (1, 1)), label=f"{cB['title']} BEATS ONLY")
        drum_layer(mix, g, B(mb + 2), b1 - 2, self.style_for(b.slug), level=0.7, fade_bars=0, label="DJ DRUMS under the beat-only section")
        mix.place(sB, kb, 8, g, B(mb + b1 - 2), stems=["other"], hp=(3000, 300), env=[(0, 0.1), (8, 0.8)], lyrics=False, label=f"{cB['title']} riff rising again")
        mix.add(noise_riser(g[B(mb + b1)] - g[B(mb + b1 - 2)], gain=0.2), g[B(mb + b1 - 2)])
        fill(mix, g, B(mb + b1), ["snare", "triplet", "toms", "dhol"][int(rng.integers(4))], n_beats=4)
        mix.event(g[B(mb + 2)], "solo", "BEATS ONLY, then the drop", end=g[B(mb + b1)], slug=b.slug)
        self.payoff(mb + b1, b.slug, fill_kind=None)

    # ------------------------------------------------------------------ melt family
    def melt_source(self, slug, kind, bar, scratched=False):
        """(audio, anchor sample, how long the repeated bit lasts, name) for the bit that will repeat, heard just before source bar `bar`."""
        s, c = self.songs[slug], self.cues[slug]
        ln = hook_line(c, bar - 8, bar) or first_hook(c)
        if kind == "word" and ln:
            w = self.melt_word = best_syllable(s, ln["words"]) if scratched else s.refine_onset(dict(ln["words"][0]))
            return s.audio(["vocals"]), int((w["start"] - 0.015) * SR), min(0.7, max(0.35, w["end"] - w["start"] + 0.05)), f"'{w['roman']}'"
        self.melt_word = None
        k = full_beat(s, bar - 1, ["other"] if kind == "riff" else None)
        i = max(0, int((s.beats[k] - 0.005) * SR))
        y = s.audio(None)
        if kind == "riff":
            riff, n = s.audio(["other"]), int(60 / c["bpm"] * SR)
            if np.std(riff[i: i + n]) > 0.3 * np.std(y[i: i + n]):      # otherwise there is no riff here to repeat
                y = riff
            else:
                kind = "mix"
        return y, i, 4 * 60 / c["bpm"], "the riff" if kind == "riff" else "the beat"

    def lay_melt(self, slug, kind, bar, at_beat, steps, note_beats, f_note, path, climb, level, post=False, wet=0.3, drop=None, scratched=False):
        """Render a melt whose first repeat falls on master beat at_beat. Returns (time the note starts, its end, what repeats)."""
        g = self.g
        y, anchor, dur, name = self.melt_source(slug, kind, bar, scratched)
        pos = at_beat + np.r_[0, np.cumsum(steps)]
        t0 = _at(g, pos[0])
        t_note, t_end = _at(g, float(round(pos[-1], 6))), _at(g, float(round(pos[-1] + note_beats, 6)))
        out = melt(y, anchor, dur, [_at(g, float(p)) - t0 for p in pos[:-1]], t_note - t0, t_end - t0, f_note, path, climb)
        # loudness follows the song that was playing, not how loud this one word happened to be
        refs = []
        for sl, at in [(slug, bar - 4)] + ([drop] if drop else []):
            so = self.songs[sl]
            i = int(so.beats[self.sbeat(sl, max(0, at))] * SR)
            refs.append(np.sqrt(np.mean(so.audio(None)[i: i + 6 * SR] ** 2)) * so.gain)
        ref = min(refs)     # never louder than what it drops into
        out *= min(8.0, level * ref / (np.percentile(short_rms(out), 95) + 1e-6))
        n_note = int((t_note - t0) * SR)
        out[n_note:] *= min(1.0, 0.8 * level * ref / (np.sqrt(np.mean(out[n_note:] ** 2)) + 1e-6))
        out *= np.linspace(0.75, 1.0, len(out))[:, None].astype(np.float32)     # keeps growing, but the drop stays the loudest moment
        if wet:
            out = apply_fx(out, Pedalboard([Reverb(room_size=0.85, wet_level=wet, dry_level=1.0)]), tail_s=1.5)
        (self.mix.add_post if post else self.mix.add)(out, t0)
        return t_note, t_end, name

    def speed_up(self, leg, bar, t_end, sb_tail):
        """In-song move: 2 bars where a word or the beat speeds up into a note that runs right into the song slamming back."""
        mix, g, rng = self.mix, self.g, self.rng
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        kind = "word" if hook_line(c, bar - 8, bar) and rng.random() < 0.6 else "mix"
        loud = rng.random() < 0.5
        if loud:
            mix.place(s, sb_tail, 8, g, t_end - 8, stems=["drums"], hp=(60, 2500), fade_in=0.05, lyrics=False, label=f"{c['title']} drums thinning out")
        else:
            mix.place(s, sb_tail, 4, g, t_end - 8, stems=["drums", "bass", "other"], lp=(6000, 300), env=[(0, 0.8), (4, 0)], lyrics=False,
                      label=f"{c['title']} music vanishes")
        path = ("up", "down")[int(rng.random() < 0.35)]
        _, _, name = self.lay_melt(leg.slug, kind, bar, t_end - 8, [1, 1, 0.5, 0.5] + [0.25] * 8 + [0.125] * 8, 2.0, tonic_hz(c), path,
                                   7 if path == "up" else -3, 0.7)
        mix.add(noise_riser(g[t_end] - g[t_end - 8], gain=0.14), g[t_end - 8])
        mix.thin(g[t_end - 2], g[t_end], 100 if path == "down" else 220)
        mix.add(crash(), g[t_end])
        mix.add(boom(tonic_hz(c, 32.7) if path == "down" else 46, 1.6, 0.6), g[t_end])
        mix.event(g[t_end - 8], "move", f"SPEED UP: {name} repeats faster and faster into one note, then slams back", end=g[t_end], slug=leg.slug)

    def melt_device(self, a, b):
        """The insane drops: see MELT. Repeats on A's tempo, then the note (which has no tempo, so it hides the tempo jump),
        which runs into the drop (or into a scratch or a second wind-up that does). No dead air anywhere."""
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, cB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug]
        sp, dev = self.spec[b.slug], a.device
        m, n = self.m[a.slug]["exit"], sp["bars"]
        ka = self.sbeat(a.slug, a.exit)
        note_b, _ = sp["tail"]
        p_tail, p_pay = B(m + n), B(self.m[b.slug]["pay"])
        steps = MELT_CURVES[sp["curve"]](n)
        f = tonic_hz(cB)

        # behind the repeats
        if sp["bed"] == "loud":
            stems = ["bass", "other"] if sp["src"] == "mix" else ["drums", "bass", "other"]
            for k in range(0, n, 2):
                mix.place(sA, ka, 8, g, B(m + k), stems=stems if k == 0 else ["drums"], hp=(40 + 250 * k, 400 + 500 * k), gain=0.6, lyrics=False,
                          label=f"{cA['title']} pushed up")
            pos = 0.0
            for st in steps:    # the kick chases the repeats until it is too fast to be a kick
                if st >= 0.24:
                    mix.add(kick(0.28 + 0.25 * pos / B(n), f0=150 + 10 * pos, decay=min(0.3, st * 0.35)), _at(g, B(m) + pos))
                pos += st
            fill(mix, g, p_tail, ["snare", "triplet"][int(sp["curve"] == "triplets")], n_beats=min(8, B(n)), gain=0.8)
        else:
            mix.place(sA, ka, 4, g, B(m), stems=["drums", "bass", "other"], lp=(7000, 250), env=[(0, 0.9), (4, 0)], lyrics=False,
                      label=f"{cA['title']} music vanishes")
            if sp["bed"] == "under":
                for k in range(n):
                    mix.place(sA, ka, 4, g, B(m + k), stems=["other"], lp=(700 + 250 * k, 900 + 250 * k), gain=0.45, fade_in=0.1, fade_out=0.1,
                              lyrics=False, label="muffled loop")
                    mix.add(kick(0.3, f0=110, f1=42, decay=0.4), g[B(m + k)])
        t_note, t_end, name = self.lay_melt(a.slug, sp["src"], a.exit, B(m), steps, note_b, f, sp["path"], sp["climb"],
                                            0.75 if sp["bed"] == "loud" else 0.85, wet=0.0 if dev == "crab_drop" else 0.12 if sp["src"] == "mix" else 0.3, drop=(b.slug, b.pay), scratched=dev == "crab_drop")
        mix.add(noise_riser(g[p_pay] - g[B(m)], gain=0.22 if sp["bed"] == "loud" else 0.16), g[B(m)])
        how = {"up": "climbs", "down": "dives into the bass", "hold": "holds"}[sp["path"]]
        mix.event(g[B(m)], "solo", f"SPEED UP ({sp['curve']}): {name} repeats faster and faster", end=t_note, slug=a.slug)
        mix.event(t_note, "riser", f"ONE NOTE: the repeats fuse into {cB['key']['tonic']} and it {how}", end=t_end, slug=b.slug)

        # the last bar
        t_pay = g[p_pay]
        if dev in ("crab_drop", "fake_drop"):   # B's own beat opens up under the scratch / second wind-up
            mix.place(self.songs[b.slug], self.sbeat(b.slug, b.pay), 4, g, p_pay - 4, stems=["drums", "other"],
                      hp=(700, 200) if dev == "crab_drop" else (2500, 300), env=[(0, 0.6), (4, 1.0)], lyrics=False, label=f"{cB['title']} opening up")
        if dev == "crab_drop":
            # the wind-up has just stopped: without a pulse the scratch hangs in thin air and sounds like an error
            drum_layer(mix, g, p_pay - 4, 1, "four", level=0.7, fade_bars=0, label="DJ DRUMS under the crab scratch")
            fill(mix, g, p_pay, "snare", n_beats=4, gain=0.45)
            self.scratch(a.slug, a.exit, p_pay - 4, phrase="crab_build", post=True, into=" into the drop", word=self.melt_word)
        elif dev == "fake_drop":    # everyone expects it here... B's voice instead, winds up again, and then it lands
            kind = "word" if first_hook(cB) else "mix"
            _, _, nm = self.lay_melt(b.slug, kind, b.pay + 8, p_tail + 4, [1, 0.5, 0.5, 0.25, 0.25] + [0.125] * 4, 1.0, f, "up", 5, 0.8, post=True)
            mix.event(g[p_tail + 4], "tease", f"FAKE DROP: {cB['title']}'s {nm} teases, winds up again", end=t_pay, slug=b.slug)
        rc = reverse_cymbal(g[p_pay] - g[p_pay - 2], gain=0.25)
        mix.add_post(rc, t_pay - len(rc) / SR)

        if sp["drop"] == "bass":
            f_sub = tonic_hz(cB, 32.7)
            for k, (bar, gn) in enumerate(((0, 0.8), (2, 0.6))):
                mix.add(boom(f_sub, 2.4, gn), g[p_pay + B(bar)])
            mix.event(t_pay, "drums", "FULL BASS: long 808 under the drop", end=g[min(g.n, p_pay + 12)], slug=b.slug)
        self.payoff(self.m[b.slug]["pay"], b.slug, fill_kind=None)

    def ending(self, leg):
        mix, g = self.mix, self.g
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        m = self.m[leg.slug]["exit"]
        n = min(8, len(s.a["bars"]) - leg.exit - 1)
        mix.place(s, self.sbeat(leg.slug, leg.exit), B(n), g, B(m), env=[(0, 1), (B(n // 2), 1), (B(n), 0)], lp=(16000, 700),
                  label=f"{c['title']} outro")
        ln = hook_line(c, leg.exit - 8, leg.exit)
        self.end_t = g[B(m + n)] + 1.0
        if ln is not None:
            w = s.refine_onset(dict(ln["words"][0]))
            v = s.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.45, w["end"] - w["start"] + 0.1)) * SR)]
            tail = apply_fx(v, Pedalboard([Delay(delay_seconds=60 / c["bpm"], feedback=0.45, mix=0.6), Reverb(room_size=0.6, wet_level=0.4, dry_level=0.8)]),
                            tail_s=4.0)
            t = g[B(m + n - 2)]
            mix.add(tail, t, s.gain * 0.8)
            mix.event(t, "echo-out", f"FINAL ECHO '{w['roman']}'", end=t + len(tail) / SR, slug=leg.slug)
            self.end_t = min(max(self.end_t, t + len(tail) / SR), g[B(m + n)] + 3.0)
        mix.event(g[B(m)], "filter", "OUTRO: filter closes and fades", end=g[B(m + n)])


# ----------------------------------------------------------------------------- checks + render
def cut_check(y, gaps, end_t, spins=()):
    m = y.mean(1)
    hop = int(0.01 * SR)
    n = len(m) // hop
    db = 10 * np.log10(np.mean(m[: n * hop].reshape(n, hop) ** 2, 1) + 1e-10)
    bad = []
    for i in range(5, n - 12):
        if db[i - 3] > -35 and db[i - 3] - db[i] > 30 and np.all(db[i:i + 12] < db[i - 3] - 25):
            t = i * 0.01
            if any(t0 - 0.05 <= t <= t1 + 0.05 for t0, t1 in list(gaps) + list(spins)) or t > end_t - 1.5:
                continue
            if not bad or t - bad[-1] > 0.5:
                bad.append(round(t, 2))
    return bad


def render(order, seed, name, title, force=None):
    rng = np.random.default_rng(seed)
    legs, cues = plan(order, rng)
    if force:
        for k, d in enumerate(force):
            if d and k + 1 < len(legs):
                legs[k].device = d
                set_enter(legs[k + 1], d, cues[legs[k + 1].slug])
    st = Set(legs, cues, rng, title)
    mix = st.run()
    out = DATA / "remix"
    mix.master(out / f"{name}.wav", st.end_t)
    import soundfile as sf
    y, _ = sf.read(out / f"{name}.wav", dtype="float32")
    spins = [(e["t"], e["end"]) for e in mix.events if e["type"] == "rewind"]
    cuts = cut_check(y, mix.gaps, st.end_t, spins)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(out / f"{name}.wav"), "-b:a", "256k", str(out / f"{name}.mp3")], check=True)
    (out / f"{name}.wav").unlink()
    doc = {"title": title, "seed": seed, "durationSec": round(st.end_t, 3), "tracks": order,
           "plan": [{"slug": l.slug, "enterBar": l.enter, "payBar": l.pay, "land": l.land, "exitBar": l.exit, "device": l.device,
                     "body": l.body, "moves": {str(k): v for k, v in l.moves.items()}, "egg": l.egg,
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
    ap.add_argument("--force", default="", help="comma list of devices per transition (blank = auto)")
    a = ap.parse_args()
    doc = render(a.songs.split(","), a.seed, a.name, a.title or f"LICDJ {a.name}", force=a.force.split(",") if a.force else None)
    for p in doc["plan"]:
        print(f"  {p['slug']:20s} land {p['land']:6s}@{p['payBar']:3d} exit {p['exitBar']:3d} lead {p['leadSec']:5.1f}s -> {p['device']:13s}"
              f" moves {p['moves']} egg {p['egg']['kind'] if p['egg'] else '-'}")
    print(f"{a.name}: {doc['durationSec']:.0f}s, {len(doc['events'])} events, cut-check flags: {doc['cutCheck']}")
