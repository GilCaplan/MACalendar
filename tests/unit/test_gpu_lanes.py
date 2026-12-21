"""One queue per graphics device (Gil, 2026-12-15: "for each seperate gpu if
and only if per model (if a model is split across two gpu's then one queue for
it)"), and the gate that Jude and borrowing computers use placing their calls
the same way. Fake servers on loopback, scratch lock files: nothing here
reaches a real ollama or a real card."""
from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from assistant import model_protocol as mp
from assistant.gpu import placement

A = {"id": "GPU-aaaa", "kind": "nvidia", "backend": "cuda", "name": "Card A"}
B = {"id": "GPU-bbbb", "kind": "nvidia", "backend": "cuda", "name": "Card B"}
IGPU = {"id": "amd-0000:0a:00.0", "kind": "amd", "backend": "vulkan", "integrated": True,
        "name": "iGPU"}


@pytest.fixture
def locks(tmp_path, monkeypatch):
    monkeypatch.setattr(mp, "LOCK_PATH", tmp_path / "model.lock")
    monkeypatch.setattr(mp, "live_recently", lambda window=None: False)
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "gpu.json"))
    monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)
    placement.save({"mode": "auto", "models": {}, "off": [], "ports": {}})


def _hold_for(lanes, seconds, ready):
    with mp.hold(mp.BACKGROUND, lanes=lanes):
        ready.set()
        time.sleep(seconds)


def _waited(lanes) -> int:
    with mp.hold(mp.BACKGROUND, lanes=lanes) as w:
        return w


def test_calls_on_two_cards_do_not_wait_for_each_other(locks):
    ready = threading.Event()
    t = threading.Thread(target=_hold_for, args=(["GPU-aaaa"], 0.6, ready))
    t.start()
    ready.wait(2)
    assert _waited(["GPU-bbbb"]) < 150                 # the other card: straight in
    assert _waited(["GPU-aaaa"]) >= 350                # the same card: waits its turn
    t.join()


def test_a_model_split_across_two_cards_waits_for_both(locks):
    ready = threading.Event()
    t = threading.Thread(target=_hold_for, args=(["GPU-bbbb"], 0.6, ready))
    t.start()
    ready.wait(2)
    assert _waited(["GPU-aaaa", "GPU-bbbb"]) >= 350
    t.join()


def test_a_split_model_holds_both_cards_while_it_runs(locks):
    ready = threading.Event()
    t = threading.Thread(target=_hold_for, args=(["GPU-aaaa", "GPU-bbbb"], 0.6, ready))
    t.start()
    ready.wait(2)
    assert _waited(["GPU-aaaa"]) >= 350
    t.join()


def test_no_lanes_is_the_one_lock_it_always_was(locks):
    assert mp.lane_path() == mp.LOCK_PATH
    assert mp.lane_path("GPU-aaaa") != mp.LOCK_PATH
    assert "/" not in mp.lane_path("amd-0000:0a:00.0").name.replace(".lock", "")


def test_which_queues_each_kind_of_call_waits_in(locks, monkeypatch):
    cards = [A, B, IGPU]
    on = lambda where: placement.lanes(placement.Route("u", where, ""), cards)   # noqa: E731
    assert on("GPU-aaaa") == ["GPU-aaaa"]                       # its own server: its own lane
    assert on("amd-0000:0a:00.0") == ["amd-0000:0a:00.0"]
    assert on("all") == ["main", "GPU-aaaa", "GPU-bbbb"]        # a split: every card it can use
    assert on("ollama") == ["main", "GPU-aaaa", "GPU-bbbb"]     # the ordinary ollama's cards
    monkeypatch.setenv("MACALENDAR_GPU_PASSTHROUGH", "1")
    assert on("ollama") == ["main"]                             # untouched calls: one queue


# -- the gate (Jude, and computers borrowing this one's model) -----------------

class _Fake:
    """A stand-in ollama that records what reached it."""

    def __init__(self):
        self.got: list[tuple[str, dict]] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                fake.got.append((self.path, json.loads(self.rfile.read(n) or b"{}")))
                out = json.dumps({"message": {"content": "ok"}, "done": True}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ask(gate_url, model):
    import requests
    return requests.post(f"{gate_url}/api/chat", json={"model": model, "messages": []},
                         timeout=10)


@pytest.fixture
def gate(locks, monkeypatch):
    from assistant.integrations import ollama_gate
    base, card = _Fake(), _Fake()
    port = _free_port()
    url = ollama_gate.start(port, base.url, mp.BACKGROUND)
    yield url, base, card, monkeypatch
    base.close()
    card.close()


def test_a_jude_call_runs_on_the_device_its_model_is_placed_on(gate):
    url, base, card, mp_ = gate
    mp_.setattr(placement, "route", lambda m, b: placement.Route(card.url, "GPU-aaaa", "chosen"))
    mp_.setattr(placement, "lanes", lambda r, cards=None: [r.where])
    assert _ask(url, "chat-model").status_code == 200
    assert [p for p, _ in card.got] == ["/api/chat"] and base.got == []


def test_a_jude_call_gets_the_models_one_context_and_every_layer_on_a_card(gate):
    url, base, card, mp_ = gate
    mp_.setattr(placement, "route", lambda m, b: placement.Route(b, "all", "split", {"num_gpu": 999}))
    _ask(url, "chat-model")
    assert base.got[0][1]["options"] == {"num_gpu": 999, "num_ctx": 8192}


def test_a_jude_call_no_card_can_take_is_refused_with_the_reason(gate):
    from assistant.exceptions import GpuUnavailableError
    url, base, card, mp_ = gate

    def none(m, b):
        raise GpuUnavailableError("No graphics card can take the model now: a game")
    mp_.setattr(placement, "route", none)
    got = _ask(url, "chat-model")
    assert got.status_code == 503 and "a game" in got.json()["error"] and base.got == []


def test_a_device_server_that_is_down_falls_back_to_the_ordinary_ollama(gate):
    url, base, card, mp_ = gate
    dead = f"http://127.0.0.1:{_free_port()}"
    mp_.setattr(placement, "route", lambda m, b: placement.Route(dead, "GPU-aaaa", "chosen"))
    from assistant.gpu import servers
    downs = []
    mp_.setattr(servers, "mark_down", downs.append)
    assert _ask(url, "chat-model").status_code == 200
    assert [p for p, _ in base.got] == ["/api/chat"] and downs == [dead]


def test_a_suite_sends_jude_to_the_ordinary_ollama_unchanged(gate):
    url, base, card, mp_ = gate
    mp_.setenv("MACALENDAR_GPU_PASSTHROUGH", "1")
    _ask(url, "chat-model")
    assert base.got == [("/api/chat", {"model": "chat-model", "messages": []})]
