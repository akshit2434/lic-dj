"""Adding songs from the player's page: runs `dj add` as a separate program, so that the music never waits for it and a crash there
can't take the player down. Finished songs show up in the library by themselves."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from collections import deque

from ..paths import ROOT

MAX_WAITING = 200
NOISE = re.compile(r"%\||[Ww]arning|^\[transformers\]")      # what the neural networks' libraries like to print


class Adder:
    def __init__(self):
        self.lock = threading.Lock()
        self.waiting, self.log = deque(), deque(maxlen=60)
        self.current, self.proc, self.failed = None, None, []

    def add(self, names: list[str]):
        names = [re.sub(r"\s+", " ", str(n)).strip().lstrip("-")[:200] for n in names]
        with self.lock:
            for n in names:
                if n and n != self.current and n not in self.waiting and len(self.waiting) < MAX_WAITING:
                    self.waiting.append(n)
            if self.waiting and self.current is None:
                self.current = self.waiting.popleft()
                threading.Thread(target=self._work, daemon=True, name="adder").start()

    def state(self) -> dict:
        with self.lock:
            return {"current": self.current, "waiting": list(self.waiting), "failed": self.failed[-5:], "log": list(self.log)[-6:]}

    def stop(self):
        """Called when the player closes. The song continues where it stopped the next time it is added."""
        self.waiting.clear()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def _work(self):
        while self.current:
            try:
                said = self._run(self.current)
            except OSError as e:
                said = f"FAILED: {e}"
            with self.lock:
                if "FAILED" in said or "can't be mixed" in said:
                    self.failed.append(said)
                self.current = self.waiting.popleft() if self.waiting else None

    def _run(self, name: str) -> str:
        uv = os.environ.get("UV") or shutil.which("uv")
        py = [uv, "run", "--project", str(ROOT), "--extra", "ingest", "python"] if uv else [sys.executable]
        gentle = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if sys.platform == "win32" else {}       # the mix comes first
        cmd = [*py, "-m", "licdj", "add", "--", name]
        self.proc = subprocess.Popen(cmd if gentle else ["nice", "-n", "10", *cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **gentle)
        result = f"{name}: FAILED"
        for line in self.proc.stdout:
            line = line.split("\r")[-1].strip()
            if line and not NOISE.search(line):
                self.log.append(line[:300])
                if line.startswith(name + ": "):
                    result = line
        return result if self.proc.wait() == 0 or "FAILED" in result else f"{name}: FAILED ({self.log[-1] if self.log else 'no output'})"
