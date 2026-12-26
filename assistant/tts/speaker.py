"""Text-to-speech with the computer's own voice: macOS's `say`, `espeak-ng` on
Linux (the installer brings it), the built-in speech on Windows (untested).

A computer with none of them stays silent rather than raising: `Popen` of a
missing program raises FileNotFoundError, and an exception out of a Qt slot
aborts the whole calendar window.
"""

import logging
import os
import shutil
import subprocess

from assistant.config import TTSConfig

logger = logging.getLogger(__name__)


#: Windows reads the text from the environment, so nothing in it is a command.
_WINDOWS = ("Add-Type -AssemblyName System.Speech; "
            "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:MACALENDAR_SAY)")


def engine() -> str:
    """The program that speaks here, "" for none."""
    programs = ("say", "espeak-ng") + (("powershell",) if os.name == "nt" else ())
    return next((p for p in programs if shutil.which(p)), "")


def available() -> bool:
    """Whether this computer can speak a reply."""
    return bool(engine())


class Speaker:
    """Speaks a reply aloud. `voice` is one of macOS's names, so only `say` takes it."""

    def __init__(self, config: TTSConfig) -> None:
        self.mute = config.mute
        self.voice = config.voice
        self.rate = config.rate

    def _argv(self, text: str) -> list[str]:
        return {"espeak-ng": ["espeak-ng", "-s", str(self.rate), "--", text],
                "powershell": ["powershell", "-NoProfile", "-Command", _WINDOWS]}.get(
            engine(), ["say", "-v", self.voice, "-r", str(self.rate), text])

    def _quiet(self, text: str) -> dict:
        return {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                "env": dict(os.environ, MACALENDAR_SAY=text)}

    def speak(self, text: str) -> None:
        """
        Non-blocking TTS — pipeline continues while speech plays.
        Use speak_sync() when you need to wait for speech to finish.
        """
        if self.mute or not available():
            return
        try:
            subprocess.Popen(self._argv(text), **self._quiet(text))
        except OSError as exc:
            logger.warning("speaker: could not speak: %s", exc)

    def speak_sync(self, text: str) -> None:
        """Blocking TTS — waits until speech finishes."""
        if self.mute or not available():
            return
        try:
            subprocess.run(self._argv(text), **self._quiet(text))
        except OSError as exc:
            logger.warning("speaker: could not speak: %s", exc)
