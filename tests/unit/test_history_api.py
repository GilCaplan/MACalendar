"""History (TASKS 63): a read view over the command memory and the offline
log — each command, the device by its own name, spoken or typed, and what the
hub changed when it re-read a phone's command."""
from __future__ import annotations

import pytest

from assistant import model_protocol
from assistant.api import server
from assistant.intent.memory import get_memory
from assistant.offline import log as offline_log


@pytest.fixture
def client(registry_with_real_actions):
    # The real rule parser: these commands are ones the rules answer alone,
    # so no model is needed (see test_command_source.py's fixture).
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _latest(client, **params):
    got = client.get("/history", query_string=params)
    assert got.status_code == 200
    return got.get_json()["entries"]


@pytest.mark.parametrize("body, kind", [
    ({"transcript": "book gym tomorrow at 7am", "source": "mac", "input": "voice"}, "voice"),
    ({"transcript": "book gym tomorrow at 7am", "source": "mac", "input": "text"}, "text"),
    ({"transcript": "book gym tomorrow at 7am", "source": "ios", "heard_on": "phone"}, "voice"),
    ({"transcript": "book gym tomorrow at 7am", "source": "ios"}, "prompt"),     # not said: unknown
    ({"transcript": "book gym tomorrow at 7am", "source": "mac", "input": "shout"}, "prompt"),
])
def test_how_a_command_arrived_is_recorded_and_shown(client, body, kind):
    assert client.post("/voice/text", json=body).status_code == 200
    top = _latest(client)[0]
    assert top["type"] == kind
    assert top["said"] == "book gym tomorrow at 7am"
    assert top["changes"], "the event it booked is listed"


def test_a_verified_device_is_shown_by_its_enrolled_name(client):
    dev = model_protocol.enroll("ios", "Kitchen phone")
    client.post("/voice/text", json={"transcript": "book gym tomorrow at 7am", "source": "ios",
                                     "device_id": dev["device_id"], "device_token": dev["token"]})
    assert _latest(client)[0]["device"] == "Kitchen phone"


def test_a_spoofed_device_id_is_never_given_its_name(client):
    dev = model_protocol.enroll("ios", "Kitchen phone")
    client.post("/voice/text", json={"transcript": "book gym tomorrow at 7am", "source": "ios",
                                     "device_id": dev["device_id"], "device_token": "forged"})
    assert _latest(client)[0]["device"] == "Unverified device"


def test_test_traffic_never_appears(client):
    client.post("/voice/text", json={"transcript": "book gym tomorrow at 7am", "source": "test"})
    assert all(e["said"] != "book gym tomorrow at 7am" or e["type"] for e in _latest(client))
    assert not [r for r in get_memory().history(0) if r["source"] == "test"]


def test_the_hubs_fix_of_a_phone_reading_is_shown_with_both_readings(client, monkeypatch):
    mid = get_memory().record(transcript="lunch with Dana friday", source="ios",
                              result="Added lunch with Dana", device="")
    get_memory().set_input(mid, "voice")
    monkeypatch.setattr(offline_log, "rows", lambda: [
        {"memory_id": mid, "verdict": "changed", "phone_text": "lunch with Dana friday",
         "mac_text": "lunch with Dana friday", "differences": {"fields": {"time": ["12:00", "13:00"]}}},
        {"memory_id": mid + 999, "verdict": "same"},
    ])
    from assistant.pairing import addresses
    monkeypatch.setattr(addresses, "server_name", lambda: "Study PC")
    entry = next(e for e in _latest(client) if e["id"] == mid)
    assert entry["fixed"]["by"] == "Study PC"
    assert entry["fixed"]["differences"] == {"fields": {"time": ["12:00", "13:00"]}}


def test_filter_by_type_and_refuse_unknown_values(client):
    client.post("/voice/text", json={"transcript": "book gym tomorrow at 7am", "source": "mac",
                                     "input": "text"})
    assert all(e["type"] == "text" for e in _latest(client, type="text"))
    bad = client.get("/history", query_string={"type": "<script>"})
    assert bad.status_code == 400 and "<script>" not in bad.get_data(as_text=True)


@pytest.mark.parametrize("params", [{"days": "-5"}, {"days": "99999"}, {"limit": "0"},
                                    {"limit": "100000"}, {"limit": "x"}])
def test_hostile_sizes_are_clamped_not_refused(client, params):
    assert client.get("/history", query_string=params).status_code == 200
