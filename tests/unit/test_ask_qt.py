"""Ask's Mac block (T25), clicked for real with the server faked."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402

OPTIONS = {"lengths": ["short", "normal"], "personas": ["plain"], "models": ["auto"],
           "tabs": [{"name": "calendar", "about": "events", "on": True}, {"name": "timer", "about": "time", "on": False}]}


def _data(turns=(), thinking=False):
    return {"chats": [{"id": "a" * 12, "title": "Week"}], "chat": "a" * 12, "summary": "", "turns": list(turns),
            "thinking": thinking, "using": "small", "options": OPTIONS,
            "settings": {"model": "auto", "length": "normal", "persona": "plain", "traits": ""}}


@pytest.fixture
def made():
    app = QApplication.instance() or QApplication([])
    asked, answers = [], []

    def ask(action, values=None, rid=None, **kw):
        asked.append((action, values, rid))
        return answers.pop(0) if answers else _data()
    w = blocks.make({"type": "chat", "id": "chat"}, _data(), blocks.Ctx(tab={}, act=lambda *a: True, ask=ask))
    w.show()
    yield w, asked, answers
    w.timer.stop()
    w.close()
    w.deleteLater()
    app.processEvents()


def test_a_question_is_sent_and_polled_until_the_answer_is_there(made):
    w, asked, answers = made
    w.POLL_MS = 10
    w.timer.setInterval(10)
    answers += [_data([{"role": "user", "text": "free friday?"}, {"role": "assistant", "text": "", "status": "thinking"}], True),
                _data([{"role": "assistant", "text": "<b>Yes</b>", "status": "done",
                        "steps": [{"tool": "free_time", "args": {"from": "2031-03-07"}, "rows": 2}]}])]
    QTest.keyClicks(w.box, "free friday?")
    QTest.mouseClick(w.send_button, Qt.MouseButton.LeftButton)
    assert asked[0] == ("chat.query", {"chat": "a" * 12, "do": "send", "text": "free friday?"}, "chat")
    assert not w.send_button.isEnabled()
    for _ in range(100):
        if w.send_button.isEnabled():
            break
        QTest.qWait(10)
    said = w.findChildren(QLabel, "pg_chat_text")[-1]
    assert said.text() == "<b>Yes</b>" and said.textFormat() == Qt.TextFormat.PlainText
    assert "free time 2031-03-07 (2 found)" in w.findChildren(QLabel, "pg_chat_steps")[-1].text()
    assert not w.timer.isActive()


def test_a_proposal_goes_to_the_engine_only_when_pressed(made):
    w, asked, answers = made
    w.data = _data([{"role": "assistant", "text": "Waiting.", "status": "done", "proposals": ["move gym to 8am"]}])
    w.draw()
    assert asked == []
    answers.append({"message": "Moved."})
    QTest.mouseClick(w.findChildren(QPushButton, "pg_chat_confirm")[-1], Qt.MouseButton.LeftButton)
    assert asked == [("chat.confirm", {"command": "move gym to 8am"}, None)] and w.note.text() == "Moved."


def test_a_tab_is_switched_on_in_settings(made):
    w, asked, _ = made
    QTest.mouseClick(w.findChild(QPushButton, "pg_chat_settings_toggle"), Qt.MouseButton.LeftButton)
    w.findChildren(QCheckBox, "pg_chat_tab_timer")[-1].click()
    assert asked[-1][1]["do"] == "settings" and asked[-1][1]["tabs"] == {"timer": True}
