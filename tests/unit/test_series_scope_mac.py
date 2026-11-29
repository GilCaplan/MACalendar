"""The Mac's series picker (TASKS 71, DEVQA Q98): just this one, back to a
date, forward to a date, or the whole series, for an edit and for a delete.
Real clicks (QTest); a scratch database."""
from __future__ import annotations

import datetime as dt
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QDate, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui import series_scope  # noqa: E402

DAY, FIRST, LAST = dt.date(2026, 1, 19), dt.date(2026, 1, 5), dt.date(2026, 2, 2)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    from assistant.db import CalendarDB
    d = CalendarDB(path=str(tmp_path / "series.db"))
    first = d.create_event_from_dict({
        "title": "Standup", "date": "2026-01-05", "start_time": "09:00", "end_time": "09:30",
        "recurrence": "weekly", "recurrence_end": "2026-02-02"})
    return d, {r["date"]: r for r in d.get_series_events(first)}


@pytest.mark.parametrize("choice, expect", [
    (series_scope.THIS, ("this", "2026-01-19", "2026-01-19")),
    (series_scope.BACK, ("range", "2026-01-12", "2026-01-19")),
    (series_scope.FORWARD, ("range", "2026-01-19", "2026-01-26")),
    (series_scope.ALL, ("all", None, None)),
])
def test_each_choice_is_a_span_the_hub_understands(choice, expect):
    assert series_scope.span(choice, DAY, dt.date(2026, 1, 12), dt.date(2026, 1, 26)) == expect


def test_a_reversed_date_is_clamped_to_this_day():
    assert series_scope.span(series_scope.BACK, DAY, dt.date(2026, 2, 1), LAST)[1] == "2026-01-19"
    assert series_scope.span(series_scope.FORWARD, DAY, FIRST, dt.date(2026, 1, 1))[2] == "2026-01-19"


def _dialog(qapp, verb="Delete"):
    d = series_scope.SeriesScopeDialog(verb=verb, day=DAY, first=FIRST, last=LAST)
    d.show()
    return d


def test_just_this_one_is_the_default(qapp):
    d = _dialog(qapp)
    QTest.mouseClick(d.ok_button, Qt.MouseButton.LeftButton)
    assert d.result_span == ("this", "2026-01-19", "2026-01-19")


def test_forward_to_a_date_by_clicking(qapp):
    d = _dialog(qapp)
    QTest.mouseClick(d.forward, Qt.MouseButton.LeftButton)
    d.forward_date.setDate(QDate(2026, 1, 26))
    QTest.mouseClick(d.ok_button, Qt.MouseButton.LeftButton)
    assert d.result_span == ("range", "2026-01-19", "2026-01-26")


def test_picking_a_back_date_picks_its_option(qapp):
    d = _dialog(qapp)
    d.back_date.setDate(QDate(2026, 1, 12))
    assert d.back.isChecked()
    QTest.mouseClick(d.ok_button, Qt.MouseButton.LeftButton)
    assert d.result_span == ("range", "2026-01-12", "2026-01-19")


def test_the_dates_cannot_leave_the_series(qapp):
    d = _dialog(qapp)
    assert d.back_date.minimumDate() == QDate(2026, 1, 5)
    assert d.forward_date.maximumDate() == QDate(2026, 2, 2)


def test_cancel_gives_nothing(qapp):
    d = _dialog(qapp)
    d.reject()
    assert d.result_span is None


def test_the_ok_button_says_what_it_does(qapp):
    assert _dialog(qapp, "Change").ok_button.text() == "Change"


def test_delete_back_to_a_date_removes_exactly_that_part(qapp, db, monkeypatch):
    """The event dialog's Delete on a series asks the picker; a range comes
    back as delete_range, and the window deletes that span only."""
    from assistant.calendar_ui.event_dialog import EventDialog
    d, rows = db
    ev = d.get_event(rows["2026-01-19"]["id"])
    monkeypatch.setattr(series_scope, "ask", lambda *a: ("range", "2026-01-12", "2026-01-19"))
    dlg = EventDialog(event=ev, db=d)
    dlg._on_delete()
    assert dlg.delete_range == ("2026-01-12", "2026-01-19")
    assert not dlg.delete_requested and not dlg.delete_series_requested
    d.delete_series_range(int(ev["series_id"]), *dlg.delete_range)
    left = [r["date"] for r in d.get_series_events(int(rows["2026-02-02"]["series_id"]))]
    assert left == ["2026-01-05", "2026-01-26", "2026-02-02"]


def test_a_part_of_a_series_edit_keeps_only_what_may_differ(db):
    d, _ = db
    data = {"title": "Sync", "date": "2026-03-01", "recurrence": "daily", "location": "Room 2"}
    assert series_scope.range_fields(data, d.RANGE_FIELDS) == {"title": "Sync", "location": "Room 2"}


def test_shared_calendars_route_range_writes_by_id():
    """Without this, a range write on someone else's shared series would run
    against your own calendar, on whatever has the same number there."""
    from assistant.calendar_ui import merged_db
    assert {"update_series_range", "delete_series_range"} <= merged_db._BY_ID_WRITE
