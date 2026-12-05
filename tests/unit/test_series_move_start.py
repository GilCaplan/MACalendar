"""Moving where a series STARTS, in the app (Gil, 2026-12-05: "work hours
start in January, I want them from tomorrow on ... fix in app, not you
manually, so I can apply it in similar scenarios"). Invented series only."""
from __future__ import annotations

import pytest

from assistant.api import server


@pytest.fixture
def db(fresh_calendar):
    return server.get_db()


def _dates(db, sid):
    return [r["date"] for r in db.get_series_events(sid)]


def _series(db, start, end, recurrence, days=""):
    row = {"title": "Work", "date": start, "start_time": "09:00", "end_time": "17:00",
           "recurrence": recurrence, "recurrence_end": end}
    if days:
        row["recur_days"] = days
    return db.create_event_from_dict(row)


@pytest.mark.parametrize("recurrence, days, early, late, end", [
    ("weekly", "sunday,monday,tuesday,wednesday,thursday", "2026-12-06", "2027-01-03", "2027-02-28"),
    ("weekly", "", "2026-11-02", "2026-12-07", "2027-01-31"),
    ("daily", "", "2026-12-06", "2026-12-20", "2026-12-31"),
    ("monthly", "", "2026-01-15", "2026-05-15", "2026-09-30"),
    ("yearly", "", "2024-03-10", "2027-03-10", "2029-03-31"),
])
def test_moving_the_start_earlier_books_what_the_series_would_have(db, recurrence, days, early, late, end):
    """The days added are the days a series built from the earlier start has,
    Shabbat and yom tov skipped the same way, nothing doubled."""
    whole = _series(db, early, end, recurrence, days)
    moved = _series(db, late, end, recurrence, days)
    got = db.move_series_start(moved, early)
    assert _dates(db, moved) == _dates(db, whole)
    assert got["added"] == len(_dates(db, whole)) - len([d for d in _dates(db, whole) if d >= late])
    assert got["removed"] == 0 and got["series_id"] == moved


def test_gils_work_hours_from_tomorrow(db):
    sid = _series(db, "2027-01-03", "2027-12-31", "weekly", "sunday,monday,tuesday,wednesday,thursday")
    before = len(_dates(db, sid))
    got = db.move_series_start(sid, "2026-12-06")
    rows = db.get_series_events(sid)
    assert got["added"] == 20 and len(rows) == before + 20          # Sun-Thu, 6-31 December
    first = rows[0]
    assert (first["date"], first["title"], first["start_time"], first["end_time"]) == \
        ("2026-12-06", "Work", "09:00", "17:00")
    assert first["series_id"] == sid and first["recur_days"] == rows[-1]["recur_days"]
    assert first["category"] == rows[-1]["category"]


def test_an_edited_day_in_the_series_is_kept(db):
    sid = _series(db, "2026-01-12", "2026-02-02", "weekly")
    one = next(r for r in db.get_series_events(sid) if r["date"] == "2026-01-19")
    db.update_event(one["id"], title="Standup (moved room)")
    db.move_series_start(sid, "2026-01-05")
    titles = {r["date"]: r["title"] for r in db.get_series_events(sid)}
    assert titles["2026-01-19"] == "Standup (moved room)" and titles["2026-01-05"] == "Work"


def test_moving_the_start_later_removes_the_days_before_and_the_series_still_edits_as_one(db):
    sid = _series(db, "2026-01-05", "2026-02-02", "weekly")
    got = db.move_series_start(sid, "2026-01-20")
    sid = got["series_id"]
    assert got["removed"] == 3 and _dates(db, sid) == ["2026-01-26", "2026-02-02"]
    db.update_series(sid, sid, title="Renamed")
    assert {r["title"] for r in db.get_series_events(sid)} == {"Renamed"}


def test_what_cannot_be_a_start_is_refused(db):
    sid = _series(db, "2026-01-05", "2026-02-02", "weekly")
    with pytest.raises(ValueError):
        db.move_series_start(sid, "2026-03-01")                 # after its last event
    with pytest.raises(ValueError):
        db.move_series_start(sid, "soon")
    one = db.create_event_from_dict({"title": "Once", "date": "2026-01-07", "start_time": "10:00", "end_time": "11:00"})
    with pytest.raises(ValueError):
        db.move_series_start(one, "2026-01-01")


def test_the_route_moves_the_start_and_says_how_many(db):
    sid = _series(db, "2026-01-12", "2026-02-02", "weekly")
    c = server.create_app().test_client()
    r = c.patch(f"/events/{sid}/series", json={"series_start": "2025-12-29"})
    body = r.get_json()
    assert r.status_code == 200 and body["added"] == 2 and body["count"] == 6
    assert c.patch(f"/events/{sid}/series", json={"series_start": "nope"}).status_code == 400
