"""A day's first all-day event is a full block; every further one is a chip on
the grid under its name, never in the strip (Gil, 2026-12-24, DEVQA Q103)."""
from __future__ import annotations

import datetime
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui import day_view, week_view  # noqa: E402
from assistant.calendar_ui.feed_events import own_all_day, split_all_day  # noqa: E402
from assistant.calendar_ui.stack_layout import CHIP_H, MODES, stacked_layout  # noqa: E402

LEFT = Qt.MouseButton.LeftButton
DAY = datetime.date(2026, 11, 4)


def _ev(i, title, start="00:00", end="23:59", **kw):
    return {"id": i, "title": title, "date": DAY.isoformat(), "start_time": start, "end_time": end,
            "color": "#64748b", **kw}


def _min(t):
    return int(t[:2]) * 60 + int(t[3:])


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=["week", "day"])
def grid(app, request):
    g = week_view.DayColumn(DAY) if request.param == "week" else day_view.DayTimeline(DAY)
    g.resize(300, g.height())
    g.show()
    app.processEvents()
    yield g
    g.close()


def test_the_one_made_first_keeps_its_block():
    blocks, chips = own_all_day([_ev(7, "later"), _ev(3, "first"), _ev(9, "lunch", "12:00", "13:00"), _ev(8, "last")])
    assert [e["id"] for e in blocks] == [3, 9] and [e["id"] for e in chips] == [7, 8]
    assert own_all_day([_ev(1, "only"), _ev(2, "x", "09:00", "10:00")])[1] == []


def test_a_shared_all_day_event_still_goes_to_the_strip():
    rows = [_ev(1, "theirs", shared=True), _ev(2, "mine"), _ev(3, "feed", source="ics")]
    timed, strip = split_all_day(rows)
    assert [e["id"] for e in timed] == [2] and [e["id"] for e in strip] == [1, 3]
    assert own_all_day(rows)[1] == []


@pytest.mark.parametrize("mode", [m for m, _ in MODES])
def test_chips_sit_near_the_top_under_the_first_ones_name(mode):
    out = stacked_layout([_ev(1, "a"), _ev(2, "b"), _ev(3, "c"), _ev(4, "work", "09:00", "17:00")],
                         160, 34, 20, 2, 2, 8, _min, mode=mode)
    by = {p.event["id"]: p for p in out}
    assert not by[1].chip and by[1].height > 23 * 34
    assert [p.event["id"] for p in out if p.chip] == [2, 3]
    assert by[2].height == by[3].height == CHIP_H
    assert by[2].top + CHIP_H <= by[3].top and by[3].top + CHIP_H < 6 * 34      # rows, before 6 AM
    if not by[1].band:
        assert by[1].top + by[1].height - by[1].label_cut <= by[2].top          # its name ends above them
    assert by[2].x + by[2].w <= 160


def test_a_block_a_chip_covers_moves_its_text_clear():
    out = stacked_layout([_ev(1, "a"), _ev(2, "b"), _ev(3, "early", "01:30", "05:00")],
                         160, 34, 20, 2, 2, 8, _min, mode="indent")
    by = {p.event["id"]: p for p in out}
    assert by[3].top + by[3].label_top >= by[2].top + by[2].height


def test_a_chip_opens_with_one_click_and_has_no_edges_to_pull(app, grid):
    """Pulling a chip's edge would have written its few pixels as its hours."""
    grid.load_events([_ev(1, "first"), _ev(2, "second"), _ev(3, "work", "09:00", "10:00")])
    app.processEvents()
    chip = next(w for w in grid._event_widgets if w._chip)
    assert chip.event["id"] == 2 and "second" in chip.text() and chip.height() == CHIP_H
    opened, resized = [], []
    grid.event_clicked.connect(lambda e: opened.append(e["id"]))
    grid.event_rescheduled.connect(lambda *a: resized.append(a))
    centre = chip.mapTo(grid, chip.rect().center())
    assert grid.childAt(centre) is chip                       # nothing drawn over it
    QTest.mouseClick(chip, LEFT)
    for y in (1, CHIP_H - 1):
        QTest.mousePress(chip, LEFT, pos=QPoint(40, y))
        QTest.mouseRelease(chip, LEFT, pos=QPoint(40, y))
    app.processEvents()
    assert opened == [2, 2, 2] and resized == []


def test_a_chip_follows_the_width_of_its_column(app, grid):
    grid.load_events([_ev(1, "first"), _ev(2, "second")])
    chip = next(w for w in grid._event_widgets if w._chip)
    grid.resize(220, grid.height())
    app.processEvents()
    assert chip.geometry().right() < 220 and chip.height() == CHIP_H
