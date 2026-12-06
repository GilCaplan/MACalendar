"""A named delete on the Mac, by real clicks: the card's Delete asks
"Delete <title>?" first, No keeps the item, Yes deletes it and nothing else.
Invented timers, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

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


def answer(cards, which, seen):
    """Click Yes or No on the question once it is on screen."""
    def go():
        box = next((c.confirm_box for c in cards if getattr(c, "confirm_box", None)), None)
        if box is None:
            QTimer.singleShot(20, go)
            return
        seen.append(box.text())
        click(box.button(which))
    QTimer.singleShot(0, go)


def test_delete_asks_first_and_no_keeps_it(qapp, api, tabs):
    tabs.act("timer", "timer.create", {"title": "Reading"})
    tabs.act("timer", "timer.create", {"title": "Writing"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()
    # a trash icon since 2026-12-06 (the timer card's option B), named for what it does
    from PyQt6.QtWidgets import QToolButton
    dels = p.findChildren(QToolButton, "pg_card_timer.delete")
    assert len(dels) == 2 and all(b.accessibleName() == "Delete" and b.toolTip() == "Delete" for b in dels)

    seen: list[str] = []
    answer(p.findChildren(blocks.Cards), QMessageBox.StandardButton.No, seen)
    click(dels[0])
    assert seen and seen[0].startswith("Delete “") and "sessions go with it" in seen[0]
    assert len(api.get("/timers").get_json()["timers"]) == 2

    first = seen[0].split("“")[1].split("”")[0]
    seen.clear()
    answer(p.findChildren(blocks.Cards), QMessageBox.StandardButton.Yes, seen)
    click(p.findChildren(QToolButton, "pg_card_timer.delete")[0])
    left = [t["title"] for t in api.get("/timers").get_json()["timers"]]
    assert len(left) == 1 and first not in left


def test_the_question_names_the_item_as_plain_text():
    text = blocks.confirm_text("todo.delete", "<b>x</b>", "")
    assert text == "Delete “<b>x</b>”?"
    assert blocks.confirm_text("counter.cashout", "x").startswith("Mark everything")
    assert blocks.action_text("course.delete") == "Delete"
