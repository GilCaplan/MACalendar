"""The PC UI review (Gil, 2026-12-06: "review the UI and look where it's
awkward / cluttered, pay attention to logic that dynamically changes the UI").
Found by rendering every screen at 1280 and 900 px in both themes; each fix is
held here by measuring the widget, not by reading its code."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QFontMetrics  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _host(qapp, w=600, h=400):
    from assistant.calendar_ui.styles import get_app_style
    host = QWidget()
    host.setStyleSheet(get_app_style(dark=True))
    host.resize(w, h)
    host.show()
    return host


def test_the_sidebar_calendar_shows_all_seven_days(qapp):
    """Qt's 36 px floor per column made seven 251 px in a 216 px view: Saturday was cut off."""
    from PyQt6.QtWidgets import QCalendarWidget, QTableView

    from assistant.calendar_ui.sidebar import Sidebar
    s = Sidebar()
    s.resize(240, 700)
    s.show()
    qapp.processEvents()
    tv = s.findChild(QCalendarWidget).findChild(QTableView)
    assert sum(tv.columnWidth(i) for i in range(7)) <= tv.viewport().width()
    assert tv.horizontalScrollBar().maximum() == 0


def test_a_week_title_that_does_not_fit_ends_in_an_ellipsis_inside_the_block(qapp):
    from assistant.calendar_ui import week_view
    host = _host(qapp)
    ev = {"id": 1, "title": "Hanukkah party at the Levins", "start_time": "17:00", "end_time": "18:00",
          "color": "#e84393"}
    for height, title in ((33, ev["title"]), (60, "Supercalifragilisticexpialidocious standup")):
        # one line; and the title-and-time layout, whose word is wider than the block
        b = week_view.EventBlock({**ev, "title": title}, font_size=11, parent=host)
        b.setGeometry(10, 10, 133, height)
        b.show()
        qapp.processEvents()
        text = b.text()
        assert "…" in text, (height, text)
        if b.textFormat() == Qt.TextFormat.PlainText:  # one line, drawn in the block's own font: it fits
            assert QFontMetrics(b.font()).horizontalAdvance(text) <= b.contentsRect().width()
    host.close()


def test_an_hour_long_day_event_reads_title_and_time_on_one_line(qapp):
    from assistant.calendar_ui import day_view
    host = _host(qapp, 800)
    ev = {"id": 2, "title": "Gym", "start_time": "18:00", "end_time": "19:00", "color": "#22c55e"}
    d = day_view.EventBlock(ev, parent=host)
    d._col_w = 600
    d.setGeometry(10, 10, 600, 30)
    d.show()
    qapp.processEvents()
    assert "Gym · 6p–7p" in d.text() and "<br>" not in d.text()
    d.setGeometry(10, 10, 600, 120)                 # a long one: title, then time on its own line
    qapp.processEvents()
    assert "<br>" in d.text()
    host.close()


def test_the_view_switch_keeps_its_words_at_the_narrowest_window(qapp):
    from tests.unit.test_toolbar_overlap import MIN_WINDOW_WIDTH, _hosted_toolbar
    win, host, bar = _hosted_toolbar(qapp)
    try:
        host.resize(MIN_WINDOW_WIDTH, 640)
        win._title_label.setText("Sunday, December 6, 2026  ·  כסלו תשפ״ז")
        for _ in range(3):
            qapp.processEvents()
        for mode in ("month", "week", "day", "agenda"):
            b = getattr(win, f"_view_btn_{mode}")
            assert b.width() >= QFontMetrics(b.font()).horizontalAdvance(b.text()) + 12, mode
        t = win._title_label
        assert t.text().endswith("…")                 # the title gives way, shortened
        assert QFontMetrics(t.font()).horizontalAdvance(t.text()) <= t.contentsRect().width()
    finally:
        host.close()


def test_a_weeks_all_day_chips_start_at_the_top_of_each_day(qapp):
    import datetime

    from assistant.calendar_ui.week_view import WeekView

    class _DB:
        def __getattr__(self, name):
            return lambda *a, **k: []
    v = WeekView(_DB())
    v.navigate(datetime.date(2026, 12, 6)) if hasattr(v, "navigate") else None
    v.refresh()
    for cell in v._allday_cells:
        lay = cell.layout()
        assert lay.count() == 0 or lay.itemAt(lay.count() - 1).spacerItem() is not None
