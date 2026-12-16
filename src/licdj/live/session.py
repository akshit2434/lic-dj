"""The live set: what has been mixed, what is queued, and when to mix more.

The set is rendered one block at a time (see render.py). While a block plays you choose what comes next. When less than LOCK_S seconds of
audio are left, the next choice is locked in (or the DJ picks a song) and rendered, and the browser plays it right after the current block.

"Transition now" doesn't wait for the planned exit: it finds the first musical bar far enough ahead to finish rendering, ends the playing
block there (its playDur shrinks) and mixes a full transition from exactly that bar. Anything mixed beyond it is thrown away and your own
picks go back into the queue.

The browser owns the clock and reports where it is (block uid + time), so seeking back and forth just works.
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import threading
import time
import traceback
from pathlib import Path

import numpy as np

from .. import library
from ..dj.catalog import DEVICE_INFO, DEVICES, allowed_devices, compat
from ..dj.flow import Flow, heat
from ..ingest import cuesheet
from .render import Job, render_block

LOCK_S = 40.0          # mix the next block when this much audio is left
KEEP_BLOCKS = 40       # how many played blocks stay on disk for scrubbing back
BUSY = {"move", "gap", "stutter", "egg", "fill"}   # never cut a song in the middle of one of these
BLOCK_FIELDS = ("uid", "url", "dur", "playDur", "song", "title", "from", "device", "land", "landsAt", "egg", "auto", "renderSec", "phase", "plan")
TEMP_PREFIX = "licdj-"


def _own_folder() -> Path:
    """Every player keeps its audio in a folder of its own, so no player can ever touch what another one is playing.
    Leftovers of players that were killed are removed once nobody has touched them for a day."""
    for p in Path(tempfile.gettempdir()).glob(TEMP_PREFIX + "*"):
        try:
            if time.time() - p.stat().st_mtime > 86400:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
    folder = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    return folder


class Session:
    def __init__(self, seed: int = 7):
        self.seed = seed
        self.lock = threading.Lock()
        self.root = _own_folder()
        atexit.register(self.close)
        self.closed = False
        self.lib, self.cues = [], {}
        self.refresh_library()
        self._reset()
        threading.Thread(target=self._worker, daemon=True, name="mixer").start()
        threading.Thread(target=self._housekeeping, daemon=True, name="housekeeping").start()

    def close(self):
        """Stop for good and delete the audio."""
        self.closed = True
        shutil.rmtree(self.root, ignore_errors=True)

    def _reset(self):
        self.id = f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000:06d}"
        self.dir = self.root / self.id
        self.blocks, self.queue = [], []
        self.carry = {}             # block uid -> Carry
        self.uid = 0
        self.started = False
        self.rendering = None
        self.rep = None             # last position the browser reported: {uid, t, at, playing}
        self.force = False
        self.asap = None            # pending "transition now": {slug, device}
        self.error = None
        self.first = None

    # ------------------------------------------------------------------ library
    def refresh_library(self):
        """Pick up songs added while the player is open. Songs already known stay, so a running set never loses one."""
        cuesheet.renew_old()
        lib = library.songs()
        new = {s["slug"]: library.cue(s["slug"]) for s in lib if s["slug"] not in self.cues}
        with self.lock:
            self.cues.update(new)
            known = {s["slug"] for s in lib}
            self.lib = sorted(lib + [s for s in self.lib if s["slug"] not in known], key=lambda s: s["title"].lower())

    def _housekeeping(self):
        seen, beat = library.fingerprint(), time.time()
        while not self.closed:
            time.sleep(3)
            try:
                now = library.fingerprint()
                if now != seen:
                    self.refresh_library()
                    seen = now
                if time.time() - beat > 600:        # still alive: keep the folder from looking abandoned
                    os.utime(self.root)
                    beat = time.time()
            except Exception:       # a half-copied song folder: look again in a moment
                traceback.print_exc()

    # ------------------------------------------------------------------ commands
    def start(self, slug=None, seed=None):
        with self.lock:
            if len(self.cues) < 2:
                raise ValueError("The DJ needs at least two songs in the music folder.")
            if seed is not None:
                self.seed = int(seed)
            old = self.dir
            self._reset()
            shutil.rmtree(old, ignore_errors=True)
            self.dir.mkdir(parents=True)
            self.first = slug if slug in self.cues else self._opener(np.random.default_rng([self.seed, 999]))
            self.started = True

    def add(self, slug, device=None, front=False):
        with self.lock:
            if slug in self.cues:
                self.queue.insert(0 if front else len(self.queue), {"slug": slug, "device": device or None})

    def remove(self, index):
        with self.lock:
            if 0 <= index < len(self.queue):
                self.queue.pop(index)

    def move(self, index, to):
        with self.lock:
            if 0 <= index < len(self.queue) and 0 <= to < len(self.queue):
                self.queue.insert(to, self.queue.pop(index))

    def set_device(self, index, device=None):
        with self.lock:
            if 0 <= index < len(self.queue):
                self.queue[index]["device"] = device or None

    def clear(self):
        with self.lock:
            self.queue = []

    def lock_in(self):
        """Mix the next song now, but leave the planned transition point where it is."""
        with self.lock:
            self.force = True

    def transition_now(self, slug=None, device=None):
        with self.lock:
            if self.blocks and (slug is None or slug in self.cues):
                self.asap = {"slug": slug, "device": device or None}

    def set_cut(self, uid, play_dur):
        """The browser got a cut too late and moved it to a later bar."""
        with self.lock:
            for b in self.blocks:
                if b["uid"] == uid:
                    b["playDur"] = round(min(b["dur"], max(0.5, float(play_dur))), 4)

    def report(self, uid, t, playing):
        with self.lock:
            if any(b["uid"] == uid for b in self.blocks):
                self.rep = {"uid": uid, "t": t, "at": time.time(), "playing": playing}

    # ------------------------------------------------------------------ what the browser sees
    def state(self):
        with self.lock:
            here = self.blocks[-1]["song"] if self.blocks else None
            lib = []
            for s in self.lib:
                d = dict(s)
                if here:
                    ca, cb = self.cues[here], self.cues[s["slug"]]
                    d["compat"] = compat(ca, cb) if s["slug"] != here else "playing"
                    d["allowed"] = allowed_devices(ca, cb)
                lib.append(d)
            return {"started": self.started, "session": self.id, "seed": self.seed, "rendering": self.rendering, "error": self.error,
                    "asap": bool(self.asap), "lockS": LOCK_S, "from": here, "queue": list(self.queue), "rep": self.rep,
                    "blocks": [{k: b[k] for k in BLOCK_FIELDS} for b in self.blocks], "library": lib,
                    "devices": [{"id": d, "info": DEVICE_INFO[d]} for d in DEVICES]}

    def block(self, uid):
        with self.lock:
            return next((b for b in self.blocks if b["uid"] == uid), None)

    # ------------------------------------------------------------------ choosing what to mix (all called with the lock held)
    def _where(self):
        """(index of the playing block, time inside it, seconds of audio left in the whole set)."""
        if not self.rep:
            return None
        k = next((i for i, b in enumerate(self.blocks) if b["uid"] == self.rep["uid"]), None)
        if k is None:
            return None
        t = self.rep["t"] + (min(3.0, time.time() - self.rep["at"]) if self.rep["playing"] else 0.0)
        return k, t, sum(b["playDur"] for b in self.blocks[k:]) - t

    def _find_cut(self, k, t):
        """First bar of block k where a transition can start and still be rendered in time: (time, source bar)."""
        b = self.blocks[k]
        recent = [x["renderSec"] for x in self.blocks[-4:]]
        earliest = t + max(2.5, 1.35 * max(recent)) + 1.5
        opts = []
        for i, (tb, sb) in enumerate(b["bars"]):
            if tb < earliest or tb > b["playDur"] - 1.0:
                continue
            if b["from"] and i < 4:      # let a fresh drop breathe for 4 bars
                continue
            if any(e["type"] in BUSY and e["t"] + 0.05 < tb < e.get("end", e["t"]) - 0.05 for e in b["events"]):
                continue
            opts.append((i, tb, sb))
        if not opts:
            return None
        # a 2-bar boundary sounds more natural; take it if it costs at most one more bar
        pick = next((o for o in opts[:2] if o[0] % 2 == 0), opts[0])
        return pick[1], pick[2]

    def _next(self):
        """What to mix now: (queue item, index of the block it follows, cut, songs to put back in the queue), or None."""
        if not self.blocks:
            return {"slug": self.first, "device": None}, -1, None, []
        w = self._where()
        if w is None:
            return None
        k, t, remaining = w
        if self.asap:
            got = self._next_asap(k, t)
            if got or not self.force:
                return got
        if not (self.force or remaining < LOCK_S):
            return None
        self.force = False
        item = self.queue.pop(0) if self.queue else {"slug": None, "device": None}
        return item, len(self.blocks) - 1, None, []

    def _next_asap(self, k, t):
        req, self.asap = self.asap, None
        if req["slug"] == self.blocks[k]["song"]:
            req["slug"] = None
        cut, later = self._find_cut(k, t), self.blocks[k + 1:]
        if cut is None:
            # too close to the planned transition: let that one happen, and make sure the requested song is next after it
            if req["slug"] and not (later and later[0]["song"] == req["slug"]):
                self.queue.insert(0, dict(req))
            if not later:
                if not req["slug"] and req["device"] and self.queue:
                    self.queue[0]["device"] = req["device"]
                self.force = True
            return None
        if req["slug"]:
            hit = next((i for i, q in enumerate(self.queue) if q["slug"] == req["slug"]), None)
            old = self.queue.pop(hit) if hit is not None else {}
            item = {"slug": req["slug"], "device": req["device"] or old.get("device")}
        elif later and not (later[0]["auto"] and self.queue):
            item = {"slug": later[0]["song"], "device": req["device"] or later[0]["asked"], "auto": later[0]["auto"]}
            later = later[1:]
        elif self.queue:
            item = self.queue.pop(0)
            item["device"] = req["device"] or item["device"]
        else:
            item = {"slug": None, "device": req["device"]}
        back = [{"slug": b["song"], "device": b["asked"]} for b in later if not b["auto"] and b["song"] != item["slug"]]
        return item, k, cut, back

    def _flow(self, k):
        """The shape of the set up to and including block k."""
        return Flow(self.cues, [(b["song"], b["device"]) for b in self.blocks[: k + 1]])

    def _opener(self, rng):
        """Start in the middle of the energy range: somewhere to go from there."""
        c = [s for s in self.cues if 0.72 <= heat(self.cues[s]) <= 0.9] or list(self.cues)
        return c[int(rng.integers(len(c)))]

    def _dj_pick(self, k):
        """The DJ chooses: the song block k was already cut for, or whatever fits the set best."""
        cur = self.blocks[k]["song"]
        plan = self.carry[self.blocks[k]["uid"]].plan
        if plan["auto"] and plan["slug"] != cur:
            return plan["slug"]
        return self._flow(k).pick(np.random.default_rng([self.seed, k + 1, 7]))

    def _next_job(self):
        got = self._next()
        if got is None:
            return None
        item, k, cut, back = got
        if k >= 0 and (not item["slug"] or item["slug"] == self.blocks[k]["song"]):     # nothing chosen, or what is already on
            item = {**item, "slug": self._dj_pick(k), "auto": True}
        past, ahead = self.blocks[: k + 1], back + self.queue
        self.uid += 1
        job = Job(uid=self.uid, index=k + 1, slug=item["slug"], asked=item.get("device"), auto=bool(item.get("auto")), cut=cut,
                  prev=self.carry[past[-1]["uid"]] if past else None, hint=ahead[0] if ahead else None, flow=self._flow(k),
                  used=[b["device"] for b in past if b["device"]][-3:], played=[(b["song"], b["payBar"]) for b in past])
        self.rendering = {"slug": job.slug, "title": self.cues[job.slug]["title"], "auto": job.auto, "cut": cut[0] if cut else None}
        return job, back

    # ------------------------------------------------------------------ mixing
    def _worker(self):
        while not self.closed:
            time.sleep(0.1)
            with self.lock:
                session, got = self.id, None
                if self.started and not self.rendering:
                    try:
                        got = self._next_job()
                    except Exception as e:
                        self._failed(e)
                folder, cues, seed = self.dir, dict(self.cues), self.seed
            if not got:
                continue
            job, back = got
            t0 = time.time()
            try:
                block, carry = render_block(job, cues, seed, folder)
            except Exception as e:      # keep the party going: show it, the next pass tries another song
                if self.closed:
                    return
                with self.lock:
                    if self.id == session:
                        self._failed(e)
                time.sleep(1)
                continue
            block["renderSec"] = round(time.time() - t0, 1)
            with self.lock:
                if self.id == session:      # otherwise: restarted while mixing
                    self._append(job, block, carry, back)

    def _failed(self, e):
        traceback.print_exc()
        self.error = f"{type(e).__name__}: {e}"
        self.rendering = None

    def _append(self, job, block, carry, back):
        k = job.index - 1
        if job.cut:
            self.blocks[k]["playDur"] = round(job.cut[0], 4)
            for b in self.blocks[k + 1:]:
                self.carry.pop(b["uid"], None)
            self.blocks = self.blocks[: k + 1]
            self.queue = back + self.queue
        block["url"] = f"/audio/{self.id}/{block.pop('file')}"
        self.blocks.append(block)
        self.carry[block["uid"]] = carry
        if k >= 0:
            self.carry[self.blocks[k]["uid"]].spill = None
        self.rendering, self.error = None, None
        for b in self.blocks[:-KEEP_BLOCKS]:
            if b["url"]:
                (self.dir / b["url"].rsplit("/", 1)[1]).unlink(missing_ok=True)
                b["url"] = None
