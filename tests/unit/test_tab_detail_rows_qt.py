"""A timer's sessions on the Mac, by real clicks: opened from the card, one
added by hand, edited, split, and deleted after a Yes (No keeps it).
Invented timers, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QDate, Qt, QTime, QTimer  # noqa: E402
from PyQt6.QtGui import QAction  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def click(w):
    QApplication.processEvents()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def choose(w, name):
    """A card's button that sits under More (a crowded card): the menu's own
    entry, checked to be under the card's More, triggered as a pick does."""
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import QToolButton
    act = w.findChild(QAction, name)
    assert act is not None and isinstance(act.parent().parent(), QToolButton), name
    QApplication.processEvents()
    act.trigger()


def later(fn):
    """Run once a modal box is up (it blocks the click that opened it)."""
    QTimer.singleShot(0, fn)


def fill_and_save(dlg_host, values: dict):
    def go():
        dlg = dlg_host.edit_dialog
        if dlg is None:
            QTimer.singleShot(20, go)
            return
        for key, text in values.items():
            w = dlg.inputs[key]
            if isinstance(w, blocks.WhenInput):      # a picker: Set, then the day and time picked
                if not w.on:
                    click(w.set_btn)
                w.day.setDate(QDate.fromString(text[:10], "yyyy-MM-dd"))
                w.time.setTime(QTime.fromString(text[-5:], "HH:mm"))
                continue
            w.clear()
            QTest.keyClicks(w, text)
        dlg.accept()
    later(go)


def answer(host, which):
    def go():
        if host.confirm_box is None:
            QTimer.singleShot(20, go)
            return
        click(host.confirm_box.button(which))
    later(go)


def visible(dlg, cls, name):
    return [w for w in dlg.findChildren(cls, name) if w.isVisibleTo(dlg)]


def test_sessions_added_edited_split_and_deleted_by_clicking(qapp, api, tabs):
    tabs.act("timer", "timer.create", {"title": "Reading"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()
    click(p.findChild(QToolButton, "pg_card_detail_sessions"))
    cards = next(c for c in p.findChildren(blocks.Cards) if getattr(c, "detail_dialog", None))
    dlg = cards.detail_dialog

    fill_and_save(dlg, {"start_time": "2030-05-01 09:00", "end_time": "2030-05-01 11:00", "notes": "first"})
    click(visible(dlg, QPushButton, "pg_detail_add")[0])
    assert [w.text() for w in visible(dlg, QLabel, "pg_detail_minutes")] == ["120"]

    fill_and_save(dlg, {"end_time": "2030-05-01 10:00"})
    click(visible(dlg, QPushButton, "pg_detail_edit")[0])
    assert [w.text() for w in visible(dlg, QLabel, "pg_detail_minutes")] == ["60"]

    click(visible(dlg, QPushButton, "pg_detail_timer_session.split")[0])
    assert sorted(w.text() for w in visible(dlg, QLabel, "pg_detail_minutes")) == ["30", "30"]

    answer(dlg, QMessageBox.StandardButton.No)
    click(visible(dlg, QPushButton, "pg_detail_timer_session.delete")[0])
    assert len(visible(dlg, QLabel, "pg_detail_minutes")) == 2
    answer(dlg, QMessageBox.StandardButton.Yes)
    click(visible(dlg, QPushButton, "pg_detail_timer_session.delete")[0])
    assert len(visible(dlg, QLabel, "pg_detail_minutes")) == 1
    t = api.get("/timers").get_json()["timers"][0]["id"]
    assert len(api.get(f"/timers/{t}/sessions").get_json()["sessions"]) == 1
    dlg.close()


def test_a_card_is_drawn_in_its_items_colour(qapp, api, tabs):
    tabs.act("timer", "timer.create", {"title": "Reading"})
    t = api.get("/timers").get_json()["timers"][0]["id"]
    api.patch(f"/timers/{t}", json={"color": "#12ab34"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.show()
    p.reload()
    from PyQt6.QtWidgets import QFrame
    card = p.findChildren(QFrame, "pg_card")[0]
    assert "border-left: 4px solid #12ab34" in card.styleSheet()


def test_a_hard_reset_says_how_many_presses_it_discards(qapp, api, tabs):
    tabs.act("timer", "counter.create", {"title": "Cups"})
    c = api.get("/counters").get_json()["counters"][0]["id"]
    for _ in range(3):
        api.post(f"/counters/{c}/press", json={"delta": 1})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(1400, 900)
    p.show()
    p.reload()
    cards = next(x for x in p.findChildren(blocks.Cards) if x.findChild(QAction, "pg_card_counter.reset"))
    seen = []

    def go():
        if getattr(cards, "confirm_box", None) is None:
            QTimer.singleShot(20, go)
            return
        seen.append(cards.confirm_box.text())
        click(cards.confirm_box.button(QMessageBox.StandardButton.Yes))
    later(go)
    choose(cards, "pg_card_counter.reset")
    assert seen and seen[0].startswith("Discard the 3 unpaid presses of “Cups”?")
    assert api.get(f"/counters/{c}/presses").get_json()["presses"] == []


def test_a_day_and_time_are_picked_not_typed(qapp):
    """The form's day and time are the pickers ("Dec 17, 2026", "14:05"), not
    a typed "2026-12-17 14:05" (Gil, 2026-12-17). Empty stays empty until Set;
    the clear button empties it again; a stored value loads into them."""
    w = blocks.field_input({"type": "datetime"})
    w.show()
    assert w.value() == "" and not w.day.isVisible()
    click(w.set_btn)
    assert w.day.isVisible() and w.time.isVisible() and w.day.displayFormat() == "MMM d, yyyy"
    assert len(w.value()) == len("2026-12-17 14:05")
    w.day.setDate(QDate(2030, 5, 1))
    w.time.setTime(QTime(8, 15))
    assert w.value() == "2030-05-01 08:15"
    click(w.clear_btn)
    assert w.value() == "" and w.set_btn.isVisible()
    blocks.set_input(w, "2030-05-01 09:30")
    assert blocks.input_value(w) == "2030-05-01 09:30" and w.day.text() == "May 1, 2030"
    day = blocks.field_input({"type": "date"})
    blocks.set_input(day, "2030-05-01")
    assert blocks.input_value(day) == "2030-05-01" and not day.time.isVisibleTo(day)
    w.close()
