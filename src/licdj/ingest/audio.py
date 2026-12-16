"""Reading any audio file and writing the library's own."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from .. import library
from ..paths import SR


def ffmpeg() -> str:
    """The ffmpeg program that was installed together with the Python packages."""
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def decode(path: Path) -> np.ndarray:
    """Any audio (or video) file as (n, 2) int16 at 44.1 kHz."""
    r = subprocess.run([ffmpeg(), "-nostdin", "-v", "error", "-i", str(path), "-vn", "-f", "s16le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    y = np.frombuffer(r.stdout[: len(r.stdout) // 4 * 4], np.int16).reshape(-1, 2)
    if len(y) < SR:
        raise RuntimeError(f"can't read {path.name}: {r.stderr.decode(errors='replace').strip()[-200:] or 'no sound in it'}")
    return y


def save(slug: str, part: str, y: np.ndarray):
    """Lossless, and only in place once it is complete. Floats are turned down if they would clip."""
    p = library.audio_file(slug, part)
    p.parent.mkdir(parents=True, exist_ok=True)
    if y.dtype != np.int16:
        y = np.round(y / max(1.0, 1.01 * float(np.abs(y).max())) * 32767).astype(np.int16)
    tmp = p.with_suffix(".part")
    sf.write(tmp, y, SR, format="FLAC", subtype="PCM_16")
    os.replace(tmp, p)


def load(slug: str, part: str) -> np.ndarray:
    """(n, 2) float32."""
    y, sr = sf.read(library.audio_file(slug, part), dtype="float32", always_2d=True)
    if sr != SR:
        raise RuntimeError(f"{slug}/{part}.flac is not {SR} Hz")
    return y
