"""The Timer description drawn on the Mac: cards with a ticking clock and
buttons that act, by real clicks. Invented timers only, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground.blocks import fmt_value  # noqa: E402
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


def test_a_running_duration_ticks_from_when_it_was_read():
    item = {"running": True, "as_of": 1000.0, "currency": "EUR"}
    assert fmt_value("duration", 59, item, now=1002.0) == "0:01:01"
    assert fmt_value("duration", 3600, {"running": False}, now=99999) == "1:00:00"
    assert fmt_value("money", 12.5, item) == "12.50 EUR"
    assert fmt_value("count", 3.0, item) == "3"


def test_timers_and_counters_are_made_started_and_pressed_by_clicking(qapp, api, tabs):
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()
    forms = p.findChildren(QLineEdit, "pg_input_title")
    QTest.keyClicks(forms[0], "Writing")
    click([b for b in p.findChildren(QPushButton, "pg_submit") if b.text() == "New timer"][0])
    QTest.keyClicks(p.findChildren(QLineEdit, "pg_input_title")[1], "Glasses of water")
    click([b for b in p.findChildren(QPushButton, "pg_submit") if b.text() == "New counter"][0])
    titles = [lab.text() for lab in p.findChildren(QLabel)]
    assert "Writing" in titles and "Glasses of water" in titles

    start = p.findChild(QPushButton, "pg_card_timer.toggle")
    assert start.text() == "Start"
    click(start)
    assert p.findChild(QPushButton, "pg_card_timer.toggle").text() == "Stop"
    assert api.get("/timers").get_json()["timers"][0]["running"] is not None
    click(p.findChild(QPushButton, "pg_card_timer.toggle"))
    assert api.get("/timers").get_json()["timers"][0]["running"] is None

    click(p.findChild(QPushButton, "pg_card_counter.add"))
    click(p.findChild(QPushButton, "pg_card_counter.add"))
    click(p.findChild(QPushButton, "pg_card_counter.subtract"))
    assert p.findChild(QLabel, "pg_card_count").text() == "1"
    assert api.get("/counters").get_json()["counters"][0]["count"] == 1


def test_edit_a_counter_cash_it_out_and_open_its_days(qapp, api, tabs, monkeypatch):
    from assistant.calendar_ui.playground import blocks
    tabs.act("timer", "counter.create", {"title": "Rides"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()

    def fill(dlg):
        dlg.inputs["title"].clear()
        QTest.keyClicks(dlg.inputs["title"], "Carpool")
        dlg.inputs["price_per_unit"].clear()
        QTest.keyClicks(dlg.inputs["price_per_unit"], "12")
        return 1
    monkeypatch.setattr(blocks.EditDialog, "exec", fill)
    click(p.findChild(QPushButton, "pg_card_edit"))
    got = api.get("/counters").get_json()["counters"][0]
    assert (got["title"], got["price_per_unit"]) == ("Carpool", 12)
    click(p.findChild(QPushButton, "pg_card_counter.add"))

    asked = []
    monkeypatch.setattr(blocks, "confirm", lambda _parent, text: asked.append(text) or True)
    click(p.findChild(QPushButton, "pg_card_counter.cashout"))
    assert asked and "paid" in asked[0]
    assert api.get("/counters").get_json()["counters"][0]["payout"] == 0

    cards = p.findChildren(blocks.Cards)
    click(p.findChild(QPushButton, "pg_card_detail_payouts"))
    dlg = next(c.detail_dialog for c in cards if getattr(c, "detail_dialog", None))
    assert [w.text() for w in dlg.findChildren(QLabel, "pg_detail_amount")][0].startswith("12.00")
