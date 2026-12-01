"""The Mac's history screens with the hub away say so instead of failing, and
a command the hub parked is retried on the hub (Gil, 2026-12-01: one copy)."""
from __future__ import annotations

import time

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.intent import remote_memory  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def away(monkeypatch):
    import requests

    def down(*a, **k):
        raise requests.exceptions.ConnectionError("refused")
    monkeypatch.setattr(requests, "request", down)
    monkeypatch.setattr(remote_memory, "memory_for_this_machine",
                        lambda: remote_memory.RemoteMemory("http://hub.invalid:8080"))


def test_the_review_screen_says_the_hub_is_away(app, away):
    from assistant.calendar_ui.review_dialog import ReviewDialog
    d = ReviewDialog()
    d.reload()
    assert d._intro.text() == remote_memory.AWAY
    assert not d._skip_btn.isVisible()


def test_the_vocabulary_log_says_the_hub_is_away(app, away):
    from PyQt6.QtWidgets import QLabel

    from assistant.calendar_ui.vocab_dialog import VocabDialog
    d = VocabDialog()
    assert any(lab.text() == remote_memory.AWAY for lab in d.findChildren(QLabel))


def test_a_command_parked_on_the_hub_is_retried_there(monkeypatch):
    import requests

    from assistant.calendar_ui import thinking_panel
    sent = []
    monkeypatch.setattr(requests, "post", lambda url, **k: sent.append(url))
    thinking_panel._retry_on("http://hub.invalid:8080", 42)
    for _ in range(50):
        if sent:
            break
        time.sleep(0.02)
    assert sent == ["http://hub.invalid:8080/pending/42/retry"]
