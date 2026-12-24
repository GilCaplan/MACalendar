"""Read-only calendar subscriptions via ICS/webcal links.

Any calendar provider (Gmail, Outlook.com, iCloud, Yahoo, ...) hands out a
private "secret address" ICS/webcal URL for a calendar — subscribing to one
needs zero OAuth setup. These feeds are read-only by construction: there is
no write endpoint behind a webcal link, so events synced from one are never
editable in the app. A refresh re-fetches the whole feed, upserts by the
VEVENT UID, and removes local copies of anything no longer present upstream.
"""

from __future__ import annotations

import datetime
import logging
import re
import urllib.parse
from collections import Counter

import requests

from assistant.calendar_sync import repeats
from assistant.calendar_ui.importer import parse_ics_bytes
from assistant.db import CalendarDB, _utcnow_iso

logger = logging.getLogger(__name__)


_GOOGLE_ID = re.compile(r"[A-Za-z0-9._%+\-]+(?:@|%40)(?:group\.calendar\.google\.com|gmail\.com|googlemail\.com)",
                        re.I)


def normalize_calendar_link(text: str) -> str:
    """Whatever a person pastes to share a calendar, as the feed to subscribe to.

    Gil, 2026-12-13: a shared team calendar came as an EMBED link, an iframe
    and a bare calendar id, and "Add link" wanted none of them — only the
    iCal address, which is the one thing people do not copy. So the box takes
    all of these and finds the calendar in them:

    - an `.ics` / `webcal://` address — kept, as https;
    - a Google embed or embedhelper link, or the whole `<iframe …>` code —
      the calendar id is in its `src=`;
    - a bare calendar id (`…@group.calendar.google.com`, or an address).

    A Google calendar becomes its PUBLIC iCal address, which works only when
    the calendar is shared publicly; a private one needs its secret address
    (or the two-way Google connection), and the refresh says so when Google
    answers 404. Anything unrecognised comes back unchanged, so a feed from
    another provider is never mangled."""
    raw = (text or "").strip()
    if raw.startswith("webcal://"):
        return "https://" + raw[len("webcal://"):]
    if ".ics" in raw.lower() or "/ical/" in raw.lower():
        return raw
    cal_id = ""
    src = re.search(r"[?&;]src=([^&\"'\s>]+)", raw)      # an embed link or iframe
    if src:
        cal_id = urllib.parse.unquote(src.group(1)).strip()
    else:                                                # a bare id or address
        bare = _GOOGLE_ID.search(raw)
        if bare:
            cal_id = urllib.parse.unquote(bare.group(0)).strip()
    if "@" in cal_id:
        return ("https://calendar.google.com/calendar/ical/"
                f"{urllib.parse.quote(cal_id, safe='')}/public/basic.ics")
    return raw


def _normalize_url(url: str) -> str:
    """webcal:// links point at the same feed as https://; a shared-calendar
    link of any kind becomes its feed (see `normalize_calendar_link`)."""
    return normalize_calendar_link(url)


def fetch_ics(url: str) -> bytes:
    resp = requests.get(_normalize_url(url), timeout=30, headers={"User-Agent": "MACalendar/1.0"})
    resp.raise_for_status()
    if b"BEGIN:VCALENDAR" not in resp.content or b"END:VCALENDAR" not in resp.content:
        # a sign-in page or half a download: read as a calendar, it is one with no events
        raise ValueError("the link did not send a whole calendar; nothing was changed")
    return resp.content


def sync_ics_source(db: CalendarDB, source: dict, tally: Counter | None = None) -> tuple[int, int]:
    """Refresh one ICS subscription. Returns (kept, removed).

    *source* is a `calendar_sources` row dict (kind == 'ics_url'). "kept" is
    every event currently in the feed; `tally` counts what became of each
    ("new", "changed", "same", "hidden").
    """
    external_source = f"ics:{source['id']}"
    raw = fetch_ics(source["url"])
    today = datetime.date.today()
    events = parse_ics_bytes(raw, repeats_from=today)

    # One id, one event: a feed that lists an id twice would otherwise write
    # the row back and forth on every sync. The last one wins, as it always has.
    by_id = {ev.get("external_id") or f"{ev['title']}|{ev['date']}|{ev['start_time']}": ev for ev in events}
    by_uid = {uid.rsplit("|", 1)[0] for uid in by_id}
    for uid, ev in by_id.items():
        if source.get("color"):
            ev = {**ev, "color": source["color"]}
        said = db.save_external_event(external_source, uid, ev)[1]
        if tally is not None:
            tally[said] += 1

    # a date of a repeating event that is only too long ago now stays
    past = [i for i in db.linked_ids_before(external_source, repeats.window(today)[0].isoformat())
            if "|" in i and i.rsplit("|", 1)[0] in by_uid]
    removed = db.delete_events_not_in(external_source, [*by_id, *past])
    return len(by_id), removed


def sync_all_ics_sources(db: CalendarDB, tally: Counter | None = None) -> tuple[int, int, list[str]]:
    """Refresh every enabled ICS subscription. Returns (added_or_updated, removed, errors)."""
    total_kept = 0
    total_removed = 0
    errors: list[str] = []
    for source in db.get_calendar_sources():
        if source["kind"] != "ics_url" or not source["enabled"]:
            continue
        try:
            kept, removed = sync_ics_source(db, source, tally)
            total_kept += kept
            total_removed += removed
            db.update_calendar_source(source["id"], last_synced=_utcnow_iso(), last_error="")
        except Exception as e:
            logger.exception("ICS subscription refresh failed for source %s", source["id"])
            message = f"{source.get('label') or source['url']}: {e}"
            errors.append(message)
            db.update_calendar_source(source["id"], last_error=message)
    return total_kept, total_removed, errors
