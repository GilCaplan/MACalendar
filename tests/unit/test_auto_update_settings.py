"""Settings ▸ Server ▸ Automatic updates on the PC (Gil, 2026-12-19: "show
auto_update status in the PC settings"): the routes answer from the state the
timer writes, change only pause switches and the timer, and the panel shows
each device and drives the controls with real clicks. Never the live API."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.host import auto_update as au  # noqa: E402
from assistant.host.auto_update_panel import AutoUpdatePanel  # noqa: E402

HEAD = "e86ab0f1" + "0" * 32


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    """No git, no systemctl: the head and the timer are given."""
    monkeypatch.setattr(au, "_this_checkout", lambda: "")
    monkeypatch.setattr(au, "main_head", lambda **_: HEAD)
    monkeypatch.setattr(au, "timer_state", lambda run=None: {"on": True, "next": "Sat 22:23"})
    monkeypatch.setattr(au.sys, "platform", "linux")
    au.state_path().unlink(missing_ok=True)
    yield
    au.state_path().unlink(missing_ok=True)


@pytest.fixture
def client(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


def test_the_status_route_shows_every_device(client):
    st = au.load()
    st["pc"].update(installed=HEAD, result="updated to e86ab0f1", at="2026-12-19 22:08")
    st["iphone"].update(result="needs you")
    au.save(st)
    got = client.get("/auto_update").get_json()
    assert got["available"] and got["main"] == HEAD and got["timer"]["on"]
    rows = {r["device"]: r for r in got["devices"]}
    assert rows["pc"]["current"] and rows["pc"]["result"].startswith("updated")
    assert rows["iphone"]["result"] == "needs you" and not rows["iphone"]["current"]


def test_pausing_a_device_through_the_route(client):
    got = client.patch("/auto_update", json={"device": "mac", "paused": True}).get_json()
    assert {r["device"]: r["paused"] for r in got["devices"]} == {"pc": False, "mac": True, "iphone": False}
    assert au.load()["mac"]["paused"]
    assert client.patch("/auto_update", json={"device": "tv", "paused": True}).status_code == 400
    assert client.patch("/auto_update", json={"device": "mac", "paused": "yes"}).status_code == 400


def test_the_timer_switch_installs_and_removes_it(client, monkeypatch):
    calls = []
    monkeypatch.setattr(au, "install", lambda: calls.append("install"))
    monkeypatch.setattr(au, "uninstall", lambda: calls.append("uninstall"))
    client.patch("/auto_update", json={"timer": False})
    client.patch("/auto_update", json={"timer": True})
    assert calls == ["uninstall", "install"]


def test_check_now_starts_a_round_in_the_background(client, monkeypatch):
    monkeypatch.setattr(au, "run_now", lambda run=None: "Checking now")
    got = client.post("/auto_update/run").get_json()
    assert got["message"] == "Checking now"


def test_on_a_mac_it_says_the_pc_controls_it(client, monkeypatch):
    monkeypatch.setattr(au.sys, "platform", "darwin")
    got = client.get("/auto_update").get_json()
    assert not got["available"] and "PC" in got["note"]
    assert client.patch("/auto_update", json={"device": "mac", "paused": True}).status_code == 409


def test_a_pause_made_during_a_round_survives_its_save():
    """The round saves after each device; Settings may pause one meanwhile."""
    state = au.load()
    au.set_paused("iphone", True)              # Settings, mid-round
    assert au._keep_pauses(state)["iphone"]["paused"] is True


# -- the panel --------------------------------------------------------------------

@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


SNAP = {"available": True, "main": HEAD, "timer": {"on": True, "next": "Sat 22:23"},
        "devices": [{"device": "pc", "label": "PC", "installed": HEAD, "result": "updated to e86ab0f1",
                     "at": "22:08", "paused": False, "tries": 0, "current": True},
                    {"device": "mac", "label": "Mac", "installed": "ea7e7478" + "0" * 32,
                     "result": "waiting: checks red", "at": "22:10", "paused": False, "tries": 0,
                     "current": False},
                    {"device": "iphone", "label": "iPhone", "installed": "", "result": "",
                     "at": "", "paused": True, "tries": 0, "current": False}]}


@pytest.fixture
def panel(qapp):
    calls = []
    snap = {**SNAP, "devices": [dict(d) for d in SNAP["devices"]]}

    def api(method, path, body=None):
        calls.append((method, path, body))
        if method == "PATCH" and "paused" in body:
            for d in snap["devices"]:
                if d["device"] == body["device"]:
                    d["paused"] = body["paused"]
        if method == "PATCH" and "timer" in body:
            snap["timer"] = {"on": body["timer"], "next": ""}
        if method == "POST":
            return {**snap, "message": "Checking now: each device that is behind and green is updated."}
        return snap
    p = AutoUpdatePanel(api=api)
    p.show()
    return p, calls


def test_the_panel_shows_each_devices_version_and_why(panel):
    p, calls = panel
    assert calls[0] == ("GET", "/auto_update", None)
    assert p.rows["pc"]["version"].text() == "e86ab0f1 (newest)"
    assert p.rows["mac"]["version"].text() == "ea7e7478"
    assert "checks red" in p.rows["mac"]["status"].text()
    assert p.rows["iphone"]["version"].text() == "not known yet"
    assert p.rows["iphone"]["paused"].isChecked() and p.timer.isChecked()
    assert "Next round: Sat 22:23" in p.state.text()


def test_pausing_the_mac_is_a_click(panel):
    p, calls = panel
    QTest.mouseClick(p.rows["mac"]["paused"], Qt.MouseButton.LeftButton)
    assert calls[-1] == ("PATCH", "/auto_update", {"device": "mac", "paused": True})
    assert p.rows["mac"]["paused"].isChecked()


def test_switching_the_timer_off_is_a_click(panel):
    p, calls = panel
    QTest.mouseClick(p.timer, Qt.MouseButton.LeftButton)
    assert calls[-1] == ("PATCH", "/auto_update", {"timer": False})
    assert "off" in p.state.text()


def test_check_now_is_a_click(panel):
    p, calls = panel
    QTest.mouseClick(p.now_btn, Qt.MouseButton.LeftButton)
    assert calls[-1] == ("POST", "/auto_update/run", {})
    assert p.state.text().startswith("Checking now")


def test_a_server_that_does_not_answer_is_said_plainly(qapp):
    p = AutoUpdatePanel(api=lambda m, path, body=None: {"error": "the server isn't answering (URLError)"})
    p.show()
    assert "isn't answering" in p.state.text()
