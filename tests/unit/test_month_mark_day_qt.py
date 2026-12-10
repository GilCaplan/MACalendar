"""A day on the month is MARKED by clicking it, and a second click clears it;
nothing marks one for you. Week and Day then open on the marked day, and with
nothing marked they stay where they were — paging months ahead does not drag
them along (Gil, 2026-12-10: "it shouldnt auto select, i need to select, and
pressing again cancels it"). The phone does the same: MonthGridView's
markedDate, held by test_month_mark_day_ios below. Real mouse clicks only."""
from __future__ import annotations

import datetime
import os
import pathlib

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    cfg = load_config().model_copy(deep=True)
    cfg.ui.start_view = "month"
    w = CalendarWindow(config=cfg)
    w.resize(1200, 900)
    w.show()
    yield w
    w.close()
    w.deleteLater()


def _cell(w, date):
    return next(c for c in w._month_view._cells if c.date == date)


def _click(cell):
    # two separate clicks, not one double-click
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    QTest.mouseClick(cell, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))


def _page_months(w, n):
    for _ in range(n):
        w._on_next()


def test_nothing_is_marked_until_you_click(win):
    assert win._month_view.marked_date is None
    assert not any(c._selected for c in win._month_view._cells)


def test_a_click_marks_and_a_second_click_clears(win):
    _page_months(win, 3)
    target = win._current_date.replace(day=14)
    _click(_cell(win, target))
    assert win._month_view.marked_date == target and _cell(win, target)._selected
    _click(_cell(win, target))
    assert win._month_view.marked_date is None and not _cell(win, target)._selected


@pytest.mark.parametrize("second", ["dblclick", "press"])
def test_a_double_click_leaves_the_day_marked(win, second):
    # A real double-click is a click and then either a double-click event or
    # a second press inside the interval; both mean ONE click here.
    target = win._current_date.replace(day=10)
    cell = _cell(win, target)
    _click(cell)
    if second == "dblclick":
        QTest.mouseDClick(cell, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))
    else:
        QTest.mouseClick(cell, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))
    assert win._month_view.marked_date == target


def test_week_and_day_open_on_the_marked_day(win):
    _page_months(win, 4)
    target = win._current_date.replace(day=20)
    _click(_cell(win, target))
    win._set_view("week")
    assert win._current_date == target
    win._set_view("month")
    win._set_view("day")
    assert win._current_date == target


def test_with_nothing_marked_paging_the_month_does_not_move_week(win):
    today = datetime.date.today()
    _page_months(win, 5)
    win._set_view("week")
    assert win._current_date == today


def test_today_clears_the_mark(win):
    _page_months(win, 2)
    _click(_cell(win, win._current_date.replace(day=9)))
    win._on_today()
    assert win._month_view.marked_date is None


def test_month_mark_day_ios():
    cal = ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Calendar"
    grid = (cal / "MonthGridView.swift").read_text()
    tab = (cal / "CalendarTabView.swift").read_text()
    # the grid holds an OPTIONAL mark, and a tap on the marked day clears it
    assert "@Binding var markedDate: Date?" in grid
    assert "markedDate = nil" in grid
    # the mark is drawn as a square
    assert "RoundedRectangle(cornerRadius: 4)" in grid
    # Week/Day go to the mark; a jump elsewhere lets it go
    assert "let m = nav.markedDate" in tab
    assert "markedDate = nil\n        selectedDate = date" in tab
