"""Sync happens after a change, not on a timer (Gil, 2026-12-01). A replica's
pull and the phone's /changes may ask the server to WAIT: it answers the
moment something changes, or after the wait with nothing. Invented rows."""
from __future__ import annotations

import threading
import time

import pytest

from assistant.db import CalendarDB
from assistant.sync import hub as _hub
from assistant.sync.replica import Replica


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "hub.db"))
    import assistant.db as _db
    monkeypatch.setattr(_db, "_db_instance", None)
    monkeypatch.setattr(_hub, "WAIT_STEP", 0.05)
    from assistant.api.server import create_app
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _transport(client, asked=None):
    def call(method, path, body):
        if asked is not None:
            asked.append(path)
        r = client.open(path, method=method, json=body)
        assert r.status_code == 200, r.get_json()
        return r.get_json()
    return call


def _event(title):
    from assistant.db import get_db
    get_db().create_event_from_dict({"title": title, "date": "2027-01-04", "start_time": "09:00",
                                     "end_time": "10:00", "attendees": "", "location": "",
                                     "description": "", "recurrence": "", "recurrence_end": ""})


def _synced_mac(hub, tmp_path, asked=None):
    db = CalendarDB(str(tmp_path / "mac.db"))
    rep = Replica(db.path, "mac", _transport(hub, asked))
    rep.pull()                                   # first sync: a snapshot, never waits
    return db, rep


def test_a_waiting_pull_returns_as_soon_as_the_hub_changes(hub, tmp_path):
    db, rep = _synced_mac(hub, tmp_path)
    threading.Timer(0.3, _event, args=("Arrives while waiting",)).start()
    t0 = time.monotonic()
    got = rep.pull(wait=5)
    took = time.monotonic() - t0
    assert got == 1 and 0.2 < took < 3
    assert [e["title"] for e in db.get_events_for_day(__import__("datetime").date(2027, 1, 4))] == \
        ["Arrives while waiting"]


def test_a_waiting_pull_with_nothing_new_waits_then_answers_empty(hub, tmp_path):
    _db, rep = _synced_mac(hub, tmp_path)
    t0 = time.monotonic()
    assert rep.pull(wait=0.6) == 0
    assert time.monotonic() - t0 >= 0.5


def test_the_replicas_own_change_does_not_wake_its_pull(hub, tmp_path):
    db, rep = _synced_mac(hub, tmp_path)
    db.create_todo("Made on the Mac")
    rep.push()                                   # lands on the hub with origin = mac
    t0 = time.monotonic()
    assert rep.pull(wait=0.6) == 0
    assert time.monotonic() - t0 >= 0.5          # its own write is not news to it


def test_only_the_first_page_waits_and_the_wait_is_capped(hub, tmp_path):
    asked = []
    _db, rep = _synced_mac(hub, tmp_path, asked)
    _event("Already there")
    rep.pull(wait=99)
    assert asked[-1].endswith("&wait=99")        # the hub caps it at MAX_WAIT itself
    assert _hub.MAX_WAIT <= 55


def test_the_transport_allows_for_the_wait(monkeypatch):
    from assistant.sync import replica
    seen = {}

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {}

    import requests
    monkeypatch.setattr(requests, "request", lambda *a, **k: seen.update(k) or R())
    call = replica.http_transport("http://hub.invalid:8080", timeout=10)
    call("GET", "/sync/pull?replica=mac&since=3&wait=50", None)
    assert seen["timeout"] == 60
    call("POST", "/sync/push", {})
    assert seen["timeout"] == 10


def test_changes_waits_for_the_token_to_move(hub):
    token = hub.get("/changes").get_json()["token"]
    t0 = time.monotonic()
    same = hub.get(f"/changes?token={token}&wait=0.6").get_json()["token"]
    assert same == token and time.monotonic() - t0 >= 0.5
    threading.Timer(0.3, _event, args=("Moves the token",)).start()
    t0 = time.monotonic()
    moved = hub.get(f"/changes?token={token}&wait=5").get_json()["token"]
    assert moved != token and time.monotonic() - t0 < 3


def test_changes_without_a_token_answers_at_once_as_before(hub):
    t0 = time.monotonic()
    assert hub.get("/changes?wait=5").get_json()["token"]
    assert time.monotonic() - t0 < 1


def test_a_bad_wait_or_since_is_refused_or_ignored_never_a_crash(hub):
    assert hub.get("/sync/pull?replica=mac&since=abc").status_code == 400
    assert hub.get("/sync/pull?replica=mac&since=0&wait=soon").status_code == 200
    assert hub.get("/changes?token=x&wait=never").status_code == 200


def test_the_phone_keeps_one_waiting_request_instead_of_asking_every_two_seconds():
    from tests.unit._ios_sources import ios_source
    content, client = ios_source("ContentView.swift"), ios_source("APIClient.swift")
    assert "sinceTokenCheck" not in content                # the 2 s question is gone
    assert "await api.changeToken(after: heard)" in content
    # the start and every return leave the token they read with: the watcher does not read it all again
    assert "heard = await api.bootstrap(" in content and "if let token { heard = token }" in content
    assert '"/changes?token=\\(quoted)&wait=\\(wait)"' in client
    assert "timeout: TimeInterval(wait + 15)" in client
