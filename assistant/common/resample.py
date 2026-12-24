"""One recording rate to another, for the Mac's microphone and an uploaded file."""
from __future__ import annotations

import numpy as np


def resample(audio: np.ndarray, orig_rate: int, target_rate: int) -> np.ndarray:
    """Linear-interpolation resample — sufficient quality for speech."""
    if orig_rate == target_rate:
        return audio
    n_out = int(len(audio) * target_rate / orig_rate)
    return np.interp(
        np.linspace(0, len(audio) - 1, n_out),
        np.arange(len(audio)),
        audio,
    ).astype(np.float32)
