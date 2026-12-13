"""The result card's "go to" buttons (Gil, 2026-12-13: "on the bottom add
button to go to event … think about how to extend nicely when multiple events
are created"). One button for one row, one each for a few, and past three the
rest in a single menu. Each is CLICKED here — a handler called directly would
test nothing about the control."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton  # noqa: E402

from assistant.calendar_ui import thinking_panel as tp  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _rows(n, kind="event"):
    return [{"kind": kind, "id": 100 + i, "title": f"Dentist number {i}",
             "date": "2026-12-15", "start_time": "09:00"} for i in range(n)]


def _card(rows, qapp):
    card = tp._ResultCard({"message": "Done", "go_to": rows}, tp._Theme(True))
    card.show()
    return card


def _buttons(card):
    return [b for b in card.findChildren(QPushButton) if b.objectName().startswith("go_to")]


def test_one_row_gets_one_plain_button_and_clicking_it_says_which(qapp):
    card = _card(_rows(1), qapp)
    [btn] = _buttons(card)
    assert btn.text() == "Go to event · Tue 15 Dec"
    got = []
    card.open_item.connect(got.append)
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    assert [(g["kind"], g["id"]) for g in got] == [("event", 100)]


def test_a_few_rows_each_say_which_one_they_open(qapp):
    card = _card(_rows(3), qapp)
    texts = [b.text() for b in _buttons(card)]
    assert texts == [f"Dentist number {i} · Tue 15 Dec" for i in range(3)]
    got = []
    card.open_item.connect(got.append)
    QTest.mouseClick(_buttons(card)[1], Qt.MouseButton.LeftButton)
    assert got[0]["id"] == 101


def test_an_event_and_its_todo_are_told_apart(qapp):
    rows = [_rows(1)[0], {"kind": "todo", "id": 7, "title": "Call the plumber", "date": "2026-12-15"}]
    texts = [b.text() for b in _buttons(_card(rows, qapp))]
    assert texts == ["Dentist number 0 · Tue 15 Dec", "To-do · Call the plumber"]


def test_past_three_the_rest_are_one_menu_and_every_row_still_opens(qapp):
    card = _card(_rows(7), qapp)
    buttons = _buttons(card)
    assert len(buttons) == tp._ResultCard.GO_VISIBLE + 1
    more = buttons[-1]
    assert more.text() == "4 more…"
    actions = more.menu().actions()
    assert len(actions) == 4
    got = []
    card.open_item.connect(got.append)
    actions[-1].trigger()
    assert got[0]["id"] == 106


def test_no_rows_no_buttons(qapp):
    assert _buttons(_card([], qapp)) == []
    assert _buttons(_card([{"kind": "event", "title": "no id"}], qapp)) == []


def test_the_panel_passes_the_click_on(qapp):
    panel = tp.ThinkingPanel(None, dark=True)
    got = []
    panel.open_requested.connect(got.append)
    panel.begin("go") if hasattr(panel, "begin") else None
    panel.finish({"message": "Done", "go_to": _rows(1)})
    card = panel._result_card
    QTest.mouseClick(_buttons(card)[0], Qt.MouseButton.LeftButton)
    assert got and got[0]["id"] == 100
