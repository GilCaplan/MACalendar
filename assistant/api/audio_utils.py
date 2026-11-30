"""Decode incoming audio bytes (WAV / m4a) into a float32 numpy array at 16 kHz."""

from __future__ import annotations

import io

import numpy as np

WHISPER_RATE = 16_000


def _resample(audio: np.ndarray, orig_rate: int, target_rate: int) -> np.ndarray:
    """Linear-interpolation resample — sufficient quality for speech."""
    if orig_rate == target_rate:
        return audio
    n_out = int(len(audio) * target_rate / orig_rate)
    return np.interp(
        np.linspace(0, len(audio) - 1, n_out),
        np.arange(len(audio)),
        audio,
    ).astype(np.float32)


def _decode_av(data: bytes) -> np.ndarray:
    """Any container PyAV reads, as float32 mono at 16 kHz. Called directly:
    faster-whisper 1.1.0's `decode_audio` passes `metadata_errors`, which
    PyAV 14 removed, so it fails on the PyAV that installs today."""
    import av
    chunks = []
    with av.open(io.BytesIO(data), mode="r") as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=WHISPER_RATE)
        for frame in container.decode(stream):
            chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
        chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return (np.concatenate(chunks).astype(np.float32) / 32768.0).astype(np.float32)


def audio_bytes_to_numpy(data: bytes) -> np.ndarray:
    """
    Decode WAV or m4a bytes to a float32 mono array at 16 kHz.

    soundfile first (WAV/FLAC), then pydub (needs ffmpeg), then PyAV, which
    every install has through faster-whisper. Raises ValueError if none can
    decode it.
    """
    try:
        import soundfile as sf
        audio, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=False)
    except Exception as sf_err:
        # Fallback: try pydub (requires ffmpeg installed)
        try:
            from pydub import AudioSegment
            seg = AudioSegment.from_file(io.BytesIO(data))
            seg = seg.set_channels(1).set_sample_width(2)  # mono, 16-bit
            samples = np.frombuffer(seg.raw_data, dtype=np.int16).astype(np.float32) / 32768.0
            sr = seg.frame_rate
            audio = samples
        except Exception as pydub_err:
            # PyAV, which faster-whisper (a core dependency) installs: it reads
            # WAV, m4a and the rest without a system ffmpeg. soundfile and
            # pydub are not core dependencies, and the PC hub had neither
            # (2026-11-30): without this it could not read one recording from
            # the phone.
            try:
                audio, sr = _decode_av(data), WHISPER_RATE
            except Exception as av_err:
                raise ValueError(
                    f"Cannot decode audio — soundfile: {sf_err}; pydub: {pydub_err}; av: {av_err}"
                ) from sf_err

    # Ensure mono
    if audio.ndim == 2:
        audio = audio.mean(axis=1)

    return _resample(audio, sr, WHISPER_RATE)
