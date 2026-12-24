"""The Workout tab's routine editor on the computer, by real clicks: a set
row added with a new exercise typed, a superset ticked, Save; its move and
remove buttons are real, readable buttons with a tooltip (critique #11: the
old builder's were 2 px slivers). Invented routines only, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QComboBox, QPushButton, QTableWidget, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.calendar_ui.styles import get_app_style  # noqa: E402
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


def test_a_routine_is_built_in_its_editor_by_clicking(qapp, api, tabs):
    from assistant.db import get_db
    api.post("/workout/exercises", json={"id": "ex1", "name": "Squat"})
    api.post("/workout/templates", json={"id": "t1", "name": "Legs", "created_at": "2030-01-01T00:00:00",
             "blocks": [{"id": "b1", "kind": "single", "exercise_id": "ex1",
                         "sets": [{"id": "s1", "type": "reps", "target_reps": 8}]}]})
    p = TabPanel("workout", "Workout", tabs, sync=True)
    p.setStyleSheet(get_app_style(False, None))            # the app's own padding, which ate the old buttons
    p.resize(1000, 1200)
    p.show()
    p.reload()
    click(p.findChild(QToolButton, "pg_fold_build_head"))
    editor = next(e for e in p.findChildren(blocks.ListEditor) if e.spec.get("source") == "workout_template")
    for name, tip in (("pg_le_up", "Move up"), ("pg_le_down", "Move down"), ("pg_le_remove", "Remove the picked row")):
        b = editor.findChild(QPushButton, name)
        assert b.isVisible() and b.width() >= 40 and b.height() >= 24 and b.toolTip() == tip, name
    click(editor.findChild(QPushButton, "pg_le_add"))
    click(editor.findChild(QPushButton, "pg_le_add"))
    table = editor.findChild(QTableWidget, "pg_le_table")
    assert table.rowCount() == 3 and editor.mark.text() == "Unsaved changes"
    keys = [k["key"] for k in editor._keys]
    for r, name, reps in ((1, "Push-up", "12"), (2, "Squat", "8")):
        box = table.cellWidget(r, keys.index("exercise"))
        assert isinstance(box, QComboBox) and box.isEditable()
        box.lineEdit().clear()
        QTest.keyClicks(box.lineEdit(), name)                # a new name typed, or one picked
        table.item(r, keys.index("reps")).setText(reps)
    for r in (0, 1):
        table.item(r, keys.index("superset")).setCheckState(Qt.CheckState.Checked)
    click(editor.findChild(QPushButton, "pg_le_save"))
    t = get_db().get_workout_template("t1")
    assert [b["kind"] for b in t["blocks"]] == ["superset", "single"]
    names = {e["id"]: e["name"] for e in get_db().get_workout_exercises()}
    assert names[t["blocks"][0]["exercise_id_b"]] == "Push-up"                    # joined the catalogue
    assert t["blocks"][0]["sets_b"][0]["target_reps"] == 12
