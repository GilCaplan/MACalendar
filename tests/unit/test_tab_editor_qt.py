"""The tab editor (T9e): a tab is built by clicking and typing — a field, a
block from the schema's own list, their properties — with a live preview
drawn by the real renderer and the JSON beside it, and saved through PUT
/tabs/<name>. Invented tabs only, the Flask test client, never the live API."""
from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
)

from assistant.calendar_ui.playground.editor import BLOCK_MODELS, TabEditor  # noqa: E402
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


def type_into(ed, prop, text, *, clear=True):
    QApplication.processEvents()
    box = ed.props.findChild(QLineEdit, f"prop_{prop}")
    if clear:
        box.selectAll()
        QTest.keyClick(box, Qt.Key.Key_Backspace)
    QTest.keyClicks(box, text)


def pick_block(ed, kind):
    """Open the Add block menu with a click and click the entry."""
    def choose():
        menu = ed.add_block_btn.findChild(QMenu)
        act = next(a for a in menu.actions() if a.text() == kind)
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(act).center())
    QApplication.processEvents()
    QTimer.singleShot(50, choose)
    QTest.mouseClick(ed.add_block_btn, Qt.MouseButton.LeftButton)
    QTest.qWait(150)                          # the menu is open; the click lands in it


def status(ed) -> str:
    return ed.findChild(QLabel, "ed_status").text()


def test_the_block_menu_is_read_off_the_schema():
    assert {"heading", "text", "list", "form", "button", "stat"} <= set(BLOCK_MODELS)


def test_a_tab_is_built_by_clicking_previewed_and_saved(qapp, api, tabs):
    ed = TabEditor(tabs)
    ed.show()
    assert not ed.save_btn.isEnabled() and "name" in status(ed)
    type_into(ed, "name", "packing")
    type_into(ed, "label", "Packing list")
    click(ed.add_field_btn)
    type_into(ed, "key", "item")
    pick_block(ed, "heading")
    type_into(ed, "text", "For the trip")
    pick_block(ed, "form")
    pick_block(ed, "list")
    assert status(ed) == "Ready to save." and ed.save_btn.isEnabled()

    previewed = [lab.text() for lab in ed.preview.findChildren(QLabel)]
    assert "For the trip" in previewed and "Nothing here yet." in previewed
    assert json.loads(ed.json_edit.toPlainText())["fields"][0]["key"] == "item"

    click(ed.save_btn)
    got = api.get("/tabs/packing").get_json()
    assert got["label"] == "Packing list" and [b["type"] for b in got["blocks"]] == ["heading", "form", "list"]
    top = ed.tree.topLevelItem(0)
    QTest.mouseClick(ed.tree.viewport(), Qt.MouseButton.LeftButton, pos=ed.tree.visualItemRect(top).center())
    assert not ed.props.findChild(QLineEdit, "prop_name").isEnabled()   # its records hang on the name
    ed.close()


def test_a_block_property_with_choices_is_a_menu_and_the_preview_acts_on_nothing(qapp, api, tabs):
    ed = TabEditor(tabs)
    ed.show()
    type_into(ed, "name", "chores")
    type_into(ed, "label", "Chores")
    pick_block(ed, "list")
    src = ed.props.findChild(QComboBox, "prop_source")
    src.setCurrentText("todos")
    assert ed.draft["blocks"][0]["source"] == "todos"
    pick_block(ed, "button")
    type_into(ed, "label", "Water the plants")
    act = ed.props.findChild(QComboBox, "prop_action")
    act.setCurrentText("todo.create")
    ed.props.findChild(QLineEdit, "prop_values").setText('{"title": "Water the plants"}')
    QTest.keyClicks(ed.props.findChild(QLineEdit, "prop_values"), " ")   # an edit, as typed
    click(ed.preview.findChild(QPushButton, "pg_button"))
    assert "preview" in ed.preview.findChild(QLabel, "pg_note").text()
    assert api.get("/todos?list=all").get_json() == []
    ed.close()


def test_blocks_move_and_go_and_the_json_view_edits_the_tab(qapp, tabs):
    ed = TabEditor(tabs)
    ed.show()
    for kind in ("heading", "text"):
        pick_block(ed, kind)
    click(ed.findChild(QPushButton, "ed_up"))
    assert [b["type"] for b in ed.draft["blocks"]] == ["text", "heading"]
    click(ed.findChild(QPushButton, "ed_remove"))
    assert [b["type"] for b in ed.draft["blocks"]] == ["heading"]

    ed.tabs.setCurrentIndex(1)
    box = ed.findChild(QPlainTextEdit, "ed_json")
    box.setPlainText(json.dumps({"name": "reading", "label": "Reading",
                                 "blocks": [{"type": "heading", "text": "Books"}, {"type": "hologram"}]}))
    click(ed.apply_json_btn)
    assert ed.tree.topLevelItem(0).text(0) == "Reading"
    assert not ed.save_btn.isEnabled()                       # an unknown block never saves
    box.setPlainText("{not json")
    click(ed.apply_json_btn)
    assert status(ed) == "That is not valid JSON."
    ed.close()


def test_editing_a_saved_tab_keeps_its_name(qapp, api, tabs):
    api.put("/tabs/packing", json={"name": "packing", "label": "Packing",
                                   "blocks": [{"type": "heading", "text": "Bags"}]})
    ed = TabEditor(tabs, "packing")
    ed.show()
    assert not ed.props.findChild(QLineEdit, "prop_name").isEnabled()
    ed.tabs.setCurrentIndex(1)
    ed.findChild(QPlainTextEdit, "ed_json").setPlainText(
        json.dumps({"name": "other", "label": "Packing", "blocks": []}))
    click(ed.apply_json_btn)
    assert ed.draft["name"] == "packing"
    type_into(ed, "label", "Bags to pack")
    click(ed.save_btn)
    assert api.get("/tabs/packing").get_json()["label"] == "Bags to pack"
    assert api.get("/tabs/other").status_code == 404
    ed.close()


def test_a_custom_tab_opens_in_the_editor_from_its_own_button(qapp, api, tabs):
    from assistant.calendar_ui.playground.host import CustomTabs
    from tests.unit.test_tab_renderer_qt import _Window
    api.put("/tabs/packing", json={"name": "packing", "label": "Packing",
                                   "blocks": [{"type": "heading", "text": "Bags"}]})
    w = _Window()
    host = CustomTabs(w, tabs, sync=True)
    host.refresh()
    panel = w._panels["packing"]
    panel.show()
    click(panel.findChild(QPushButton, "pg_edit_tab"))
    assert isinstance(host.editor, TabEditor) and host.editor.draft["label"] == "Packing"
    host.editor.close()


def test_a_property_that_names_a_field_is_picked_from_the_tabs_fields(qapp, tabs):
    ed = TabEditor(tabs)
    ed.show()
    type_into(ed, "name", "walks")
    type_into(ed, "label", "Walks")
    click(ed.add_field_btn)
    type_into(ed, "key", "on")
    ed.props.findChild(QComboBox, "prop_type").setCurrentText("date")
    pick_block(ed, "day_marks")
    box = ed.props.findChild(QComboBox, "prop_field")
    assert [box.itemText(i) for i in range(box.count())] == ["", "on"]
    box.setCurrentText("on")
    assert status(ed) == "Ready to save."
    assert ed.preview.findChild(QLabel, "pg_streak") is not None
    ed.close()
