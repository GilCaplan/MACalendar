"""Week and Day hour lines in the dark theme (Gil, 2026-12-06: "the outline is
too bright, hard to see, can you darken it"): a grey line read LIGHTER than a
teal or gold day tint under it. Measured on the painted column: the line is
darker than the cell beside it, on a tinted day."""
from __future__ import annotations

import datetime
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("tint", ["", "#14b8a6", "#d4a72c"])          # none, a teal day, a gold one
def test_a_dark_hour_line_is_darker_than_its_cell(qapp, tint):
    from assistant.calendar_ui import styles
    from assistant.calendar_ui.week_view import DayColumn
    was = styles._dark
    styles._dark = True
    try:
        col = DayColumn(datetime.date(2026, 12, 7))
        col._day_tint = tint
        col.resize(140, int(col.hour_height * 4))
        img = col.grab().toImage()
        h = int(col.hour_height)
        line = QColor(img.pixel(60, h)).lightness()
        cell = QColor(img.pixel(60, h + h // 2)).lightness()
        assert line < cell, (tint, line, cell)
    finally:
        styles._dark = was
