"""The thinking card's "go to" reaches the calendar over its own socket
(2026-12-13). The card is another process that talks to nothing else, so what
crosses is one JSON line — and it must reach an open calendar WITHOUT the card
becoming one (`claim` would take the lock if nobody were listening)."""
from __future__ import annotations

import uuid

import pytest

pytest.importorskip("PyQt6.QtNetwork")
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant import single_instance  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def name():
    return f"macalendar-test-{uuid.uuid4().hex[:10]}"       # never a real app's


def test_tell_delivers_the_message_to_the_open_copy(qapp, name):
    one = single_instance.claim(name)
    got = []
    one.on_message(got.append)
    msg = {"do": "show_item", "kind": "event", "id": 42, "date": "2026-12-15", "title": "Dentist"}
    assert single_instance.tell(name, msg) is True
    QTest.qWait(300)
    assert got == [msg]
    one.release()


def test_tell_to_nobody_is_false_and_takes_nothing(qapp, name):
    assert single_instance.tell(name, {"do": "show_item"}) is False
    # nothing was claimed: the real copy can still start
    one = single_instance.claim(name)
    assert one is not None
    one.release()


def test_the_calendar_hands_a_show_item_to_its_window():
    """main.py routes the message; the window method exists to receive it."""
    from pathlib import Path
    root = Path(single_instance.__file__).parent
    main = (root / "main.py").read_text()
    assert '"show_item"' in main and "window.show_item(" in main
    assert "def show_item(" in (root / "calendar_ui" / "window.py").read_text()
    assert "_on_open_item" in (root / "thinking_hud.py").read_text()
