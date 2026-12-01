"""A counter's history by day, week or month (Gil, 2026-12-01: "a toggle for
daily/weekly/monthly … weekly gives date ranges and how many presses")."""
from __future__ import annotations

import pytest

from assistant.features.timer import press_groups

PRESSES = [
    {"pressed_at": "2026-12-06T09:00:00", "delta": 1},     # Sun
    {"pressed_at": "2026-12-06T18:00:00", "delta": 1},
    {"pressed_at": "2026-12-08T10:00:00", "delta": -1},    # Tue
    {"pressed_at": "2026-12-13T10:00:00", "delta": 1},     # the next Sun
    {"pressed_at": "2027-01-02T10:00:00", "delta": 1},
]


def test_daily_weekly_and_monthly_newest_first():
    day = press_groups.group(PRESSES, "day")
    assert [(g["start"], g["presses"], g["total"]) for g in day][-1] == ("2026-12-06", 2, 2)
    week = press_groups.group(PRESSES, "week", week_starts="sunday")
    assert [(g["start"], g["end"], g["presses"], g["total"]) for g in week] == [
        ("2026-12-27", "2027-01-02", 1, 1), ("2026-12-13", "2026-12-19", 1, 1),
        ("2026-12-06", "2026-12-12", 3, 1)]                # +1 +1 -1: three presses, net 1
    month = press_groups.group(PRESSES, "month")
    assert [(g["start"], g["end"], g["presses"]) for g in month] == [
        ("2027-01-01", "2027-01-31", 1), ("2026-12-01", "2026-12-31", 4)]


def test_a_monday_week_and_what_the_presses_are_worth():
    week = press_groups.group(PRESSES[:3], "week", week_starts="monday",
                              amount_of=lambda p: 5.0 * p["delta"])
    assert [(g["start"], g["end"], g["amount"]) for g in week] == [
        ("2026-12-07", "2026-12-13", -5.0), ("2026-11-30", "2026-12-06", 10.0)]


@pytest.fixture
def client(fresh_calendar):
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_the_route_groups_and_refuses_anything_else(client, fresh_calendar):
    cid = client.post("/counters", json={"title": "Push-ups", "price_per_unit": 2}).get_json()["id"]
    for at in ("2026-12-06T09:00:00", "2026-12-07T09:00:00"):
        client.post(f"/counters/{cid}/press", json={"pressed_at": at})
    assert len(client.get(f"/counters/{cid}/presses").get_json()["presses"]) == 2   # unchanged
    got = client.get(f"/counters/{cid}/presses?group=week").get_json()
    assert got["group"] == "week" and got["groups"][0]["presses"] == 2
    assert got["groups"][0]["amount"] == 4.0
    assert client.get(f"/counters/{cid}/presses?group=hour").status_code == 400


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_the_mac_weekly_button_shows_one_row_per_week(app, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLabel, QPushButton

    from assistant.calendar_ui.timer_view import PressesPanel
    from assistant.db import CalendarDB
    db = CalendarDB(path=str(tmp_path / "c.db"))
    cid = db.create_counter("Push-ups", price_per_unit=1)
    for p in PRESSES:
        db.create_counter_press(cid, delta=p["delta"], pressed_at=p["pressed_at"])
    panel = PressesPanel(cid, db)
    panel.show()
    QTest.mouseClick(panel.findChild(QPushButton, "press_group_week"), Qt.MouseButton.LeftButton)
    rows = [lb.text() for lb in panel.findChildren(QLabel, "press_group_row")]
    assert len(rows) == 3 and "3 presses" in rows[-1] and "Dec" in rows[-1]
    QTest.mouseClick(panel.findChild(QPushButton, "press_group_all"), Qt.MouseButton.LeftButton)
    from PyQt6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)   # rows go via deleteLater
    assert not panel.findChildren(QLabel, "press_group_row")


def test_the_phone_has_the_same_toggle():
    import pathlib
    ios = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"
    src = (ios / "Features/Timer/TimerView.swift").read_text(encoding="utf-8")
    assert 'Text("Weekly").tag("week")' in src and "api.counterPressGroups(counter.id, by: group)" in src
    assert "/presses?group=" in (ios / "API/APIClient.swift").read_text(encoding="utf-8")
