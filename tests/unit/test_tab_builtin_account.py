"""The Account tab as a shipped description (T9 end state), first slice:
the signed-in person's History and the enrolled devices, as cards over what
GET /history and GET /devices already read. Read only. Invented commands and
devices in the scratch stores conftest points at; the Flask test client.

Signing in, passwords, people and sharing stay in the hand-built screen on
purpose: a description is data a person can edit, and those controls guard
who may read whose calendar. The PARITY list says so line by line."""
from __future__ import annotations

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _cards(source):
    s = catalog.builtin("account")
    assert s is not None, "account.json ships and validates"
    return next((b for b in s.blocks if b.type == "cards" and b.source == source), None)


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "History: what was done, when, how, from which device, who fixed it": lambda: {
        "when", "how", "device", "did", "fixed"} <= set(_cards("history").show),
    "the enrolled devices and when each last spoke": lambda: {"last_seen", "state"} <= set(_cards("devices").show),
    "History filtered by type, grouped by day, an entry expanded": None,
    "rename or revoke a device": lambda: _cards("devices").edit and "device.revoke" in _cards("devices").actions,
    "your name, photo and password (native on purpose)": None,
    "the admin's people: add, reset, disable, remove, sign out everywhere (native on purpose)": None,
    "sharing between people and vocabulary sharing (native on purpose)": None,
    "sign-in policy, auto sign-out, shortest password (native on purpose)": None,
    "sign out of this machine (native on purpose)": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 6


def test_the_view_reads_history_and_devices(api, tabs):
    from assistant import model_protocol
    from assistant.intent.memory import get_memory
    model_protocol.enroll("ios", "Test phone")
    get_memory().record(transcript="lunch with Ada friday", source="mac", result="Added lunch", success=True)
    get_memory().record(transcript="not for the history", source="test", result="x", success=True)
    data = tabs.view("account")["data"]
    # the memory store is the suite's shared scratch one: look for these entries, not only these
    hist = {h["title"]: h for h in data["history"]["items"]}
    assert "not for the history" not in hist                                          # test traffic left out
    assert hist["lunch with Ada friday"]["did"] == "Added lunch" and hist["lunch with Ada friday"]["when"]
    devs = {d["title"]: d for d in data["devices"]["items"]}
    assert (devs["Test phone"]["kind"], devs["Test phone"]["last_seen"], devs["Test phone"]["state"]) == (
        "ios", "never", "Active")


def test_a_device_is_renamed_and_revoked_from_its_card(api, tabs):
    from assistant import model_protocol
    from assistant.playground.client import request_for
    model_protocol.enroll("ios", "Spare phone")
    dev = next(d for d in tabs.view("account")["data"]["devices"]["items"] if d["title"] == "Spare phone")
    assert dev["settings"] == {"title": "Spare phone"}
    tabs.act("account", "device.rename", {"title": "  Old   tablet "}, dev["id"])
    tabs.act("account", "device.revoke", None, dev["id"])
    got = next(d for d in tabs.view("account")["data"]["devices"]["items"] if d["id"] == dev["id"])
    assert (got["title"], got["state"]) == ("Old tablet", "Revoked")
    with pytest.raises(ValueError):
        request_for("account", "device.rename", {"title": "   "}, dev["id"])
    assert request_for("account", "device.revoke", None, "a/b")[1] == "/devices/a%2Fb/revoke"
