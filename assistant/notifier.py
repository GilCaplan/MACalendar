"""Best-effort notification banners on this computer.

Since 2026-09-11 the notification this sends is THE DAY PANEL: one summary of
today's events and tasks, at `notifications.digest_time`, on or off. The
per-event "starting soon" banners below still work and are still tested, but
`notifications.pre_event` ships false — Gil asked for the panel "and not when
something is about to pop up".

Policy vs. delivery: `assistant/notify.py` decides WHEN a reminder should
fire (`notify_at`) and why it must not (`notify_suppressed_reason`); this
module only delivers. The API process runs one daemon thread (started from
`create_app`, right next to the pending-retry loop and gated by the same
`MACALENDAR_NO_WARMUP` check) that wakes every `interval` seconds, re-reads
the config — so a notifications edit takes effect on the API's `--reload`
restart without touching this loop — and considers today's and tomorrow's
events, a horizon that covers any lead up to 24 hours.

Delivery is strictly local: on a Mac an `osascript` banner and, optionally,
`say`; elsewhere (the PC hub, Linux) a desktop notification through
`notify-send`, and no speech — `say` is macOS's and there is no stand-in yet.
Until 2026-11-30 the Mac's commands were the only ones, so the PC hub's day
panel failed every morning on "No such file or directory: 'osascript'".
No sockets — the offline rule (`tests/unit/test_offline.py`) applies to
this module verbatim. The re-fire guard is the DB's `reminder_log` table
(UNIQUE on event_id + fires_at): the API restarts on every source edit
under `--reload`, so an in-memory fired-set would re-fire constantly.

The phone is the reliable ringer; this thread is a convenience while the
Mac stack happens to be up. Nothing may raise out of the loop.
"""
from __future__ import annotations

import datetime
import html
import logging
import platform
import shutil
import subprocess
import threading
import time

from assistant.notify import notify_verdict, split_linked

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _applescript(s: str) -> str:
    """Escape for interpolation inside an AppleScript double-quoted string.

    The command runs argv-style (no shell involved), so backslash and the
    double quote are the only metacharacters; newlines become spaces so a
    multi-line description can never break the literal."""
    return (str(s).replace("\\", "\\\\").replace('"', '\\"')
            .replace("\n", " ").replace("\r", " "))


def _system() -> str:
    """Which computer this is ("Darwin", "Linux", ...); tests pin it."""
    return platform.system()


_said_once: set[str] = set()


def _once(key: str, message: str) -> None:
    """Say a standing fact about this computer once per process, not per tick."""
    if key not in _said_once:
        _said_once.add(key)
        logger.info(message)


def _banner(title: str, body: str, sound: bool) -> None:
    """One desktop notification on THIS computer. Never raises.

    Mac: AppleScript's banner, text escaped into the literal (argv-style, no
    shell). Elsewhere: `notify-send`, the text as arguments after `--` (so a
    title starting with "-" is never an option) and the body's markup
    escaped, because the freedesktop body IS markup and a shared calendar's
    title must not become a link."""
    if _system() == "Darwin":
        script = (f'display notification "{_applescript(body)}" '
                  f'with title "{_applescript(title)}"')
        if sound:
            script += ' sound name "Glass"'
        cmd = ["osascript", "-e", script]
    else:
        if shutil.which("notify-send") is None:
            _once("banner", "notifier: this computer has no notify-send, so no banners")
            return
        cmd = ["notify-send", "--app-name=MACalendar"]
        if sound:
            cmd.append("--hint=string:sound-name:message-new-instant")
        cmd += ["--", str(title), html.escape(str(body), quote=False)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=10)
    except Exception as exc:
        logger.warning("notifier: banner failed: %s", exc)


def _say(text: str, voice: str) -> None:
    """Speak `text` with macOS's `say`; silent elsewhere. Never raises."""
    if _system() != "Darwin":
        _once("say", "notifier: speaking needs macOS's `say`; skipped on this computer")
        return
    try:
        # argv-style, so the text can never read as a flag of `say` itself
        subprocess.run(["say", "-v", voice, text], capture_output=True, timeout=60)
    except Exception as exc:
        logger.warning("notifier: say failed: %s", exc)


def _event_start(event: dict) -> datetime.datetime | None:
    """The event's start as a naive local datetime, or None if unparseable
    (same parse notify_verdict uses, so the two never disagree)."""
    try:
        return datetime.datetime.combine(
            datetime.date.fromisoformat(event["date"]),
            datetime.time(*[int(x) for x in str(event["start_time"]).split(":")[:2]]))
    except (KeyError, ValueError, TypeError):
        return None


def _body(event: dict, minutes: int, late: bool) -> str:
    """Banner body: 'in 15 min · 18:30 · Clinic' (pieces present only when
    the event has them); a caught-up late banner is prefixed so it reads as
    what it is."""
    parts = [f"in {minutes} min"]
    if event.get("start_time"):
        parts.append(str(event["start_time"])[:5])
    if event.get("location"):
        parts.append(str(event["location"]))
    body = " · ".join(parts)
    return f"starting soon — {body}" if late else body


def _deliver(title: str, body: str, cfg, tts_voice: str, minutes: int) -> None:
    """Local-only delivery: a banner, optionally spoken. Failures are logged,
    never raised — a banner is a nicety, not a duty."""
    _banner(title, body, bool(getattr(cfg, "sound", False)))
    if getattr(cfg, "speak", False):
        _say(f"Heads up — {title} in {minutes} minutes.", tts_voice)


def _publish_trace(action: str, event: dict, reason: str | None = None) -> None:
    """One finished bus run in the shape the HUD already renders: a single
    TraceStep-shaped step (stage/title/detail/ms/at_ms/ok, extras under
    "data") plus a result message. Suppression is announced, never silent —
    the notify policy's own rule."""
    try:
        from assistant import trace_bus
        name = event.get("title") or ""
        data: dict = {"action": action, "event_id": event.get("id")}
        if reason:
            data["reason"] = reason
        step = {"stage": "notify",
                "title": "Reminder fired" if action == "fired" else "Reminder suppressed",
                "detail": name, "ms": 0, "at_ms": 0, "ok": True, "data": data}
        msg = (f'Reminder fired for "{name}"' if action == "fired"
               else f'Reminder for "{name}" suppressed ({reason})')
        trace_bus.publish("mac", [step], {"message": msg})
    except Exception:                            # pragma: no cover - best effort
        pass


# --------------------------------------------------------------------------
# One tick — the clock arrives as arguments so tests drive it synchronously
# --------------------------------------------------------------------------

def _consider(db, cfg, event: dict, now: datetime.datetime,
              last: datetime.datetime, *, tts_voice: str,
              interval: float) -> None:
    at_iso, reason = notify_verdict(event, cfg)

    if reason is not None:
        # Suppressed (Shabbat / yom tov / clamped past start). There is no
        # fire time, so the ONCE-per-event key is the event's own start;
        # log_reminder's UNIQUE row is the dedupe across ticks and restarts.
        start = _event_start(event)
        if start is None:
            return
        key = start.isoformat(timespec="minutes")
        if db.log_reminder(event["id"], key, "suppressed"):
            _publish_trace("suppressed", event, reason=reason)
        return

    if not at_iso:
        return                                  # no reminder configured
    at = datetime.datetime.fromisoformat(at_iso)
    if not (last < at <= now):
        return                                  # not due in this window
    start = _event_start(event)
    if start is None:
        return

    late = (now - at).total_seconds() > interval
    if late:
        # A wake from sleep or an API restart, not a normal tick. Catch up
        # only while the banner is still useful: recent enough, and the
        # event has not already started. Otherwise record the miss —
        # silently, but through log_reminder so it is recorded exactly once.
        catch_up = int(getattr(cfg, "catch_up_minutes", 0) or 0)
        if (now - at) > datetime.timedelta(minutes=catch_up) or now >= start:
            if db.log_reminder(event["id"], at_iso, "missed"):
                logger.debug("notifier: missed reminder for event %s (due %s)",
                             event.get("id"), at_iso)
            return

    if not db.log_reminder(event["id"], at_iso, "fired"):
        return                                  # already delivered (e.g. pre-restart)

    minutes = max(0, int(round((start - now).total_seconds() / 60)))
    _deliver(event.get("title") or "Event", _body(event, minutes, late),
             cfg, tts_voice, minutes)
    _publish_trace("fired", event)



# --------------------------------------------------------------------------
# THE DAY PANEL
# --------------------------------------------------------------------------

#: `reminder_log` is keyed (event_id, fires_at) and UNIQUE on the pair, which
#: is exactly the once-per-day guard the panel needs — so it reuses the table
#: rather than adding one. Event ids are positive autoincrement rowids, so a
#: negative sentinel can never collide with a real event.
DIGEST_KEY = -1


def _consider_digest(db, cfg, now: datetime.datetime, last: datetime.datetime,
                     *, tts_voice: str, interval: float) -> None:
    """Fire today's panel if it came due in (last, now]. Never raises.

    Deliberately NOT caught up the way a pre-event reminder is. A reminder
    that arrives late is still about something that has not happened yet; a
    summary of the day that arrives at 4pm is just noise, and the whole point
    of this change was less noise. It is recorded as missed and the day moves
    on.
    """
    from assistant import notify as _notify

    at_iso, reason = _notify.digest_verdict(now.date(), cfg)
    if reason is not None:
        if db.log_reminder(DIGEST_KEY, f"digest:{now.date().isoformat()}",
                           "suppressed"):
            logger.info("notifier: day panel held (%s)", reason)
        return
    if not at_iso:
        return
    at = datetime.datetime.fromisoformat(at_iso)
    if not (last < at <= now):
        return

    catch_up = int(getattr(cfg, "catch_up_minutes", 0) or 0)
    if (now - at) > datetime.timedelta(minutes=catch_up):
        if db.log_reminder(DIGEST_KEY, at_iso, "missed"):
            logger.debug("notifier: day panel missed (due %s)", at_iso)
        return

    if not db.log_reminder(DIGEST_KEY, at_iso, "fired"):
        return                                  # already delivered today

    from assistant.users import sharing as _sharing
    panel = _notify.build_digest(now.date(), cfg, _sharing.digest_reader(db),
                                 _sharing.digest_shared(now.date(), cfg))
    _deliver_digest(panel, cfg, tts_voice)


def _deliver_digest(panel: dict, cfg, tts_voice: str) -> None:
    """The same local-only delivery as a reminder, with the SERVER's wording.

    `panel["title"]`/`["body"]` come from `notify.build_digest`, so this
    banner and the phone's notification read identically — the point of
    putting the wording in the policy module rather than in each client.
    """
    body = panel.get("body") or "Nothing on."
    title = panel.get("title") or "Today"
    _banner(title, body, bool(getattr(cfg, "sound", False)))
    if getattr(cfg, "speak", False):
        _say(title + ". " + body.replace("\n", ". "), tts_voice)


def _tick(db, cfg, now: datetime.datetime, last: datetime.datetime, *,
          tts_voice: str = "Samantha", interval: float = 30.0) -> None:
    """One pass: the day panel, then (only if `pre_event` is on) the per-event
    reminders — fire what came due in (last, now], catch up or record what a
    sleep/restart missed, and log each suppressed one once. Never raises."""
    if not getattr(cfg, "enabled", True):
        return

    # The day panel first: it is the notification this app actually sends now.
    try:
        _consider_digest(db, cfg, now, last, tts_voice=tts_voice,
                         interval=interval)
    except Exception as exc:
        logger.warning("notifier: day panel failed: %s", exc)

    if not getattr(cfg, "pre_event", False):
        return          # dormant by default — see NotificationsConfig.pre_event
    try:
        events = (db.get_events_for_day(now.date())
                  + db.get_events_for_day(now.date() + datetime.timedelta(days=1)))
    except Exception as exc:
        logger.warning("notifier: could not read events: %s", exc)
        return
    # A calendar linked by its address is somebody else's too: the same switch.
    events, theirs = split_linked(events, db)
    if getattr(cfg, "shared_reminders", False) or getattr(cfg, "shared_with_mine", False):
        events += [dict(e, title=f"{e.get('title') or ''} · {e['owner_name']}" if e["owner_name"]
                        else e.get("title")) for e in theirs]
    # What people share with this person, when `shared_reminders` is on (Gil,
    # 2026-12-20): their own group, so the banner says whose. Ids come
    # namespaced per owner, so `reminder_log` keeps them apart from one's own.
    try:
        from assistant.users import sharing as _sharing
        days = (now.date(), now.date() + datetime.timedelta(days=1))
        events += [dict(e, title=f"{e.get('title') or ''} · {e['owner_name']}"
                        if e.get("owner_name") else e.get("title"))
                   for e in _sharing.shared_rows(
                       "reminders", cfg,
                       lambda d: [x for day in days for x in (d.get_events_for_day(day) or [])])]
    except Exception as exc:
        logger.warning("notifier: could not read shared events: %s", exc)
    for event in events:
        try:
            _consider(db, cfg, event, now, last,
                      tts_voice=tts_voice, interval=interval)
        except Exception as exc:
            logger.warning("notifier: event %s failed: %s", event.get("id"), exc)


# --------------------------------------------------------------------------
# The daemon
# --------------------------------------------------------------------------

def mac_user() -> tuple[str | None, bool]:
    """(whose banners, whether to show any) for the Mac's notifier: the user
    signed in at the Mac; with nobody signed in, the admin while sign-in is not
    required, else nobody — silent. Before users: (None, True), as always."""
    from assistant.users import local_session, registry
    if not registry.exists():
        return None, True
    uid = local_session.current_user() or registry.implicit_user()
    return uid, uid is not None


def start_notifier_loop(interval: float = 30.0) -> None:
    """Daemon: deliver the day panel (and any due reminders) as banners.

    Mirrors start_pending_retry_loop: sleep first, re-read config every tick
    (an edit lands on the API's --reload restart), catch-all so nothing
    escapes. `last` starts a day back so reminders that came due while the
    API was down (a --reload restart, a closed lid) are reconsidered exactly
    once — reminder_log skips what already fired, and the catch-up policy
    fires or records `missed` for what did not.
    """
    def _loop() -> None:
        from assistant.config import load_config
        from assistant.db import get_db
        last = datetime.datetime.now() - datetime.timedelta(days=1)
        while True:
            time.sleep(interval)
            now = datetime.datetime.now()
            try:
                cfg = load_config()
                ncfg = cfg.notifications
                if not ncfg.enabled:
                    last = now
                    continue
                # The Mac's banners are for whoever is signed in AT the Mac
                # (DEVQA Q65). With users and nobody signed in: silent — unless
                # sign-in is not required yet, when the Mac acts as the admin.
                from assistant import users as _users
                uid, speak = mac_user()
                if not speak:
                    last = now
                    continue
                with _users.bind(uid):
                    _tick(get_db(), ncfg, now, last,
                          tts_voice=cfg.tts.voice, interval=interval)
                last = now
            except Exception as exc:
                # Keep `last` where it was: when the fault clears, the wider
                # window replays what this tick should have handled, and the
                # reminder_log keeps the replay from double-firing.
                logger.warning("notifier: tick failed: %s", exc)
    threading.Thread(target=_loop, daemon=True, name="notifier").start()
