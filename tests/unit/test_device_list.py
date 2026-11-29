"""The Mac's Account tab: every enrolled device, renameable (TASKS 62).
Real clicks (QTest), and the API is injected, never the live one."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel  # noqa: E402

from assistant.calendar_ui import device_list  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _make(qapp, devices, answer=None, typed="Kitchen iPad"):
    renamed = []

    def rename(did, name):
        renamed.append((did, name))
        if answer is None:
            devices[did]["label"] = name
        return answer
    w = device_list.DeviceList(fetch=lambda: dict(devices), rename=rename, ask=lambda cur: typed)
    w.show()
    return w, renamed


def _texts(w):
    return [lbl.text() for lbl in w.findChildren(QLabel)]


def test_each_device_is_listed_by_its_name(qapp):
    w, _ = _make(qapp, {"a1": {"label": "Phone", "source": "ios", "last_seen": 0},
                        "b2": {"label": "Desk", "source": "mac", "last_seen": 1, "revoked": True}})
    texts = " | ".join(_texts(w))
    assert "Phone — iPhone, last seen never" in texts and "Desk — computer" in texts
    assert "(revoked)" in texts


def test_rename_sends_the_new_name_and_shows_it(qapp):
    devices = {"a1": {"label": "iPhone", "source": "ios", "last_seen": 0}}
    w, renamed = _make(qapp, devices)
    QTest.mouseClick(w.rename_buttons["a1"], Qt.MouseButton.LeftButton)
    assert renamed == [("a1", "Kitchen iPad")]
    assert any("Kitchen iPad" in t for t in _texts(w)) and "Renamed" in w.note.text()


def test_a_refused_name_is_said_and_nothing_changes(qapp):
    devices = {"a1": {"label": "iPhone", "source": "ios", "last_seen": 0}}
    w, _ = _make(qapp, devices, answer="That name is empty.")
    QTest.mouseClick(w.rename_buttons["a1"], Qt.MouseButton.LeftButton)
    assert w.note.text() == "That name is empty."


def test_a_cancelled_or_unchanged_name_sends_nothing(qapp):
    devices = {"a1": {"label": "iPhone", "source": "ios", "last_seen": 0}}
    for typed in (None, "", "iPhone"):
        w, renamed = _make(qapp, devices, typed=typed)
        QTest.mouseClick(w.rename_buttons["a1"], Qt.MouseButton.LeftButton)
        assert renamed == []


def test_a_name_is_plain_text_never_markup(qapp):
    w, _ = _make(qapp, {"a1": {"label": "<b>x</b><img src=y>", "source": "ios", "last_seen": 0}})
    labels = [lbl for lbl in w.findChildren(QLabel) if "<b>x</b>" in lbl.text()]
    assert labels and all(lbl.textFormat() == Qt.TextFormat.PlainText for lbl in labels)


def test_an_unreachable_server_shows_an_empty_list(qapp):
    assert device_list.fetch_devices(1, {}) == {}
