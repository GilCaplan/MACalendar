"""One event of a linked calendar shown as a normal event (Gil, 2026-12-24):
a switch on its edit page, off by default, puts it on the hours instead of the
strip, drawn and reminded like the person's own. Invented events only."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant import notify
from assistant.calendar_ui import feed_events as fe
from assistant.config import NotificationsConfig
from assistant.db import CalendarDB

DAY = dt.date(2026, 12, 15)
FEED = {"title": "Design review", "date": DAY.isoformat(), "start_time": "15:00", "end_time": "16:00",
        "location": "", "description": "", "attendees": "", "color": "#34a853"}


@pytest.fixture
def db(tmp_path):
    db = CalendarDB(path=str(tmp_path / "hours.db"))
    db.upsert_external_event("ics:4", "u1", FEED)
    return db


def _ev(db):
    return db.get_events_for_day(DAY)[0]


def test_off_it_is_a_chip_and_on_it_takes_its_hours(db):
    assert _ev(db)["on_hours"] == 0 and fe.split_all_day([_ev(db)]) == ([], [_ev(db)])
    db.update_event(_ev(db)["id"], on_hours=True)
    assert _ev(db)["on_hours"] == 1 and fe.split_all_day([_ev(db)]) == ([_ev(db)], [])


def test_the_choice_survives_a_refresh_and_can_be_taken_back(db):
    db.update_event(_ev(db)["id"], on_hours=1)
    db.upsert_external_event("ics:4", "u1", {**FEED, "start_time": "17:00"})
    assert _ev(db)["on_hours"] == 1 and _ev(db)["start_time"] == "17:00"     # the feed still leads the rest
    stamp = _ev(db)["updated_at"]
    db.upsert_external_event("ics:4", "u1", {**FEED, "start_time": "17:00"})
    assert _ev(db)["updated_at"] == stamp                  # nothing changed, so nothing is written
    db.update_event(_ev(db)["id"], on_hours=0)
    db.upsert_external_event("ics:4", "u1", FEED)
    assert _ev(db)["on_hours"] == 0


def test_an_all_day_one_and_another_persons_stay_chips():
    on = {"source": "ics", "on_hours": 1}
    assert fe.behind({**on, "start_time": "00:00", "end_time": "23:59"})
    assert fe.behind({**on, "start_time": "09:00", "end_time": "10:00", "shared": True})


def test_it_is_reminded_like_your_own(db):
    cfg = NotificationsConfig(respect_observance=False, pre_event=True, default_lead_minutes=15)
    assert notify.annotate([_ev(db)], cfg)[0]["notify_suppressed_reason"] == "shared"
    db.update_event(_ev(db)["id"], on_hours=1)
    row = notify.annotate([_ev(db)], cfg)[0]
    assert row["notify_at"] and "notify_group" not in row
    assert "Design review" in notify.build_digest(DAY, cfg, db)["body"]


def test_the_edit_page_has_the_switch_only_for_a_linked_event(db):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QCheckBox

    from assistant.calendar_ui.event_dialog import EventDialog
    app = QApplication.instance() or QApplication([])
    dlg = EventDialog(None, event=_ev(db), db=db)
    dlg.show()
    app.processEvents()
    box = dlg.findChild(QCheckBox, "event_on_hours")
    assert box is not None and not box.isChecked()
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(8, box.height() // 2))
    dlg._on_save()
    data = dict(dlg.event_data)
    db.update_event(data.pop("id"), **data)
    assert _ev(db)["on_hours"] == 1
    own = EventDialog(None, event={**_ev(db), "source": "local"}, db=db)
    assert own.findChild(QCheckBox, "event_on_hours") is None
    own._on_save()
    assert "on_hours" not in own.event_data


def test_the_phone_has_the_same_switch():
    from tests.unit._ios_sources import ios_source
    page, models = ios_source("EventDetailView.swift"), ios_source("Models.swift")
    assert 'fields["on_hours"] = onHours ? 1 : 0' in page and "if canShowOnHours {" in page
    assert '= "on_hours"' in models and "(onHours ?? 0) == 0 }" in models
    assert 'fields["on_hours"] as? Int' in ios_source("LocalStore.swift")
