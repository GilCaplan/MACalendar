"""A repeating event in a linked calendar is on every date it falls on.

2026-12-21: 14 repeating events of one linked calendar were each shown once, on
their first date: the feed gives the rule, and nothing read it.
"""
from __future__ import annotations

import datetime as dt
import time

import pytest

from assistant.calendar_sync import ics_subscription as ics
from assistant.calendar_sync import repeats
from assistant.calendar_ui.importer import parse_ics_bytes
from assistant.db import CalendarDB

TODAY = dt.date(2027, 3, 10)                                       # a Wednesday


@pytest.fixture(autouse=True)
def _here(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _event(*lines, uid="club", title="Club night"):
    return "\r\n".join(["BEGIN:VEVENT", f"UID:{uid}", f"SUMMARY:{title}", *lines, "END:VEVENT"])


def _read(*events, today=TODAY):
    raw = "\r\n".join(["BEGIN:VCALENDAR", *events, "END:VCALENDAR"]).encode()
    return raw if today is None else parse_ics_bytes(raw, repeats_from=today)


def _days(got):
    return [e["date"][2:] for e in got]


def test_a_weekly_event_is_on_every_week_until_its_end():
    got = _read(_event("DTSTART:20270301T190000", "DTEND:20270301T203000", "RRULE:FREQ=WEEKLY;UNTIL=20270322T190000"))
    assert _days(got) == ["27-03-01", "27-03-08", "27-03-15", "27-03-22"]
    assert {(e["start_time"], e["end_time"]) for e in got} == {("19:00", "20:30")}
    assert [e["external_id"] for e in got][:2] == ["club", "club|20270308T190000"]       # the first keeps the id it had


@pytest.mark.parametrize("rule, days", [
    ("FREQ=WEEKLY;INTERVAL=2;COUNT=3", ["27-03-01", "27-03-15", "27-03-29"]),
    ("FREQ=WEEKLY;BYDAY=MO,TH;COUNT=4", ["27-03-01", "27-03-04", "27-03-08", "27-03-11"]),
    ("FREQ=MONTHLY;COUNT=3", ["27-03-01", "27-04-01", "27-05-01"]),
    ("FREQ=YEARLY", ["27-03-01", "28-03-01"]),
    ("FREQ=DAILY;UNTIL=20270303", ["27-03-01", "27-03-02", "27-03-03"]),                 # the last day counts whole
])
def test_the_rules_a_feed_uses(rule, days):
    assert _days(_read(_event("DTSTART:20270301T190000", "DTEND:20270301T200000", f"RRULE:{rule}"))) == days


def test_a_whole_day_every_year():
    got = _read(_event("DTSTART;VALUE=DATE:20200615", "DTEND;VALUE=DATE:20200616", "RRULE:FREQ=YEARLY"))
    assert _days(got) == ["20-06-15", "27-06-15"] and got[1]["start_time"] == "00:00" and got[1]["end_time"] == "23:59"


def test_dates_taken_out_moved_and_called_off():
    got = _read(
        _event("DTSTART;TZID=Europe/Paris:20270301T190000", "DTEND;TZID=Europe/Paris:20270301T200000", "RRULE:FREQ=WEEKLY;COUNT=6",
               "EXDATE;TZID=Europe/Paris:20270308T190000", "EXDATE;TZID=Europe/Paris:20270315T190000"),
        _event("RECURRENCE-ID;TZID=Europe/Paris:20270322T190000", "DTSTART;TZID=Europe/Paris:20270323T180000",
               "DTEND;TZID=Europe/Paris:20270323T190000", title="Club night (moved)"),
        _event("RECURRENCE-ID:20270329T170000Z", "DTSTART:20270329T170000Z", "STATUS:CANCELLED"))
    assert [(e["date"][5:], e["title"]) for e in got] == [
        ("03-01", "Club night"), ("04-05", "Club night"), ("03-23", "Club night (moved)")]


def test_the_first_date_goes_when_it_was_moved():
    got = _read(_event("DTSTART:20270301T190000", "RRULE:FREQ=WEEKLY;COUNT=2"),
                _event("RECURRENCE-ID:20270301T190000", "DTSTART:20270302T190000"))
    assert _days(got) == ["27-03-08", "27-03-02"]


def test_the_hour_holds_when_the_clocks_change_and_another_zone_is_turned_into_ours():
    home = _read(_event("DTSTART;TZID=Europe/Paris:20270322T190000", "RRULE:FREQ=WEEKLY;COUNT=2"))
    assert [e["start_time"] for e in home] == ["19:00", "19:00"]                          # summer time starts on the 28th
    away = _read(_event("DTSTART;TZID=America/New_York:20270308T180000", "RRULE:FREQ=WEEKLY;UNTIL=20270330T220000Z"))
    assert [(e["date"][5:], e["start_time"]) for e in away] == [
        ("03-09", "00:00"), ("03-15", "23:00"), ("03-22", "23:00"), ("03-30", "00:00")]   # their clocks change on the 14th
    unknown = _read(_event("DTSTART;TZID=Customized Time Zone:20270308T180000"))
    assert unknown[0]["start_time"] == "18:00"


def test_only_dates_around_now_and_a_rule_nobody_can_read():
    got = _read(_event("DTSTART:20190107T190000", "RRULE:FREQ=WEEKLY"))
    assert _days(got)[:2] == ["19-01-07", "27-01-04"] and "2028-03-01" < got[-1]["date"] <= "2028-03-10"
    assert _days(_read(_event("DTSTART:20270301T190000", "RRULE:FREQ=SOMETIMES"))) == ["27-03-01"]
    assert len(_read(_event("DTSTART:20270301T190000", "RRULE:FREQ=HOURLY"))) <= repeats.MOST + 1
    raw = _read(_event("DTSTART:20270301T190000", "RRULE:FREQ=WEEKLY"), today=None)
    assert len(parse_ics_bytes(raw)) == 1                                                 # a file you import is as it was


def test_the_calendar_holds_them_quietly_and_keeps_yours(tmp_path, monkeypatch):
    db = CalendarDB(str(tmp_path / "hub.db"))
    db.create_calendar_source(kind="ics_url", label="Club", url="https://example.com/c.ics")
    source = db.get_calendar_sources()[0]
    today = dt.date.today()
    first = today - dt.timedelta(days=21)
    feed = {"raw": _read(_event(f"DTSTART:{first:%Y%m%d}T190000", "RRULE:FREQ=WEEKLY;COUNT=8"), today=None)}
    monkeypatch.setattr(ics, "fetch_ics", lambda url: feed["raw"])
    from collections import Counter

    def sync():
        tally = Counter()
        return ics.sync_ics_source(db, source, tally), dict(tally)
    assert sync() == ((8, 0), {"new": 8}) and sync() == ((8, 0), {"same": 8})
    fourth = f"club|{today:%Y%m%d}T190000"
    # somebody moves that one date: it is the same event here
    feed["raw"] = _read(_event(f"DTSTART:{first:%Y%m%d}T190000", "RRULE:FREQ=WEEKLY;COUNT=8"),
                        _event(f"RECURRENCE-ID:{today:%Y%m%d}T190000", f"DTSTART:{today:%Y%m%d}T210000"), today=None)
    assert sync() == ((8, 0), {"changed": 1, "same": 7})
    assert {e["external_id"]: e["start_time"] for e in db.get_events_by_external_source("ics:1")}[fourth] == "21:00"
    # months later the old dates are still on the calendar, and one taken out ahead is not
    monkeypatch.setattr(repeats, "window", lambda day: (today + dt.timedelta(days=1), today + dt.timedelta(days=366)))
    gone = today + dt.timedelta(days=7)
    feed["raw"] = _read(_event(f"DTSTART:{first:%Y%m%d}T190000", "RRULE:FREQ=WEEKLY;COUNT=8", f"EXDATE:{gone:%Y%m%d}T190000"), today=None)
    assert sync()[0][1] == 1
    days = {e["date"] for e in db.get_events_by_external_source("ics:1")}
    assert len(days) == 7 and gone.isoformat() not in days and (first + dt.timedelta(days=7)).isoformat() in days
    # the whole series leaves the feed: so does all of it here, once it says so twice
    feed["raw"] = _read(_event("DTSTART:20270301T190000", uid="other"), today=None)
    assert sync()[0] == (1, 0) and sync()[0] == (1, 7)
