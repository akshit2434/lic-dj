"""The player's web server. It only listens on this computer, and only the window in control can change the set.

Who may do what:
- Anybody on this computer may look (GET): that never changes anything.
- Every command (POST) must carry the X-LICDJ header with the id of the window sending it. Browsers don't let other websites send that.
- One window at a time is in control. Others are refused (409) until a person presses "Control it from here" there.
- A running set is only restarted when the command says so explicitly.
"""
from __future__ import annotations

import json
import re
import signal
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .adder import Adder
from .session import Session

WEB = Path(__file__).resolve().parents[1] / "web"
STATIC = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          **{f"/{n}.js": (f"{n}.js", "text/javascript") for n in ("app", "api", "player", "views")}}
MAX_BODY = 100_000


class Refused(Exception):
    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


class Control:
    """Which window is steering the set."""

    def __init__(self):
        self.lock = threading.Lock()
        self.holder = None

    def claim(self, client: str, take_over: bool):
        with self.lock:
            if self.holder not in (None, client) and not take_over:
                raise Refused(409, "another window is in control")
            self.holder = client

    def release(self, client: str):
        with self.lock:
            if self.holder == client:
                self.holder = None

    def need(self, client: str):
        if self.holder != client:
            raise Refused(409, "another window is in control" if self.holder else "this window is not in control yet")

    def seen_by(self, client: str) -> str:
        return "free" if self.holder is None else "you" if self.holder == client else "other"


class Player:
    """Everything the page can ask for."""

    def __init__(self, session: Session):
        self.session, self.control, self.adder = session, Control(), Adder()

    def state(self, q: dict) -> dict:
        client = q.get("client", "")
        if "uid" in q and self.control.seen_by(client) == "you":       # only the window that plays knows where the music is
            self.session.report(int(q["uid"]), float(q["t"]), q.get("playing") == "1")
        return {**self.session.state(), "control": self.control.seen_by(client), "adding": self.adder.state()}

    def command(self, path: str, client: str, body: dict):
        if path == "/api/claim":
            return self.control.claim(client, body.get("takeOver") is True)
        if path == "/api/release":
            return self.control.release(client)
        if path == "/api/add":      # adds to the music folder, not to the set: any window may
            return self.adder.add(body["songs"])
        self.control.need(client)
        if path == "/api/start":
            if self.session.started and body.get("restart") is not True:
                raise Refused(409, "a set is already running")
            return self.session.start(body.get("slug"), body.get("seed"))
        if path == "/api/cut":
            return self.session.set_cut(int(body["uid"]), body["playDur"])
        if path == "/api/queue":
            return self._queue(body)
        raise Refused(404, "unknown command")

    def _queue(self, b: dict):
        s = self.session
        match b.get("action"):
            case "add": s.add(b["slug"], b.get("device"), front=bool(b.get("front")))
            case "remove": s.remove(int(b["index"]))
            case "move": s.move(int(b["index"]), int(b["to"]))
            case "device": s.set_device(int(b["index"]), b.get("device"))
            case "clear": s.clear()
            case "lockIn": s.lock_in()
            case "now": s.transition_now(b.get("slug"), b.get("device"))
            case _: raise Refused(400, "unknown queue action")


def make_handler(player: Player):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _reply(self, body: bytes, ctype: str, code: int = 200):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:  # the browser dropped the request (reload, seek)
                self.close_connection = True

        def _json(self, obj, code=200):
            self._reply(json.dumps(obj).encode(), "application/json", code)

        def _check_host(self):
            """Only pages we served ourselves: stops a website from reaching us through a made-up name for this computer."""
            host = self.headers.get("Host", "")
            if host.rsplit(":", 1)[0] not in ("localhost", "127.0.0.1"):
                raise Refused(403, "not from this computer")
            if self.headers.get("Origin", f"http://{host}") != f"http://{host}":
                raise Refused(403, "not from this page")

        def _guarded(self, run):
            try:
                self._check_host()
                run()
            except Refused as e:
                self._json({"error": str(e)}, e.code)
            except (KeyError, TypeError, ValueError) as e:      # a malformed command, or the session saying no
                self._json({"error": str(e)}, 400)

        def do_GET(self):
            self._guarded(self._get)

        def do_POST(self):
            self._guarded(self._post)

        def _get(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path in STATIC:
                name, ctype = STATIC[u.path]
                return self._reply((WEB / name).read_bytes(), f"{ctype}; charset=utf-8")
            if u.path == "/api/state":
                return self._json(player.state(q))
            if u.path == "/api/block":
                b = player.session.block(int(q["uid"]))
                return self._json(b) if b else self._json({"error": "no such block"}, 404)
            m = re.fullmatch(r"/audio/([\w-]+)/(block-\d+\.wav)", u.path)
            p = player.session.root / m[1] / m[2] if m else None
            if p and p.exists():
                return self._reply(p.read_bytes(), "audio/wav")
            raise Refused(404, "not found")

        def _post(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                self.close_connection = True
                raise Refused(413, "too much")
            raw = self.rfile.read(n)        # always read it, or the next request on this connection starts in the middle
            client = self.headers.get("X-LICDJ", "")
            if not re.fullmatch(r"[\w-]{8,64}", client):
                raise Refused(403, "commands only come from the player's own page")
            player.command(urlparse(self.path).path, client, json.loads(raw or b"{}"))
            self._json({"ok": True})

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # on Windows this flag would let two copies share one port


def already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
            return "session" in json.loads(r.read())
    except (OSError, ValueError):
        return False


def serve(port: int = 8766, seed: int = 7, open_page: bool = True):
    if already_running(port):
        url = f"http://localhost:{port}"
        print(f"LICDJ is already running: {url}", flush=True)
        if open_page:
            webbrowser.open(url)
        return
    player = Player(Session(seed))
    for p in range(port, port + 20):
        try:
            srv = Server(("127.0.0.1", p), make_handler(player))
            break
        except OSError:
            continue
    else:
        raise SystemExit("No free port found.")
    url = f"http://localhost:{p}"
    print(f"LICDJ is running: {url}   ({len(player.session.lib)} songs)\nKeep this window open while you play. Ctrl+C stops it.", flush=True)
    if open_page:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))       # being told to stop counts as a normal end: clean up
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. See you next time.")
    finally:
        player.adder.stop()
        player.session.close()
