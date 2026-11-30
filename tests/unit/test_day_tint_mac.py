"""The Mac tints the whole day by its kind, on every calendar view (TASKS 78).

Chanukah (a festive weekday) and Rosh Hashanah (chag) take their colours in
the month, week and day views; an ordinary day takes none; turning
`tint_days` off, or the Jewish calendar's holidays off, takes them all away.
"""
from __future__ import annotations

import datetime as dt

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")

CHANUKAH = dt.date(2026, 12, 6)          # a Sunday of Chanukah
PLAIN = dt.date(2026, 12, 15)


@pytest.fixture
def cal(tmp_path):
    from assistant.db import CalendarDB
    return CalendarDB(path=str(tmp_path / "tint.db"))


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _hebrew(**kw):
    from assistant.config import HebrewCalendarConfig
    return HebrewCalendarConfig(show_holidays=True, **kw)


def _colors():
    from assistant import observance as ob
    return ob.day_colors()


def test_month_week_and_day_tint_a_festive_day_and_leave_a_plain_one(app, cal):
    from assistant.calendar_ui.day_view import DayView
    from assistant.calendar_ui.month_view import MonthView
    from assistant.calendar_ui.week_view import WeekView
    festive = _colors()["festive"]

    month = MonthView(cal)
    month.apply_hebrew_config(_hebrew())
    month.navigate(2026, 12)
    cells = {c.date: c for c in month._cells}
    assert cells[CHANUKAH]._day_tint == festive and cells[PLAIN]._day_tint == ""

    week = WeekView(cal)
    week.apply_hebrew_config(_hebrew())
    week.navigate(CHANUKAH)                      # Sunday: the week starts here
    cols = {c.date: c for c in week._day_columns}
    assert cols[CHANUKAH]._day_tint == festive

    day = DayView(cal)
    day.apply_hebrew_config(_hebrew())
    day.navigate(dt.date(2026, 9, 12))           # Rosh Hashanah
    assert day._timeline._day_tint == _colors()["chag"]
    day.navigate(PLAIN)
    assert day._timeline._day_tint == ""


@pytest.mark.parametrize("cfg", [dict(tint_days=False), None])
def test_turned_off_nothing_is_tinted(app, cal, cfg):
    from assistant.calendar_ui.month_view import MonthView
    from assistant.config import HebrewCalendarConfig
    month = MonthView(cal)
    month.apply_hebrew_config(_hebrew(**cfg) if cfg is not None
                              else HebrewCalendarConfig(show_holidays=False))
    month.navigate(2026, 12)
    assert not any(c._day_tint for c in month._cells)
