"""Settings ▸ Server ▸ the auto-reinstall panel, driven with real clicks
(TASKS 66). A fake API: never the live one."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.host.autoreload_panel import AutoreloadPanel  # noqa: E402

STATE = {"available": True, "machine": "mac", "enabled": True, "days": 6, "interval_minutes": 60,
         "phone_chosen": True, "last_good": 1796000000, "next_due": 1796518400,
         "last_result": "ok", "running": False}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    calls, st = [], dict(STATE)

    def api(method, path, body=None):
        calls.append((method, path, body))
        if method == "PATCH":
            st.update(body)
        if method == "POST":
            return {**st, "message": "Reinstalling the iPhone app now"}
        return dict(st)
    p = AutoreloadPanel(api=api)
    p.show()
    return p, calls


def test_it_shows_the_state_at_the_defaults(panel):
    p, calls = panel
    assert calls[0] == ("GET", "/autoreload", None)
    assert p.enabled.isChecked() and p.days.value() == 6 and p.interval.value() == 60
    assert "the Mac (mac)" in p.state.text() and "Next due" in p.state.text()


def test_switching_it_off_and_on_is_a_click(panel):
    p, calls = panel
    QTest.mouseClick(p.enabled, Qt.MouseButton.LeftButton)
    assert calls[-1] == ("PATCH", "/autoreload", {"enabled": False})
    assert not p.enabled.isChecked()
    QTest.mouseClick(p.enabled, Qt.MouseButton.LeftButton)
    assert calls[-1] == ("PATCH", "/autoreload", {"enabled": True})


def test_changing_the_days_sends_them_when_editing_ends(panel):
    p, calls = panel
    p.days.setFocus()
    p.days.selectAll()
    QTest.keyClicks(p.days, "4")
    QTest.keyClick(p.days, Qt.Key.Key_Return)
    assert ("PATCH", "/autoreload", {"days": 4}) in calls


def test_reinstall_now_is_a_click_and_says_what_happens(panel):
    p, calls = panel
    QTest.mouseClick(p.now_btn, Qt.MouseButton.LeftButton)
    assert calls[-1] == ("POST", "/autoreload/now", {})
    assert "Reinstalling" in p.state.text()


def test_on_a_machine_with_no_mac_to_ask_it_says_so_and_greys_out(qapp):
    p = AutoreloadPanel(api=lambda m, path, body=None: {"available": False, "note": "Only a Mac can …"})
    p.show()
    assert not p.enabled.isEnabled() and not p.now_btn.isEnabled()
    assert p.state.text().startswith("Only a Mac")


def test_a_refused_reinstall_says_why_and_keeps_the_controls(qapp):
    def api(method, path, body=None):
        return {"error": "admins only"} if method == "POST" else dict(STATE)
    p = AutoreloadPanel(api=api)
    p.show()
    QTest.mouseClick(p.now_btn, Qt.MouseButton.LeftButton)
    assert p.state.text() == "admins only" and p.enabled.isEnabled()
