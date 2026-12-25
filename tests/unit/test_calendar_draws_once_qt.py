"""A month and an agenda are built once per step, not once per kind of thing a day holds."""
import collections
import datetime

import pytest

DAY = datetime.date(2026, 3, 2)


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def busy(qapp, tmp_path):
    from assistant.db import CalendarDB
    db = CalendarDB(str(tmp_path / "c.db"))
    for i in range(60):
        d = DAY + datetime.timedelta(days=i)
        db.create_event_from_dict(dict(title=f"thing {i}", date=d.isoformat(), start_time="09:00", end_time="10:00"))
    return db


def test_a_month_builds_each_chip_once(qapp, busy, monkeypatch):
    from assistant.calendar_ui import month_view
    view = month_view.MonthView(busy)
    view.resize(1200, 850)
    view.navigate(2026, 3)
    view.show()
    qapp.processEvents()
    made = collections.Counter()
    init = month_view.EventPill.__init__
    monkeypatch.setattr(month_view.EventPill, "__init__",
                        lambda self, event, *a, **k: (made.update([event["id"]]), init(self, event, *a, **k))[1])
    view.navigate(2026, 4)
    qapp.processEvents()
    view.close()
    assert len(made) == 30 and set(made.values()) == {1}


def test_the_agenda_asks_the_calendar_once(qapp, busy, monkeypatch):
    from assistant.calendar_ui.agenda_view import AgendaView
    view = AgendaView(busy)
    monkeypatch.setattr(busy, "get_events_for_day", lambda d: pytest.fail("read a day at a time"))
    view.set_start_date(DAY)
    assert [r.event["title"] for r in view._rows] == [f"thing {i}" for i in range(30)]
