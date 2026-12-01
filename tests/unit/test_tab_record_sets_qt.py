"""A block of a second record set on the Mac: its form shows that set's
fields and writes to it, by real clicks. Invented tab, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402
from tests.unit.test_tab_record_sets import TAB  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_a_second_sets_form_writes_to_that_set(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/pantry", json=TAB)
    p = TabPanel("pantry", "Pantry", TabClient(transport=go), sync=True)
    p.resize(700, 700)
    p.show()
    p.reload()
    assert p.findChild(QLineEdit, "pg_input_item") is None                # the form is the buys set's
    QTest.keyClicks(p.findChild(QLineEdit, "pg_input_what"), "Flour")
    QTest.keyClicks(p.findChild(QLineEdit, "pg_input_cost"), "7")
    QTest.mouseClick(p.findChild(QPushButton, "pg_submit"), Qt.MouseButton.LeftButton)
    assert [r["data"] for r in api.get("/tabs/pantry/rows?set=buys").get_json()["rows"]] == [
        {"what": "Flour", "cost": 7}]
    assert api.get("/tabs/pantry/rows").get_json()["rows"] == []
    assert "7" in [lab.text() for lab in p.findChildren(QLabel, "pg_stat_value")]
