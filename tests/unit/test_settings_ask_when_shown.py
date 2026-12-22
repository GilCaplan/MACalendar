"""Settings opens without waiting on the network (Gil, 2026-12-22: "why is
opening settings so heavy sometimes? … doesn't need to be all at once").

Building every page took 0.18 s; the rest was the panels that ask the server,
each asking while it was BUILT and on the window's own thread — the iPhone
panel 6 s whenever the Mac was asleep. The rule (servers_panel.Asker): a panel
asks nothing until it is shown, and what it asks runs off the window's thread.
A fake API: never the live one.
"""
from __future__ import annotations

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui.gpu_panel import GpuPanel  # noqa: E402
from assistant.host.auto_update_panel import AutoUpdatePanel  # noqa: E402
from assistant.host.autoreload_panel import AutoreloadPanel  # noqa: E402
from assistant.host.servers_panel import ServersPanel  # noqa: E402

PANELS = (ServersPanel, AutoreloadPanel, AutoUpdatePanel, GpuPanel)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _slow(asked: list, gate: threading.Event | None = None, wait: float = 0.0):
    """An API over the network that takes its time, as a sleeping Mac does."""
    def api(method, path, body=None):
        asked.append((method, path, threading.current_thread() is threading.main_thread()))
        if gate is not None:
            gate.wait(5)
        time.sleep(wait)
        return {"available": True, "machine": "mac", "days": 6, "interval_minutes": 60,
                "devices": [], "timer": {}, "mode": "auto", "modes": [], "cards": [],
                "models": [], "hosts": [], "this": {"name": "pc", "os": "linux"}, "lines": []}
    api.over_network = True
    return api


def _until(qapp, done, timeout=5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if done():
            return True
        time.sleep(0.01)
    return False


@pytest.mark.parametrize("cls", PANELS, ids=lambda c: c.__name__)
def test_a_panel_asks_the_server_nothing_until_it_is_shown(qapp, cls):
    asked: list = []
    p = cls(api=_slow(asked))
    qapp.processEvents()
    assert asked == []
    p.show()
    assert _until(qapp, lambda: asked)
    p.close()


@pytest.mark.parametrize("cls", PANELS, ids=lambda c: c.__name__)
def test_showing_a_panel_never_waits_for_the_answer(qapp, cls):
    asked: list = []
    gate = threading.Event()                     # the server answers only when let
    p = cls(api=_slow(asked, gate))
    t0 = time.monotonic()
    p.show()
    qapp.processEvents()
    assert time.monotonic() - t0 < 1.0
    assert _until(qapp, lambda: asked)
    assert all(not on_window_thread for _m, _p, on_window_thread in asked)
    gate.set()
    p.close()


def test_the_answer_is_drawn_when_it_comes(qapp):
    asked: list = []
    gate = threading.Event()
    p = AutoreloadPanel(api=_slow(asked, gate))
    p.show()
    qapp.processEvents()
    assert p.state.text() == "Checking…" and not p.enabled.isEnabled()
    gate.set()
    assert _until(qapp, lambda: p.enabled.isEnabled())
    assert "Runs on the Mac (mac)" in p.state.text()
    p.close()


def test_a_refresh_still_being_asked_is_not_asked_twice(qapp):
    asked: list = []
    gate = threading.Event()
    p = AutoUpdatePanel(api=_slow(asked, gate))
    p.show()
    assert _until(qapp, lambda: asked)
    for _ in range(5):
        p.refresh()
    time.sleep(0.1)
    assert len(asked) == 1
    gate.set()
    assert _until(qapp, lambda: p.timer.isEnabled())
    p.refresh()
    assert _until(qapp, lambda: len(asked) == 2)
    p.close()


def test_settings_opens_at_once_while_the_server_is_slow(qapp, monkeypatch):
    """The whole dialog, every page built, each server question taking 2 s:
    it is up long before any of them could have answered."""
    from assistant.calendar_ui import gpu_panel, settings_dialog
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    from assistant.host import auto_update_panel, autoreload_panel, servers_panel
    asked: list = []
    for mod in (servers_panel, autoreload_panel, auto_update_panel, gpu_panel):
        monkeypatch.setattr(mod, "http_api", lambda port=8080: _slow(asked, wait=2.0))
    w = CalendarWindow(config=load_config().model_copy(deep=True))

    class _Tts:
        mute, voice, rate = False, "Samantha", 200

    class _Pipeline:
        _tts = _Tts()
    w._pipeline = _Pipeline()
    up = {}

    def _go(dlg):
        up["at"] = time.monotonic()
        dlg.reject()
    monkeypatch.setattr(settings_dialog, "ON_OPEN", _go)
    t0 = time.monotonic()
    settings_dialog.open_settings(w)
    assert up and up["at"] - t0 < 1.5, "Settings waited on the server"
    w.close()
