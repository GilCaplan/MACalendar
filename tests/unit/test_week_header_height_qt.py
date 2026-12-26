"""The week view's day header is as tall as what it holds: it was a fixed
48px, and with the Hebrew date under the day number (or a platform's larger
fonts) the number was squeezed. Reported on the PC, 2026-12-02."""
from __future__ import annotations

import datetime as dt
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("mode", ["english", "both"])
def test_every_day_number_gets_the_height_it_asks_for(app, tmp_path, mode):
    from PyQt6.QtWidgets import QLabel

    from assistant.calendar_ui.week_view import WeekView
    from assistant.config import HebrewCalendarConfig
    from assistant.db import CalendarDB
    week = WeekView(CalendarDB(path=str(tmp_path / "w.db")))
    week.apply_hebrew_config(HebrewCalendarConfig(display_mode=mode))
    week.navigate(dt.date(2026, 12, 6))
    week.resize(1000, 700)
    week.show()
    app.processEvents()
    numbers = [lab for lab in week._header.findChildren(QLabel) if lab.text().isdigit()]
    assert len(numbers) >= 5
    for lab in numbers:
        assert lab.height() >= lab.sizeHint().height(), (lab.text(), lab.height(), lab.sizeHint().height())
    week.close()


def _gutter_texts(week):
    lay = week._header_layout
    out = {}
    for r in range(lay.rowCount()):
        item = lay.itemAtPosition(r, 0)
        if item and item.widget():
            out[r] = item.widget()
    return out


def test_week_header_gutter_labels_single_month(app, tmp_path):
    from PyQt6.QtCore import Qt

    from assistant.calendar_ui.week_view import WeekView
    from assistant.config import HebrewCalendarConfig
    from assistant.db import CalendarDB

    week = WeekView(CalendarDB(path=str(tmp_path / "w.db")))
    week.apply_hebrew_config(HebrewCalendarConfig(display_mode="both"))
    week.navigate(dt.date(2026, 12, 13))
    week.resize(1000, 700)
    week.show()
    app.processEvents()

    gutter = _gutter_texts(week)
    assert [gutter[r].text() for r in sorted(gutter)] == ["DAY", "DEC", "טבת"]
    assert gutter[1].toolTip() == "December 2026"
    assert "טבת" in gutter[2].toolTip()
    for lbl in gutter.values():
        assert lbl.alignment() == Qt.AlignmentFlag.AlignCenter
        assert lbl.height() >= lbl.sizeHint().height()

    week.apply_hebrew_config(HebrewCalendarConfig(display_mode="english"))
    app.processEvents()
    gutter_en = _gutter_texts(week)
    assert [gutter_en[r].text() for r in sorted(gutter_en)] == ["DAY", "DEC"]
    week.close()


def test_week_header_gutter_labels_straddling_months(app, tmp_path):
    from PyQt6.QtCore import Qt

    from assistant.calendar_ui.week_view import WeekView
    from assistant.config import HebrewCalendarConfig
    from assistant.db import CalendarDB

    week = WeekView(CalendarDB(path=str(tmp_path / "w.db")))
    week.apply_hebrew_config(HebrewCalendarConfig(display_mode="both"))

    # Kislev -> Tevet transition within the week
    week.navigate(dt.date(2026, 12, 6))
    week.resize(1000, 700)
    week.show()
    app.processEvents()
    gutter = _gutter_texts(week)
    assert gutter[1].text() == "DEC"
    assert gutter[2].text() == "כסלו\nטבת"
    assert "כסלו" in gutter[2].toolTip() and "טבת" in gutter[2].toolTip()
    for lbl in gutter.values():
        assert lbl.alignment() == Qt.AlignmentFlag.AlignCenter
        assert lbl.height() >= lbl.sizeHint().height()

    # December -> January transition within the week
    week.navigate(dt.date(2026, 12, 27))
    app.processEvents()
    gutter = _gutter_texts(week)
    assert gutter[1].text() == "DEC\nJAN"
    assert gutter[1].toolTip() == "December 2026 / January 2027"
    for lbl in gutter.values():
        assert lbl.alignment() == Qt.AlignmentFlag.AlignCenter
        assert lbl.height() >= lbl.sizeHint().height()
    week.close()
