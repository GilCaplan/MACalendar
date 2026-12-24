"""The brain's calendar sync: one function every trigger shares, and the loop.

Until 2026-09-24 the 15-minute sync was a QTimer in the calendar WINDOW, so
with the window closed — most of the day — nothing synced, and a phone asking
for "Sync now" had no way to ask. It lives in `assistant.api` now, the process
that is always up, and the GUI's button and the phone's both call `sync_now`
through the API.

One run at a time: a manual sync that arrives mid-cycle is told so rather than
running a second pull against the same rows.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter

from assistant.db import _utcnow_iso

logger = logging.getLogger(__name__)

THREAD_NAME = "calendar-sync"
_FIRST_DELAY_S = 45.0      # let the API finish booting (and ride out --reload restarts)

#: More changes than this in a day is something writing rows that did not change.
MANY_CHANGES = 10_000

_run_lock = threading.Lock()
_state: dict = {"running": False, "last_run": None}
_started = False
_start_lock = threading.Lock()


def _empty_results() -> dict:
    return {"ics_synced": 0, "ics_removed": 0,
            "outlook_pulled": 0, "outlook_pushed": 0,
            "google_pulled": 0, "google_pushed": 0, "google_removed": 0,
            "new": 0, "changed": 0, "errors": []}


def said(r: dict) -> str:
    """What a sync did, in words, for the log and the screens. The number of
    events looked at is not news: "441 pulled" read as 441 changes."""
    removed = r.get("ics_removed", 0) + r.get("google_removed", 0)
    sent = r.get("outlook_pushed", 0) + r.get("google_pushed", 0)
    parts = [f"{n} {word}" for n, word in ((r.get("new", 0), "new"), (r.get("changed", 0), "changed"),
                                           (removed, "removed"), (sent, "sent")) if n]
    if parts:
        return "Linked calendars: " + ", ".join(parts)
    looked = sum(r.get(k, 0) for k in ("ics_synced", "outlook_pulled", "google_pulled"))
    return f"Linked calendars: nothing changed ({looked} event{'' if looked == 1 else 's'} checked)"


def run_all(db, config) -> dict:
    """Refresh every connected source once: ICS links, Outlook, Google.
    Each provider's failure is recorded on its row and in `errors`; none stops
    the others, and nothing raises."""
    from assistant.calendar_sync.google_sync import sync_google
    from assistant.calendar_sync.ics_subscription import sync_all_ics_sources

    results, tally = _empty_results(), Counter()
    try:
        kept, removed, ics_errors = sync_all_ics_sources(db, tally)
        results["ics_synced"], results["ics_removed"] = kept, removed
        results["errors"].extend(ics_errors)
    except Exception as e:  # noqa: BLE001
        logger.exception("ICS refresh failed")
        results["errors"].append(f"ICS: {e}")

    try:
        from assistant.calendar_sync.outlook_sync import sync_outlook
        o = sync_outlook(db, config, tally)
        results["outlook_pulled"], results["outlook_pushed"] = o["pulled"], o["pushed"]
        if o["error"]:
            results["errors"].append(o["error"])
    except Exception as e:  # noqa: BLE001 — e.g. msal missing
        logger.exception("Outlook sync failed")
        results["errors"].append(f"Outlook sync: {e}")

    g = sync_google(db, config, tally=tally)
    results["google_pulled"], results["google_pushed"] = g["pulled"], g["pushed"]
    results["google_removed"] = g["removed"]
    if g["error"]:
        results["errors"].append(g["error"])
    results["new"], results["changed"] = tally["new"], tally["changed"]
    return results


def sync_now(db=None, config=None) -> dict:
    """Run one sync in THIS thread, unless one is already running.
    Returns the results, or {"busy": True} when another run holds the lock."""
    if not _run_lock.acquire(blocking=False):
        return {"busy": True}
    _state["running"] = True
    started = _utcnow_iso()
    try:
        if db is None:
            from assistant.db import get_db
            db = get_db()
        if config is None:
            from assistant.config import load_config
            config = load_config()
        results = run_all(db, config)
    except Exception as e:  # noqa: BLE001 — config unreadable, DB locked …
        logger.exception("Calendar sync failed")
        results = {**_empty_results(), "errors": [str(e)]}
    finally:
        _state["running"] = False
        _run_lock.release()
    _state["last_run"] = {"started": started, "finished": _utcnow_iso(), "results": results}
    if results.get("errors"):
        logger.warning("Calendar sync finished with errors: %s", "; ".join(results["errors"]))
    else:
        words = said(results)
        # a sync that found nothing new says so only at debug: 96 a day
        logger.log(logging.DEBUG if "nothing changed" in words else logging.INFO, "%s", words)
    return results


def sync_in_background() -> bool:
    """`sync_now` on a worker thread. False when a run is already going."""
    if _run_lock.locked():
        return False
    # the requester's calendar and sign-ins ride along into the worker
    from assistant import users as _users
    _users.thread(target=sync_now, daemon=True, name="calendar-sync-now").start()
    return True


def state() -> dict:
    return {"running": _state["running"], "last_run": _state["last_run"]}


def _has_sources() -> bool:
    from assistant.db import get_db
    return any(s["enabled"] for s in get_db().get_calendar_sources())


_tidied: dict[str, float] = {}


def _tidy_log(uid: str) -> None:
    """Once a day, drop what the change log has kept past its days. It was
    done only when another computer pushed a change, so with the Mac off the
    log only grew (2026-12-21: 328,000 rows)."""
    if time.monotonic() - _tidied.get(uid, float("-inf")) < 24 * 3600:
        return
    _tidied[uid] = time.monotonic()
    from assistant.db import get_db
    from assistant.sync import changelog, hub
    conn = changelog.connect(get_db().path)
    try:
        dropped = hub.trim(conn)
    finally:
        conn.close()
    if dropped:
        logger.log(logging.WARNING if dropped > MANY_CHANGES else logging.INFO,
                   "Dropped %d old or repeated entries from the list of changes other devices read", dropped)


def start_background() -> bool:
    """Start the periodic loop once per process; returns whether it did.

    Only `create_app()` calls this, and only when it starts its other
    background workers — never under the suite's no-warm-up flag, and never in
    the --reload watcher (which would sync a second time from the same Mac)."""
    global _started
    with _start_lock:
        if _started:
            return False
        _started = True

    def _loop() -> None:
        from assistant.config import load_config
        time.sleep(_FIRST_DELAY_S)
        while True:
            interval_min = 15
            try:
                cfg = load_config()      # re-read each tick: an edit needs no restart
                interval_min = max(1, int(cfg.calendar_sync.interval_minutes))
                # No connected source means no network call at all — the
                # default posture stays fully offline.
                # Each user's own connected calendars, into their own
                # calendar, with their own sign-ins (DEVQA Q65).
                from assistant import users as _users
                for uid in _users.each_user():
                    with _users.bind(uid):
                        # A replica takes the hub's imports; importing here too
                        # would book every external event twice.
                        if cfg.calendar_sync.enabled and not cfg.sync.hub and _has_sources():
                            sync_now(config=cfg)
                        if not cfg.sync.hub:
                            _tidy_log(uid)
            except Exception as e:  # noqa: BLE001 — the loop must outlive any one failure
                logger.warning("Calendar sync loop error: %s", e)
            time.sleep(interval_min * 60)

    threading.Thread(target=_loop, daemon=True, name=THREAD_NAME).start()
    logger.info("Calendar sync loop started")
    return True
