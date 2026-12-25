"""The one card design drawn on the Mac, by real clicks (critique #7, #6,
#16; Gil, 2026-12-24): a big figure, facts written "label value" with the
empty ones left off, one primary button and a delete last behind ⋯, a
running timer tinted and its totals ticking with it, task rows neutral but
for overdue and today, a Hebrew row right to left whole, and a click on a
row opening the task. Invented items only, the Flask test client."""
from __future__ import annotations

import datetime as dt
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFrame, QLabel, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.card_grid import CARD_MAX  # noqa: E402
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


def shown(name, tabs, width=1400, height=1000):
    p = TabPanel(name, name.title(), tabs, sync=True)
    p.resize(width, height)
    p.show()
    p.reload()
    for _ in range(3):
        QApplication.processEvents()
    return p


def test_a_card_has_a_big_figure_facts_after_their_labels_and_a_capped_width(qapp, api, tabs):
    c = api.post("/courses", json={"name": "Geology"}).get_json()["id"]
    api.post("/assignments", json={"course_id": c, "title": "Field report", "due_date": "2030-01-02"})
    p = shown("coursework", tabs)
    card = next(f for f in p.findChildren(QFrame, "pg_card") if "Field report" in
                f.findChild(QLabel, "pg_card_title").text())
    fig = card.findChild(QLabel, "pg_card_due_date")
    assert fig.text() == "Wed 2 Jan 2030" and "font-size: 26px" in fig.styleSheet()
    assert card.findChild(QLabel, "pg_card_course").text() == "Geology"
    assert card.findChild(QLabel, "pg_card_on_calendar") is None             # empty: left off
    assert card.width() <= CARD_MAX
    # one primary button (Done); To calendar and Delete behind ⋯, Delete last on its own
    assert [b.objectName() for b in card.findChildren(QPushButton)] == ["pg_card_assignment.toggle"]
    menu = card.findChild(QToolButton, "pg_card_more").menu()
    named = [a.objectName() for a in menu.actions() if a.objectName()]
    assert named[-1] == "pg_card_assignment.delete" and "pg_card_assignment.to_event" in named
    assert menu.actions()[-2].isSeparator()


def test_a_running_timer_is_tinted_and_the_totals_tick_with_its_card(qapp, api, tabs):
    tabs.act("timer", "timer.create", {"title": "Shed"})
    tid = api.get("/timers").get_json()["timers"][0]["id"]
    tabs.act("timer", "timer.toggle", {"running": False}, tid)
    p = shown("timer", tabs)
    card = p.findChildren(QFrame, "pg_card")[0]
    assert "background: rgba(" in card.styleSheet()                          # tinted while running
    totals = p.findChildren(blocks.SessionTotals)[0]
    assert totals._tick.isActive()
    def shows():
        return (card.findChild(QLabel, "pg_card_today_seconds").text(), totals.findChild(QLabel, "pg_totals_seconds").text())

    QTest.qWait(2200)
    # the same second, both; each is redrawn on its own tick, a few milliseconds apart
    for _ in range(40):
        if shows()[0] == shows()[1]:
            break
        QTest.qWait(50)
    clock, tracked = shows()
    assert clock == tracked and clock != "0:00:00"
    assert totals.findChild(QLabel, "pg_totals_today").text().startswith(f"Today: {clock}")
    QTest.mouseClick(p.findChild(QPushButton, "pg_card_timer.toggle"), Qt.MouseButton.LeftButton)
    assert not p.findChildren(blocks.SessionTotals)[0]._tick.isActive()     # stopped: nothing ticks


def test_task_rows_are_neutral_but_for_overdue_and_today_and_hebrew_rows_turn_whole(qapp, api, tabs):
    today = dt.date.today()
    for title, due in (("Late one", today - dt.timedelta(days=2)), ("Now one", today),
                       ("Later one", today + dt.timedelta(days=3)), ("\u05dc\u05e7\u05e0\u05d5\u05ea \u05dc\u05d7\u05dd", None)):
        tabs.act("tasks", "todo.create", {"title": title})
        tid = next(t["id"] for t in api.get("/todos?list=all").get_json() if t["title"] == title)
        tabs.act("tasks", "todo.update", {"list": "today", "due_date": str(due) if due else None}, tid)
    p = shown("tasks", tabs)
    rows = {f.findChild(QLabel, "pg_card_title").text(): f for f in p.findChildren(QFrame, "pg_card")}
    assert blocks.DUE_OVERDUE in rows["Late one"].styleSheet()
    assert blocks.DUE_TODAY in rows["Now one"].styleSheet()
    later = rows["Later one"].styleSheet()
    assert blocks.DUE_OVERDUE not in later and blocks.DUE_TODAY not in later
    hebrew = rows["\u05dc\u05e7\u05e0\u05d5\u05ea \u05dc\u05d7\u05dd"]
    assert hebrew.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert rows["Later one"].layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert p._body.maximumWidth() == 960 + 48                                # the tab's own width


def test_a_click_on_a_task_row_opens_it(qapp, api, tabs, monkeypatch):
    tabs.act("tasks", "todo.create", {"title": "Water the plants"})
    tid = api.get("/todos?list=all").get_json()[0]["id"]
    tabs.act("tasks", "todo.update", {"list": "today"}, tid)
    p = shown("tasks", tabs)
    opened = []
    monkeypatch.setattr(blocks.Cards, "_edit", lambda self, item: opened.append(item["title"]))
    p.reload()
    QApplication.processEvents()
    row = next(f for f in p.findChildren(QFrame, "pg_card") if f.isVisible())
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.rect().center())
    assert opened == ["Water the plants"]


def test_a_total_adds_a_second_per_second_for_each_running_session():
    assert blocks.ticked(3600, 2, 1000.0, now=1010.0) == 3620
    assert blocks.ticked(3600, 0, 1000.0, now=1010.0) == 3600
    assert blocks.ticked(5, 1, None, now=1010.0) == 5                         # an older hub: as read
    assert blocks.today_line({"seconds": 60, "ticking": 1}, 1000.0, now=1005.0).startswith("Today: 0:01:05")
