"""The fixes from the desktop UI critique of 2026-12-24, on the real window with
real clicks: what was wrong is in each test's first line."""
from __future__ import annotations

import datetime
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.actions.calendar.intent import CalendarIntent  # noqa: E402
from assistant.calendar_ui import styles  # noqa: E402
from assistant.calendar_ui.allday_pill import TodoPill  # noqa: E402
from assistant.calendar_ui.stack_layout import INDENT, NAME_H, stacked_layout  # noqa: E402

LEFT = Qt.MouseButton.LeftButton
TODAY = datetime.date.today()


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, fresh_calendar):
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    w = CalendarWindow(config=load_config().model_copy(deep=True))
    w.resize(1280, 800)
    w.show()
    app.processEvents()
    yield w
    w.close()


def _contrast(a: str, b: str) -> float:
    x, y = sorted((styles._relative_luminance(a), styles._relative_luminance(b)))
    return (y + 0.05) / (x + 0.05)


def test_the_sidebar_reads_after_a_live_theme_switch(win):
    """The rows' ink comes from the window's own `_dark`: a caller that only
    passed the theme left white names on cream."""
    for dark, ground in ((False, styles.GRAY_BG), (True, styles.D_GRAY_BG)):
        win._apply_theme(dark)
        for btn in (win._view_btn_tasks, win._view_btn_timer, win._sidebar.more_btn):
            assert _contrast(btn.ink, ground) > 4.5, (dark, btn.text())
    QTest.mouseClick(win._theme_btn, LEFT)
    assert _contrast(win._view_btn_tasks.ink, styles.GRAY_BG) > 4.5


def test_an_unticked_box_is_drawn(app):
    """In Settings an unticked switch had no box: it read as a line of text."""
    from PyQt6.QtWidgets import QCheckBox, QWidget
    for dark in (True, False):
        host = QWidget()
        host.setStyleSheet(styles.get_app_style(dark))
        box = QCheckBox("Mute", host)
        host.resize(200, 40)
        box.move(10, 10)
        host.show()
        app.processEvents()
        img = host.grab().toImage()
        ground = img.pixelColor(150, 35).name()
        row = {img.pixelColor(x, 10 + box.height() // 2).name() for x in range(10, 27)}
        assert max(_contrast(c, ground) for c in row) > 3, dark
        host.close()


def test_the_rail_leaves_no_empty_column(app, win, monkeypatch):
    """The sidebar folded to icons and the splitter kept its 240 px."""
    monkeypatch.setattr(type(win._panels["ask"]), "wants_rail", True)      # its chats are listed by the API
    win._set_view("ask")
    app.processEvents()
    side = win._sidebar
    assert side.rail and win._stack.x() - side.width() <= 2
    win._set_view("week")
    app.processEvents()
    assert not side.rail and side.width() == side.WIDE_W and win._stack.x() - side.width() <= 2


def test_a_narrow_window_folds_the_sidebar(app, win):
    win.resize(1024, 700)
    app.processEvents()
    assert win._sidebar.rail and win._stack.width() > 950
    win.resize(1280, 800)
    app.processEvents()
    assert not win._sidebar.rail


def test_calendar_controls_are_on_the_calendar_only(win):
    for mode, on in (("tasks", False), ("translate", False), ("month", True)):
        win._set_view(mode)
        assert win._seg_group.isVisible() is on, mode
        assert (win._sidebar._new_btn.objectName() == "primary") is on, mode


def test_a_tab_under_more_is_shown_while_you_are_on_it(app, win):
    side = win._sidebar
    assert not side.more_open and side.under_more(win._view_btn_translate)
    win._set_view("translate")
    assert side.more_open and win._view_btn_translate.isVisible()
    win._set_view("week")
    assert not side.more_open                            # it was opened for the tab
    QTest.mouseClick(side.more_btn, LEFT)
    win._set_view("translate")
    win._set_view("week")
    assert side.more_open                                # opened by hand: it stays


def test_a_long_todo_stays_on_its_day_and_opens(app, win, monkeypatch):
    """It was drawn over three days, and a click went through it."""
    tid = win._db.create_todo("Write to the building manager about the broken light on the stairs",
                              due_date=TODAY.isoformat())
    win._set_view("week")
    win._week_view.refresh()
    app.processEvents()
    col = next(c for c in win._week_view._day_columns if c.date == TODAY)
    cell = win._week_view._allday_cells[win._week_view._day_columns.index(col)].layout()
    laid = [cell.itemAt(i).widget() for i in range(cell.count())]
    pill = next(p for p in laid if isinstance(p, TodoPill) and p.event["id"] == tid)
    assert pill.width() <= col.width()
    at = pill.mapTo(win, QPoint(0, 0)).x() - col.mapTo(win, QPoint(0, 0)).x()
    assert 0 <= at <= 4
    seen = []
    monkeypatch.setattr(win, "show_todo", seen.append)
    QTest.mouseClick(pill, LEFT)
    assert seen == [tid]


def _lay(*spans, width=140, hour=30):
    events = [{"title": n, "start_time": a, "end_time": b} for n, a, b in spans]
    out = stacked_layout(events, width, hour, 20, 2, 2, 8,
                         lambda t: int(t[:2]) * 60 + int(t[3:]), mode="indent")
    return {p.event["title"]: p for p in out}


def _apart(a, b) -> bool:
    return a.x + a.w <= b.x or b.x + b.w <= a.x or a.top + a.height <= b.top or b.top + b.height <= a.top


def test_every_overlapping_event_keeps_room_for_its_name():
    """A card's name was written under the next card."""
    p = _lay(("one", "11:00", "12:30"), ("two", "11:45", "12:45"))
    assert p["two"].x - p["one"].x == INDENT                       # room above the second: indented
    assert p["one"].label_top + p["one"].label_cut <= 45 - NAME_H and p["one"].label_cut
    p = _lay(("one", "11:00", "12:00"), ("two", "11:15", "12:15"))
    assert _apart(p["one"], p["two"])                              # none: side by side
    p = _lay(("a", "09:00", "11:00"), ("b", "09:30", "11:30"), ("c", "10:00", "12:00"))
    assert _apart(p["a"], p["b"]) and _apart(p["b"], p["c"]) and _apart(p["a"], p["c"])


def test_a_day_of_work_keeps_its_width_under_its_meetings():
    p = _lay(("Work", "09:00", "17:00"), ("a", "10:00", "11:00"), ("b", "10:00", "11:00"), ("c", "13:00", "14:00"))
    assert p["Work"].w == 136 and p["Work"].depth == 0
    assert _apart(p["a"], p["b"]) and p["c"].x == p["Work"].x + INDENT
    assert all(p[n].depth > 0 for n in "abc")


def test_translate_fits_a_small_window(app, win):
    """Seven boxes in its header ran off a 1024 px window."""
    win.resize(1024, 700)
    win._set_view("translate")
    app.processEvents()
    v = win._panels["translate"]
    assert not v.look.isVisible()
    QTest.mouseClick(v.options_btn, LEFT)
    app.processEvents()
    for w in (v.options_btn, v.direction, v.output, v.fonts_btn, v.size, v.signatures, v.names):
        right = w.mapTo(v, QPoint(w.width(), 0)).x()
        assert w.isVisible() and right <= v.width(), w
    QTest.mouseClick(v.mode_text, LEFT)
    assert not v.look.isVisible() and not v.options_btn.isVisible()


def test_all_day_is_one_click(app, win):
    """An all-day event could only be made by setting 12:00 AM to 11:59 PM."""
    from assistant.calendar_ui.event_dialog import EventDialog
    d = EventDialog(win, db=win._db)
    d.show()
    QTest.keyClicks(d._title, "Day off")
    QTest.mouseClick(d._all_day, LEFT, pos=QPoint(8, d._all_day.height() // 2))
    assert d._all_day.isChecked() and not d._start.isEnabled() and not d._end.isEnabled()
    d._on_save()
    assert (d.event_data["start_time"], d.event_data["end_time"]) == ("00:00", "23:59")
    again = EventDialog(win, event={**d.event_data, "id": 1}, db=win._db)
    again.show()
    assert again._all_day.isChecked()
    QTest.mouseClick(again._all_day, LEFT, pos=QPoint(8, again._all_day.height() // 2))
    again._on_save()
    assert again.event_data["start_time"] == "09:00" and again.event_data["end_time"] != "23:59"


def test_a_repeating_events_rows_do_not_overlap(app, win):
    """Its Notes box was drawn into the Repeat row."""
    from assistant.calendar_ui.event_dialog import EventDialog
    win._db.create_event(CalendarIntent(title="Swim", date=TODAY.isoformat(), start_time="07:00",
                                        end_time="08:00", recurrence="weekly"))
    d = EventDialog(win, event=win._db.get_events_for_day(TODAY)[0], db=win._db)
    d.show()
    app.processEvents()
    notes = d._description.mapTo(d, QPoint(0, d._description.height())).y()
    assert notes < d._repeat.mapTo(d, QPoint(0, 0)).y()
    d.close()


def test_agenda_lists_todos_and_marks_what_repeats(app, win, monkeypatch):
    """A day with only a to-do was skipped, and a series looked like one event."""
    day = TODAY + datetime.timedelta(days=2)
    win._db.create_event(CalendarIntent(title="Swim", date=TODAY.isoformat(), start_time="07:00",
                                        end_time="08:00", recurrence="weekly"))
    tid = win._db.create_todo("לקנות חלב", due_date=day.isoformat())
    win._set_view("agenda")
    view = win._agenda_view
    view.refresh()
    app.processEvents()
    assert day in [h.date for h in view._headers]
    assert view._rows[0]._repeat.pixmap() and not view._rows[0]._repeat.pixmap().isNull()
    note = next(n for n in view._notes if n.text == "לקנות חלב")
    assert note.layoutDirection() == Qt.LayoutDirection.RightToLeft
    seen = []
    monkeypatch.setattr(win, "show_todo", seen.append)
    QTest.mouseClick(note, LEFT)
    assert seen == [tid]


def test_day_has_a_side_when_there_is_width(app, win, monkeypatch):
    late = win._db.create_todo("Return the drill", due_date=(TODAY - datetime.timedelta(days=3)).isoformat())
    win._db.create_todo("Water the plants", due_date=TODAY.isoformat())
    win._current_date = TODAY
    win._set_view("day")
    view = win._day_view
    view.navigate(TODAY)
    app.processEvents()
    assert view._side.isVisible()
    said = {line.text(): line for line in view._side.lines}
    assert {"Water the plants", "Return the drill"} <= set(said)
    strip = view._allday_strip_layout           # what is laid out: a chip taken away is deleted later
    assert not [i for i in range(strip.count()) if isinstance(strip.itemAt(i).widget(), TodoPill)]
    seen = []
    monkeypatch.setattr(win, "show_todo", seen.append)
    QTest.mouseClick(said["Return the drill"], LEFT)
    assert seen == [late]
    win.resize(900, 700)
    win._set_view("day")
    view.resize(700, 600)
    app.processEvents()
    assert not view._side.isVisible() or view.width() >= view.SIDE_FROM
