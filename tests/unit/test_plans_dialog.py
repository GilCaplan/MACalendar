"""The Mac's Saved plans window, driven with real clicks (local plan T17).

Make a plan in the editor, save, preview, apply, take it off again; the
"also change the current week/month" box only when it applies; paste-import
and JSON export. A calendar file of the test's own; the plans are invented.
"""
from __future__ import annotations

import datetime as dt
import json

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def dlg(app, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    from assistant.calendar_ui.plans_dialog import PlansDialog
    from assistant.db import CalendarDB
    db = CalendarDB(path=str(tmp_path / "c.db"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a[2])))
    d = PlansDialog(db)
    d.warnings = warnings
    d.show()
    return d


def _click(w, name):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton
    b = w.findChild(QPushButton, name)
    assert b is not None and b.isVisible(), name
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)


def _set(table, r, c, text):
    from PyQt6.QtWidgets import QTableWidgetItem
    table.setItem(r, c, QTableWidgetItem(text))


def test_make_save_preview_apply_and_take_off(dlg):
    from PyQt6.QtTest import QTest
    QTest.keyClicks(dlg.name_edit, "Base week")
    for row, (day, start, end, title) in enumerate((("Sunday", "06:00", "07:30", "Long run"),
                                                   ("Thursday", "06:30", "07:20", "Tempo run"))):
        _click(dlg, "plan_add_item")
        for c, v in enumerate((day, start, end, title)):
            _set(dlg.items_table, row, c, v)
    _click(dlg, "plan_save")
    assert dlg.warnings == [] and [p["name"] for p in dlg._db.plans()] == ["Base week"]
    dlg.start_edit.setDate(dt.date(2026, 12, 6))
    _click(dlg, "plan_preview")
    lines = [dlg.preview_list.item(i).text() for i in range(dlg.preview_list.count())]
    assert lines[0] == "Starts 2026-12-06" and any("Tempo run" in t for t in lines)
    _click(dlg, "plan_apply")
    assert len(dlg._db.get_events_between(dt.date(2026, 12, 6), dt.date(2026, 12, 12))) == 2
    dlg.uses_list.setCurrentRow(0)
    _click(dlg, "plan_remove_use")
    assert dlg._db.get_events_between(dt.date(2026, 12, 6), dt.date(2026, 12, 12)) == []


def test_a_bad_plan_is_refused_with_its_reason(dlg):
    from PyQt6.QtTest import QTest
    QTest.keyClicks(dlg.name_edit, "Broken")
    _click(dlg, "plan_add_item")
    _set(dlg.items_table, 0, 0, "Sunday")
    _set(dlg.items_table, 0, 1, "10:00")
    _set(dlg.items_table, 0, 2, "09:00")
    _set(dlg.items_table, 0, 3, "Backwards")
    _click(dlg, "plan_save")
    assert dlg.warnings and "after the start" in dlg.warnings[0]
    assert dlg._db.plans() == []


def test_the_current_week_box_shows_only_when_it_applies(dlg):
    from assistant.plans import apply as plan_apply
    from assistant.plans.model import SavedPlan
    today = dt.date.today()
    plan = dlg._db.save_plan(SavedPlan(name="Daily", span="days", span_days=7, items=[
        {"day": 0, "start": "07:00", "minutes": 30, "title": "Walk"}]))
    dlg._reload(select=plan["id"])
    assert not dlg.also_current_cb.isVisible()
    plan_apply.apply(dlg._db, plan, today, 1)
    dlg._reload(select=plan["id"])
    assert dlg.also_current_cb.isVisible()


def test_paste_import_and_export_are_one_shape(dlg, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog, QInputDialog
    body = {"name": "Festival meals", "kind": "meals", "span": "days", "span_days": 2, "items": [
        {"day": 0, "start": "19:00", "minutes": 120, "title": "Dinner"},
        {"day": 1, "start": "12:00", "minutes": 90, "title": "Lunch"}]}
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QInputDialog, "getMultiLineText",
                        staticmethod(lambda *a, **k: (json.dumps(body), True)))
    _click(dlg, "plans_import")
    assert [p["name"] for p in dlg._db.plans()] == ["Festival meals"]
    out = json.loads(dlg.export_json())
    assert out["name"] == "Festival meals" and [i["title"] for i in out["items"]] == ["Dinner", "Lunch"]


def test_the_more_menu_opens_it():
    import inspect

    from assistant.calendar_ui import window
    assert '"Saved plans…", self._on_plans' in inspect.getsource(window)


def test_from_the_calendar_fills_a_new_unsaved_plan_from_this_week(dlg):
    """'Save this week as a plan': the button reads the current week's events
    into the editor as a new plan, and nothing is saved until Save."""
    from PyQt6.QtTest import QTest
    today = dt.date.today()
    sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
    for off, title in ((0, "Long run"), (4, "Tempo run")):
        dlg._db.create_event_from_dict({
            "title": title, "date": (sunday + dt.timedelta(days=off)).isoformat(),
            "start_time": "06:30", "end_time": "07:30", "attendees": "", "location": "",
            "description": "", "recurrence": "", "recurrence_end": ""})
    _click(dlg, "plans_new")
    QTest.keyClicks(dlg.name_edit, "Base week")
    _click(dlg, "plans_capture")
    assert dlg._db.plans() == []                              # a draft, not a save
    assert dlg.name_edit.text() == "Base week"
    titles = sorted(dlg.items_table.item(r, 3).text() for r in range(dlg.items_table.rowCount()))
    assert titles == ["Long run", "Tempo run"]
    assert dlg.capture_note.isVisible() and "nothing is saved" in dlg.capture_note.text()
    _click(dlg, "plan_save")
    assert [p["name"] for p in dlg._db.plans()] == ["Base week"]
    assert not dlg.capture_note.isVisible()
