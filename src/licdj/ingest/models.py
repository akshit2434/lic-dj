"""The neural networks used once per song. Each is downloaded on first use and then kept in memory for the rest of the list."""
from __future__ import annotations

import os
from functools import lru_cache

import numpy as np

from ..paths import SR, STEMS

BEATS = ("safe-models/beat-this-final0", "39ec64821baf38aa16fafa500a91379c16db0062")       # Beat This! "final0", without executable pickles
ALIGNER = "MahmoudAshraf/mms-300m-1130-forced-aligner"


@lru_cache
def device() -> str:
    """The fastest thing this computer has: an NVIDIA card, Apple's GPU, or the processor. LICDJ_DEVICE overrides it."""
    import torch
    if os.environ.get("LICDJ_DEVICE"):
        return os.environ["LICDJ_DEVICE"]
    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


@lru_cache
def _separator():
    from demucs.api import Separator
    return Separator("htdemucs", device=device())


def separate(y: np.ndarray) -> dict[str, np.ndarray]:
    """(n, 2) float mix -> its drums, bass, other (all remaining music) and vocals."""
    import torch
    torch.manual_seed(0)        # Demucs shifts its input by a random bit
    _, parts = _separator().separate_tensor(torch.from_numpy(y.T.copy()), SR)
    return {s: parts[s].cpu().numpy().T for s in STEMS}


@lru_cache
def _beat_model():
    from beat_this.inference import Audio2Beats
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    tracker = Audio2Beats(checkpoint_path=None, device=device(), dbn=False)
    got = tracker.model.load_state_dict(load_file(hf_hub_download(BEATS[0], "model.safetensors", revision=BEATS[1])), strict=False)
    if got.unexpected_keys or any("rotary" not in k for k in got.missing_keys):     # rotary tables are computed, not learned
        raise RuntimeError(f"the beat model does not fit this version of beat-this: {got}")
    return tracker


def track_beats(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(beat times, downbeat times) in seconds."""
    beats, downbeats = _beat_model()(y, SR)
    return np.asarray(beats), np.asarray(downbeats)


@lru_cache
def aligner():
    """(speech model, letter -> index) for lining lyrics up with a voice."""
    import torch
    from transformers import AutoModelForCTC, AutoTokenizer
    model = AutoModelForCTC.from_pretrained(ALIGNER, dtype=torch.float32).to(device()).eval()
    vocab = AutoTokenizer.from_pretrained(ALIGNER, word_delimiter_token=None).get_vocab()
    return model, {k.lower(): v for k, v in vocab.items()}
