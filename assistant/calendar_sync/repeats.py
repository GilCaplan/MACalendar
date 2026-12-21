"""The dates of a repeating event in a linked calendar.

A feed lists a repeating event once: its first date, a rule (RRULE), the dates
taken out (EXDATE), and a separate entry for each date that was changed on its
own (RECURRENCE-ID). Until 2026-12-21 only the first date was read, so a weekly
class was on the calendar once.

Each date becomes an event of its own, from two months back to a year ahead,
under the id its own changed entry would have (`UID|date`). So a date somebody
changes later is the same event here, and keeps your edits to it. The first date
keeps the plain UID, as it always had.
"""

from __future__ import annotations

import datetime as _dt
import logging
import re
import zoneinfo

from dateutil.rrule import rruleset, rrulestr

log = logging.getLogger(__name__)

BACK_MONTHS = 2
AHEAD_DAYS = 366
#: dates one event may have in the window: a daily one has about 430
MOST = 500


def window(today: _dt.date) -> tuple[_dt.date, _dt.date]:
    """From the first of the month two months back, so it moves once a month."""
    months = today.year * 12 + today.month - 1 - BACK_MONTHS
    return _dt.date(months // 12, months % 12 + 1, 1), today + _dt.timedelta(days=AHEAD_DAYS)


def zone(params: str) -> _dt.tzinfo | None:
    """The time zone a value names. None, for the clock on the wall here, when
    it names none or one this computer does not know ("Customized Time Zone")."""
    m = re.search(r'TZID="?([^";:]+)', params or "", re.I)
    try:
        return zoneinfo.ZoneInfo(m.group(1).strip()) if m else None
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return None


def read(value: str) -> tuple[_dt.datetime, str] | None:
    """An iCal date or time as written, and what it is: "day", "utc" or "time"."""
    m = re.fullmatch(r"(\d{8})(?:T(\d{6})(Z?))?", value.strip())
    if not m:
        return None
    try:
        at = _dt.datetime.strptime(m.group(1) + (m.group(2) or "000000"), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return at, "day" if not m.group(2) else "utc" if m.group(3) else "time"


def local(at: _dt.datetime, kind: str, tz: _dt.tzinfo | None) -> _dt.datetime:
    """A time as the clock here shows it."""
    tz = _dt.UTC if kind == "utc" else tz
    return at if kind == "day" or tz is None else at.replace(tzinfo=tz).astimezone().replace(tzinfo=None)


def _listed(raw: dict, key: str) -> list[_dt.datetime]:
    """Every date of a line that may come many times, with many dates on each."""
    out = []
    for value, params in raw.get(key + "*", []):
        for one in value.split(","):
            if got := read(one):
                out.append(local(*got, zone(params)))
    return out


def _until(rule: str, kind: str, tz: _dt.tzinfo | None) -> str:
    """The rule with its end on the event's own clock. An end that is a day
    alone counts that whole day."""
    def there(m: re.Match) -> str:
        got = read(m.group(1))
        if not got:
            return m.group(0)
        at, said = got
        if said == "day":
            at = at.replace(hour=23, minute=59, second=59)
        elif said == "utc" and kind == "time":
            aware = at.replace(tzinfo=_dt.UTC)
            at = (aware.astimezone(tz) if tz else aware.astimezone()).replace(tzinfo=None)
        elif said == "utc" and kind == "day":
            at = at.replace(hour=23, minute=59, second=59)
        return "UNTIL=" + at.strftime("%Y%m%dT%H%M%S")
    return re.sub(r"UNTIL=([0-9TZ]+)", there, rule, flags=re.I)


def expand(raw: dict, changed: set[_dt.datetime], today: _dt.date) -> list[dict] | None:
    """The entries that stand for one repeating entry: its first date as it
    is, then one for each other date in the window. None when its rule cannot
    be read; `changed` are the dates that have an entry of their own."""
    got = read(raw.get("DTSTART", ("", ""))[0])
    if not got:
        return None
    first, kind = got
    tz = zone(raw["DTSTART"][1])
    end = read(raw.get("DTEND", ("", ""))[0])
    lasts = end[0] - first if end and end[1] == kind else None
    since, until = window(today)
    try:
        # on the event's own clock, so 19:00 stays 19:00 when the clocks change
        rules = rruleset()
        rules.rrule(rrulestr(_until(raw["RRULE"][0], kind, tz), dtstart=first))
        found = rules.between(_dt.datetime.combine(since, _dt.time.min), _dt.datetime.combine(until, _dt.time.max), inc=True)
    except (ValueError, TypeError, KeyError):
        log.warning("a repeating event's rule could not be read, so only its first date is shown")
        return None
    out_ = set(_listed(raw, "EXDATE")) | changed
    gone_days = {at.date() for at in _listed(raw, "EXDATE") if at.time() == _dt.time.min}
    form = "%Y%m%d" if kind == "day" else "%Y%m%dT%H%M%S" + ("Z" if kind == "utc" else "")

    def there(at: _dt.datetime) -> bool:
        here = local(at, kind, tz)
        return here not in out_ and here.date() not in gone_days
    entries = [raw] if there(first) else []
    for at in found[:MOST]:
        if at == first or not there(at):
            continue
        one = {**raw, "DTSTART": (at.strftime(form), raw["DTSTART"][1]), "RECURRENCE-ID": (at.strftime(form), "")}
        if lasts is not None:
            one["DTEND"] = ((at + lasts).strftime(form), raw["DTEND"][1])
        entries.append(one)
    return entries


def entries(raws: list[dict], today: _dt.date) -> list[dict]:
    """A feed's entries with every repeating one written out."""
    changed: dict[str, set] = {}
    for raw in raws:
        if got := read(raw.get("RECURRENCE-ID", ("", ""))[0]):
            changed.setdefault(raw.get("UID", ("", ""))[0], set()).add(local(*got, zone(raw["RECURRENCE-ID"][1])))
    out = []
    for raw in raws:
        if "RECURRENCE-ID" in raw:
            # one date called off on its own is not an event
            out += [] if raw.get("STATUS", ("", ""))[0].upper() == "CANCELLED" else [raw]
        elif "RRULE" in raw:
            many = expand(raw, changed.get(raw.get("UID", ("", ""))[0], set()), today)
            out += [raw] if many is None else many
        else:
            out.append(raw)
    return out
