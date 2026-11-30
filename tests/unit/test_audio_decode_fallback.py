"""The hub reads the phone's recordings with what every install has
(2026-11-30). The phone sends 16 kHz WAV (`VoiceRecorder.wav`). The server
tried soundfile, then pydub. Neither is a core dependency, and the PC hub had
neither, so not one recording could be read there. PyAV ships with
faster-whisper and is now the last door."""
from __future__ import annotations

import io
import math
import struct
import sys
import wave

import numpy as np
import pytest

from assistant.api import audio_utils


def _wav(seconds: float = 0.5, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
                               for i in range(int(seconds * rate))))
    return buf.getvalue()


@pytest.fixture
def no_soundfile_or_pydub(monkeypatch):
    monkeypatch.setitem(sys.modules, "soundfile", None)     # `import soundfile` now raises
    monkeypatch.setitem(sys.modules, "pydub", None)


def test_a_phone_recording_is_read_with_neither_soundfile_nor_pydub(no_soundfile_or_pydub):
    audio = audio_utils.audio_bytes_to_numpy(_wav(0.5))
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) - 8000) <= 160, "half a second at 16 kHz"
    assert float(np.abs(audio).max()) > 0.1, "the tone, not silence"


def test_a_recording_at_another_rate_comes_out_at_16_khz(no_soundfile_or_pydub):
    assert abs(len(audio_utils.audio_bytes_to_numpy(_wav(0.5, rate=44100))) - 8000) <= 160


def test_what_nothing_can_read_is_still_a_clear_error(no_soundfile_or_pydub):
    with pytest.raises(ValueError, match="av:"):
        audio_utils.audio_bytes_to_numpy(b"not audio at all")
