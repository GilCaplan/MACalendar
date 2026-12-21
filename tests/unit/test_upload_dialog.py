"""The Mac's upload dialog (TASKS 68): clicked for real, widgets held by
reference, the server faked — what it sends, and what it tells the person."""
from __future__ import annotations

import json
import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui import upload_dialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def dialog(qapp):
    sent = []

    def fake_post(raw, port, headers):
        sent.append((json.loads(raw), port, headers))
        return 200, {"created": 1, "skipped": 0, "errors": 1, "results": [
            {"kind": "event", "index": 0, "status": "created", "id": 7},
            {"kind": "todo", "index": 0, "status": "error", "error": "title is required"}]}
    d = upload_dialog.UploadDialog(port=8123, headers={"X-Session-Token": "t"}, post=fake_post)
    d.show()
    yield d, sent
    d.close()
    d.deleteLater()


def test_upload_with_nothing_entered_says_so_and_sends_nothing(dialog):
    d, sent = dialog
    QTest.mouseClick(d.upload_button, Qt.MouseButton.LeftButton)
    assert sent == [] and "first" in d.result.text()


def test_pasted_json_is_sent_with_the_session_and_the_answer_is_shown(dialog):
    d, sent = dialog
    doc = {"events": [{"title": "Lunch", "date": "2026-12-03", "start_time": "12:00",
                       "end_time": "13:00"}], "todos": [{}]}
    d.text.setPlainText(json.dumps(doc))
    QTest.mouseClick(d.upload_button, Qt.MouseButton.LeftButton)
    assert sent == [(doc, 8123, {"X-Session-Token": "t"})]
    assert "1 added" in d.result.text() and "To-do 1: title is required" in d.result.text()
    assert d.result.textFormat() == Qt.TextFormat.PlainText


def test_a_chosen_file_fills_the_box(dialog, tmp_path):
    d, _ = dialog
    f = tmp_path / "items.json"
    f.write_text('{"todos": [{"title": "Water plants"}]}')
    d.choose_file(str(f))
    assert "Water plants" in d.text.toPlainText()


def test_a_file_over_the_cap_is_refused_before_sending(dialog, tmp_path):
    d, sent = dialog
    f = tmp_path / "big.json"
    f.write_bytes(b"x" * (upload_dialog.MAX_BYTES + 1))
    d.choose_file(str(f))
    assert "larger than 1 MB" in d.result.text() and sent == []


def test_a_refused_file_shows_the_servers_reason():
    assert upload_dialog.summarise(400, {"error": "at most 500 items per file"}) == \
        "Not uploaded: at most 500 items per file"
    assert "isn't answering" in upload_dialog.summarise(0, {"error": "The server isn't answering."})


def test_copy_format_puts_the_whole_format_on_the_clipboard(dialog, qapp):
    """Gil: a copy button rather than a message saying where the format is."""
    from assistant.upload.schema import FORMAT_PATH
    d, _ = dialog
    QTest.mouseClick(d.copy_button, Qt.MouseButton.LeftButton)
    assert qapp.clipboard().text() == FORMAT_PATH.read_text(encoding="utf-8")
    assert "copied" in d.result.text()


def _wait_for(cond, ms=3000):
    waited = 0
    while not cond() and waited < ms:
        QTest.qWait(20)
        waited += 20


def test_draft_with_ai_fills_the_box_and_uploads_nothing(qapp):
    sent, asked = [], []
    answer = {"json": '{"version": 1, "todos": [{"title": "Call the bank"}]}', "count": 1,
              "problems": [], "warnings": ["To-do 1: its title is not in your text — check it"]}

    def fake_draft(words, port, headers):
        asked.append((words, port))
        return 200, answer
    d = upload_dialog.UploadDialog(port=8123, post=lambda *a: sent.append(a) or (200, {}),
                                   draft=fake_draft)
    d.show()
    QTest.mouseClick(d.draft_button, Qt.MouseButton.LeftButton)
    assert "first" in d.result.text() and asked == []
    QTest.keyClicks(d.ask, "call the bank")
    QTest.mouseClick(d.draft_button, Qt.MouseButton.LeftButton)
    _wait_for(lambda: d.draft_button.isEnabled() and asked)
    assert asked == [("call the bank", 8123)] and sent == []
    assert "Call the bank" in d.text.toPlainText()
    assert "Drafted 1 item." in d.result.text() and "check it" in d.result.text()
    d.close()
    d.deleteLater()


def test_a_failed_draft_leaves_the_box_alone():
    assert upload_dialog.summarise_draft(503, {"error": "the model is not answering"}) == \
        "No draft: the model is not answering"
    assert "nothing to add" in upload_dialog.summarise_draft(200, {"count": 0})
