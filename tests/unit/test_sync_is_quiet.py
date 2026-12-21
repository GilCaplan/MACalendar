"""A sync that finds nothing new writes nothing.

2026-12-21: the sync log gained 36,000 rows a day in a calendar of about 1,100
events. Every 15 minutes the link refresh rewrote all 417 linked events as they
already were, and each write is a row other devices must read. Seven of them
flipped between dates as well: the changed dates of a repeating event share one
UID, so they overwrote each other and 24 were missing from the calendar.
"""
from __future__ import annotations

import logging

import pytest

from assistant.calendar_sync import ics_subscription as ics
from assistant.calendar_sync import scheduler
from assistant.db import CalendarDB
from assistant.sync import changelog, hub


def _event(uid, day, title="Club night", which="", hour="1900"):
    return "\r\n".join(filter(None, [
        "BEGIN:VEVENT", f"UID:{uid}", f"RECURRENCE-ID:{which}" if which else "", f"SUMMARY:{title}",
        f"DTSTART:{day}T{hour}00", f"DTEND:{day}T2000" + "00", "END:VEVENT"]))


def _feed(*events):
    return "\r\n".join(["BEGIN:VCALENDAR", *events, "END:VCALENDAR"]).encode()


@pytest.fixture
def cal(tmp_path, monkeypatch):
    db = CalendarDB(str(tmp_path / "hub.db"))
    db.create_calendar_source(kind="ics_url", label="Club", url="https://example.com/c.ics")
    conn = changelog.connect(db.path)
    changelog.install(conn)
    now = {"feed": _feed(*(_event(f"u{i}", f"202701{i:02d}") for i in range(1, 21)))}
    monkeypatch.setattr(ics, "fetch_ics", lambda url: now["feed"])

    class Cfg:
        microsoft = None
    monkeypatch.setattr("assistant.calendar_sync.google_sync.sync_google",
                        lambda *a, **k: {"pulled": 0, "pushed": 0, "removed": 0, "error": ""})

    def sync():
        (top,) = conn.execute(f"SELECT COALESCE(MAX(seq), 0) FROM {changelog.LOG}").fetchone()
        got = scheduler.run_all(db, Cfg)
        rows = conn.execute(f"SELECT op FROM {changelog.LOG} WHERE seq > ? AND tbl = 'events'", (top,)).fetchall()
        return got, [r["op"] for r in rows]
    yield db, now, sync
    conn.close()


def test_a_sync_with_nothing_new_writes_nothing(cal):
    db, now, sync = cal
    got, ops = sync()
    assert ops == ["i"] * 20 and scheduler.said(got) == "Linked calendars: 20 new"
    before = db.get_events_by_external_source("ics:1")
    got, ops = sync()
    assert ops == []
    assert db.get_events_by_external_source("ics:1") == before          # updated_at too
    assert scheduler.said(got) == "Linked calendars: nothing changed (20 events checked)"


def test_only_what_changed_is_written(cal):
    db, now, sync = cal
    sync()
    now["feed"] = _feed(_event("u1", "20270101", title="Club night (moved)"),
                        *(_event(f"u{i}", f"202701{i:02d}") for i in range(2, 20)), _event("u30", "20270130"))
    got, ops = sync()
    assert sorted(ops) == ["d", "i", "u"]
    assert scheduler.said(got) == "Linked calendars: 1 new, 1 changed, 1 removed"


def test_each_changed_date_of_a_repeating_event_is_kept(cal):
    db, now, sync = cal
    now["feed"] = _feed(_event("rep", "20270105"),
                        _event("rep", "20270113", which="20270112T190000"),
                        _event("rep", "20270121", which="20270119T190000"))
    sync()
    assert [e["date"] for e in sorted(db.get_events_by_external_source("ics:1"), key=lambda e: e["date"])] == [
        "2027-01-05", "2027-01-13", "2027-01-21"]
    assert sync()[1] == []


def test_a_feed_that_lists_an_id_twice_does_not_write_it_back_and_forth(cal):
    db, now, sync = cal
    now["feed"] = _feed(_event("u1", "20270101"), _event("u1", "20270102"))
    sync()
    assert [e["date"] for e in db.get_events_by_external_source("ics:1")] == ["2027-01-02"]
    assert sync()[1] == []


def test_your_edit_and_your_delete_still_win_and_stay_quiet(cal):
    db, now, sync = cal
    sync()
    rows = {e["external_id"]: e["id"] for e in db.get_events_by_external_source("ics:1")}
    db.update_event(rows["u1"], title="Mine")
    db.delete_event(rows["u2"])
    assert sync()[1] == ["u"]              # the calendar's colour, back once after the rename
    got, ops = sync()
    after = {e["external_id"]: e["title"] for e in db.get_events_by_external_source("ics:1")}
    assert ops == [] and after["u1"] == "Mine" and "u2" not in after


def test_the_log_line_is_words_and_a_quiet_sync_is_only_at_debug(cal, caplog):
    db, now, sync = cal

    class Cfg:
        microsoft = None
    with caplog.at_level(logging.DEBUG, logger="assistant.calendar_sync.scheduler"):
        scheduler.sync_now(db, Cfg)
        scheduler.sync_now(db, Cfg)
    got = [(r.levelno, r.getMessage()) for r in caplog.records if "Linked calendars" in r.getMessage()]
    assert got == [(logging.INFO, "Linked calendars: 20 new"),
                   (logging.DEBUG, "Linked calendars: nothing changed (20 events checked)")]


def test_old_entries_go_without_another_computer_asking(tmp_path):
    db = CalendarDB(str(tmp_path / "hub.db"))
    conn = changelog.connect(db.path)
    assert hub.trim(conn) == 0                                          # never shared: no log, no error
    changelog.install(conn)
    conn.execute(f"INSERT INTO {changelog.LOG}(tbl, rid, op, at) VALUES ('events', 1, 'u', '2020-01-01T00:00:00.000Z')")
    conn.execute(f"INSERT INTO {changelog.LOG}(tbl, rid, op) VALUES ('events', 2, 'u')")
    assert hub.trim(conn) == 1
    assert [r["rid"] for r in conn.execute(f"SELECT rid FROM {changelog.LOG}")] == [2]
    conn.close()
