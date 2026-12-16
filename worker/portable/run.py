"""Entry point of the portable Windows build: wires up bundled tools and data, then starts the live player."""
import os
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent
sys.path.insert(0, str(APP))
os.environ["LICDJ_DATA"] = str(ROOT / "data")
os.environ["PATH"] = str(APP / "rubberband") + os.pathsep + os.environ.get("PATH", "")

# Rubber Band is a plain command-line tool that can't open paths with non-English characters (a user name, say),
# so its scratch files go somewhere safe in that case.
if os.name == "nt" and not tempfile.gettempdir().isascii():
    safe = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "licdj-temp"
    safe.mkdir(exist_ok=True)
    tempfile.tempdir = str(safe)

from licdj.live import main  # noqa: E402

print("Starting LICDJ. Keep this window open while you listen; close it to quit.\n", flush=True)
try:
    main()
except KeyboardInterrupt:
    pass
