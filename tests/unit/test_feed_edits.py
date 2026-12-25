"""A linked calendar's events are editable for you alone, and stay edited.

Gil, 2026-12-13: *"the shared calendar should be editable in my calendar just
for me."* A link feed has no way to write back, and the refresh (every 15
minutes) rewrote every field of every row, so an edit could not survive even
if the lock were lifted. Now an edit or delete is remembered in `feed_edits`,
keyed by the feed's own id, and the refresh keeps what you changed: field by
field, with the fields you did not touch still following the feed.
"""
from __future__ import annotations

import pytest

from assistant.db import CalendarDB

SRC = "ics:4"


@pytest.fixture
def db(tmp_path) -> CalendarDB:
    return CalendarDB(path=str(tmp_path / "feed_edits.db"))


def _feed(title="Team sync", date="2026-12-15", start="10:00", end="11:00",
          description="", location="Room 2"):
    return {"title": title, "date": date, "start_time": start, "end_time": end,
            "description": description, "location": location, "color": "#34a853"}


def _refresh(db, *events):
    """What one refresh of the link does: upsert every event it holds, then
    drop the ones it no longer has (ics_subscription.sync_ics_source)."""
    for uid, ev in events:
        db.upsert_external_event(SRC, uid, ev)
    db.delete_events_not_in(SRC, [uid for uid, _ in events])


def _row(db, uid):
    with db._conn() as conn:
        row = conn.execute("SELECT * FROM events WHERE external_source = ? AND external_id = ?",
                           (SRC, uid)).fetchone()
    return dict(row) if row else None


def test_your_edit_survives_the_next_refresh(db):
    _refresh(db, ("u1", _feed()))
    ev = _row(db, "u1")
    assert ev["source"] == "ics" and not db.is_event_locked(ev)
    db.update_event(ev["id"], start_time="12:00", end_time="13:00", description="bring slides")
    _refresh(db, ("u1", _feed()))
    after = _row(db, "u1")
    assert (after["start_time"], after["end_time"], after["description"]) == ("12:00", "13:00",
                                                                            "bring slides")


def test_fields_you_did_not_touch_still_follow_the_feed(db):
    _refresh(db, ("u1", _feed()))
    db.update_event(_row(db, "u1")["id"], description="mine")
    _refresh(db, ("u1", _feed(title="Team sync (moved room)", location="Room 5")))
    after = _row(db, "u1")
    assert after["description"] == "mine"
    assert (after["title"], after["location"]) == ("Team sync (moved room)", "Room 5")


def test_a_deleted_event_stays_deleted(db):
    _refresh(db, ("u1", _feed()), ("u2", _feed(title="Other")))
    db.delete_event(_row(db, "u1")["id"])
    _refresh(db, ("u1", _feed()), ("u2", _feed(title="Other")))
    assert _row(db, "u1") is None
    assert _row(db, "u2") is not None


def test_your_edit_outlives_its_event_by_a_month(db):
    _refresh(db, ("u1", _feed()))
    db.update_event(_row(db, "u1")["id"], description="mine")
    _refresh(db)                                    # the feed no longer has it
    assert _row(db, "u1") is None and db.feed_edit(SRC, "u1")[0] == {"description": "mine"}
    with db._conn() as conn:
        conn.execute("UPDATE feed_edits SET updated_at = '2026-01-01T00:00:00'")
    _refresh(db)
    _refresh(db, ("u1", _feed()))                   # back after that: the feed's own
    assert _row(db, "u1")["description"] == ""


def test_a_second_edit_adds_to_the_first(db):
    _refresh(db, ("u1", _feed()))
    eid = _row(db, "u1")["id"]
    db.update_event(eid, description="first")
    db.update_event(eid, start_time="09:00")
    assert db.feed_edit(SRC, "u1") == ({"description": "first", "start_time": "09:00"}, False)
    with db._conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM feed_edits").fetchone()[0] == 1


def test_your_own_events_and_two_way_rows_write_no_feed_edit(db):
    own = db.create_event_from_dict({"title": "Mine", "date": "2026-12-15",
                                     "start_time": "09:00", "end_time": "10:00"})
    db.update_event(own, title="Mine, renamed")
    db.delete_event(own)
    with db._conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM feed_edits").fetchone()[0] == 0


def test_a_replicas_row_and_the_hubs_for_one_event_merge(db):
    """The table has no UNIQUE, so a push from the Mac can never fail on a
    clash; two rows for one event are merged, the later change winning."""
    _refresh(db, ("u1", _feed()))
    with db._conn() as conn:
        conn.execute("INSERT INTO feed_edits (external_source, external_id, fields, hidden, "
                     "updated_at) VALUES (?, ?, ?, 0, ?)",
                     (SRC, "u1", '{"description": "hub", "location": "Hall"}', "2026-12-13T10:00"))
        conn.execute("INSERT INTO feed_edits (external_source, external_id, fields, hidden, "
                     "updated_at) VALUES (?, ?, ?, 0, ?)",
                     (SRC, "u1", '{"description": "mac"}', "2026-12-13T11:00"))
    _refresh(db, ("u1", _feed()))
    after = _row(db, "u1")
    assert (after["description"], after["location"]) == ("mac", "Hall")


def test_a_real_refresh_keeps_the_edit(db, monkeypatch):
    """Through sync_ics_source itself, with the feed's bytes stood in for."""
    from assistant.calendar_sync import ics_subscription as ics
    body = (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:abc@x\r\n"
            b"DTSTART:20261215T100000\r\nDTEND:20261215T110000\r\nSUMMARY:Team sync\r\n"
            b"END:VEVENT\r\nEND:VCALENDAR\r\n")
    monkeypatch.setattr(ics, "fetch_ics", lambda url: body)
    source = {"id": 4, "url": "https://example.invalid/basic.ics", "color": ""}
    ics.sync_ics_source(db, source)
    ev = _row(db, "abc@x")
    db.update_event(ev["id"], title="Team sync, my note")
    ics.sync_ics_source(db, source)
    assert _row(db, "abc@x")["title"] == "Team sync, my note"


def test_a_rename_does_not_pin_the_calendars_colour(db):
    """Renaming refills category and colour; only what YOU changed is kept, so
    the event still follows its calendar's colour if that is changed later."""
    _refresh(db, ("u1", _feed()))
    db.update_event(_row(db, "u1")["id"], title="Gym workout")
    assert db.feed_edit(SRC, "u1") == ({"title": "Gym workout"}, False)
    _refresh(db, ("u1", {**_feed(), "color": "#0078d4"}))
    assert _row(db, "u1")["color"] == "#0078d4"


def test_a_feed_that_lost_most_of_itself_is_believed_the_second_time(db):
    """A bad download emptied a linked calendar and forgot every edit made to it (data review #2)."""
    all_ = [(f"u{i}", _feed(title=f"Class {i}")) for i in range(8)]
    _refresh(db, *all_)
    db.update_event(_row(db, "u3")["id"], description="mine")
    _refresh(db, all_[0])                                       # one bad answer
    assert _row(db, "u7")
    _refresh(db, *all_)                                         # it was a bad answer: the doubt is over
    _refresh(db, all_[0])
    assert _row(db, "u7")
    _refresh(db, all_[0])                                       # twice running: it is so
    assert _row(db, "u7") is None and _row(db, "u0")
    _refresh(db, *all_)                                         # and back, with your edit still on it
    assert _row(db, "u3")["description"] == "mine"


def test_one_event_dropped_goes_at_once_and_a_page_is_not_a_calendar(db, monkeypatch):
    from assistant.calendar_sync import ics_subscription as ics
    all_ = [(f"u{i}", _feed(title=f"Class {i}")) for i in range(8)]
    _refresh(db, *all_)
    _refresh(db, *all_[:-1])
    assert _row(db, "u7") is None and _row(db, "u6")
    for body in (b"<html>Sign in</html>", b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"):
        monkeypatch.setattr(ics.requests, "get", lambda *a, _b=body, **k: type("R", (), {
            "content": _b, "raise_for_status": lambda self: None})())
        with pytest.raises(ValueError, match="whole calendar"):
            ics.fetch_ics("https://example.com/a.ics")
