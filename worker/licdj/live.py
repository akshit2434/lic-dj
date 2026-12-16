"""LICDJ live: an endless set you steer from the browser.

The set is rendered one *block* at a time. A block = the transition out of the song that is playing + the next
song's section, ending at that song's exit point (where the following transition will begin). While a block plays,
you choose what comes next (song, and optionally the transition). About LOCK_S seconds before the audio runs out,
the server locks in the next choice (or picks a song itself) and renders the next block, which the browser schedules
sample-accurately right after the current one.

"Transition now" does not wait for the planned exit: the engine finds the first musical bar far enough ahead to finish
rendering, cuts the playing block there (its playDur shrinks) and renders a full transition from exactly that bar.
Anything already rendered after the playing block is thrown away and your picks go back to the queue.

The browser owns the clock and reports where it is (block uid + time), so seeking back and forth just works.

Tails that ring past a block's end (echoes, crashes, DJ drums) are carried into the next block ("spill"), and the
bus is a fixed-gain soft clipper so loudness doesn't jump between blocks.

Usage: uv run python -m licdj.live [--port 8766] [--seed 7] [--open]   then open http://localhost:8766
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import soundfile as sf

from .common import DATA, SR
from .dj import DEVICES, OVERLAP, Leg, Set, assign_egg, assign_moves, first_hook, fit_exit, make_leg, plan_transition
from .engine import Song, live_master
from .flow import IMPACT, Flow, heat
from .planner import cue, key_score, tempo_ratio

LOCK_S = 40.0          # render the next block when this much audio is left
SPILL_S = 12.0
KEEP_BLOCKS = 40       # how many played blocks stay on disk for scrubbing back
BUSY = {"move", "gap", "stutter", "egg", "fill"}   # never cut a song in the middle of one of these
WEB = Path(__file__).parent / "web"
DEVICE_INFO = {
    "loop_vocal": "Loop + vocal: the music loops, the next singer comes in, beat drops",
    "loop_tease": "Loop + tease: the line loops, the next riff teases underneath",
    "vocal_first": "Vocals first: the next voice rides this groove, then its beat drops",
    "beat_bridge": "Beat bridge: both strip to drums, kits swap, music rebuilds",
    "long_tease": "Long tease: the next song's hook keeps answering, beat takes over, octave climb, drop",
    "scratch_vocal": "Scratch + vocal: scratch, a cappella line, drop",
    "rewind": "Rewind: vinyl spin-back, next build plays, drop",
    "echo_cut": "Echo cut: last word echoes out, next build plays, drop",
    "medley": "Medley: the next singer takes over this beat for a verse or two, then the bands swap",
    "dissolve": "Dissolve: melts into reverb, the next song steps out softly (any tempo)",
    "word_loop": "Word loop: one word just heard, whole, halved, chopped, said once alone, drop",
    "dj_solo": "DJ solo: tone down, one word repeating, silence, riser, beats only, drop",
    "word_spiral": "INSANE word spiral: a word repeats faster and faster into one climbing note, drop",
    "beat_melt": "INSANE beat melt: the whole beat speeds up LOUD into one note, sudden drop",
    "dive_bomb": "INSANE dive bomb: speeds up into a note that falls into the bass, full-bass drop",
    "crab_drop": "INSANE crab drop: speeds up into a note, crab scratch over the riser, drop",
    "fake_drop": "INSANE fake drop: the drop doesn't come, the next voice winds up again, then it lands",
}


def library():
    out = []
    for p in sorted((DATA / "cues").glob("*.json")):
        c = json.loads(p.read_text(encoding="utf-8"))
        if c.get("problem"):        # add.py found it unusable
            continue
        a = json.loads((DATA / "analysis" / f"{p.stem}.json").read_text(encoding="utf-8"))
        out.append({"slug": p.stem, "title": c["title"], "artist": a.get("meta", {}).get("artist", ""), "bpm": round(c["bpm"], 1),
                    "camelot": c["key"]["camelot"], "arousal": c["mood"].get("arousal"), "labels": (c["mood"].get("labels") or [])[:4]})
    return out


def allowed_devices(ca, cb):
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    out = []
    for d in DEVICES:
        if d in OVERLAP and r > 0.13:
            continue
        if d == "medley" and r > 0.13:
            continue
        if d in ("dj_solo", "word_loop") and not first_hook(ca):
            continue
        out.append(d)
    return out


def compat(ca, cb):
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    k = key_score(ca["key"]["camelot"], cb["key"]["camelot"])
    if r <= 0.07 and k >= 0.85:
        return "smooth"
    if r <= 0.13:
        return "ok"
    return "jump"


class Live:
    def __init__(self, seed: int):
        self.seed = seed
        self.lock = threading.Lock()
        self.lib = library()
        self.cues = {s["slug"]: cue(s["slug"]) for s in self.lib}
        shutil.rmtree(DATA / "live", ignore_errors=True)   # rendered blocks of earlier runs
        self.reset()
        threading.Thread(target=self._worker, daemon=True).start()

    def reset(self):
        self.session = f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000:06d}"
        self.dir = DATA / "live" / self.session
        self.blocks, self.queue = [], []
        self.priv = {}              # block uid -> {leg, spill, pre}: what the next render needs
        self.uid = 0
        self.started = False
        self.rendering = None
        self.rep = None             # last position the browser reported: {uid, t, at, playing}
        self.force = False
        self.asap = None            # pending "transition now": {slug, device}
        self.error = None
        self.first = None

    # ------------------------------------------------------------------ API
    def start(self, slug, seed=None):
        with self.lock:
            if seed is not None:
                self.seed = int(seed)
            self.reset()
            self.dir.mkdir(parents=True, exist_ok=True)
            self.first = slug if slug in self.cues else self._opener(np.random.default_rng([self.seed, 999]))
            self.started = True

    def queue_op(self, body):
        with self.lock:
            act = body.get("action")
            if act in ("add", "asap") and body.get("slug") and body["slug"] not in self.cues:
                return
            if act == "add":
                item = {"slug": body["slug"], "device": body.get("device") or None}
                if body.get("front"):
                    self.queue.insert(0, item)
                else:
                    self.queue.append(item)
            elif act == "remove":
                i = int(body["index"])
                if 0 <= i < len(self.queue):
                    self.queue.pop(i)
            elif act == "device":
                i = int(body["index"])
                if 0 <= i < len(self.queue):
                    self.queue[i]["device"] = body.get("device") or None
            elif act == "move":
                i, j = int(body["index"]), int(body["to"])
                if 0 <= i < len(self.queue) and 0 <= j < len(self.queue):
                    self.queue.insert(j, self.queue.pop(i))
            elif act == "clear":
                self.queue = []
            elif act == "now":
                self.force = True
            elif act == "asap" and self.blocks:
                self.asap = {"slug": body.get("slug"), "device": body.get("device") or None}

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

    def _where(self):
        """(index of the playing block, time inside it, seconds of audio left in the whole set)."""
        if not self.rep:
            return None
        k = next((i for i, b in enumerate(self.blocks) if b["uid"] == self.rep["uid"]), None)
        if k is None:
            return None
        t = self.rep["t"] + (min(3.0, time.time() - self.rep["at"]) if self.rep["playing"] else 0.0)
        return k, t, sum(b["playDur"] for b in self.blocks[k:]) - t

    def state(self):
        with self.lock:
            from_slug = self.blocks[-1]["song"] if self.blocks else None
            lib = []
            for s in self.lib:
                d = dict(s)
                if from_slug:
                    ca, cb = self.cues[from_slug], self.cues[s["slug"]]
                    d["compat"] = compat(ca, cb) if s["slug"] != from_slug else "playing"
                    d["allowed"] = allowed_devices(ca, cb)
                lib.append(d)
            light = ("uid", "url", "dur", "playDur", "song", "title", "from", "device", "land", "landsAt", "egg", "auto", "renderSec", "phase", "plan")
            return {"started": self.started, "session": self.session, "seed": self.seed, "rendering": self.rendering, "error": self.error,
                    "asap": bool(self.asap), "lockS": LOCK_S, "from": from_slug, "queue": list(self.queue), "rep": self.rep,
                    "blocks": [{k: b[k] for k in light} for b in self.blocks], "library": lib,
                    "devices": [{"id": d, "info": DEVICE_INFO[d]} for d in DEVICES]}

    def block(self, uid):
        with self.lock:
            return next((b for b in self.blocks if b["uid"] == uid), None)

    # ------------------------------------------------------------------ choosing what to render
    def _find_cut(self, k, t):
        """First bar of block k where a transition can start and still be rendered in time: (time, source bar)."""
        b = self.blocks[k]
        recent = [x["renderSec"] for x in self.blocks[-4:]]
        earliest = t + max(2.5, 1.35 * max(recent)) + 1.5
        bars = b["bars"]
        opts = []
        for i, (tb, sb) in enumerate(bars):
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

    def _next_job(self):
        """Called with the lock held. Returns a job dict, or None if there's nothing to render yet."""
        if not self.blocks:
            return {"item": {"slug": self.first, "device": None}, "k": -1, "cut": None, "requeue": []}
        w = self._where()
        if w is None:
            return None
        k, t, remaining = w
        if self.asap:
            req, self.asap = self.asap, None
            playing = self.blocks[k]["song"]
            if req["slug"] == playing:
                req["slug"] = None
            cut = self._find_cut(k, t)
            later = self.blocks[k + 1:]
            if cut is None:
                # too close to the planned transition: let that one happen; make sure the requested song is next after it
                if req["slug"] and not (later and later[0]["song"] == req["slug"]):
                    self.queue.insert(0, {"slug": req["slug"], "device": req["device"]})
                if later:
                    return None
                if not req["slug"] and req["device"] and self.queue:
                    self.queue[0]["device"] = req["device"]
                self.force = True
            else:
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
                return self._fill({"item": item, "k": k, "cut": cut,
                                   "requeue": [{"slug": b["song"], "device": b["asked"]} for b in later if not b["auto"] and b["song"] != item["slug"]]})
        if not (self.force or remaining < LOCK_S):
            return None
        self.force = False
        k = len(self.blocks) - 1
        item = self.queue.pop(0) if self.queue else {"slug": None, "device": None}
        return self._fill({"item": item, "k": k, "cut": None, "requeue": []})

    def _fill(self, job):
        """Let the DJ pick when nothing (or the song that's already on) was chosen."""
        item, k = job["item"], job["k"]
        cur = self.blocks[k]["song"]
        if not item["slug"] or item["slug"] == cur:
            rng = np.random.default_rng([self.seed, k + 1, 7])
            plan = self.priv[self.blocks[k]["uid"]].get("plan")     # chosen while this block was mixed: its exit was cut for it
            slug = plan["slug"] if plan and plan["auto"] and plan["slug"] != cur else self._flow(k).pick(rng)
            job["item"] = {**item, "slug": slug, "auto": True}
        return job

    # ------------------------------------------------------------------ rendering
    def _worker(self):
        while True:
            time.sleep(0.1)
            job = None
            try:
                with self.lock:
                    if not self.started or self.rendering:
                        continue
                    job = self._next_job()
                    if not job:
                        continue
                    item, session = job["item"], self.session
                    ahead = job["requeue"] + self.queue
                    job["hint"] = ahead[0] if ahead else None
                    job["flow"] = self._flow(job["k"])
                    job["pays"] = [(b["song"], b["payBar"]) for b in self.blocks[: job["k"] + 1]]
                    self.rendering = {"slug": item["slug"], "title": self.cues[item["slug"]]["title"], "auto": bool(item.get("auto")),
                                      "cut": job["cut"][0] if job["cut"] else None}
                    self.uid += 1
                    job["uid"] = self.uid
                    job["a"] = None
                    if job["k"] >= 0:
                        a_uid = self.blocks[job["k"]]["uid"]
                        job["a"] = self.priv[a_uid]
                        job["used"] = [b["device"] for b in self.blocks[: job["k"] + 1] if b["device"]][-3:]
                    job["dir"], job["session"] = self.dir, session
                t0 = time.time()
                blk, priv = self._render(job)
                blk["renderSec"] = round(time.time() - t0, 1)
                with self.lock:
                    if self.session != session:     # restarted while mixing
                        continue
                    k = job["k"]
                    if job["cut"]:
                        self.blocks[k]["playDur"] = round(job["cut"][0], 4)
                        for b in self.blocks[k + 1:]:
                            self.priv.pop(b["uid"], None)
                        self.blocks = self.blocks[: k + 1]
                        self.queue = job["requeue"] + self.queue
                    self.blocks.append(blk)
                    self.priv[blk["uid"]] = priv
                    if k >= 0:
                        self.priv[self.blocks[k]["uid"]]["spill"] = None
                    self.rendering, self.error = None, None
                    for b in self.blocks[:-KEEP_BLOCKS]:
                        if b["url"]:
                            (self.dir / b["url"].rsplit("/", 1)[1]).unlink(missing_ok=True)
                            b["url"] = None
            except Exception as e:  # keep the party going: report it, the next pass picks another song
                traceback.print_exc()
                with self.lock:
                    self.error = f"{type(e).__name__}: {e}"
                    self.rendering = None
                time.sleep(1)

    def _flow(self, k):
        """The shape of the set up to and including block k."""
        return Flow(self.cues, [(b["song"], b["device"]) for b in self.blocks[: k + 1]])

    def _opener(self, rng):
        """Start in the middle of the energy range: somewhere to go from there."""
        c = [s for s in self.cues if 0.72 <= heat(self.cues[s]) <= 0.9] or list(self.cues)
        return c[int(rng.integers(len(c)))]

    def _render(self, job):
        item, cut, flow = job["item"], job["cut"], job["flow"]
        idx = job["k"] + 1
        rng = np.random.default_rng([self.seed, idx] + ([1000 + cut[1]] if cut else []))
        b_slug = item["slug"]
        cB, sB = self.cues[b_slug], Song(b_slug)
        pays = lambda slug: {p for s, p in job["pays"] if s == slug}
        a, spill, device, legs, want = None, None, None, [], None
        if job["a"] is None:
            leg_b = make_leg(b_slug, cB, sB, rng, first=True)
        else:
            a = copy.deepcopy(job["a"]["leg"])
            ca, plan = self.cues[a.slug], job["a"]["plan"]
            spill = None if cut else job["a"]["spill"]
            if cut:
                a.exit = cut[1]
            a = Leg(a.slug, enter=a.exit, pay=a.exit, land=a.land, body=[], exit=a.exit)
            asked = item.get("device")
            if asked not in allowed_devices(ca, cB):
                asked = None
            want = flow.want(b_slug)
            if plan and not cut and plan["slug"] == b_slug and asked in (None, plan["device"]):
                leg_b, device = copy.deepcopy(plan["leg"]), plan["device"]     # A was cut exactly for this
            else:
                leg_b, device = plan_transition(a, ca, Song(a.slug), b_slug, cB, sB, rng, job["used"], want, device=asked, played=pays(b_slug))
            a.device = device
            legs.append(a)
        legs.append(leg_b)
        # look one song ahead: what comes next decides how long this one plays and where it is left
        flow.push(b_slug, device)
        stay = flow.seconds(rng)
        hint = job["hint"] if job["hint"] and job["hint"]["slug"] != b_slug else None
        nrng = np.random.default_rng([self.seed, idx + 1, 3])
        nxt = hint["slug"] if hint else flow.pick(nrng)
        cN, sN = self.cues[nxt], Song(nxt)
        asked = hint.get("device") if hint else None
        if asked not in allowed_devices(cB, cN):
            asked = None
        used = (job.get("used") or []) + ([device] if device else [])
        for _ in range(2):      # the device depends on where B is left, and the other way round: one correction is enough
            leg_n, dev_n = plan_transition(leg_b, cB, sB, nxt, cN, sN, nrng, used[-3:], flow.want(nxt), device=asked, played=pays(nxt))
            fit_exit(leg_b, cB, sB, dev_n, stay)
            asked = asked or dev_n
        next_plan = {"slug": nxt, "device": dev_n, "leg": leg_n, "auto": hint is None}
        assign_moves(leg_b, cB, sB, rng)
        leg_b.egg = None
        if hint or rng.random() < 0.5:
            leg_b.device = dev_n
            assign_egg(leg_b, cB, cN, rng)
        if leg_b.egg:
            legs.append(leg_n)
        leg_b.device = "hold"
        cues = {l.slug: self.cues[l.slug] for l in legs}
        st = Set(legs, cues, rng, "live")
        mix = st.run(continuing=a is not None)
        buf = mix.bed()
        end = int(st.end_t * SR)
        r = int(0.004 * SR)
        if a is not None:
            buf[:r] *= np.linspace(0, 1, r)[:, None]
        buf[end - r:end] *= np.linspace(1, 0, r)[:, None]
        buf[end:end + r] *= np.linspace(0, 1, r)[:, None]
        own = buf[:end].copy()
        if spill is not None:
            n = min(len(spill), len(own))
            own[:n] += spill[:n]
        y = live_master(own)
        name = f"block-{job['uid']:04d}.wav"
        sf.write(job["dir"] / name, y, SR, subtype="PCM_16")
        # where each bar of the new song sits in this block: the places "transition now" may leave from
        bars, mb = [], st.m[b_slug]["pay"]
        if a is None:
            bars += [[round(st.g[4 * i], 4), leg_b.enter + i] for i in range(mb)]
        for src, n, _ in leg_b.body:
            bars += [[round(st.g[4 * (mb + i)], 4), src + i] for i in range(n)]
            mb += n
        lands_at = next((e["t"] for e in mix.events if e["type"] == "drop" and e.get("slug") == b_slug and e["label"].startswith("LAND")), 0.0)
        dur = len(y) / SR
        blk = {"uid": job["uid"], "url": f"/live/{job['session']}/{name}", "dur": round(dur, 4), "playDur": round(dur, 4), "song": b_slug,
               "title": cB["title"], "from": a.slug if a else None, "device": device, "asked": item.get("device"), "land": leg_b.land,
               "landsAt": round(lands_at, 3), "egg": ({"kind": leg_b.egg["kind"], "teases": nxt} if leg_b.egg else None),
               "auto": bool(item.get("auto")), "bars": bars, "payBar": leg_b.pay, "phase": flow.phase, "plan": {"slug": nxt, "device": dev_n},
               "events": sorted([{k: v for k, v in e.items() if k in ("t", "end", "type", "label", "slug")} for e in mix.events if e["t"] < st.end_t],
                                key=lambda e: e["t"]),
               "lyrics": [l for l in mix.lyrics if l["t"] < st.end_t]}
        return blk, {"leg": leg_b, "spill": buf[end:end + int(SPILL_S * SR)].copy(), "plan": next_plan}


# ----------------------------------------------------------------------------- HTTP
def make_handler(live: Live):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self._send(b)

        def _send(self, b):
            try:
                self.wfile.write(b)
            except (ConnectionError, BrokenPipeError):  # the browser dropped the request (reload, seek)
                pass

        def _file(self, path: Path, ctype):
            if not path.exists():
                self.send_error(404)
                return
            b = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self._send(b)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                return self._file(WEB / "live.html", "text/html; charset=utf-8")
            if u.path == "/api/state":
                if "uid" in q:
                    live.report(int(q["uid"][0]), float(q["t"][0]), q.get("playing", ["0"])[0] == "1")
                return self._json(live.state())
            if u.path == "/api/block":
                b = live.block(int(q["uid"][0]))
                return self._json(b) if b else self.send_error(404)
            m = re.fullmatch(r"/live/([\w-]+)/(block-\d+\.wav)", u.path)
            if m:
                return self._file(DATA / "live" / m[1] / m[2], "audio/wav")
            self.send_error(404)

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if u.path == "/api/start":
                live.start(body.get("slug"), body.get("seed"))
                return self._json({"ok": True})
            if u.path == "/api/queue":
                live.queue_op(body)
                return self._json({"ok": True})
            if u.path == "/api/cut":
                live.set_cut(int(body["uid"]), body["playDur"])
                return self._json({"ok": True})
            self.send_error(404)

    return H


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
            return "session" in json.loads(r.read())
    except (OSError, ValueError):
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--open", action="store_true", help="open the page in the default browser")
    a = ap.parse_args()
    if already_running(a.port):     # a second copy would delete the first one's audio
        url = f"http://localhost:{a.port}"
        print(f"LICDJ is already running on {url}", flush=True)
        if a.open:
            webbrowser.open(url)
        return
    live = Live(a.seed)
    for port in range(a.port, a.port + 20):
        try:
            srv = Server(("127.0.0.1", port), make_handler(live))
            break
        except OSError:
            continue
    else:
        raise SystemExit("No free port found.")
    url = f"http://localhost:{port}"
    print(f"LICDJ live on {url}  ({len(live.lib)} songs)", flush=True)
    if a.open:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    srv.serve_forever()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # on Windows this flag would let two copies share one port


if __name__ == "__main__":
    main()
