"""Entry point — launches the PyQt6 calendar app with integrated voice assistant."""

from __future__ import annotations

import logging
import os
import sys

# ---------------------------------------------------------------------------
# Register action plugins — add new `import assistant.actions.<name>` lines
# here to activate additional plugins.
# ---------------------------------------------------------------------------
import assistant.actions.calendar  # noqa: F401, PLC0415  registers CreateEventAction
import assistant.actions.clarify  # noqa: F401, PLC0415  registers ClarifyAction
import assistant.actions.occasion  # noqa: F401, PLC0415  registers AddOccasionAction (Q73)
import assistant.actions.schedule_workout  # noqa: F401, PLC0415  registers ScheduleWorkoutAction
import assistant.actions.todo  # noqa: F401, PLC0415  registers todo actions
import assistant.actions.workout_routine  # noqa: F401, PLC0415  registers GenerateWorkoutRoutineAction
from assistant.actions import registry
from assistant.calendar_ui.window import CalendarWindow
from assistant.config import load_config
from assistant.hotkey import HotkeyListener
from assistant.pipeline import Pipeline

os.makedirs(os.path.expanduser("~/.assistant_tools"), exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            os.path.expanduser("~/.assistant_tools/assistant.log"),
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger(__name__)


def main() -> None:
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    # One MACalendar in the Dock (Gil, 2026-09-29): this process is Python's,
    # so without this it is a second icon labelled "Python" beside the
    # launcher's. Must happen before QApplication creates the NSApplication.
    try:
        from Foundation import NSBundle
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        info["CFBundleName"] = "MACalendar"
    except Exception:                                   # noqa: BLE001 — cosmetic only
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("MACalendar")
    app.setOrganizationName("VoiceAssistant")

    _icon_path = os.path.join(os.path.dirname(__file__), "app_icon.icns")
    if os.path.exists(_icon_path):
        app.setWindowIcon(QIcon(_icon_path))

    # One calendar per computer (Gil, 2026-12-11). Before the config, the
    # hotkey and the microphone: a second copy would listen to the same key.
    from assistant import single_instance
    instance = single_instance.claim(single_instance.CALENDAR)
    if instance is None:
        sys.exit(0)
    app.aboutToQuit.connect(instance.release)
    window = None

    # A "go to this row" from the thinking card can arrive while the window is
    # still being built (the card launched this copy to answer it): it waits.
    pending_shows: list[dict] = []

    def _show_item(message: dict) -> None:
        window.show_item(message.get("kind", ""), message.get("id"),
                         message.get("date", ""), message.get("title", ""))

    def _opened_again(message: dict) -> None:
        if message.get("do") == "show_item":
            if window is None:
                pending_shows.append(message)
            else:
                _show_item(message)
        single_instance.bring_forward(window, message)
        # A dialog holding the window — or the sign-in, before there is one.
        single_instance.bring_forward(QApplication.activeModalWidget(), message)
    instance.on_message(_opened_again)

    # ------------------------------------------------------------------
    # Load config
    # ------------------------------------------------------------------
    config_path = os.path.abspath("config.yaml")
    try:
        config = load_config(config_path)
    except Exception as e:
        print(f"[Error] {e}", file=sys.stderr)
        sys.exit(1)

    logger.info("Loaded config from %s", config_path)

    # ------------------------------------------------------------------
    # Audio device probe — detect native rate, dtype, permissions once
    # so the first recording never hits a PortAudio / AUHAL error.
    # ------------------------------------------------------------------
    from assistant.audio.probe import probe_audio
    audio_profile = probe_audio()
    logger.info("Audio device probe:\n%s", audio_profile)
    for w in audio_profile.warnings:
        logger.warning("Audio probe: %s", w)

    # ------------------------------------------------------------------
    # Build pipeline + hotkey
    # ------------------------------------------------------------------
    pipeline = Pipeline(config, registry)

    if not pipeline.health_check().get("ollama", True):
        logger.warning(
            "Ollama is not reachable at %s. Local voice commands will not work until "
            "Ollama is running (`ollama serve`).",
            config.ollama.base_url,
        )

    hotkey = HotkeyListener(config.hotkey, callback=pipeline.trigger)
    hotkey.start()
    logger.info("Hotkey: %s+%s", "+".join(config.hotkey.modifiers), config.hotkey.key)

    # ------------------------------------------------------------------
    # Launch calendar window (blocks until closed)
    # ------------------------------------------------------------------
    # Who is using the calendar (DEVQA Q65). The saved session if it is still
    # live, else the sign-in window; cancelling it quits. Before the users
    # migration there is nobody to sign in and this is a no-op.
    from assistant.calendar_ui.users_dialogs import sign_in
    from assistant.users import registry as _registry
    if _registry.exists() and sign_in() is None:
        logger.info("Sign-in cancelled — not opening the calendar")
        sys.exit(0)

    window = CalendarWindow(pipeline, config=config)
    window.show()
    for _msg in pending_shows:
        _show_item(_msg)

    # The Easter egg's helper (DEVQA Q75): magic words animate over this Mac.
    # Started after sign-in so its settings are this user's; best effort.
    from assistant import magic_words
    magic_words.start()
    from PyQt6.QtCore import QTimer
    greeter = QTimer(window)                                  # a festival day's greeting, and "Shavua Tov"
    greeter.timeout.connect(magic_words.festival_tick)
    greeter.start(60_000)
    QTimer.singleShot(4000, magic_words.festival_tick)
    app.aboutToQuit.connect(magic_words.stop)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
