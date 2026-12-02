"""The period grid on the Mac, by real input: a cell typed and left saves
the month's record; the month moves; the difference is coloured. Invented
budget, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground.blocks import OVER  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402
from tests.unit.test_tab_period_grid import TAB  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def live(p, cls, name):
    return [w for w in p.findChildren(cls, name) if not w.isHidden()]


def test_typing_a_cell_saves_the_month_and_colours_the_difference(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/budget", json=TAB)
    api.post("/tabs/budget/rows", json={"data": {"name": "Food", "plan": 100, "on": True}})
    p = TabPanel("budget", "Budget", TabClient(transport=go), sync=True)
    p.resize(800, 500)
    p.show()
    p.reload()
    this_month = p.findChild(QLabel, "pg_grid_month").text()
    actual = live(p, QLineEdit, "pg_grid_cell_actual")[0]
    actual.setFocus()
    QTest.keyClicks(actual, "130")
    QTest.keyClick(actual, Qt.Key.Key_Return)
    rows = api.get("/tabs/budget/rows?set=months").get_json()["rows"]
    assert [(r["data"]["period"], r["data"]["expected"], r["data"]["actual"]) for r in rows] == [
        (this_month, 100, 130)]
    left = live(p, QLabel, "pg_grid_left")[0]
    assert left.text() == "-30" and OVER in left.styleSheet()
    QTest.mouseClick(p.findChild(QPushButton, "pg_grid_next"), Qt.MouseButton.LeftButton)
    assert p.findChild(QLabel, "pg_grid_month").text() != this_month
    assert live(p, QLineEdit, "pg_grid_cell_actual")[0].text() == "130"           # last month's, pre-filled


def test_a_rows_note_is_typed_and_kept(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/budget", json={**TAB, "blocks": [{**TAB["blocks"][0], "note": "note"}]})
    api.post("/tabs/budget/rows", json={"data": {"name": "Food", "plan": 100, "on": True}})
    p = TabPanel("budget", "Budget", TabClient(transport=go), sync=True)
    p.resize(900, 500)
    p.show()
    p.reload()
    note = live(p, QLineEdit, "pg_grid_note")[0]
    note.setFocus()
    QTest.keyClicks(note, "<b>guests</b>")
    QTest.keyClick(note, Qt.Key.Key_Return)
    rows = api.get("/tabs/budget/rows?set=months").get_json()["rows"]
    assert rows[0]["data"]["note"] == "<b>guests</b>"
    assert live(p, QLineEdit, "pg_grid_note")[0].text() == "<b>guests</b>"      # plain text, never markup


def test_bars_go_red_over_budget_and_green_under(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/budget", json={**TAB, "blocks": [{**TAB["blocks"][0], "bars": ["expected", "actual"]}]})
    for name, plan in (("Food", 100), ("Bus", 40)):
        api.post("/tabs/budget/rows", json={"data": {"name": name, "plan": plan, "on": True}})
    p = TabPanel("budget", "Budget", TabClient(transport=go), sync=True)
    p.resize(800, 500)
    p.show()
    p.reload()
    for n, text in enumerate(("130", "10")):
        cell = live(p, QLineEdit, "pg_grid_cell_actual")[n]                # the grid redraws after a save
        cell.setFocus()
        QTest.keyClicks(cell, text)
        QTest.keyClick(cell, Qt.Key.Key_Return)
    from assistant.calendar_ui.playground.blocks import _PairBars
    bars = [w for w in p.findChildren(_PairBars, "pg_grid_bar") if not w.isHidden()]
    assert [(b.budget, b.actual, b.over) for b in bars] == [(100, 130, True), (40, 10, False)]
    bars[0].grab()                                                     # paints without error


def test_edit_renames_adds_and_removes_rows_in_the_table(qapp, fresh_calendar, monkeypatch):
    """Gil, 2026-12-02: edit at the top of the table and in place, not in a
    list below it. Rename a row, change its other fields, add one, remove one."""
    from PyQt6.QtWidgets import QDialog, QMessageBox

    from assistant.api.server import create_app
    from assistant.calendar_ui.playground import blocks
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/budget", json={**TAB, "blocks": [{**TAB["blocks"][0], "editable": True}]})
    api.post("/tabs/budget/rows", json={"data": {"name": "Food", "plan": 100, "on": True}})
    api.post("/tabs/budget/rows", json={"data": {"name": "Fuel", "plan": 40, "on": True}})
    p = TabPanel("budget", "Budget", TabClient(transport=go), sync=True)
    p.resize(900, 500)
    p.show()
    p.reload()
    assert not live(p, QLineEdit, "pg_grid_name") and not live(p, QPushButton, "pg_grid_add")
    QTest.mouseClick(live(p, QPushButton, "pg_grid_edit")[0], Qt.MouseButton.LeftButton)

    name = live(p, QLineEdit, "pg_grid_name")[0]                     # rename Food in place
    name.setFocus()
    name.selectAll()
    QTest.keyClicks(name, "Groceries")
    QTest.keyClick(name, Qt.Key.Key_Return)
    names = lambda: sorted(r["data"]["name"] for r in api.get("/tabs/budget/rows").get_json()["rows"])  # noqa: E731
    assert names() == ["Fuel", "Groceries"]
    assert sorted(e.text() for e in live(p, QLineEdit, "pg_grid_name")) == ["Fuel", "Groceries"]   # still editing

    add = live(p, QLineEdit, "pg_grid_add_name")[0]                   # add a row
    add.setFocus()
    QTest.keyClicks(add, "Gifts")
    QTest.mouseClick(live(p, QPushButton, "pg_grid_add")[0], Qt.MouseButton.LeftButton)
    assert names() == ["Fuel", "Gifts", "Groceries"]
    gifts = next(r for r in api.get("/tabs/budget/rows").get_json()["rows"] if r["data"]["name"] == "Gifts")
    assert gifts["data"]["on"] is True                                # active, so the grid shows it

    monkeypatch.setattr(blocks.EditDialog, "exec", lambda self: (               # the row's other fields
        blocks.set_input(self.inputs["plan"], 55), QDialog.DialogCode.Accepted)[1])
    grid = next(w for w in p.findChildren(blocks.PeriodGrid))
    fuel_row = next(i for i, e in enumerate(live(p, QLineEdit, "pg_grid_name")) if e.text() == "Fuel")
    QTest.mouseClick(live(p, QPushButton, "pg_grid_more")[fuel_row], Qt.MouseButton.LeftButton)
    fuel = next(r for r in api.get("/tabs/budget/rows").get_json()["rows"] if r["data"]["name"] == "Fuel")
    assert fuel["data"]["plan"] == 55

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.Yes)[1])
    fuel_row = next(i for i, e in enumerate(live(p, QLineEdit, "pg_grid_name")) if e.text() == "Fuel")
    QTest.mouseClick(live(p, QPushButton, "pg_grid_remove")[fuel_row], Qt.MouseButton.LeftButton)
    assert "Fuel" in asked[0] and names() == ["Gifts", "Groceries"]
    QTest.mouseClick(live(p, QPushButton, "pg_grid_edit")[0], Qt.MouseButton.LeftButton)   # Done
    assert not live(p, QLineEdit, "pg_grid_name") and grid is not None


def test_a_switched_off_row_shows_only_in_edit_and_can_be_switched_back_on(qapp, fresh_calendar, monkeypatch):
    from PyQt6.QtWidgets import QDialog

    from assistant.api.server import create_app
    from assistant.calendar_ui.playground import blocks
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/budget", json={**TAB, "blocks": [{**TAB["blocks"][0], "editable": True}]})
    api.post("/tabs/budget/rows", json={"data": {"name": "Food", "plan": 100, "on": True}})
    api.post("/tabs/budget/rows", json={"data": {"name": "Old gym", "plan": 30, "on": False}})
    p = TabPanel("budget", "Budget", TabClient(transport=go), sync=True)
    p.resize(900, 500)
    p.show()
    p.reload()
    assert not live(p, QLabel, "pg_grid_inactive")
    assert [lab.text() for lab in live(p, QLabel, "pg_grid_total_expected")] == ["100"]   # the off one counts nothing
    QTest.mouseClick(live(p, QPushButton, "pg_grid_edit")[0], Qt.MouseButton.LeftButton)
    assert [lab.text() for lab in live(p, QLabel, "pg_grid_inactive")] == ["Old gym (off)"]
    monkeypatch.setattr(blocks.EditDialog, "exec", lambda self: (
        blocks.set_input(self.inputs["on"], True), QDialog.DialogCode.Accepted)[1])
    QTest.mouseClick(live(p, QPushButton, "pg_grid_more")[-1], Qt.MouseButton.LeftButton)   # the off row's …
    assert sorted(e.text() for e in live(p, QLineEdit, "pg_grid_name")) == ["Food", "Old gym"]
    assert not live(p, QLabel, "pg_grid_inactive")
