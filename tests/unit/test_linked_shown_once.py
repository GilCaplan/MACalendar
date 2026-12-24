"""A linked to-do and its event are ONE thing on the Mac's calendar (TASKS 70, gap 1).

The month, week and day views drew every dated to-do as its own pill, linked
ones included, so a linked pair showed twice on its day: the event, and a "⊙"
pill for the same thing. The event stands for both; an unlinked to-do with a
due date still gets its pill. Real window, scratch stores.
"""
from __future__ import annotations

import datetime
import os

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_a_linked_pair_is_drawn_once_and_a_plain_todo_still_is(app, monkeypatch, tmp_path):
    from assistant import users
    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    from assistant.db import CalendarDB
    from assistant.users import paths
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    monkeypatch.setenv("MACALENDAR_SESSIONS", str(tmp_path / "sessions.json"))
    monkeypatch.setenv("MACALENDAR_SESSION_FILE", str(tmp_path / "session.json"))
    users.set_process_default(None)
    db = CalendarDB(paths.resolve(os.environ["MACALENDAR_DB"]))
    today = datetime.date.today().isoformat()
    eid = db.create_event(CalendarIntent(title="linkedpair dentist", date=today,
                                         start_time="15:00", end_time="16:00"))
    assert db.create_linked_todo(eid) is not None
    db.create_todo("plainpair milk", due_date=today)

    class _Pipeline:
        current_view = "month"

        def __getattr__(self, name):
            return lambda *a, **k: None

    w = CalendarWindow(config=load_config().model_copy(deep=True))
    w._pipeline = _Pipeline()
    w.resize(1400, 900)
    w.show()
    from PyQt6.QtWidgets import QLabel
    for mode in ("month", "week", "day"):
        w._set_view(mode)
        for _ in range(3):
            app.processEvents()
        view = w._stack.currentWidget()
        texts = [lb.text() for lb in view.findChildren(QLabel) if lb.isVisibleTo(view)]
        # Day writes them beside its hours when it is this wide (day_side.py)
        todo_pills = [t for t in texts if t.startswith("⊙")] + (
            [line.text() for line in view._side.lines] if mode == "day" else [])
        assert not [t for t in todo_pills if "linkedpair" in t], f"{mode}: the linked to-do drawn again"
        assert [t for t in todo_pills if "plainpair" in t], f"{mode}: a plain dated to-do lost its pill"
        assert any("linkedpair" in t for t in texts), f"{mode}: the event itself is missing"
    w.close()
