"""Build the offline Windows package of the live player: one folder + zip, no installation or internet needed there.

Usage: uv run python portable/build_windows.py --out <dir> --downloads <dir with the two zips below>
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from licdj.common import DATA  # noqa: E402
from licdj.live import library  # noqa: E402

PY_ZIP = "python-3.11.9-embed-amd64.zip"                    # python.org/ftp/python/3.11.9/
RB_ZIP = "rubberband-4.0.0-gpl-executable-windows.zip"      # breakfastquay.com/files/releases/
DEPS = ["numpy==1.26.4", "scipy==1.17.1", "soundfile==0.14.0", "pedalboard==0.9.26", "pyrubberband==0.4.0"]
MSVC = "msvc-runtime==14.44.35112"                           # Microsoft's C++ runtime; pedalboard needs msvcp140.dll
MODULES = ["__init__", "common", "engine", "scratch", "planner", "flow", "dj", "live"]


def flac(job):
    src, dst = job
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-map_metadata", "-1", "-c:a", "flac",
                    "-compression_level", "8", str(dst)], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--downloads", type=Path, required=True)
    a = ap.parse_args()
    root = a.out / "LICDJ"
    if root.exists():
        shutil.rmtree(root)
    (root / "app").mkdir(parents=True)

    # Python for Windows + packages
    with zipfile.ZipFile(a.downloads / PY_ZIP) as z:
        z.extractall(root / "python")
    (root / "python" / "python311._pth").write_text("python311.zip\n.\nLib\\site-packages\n")
    site = root / "python" / "Lib" / "site-packages"
    subprocess.run(["uv", "pip", "install", "--quiet", "--target", str(site), "--python-platform", "x86_64-pc-windows-msvc",
                    "--python-version", "3.11", "--only-binary", ":all:", *DEPS], check=True)
    for p in site.glob("*.whl"):                             # empty leftovers from uv
        p.unlink()
    with tempfile.TemporaryDirectory() as td:                # not preinstalled on a clean Windows, so it goes next to python.exe
        subprocess.run(["uv", "pip", "install", "--quiet", "--no-deps", "--target", td, "--python-platform", "x86_64-pc-windows-msvc",
                        "--python-version", "3.11", "--only-binary", ":all:", MSVC], check=True)
        for n in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
            shutil.copy(next(p for p in Path(td).rglob(n)), root / "python" / n)
    for d in [p for p in site.rglob("tests") if p.is_dir()]:
        shutil.rmtree(d, ignore_errors=True)

    # Rubber Band
    with zipfile.ZipFile(a.downloads / RB_ZIP) as z:
        for n in z.namelist():
            if not n.endswith("/"):
                (root / "app" / "rubberband").mkdir(exist_ok=True)
                (root / "app" / "rubberband" / Path(n).name).write_bytes(z.read(n))

    # the player
    for m in MODULES:
        (root / "app" / "licdj").mkdir(exist_ok=True)
        shutil.copy(HERE.parent / "licdj" / f"{m}.py", root / "app" / "licdj")
    shutil.copytree(HERE.parent / "licdj" / "web", root / "app" / "licdj" / "web")
    shutil.copy(HERE / "run.py", root / "app")
    for f in ("Start LICDJ.bat", "README.txt"):              # Windows line endings
        (root / f).write_bytes((HERE / f).read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii"))

    # songs: lossless FLAC instead of WAV
    jobs = []
    for s in library():
        slug = s["slug"]
        for d in ("analysis", "cues", "onsets"):
            (root / "data" / d).mkdir(parents=True, exist_ok=True)
            shutil.copy(DATA / d / f"{slug}.json", root / "data" / d)
        jobs.append((DATA / "raw" / f"{slug}.wav", root / "data" / "raw" / f"{slug}.flac"))
        for st in ("drums", "bass", "other", "vocals"):
            jobs.append((DATA / "stems" / "htdemucs" / slug / f"{st}.wav", root / "data" / "stems" / "htdemucs" / slug / f"{st}.flac"))
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(flac, jobs))
    print(f"{len(jobs)} audio files, folder {sum(p.stat().st_size for p in root.rglob('*') if p.is_file()) / 1e6:.0f} MB")

    # zip: audio is already compressed, so it is only stored
    out = a.out / "LICDJ-windows.zip"
    out.unlink(missing_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                z.write(p, p.relative_to(a.out), zipfile.ZIP_STORED if p.suffix == ".flac" else None)
    print(f"{out}  {out.stat().st_size / 1e6:.0f} MB")
