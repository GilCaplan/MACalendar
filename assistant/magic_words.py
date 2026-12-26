"""The Mac's Easter egg: magic words (DEVQA Q75), through its own helper.

The drawings, the word matcher and every decision live in Swift, shared with
the phone (`MACalendar-iOS/MACalendar-iOS/EasterEgg/`, `EggRules`), so this
module does not match words itself — a second matcher in Python would drift
from the phone's. It starts the helper (`mac/MagicWords`, built on first use)
and asks it, one JSON line at a time:

    heard(text, bare=True)   → True when the words were only magic words:
                               the caller then does not send them.
    heard(text, bare=False)  → plays what a command names, while it runs.

Where Swift does not run (the PC) the same words are read here from the
phone's own list (`assistant/magic/words.py`) and its drawings played over the
calendar's window (`calendar_ui/magic_player.py`): `_HERE` below.

Best effort throughout: no helper (no Swift compiler, a build that failed)
means no animations and nothing else changes — a command is never held up or
dropped because of an Easter egg.
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import pathlib
import re
import select
import shutil
import subprocess
import sys
import threading

from assistant import clock

logger = logging.getLogger(__name__)

HERE = pathlib.Path(__file__).resolve().parents[1] / "mac" / "MagicWords"
BINARY = HERE / "build" / "MACalendarMagic"

_proc: subprocess.Popen | None = None
_lock = threading.Lock()
_building = False
#: this computer plays them itself: no Swift, so no helper
_HERE = sys.platform != "darwin"
#: what plays them here (calendar_ui/magic_player.Stage); None until `start`, and always in the API
_stage = None


def _disabled() -> bool:
    return _HERE or "PYTEST_CURRENT_TEST" in os.environ or os.environ.get("MACALENDAR_NO_MAGIC") == "1"


def _store_dir() -> str:
    override = os.environ.get("MACALENDAR_MAGIC_WORDS")
    if override:
        return override
    from assistant.users import paths as _paths
    return os.path.dirname(_paths.resolve(os.path.expanduser("~/.assistant_tools/magic_words.json")))


def _settings_file() -> str:
    return os.path.join(_store_dir(), "magic_words.json")


def on_here() -> bool:
    """Are they switched on, on a computer that plays them itself?"""
    try:
        with open(_settings_file(), encoding="utf-8") as f:
            return bool(json.load(f).get("enabled", True))
    except (OSError, ValueError, AttributeError):
        return True


def switch_here(on: bool) -> None:
    _keep({"enabled": bool(on)})


def _keep(settings: dict) -> None:
    os.makedirs(_store_dir(), exist_ok=True)
    with open(_settings_file(), "w", encoding="utf-8") as f:
        json.dump(settings, f)


def _heard_here(text: str, bare: bool) -> bool:
    """`EggRules.decide`, for the settings the PC has: on or off."""
    if not on_here():
        return False
    from assistant.magic import words
    ids, only = words.summoned(text or "")
    if not ids or bare and not only:
        return False
    _stage.asked.emit(ids)
    return True


def _build() -> None:
    global _building
    try:
        subprocess.run([str(HERE / "build.sh")], check=True, capture_output=True, timeout=600)
        logger.info("Built the magic-words helper")
        _spawn()
    except Exception as e:                       # noqa: BLE001 — best effort
        logger.warning("Could not build the magic-words helper: %s", e)
    finally:
        _building = False


def _spawn() -> None:
    global _proc
    with _lock:
        if _proc and _proc.poll() is None:
            return
        # the drawings a "Drawing" picture is made of — the calendar's own copy
        # of the GraphicsLibrary set (scripts/sync_icons.py)
        env = dict(os.environ, MACALENDAR_ICONS_DIR=str(pathlib.Path(__file__).resolve().parent / "calendar_ui" / "icons"))
        _proc = subprocess.Popen([str(BINARY), _store_dir()], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)


def _stale() -> bool:
    """The helper is older than a Swift file it is built from — rebuild, or a
    change to the drawings or the settings window never reaches the Mac."""
    if not BINARY.exists():
        return True
    built = BINARY.stat().st_mtime
    egg = HERE.parents[1] / "MACalendar-iOS" / "MACalendar-iOS" / "EasterEgg"
    script = (HERE / "build.sh").read_text()
    # Only what build.sh compiles: the phone's own screens don't count.
    shared = [egg / name for name in re.findall(r'"\$EGG/([\w.]+\.swift)"', script)]
    sources = [*HERE.glob("*.swift"), HERE / "build.sh", *shared]
    return any(p.stat().st_mtime > built for p in sources if p.exists())


def start() -> None:
    """Start the helper, building it in the background the first time and
    whenever its sources have changed since."""
    global _building, _stage
    if _HERE and _stage is None and os.environ.get("MACALENDAR_NO_MAGIC") != "1":
        from assistant.calendar_ui.magic_player import Stage
        _stage = Stage()
    if _disabled():
        return
    if not _stale():
        try:
            _spawn()
        except OSError as e:
            logger.warning("Could not start the magic-words helper: %s", e)
    elif not _building and shutil.which("swiftc"):
        _building = True
        threading.Thread(target=_build, daemon=True, name="magic-words-build").start()
    elif BINARY.exists():                        # stale, but nothing to rebuild it with
        try:
            _spawn()
        except OSError as e:
            logger.warning("Could not start the magic-words helper: %s", e)


def _ask(op: str, wait: bool = False, timeout: float = 0.5, **fields) -> dict | None:
    if _disabled():
        return None
    with _lock:
        p = _proc
        if not p or p.poll() is not None or not p.stdin or not p.stdout:
            return None
        try:
            p.stdin.write(json.dumps({"op": op, **fields}) + "\n")
            p.stdin.flush()
            if not wait:
                return None
            ready, _, _ = select.select([p.stdout], [], [], timeout)
            if not ready:
                return None
            return json.loads(p.stdout.readline() or "null")
        except (OSError, ValueError):
            return None


def heard(text: str, bare: bool) -> bool:
    """Tell the helper what was said. bare=True → True when the words were
    only magic words (don't send). bare=False → True when something played."""
    if _stage is not None:
        return _heard_here(text, bare)
    # Usually answered in a millisecond; the longer leash is for the rare
    # moment the helper is busy rendering, so a bare magic word is still
    # recognised rather than sent on as a command.
    reply = _ask("heard", wait=True, timeout=2.5, text=text, bare=bare)
    if bare:
        return bool(reply and reply.get("bare"))
    return bool(reply and reply.get("played"))


def heard_late(text: str) -> bool:
    """The brain's corrected transcript, when the raw words played nothing —
    a name Whisper misheard and the vocabulary fixed ("Val"). Checked whether
    or not the command made anything. True when something played."""
    text = re.sub(r"^\s*\[[A-Z ]+ VIEW\]\s*", "", text or "")   # the words, not the view tag
    if not text.strip():
        return False
    if _stage is not None:
        return _heard_here(text, bare=False)
    reply = _ask("heard_late", wait=True, text=text)
    return bool(reply and reply.get("played"))


def open_settings() -> None:
    _ask("settings", wait=True)


def demo() -> None:
    if _stage is not None:
        import random

        from assistant.magic import words
        _stage.asked.emit([random.choice(words.catalog()["things"])["id"]])
        return
    _ask("demo", wait=True)


def festival_tick() -> None:
    """Once a minute while the calendar is in front (`main`); each greeting plays once a day."""
    from PyQt6.QtWidgets import QApplication
    if QApplication.activeWindow() is None:          # nobody would see it: it waits for them
        return
    if not _jewish_calendar():
        return
    out = shabbat_ends()
    if _stage is None:
        _ask("festival", wait=True, **({"out": out.timestamp()} if out else {}))
        return
    if out is None or clock.now().astimezone() < out or not on_here():
        return
    from assistant.magic import words
    today = clock.today().isoformat()
    try:
        with open(_settings_file(), encoding="utf-8") as f:
            kept = json.load(f)
    except (OSError, ValueError):
        kept = {}
    if kept.get("greeted") != today and _stage.greet(["fireworks"], words.NEW_WEEK):
        _keep({**kept, "greeted": today})


def _jewish_calendar() -> bool:
    """Settings ▸ Hebrew Calendar ▸ "Jewish calendar": off, no festival greets (Gil, 2026-12-26)."""
    from assistant import observance
    from assistant.config import load_config
    hc = load_config().hebrew_calendar
    return hc.show_holidays or hc.display_mode != "english" or observance.is_enabled()


def shabbat_ends() -> datetime.datetime | None:
    """Nightfall tonight when Shabbat ends with it; None on other days, and when a yom tov begins instead."""
    from assistant import observance
    from assistant.config import load_config
    today = clock.today()
    if not observance.is_shabbat(today) or not observance.is_enabled():
        return None
    israel = load_config().hebrew_calendar.israel_holidays
    return next((w.end for w in observance.holy_windows(today, today, israel=israel) if w.days[-1] == today), None)


def stop() -> None:
    _ask("quit")


# -- the loading screen (TASKS 48) --------------------------------------------

def wait_begin() -> str:
    """A command is in flight. One that runs past the loader's threshold shows
    the user's loading screen in the middle of the screen. Returns its id."""
    import uuid
    wid = uuid.uuid4().hex
    _ask("wait_begin", id=wid)
    return wid


def wait_end(wid: str | None) -> None:
    if wid:
        _ask("wait_end", id=wid)


def made(labels: list[str]) -> None:
    """What a command just made — its events' categories and to-dos' tags —
    for "Also for what gets made" (the helper decides, as the phone does)."""
    if labels:
        _ask("made", labels=list(labels))


def made_rows(rows: list[dict]) -> None:
    """The reply's `committed` rows ({"kind", "id"}) → their category or tags
    → `made`. On a daemon thread: it reads the database, and the caller is the
    voice pipeline, which must not wait on an Easter egg."""
    if _disabled() or not rows:
        return

    def work():
        try:
            from assistant.db import get_db
            db = get_db()
            labels: list[str] = []
            for r in rows:
                if r.get("kind") == "event":
                    e = db.get_event(int(r["id"]))
                    if e and e.get("category"):
                        labels.append(e["category"])
                elif r.get("kind") == "todo":
                    t = db.get_todo(int(r["id"]))
                    if t:
                        labels.extend(t.get("tags") or [])
            made(labels)
        except Exception as e:                   # noqa: BLE001 — best effort
            logger.debug("made: %s", e)

    threading.Thread(target=work, daemon=True, name="magic-words-made").start()


def loader_frames() -> dict | None:
    """The loader as a loop of frames the helper wrote for the HUD — which is a
    separate process and cannot talk to the helper — or None (off, never
    written, not a Mac). {"dir", "frames", "fps", "enabled", "caption"}."""
    if sys.platform != "darwin" or (_disabled() and not os.environ.get("MACALENDAR_MAGIC_WORDS")):
        return None
    try:
        with open(os.path.join(_store_dir(), "loader", "current.json"), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        return None
    if not info.get("enabled") or not os.path.isdir(info.get("dir", "")):
        return None
    return info
