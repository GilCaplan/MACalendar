"""A correction or verdict the person gives in the thinking panel is never
lost silently (TASKS 58): if saving it fails, a WARNING says so."""
from __future__ import annotations

import logging
import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui import thinking_panel  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _Broken:
    def add_alias(self, *_a):
        raise OSError("disk full")

    def set_feedback(self, *_a):
        raise OSError("disk full")


def test_a_word_fix_that_cannot_be_saved_is_logged(qapp, monkeypatch, caplog):
    monkeypatch.setattr("assistant.stt.vocab.get_vocab", lambda: _Broken())
    dlg = thinking_panel.QuickFixDialog("borg")
    dlg.show()
    dlg._edit.clear()
    with caplog.at_level(logging.WARNING, logger=thinking_panel.__name__):
        QTest.keyClicks(dlg._edit, "burger")
        QTest.keyClick(dlg._edit, Qt.Key.Key_Return)
    assert any("vocabulary fix" in r.getMessage() and r.exc_info for r in caplog.records)
    dlg.deleteLater()


def test_feedback_that_cannot_be_saved_is_logged(monkeypatch, caplog):
    monkeypatch.setattr("assistant.intent.memory.get_memory", lambda: _Broken())
    with caplog.at_level(logging.WARNING, logger=thinking_panel.__name__):
        thinking_panel.ThinkingPanel._on_feedback(None, {"memory_id": 12}, "approved")
    assert any("feedback" in r.getMessage() and r.exc_info for r in caplog.records)
