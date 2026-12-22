"""Ask's Mac block (T25), clicked for real with the server faked."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QAbstractButton, QApplication, QCheckBox, QComboBox, QFrame, QLabel, QPushButton  # noqa: E402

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
        if (values or {}).get("do") in ("list", "search"):   # the chats panel's own reading (T35): not the chat's
            return {"panel": {"folders": [], "pinned": [], "chats": [{"id": "a" * 12, "title": "Week"}], "more": False,
                              "loose": 1, "binned": 0}, "found": {"q": "", "found": []}}
        asked.append((action, values, rid))
        return answers.pop(0) if answers else _data()
    w = blocks.make({"type": "chat", "id": "chat"}, _data(), blocks.Ctx(tab={}, act=lambda *a: True, ask=ask,
                                                                     ask_later=lambda a, v, r, done: done(ask(a, v, r))))
    w.show()
    yield w, asked, answers
    w.timer.stop()
    w.close()
    w.deleteLater()
    app.processEvents()


TRACE = [{"say": x, "state": "done", "secs": 0.2, "more": [f"about {x}"], "note": "", "stuck": False}
         for x in ("Choosing a model", "Reading your days", "Looking for free time", "Thinking about what it found")]
CARDS = {"kind": "events", "count": "2 events", "span": "Fri 7 Mar", "left": 0, "groups": [
    {"title": "Fri 7 Mar", "tags": ["Dana away"], "rows": [{"at": "10:00", "to": "11:00", "title": "Pottery"},
                                                            {"at": "19:00", "to": "20:00", "title": "\u05d0\u05e8\u05d5\u05d7\u05d4"}]}]}


def _said(w, name, kind=QLabel):
    return [x.text() for x in w.scroll.widget().findChildren(kind, name)]


def _press(w, name, n=-1, kind=QAbstractButton):
    QTest.mouseClick(w.scroll.widget().findChildren(kind, name)[n], Qt.MouseButton.LeftButton)
    QTest.qWait(5)                                       # it is drawn again after the press


def _click_in(menu, action):
    act = next(a for a in menu.actions() if a.objectName() == action)
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(act).center())
    QTest.qWait(20)


def _choose(w, action, button="pg_chat_answer_more", n=-1):
    """Open a ••• button's menu, then click the item named `action` in it. Opened
    with popup, not the button's own exec, which waits and froze CI (2026-12-22)."""
    b = w.scroll.widget().findChildren(QAbstractButton, button)[n]
    menu = b.menu()
    menu.popup(b.mapToGlobal(b.rect().bottomLeft()))
    QTest.qWait(20)
    _click_in(menu, action)


def _right_click(w, turn_role, action, n=-1):
    """Right-click a message's words (a real event), then the item named `action`."""
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QMenu
    frame = w.scroll.widget().findChildren(QFrame, "pg_chat_turn_" + turn_role)[n]
    words = frame.findChildren(QLabel)[-1]               # on the words: they pass it up to the message
    QApplication.sendEvent(words, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, words.rect().center(),
                                                    words.mapToGlobal(words.rect().center())))
    QTest.qWait(20)
    menu = next(m for m in w.findChildren(QMenu) if m.isVisible())
    _click_in(menu, action)


def _working(steps, **last):
    return {"id": 2, "role": "assistant", "text": "", "status": "thinking", "trace": steps[:-1] + [{**steps[-1], "state": "now", **last}]}


def test_a_question_is_sent_and_polled_until_the_answer_is_there(made):
    w, asked, answers = made
    w.timer.setInterval(10)
    answers += [_data([{"role": "user", "text": "free friday?"}, _working(TRACE)], True),
                _data([{"id": 2, "role": "assistant", "text": "<b>Yes</b>", "status": "done", "trace": TRACE, "secs": 4}])]
    QTest.keyClicks(w.box, "free friday?")
    QTest.mouseClick(w.send_button, Qt.MouseButton.LeftButton)
    assert asked[0] == ("chat.query", {"chat": "a" * 12, "do": "send", "text": "free friday?", "runs": True}, "chat")
    assert w.send_button.accessibleName() == "Stop"
    for _ in range(100):
        if w.send_button.accessibleName() == "Send":
            break
        QTest.qWait(10)
    said = w.scroll.widget().findChildren(QLabel, "pg_chat_text")[-1]
    assert said.text() == "<b>Yes</b>" and said.textFormat() == Qt.TextFormat.PlainText
    assert not w.timer.isActive()


def test_the_last_three_steps_show_and_a_press_shows_them_all_with_what_they_found(made):
    w, _, _ = made
    w.data = _data([_working(TRACE, more=["one", "12 words so far"], note="Slower than usual.")], True)
    w.draw()
    assert _said(w, "pg_chat_step") == [x["say"] for x in TRACE[-3:]]
    assert _said(w, "pg_chat_step_more") == ["12 words so far"] and _said(w, "pg_chat_step_note") == ["Slower than usual."]
    _press(w, "pg_chat_how")
    assert _said(w, "pg_chat_step") == [x["say"] for x in TRACE]
    assert _said(w, "pg_chat_step_more")[0] == "about Choosing a model"
    w.draw()                                             # a poll keeps them open
    assert len(_said(w, "pg_chat_step")) == 4
    w.data = _data([{"id": 2, "role": "assistant", "text": "Yes.", "status": "done", "trace": TRACE, "secs": 4}])
    w.draw()                                             # the answer is there: folded, and it still opens
    assert _said(w, "pg_chat_step") == []
    _press(w, "pg_chat_how")
    assert len(_said(w, "pg_chat_step")) == 4


def test_an_earlier_answers_steps_open_and_shut_and_the_page_stays(made):
    w, _, _ = made
    w.resize(700, 420)
    w.data = _data([x for i in range(1, 13, 2) for x in (
        {"id": i, "role": "user", "text": f"question {i}"},
        {"id": i + 1, "role": "assistant", "text": f"answer {i}", "status": "done", "trace": TRACE, "secs": 3})])
    w.draw()
    QTest.qWait(20)
    bar = w.scroll.verticalScrollBar()
    assert len(_said(w, "pg_chat_how", QPushButton)) == 6 and bar.value() == bar.maximum() > 0
    at = bar.value()
    _press(w, "pg_chat_how", -2)
    assert _said(w, "pg_chat_step") == [x["say"] for x in TRACE] and w.shown_how == {10}
    QTest.qWait(20)
    assert bar.value() == at < bar.maximum()
    _press(w, "pg_chat_how", 0)
    assert w.shown_how == {2, 10}
    _press(w, "pg_chat_how", -2)
    assert w.shown_how == {2} and len(_said(w, "pg_chat_step")) == 4


def test_a_stuck_answer_says_so_and_can_be_cancelled(made):
    w, asked, _ = made
    w.data = _data([_working(TRACE, note="Nothing for 60 s.", stuck=True)], True)
    w.draw()
    assert _said(w, "pg_chat_stuck") == ["Nothing for 60 s."]
    _press(w, "pg_chat_cancel")
    assert asked[-1][1] == {"chat": "a" * 12, "do": "remove", "kind": "ask", "id": 2}


def test_an_answer_opens_its_days_and_offers_what_to_ask_next(made):
    w, asked, _ = made
    w.data = {**_data([{"id": 4, "role": "assistant", "text": "One thing.", "status": "done", "cards": CARDS, "trace": TRACE}]),
              "next": ["When am I free?"]}
    w.draw()
    assert _said(w, "pg_chat_row") == []
    _press(w, "pg_chat_show")
    assert _said(w, "pg_chat_row")[0] == "Pottery" and _said(w, "pg_chat_tag") == ["Dana away"]
    _press(w, "pg_chat_next")
    assert asked[-1][1]["text"] == "When am I free?"


def test_a_question_is_edited_an_answer_written_again_and_a_talk_branched(made):
    w, asked, answers = made
    talk = _data([{"id": 1, "role": "user", "text": "free friday?"}, {"id": 2, "role": "assistant", "text": "Yes.", "status": "done"}])
    answers += [talk] * 4
    w.data = talk
    w.draw()
    _choose(w, "pg_chat_retry")                          # one ••• under the answer (pick A, 2026-12-22)
    _choose(w, "pg_chat_fork")
    assert [a[1]["do"] for a in asked] == ["retry", "fork"] and asked[-1][1]["id"] == 2
    assert not w.scroll.widget().findChildren(QAbstractButton, "pg_chat_edit")   # no pencil beside a question
    _right_click(w, "user", "pg_chat_edit")
    assert w.box.text() == "free friday?"
    QTest.keyClick(w.box, Qt.Key.Key_Escape)
    assert w.box.text() == ""
    QTest.keyClick(w.box, Qt.Key.Key_Up)                 # the last question, back in the box
    QTest.keyClicks(w.box, " or saturday?")
    QTest.keyClick(w.box, Qt.Key.Key_Return)
    assert asked[-1][1] == {"chat": "a" * 12, "do": "edit", "id": 1, "text": "free friday? or saturday?", "runs": True}


def test_what_else_waits_is_said_once_and_can_be_cancelled(made):
    w, asked, _ = made
    w.data = {**_data([_working(TRACE)], True), "queue": [{"kind": "ask", "id": 2, "text": "this one", "why": ""},
                                                         {"kind": "command", "id": 9, "text": "lunch with dana", "why": "no room"}]}
    w.draw()
    assert _said(w, "pg_chat_queue") == ["Also waiting. Command: lunch with dana"]
    _press(w, "pg_chat_queue_remove")
    assert asked[-1][1]["kind"] == "command" and asked[-1][1]["id"] == 9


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
    w.more.menu().actions()[0].trigger()
    assert w.settings.isVisible()
    w.findChildren(QCheckBox, "pg_chat_tab_timer")[-1].click()
    assert asked[-1][1]["do"] == "settings" and asked[-1][1]["tabs"] == {"timer": True}


def test_a_question_carries_the_data_picked_and_look_shows_it_first(made):
    w, asked, answers = made
    QTest.mouseClick(w.pick_button, Qt.MouseButton.LeftButton)
    assert w.pick.isVisible()
    w.pick.spans["Last 7 days"].trigger()
    assert w.pick.day_menu.text().startswith("Last 7 days")
    w.pick.tabs["timer"].click()
    w.pick.tags["garden"].click()
    QTest.keyClicks(w.pick.words, "gym")
    looks = len(asked)
    answers.append({**_data(), "look": {"found": {"calendar": 2}, "cards": {**CARDS, "span": "3 to 9 Mar"}}})
    QTest.qWait(320)                                     # nothing to press: it follows the pick, once for all of it
    assert len(asked) == looks + 1 and w.pick.head.text() == "2 events, 3 to 9 Mar  \u25b4"
    assert [x.text() for x in w.pick.list.findChildren(QLabel, "pg_chat_row")][0] == "Pottery"
    QTest.mouseClick(w.pick.head, Qt.MouseButton.LeftButton)
    assert not w.pick.list.isVisible() and w.pick.head.isVisible()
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
    p.resize(1000, 640)
    p.show()
    p.reload()
    app.processEvents()
    chat = p.findChild(blocks.Chat)
    assert 580 < chat.box.mapTo(p, chat.box.rect().bottomLeft()).y() < 640
    chat.pick_button.click()                             # the data picked pushed the box off the window (2026-12-21)
    for _ in range(3):
        app.processEvents()
    assert chat.box.mapTo(p, chat.box.rect().bottomLeft()).y() < 640
    p.close()
    p.deleteLater()
    app.processEvents()


COMMANDS = [{"name": "action", "takes": "what to do", "about": "Do something"}, {"name": "todos", "takes": "", "about": "Your open to-dos"},
            {"name": "today", "takes": "", "about": "What's on today"}]


def test_a_slash_offers_the_commands_and_an_action_goes_to_the_engine(made):
    w, asked, answers = made
    w.data = {**_data(), "options": {**OPTIONS, "commands": COMMANDS}}
    w.draw()
    QTest.keyClicks(w.box, "/")
    assert w.slash.isVisible() and len(w.slash.widget().findChildren(QPushButton)) == 3
    QTest.keyClicks(w.box, "a")
    assert [b.accessibleName() for b in w.slash.widget().findChildren(QPushButton)] == ["/action"]
    QTest.keyClick(w.box, Qt.Key.Key_Tab)
    assert w.box.text() == "/action " and not w.slash.isVisible()
    QTest.keyClicks(w.box, "book the dentist friday at 10")
    answers += [{**_data(thinking=True), "run": {"command": "book the dentist friday at 10", "id": 7}},
                {"message": "", "committed": [{"id": 1}]}, _data()]
    QTest.keyClick(w.box, Qt.Key.Key_Return)
    assert [a[0] for a in asked[-3:]] == ["chat.query", "chat.confirm", "chat.query"]
    assert asked[-2][1] == {"command": "book the dentist friday at 10"}
    assert asked[-1][1] == {"chat": "a" * 12, "do": "ran", "id": 7, "text": "Done."}


def test_what_the_engine_did_is_never_said_better_than_it_was(made):
    w, _, _ = made
    assert w.engine_said({"message": "Deleted it."}) == "Deleted it."
    assert w.engine_said({"message": "", "committed": []}).startswith("Nothing was changed")


def test_an_unused_branch_can_be_taken_back(made):
    w, asked, _ = made
    w.data = {**_data([{"id": 1, "role": "user", "text": "hi"}, {"id": 2, "role": "assistant", "text": "Yes.", "status": "done"}]), "before": "Week"}
    w.draw()
    _press(w, "pg_chat_back")
    assert asked[-1][1]["do"] == "back"
    w.data = _data()
    w.draw()
    assert w.scroll.widget().findChildren(QPushButton, "pg_chat_back") == []


def test_the_answer_and_every_step_have_a_box_of_their_own(made):
    w, _, _ = made
    w.data = _data([{"id": 1, "role": "user", "text": "hi"},
                    {"id": 2, "role": "assistant", "text": "Yes.", "status": "done", "trace": TRACE, "cards": CARDS}])
    w.draw()
    answer = w.scroll.widget().findChildren(QFrame, "pg_chat_answer")
    assert len(answer) == 1 and answer[0].isVisible()
    _press(w, "pg_chat_how")
    boxes = w.scroll.widget().findChildren(QFrame, "pg_chat_step_box")
    assert len(boxes) == len(TRACE) and all(b.width() <= 560 for b in boxes)
    inside = w.scroll.widget().findChildren(QFrame, "pg_chat_answer")[0]
    assert not inside.findChildren(QFrame, "pg_chat_step_box")               # the steps are not part of the answer


def test_a_look_picked_in_settings_is_sent_and_drawn_at_once(made):
    from assistant.features.ask import looks
    w, asked, answers = made
    base = {**_data(), "options": {**OPTIONS, "looks": looks.options()}}
    base["settings"] = {**base["settings"], "looks": looks.DEFAULTS}
    w.data = base
    w.draw()
    violet = looks.COLOURS["violet"][1 if not w.ctx.dark else 2]
    before = w.styleSheet()
    new = {**looks.DEFAULTS, "steps": {"shape": "line", "colour": "violet"}}
    answers.append({**base, "settings": {**base["settings"], "looks": new}})
    box = w.settings.findChild(QComboBox, "pg_chat_look_steps_colour")
    box.activated.emit(box.findData("violet"))
    assert asked[-1][1]["looks"] == {"steps": {"colour": "violet"}}
    assert w.styleSheet() != before and f"border-left: 3px solid {violet}" in w.styleSheet()


def test_the_details_of_an_event_are_under_it(made):
    w, _, _ = made
    card = {**CARDS, "groups": [{"title": "Fri 7 Mar", "tags": [], "rows": [
        {"at": "10:00", "to": "11:00", "title": "Pottery", "more": ["1 h", "Studio 4", "Bring the apron and the two bowls from the last time we met"]}]}]}
    w.data = _data([{"id": 2, "role": "assistant", "text": "Yes.", "status": "done", "trace": TRACE, "cards": card}])
    w.draw()
    _press(w, "pg_chat_show")
    assert _said(w, "pg_chat_row_more") == ["1 h \u00b7 Studio 4", "Bring the apron and the two bowls from the last time we met"]


def test_the_guide_opens_from_the_menu_and_a_command_in_it_goes_to_the_box(made):
    from assistant.features.ask import guide
    w, asked, answers = made
    parts = guide.parts({"calendar": True})
    answers.append({**_data(), "guide": parts})
    next(a for a in w.more.menu().actions() if a.text() == "What MAChatbot can do").trigger()
    assert asked[-1][1]["do"] == "guide"
    assert _said(w, "pg_chat_guide_title") == [p["title"] for p in parts]
    assert w.scroll.verticalScrollBar().value() == 0
    action = next(b for b in w.scroll.widget().findChildren(QPushButton, "pg_chat_guide_item") if b.text() == "/action")
    QTest.mouseClick(action, Qt.MouseButton.LeftButton)
    QTest.qWait(5)
    assert w.guide is None and w.box.text() == "/action "


def test_a_magic_word_plays_here_as_anywhere_and_is_asked_only_with_more_to_it(made, monkeypatch):
    from assistant import magic_words
    w, asked, _ = made
    heard = []
    monkeypatch.setattr(magic_words, "heard", lambda text, bare: heard.append((text, bare)) or (bare and text == "dragon!"))
    QTest.keyClicks(w.box, "dragon!")
    QTest.keyClick(w.box, Qt.Key.Key_Return)
    assert asked == [] and w.box.text() == "" and "only played" in w.note.text()
    QTest.keyClicks(w.box, "when is the dog walk?")
    QTest.keyClick(w.box, Qt.Key.Key_Return)
    assert asked[-1][1]["text"] == "when is the dog walk?" and heard[-1] == ("when is the dog walk?", False)


def test_the_menu_shortens_and_forgets_and_says_how_full(made):
    w, asked, answers = made
    spoken = {**_data([{"id": 1, "role": "user", "text": "hi"}, {"id": 2, "role": "assistant", "text": "Hello.", "status": "done", "trace": []}]), "full": 41}
    w.data = spoken
    w.draw()
    names = {a.text(): a for a in w.more.menu().actions()}
    names["Shorten for the model (41% full)"].trigger()
    assert (asked[-1][1]["do"], asked[-1][1]["text"]) == ("send", "/compact")
    w.data = spoken
    w.draw()
    {a.text(): a for a in w.more.menu().actions()}["Clear: start a new chat"].trigger()
    assert asked[-1][1]["text"] == "/clear"


def test_what_it_remembers_is_folded_until_it_is_pressed(made):
    w, asked, answers = made
    w.data = {**_data([{"id": 1, "role": "user", "text": "hi"}, {"id": 2, "role": "assistant", "text": "Hello.", "status": "done", "trace": []}]),
              "summary": "- Likes tea (came up 2 times)\nA chat about tea."}
    w.draw()
    assert _said(w, "pg_chat_summary") == []
    QTest.mouseClick(next(b for b in w.scroll.widget().findChildren(QAbstractButton, "pg_chat_how") if "remembers" in b.text()), Qt.MouseButton.LeftButton)
    QTest.qWait(20)
    assert "Likes tea (came up 2 times)" in _said(w, "pg_chat_summary")[0]


def test_an_answer_put_into_hebrew_reads_right_to_left_and_shows_its_english(made):
    """T27: the English it was written in is one click away, and the Hebrew sits on the right."""
    w, asked, answers = made
    he = "\u200f\u05d9\u05e9 \u05dc\u05da \u2068Dentist\u2069 \u05d1\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9."
    w.data = _data([{"id": 1, "role": "user", "text": "\u05de\u05d4 \u05d9\u05e9?"},
                    {"id": 2, "role": "assistant", "text": he, "english": "You have Dentist on Tuesday.", "status": "done"}])
    w.draw()
    said = w.scroll.widget().findChildren(QLabel, "pg_chat_text")[-1]
    assert said.text() == he and said.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert said.alignment() & Qt.AlignmentFlag.AlignRight
    _press(w, "pg_chat_english")
    QTest.qWait(20)
    said = w.scroll.widget().findChildren(QLabel, "pg_chat_text")[-1]
    assert said.text() == "You have Dentist on Tuesday." and said.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert _said(w, "pg_chat_english", QAbstractButton) == ["Hebrew"]
    assert not asked                                                            # nothing asked of the hub: it was all there


def test_answers_in_is_picked_in_settings(made):
    w, asked, answers = made
    w.data = {**_data(), "options": {**OPTIONS, "tongues": {"same": "Same as my question", "english": "English", "hebrew": "Hebrew"}},
              "settings": {**_data()["settings"], "tongue": "same"}}
    w.draw()
    box = w.settings.findChild(QComboBox, "pg_chat_tongue")
    assert [box.itemText(i) for i in range(box.count())] == ["Same as my question", "English", "Hebrew"]
    box.activated.emit(2)
    assert asked[-1] == ("chat.query", {"chat": "a" * 12, "do": "settings", "tongue": "hebrew"}, "chat")


# ---------------------------------------------------------------- /mcp: a look-up run by hand, from a form
def _with_lookups(w):
    from assistant.features.ask import lookups
    forms = lookups.forms({"calendar": True, "tasks": True})
    w.data = {**_data(), "options": {**OPTIONS, "commands": [*COMMANDS, {"name": "mcp", "takes": "a look-up", "about": "x"}],
                                     "lookups": forms}}
    w.draw()
    return forms


def test_slash_mcp_opens_a_form_built_from_the_look_ups_own_fields(made):
    from PyQt6.QtWidgets import QLineEdit
    w, asked, answers = made
    _with_lookups(w)
    QTest.keyClicks(w.box, "/mc")
    QTest.mouseClick(w.slash.widget().findChildren(QPushButton)[0], Qt.MouseButton.LeftButton)
    assert w.lookup.isVisible() and w.box.text() == "" and not asked
    which = w.lookup.findChild(QComboBox, "pg_chat_lookup_which")
    off = [which.itemText(i) for i in range(which.count()) if not which.model().item(i).isEnabled()]
    assert off and all(t.endswith("(off in settings)") for t in off)          # a look-up whose tab is off can't be picked
    which.setCurrentIndex(which.findData("free_time"))
    day = w.lookup.findChild(QLineEdit, "pg_chat_lookup_from")
    QTest.keyClicks(day, "2027-03-08")
    QTest.keyClicks(w.lookup.findChild(QLineEdit, "pg_chat_lookup_min_minutes"), "30")
    answers.append(_data([{"id": 1, "role": "user", "text": "/mcp free_time from=2027-03-08 min_minutes=30"}]))
    QTest.mouseClick(w.lookup.findChild(QPushButton, "pg_chat_lookup_go"), Qt.MouseButton.LeftButton)
    assert asked[-1] == ("chat.query", {"chat": "a" * 12, "do": "lookup", "name": "free_time",
                                        "args": {"from": "2027-03-08", "min_minutes": "30"}}, "chat")
    assert not w.lookup.isVisible()                                             # it ran, so the form closes


def test_a_choice_and_a_switch_and_a_refusal_keeps_the_form(made):
    w, asked, answers = made
    _with_lookups(w)
    w.open_lookup()
    which = w.lookup.findChild(QComboBox, "pg_chat_lookup_which")
    which.setCurrentIndex(which.findData("todos"))
    due = w.lookup.findChild(QComboBox, "pg_chat_lookup_due")
    assert [due.itemText(i) for i in range(due.count())] == ["Any", "Overdue", "Today", "Week", "Soon"]
    due.setCurrentIndex(2)
    box = w.lookup.findChild(QCheckBox, "pg_chat_lookup_include_done")
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(8, box.height() // 2))
    w.ctx.ask = lambda *a, **k: (asked.append(a), None)[1]                      # refused: the panel says why
    QTest.mouseClick(w.lookup.findChild(QPushButton, "pg_chat_lookup_go"), Qt.MouseButton.LeftButton)
    assert asked[-1][1]["args"] == {"due": "today", "include_done": True}
    assert w.lookup.isVisible()                                                 # what was filled in is kept


def test_a_look_up_answer_has_a_count_switch_that_starts_on(made):
    w, asked, answers = made
    w.data = _data([{"id": 1, "role": "user", "text": "/mcp events"},
                    {"id": 2, "role": "assistant", "text": "Events: 1 found.", "status": "done", "aside": "looked",
                     "lookup": {"counted": True, "tokens": 42}}])
    w.draw()
    count = w.scroll.widget().findChildren(QPushButton, "pg_chat_lookup_count")[0]
    assert count.isChecked() and "42 tokens" in count.text()
    _press(w, "pg_chat_lookup_count", kind=QPushButton)
    assert asked[-1] == ("chat.query", {"chat": "a" * 12, "do": "count", "id": 2, "on": False}, "chat")


def test_settings_close_when_something_else_is_pressed(made):
    """Gil, 2026-12-22: "on pc when i press settings the moment i press to open
    something else close that". A press inside them, or in one of their own
    lists, keeps them open."""
    w, _asked, _ = made
    w.toggle_settings()
    assert w.settings.isVisible()
    box = w.settings.findChild(QComboBox)
    QTest.mouseClick(box, Qt.MouseButton.LeftButton)            # opens its list: a popup of its own
    QApplication.processEvents()
    assert w.settings.isVisible()
    box.hidePopup()
    QTest.mouseClick(w.settings, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert w.settings.isVisible()
    QTest.mouseClick(w.box, Qt.MouseButton.LeftButton)          # somewhere else: they close
    QApplication.processEvents()
    QApplication.processEvents()
    assert not w.settings.isVisible() and w._closer is None
    w.toggle_settings()
    assert w.settings.isVisible()                               # and open again as before
    w.toggle_settings()
