"""Settings ▸ Server ▸ this computer's name: typed, saved, reset (TASKS item 62).
Clicked for real; the widgets are held by reference, never found by walking."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant import config_store, device_identity  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def row(qapp, tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text("theme: dark\n")
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(path))
    monkeypatch.setattr(device_identity, "automatic_name", lambda system=None: "studybox")
    monkeypatch.setattr(device_identity, "platform_label", lambda system=None: "Linux")
    device_identity._cache.clear()
    from assistant.calendar_ui.device_name_row import DeviceNameRow
    w = DeviceNameRow(config_path=str(path))
    w.show()
    yield w, path
    w.close()
    w.deleteLater()
    device_identity._cache.clear()


def _bump(path):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))


def test_it_starts_automatic(row):
    w, _ = row
    assert w.name_edit.text() == "studybox"
    assert "automatic" in w.status.text()
    assert w.status.textFormat() == Qt.TextFormat.PlainText


def test_typing_a_name_and_saving_sets_it_by_hand(row, monkeypatch):
    w, path = row
    w.name_edit.clear()
    QTest.keyClicks(w.name_edit, "Study PC")
    real_write = w._write
    monkeypatch.setattr(w, "_write", lambda n, p: (real_write(n, p), _bump(path))[0])
    QTest.mouseClick(w.save_button, Qt.MouseButton.LeftButton)
    assert 'name: "Study PC"' in path.read_text()
    assert device_identity.this_device()["name"] == "Study PC"
    assert "set by hand" in w.status.text()


def test_reset_to_automatic_empties_the_name(row, monkeypatch):
    w, path = row
    config_store.set_values({"device": {"name": "Study PC"}}, path=str(path))
    _bump(path)
    w.refresh()
    real_write = w._write
    monkeypatch.setattr(w, "_write", lambda n, p: (real_write(n, p), _bump(path))[0])
    QTest.mouseClick(w.reset_button, Qt.MouseButton.LeftButton)
    assert device_identity.this_device()["automatic"] is True
    assert w.name_edit.text() == "studybox"


def test_saving_the_automatic_name_back_stays_automatic(row, monkeypatch):
    w, path = row
    real_write = w._write
    monkeypatch.setattr(w, "_write", lambda n, p: (real_write(n, p), _bump(path))[0])
    QTest.mouseClick(w.save_button, Qt.MouseButton.LeftButton)
    assert device_identity.this_device()["automatic"] is True
