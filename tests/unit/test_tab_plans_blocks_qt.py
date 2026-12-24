"""The plan blocks drawn on the Mac, by real clicks: preview on a picked date,
apply, edit the plan's ordered list, take an application back after a Yes.
Invented plans only, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QDate, Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDateEdit, QLabel, QMessageBox, QPushButton, QTableWidget  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402
from tests.unit.test_tab_plans_blocks import PLAN, TAB  # noqa: E402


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


def answer_yes():
    tries = [0]

    def go():
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            tries[0] += 1
            if tries[0] < 100:
                QTimer.singleShot(20, go)
            return
        QTest.mouseClick(box.button(QMessageBox.StandardButton.Yes), Qt.MouseButton.LeftButton)
    QTimer.singleShot(0, go)


def test_a_plan_is_previewed_edited_applied_and_taken_back_by_clicking(qapp, api, tabs):
    api.put("/tabs/weeks", json=TAB)
    pid = api.post("/plans", json=PLAN).get_json()["id"]
    p = TabPanel("weeks", "Weeks", tabs, sync=True)
    p.resize(900, 1200)
    p.show()
    p.reload()

    date = p.findChild(QDateEdit, "pg_apply_date")
    date.setFocus()
    date.setDate(QDate(2030, 1, 6))
    click(p.findChild(QPushButton, "pg_apply_preview"))
    lines = [lab.text() for lab in p.findChildren(QLabel, "pg_apply_line")]
    assert any("Swim" in t for t in lines) and any("Ride" in t for t in lines)
    assert api.get("/plans/applications").get_json()["applications"] == []

    table = p.findChild(QTableWidget, "pg_le_table")
    assert table.rowCount() == 2 and table.item(0, 2).text() == "Swim"
    table.setCurrentCell(1, 0)
    click(p.findChild(QPushButton, "pg_le_up"))
    click(p.findChild(QPushButton, "pg_le_add"))
    table = p.findChild(QTableWidget, "pg_le_table")
    table.item(2, 0).setText("friday")
    table.item(2, 2).setText("Run")
    click(p.findChild(QPushButton, "pg_le_save"))
    assert [i["title"] for i in api.get(f"/plans/{pid}").get_json()["items"]] == ["Ride", "Swim", "Run"]

    p.findChild(QDateEdit, "pg_apply_date").setDate(QDate(2030, 1, 6))
    click(p.findChild(QPushButton, "pg_apply_go"))
    assert len(api.get("/plans/applications").get_json()["applications"]) == 1
    answer_yes()
    # asked first, so never a card's primary button: it sits under the card's ⋯ (critique #7)
    from PyQt6.QtGui import QAction
    p.findChild(QAction, "pg_card_plan.unapply").trigger()
    assert api.get("/plans/applications").get_json()["applications"] == []
