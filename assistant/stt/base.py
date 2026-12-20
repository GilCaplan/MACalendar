"""Abstract base class for speech-to-text providers."""

from abc import ABC, abstractmethod

import numpy as np


class STTProvider(ABC):
    @abstractmethod
    def transcribe(self, audio: np.ndarray) -> str:
        """
        Transcribe audio to text.

        Args:
            audio: float32 numpy array, shape (N,), values in [-1, 1], 16kHz mono.

        Returns:
            Transcript string. Empty string if nothing was recognised.
        """
        ...


def vocab_prompt() -> str | None:
    """The personal vocabulary as a Whisper prompt bias (names, non-English
    words), or None. Vocabulary must never break transcription."""
    try:
        from assistant.stt.vocab import get_vocab
        return get_vocab().whisper_prompt()
    except Exception:
        return None
