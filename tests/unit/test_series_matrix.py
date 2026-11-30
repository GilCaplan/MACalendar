"""Tests for the series management matrix, covering deletion, editing, and linked to-dos."""

from __future__ import annotations

import datetime as dt

import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "matrix.db"))
    from assistant.db import CalendarDB
    return CalendarDB(path=str(tmp_path / "matrix.db"))

def _weekly(db, **kw):
    data = {
        "title": "Standup",
        "date": "2026-10-05",
        "start_time": "09:00",
        "end_time": "09:30",
        "recurrence": "weekly",
        "recurrence_end": "2026-11-02",
    }
    data.update(kw)
    return db.create_event_from_dict(data)

def _dates(db, sid):
    return sorted(e["date"] for e in db.get_series_events(sid))

def test_delete_series_all(db):
    sid = _weekly(db)
    count = db.delete_series(sid)
    assert count == 5
    assert len(db.get_series_events(sid)) == 0

def test_from_first(db):
    sid = _weekly(db)
    db.delete_series_from(sid, "2026-10-05")
    assert len(db.get_series_events(sid)) == 0

def test_from_middle(db):
    sid = _weekly(db)
    db.delete_series_from(sid, "2026-10-19")
    assert _dates(db, sid) == ["2026-10-05", "2026-10-12"]

def test_from_last(db):
    sid = _weekly(db)
    db.delete_series_from(sid, "2026-11-02")
    assert _dates(db, sid) == ["2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26"]

def test_only_remaining(db):
    sid = _weekly(db)
    db.delete_series_from(sid, "2026-10-26")
    db.delete_series_from(sid, "2026-10-12")
    db.delete_series_from(sid, "2026-10-05")
    assert len(db.get_series_events(sid)) == 0

def test_recur_days(db):
    sid = _weekly(db, recurrence_end="2026-10-16", recur_days=["monday", "wednesday"])
    assert _dates(db, sid) == ["2026-10-05", "2026-10-07", "2026-10-12", "2026-10-14"]
    db.delete_series_from(sid, "2026-10-12")
    assert _dates(db, sid) == ["2026-10-05", "2026-10-07"]

def test_default_end(db):
    sid = _weekly(db, recurrence_end="")
    dates = _dates(db, sid)
    assert dates[-1] <= "2027-10-05"

def test_shabbat(db):
    sid = db.create_event_from_dict({
        "title": "Mincha Maariv",
        "date": "2026-08-31",
        "start_time": "19:00",
        "end_time": "19:30",
        "recurrence": "daily",
        "recurrence_end": "2026-09-06"
    })
    dates = _dates(db, sid)
    assert "2026-09-04" not in dates
    assert "2026-09-05" not in dates
    assert "2026-09-03" in dates
    assert "2026-09-06" in dates

def test_exception(db):
    sid = _weekly(db)
    events = db.get_series_events(sid)
    oct_19_id = next(e["id"] for e in events if e["date"] == "2026-10-19")
    db.update_event(oct_19_id, title="Retro")
    db.delete_series_from(sid, "2026-10-26")
    remaining = db.get_series_events(sid)
    res = {e["date"]: e["title"] for e in remaining}
    assert res["2026-10-19"] == "Retro"
    assert res["2026-10-05"] == "Standup"
    assert res["2026-10-12"] == "Standup"
    assert _dates(db, sid) == ["2026-10-05", "2026-10-12", "2026-10-19"]

def test_update_series_renames_past(db):
    """update_series is series-wide by design, not this-and-following."""
    sid = _weekly(db)
    events = db.get_series_events(sid)
    oct_19_id = next(e["id"] for e in events if e["date"] == "2026-10-19")
    db.update_series(sid, oct_19_id, title="Retro")
    remaining = db.get_series_events(sid)
    assert _dates(db, sid) == ["2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26", "2026-11-02"]
    for e in remaining:
        assert e["title"] == "Retro"

def test_rolling_todo(db):
    sid = _weekly(db)
    events = db.get_series_events(sid)
    first_id = events[0]["id"]
    todo_id = db.create_linked_todo(first_id)
    assert db.get_todo(todo_id) is not None
    db.delete_series(sid)
    assert db.get_todo(todo_id) is None

def test_back_to_previous_deletes_the_range_and_keeps_the_rest(db):
    """"This and previous" is a range back to an earlier date (DEVQA Q98)."""
    sid = _weekly(db)
    db.delete_series_range(sid, "2026-10-05", "2026-10-19")
    left = db.get_events_between(dt.date(2026, 10, 1), dt.date(2026, 11, 30))
    assert sorted(e["date"] for e in left) == ["2026-10-26", "2026-11-02"]
    # the root went with the range: the earliest survivor now holds the series
    assert len({e["series_id"] for e in left}) == 1


def test_from_middle_edit_leaves_the_past_alone(db):
    """"This and following" (scope=future) changes content from that date on
    only; renaming every instance is the whole-series path (update_series)."""
    sid = _weekly(db)
    db.update_series_range(sid, "2026-10-19", "9999-12-31", title="Retro")
    titles = {e["date"]: e["title"] for e in db.get_series_events(sid)}
    assert titles == {"2026-10-05": "Standup", "2026-10-12": "Standup", "2026-10-19": "Retro",
                      "2026-10-26": "Retro", "2026-11-02": "Retro"}


def test_delete_single_instance_keeps_others(db):
    sid = _weekly(db)
    events = db.get_series_events(sid)
    middle_id = events[2]["id"]
    db.delete_event(middle_id)
    assert len(db.get_series_events(sid)) == 4

def test_delete_series_unknown_id(db):
    count = db.delete_series(99999)
    assert count == 0
