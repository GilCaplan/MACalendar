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
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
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


def answer(ed, yes: bool):
    """Click Yes or No in the confirmation the next action opens."""
    tries = [0]

    def go():
        box = ed.confirm_box
        if box is None or not box.isVisible():
            tries[0] += 1
            if tries[0] < 100:
                QTimer.singleShot(20, go)
            return
        btn = box.button(QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QTimer.singleShot(0, go)


def close(ed):
    """Close the editor, discarding anything unsaved."""
    if ed.dirty():
        answer(ed, True)
    ed.close()


def pick_tab(ed, text):
    """Choose a tab from the editor's list: open it from the keyboard (F4),
    move to the entry with the arrow keys, press Return (what a person does).
    Not by clicking it open: a mouse click on a combo box under the offscreen
    platform aborted the interpreter on CI about 2 runs in 5 (Fatal Python
    error: Aborted inside QTest.mouseClick, 2026-12-02), never locally."""
    box = ed.findChild(QComboBox, "ed_open")
    i = box.findText(text)
    assert i >= 0, [box.itemText(n) for n in range(box.count())]
    QApplication.processEvents()
    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_F4)
    QTest.qWait(50)
    view = box.view()
    for _ in range(abs(i - box.currentIndex())):
        QTest.keyClick(view, Qt.Key.Key_Down if i > box.currentIndex() else Qt.Key.Key_Up)
    QTest.keyClick(view, Qt.Key.Key_Return)
    QTest.qWait(50)


def tick(w):
    """Click a checkbox on its box (its middle may be empty space)."""
    from PyQt6.QtCore import QPoint
    QApplication.processEvents()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=QPoint(8, w.height() // 2))


def select_row(ed, text):
    """Click the tree row whose text is `text`."""
    QApplication.processEvents()
    it = ed.tree.findItems(text, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive)[0]
    ed.tree.scrollToItem(it)
    QTest.mouseClick(ed.tree.viewport(), Qt.MouseButton.LeftButton, pos=ed.tree.visualItemRect(it).center())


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
    close(ed)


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
    close(ed)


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
    close(ed)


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
    close(ed)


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
    close(host.editor)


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
    close(ed)


# ---------------------------------------------------------------- editing for real use

def _save_tab(api, name, label, **extra):
    body = {"name": name, "label": label, **extra}
    assert api.put(f"/tabs/{name}", json=body).status_code == 200


def test_any_saved_tab_is_opened_from_the_list_and_changed(qapp, api, tabs):
    _save_tab(api, "packing", "Packing", blocks=[{"type": "heading", "text": "Bags"}])
    _save_tab(api, "plants", "Plants", fields=[{"key": "name"}],
              blocks=[{"type": "list", "show": ["name"]}])
    api.post("/tabs/plants/rows", json={"data": {"name": "Fern"}})
    ed = TabEditor(tabs)
    ed.show()
    pick_tab(ed, "Plants")
    assert ed.draft["label"] == "Plants" and status(ed) == "Saved."
    QTest.qWait(300)                                          # the preview reads the real records
    assert "Fern" in [lab.text() for lab in ed.preview.findChildren(QLabel)]
    type_into(ed, "label", "House plants")
    assert status(ed) == "Ready to save."
    click(ed.save_btn)
    assert api.get("/tabs/plants").get_json()["label"] == "House plants"
    pick_tab(ed, "Packing")
    assert ed.draft["name"] == "packing"
    close(ed)


def test_switching_tabs_with_unsaved_changes_asks_first(qapp, api, tabs):
    _save_tab(api, "packing", "Packing")
    _save_tab(api, "plants", "Plants")
    ed = TabEditor(tabs, "packing")
    ed.show()
    type_into(ed, "label", "Changed")
    answer(ed, False)
    pick_tab(ed, "Plants")
    assert ed.draft["label"] == "Changed"                     # kept: the person said no
    answer(ed, True)
    pick_tab(ed, "Plants")
    assert ed.draft["name"] == "plants"
    assert api.get("/tabs/packing").get_json()["label"] == "Packing"
    close(ed)


def test_a_built_in_is_read_only_and_duplicates_into_a_tab_of_your_own(qapp, api, tabs):
    ed = TabEditor(tabs)
    ed.show()
    pick_tab(ed, "MACTasks (built-in)")
    assert ed.findChild(QLabel, "ed_readonly").isVisible()
    assert not ed.save_btn.isEnabled() and not ed.delete_btn.isEnabled()
    for name in ("ed_up", "ed_down", "ed_remove", "ed_add_field", "ed_add_block"):
        assert not ed.findChild(QPushButton, name).isEnabled(), name
    assert not ed.props.findChild(QLineEdit, "prop_label").isEnabled()
    assert ed.json_edit.isReadOnly()
    click(ed.duplicate_btn)
    assert ed.draft["name"] == "tasks_copy" and ed.draft["label"] == "MACTasks (copy)"
    assert ed.props.findChild(QLineEdit, "prop_name").isEnabled()
    assert ed.save_btn.isEnabled() and status(ed) == "Ready to save."
    click(ed.save_btn)
    got = api.get("/tabs/tasks_copy").get_json()
    from assistant.playground import catalog
    assert [b["type"] for b in got["blocks"]] == [b.type for b in catalog.builtin("tasks").blocks]
    close(ed)


def test_a_tab_is_deleted_only_after_a_yes(qapp, api, tabs):
    _save_tab(api, "plants", "Plants", fields=[{"key": "name"}])
    api.post("/tabs/plants/rows", json={"data": {"name": "Fern"}})
    ed = TabEditor(tabs, "plants")
    ed.show()
    answer(ed, False)
    click(ed.delete_btn)
    assert api.get("/tabs/plants").status_code == 200
    answer(ed, True)
    click(ed.delete_btn)
    assert api.get("/tabs/plants").status_code == 404
    assert status(ed) == "Deleted." and ed.draft["name"] == ""
    assert ed.findChild(QComboBox, "ed_open").findText("Plants") == -1
    close(ed)


def test_fields_are_reordered_retyped_and_removed_by_clicking(qapp, tabs):
    ed = TabEditor(tabs)
    ed.show()
    type_into(ed, "name", "gear")
    type_into(ed, "label", "Gear")
    for key in ("item", "weight", "kind"):
        click(ed.add_field_btn)
        type_into(ed, "key", key)
    ed.props.findChild(QComboBox, "prop_type").setCurrentText("choice")
    QTest.qWait(20)
    choices = ed.props.findChild(QPlainTextEdit, "prop_choices")      # shown only for a choice field
    assert choices is not None
    QTest.keyClicks(choices, "tent")
    QTest.keyClick(choices, Qt.Key.Key_Return)
    QTest.keyClicks(choices, "stove")
    assert ed.draft["fields"][2] == {"key": "kind", "label": "", "type": "choice", "choices": ["tent", "stove"]}
    click(ed.findChild(QPushButton, "ed_up"))
    click(ed.findChild(QPushButton, "ed_up"))
    assert [f["key"] for f in ed.draft["fields"]] == ["kind", "item", "weight"]
    click(ed.findChild(QPushButton, "ed_down"))
    assert [f["key"] for f in ed.draft["fields"]] == ["item", "kind", "weight"]

    pick_block(ed, "list")
    tick(ed.props.findChild(QCheckBox, "tick_weight"))
    tick(ed.props.findChild(QCheckBox, "tick_item"))
    assert ed.draft["blocks"][0]["show"] == ["item", "weight"]           # the tab's order, not the clicks'
    tick(ed.props.findChild(QCheckBox, "tick_rows.delete"))
    assert ed.draft["blocks"][0]["actions"] == ["rows.delete"]
    select_row(ed, "weight: text")
    click(ed.findChild(QPushButton, "ed_remove"))
    assert [f["key"] for f in ed.draft["fields"]] == ["item", "kind"]
    assert ed.draft["blocks"][0]["show"] == ["item"]                     # never left naming a gone field
    assert status(ed) == "Ready to save."
    close(ed)


def test_every_property_of_every_block_type_has_an_editor(qapp, tabs):
    ed = TabEditor(tabs)
    ed.show()
    for kind, model in BLOCK_MODELS.items():
        pick_block(ed, kind) if kind == "heading" else ed.add_block(kind)
        for key in model.model_fields:
            if key == "type":
                continue
            w = ed.props.findChild(QLineEdit, f"prop_{key}") or ed.props.findChild(QComboBox, f"prop_{key}") \
                or ed.props.findChild(QSpinBox, f"prop_{key}") or ed.props.findChild(QCheckBox, f"prop_{key}") \
                or ed.props.findChild(QPlainTextEdit, f"prop_{key}") or ed.props.findChild(QLabel, f"prop_{key}")
            if w is None:
                from PyQt6.QtWidgets import QWidget
                w = ed.props.findChild(QWidget, f"prop_{key}")
            assert w is not None and w.isEnabled(), (kind, key)
    close(ed)


def test_problems_are_said_in_the_editors_words_and_marked_in_the_tree(qapp, tabs):
    ed = TabEditor(tabs)
    ed.show()
    type_into(ed, "name", "money")
    type_into(ed, "label", "Money")
    click(ed.add_field_btn)
    type_into(ed, "key", "amount")
    pick_block(ed, "stat")
    ed.props.findChild(QComboBox, "prop_measure").setCurrentText("sum")
    assert status(ed).startswith("Block 1 (stat): ")
    assert "number field" in status(ed)
    assert any(text.startswith("stat") for text in ed.problem_rows())
    select_row(ed, "amount: text")
    ed.props.findChild(QComboBox, "prop_type").setCurrentText("number")
    QTest.qWait(20)
    ed._rebuild(("block", 0))
    ed.props.findChild(QComboBox, "prop_field").setCurrentText("amount")
    assert status(ed) == "Ready to save." and ed.problem_rows() == {}
    close(ed)


def test_a_built_ins_panel_opens_it_read_only(qapp, api, tabs, monkeypatch):
    import types

    # The twin mechanism, shown on Tasks (the richest description). Tasks itself
    # retired its hand-built screen, so it is pinned un-retired for this test.
    from assistant.playground import catalog
    monkeypatch.setattr(catalog, "RETIRED", catalog.RETIRED - {"tasks"})

    from assistant.calendar_ui.playground.host import CustomTabs
    from tests.unit.test_tab_renderer_qt import _Window
    w = _Window()
    w._config = types.SimpleNamespace(playground=types.SimpleNamespace(builtin_descriptions=True))
    host = CustomTabs(w, tabs, sync=True)
    host.refresh()
    panel = w._panels["tasks~described"]
    panel.show()
    click(panel.findChild(QPushButton, "pg_edit_tab"))
    assert host.editor._builtin and not host.editor.save_btn.isEnabled()
    close(host.editor)


def test_the_preview_route_reads_but_never_saves(api):
    r = api.post("/tabs/preview", json={"name": "ghost", "label": "Ghost",
                                        "blocks": [{"type": "list", "source": "todos"}]})
    assert r.status_code == 200 and r.get_json()["data"]["0"] == {"items": []}
    assert api.get("/tabs/ghost").status_code == 404
    bad = api.post("/tabs/preview", json={"name": "ghost", "label": "", "blocks": []})
    assert bad.status_code == 400 and "label" in bad.get_json()["error"]
