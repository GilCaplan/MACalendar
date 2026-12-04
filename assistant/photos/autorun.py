"""Photo Finder keeps itself up to date, behind the scenes (Gil, 2026-12-03:
"I don't want to press sync, I want it to be done behind the scenes").

One thread in the API process, per user in turn:

1. **Read new photos** in every granted folder (`indexer.run`: unchanged
   files are skipped, so a pass over a library that did not change is quick).
2. **Look inside** what is new: faces (`people.run`) and object vectors
   (`objects.run`, added to the FAISS index as they are made).

It runs every `photos.refresh_minutes` (config, 0 = never on a timer), and at
once when something arrives: photos a phone sent, a folder just added
(`kick()`). Pausing Photo Finder pauses it; nothing is read from a source
that was not granted. Started only by `create_app()` with its other workers,
never under the test suite and never in the --reload watcher.
"""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger(__name__)
THREAD_NAME = "photos-autorun"
FIRST_DELAY_S = 60

_wake = threading.Event()
_start_lock = threading.Lock()
_started = False


def kick() -> None:
    """Something arrived: run a pass soon (a no-op when the loop is not running)."""
    _wake.set()


def one_pass() -> dict:
    """Read and look inside, for every user whose Photo Finder is on."""
    from assistant import users as _users
    from assistant.photos import consent, faces, indexer, objects, people
    from assistant.photos.store import PhotoStore
    done = {}
    for uid in _users.each_user():
        with _users.bind(uid):
            store = PhotoStore()
            if consent.paused(store) or not store.sources():
                continue
            got = {"read": indexer.run(store)}
            if faces.available():
                got["faces"] = people.run(store)
            if objects.available():
                got["objects"] = objects.run(store)
            from assistant.photos import clip
            if clip.available():
                got["words"] = clip.run(store)
            done[uid] = got
    return done


def start_background() -> bool:
    """Start the loop once per process; returns whether it did."""
    global _started
    with _start_lock:
        if _started:
            return False
        _started = True

    def _loop() -> None:
        from assistant.config import load_config
        _wake.wait(FIRST_DELAY_S)
        while True:
            _wake.clear()
            minutes = 60
            try:
                minutes = max(0, int(load_config().photos.refresh_minutes))
                one_pass()
            except Exception as e:  # noqa: BLE001 - the loop must outlive any one failure
                logger.warning("Photo Finder refresh error: %s", e)
            _wake.wait(minutes * 60 if minutes else None)

    threading.Thread(target=_loop, daemon=True, name=THREAD_NAME).start()
    logger.info("Photo Finder refresh loop started")
    return True
