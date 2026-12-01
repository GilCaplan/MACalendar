"""The to-do tab's "i": how a to-do gets its tags (TASKS 72e).

One text, `tagging.explain(cfg)`, shown by the Mac and served to the phone with
the tag rules, so both apps say the same; it states the second tag as it is set.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from assistant.actions.todo import tagging
from assistant.config import TodoConfig


def test_it_names_each_step_and_the_second_tag_as_set():
    off = tagging.explain(SimpleNamespace(todo=TodoConfig()))
    assert "you say or pick" in off and "keyword rules" in off and "trained on" in off
    assert "second tag is OFF" in off and "Settings > Tasks" in off
    on = tagging.explain(SimpleNamespace(todo=TodoConfig(second_tag=True, second_tag_threshold=0.75)))
    assert "second tag is ON" in on and "75%" in on


def test_the_phone_gets_the_same_words_with_the_rules():
    from assistant.api import server
    c = server.create_app().test_client()
    body = c.get("/tags/rules").get_json()
    assert body["explain"].startswith("How a to-do gets its tag:")
    again = c.get("/tags/rules").get_json()
    assert again["rev"] == body["rev"], "the wording is outside the rules' revision"


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_the_mac_button_opens_the_explainer(app, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QMessageBox, QToolButton

    from assistant.calendar_ui.todo_view import _TagBar
    from assistant.db import CalendarDB
    bar = _TagBar(CalendarDB(path=str(tmp_path / "c.db")))
    bar.show()
    btn = bar.findChild(QToolButton, "tags_explain_btn")
    assert btn is not None
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    box = bar.findChild(QMessageBox, "tags_explain_box")
    assert box is not None and box.text().startswith("How a to-do gets its tag:")
    assert box.textFormat() == Qt.TextFormat.PlainText
    box.close()


def test_the_phone_shows_it_from_the_rules():
    import pathlib
    ios = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"
    tasks = (ios / "Features/Tasks/TasksView.swift").read_text(encoding="utf-8")
    assert "InfoTip(TagClassifier.shared.rules?.explain" in tasks
    models = (ios / "API/Models.swift").read_text(encoding="utf-8")
    assert "let explain: String?" in models
