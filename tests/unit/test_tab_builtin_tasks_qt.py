"""The described Tasks tab on the Mac, by real clicks: Up moves a task in its
list, and Clear all asks with the count before it deletes the done ones (No
keeps them). Invented tasks, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def click(w):
    QApplication.processEvents()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def test_up_and_a_counted_clear_all(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    for title in ("First", "Second", "Third"):
        tabs.act("tasks", "todo.create", {"title": title})
    todos = api.get("/todos?list=all").get_json()
    for t in todos:
        tabs.act("tasks", "todo.update", {"list": "today"}, t["id"])
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    titles = lambda c: [w.text() for w in c.findChildren(QLabel) if w.text() in ("First", "Second", "Third")]  # noqa: E731
    assert titles(today) == ["First", "Second", "Third"]
    click(today.findChildren(QPushButton, "pg_card_todo.up")[1])
    today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    assert titles(today) == ["Second", "First", "Third"]

    for _ in range(2):
        today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
        click(today.findChildren(QPushButton, "pg_card_todo.toggle")[0])
    done = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "done")
    clear = done.findChild(QPushButton, "pg_cards_clear")
    assert clear.text() == "Clear all (2)"
    seen = []

    def answer(which):
        def run():
            if getattr(done, "confirm_box", None) is None:
                QTimer.singleShot(20, run)
                return
            seen.append(done.confirm_box.text())
            click(done.confirm_box.button(which))
        QTimer.singleShot(0, run)
    answer(QMessageBox.StandardButton.No)
    click(clear)
    assert seen == ["Delete all 2 completed tasks?"]
    assert len(api.get("/todos?list=all&include_completed=true").get_json()) == 3
    answer(QMessageBox.StandardButton.Yes)
    click(clear)
    assert [t["title"] for t in api.get("/todos?list=all&include_completed=true").get_json()] == ["Third"]
