"""Ask Jude about a passage of a daily reading on the PC (Gil, 2026-12-05:
"the holding to ask Jude works on phone, not on pc"). Right-click or hold a
passage, highlight part of it, ask: the Jude window opens with the question.
Invented passages; opening Jude is stood in for."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtGui import QContextMenuEvent, QTextCursor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402

ITEMS = [{"id": "Sample Book|1:1", "data": {"en": "In the beginning the sample was made.",
                                           "he": "בראשית נעשה הדוגמה."}},
         {"id": "Sample Book|1:2", "data": {"en": "And the sample was good.", "he": "והדוגמה טובה."}}]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _pair(qapp):
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None)
    pair = blocks.TextPair({"type": "text_pair", "id": "r", "left": "en", "right": "he", "work": "Sample Book"},
                           {"items": ITEMS}, ctx)
    pair.resize(800, 600)
    pair.show()
    qapp.processEvents()
    return pair


def test_a_right_click_asks_jude_about_the_highlighted_words(qapp, monkeypatch):
    sent = []
    monkeypatch.setattr(blocks, "open_jude", sent.append)
    pair = _pair(qapp)
    passage = pair.findChildren(blocks._Passage, "pg_pair_passage")[1]
    QApplication.sendEvent(passage, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5),
                                                      passage.mapToGlobal(QPoint(5, 5))))
    act = next(a for a in passage.menu.actions() if a.objectName() == "pg_pair_ask_jude")
    act.trigger()
    dlg = pair.ask_dialog
    assert dlg.ref == "Sample Book 1:2"
    box = dlg.texts[0]
    cur = box.textCursor()
    cur.setPosition(8)
    cur.setPosition(14, QTextCursor.MoveMode.KeepAnchor)        # "sample"
    box.setTextCursor(cur)
    QTest.keyClicks(dlg.prompt, "Which sample?")
    QTest.mouseClick(dlg.findChild(QPushButton, "pg_ask_send"), Qt.MouseButton.LeftButton)
    assert sent == ["Which sample?\n\nOn Sample Book 1:2: “sample”"]


def test_holding_a_passage_asks_too_and_a_click_does_not(qapp, monkeypatch):
    sent = []
    monkeypatch.setattr(blocks, "open_jude", sent.append)
    pair = _pair(qapp)
    passage = pair.findChildren(blocks._Passage, "pg_pair_passage")[0]
    QTest.mouseClick(passage, Qt.MouseButton.LeftButton)        # a plain click: nothing
    QTest.qWait(blocks._Passage.HOLD_MS + 150)
    assert getattr(pair, "ask_dialog", None) is None
    QTest.mousePress(passage, Qt.MouseButton.LeftButton)
    QTest.qWait(blocks._Passage.HOLD_MS + 150)
    QTest.mouseRelease(passage, Qt.MouseButton.LeftButton)
    dlg = pair.ask_dialog
    assert dlg is not None and dlg.ref == "Sample Book 1:1"
    QTest.mouseClick(dlg.findChild(QPushButton, "pg_ask_send"), Qt.MouseButton.LeftButton)
    assert sent[0].startswith("Explain this passage.\n\nOn Sample Book 1:1: “In the beginning")


def test_the_jude_window_takes_a_question_to_ask_on_opening():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[2] / "assistant/jude/app.py").read_text(encoding="utf-8")
    assert 'parser.add_argument("--ask", default="")' in src and "window.ask(args.ask.strip()" in src
