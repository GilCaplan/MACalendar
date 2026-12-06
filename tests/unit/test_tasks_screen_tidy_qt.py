"""The PC Tasks screen, tidied (Gil, 2026-12-05: "tasks screen looks awkward").
What his screenshot showed, each pinned: "Sort _filter" (a single & is Qt's
shortcut mark), dark boxes round each title, a boxed ⋯ with an arrow, Back to
top under three rows, and a due chip reading 2026-12-07."""
from __future__ import annotations

import datetime as dt
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("day, said", [
    ("2026-12-05", "Today"), ("2026-12-06", "Tomorrow"), ("2026-12-04", "Yesterday"),
    ("2026-12-09", "Wednesday"), ("2026-12-14", "Mon 14 Dec"), ("2027-01-04", "Mon 4 Jan 2027"),
    ("", ""), ("soon", "soon"),
])
def test_a_due_day_reads_as_people_say_it(day, said):
    assert blocks.due_words(day, today=dt.date(2026, 12, 5)) == said


def test_the_tasks_screen_is_plain(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    for t in ("Buy shoes", "Read a chapter", "Call the bank"):
        api.post("/todos", json={"title": t, "list_name": "today", "source": "test"})
    p = TabPanel("tasks", "Tasks", TabClient(transport=go), sync=True)
    p.resize(840, 900)
    p.show()
    p.reload()
    qapp.processEvents()
    sort = p.findChild(QToolButton, "pg_cards_sort_filter")
    assert sort.text() == "Sort && filter"                     # drawn "Sort & filter", not "Sort _filter"
    more = next(b for b in p.findChildren(QToolButton, "pg_card_more") if b.text() == "⋯")
    assert "menu-indicator { image: none" in more.styleSheet() and "border: none" in more.styleSheet()
    card = p.findChild(blocks.QFrame, "pg_card")
    assert "QLabel { background: transparent; }" in card.styleSheet()
    top = p.findChild(QPushButton, "pg_back_to_top")
    assert top is None or not top.isVisibleTo(top.window()), "nothing to scroll back from"
    assert p.findChild(QToolButton, "pg_create").text() == "+  Add task"
