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
