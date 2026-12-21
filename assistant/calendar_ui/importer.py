"""ICS file importer and macOS Calendar scanner.

Public API
----------
parse_ics(path) -> list[dict]
    Parse a .ics / .ical file; return a list of event dicts matching the
    schema used by CalendarDB.create_event_from_dict().

scan_macos_calendar() -> list[dict]
    Read events directly from the macOS Calendar SQLite store
    (~/.local/share/... or ~/Library/Calendars). Returns the same dict
    schema.  Falls back to an empty list if the DB cannot be opened.

import_events(db, events) -> tuple[int, int]
    Bulk-insert a list of event dicts into *db*, skipping duplicates
    (same title, ignoring case and spacing, + date + start_time).
    Returns (inserted, skipped).
"""

from __future__ import annotations

import datetime
import logging
import os
import re
import sqlite3

from assistant.calendar_ui import styles as _styles  # the accent, read when drawn

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MACOS_CALENDAR_DB = os.path.expanduser(
    "~/Library/Calendars/Calendar Cache"
)

# Fallback search root when the primary path doesn't exist
_FALLBACK_CALENDAR_ROOT = os.path.expanduser("~/Library/Calendars")


def _normalize_dt(value: str, params: str = "") -> tuple[str | None, str | None, str | None]:
    """Parse an iCal DATE or DATETIME value.

    Returns (date_str, start_time_str, end_time_str) where the last two
    may be None for all-day events.  Everything becomes the time on the clock
    here: UTC, and a zone named in `params` (";TZID=Europe/Paris") that this
    computer knows. A zone it does not know is taken as the time here.
    """
    value = value.strip()

    # All-day: YYYYMMDD
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", value)
    if m:
        date_str = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        return date_str, None, None

    # Date-time: YYYYMMDDTHHMMSS[Z]
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z?)", value)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hour, minute, second = int(m.group(4)), int(m.group(5)), int(m.group(6))
        utc = m.group(7) == "Z"
        dt = datetime.datetime(year, month, day, hour, minute, second)
        if utc:
            # Convert UTC → local naive
            ts = dt.replace(tzinfo=datetime.UTC).timestamp()
            dt = datetime.datetime.fromtimestamp(ts)
        else:
            from assistant.calendar_sync import repeats
            dt = repeats.local(dt, "time", repeats.zone(params))
        date_str = dt.strftime("%Y-%m-%d")
        time_str = dt.strftime("%H:%M")
        return date_str, time_str, None

    return None, None, None


# ---------------------------------------------------------------------------
# ICS parser  (no external deps — stdlib only)
# ---------------------------------------------------------------------------

def parse_ics(path: str) -> list[dict]:
    """Parse an ICS/iCal file and return a list of event dicts.

    Handles CRLF and LF line endings, folded lines (RFC 5545 §3.1), and
    the most common VEVENT properties.
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    return parse_ics_bytes(raw)


def parse_ics_bytes(raw: bytes, repeats_from: datetime.date | None = None) -> list[dict]:
    """Parse raw ICS/iCal bytes (e.g. fetched from a subscription URL). With
    `repeats_from` (today) a repeating event is every date it falls on around
    then, not only its first (calendar_sync/repeats.py)."""
    raws = _vevents(raw)
    if repeats_from is not None:
        from assistant.calendar_sync import repeats
        raws = repeats.entries(raws, repeats_from)
    return [ev for ev in map(_build_event_dict, raws) if ev]


def _vevents(raw: bytes) -> list[dict]:
    """Each VEVENT as {name: (value, parameters)}."""
    # Unfold RFC 5545 folded lines (CRLF / CR / LF + SPACE|TAB)
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"\r\n[ \t]|\r[ \t]|\n[ \t]", "", text)
    lines = re.split(r"\r\n|\r|\n", text)

    events: list[dict] = []
    current: dict | None = None

    for line in lines:
        if line.upper() == "BEGIN:VEVENT":
            current = {}
        elif line.upper() == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
        elif current is not None and ":" in line:
            # Split on first ":"
            key_part, _, wren = line.partition(":")
            # key_part may contain params: DTSTART;TZID=America/New_York
            key = key_part.split(";")[0].upper()
            params_raw = key_part[len(key):]  # everything after key name
            current[key] = (wren.strip(), params_raw)
            if key == "EXDATE":                      # may come once for every date
                current.setdefault("EXDATE*", []).append((wren.strip(), params_raw))

    return events


def _build_event_dict(raw: dict) -> dict | None:
    """Convert a raw VEVENT property map to a CalendarDB-compatible dict."""

    def get(key: str) -> tuple[str, str]:
        return raw.get(key, ("", ""))

    title = get("SUMMARY")[0].replace("\\n", "\n").replace("\\,", ",")
    if not title:
        return None

    description = get("DESCRIPTION")[0].replace("\\n", "\n").replace("\\,", ",")
    location = get("LOCATION")[0].replace("\\,", ",")

    # DTSTART
    date_str, start_time, _ = _normalize_dt(*get("DTSTART"))
    if not date_str:
        return None  # Can't parse date — skip

    # DTEND
    _, end_time, _ = _normalize_dt(*get("DTEND"))

    # All-day event: use 00:00 – 23:59
    if not start_time:
        start_time = "00:00"
    if not end_time:
        end_time = "23:59"

    # One date of a repeating event that was changed on its own shares the
    # series' UID; its RECURRENCE-ID says which date it stands for. Under the
    # UID alone they overwrote each other, and only the last was ever kept.
    uid, which = get("UID")[0], get("RECURRENCE-ID")[0]
    if uid and which:
        uid = f"{uid}|{which}"

    return {
        "title": title,
        "date": date_str,
        "start_time": start_time,
        "end_time": end_time,
        "location": location,
        "description": description,
        "attendees": "",
        "color": _styles.BLUE,
        "external_id": uid,
    }


# ---------------------------------------------------------------------------
# macOS Calendar scanner
# ---------------------------------------------------------------------------

def scan_macos_calendar() -> list[dict]:
    """Read events from the macOS Calendar local SQLite database.

    macOS Calendar stores a *Calendar Cache* SQLite file under
    ~/Library/Calendars/.  The schema varies slightly across OS versions;
    we handle the two most common schemas:

      - macOS 12+ (Monterey/Ventura/Sonoma): CalendarStore table
      - Older layout: individual .ics blobs inside calendar package dirs

    Falls back to ICS scanning of ~/Library/Calendars/**/*.ics if the
    primary SQLite path is unavailable.
    """
    # ── Try the primary SQLite cache ──────────────────────────────────────
    db_path = _MACOS_CALENDAR_DB
    if os.path.isfile(db_path):
        events = _read_calendar_cache_db(db_path)
        if events is not None:
            return events

    # ── Fallback: walk ~/Library/Calendars for .ics files ─────────────────
    return _scan_ics_tree(_FALLBACK_CALENDAR_ROOT)


def _read_calendar_cache_db(path: str) -> list[dict] | None:
    """Attempt to read CalendarItem rows from the macOS Calendar Cache DB."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except Exception:
        return None

    events: list[dict] = []
    try:
        # Try the modern schema (Monterey+). Table and column names vary;
        # we try a few known layouts.
        rows = None
        for attempt in (
            # macOS ≥ 13 layout
            """
            SELECT
                ci.summary      AS title,
                ci.startDate    AS start_epoch,
                ci.endDate      AS end_epoch,
                ci.location     AS location,
                ci.notes        AS description
            FROM CalendarItem ci
            WHERE ci.summary IS NOT NULL AND ci.summary != ''
            ORDER BY ci.startDate
            """,
            # Older layout (CalendarMD prefix)
            """
            SELECT
                summary         AS title,
                startDate       AS start_epoch,
                endDate         AS end_epoch,
                location        AS location,
                notes           AS description
            FROM Event
            WHERE summary IS NOT NULL AND summary != ''
            ORDER BY startDate
            """,
        ):
            try:
                rows = conn.execute(attempt).fetchall()
                break
            except sqlite3.OperationalError:
                continue

        if rows is None:
            return None

        ref = datetime.datetime(2001, 1, 1)  # Apple epoch
        for row in rows:
            try:
                title = str(row["title"]).strip()
                if not title:
                    continue
                start_dt = ref + datetime.timedelta(seconds=float(row["start_epoch"] or 0))
                end_dt = ref + datetime.timedelta(seconds=float(row["end_epoch"] or 0))
                events.append({
                    "title": title,
                    "date": start_dt.strftime("%Y-%m-%d"),
                    "start_time": start_dt.strftime("%H:%M"),
                    "end_time": end_dt.strftime("%H:%M"),
                    "location": str(row["location"] or ""),
                    "description": str(row["description"] or ""),
                    "attendees": "",
                    "color": _styles.BLUE,
                })
            except Exception:
                continue

    except Exception:
        return None
    finally:
        conn.close()

    return events


def _scan_ics_tree(root: str) -> list[dict]:
    """Recursively find and parse all .ics files under *root*."""
    events: list[dict] = []
    if not os.path.isdir(root):
        return events
    for dirpath, _dirs, files in os.walk(root):
        for fname in files:
            if fname.lower().endswith((".ics", ".ical")):
                try:
                    events.extend(parse_ics(os.path.join(dirpath, fname)))
                except Exception:
                    pass
    return events


# ---------------------------------------------------------------------------
# Bulk importer (deduplication)
# ---------------------------------------------------------------------------

def import_events(db, events: list[dict]) -> tuple[int, int]:
    """Insert *events* into *db*, skipping duplicates.

    Duplicate detection: the bulk rule (`db/duplicates.py`, Gil 2026-12-01):
    the same title ignoring capitals and spacing, on the same day, at the
    same start time.

    Returns
    -------
    (inserted, skipped) counts.
    """
    # Build in-memory set of existing keys
    from assistant.db.duplicates import event_key
    existing: set = set()
    try:
        existing = {event_key(*k) for k in db.event_keys()}
    except Exception:
        logger.debug("Could not read existing events before import", exc_info=True)

    inserted = 0
    skipped = 0
    for ev in events:
        key = event_key(ev.get("title", ""), ev.get("date", ""), ev.get("start_time", ""))
        if key in existing:
            skipped += 1
            continue
        try:
            db.create_event_from_dict(ev)
            existing.add(key)
            inserted += 1
        except Exception:
            skipped += 1

    return inserted, skipped
