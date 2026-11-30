"""A ticked linked to-do shows on its event (TASKS 70, gap 2).

Ticking the to-do leaves the event booked by design (the thing happened), but
nothing showed it was done. Every event read now carries `linked_todo_done`
(None: no link; 0/1), the API passes it on, and every Mac view puts a check
before the title. One join, no query per event.
"""
from __future__ import annotations

import datetime
import os

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")
DAY = datetime.date.today()


def _pair(db):
    from assistant.actions.calendar.intent import CalendarIntent
    eid = db.create_event(CalendarIntent(title="donecheck dentist", date=DAY.isoformat(),
                                         start_time="15:00", end_time="16:00"))
    tid = db.create_linked_todo(eid)
    other = db.create_event(CalendarIntent(title="donecheck lunch", date=DAY.isoformat(),
                                           start_time="12:00", end_time="13:00"))
    return eid, tid, other


def test_every_read_says_whether_the_linked_todo_is_done(tmp_path):
    from assistant.db import CalendarDB
    db = CalendarDB(path=str(tmp_path / "c.db"))
    eid, tid, other = _pair(db)
    reads = {
        "day": db.get_events_for_day(DAY),
        "week": db.get_events_for_week(DAY),
        "month": db.get_events_for_month(DAY.year, DAY.month),
        "between": db.get_events_between(DAY, DAY),
    }
    for name, rows in reads.items():
        by = {r["id"]: r for r in rows}
        assert by[eid]["linked_todo_done"] == 0 and by[other]["linked_todo_done"] is None, name
        assert len(rows) == 2, f"{name}: the join must not duplicate rows"
    db.toggle_todo_complete(tid)
    assert db.get_event(eid)["linked_todo_done"] == 1
    assert {r["id"]: r for r in db.get_events_for_day(DAY)}[eid]["linked_todo_done"] == 1


def test_the_api_passes_it_on(tmp_path):
    from assistant.api import server
    from assistant.db import get_db
    c = server.create_app().test_client()
    eid, tid, _ = _pair(get_db())
    get_db().toggle_todo_complete(tid)
    rows = {r["id"]: r for r in c.get(f"/events?date={DAY.isoformat()}").get_json()}
    assert rows[eid]["linked_todo_done"] == 1


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_every_mac_view_marks_the_event_done(app, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QLabel

    from assistant import users
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    from assistant.db import CalendarDB
    from assistant.users import paths
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    monkeypatch.setenv("MACALENDAR_SESSIONS", str(tmp_path / "sessions.json"))
    monkeypatch.setenv("MACALENDAR_SESSION_FILE", str(tmp_path / "session.json"))
    users.set_process_default(None)
    db = CalendarDB(paths.resolve(os.environ["MACALENDAR_DB"]))
    _eid, tid, _ = _pair(db)
    db.toggle_todo_complete(tid)

    class _Pipeline:
        current_view = "month"

        def __getattr__(self, name):
            return lambda *a, **k: None

    w = CalendarWindow(config=load_config().model_copy(deep=True))
    w._pipeline = _Pipeline()
    w.resize(1400, 900)
    w.show()
    for mode in ("month", "week", "day", "agenda"):
        w._set_view(mode)
        for _ in range(3):
            app.processEvents()
        view = w._stack.currentWidget()
        texts = [lb.text() for lb in view.findChildren(QLabel)]
        assert any("✓ donecheck dentist" in t for t in texts), f"{mode}: no done mark"
        assert not any("✓ donecheck lunch" in t for t in texts), f"{mode}: an unlinked event marked"
    w.close()
