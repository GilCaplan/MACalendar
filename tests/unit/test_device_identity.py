"""Devices are shown by their own name, not by `source` (TASKS item 62).

A Linux PC hub showed every command it read as done by "Mac": display code
turned the routing category `source` into a name, and "not ios" became Mac.
"""
from __future__ import annotations

import os

import pytest

from assistant import config_store, device_identity, model_protocol


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """A config.yaml of our own, so a name set here never reaches a real one."""
    path = tmp_path / "config.yaml"
    path.write_text("theme: dark\n")
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(path))
    monkeypatch.setattr(device_identity, "automatic_name", lambda system=None: "studybox")
    monkeypatch.setattr(device_identity, "platform_label", lambda system=None: "Linux")
    device_identity._cache.clear()
    yield path
    device_identity._cache.clear()


def _set(path, name="", platform=""):
    config_store.set_values({"device": {"name": name, "platform": platform}}, path=str(path))
    os.utime(path, ns=(os.stat(path).st_atime_ns, os.stat(path).st_mtime_ns + 1_000_000))


def test_a_fresh_install_names_itself_from_the_host_and_platform(cfg):
    me = device_identity.this_device()
    assert me == {"name": "studybox", "platform": "Linux", "automatic": True}


def test_a_name_set_by_hand_wins_and_is_read_back_from_the_file(cfg):
    _set(cfg, "Study PC")
    device_identity._cache.clear()                  # a restart: nothing in memory
    assert device_identity.this_device() == {"name": "Study PC", "platform": "Linux",
                                             "automatic": False}


def test_reset_to_automatic_restores_the_default(cfg):
    _set(cfg, "Study PC", "Windows")
    _set(cfg, "", "")
    assert device_identity.this_device()["automatic"] is True
    assert device_identity.this_device()["name"] == "studybox"


def test_the_desktop_category_is_this_machine_not_mac(cfg):
    _set(cfg, "Study PC")
    assert device_identity.label("mac") == "Study PC"
    assert device_identity.label("") == "Study PC"
    assert device_identity.label("ios") == "iPhone"
    assert device_identity.label("ios", "Kitchen phone") == "Kitchen phone"
    assert device_identity.icon("mac") == "linux"
    assert device_identity.icon("ios") == "iphone"
    from assistant.calendar_ui.thinking_panel import _source_label
    assert _source_label("mac") == "Study PC"
    assert _source_label("Mac") == "Study PC"       # what the GUI's own runs used to say


@pytest.mark.parametrize("raw, want", [
    ("  Study\tPC  ", "Study PC"),
    ("Study‮PC", "StudyPC"),                   # a bidi override reorders what follows
    ("a\x00b\r\nX-ATTENDEE:evil", "ab X-ATTENDEE:evil"),    # never a new line
    ("x" * 200, "x" * device_identity.MAX_NAME),
    ("​​", ""),
    (None, ""), (42, ""),
])
def test_a_name_is_cleaned_before_it_is_stored_or_shown(raw, want):
    assert device_identity.clean_name(raw) == want


def test_an_enrolled_device_without_a_name_still_renders():
    assert device_identity.label("ios", "") == "iPhone"
    assert device_identity.icon(platform="Toaster") == "monitor"


def test_server_name_is_the_configured_name(cfg):
    from assistant.pairing import addresses
    _set(cfg, "Study PC")
    assert addresses.server_name() == "Study PC"


@pytest.fixture
def client(cfg):
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_rename_an_enrolled_device(client):
    did = model_protocol.enroll("ios", "iPhone")["device_id"]
    r = client.post(f"/devices/{did}/rename", json={"label": "  Kitchen‮ phone "})
    assert r.status_code == 200 and r.get_json()["label"] == "Kitchen phone"
    assert model_protocol.devices()[did]["label"] == "Kitchen phone"
    assert model_protocol.verify("ios", did, model_protocol.token_for("ios", did))


@pytest.mark.parametrize("body, code", [
    ({"label": ""}, 400), ({"label": "​"}, 400), ({"label": 5}, 400),
    ({}, 400), (["x"], 400),
])
def test_a_bad_rename_is_refused_and_changes_nothing(client, body, code):
    did = model_protocol.enroll("ios", "Phone A")["device_id"]
    r = client.post(f"/devices/{did}/rename", json=body)
    assert r.status_code == code
    assert model_protocol.devices()[did]["label"] == "Phone A"


def test_renaming_an_unknown_device_is_404_and_does_not_echo_it(client):
    r = client.post("/devices/<script>x/rename", json={"label": "x"})
    assert r.status_code == 404 and "<script>" not in r.get_data(as_text=True)


def test_get_devices_says_which_machine_answered(client, cfg):
    _set(cfg, "Study PC")
    got = client.get("/devices").get_json()
    assert got["this"]["name"] == "Study PC" and got["this"]["platform"] == "Linux"


def test_enrolment_cleans_the_label():
    got = model_protocol.enroll("ios", "Phone\x00‮ B")
    assert got["label"] == "Phone B"
