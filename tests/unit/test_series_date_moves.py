"""A series event's date, changed on the form (Gil, 2026-12-08: he set the
first Work day to 9 Dec, chose "The whole series", and nothing moved; the
start of a series also sat apart from its Repeats). The first event moved is
the series starting there; any other moves just itself. Invented series,
scratch stores."""
from __future__ import annotations

import os
import pathlib
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def win(tmp_path):
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.db import CalendarDB
    d = CalendarDB(path=str(tmp_path / "s.db"))
    sid = d.create_event_from_dict({"title": "Work", "date": "2027-01-03", "start_time": "09:30",
                                    "end_time": "18:00", "recurrence": "weekly", "recurrence_end": "2027-02-28",
                                    "recur_days": "sunday,monday,tuesday,wednesday,thursday"})
    toasts = []
    w = SimpleNamespace(_db=d, refresh_calendar=lambda: None, show_toast=toasts.append,
                        _undo_manager=SimpleNamespace(push=lambda *a: None),
                        _event_content_fields=CalendarWindow._event_content_fields)
    w._move_series_start = lambda s, day: CalendarWindow._move_series_start(w, s, day)
    w.moved = lambda e, data, eid, s: CalendarWindow._series_date_moved(w, e, data, eid, s)
    return w, d, sid, toasts


def _form(ev, **change):
    keys = ("title", "date", "start_time", "end_time", "attendees", "location", "description", "color",
            "recurrence", "recurrence_end")
    return {**{k: ev.get(k, "") for k in keys}, **change}


def test_the_first_event_moved_earlier_starts_the_series_that_day(win):
    w, d, sid, toasts = win
    first = d.get_series_events(sid)[0]
    assert w.moved(first, _form(first, date="2026-12-09"), first["id"], sid)
    dates = [r["date"] for r in d.get_series_events(sid)]
    assert dates[0] == "2026-12-09" and "2026-12-10" in dates and "2026-12-11" not in dates   # a Friday: kept off
    assert "2026-12-13" in dates and all(r["start_time"] == "09:30" for r in d.get_series_events(sid))


def test_with_a_new_title_too_the_whole_series_takes_it(win):
    w, d, sid, _ = win
    first = d.get_series_events(sid)[0]
    assert w.moved(first, _form(first, date="2026-12-09", title="Office"), first["id"], sid)
    assert {r["title"] for r in d.get_series_events(sid)} == {"Office"}


def test_any_other_event_moved_moves_just_itself(win):
    w, d, sid, toasts = win
    rows = d.get_series_events(sid)
    mid = rows[5]
    assert w.moved(mid, _form(mid, date="2027-01-16"), mid["id"], sid)
    after = {r["id"]: r["date"] for r in d.get_series_events(sid)}
    assert after[mid["id"]] == "2027-01-16" and after[rows[0]["id"]] == "2027-01-03"
    assert toasts and "just this event" in toasts[-1]


def test_no_new_date_is_left_to_the_usual_path(win):
    w, d, sid, _ = win
    first = d.get_series_events(sid)[0]
    assert not w.moved(first, _form(first, title="Office"), first["id"], sid)


def test_the_phone_does_the_same():
    v = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Calendar/EventDetailView.swift").read_text()
    sheet = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Calendar/SeriesScopeSheet.swift").read_text()
    assert "starts: startsRow" in v and 'Section(header: Text("Series starts")' not in v   # inside Repeats
    assert "if let moved = startMoved, chosenSpan == nil" in v and "contentChanges" in v
    assert "dateMoved: ask != .delete && date != event.date" in v
    assert "ForEach(dateMoved ? [Choice.this] : Choice.allCases)" in sheet
