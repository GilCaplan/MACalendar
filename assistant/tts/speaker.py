"""Text-to-speech via macOS's `say` command.

A computer without `say` (the PC hub runs Linux) stays silent rather than
raising: `Popen` of a missing program raises FileNotFoundError, and an
exception out of a Qt slot aborts the whole calendar window.
"""

import logging
import shutil
import subprocess

from assistant.config import TTSConfig

logger = logging.getLogger(__name__)


def available() -> bool:
    """Whether this computer can speak a reply."""
    return shutil.which("say") is not None


class Speaker:
    """Wraps the macOS `say` command for TTS output."""

    def __init__(self, config: TTSConfig) -> None:
        self.mute = config.mute
        self.voice = config.voice
        self.rate = config.rate

    def _argv(self, text: str) -> list[str]:
        return ["say", "-v", self.voice, "-r", str(self.rate), text]

    def speak(self, text: str) -> None:
        """
        Non-blocking TTS — pipeline continues while speech plays.
        Use speak_sync() when you need to wait for speech to finish.
        """
        if self.mute or not available():
            return
        try:
            subprocess.Popen(self._argv(text), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError as exc:
            logger.warning("speaker: could not speak: %s", exc)

    def speak_sync(self, text: str) -> None:
        """Blocking TTS — waits until speech finishes."""
        if self.mute or not available():
            return
        try:
            subprocess.run(self._argv(text), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        except OSError as exc:
            logger.warning("speaker: could not speak: %s", exc)
