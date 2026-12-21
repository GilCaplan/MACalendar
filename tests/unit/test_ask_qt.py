"""Ask's Mac block (T25), clicked for real with the server faked."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402

OPTIONS = {"lengths": ["short", "normal"], "personas": ["plain"], "models": ["auto"],
           "tabs": [{"name": "calendar", "about": "events", "on": True}, {"name": "timer", "about": "time", "on": False}],
           "tags": ["garden", "work"]}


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
    how = w.findChild(QToolButton, "pg_chat_how")        # how it was found stays folded until asked for
    steps = w.findChildren(QLabel, "pg_chat_steps")[-1]
    assert not steps.isVisible()
    QTest.mouseClick(how, Qt.MouseButton.LeftButton)
    assert steps.isVisible()
    w.draw()                                             # and a redraw keeps it open
    assert w.findChildren(QLabel, "pg_chat_steps")[-1].isVisible()


def test_an_empty_conversation_offers_questions_and_one_press_asks(made):
    w, asked, _ = made
    first = w.findChildren(QPushButton, "pg_chat_suggestion")[0]
    said = first.text()
    QTest.mouseClick(first, Qt.MouseButton.LeftButton)
    assert asked[0][1]["do"] == "send" and asked[0][1]["text"] == said


def test_a_long_question_is_shown_whole(made):
    """Its bubble was measured in the wrong size and lost its last words."""
    w, _, _ = made
    w.resize(900, 700)
    w.data = _data([{"role": "user", "text": "When could I fit a two hour workshop this week? " * n} for n in (1, 6)])
    w.draw()
    QTest.qWait(20)
    for lab in w.findChildren(QLabel, "pg_chat_text")[-2:]:
        assert lab.height() >= lab.heightForWidth(lab.width())


def test_a_conversation_is_opened_from_the_list(made):
    w, asked, _ = made
    assert w.chats.text().startswith("Week")
    w.chats.menu().actions()[0].trigger()
    assert asked[0][1] == {"chat": "a" * 12, "do": "open"}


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
    QTest.mouseClick(w.findChild(QToolButton, "pg_chat_settings_toggle"), Qt.MouseButton.LeftButton)
    w.findChildren(QCheckBox, "pg_chat_tab_timer")[-1].click()
    assert asked[-1][1]["do"] == "settings" and asked[-1][1]["tabs"] == {"timer": True}


def test_a_question_carries_the_data_picked_and_look_shows_it_first(made):
    w, asked, answers = made
    QTest.mouseClick(w.pick_button, Qt.MouseButton.LeftButton)
    assert w.pick.isVisible()
    w.pick.spans["Last 7 days"].click()
    assert [n for n, b in w.pick.spans.items() if b.isChecked()] == ["Last 7 days"]
    w.pick.tabs["timer"].click()
    w.pick.tags["garden"].click()
    QTest.keyClicks(w.pick.words, "gym")
    answers.append({**_data(), "look": {"found": {"calendar": 2}, "text": "Events (2):\n- Monday gym\n- Tuesday gym"}})
    QTest.mouseClick(w.pick.findChild(QPushButton, "pg_chat_pick_look"), Qt.MouseButton.LeftButton)
    assert "Found 2 events" in w.pick.found.text() and "Monday gym" in w.pick.found.text()
    QTest.keyClicks(w.box, "how often?")
    QTest.mouseClick(w.send_button, Qt.MouseButton.LeftButton)
    look, sent = asked[-2][1], asked[-1][1]
    assert look["do"] == "look" and sent["do"] == "send" and sent["pick"] == look["pick"]
    assert sent["pick"]["tabs"] == ["calendar", "timer"] and sent["pick"]["tags"] == ["garden"] and sent["pick"]["words"] == "gym"
    assert sent["pick"]["from"] < sent["pick"]["to"]


def test_a_closed_picker_sends_no_pick_and_an_empty_one_says_so(made):
    w, asked, _ = made
    QTest.keyClicks(w.box, "hi")
    w.pick_button.click()
    w.pick.tabs["calendar"].click()
    QTest.mouseClick(w.send_button, Qt.MouseButton.LeftButton)
    assert asked == [] and "Tick what to look in" in w.note.text() and w.box.text() == "hi"
    w.pick_button.click()
    QTest.mouseClick(w.send_button, Qt.MouseButton.LeftButton)
    assert "pick" not in asked[-1][1]


def test_the_box_is_at_the_bottom_of_the_tab_however_little_was_said():
    """It sat in the middle of the window under a short conversation."""
    from assistant.calendar_ui.playground.panel import TabPanel
    from assistant.playground.client import TabClient
    app = QApplication.instance() or QApplication([])
    tab = {"name": "ask", "label": "Ask", "fields": [], "blocks": [{"type": "chat", "id": "chat"}]}
    p = TabPanel("ask", "Ask", TabClient(transport=lambda *a, **k: (200, {"tab": tab, "data": {"chat": _data()}})), sync=True)
    p.resize(800, 900)
    p.show()
    p.reload()
    app.processEvents()
    chat = p.findChild(blocks.Chat)
    assert chat.box.mapTo(p, chat.box.rect().bottomLeft()).y() > 800
    p.close()
    p.deleteLater()
    app.processEvents()
