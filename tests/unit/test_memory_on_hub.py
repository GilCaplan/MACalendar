"""The Mac's command history lives on the hub (Gil, 2026-12-01: one copy).
`RemoteMemory` drives the hub's own /memory and /pending routes (a real app
here, behind a fake `requests`); the screens say so when the hub is away.
Invented commands only."""
from __future__ import annotations

import pytest
import requests

from assistant.intent import remote_memory
from assistant.intent.remote_memory import MemoryAway, RemoteMemory

HUB = "http://hub.invalid:8080"


class _Resp:
    def __init__(self, r):
        self.status_code = r.status_code
        self._r = r

    def json(self):
        return self._r.get_json()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(str(self.status_code))


@pytest.fixture
def hub(monkeypatch):
    from assistant.api.server import create_app
    client = create_app().test_client()
    monkeypatch.setattr(requests, "request", lambda method, url, json=None, headers=None, timeout=None:
                        _Resp(client.open(url[len(HUB):], method=method, json=json)))
    return client


def _command(text="add milk to the list"):
    from assistant.intent.memory import get_memory
    return get_memory().record(transcript=text, source="mac",
                               actions=[("create_todo", {"title": "milk"})], success=True)


def test_the_mac_reads_and_judges_the_hubs_commands(hub):
    ex = _command()
    mem = RemoteMemory(HUB)
    assert ex in [e["id"] for e in mem.unreviewed(30)]
    assert mem.stats()["total"] >= 1
    assert ex in [e["id"] for e in mem.recent(50)]
    assert mem.set_feedback(ex, "approved") is True
    from assistant.intent.memory import get_memory
    assert get_memory().get(ex)["feedback"] == "approved"          # judged on the hub
    assert ex not in [e["id"] for e in mem.unreviewed(30)]


def test_skip_and_pending_go_through_the_hub(hub):
    _command("call the plumber")
    mem = RemoteMemory(HUB)
    assert mem.skip_unreviewed() >= 1
    assert mem.unreviewed(30) == []
    assert isinstance(mem.pending(), list)
    with pytest.raises(ValueError):
        mem.resolve_pending(1, "done")                 # only dismissing from this screen


def test_away_from_the_hub_says_so(monkeypatch):
    def down(*a, **k):
        raise requests.exceptions.ConnectionError("refused")
    monkeypatch.setattr(requests, "request", down)
    with pytest.raises(MemoryAway, match="main computer"):
        RemoteMemory(HUB).unreviewed()


def test_a_replica_reads_the_hubs_memory_and_a_hub_its_own(monkeypatch):
    from assistant import client_route
    monkeypatch.setattr(client_route, "hub_for_commands", lambda cfg: HUB)
    assert isinstance(remote_memory.memory_for_this_machine(), RemoteMemory)
    monkeypatch.setattr(client_route, "hub_for_commands", lambda cfg: None)
    assert not getattr(remote_memory.memory_for_this_machine(), "remote", False)


def test_history_on_a_replica_comes_from_the_hub(monkeypatch):
    import io
    import json
    import urllib.request

    from assistant.calendar_ui import history_view
    monkeypatch.setattr(remote_memory, "hub_and_key", lambda: (HUB, "hubkey"))
    asked = []

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: asked.append(
        (req.full_url, req.get_header("X-api-key"))) or R(json.dumps({"entries": [{"id": 1}]}).encode()))
    assert history_view.fetch_history(8080, {"X-Session": "local"}) == [{"id": 1}]
    assert asked == [(f"{HUB}/history?days=30&limit=500", "hubkey")]


def test_the_jude_window_on_a_replica_talks_to_the_hub(monkeypatch):
    from assistant import client_route
    from assistant.jude.ui import client
    sync = type("S", (), {"hub": HUB, "api_key": "hubkey"})()
    api = type("A", (), {"port": 8080, "key": "localkey"})()
    cfg = type("C", (), {"api": api, "sync": sync})()
    monkeypatch.setattr(client_route, "hub_for_commands", lambda c: HUB)
    assert client.api_base(cfg) == HUB
    assert client.api_headers(cfg)["X-API-Key"] == "hubkey"
    monkeypatch.setattr(client_route, "hub_for_commands", lambda c: None)
    assert client.api_base(cfg) == "http://127.0.0.1:8080"
    assert client.api_headers(cfg)["X-API-Key"] == "localkey"
