"""A typed photo search is a "Photo search" entry in History (Gil, 2026-12-02).

Invented searches only. The scratch calendar from conftest, the Flask test
client, the photo store under tmp_path.
"""
from __future__ import annotations

import itertools
import time

import pytest

from assistant import model_protocol
from assistant.api import server
from assistant.features.account import activity, history

_n = itertools.count()


def _request(stem: str) -> str:
    return f"{stem} {next(_n)}-{int(time.time() * 1000) % 100000}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    monkeypatch.setenv("MACALENDAR_LLM_DISABLED", "1")
    monkeypatch.setattr(activity, "this_machine", lambda: "Study PC")
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _mine(client, text, **params):
    got = client.get("/history", query_string=params)
    assert got.status_code == 200
    return [e for e in got.get_json()["entries"] if e["said"] == text]


def test_a_typed_search_is_listed_with_its_text_count_and_device(client):
    phone = model_protocol.enroll("ios", "Hall phone")
    text = _request("sunset at the harbour 2025")
    r = client.post("/photos/search", json={"request": text},
                    headers={"X-Device-Id": phone["device_id"], "X-Device-Token": phone["token"]})
    assert r.status_code == 200
    [entry] = _mine(client, text)
    assert entry["type"] == "photo_search" and entry["did"] == "Photo search: 0 photos found"
    assert entry["device"] == "Hall phone" and entry["id"] < 0 and entry["changes"] == []
    assert _mine(client, text, type="photo_search") == [entry]
    assert _mine(client, text, type="manual") == []


def test_the_whole_request_is_kept_as_plain_text(client):
    text = _request("x" * 280 + " <b>tag</b>")
    client.post("/photos/search", json={"request": text})
    [entry] = _mine(client, text)
    assert entry["said"] == text and entry["device"] == "Study PC"


def test_a_rerun_of_an_edited_filter_is_not_logged_again(client):
    before = len(client.get("/history").get_json()["entries"])
    client.post("/photos/search", json={"filter": {"text": "harbour"}})
    assert len(client.get("/history").get_json()["entries"]) == before


def test_parts_round_trip_and_bad_rows():
    assert activity.photo_search_parts("3 boats at dusk") == (3, "boats at dusk")
    assert activity.photo_search_parts("") == (0, "")
    assert "photo_search" in history.TYPES
