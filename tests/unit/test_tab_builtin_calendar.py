"""The Calendar tab as a shipped description (T9 end state), first slice:
today's events and the week's as cards, and an event added by hand (title,
day, times) through POST /events. Invented events only; the Flask test
client, never the live API.

The PARITY list is what the hand-built Calendar does (Mac day / week / month
views and the editor, phone `Features/Calendar/`), covered or missing."""
from __future__ import annotations

import datetime

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, request_for


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _blocks(kind, **want):
    s = catalog.builtin("calendar")
    assert s is not None, "calendar.json ships and validates"
    return [b for b in s.blocks if b.type == kind and all(getattr(b, k) == v for k, v in want.items())]


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "today's events with their times": lambda: bool(_blocks("cards", source="events_today")),
    "the week ahead, day by day, with times and places": lambda: {"date", "start_time", "location"}
    <= set(_blocks("cards", source="events_week")[0].show),
    "add an event by hand: title, day, start and end": lambda: bool(_blocks("form", action="event.create")),
    "day, week and month grids; moving between them and between dates": None,
    "the event editor: change, move, colour, category, notes, guests, linked to-do": None,
    "delete one event (after a Yes)": lambda: all("event.delete" in b.actions for b in _blocks("cards")),
    "delete a series from here on": None,
    "recurring events: cadence, days, end; edit the series": None,
    "occasions, Shabbat and yom tov shading, the observance switches": None,
    "saved plans applied to a week": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 6


def test_an_event_is_checked_before_sending():
    m, p, b = request_for("calendar", "event.create", {"title": "Dentist", "date": "2030-05-01",
                                                       "start_time": "09:00", "end_time": "09:30"})
    assert (m, p, b["date"], b["start_time"]) == ("POST", "/events", "2030-05-01", "09:00") and b["client_token"]
    for bad in ({"date": "tomorrow"}, {"start_time": "9am"}, {"end_time": "08:00"}, {"title": " "}):
        with pytest.raises(ValueError):
            request_for("calendar", "event.create", {"title": "Dentist", "date": "2030-05-01",
                                                     "start_time": "09:00", "end_time": "09:30", **bad})


def test_today_and_the_week_and_an_event_added(api, tabs):
    today = datetime.date.today()
    tabs.act("calendar", "event.create", {"title": "Standup", "date": today.isoformat(),
                                          "start_time": "09:00", "end_time": "09:15"})
    later = (today + datetime.timedelta(days=3)).isoformat()
    tabs.act("calendar", "event.create", {"title": "Review", "date": later, "start_time": "14:00",
                                          "end_time": "15:00"})
    far = (today + datetime.timedelta(days=30)).isoformat()
    tabs.act("calendar", "event.create", {"title": "Far off", "date": far, "start_time": "10:00",
                                          "end_time": "11:00"})
    data = tabs.view("calendar")["data"]
    assert [e["title"] for e in data["today"]["items"]] == ["Standup"]
    assert [(e["title"], e["date"]) for e in data["week"]["items"]] == [
        ("Standup", today.isoformat()), ("Review", later)]                              # not the far one
    assert [i["type"] for i in data["new_event"]["inputs"]] == ["text", "date", "time", "time"]
