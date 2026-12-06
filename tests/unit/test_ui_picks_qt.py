"""Gil's picks from the UI review page (2026-12-06):
1. overlapping events: all four layouts, chosen in Settings like the mic (C the default);
2. the timer card: one big Start / Stop and same-size icons, aligned;
3. Month: dates at the Month size, chips capped so their text stays inside."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.stack_layout import BAND_W, INDENT, MODES, stacked_layout  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _min(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


DAY = [{"title": "Work hours", "start_time": "09:00", "end_time": "17:00"},
       {"title": "Standup", "start_time": "09:00", "end_time": "10:00"},
       {"title": "Lunch", "start_time": "13:00", "end_time": "14:30"},
       {"title": "Gym", "start_time": "18:00", "end_time": "19:00"}]


def _lay(mode):
    out = stacked_layout(DAY, 600, 60, 20, 4, 4, 10, _min, read_step=120, mode=mode)
    return {pl.event["title"]: pl for pl in out}


def test_four_layouts_and_indent_is_the_default():
    from assistant.config import UIConfig
    assert [m for m, _ in MODES] == ["indent", "stack", "lanes", "band"]
    assert UIConfig().overlap_layout == "indent"


def test_indent_steps_evenly_and_moves_a_covered_name_down():
    p = _lay("indent")
    assert p["Standup"].x - p["Work hours"].x == INDENT and p["Lunch"].x - p["Work hours"].x == 2 * INDENT
    assert p["Work hours"].label_top >= 60 - 2           # below the standup over its start
    assert p["Gym"].x == 4 and p["Gym"].w == 592           # alone: the whole width


def test_lanes_split_the_width_and_never_overlap():
    p = _lay("lanes")
    assert p["Work hours"].x + p["Work hours"].w <= p["Standup"].x
    assert p["Standup"].x == p["Lunch"].x                  # the second lane, reused once free


def test_a_long_event_with_short_ones_on_it_is_a_band():
    p = _lay("band")
    assert p["Work hours"].band and p["Work hours"].w == BAND_W
    assert p["Standup"].x >= p["Work hours"].x + BAND_W and not p["Standup"].band
    alone = stacked_layout(DAY[:1], 600, 60, 20, 4, 4, 10, _min, mode="band")
    assert not alone[0].band                               # nothing on it: a normal card


def test_a_rebuilt_day_keeps_the_settings(qapp):
    """Day built a new timeline per day with no settings: the font size and the layout were lost."""
    import datetime

    from assistant.calendar_ui.day_view import DayView
    from assistant.config import UIConfig

    class _DB:
        def __getattr__(self, name):
            return lambda *a, **k: []
    v = DayView(_DB())
    ui = UIConfig(overlap_layout="band")
    v.apply_ui_config(ui)
    v.navigate(datetime.date(2026, 12, 7)) if hasattr(v, "navigate") else v.set_date(datetime.date(2026, 12, 7))
    assert v._timeline._ui_config is ui


def test_the_timer_card_is_one_big_button_and_aligned_icons(qapp, fresh_calendar):
    from assistant.api.server import create_app
    from assistant.calendar_ui.playground.panel import TabPanel
    from assistant.playground.client import TabClient
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tid = api.post("/timers", json={"title": "Design", "hourly_rate": 10}).get_json()["id"]
    api.post(f"/timers/{tid}/start", json={})
    p = TabPanel("timer", "Timer", TabClient(transport=go), sync=True)
    p.resize(800, 900)
    p.show()
    p.reload()
    qapp.processEvents()
    stop = p.findChild(QPushButton, "pg_card_timer.toggle")
    assert stop.text() == "Stop" and "#e5484d" in stop.styleSheet()
    icons = [b for b in p.findChildren(QToolButton) if b.objectName() in
             ("pg_card_edit", "pg_card_detail_sessions", "pg_card_timer.delete")]
    assert [b.accessibleName() for b in sorted(icons, key=lambda b: b.x())] == ["Edit", "Sessions", "Delete"]
    assert len({(b.width(), b.height()) for b in icons}) == 1          # one size
    centres = {b.geometry().center().y() for b in icons} | {stop.geometry().center().y()}
    assert max(centres) - min(centres) <= 1                           # one line


def test_month_chips_keep_their_text_inside_at_a_large_month_size(qapp):
    import datetime

    from PyQt6.QtGui import QFont, QFontMetrics

    from assistant.calendar_ui import month_view
    from assistant.config import UIConfig

    class _DB:
        def __getattr__(self, name):
            return lambda *a, **k: []
    v = month_view.MonthView(_DB())
    v.apply_ui_config(UIConfig(font_month=19))
    v.navigate(2026, 12)
    cell = v._cells[0]                     # a cell of this month's grid, not an old one awaiting deletion
    cell._events = [{"id": 1, "title": "Parashat Mikeitz and more", "date": "2026-12-12",
                     "start_time": "09:00", "end_time": "10:00"}]
    cell._render_pills()
    pill = cell.findChild(month_view.EventPill)
    assert pill._font_size <= month_view.PILL_MAX_PT
    f = QFont(pill.font())
    f.setPointSize(pill._font_size)
    assert QFontMetrics(f).height() <= pill.height() - 2              # the line fits inside the chip
    assert cell._num_label._font_size == 20                          # the date keeps the Month size
    _ = datetime
