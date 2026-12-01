"""One brain (Gil, 2026-12-01): a command made at the Mac goes to the hub's
engine whenever the hub can be reached, and to the Mac's own only when it
cannot be connected to at all; never twice. Invented commands only."""
from __future__ import annotations

import socket
import threading

import pytest

from assistant import client_route, pipeline


def _cfg(hub="http://hub.invalid:8080", key="hubkey"):
    sync = type("S", (), {"hub": hub, "api_key": key})()
    api = type("A", (), {"port": 1, "key": None})()
    return type("C", (), {"api": api, "sync": sync})()


def _pipe(monkeypatch, cfg):
    from assistant import magic_words
    monkeypatch.setattr(magic_words, "wait_begin", lambda: "w")
    monkeypatch.setattr(magic_words, "wait_end", lambda wid: None)
    monkeypatch.setattr(magic_words, "made_rows", lambda rows: None)
    monkeypatch.setattr(magic_words, "heard_late", lambda t: None)
    monkeypatch.setattr(pipeline, "_identity", lambda port: ("mac-local", "tok"))
    monkeypatch.setattr(client_route, "hub_identity", lambda hub, key="": ("mac-on-hub", "htok"))
    p = pipeline.Pipeline.__new__(pipeline.Pipeline)
    p.config = cfg
    p.spoken = []
    p._tts = type("T", (), {"speak": lambda self, m: p.spoken.append(m),
                            "speak_sync": lambda self, m: p.spoken.append(m)})()
    p._set_status = lambda *a, **k: None
    p._trace_result = lambda **k: None
    p.current_view = "calendar"
    p._trace_run = "run-1"
    p._egg_played = True
    p.registry = type("R", (), {"get": lambda self, n: None})()
    return p


class _Trace:
    def step(self, *a, **k):
        pass


def _local_must_not_run(monkeypatch):
    import urllib.request

    def local(*a, **k):
        raise AssertionError("the Mac's own engine was asked")
    monkeypatch.setattr(urllib.request, "urlopen", local)


def test_no_hub_means_this_machines_own_engine():
    assert client_route.hub_for_commands(_cfg(hub="")) is None
    assert client_route.hub_for_commands(type("C", (), {})()) is None


def test_the_hub_reads_the_command_when_it_answers(monkeypatch):
    sent, mirrored = [], []
    monkeypatch.setattr(client_route, "post", lambda hub, path, body, **k: sent.append((hub, path, body, k))
                        or {"message": "Added milk", "actions": [], "trace": [{"stage": "done"}]})
    monkeypatch.setattr(client_route, "mirror_trace", lambda hub, ans, run: mirrored.append((hub, run)))
    _local_must_not_run(monkeypatch)
    p = _pipe(monkeypatch, _cfg())
    p._process_transcript("add milk", _Trace(), 0.0)
    hub, path, body, kw = sent[0]
    assert (hub, path) == ("http://hub.invalid:8080", "/voice/text")
    assert body["device_id"] == "mac-on-hub" and body["source"] == "mac"
    assert kw["api_key"] == "hubkey" and kw["device_token"] == "htok"
    assert mirrored == [("http://hub.invalid:8080", "run-1")]
    assert p._brain == "http://hub.invalid:8080"


def test_a_hub_that_cannot_be_connected_to_falls_back_to_this_mac(monkeypatch):
    import io
    import json
    import urllib.request

    def down(*a, **k):
        raise client_route.Unreachable("refused")
    monkeypatch.setattr(client_route, "post", down)
    asked = []

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: asked.append(req.full_url)
                        or R(json.dumps({"message": "Added milk", "actions": []}).encode()))
    p = _pipe(monkeypatch, _cfg())
    p._process_transcript("add milk", _Trace(), 0.0)
    assert asked == ["http://127.0.0.1:1/voice/text"]
    assert p._brain is None


def test_a_hub_that_took_the_command_but_did_not_answer_is_never_resent(monkeypatch):
    def lost(*a, **k):
        raise TimeoutError("read timed out")
    monkeypatch.setattr(client_route, "post", lost)
    _local_must_not_run(monkeypatch)
    p = _pipe(monkeypatch, _cfg())
    assert p._process_transcript("add milk", _Trace(), 0.0) is False
    assert "Check the calendar before saying it again" in p.spoken[-1]


def test_another_person_signed_in_at_the_mac_stays_on_the_macs_engine(monkeypatch):
    from assistant.users import local_session, registry
    monkeypatch.setattr(local_session, "current_user", lambda: "u_someone_else")
    monkeypatch.setattr(registry, "admin_id", lambda *a: "u_admin")
    assert client_route.hub_for_commands(_cfg()) is None
    monkeypatch.setattr(local_session, "current_user", lambda: "u_admin")
    assert client_route.hub_for_commands(_cfg()) == "http://hub.invalid:8080"


def test_the_confirmation_goes_to_the_server_that_read_the_command(monkeypatch):
    sent = []
    monkeypatch.setattr(client_route, "post", lambda hub, path, body, **k: sent.append((hub, path, body))
                        or {"ok": True, "created": [1]})
    _local_must_not_run(monkeypatch)
    p = _pipe(monkeypatch, _cfg())
    p._brain = "http://hub.invalid:8080"
    got = p._answer_create_confirm("tok-1", True, 1, None)
    assert got["ok"] and sent == [("http://hub.invalid:8080", "/voice/confirm",
                                   {"confirm_token": "tok-1", "accept": True})]


def test_refused_means_never_connected_and_a_dropped_answer_does_not():
    import requests
    # refused: nothing listens on this port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(client_route.Unreachable):
        client_route.post(f"http://127.0.0.1:{port}", "/voice/text", {})
    # accepted, then dropped mid-answer: the command may have run, so NOT Unreachable
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def accept_then_drop():
        conn, _ = srv.accept()
        conn.recv(65536)
        conn.close()
    threading.Thread(target=accept_then_drop, daemon=True).start()
    with pytest.raises(requests.exceptions.ConnectionError):
        client_route.post(f"http://127.0.0.1:{srv.getsockname()[1]}", "/voice/text", {})
    srv.close()


def test_the_hubs_run_is_copied_into_this_macs_trace_bus_with_its_server(monkeypatch):
    from assistant import trace_bus
    got = []
    monkeypatch.setattr(trace_bus, "publish_result", lambda run, res: got.append(("result", run, res)))
    monkeypatch.setattr(trace_bus, "publish", lambda src, steps, res, run=None: got.append(("trace", run, steps, res)))
    client_route.mirror_trace("http://hub.invalid:8080",
                              {"message": "Added milk", "memory_id": 7, "trace": [{"stage": "done"}],
                               "secret_field": "x"}, "run-1")
    kinds = [g[0] for g in got]
    assert kinds == ["result", "trace"]
    res = got[1][3]
    assert res["server"] == "http://hub.invalid:8080" and res["memory_id"] == 7
    assert "secret_field" not in res and got[1][2] == [{"stage": "done"}]
