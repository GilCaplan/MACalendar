"""Add task: with one kind to make, the button opens its form at once (Gil:
'why need to press add task then to do then pop up'); with several (Timer,
Counter) it still asks which."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_one_kind_opens_its_form_and_several_ask_which(qapp, monkeypatch):
    acted, opened = [], []

    class Form:
        def __init__(self, label, inputs, parent=None):
            opened.append(label)

        def exec(self):
            return QDialog.DialogCode.Accepted

        def values(self):
            return {"title": "Buy milk"}
    monkeypatch.setattr(blocks, "CreateDialog", Form)
    ctx = blocks.Ctx(tab={}, act=lambda a, v=None, r=None: acted.append((a, v)))
    one = blocks.Create({"type": "create", "id": "new", "submit": "Add task"},
                        {"options": [{"action": "todo.create", "label": "To-do", "inputs": []}]}, ctx)
    one.show()
    assert one.btn.menu() is None and one.btn.text() == "+  Add task"
    QTest.mouseClick(one.btn, Qt.MouseButton.LeftButton)
    assert opened == ["To-do"] and acted == [("todo.create", {"title": "Buy milk"})]
    two = blocks.Create({"type": "create", "id": "new", "submit": "New"},
                        {"options": [{"action": "timer.create", "label": "Timer", "inputs": []},
                                     {"action": "counter.create", "label": "Counter", "inputs": []}]}, ctx)
    assert two.btn.menu() is not None and len(two.btn.menu().actions()) == 2
