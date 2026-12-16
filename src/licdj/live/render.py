"""Mixes one block of the live set to a WAV file.

A block is the transition into the next song plus that song's own part, up to where the following transition will leave it.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from ..audio.dsp import live_master
from ..dj.catalog import allowed_devices
from ..dj.flow import Flow
from ..dj.plan import Leg, assign_egg, assign_moves, fit_exit, make_leg, plan_transition
from ..dj.render import SetRenderer
from ..paths import SR
from ..song import Song

SPILL_S = 12.0      # tails (echoes, crashes) that ring past a block's end are mixed into the next one
EDGE = int(0.004 * SR)      # tiny fades so that blocks join without a click


@dataclass
class Carry:
    """What the next block needs to know about this one."""
    leg: Leg
    spill: np.ndarray | None
    plan: dict          # the next song as planned here: {slug, device, leg, auto}


@dataclass
class Job:
    uid: int
    index: int                      # position in the set, 0 = the opener
    slug: str
    asked: str | None               # transition the listener asked for
    auto: bool                      # the DJ picked the song
    cut: tuple | None               # (seconds into the playing block, source bar): leave from here, not from the planned exit
    prev: Carry | None
    hint: dict | None               # first song in the queue after this one
    flow: Flow
    used: list                      # devices of the last transitions
    played: list                    # (slug, landing bar) of everything so far


def _wish(device, ca, cb):
    """The device somebody asked for, if these two songs can do it."""
    return device if device in allowed_devices(ca, cb) else None


def _into(job: Job, cues: dict, rng) -> tuple[Leg | None, Leg, str | None]:
    """(tail of the playing song, the new song's leg, the device between them)."""
    cB, sB = cues[job.slug], Song(job.slug)
    if job.prev is None:
        return None, make_leg(job.slug, cB, sB, rng, first=True), None
    last, plan = job.prev.leg, job.prev.plan
    out = job.cut[1] if job.cut else last.exit
    a = Leg(last.slug, enter=out, pay=out, land=last.land, body=[], exit=out)
    ca = cues[a.slug]
    asked = _wish(job.asked, ca, cB)
    if plan and not job.cut and plan["slug"] == job.slug and asked in (None, plan["device"]):
        leg, a.device = copy.deepcopy(plan["leg"]), plan["device"]      # A's exit was chosen exactly for this
    else:
        leg, a.device = plan_transition(a, ca, Song(a.slug), job.slug, cB, sB, rng, job.used, job.flow.want(job.slug), device=asked,
                                        played={bar for s, bar in job.played if s == job.slug})
    return a, leg, a.device


def _look_ahead(job: Job, cues: dict, seed: int, leg: Leg, device, rng) -> dict:
    """What comes next decides how long this song plays and where it is left: plan the next transition already and fit the exit to it."""
    slug, flow = job.slug, job.flow
    flow.push(slug, device)
    stay = flow.seconds(rng)
    hint = job.hint if job.hint and job.hint["slug"] != slug else None
    nrng = np.random.default_rng([seed, job.index + 1, 3])
    nxt = hint["slug"] if hint else flow.pick(nrng)
    cB, sB, cN, sN = cues[slug], Song(slug), cues[nxt], Song(nxt)
    asked = _wish(hint.get("device"), cB, cN) if hint else None
    used = (job.used + ([device] if device else []))[-3:]
    played = {bar for s, bar in job.played if s == nxt}
    for _ in range(2):      # the device depends on where this song is left, and the other way round: one correction is enough
        leg_n, dev_n = plan_transition(leg, cB, sB, nxt, cN, sN, nrng, used, flow.want(nxt), device=asked, played=played)
        fit_exit(leg, cB, sB, dev_n, stay)
        asked = asked or dev_n
    return {"slug": nxt, "device": dev_n, "leg": leg_n, "auto": hint is None}


def _bar_map(st: SetRenderer, leg: Leg, opener: bool) -> list:
    """[time in the block, source bar] of every bar of the new song: the places "transition now" may leave from."""
    mb = st.m[leg.slug]["pay"]
    bars = [[round(st.g[4 * i], 4), leg.enter + i] for i in range(mb)] if opener else []
    for src, n, _ in leg.body:
        bars += [[round(st.g[4 * (mb + i)], 4), src + i] for i in range(n)]
        mb += n
    return bars


def render_block(job: Job, cues: dict, seed: int, folder: Path) -> tuple[dict, Carry]:
    """Plan and mix the block, write its audio to `folder`. Returns (what the browser needs, what the next block needs)."""
    rng = np.random.default_rng([seed, job.index] + ([1000 + job.cut[1]] if job.cut else []))
    a, leg, device = _into(job, cues, rng)
    plan = _look_ahead(job, cues, seed, leg, device, rng)
    assign_moves(leg, cues[job.slug], Song(job.slug), rng)
    legs = [a, leg] if a else [leg]
    leg.egg = None
    if not plan["auto"] or rng.random() < 0.5:
        leg.device = plan["device"]
        assign_egg(leg, cues[job.slug], cues[plan["slug"]], rng)
    if leg.egg:
        legs.append(plan["leg"])
    leg.device = "hold"

    st = SetRenderer(legs, {l.slug: cues[l.slug] for l in legs}, rng)
    mix = st.run(continuing=a is not None)
    buf, end = mix.bed(), int(st.end_t * SR)
    if a:
        buf[:EDGE] *= np.linspace(0, 1, EDGE)[:, None]
    buf[end - EDGE:end] *= np.linspace(1, 0, EDGE)[:, None]
    buf[end:end + EDGE] *= np.linspace(0, 1, EDGE)[:, None]
    own = buf[:end].copy()
    if job.prev and job.prev.spill is not None and not job.cut:
        n = min(len(job.prev.spill), len(own))
        own[:n] += job.prev.spill[:n]
    y = live_master(own)
    name = f"block-{job.uid:04d}.wav"
    sf.write(folder / name, y, SR, subtype="PCM_16")

    dur = round(len(y) / SR, 4)
    events = sorted((e for e in mix.events if e["t"] < st.end_t), key=lambda e: e["t"])
    block = {
        "uid": job.uid, "file": name, "dur": dur, "playDur": dur, "song": job.slug, "title": cues[job.slug]["title"],
        "from": a.slug if a else None, "device": device, "asked": job.asked, "auto": job.auto, "land": leg.land, "payBar": leg.pay,
        "landsAt": round(next((e["t"] for e in mix.events if e["type"] == "drop" and e.get("slug") == job.slug and e["label"].startswith("LAND")), 0.0), 3),
        "egg": {"kind": leg.egg["kind"], "teases": plan["slug"]} if leg.egg else None,
        "phase": job.flow.phase, "plan": {"slug": plan["slug"], "device": plan["device"]},
        "bars": _bar_map(st, leg, opener=a is None),
        "events": [{k: v for k, v in e.items() if k in ("t", "end", "type", "label", "slug")} for e in events],
        "lyrics": [l for l in mix.lyrics if l["t"] < st.end_t],
    }
    return block, Carry(leg, buf[end:end + int(SPILL_S * SR)].copy(), plan)
