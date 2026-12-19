"""Local Whisper STT via faster-whisper (CTranslate2 int8 — fast on Apple Silicon)."""

import logging

import numpy as np

from assistant.config import WhisperConfig
from assistant.exceptions import WhisperError
from assistant.stt.base import STTProvider

logger = logging.getLogger(__name__)


class WhisperSTT(STTProvider):
    """
    Uses faster-whisper with CTranslate2 backend.

    On Apple Silicon (M-series), device="cpu" with compute_type="int8" is
    recommended. CTranslate2's int8 CPU kernels are extremely fast on M-series
    chips (~0.1x real-time factor for the 'base' model), and MPS backend support
    in CTranslate2 is limited as of faster-whisper 1.x.
    """

    def __init__(self, config: WhisperConfig) -> None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise WhisperError(
                "faster-whisper is not installed. Run: pip install faster-whisper"
            ) from e

        self._language = config.language
        self._beam_size = config.beam_size
        # Settings ▸ GPU decides the device (its own setting in "Ollama decides").
        from assistant.gpu import placement
        device, index, _why = placement.device_for("app:whisper", config.device)
        self.where = (device, index)
        # From the local copy first. Given a model NAME, faster-whisper asks
        # huggingface.co for its latest revision on every load, so the PC
        # reached the internet at each start (seen in its log 2026-12-01; the
        # Mac's mlx path had the same fault fixed with local_files_only).
        # Only a machine with no copy yet downloads it, once, and says so.
        try:
            self._model = WhisperModel(
                config.model_size,
                device=device, device_index=index,
                compute_type=config.compute_type,
                local_files_only=True,
            )
        except Exception:
            logger.warning("Whisper model %r is not on this machine yet; downloading it once",
                           config.model_size)
            try:
                self._model = WhisperModel(
                    config.model_size,
                    device=device, device_index=index,
                    compute_type=config.compute_type,
                )
            except Exception as e:
                raise WhisperError(f"Failed to load Whisper model '{config.model_size}': {e}") from e

    def transcribe(self, audio: np.ndarray) -> str:
        # Personal vocabulary → Whisper prompt bias (names, non-English words).
        initial_prompt = None
        try:
            from assistant.stt.vocab import get_vocab
            initial_prompt = get_vocab().whisper_prompt()
        except Exception:  # vocab must never break transcription
            initial_prompt = None
        try:
            segments, _ = self._model.transcribe(
                audio,
                language=self._language,
                beam_size=self._beam_size,
                vad_filter=True,  # built-in VAD strips silence
                initial_prompt=initial_prompt,
            )
            return " ".join(seg.text.strip() for seg in segments).strip()
        except Exception as e:
            raise WhisperError(f"Whisper transcription failed: {e}") from e
