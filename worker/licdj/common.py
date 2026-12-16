"""Paths and constants shared by every stage. Kept dependency-free so the live player can run without the analysis stack."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("LICDJ_DATA") or ROOT / "data")
SR = 44100


def audio_path(base: Path) -> Path:
    """base without extension -> the .wav if present, else the .flac (the portable build ships FLAC)."""
    wav = base.with_name(base.name + ".wav")
    return wav if wav.exists() else base.with_name(base.name + ".flac")
