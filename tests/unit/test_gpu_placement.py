"""Settings ▸ GPU: which card each model's calls go to (assistant/gpu/).

Every reading is handed in — fake cards, fake servers — so nothing here runs
nvidia-smi, reaches an ollama or starts one. The cards are invented, two of
different sizes, so the rules are checked on a computer that is not the one
they were written on (Gil: "not every person who uses this app has the same
specs as me").
"""
from __future__ import annotations

import pytest

from assistant.gpu import cards, placement

BASE = "http://127.0.0.1:11434"
BIG = {"index": 0, "uuid": "GPU-aaaa", "name": "Card A", "total_mib": 16000, "free_mib": 15000}
SMALL = {"index": 1, "uuid": "GPU-bbbb", "name": "Card B", "total_mib": 8000, "free_mib": 7000}
URLS = {"GPU-aaaa": "http://127.0.0.1:11440", "GPU-bbbb": "http://127.0.0.1:11441"}
GB = 2**30


def go(model="m", *, mode="auto", models=None, off=(), size=4 * GB, held=None,
       cards_=(BIG, SMALL), up=True):
    data = {"mode": mode, "models": models or {}, "off": list(off)}
    return placement.decide(model, BASE, data=data, cards=[dict(c) for c in cards_],
                            urls=URLS, held=held or {}, size=size,
                            ensure=lambda _c, _u: up)


def test_the_default_leaves_everything_to_ollama_as_before():
    assert placement.load()["mode"] == "ollama"
    r = go(mode="ollama")
    assert (r.url, r.where, r.options) == (BASE, "ollama", {})


def test_keep_off_the_cards_runs_every_model_on_the_cpu():
    r = go(mode="cpu")
    assert r.url == BASE and r.options == {"num_gpu": 0}
    payload = placement.apply(r, {"model": "m", "options": {"num_ctx": 8192}})
    assert payload["options"] == {"num_ctx": 8192, "num_gpu": 0}


def test_auto_picks_the_card_with_the_most_room():
    r = go(size=4 * GB)
    assert r.where == "GPU-aaaa" and r.url == URLS["GPU-aaaa"]


def test_auto_keeps_a_model_where_it_is_already_loaded():
    r = go(held={URLS["GPU-bbbb"]: {"m"}})
    assert r.where == "GPU-bbbb" and "already loaded" in r.why


def test_auto_splits_a_model_too_big_for_either_card_across_both():
    r = go(size=16 * GB)                  # ~19.4 GiB needed: neither card, both together
    assert (r.url, r.where) == (BASE, "all")


def test_a_model_too_big_for_all_the_cards_is_left_to_ollama():
    r = go(size=40 * GB)
    assert (r.url, r.where) == (BASE, "ollama")


def test_a_switched_off_card_is_never_used_not_even_by_a_split():
    assert go(off=["GPU-aaaa"], size=4 * GB).where == "GPU-bbbb"
    r = go(off=["GPU-aaaa"], size=16 * GB)
    assert r.where == "cpu" and r.options == {"num_gpu": 0}


def test_manual_sends_a_model_to_the_card_chosen_for_it():
    r = go(mode="manual", models={"m": "GPU-bbbb"})
    assert r.where == "GPU-bbbb" and r.why == "you chose Card B"
    assert go(mode="manual", models={"m": "all"}).where == "all"
    assert go(mode="manual", models={"m": "cpu"}).options == {"num_gpu": 0}
    assert go(mode="manual", models={}).where == "GPU-aaaa"        # unset = auto


def test_a_chosen_card_that_is_missing_or_down_falls_back_and_says_why():
    gone = go(mode="manual", models={"m": "GPU-bbbb"}, cards_=(BIG,))
    assert gone.where == "GPU-aaaa" and gone.why.startswith("the card you chose isn't connected")
    off = go(mode="manual", models={"m": "GPU-bbbb"}, off=["GPU-bbbb"])
    assert off.where == "GPU-aaaa" and "switched off" in off.why
    down = go(mode="manual", models={"m": "GPU-bbbb"}, up=False)
    assert down.url == BASE


def test_no_cards_means_nothing_to_choose():
    r = go(cards_=())
    assert (r.url, r.where) == (BASE, "ollama")


def test_one_spelling_per_model():
    assert placement.name("llama3.2:latest") == "llama3.2"
    assert go("x:latest", held={URLS["GPU-bbbb"]: {"x"}}).where == "GPU-bbbb"


def test_nvidia_smi_output_is_read_and_a_fallen_card_is_skipped():
    out = ("0, GPU-aaaa, Card A, 16303, 1200, 15103, 41, 23.5, 250.00, 3\n"
           "1, GPU-bbbb, Card B, 16311, [N/A], [N/A], [N/A], [N/A], [N/A], [N/A]\n"
           "Unable to determine the device handle for GPU2: Unknown Error\n")
    got = cards.read(runner=lambda: out)
    assert [c["uuid"] for c in got] == ["GPU-aaaa", "GPU-bbbb"]
    assert got[0]["free_mib"] == 15103 and got[0]["power_w"] == 24
    assert got[1]["free_mib"] is None
    assert cards.read(runner=lambda: "") == []


def test_choices_round_trip_and_a_bad_file_reads_as_the_default(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    placement.save({"mode": "manual", "models": {"m": "GPU-aaaa"}, "off": ["GPU-bbbb"]})
    assert placement.load() == {"mode": "manual", "models": {"m": "GPU-aaaa"}, "off": ["GPU-bbbb"]}
    (tmp_path / "p.json").write_text("{not json")
    assert placement.load()["mode"] == "ollama"


@pytest.fixture
def client(monkeypatch, tmp_path):
    # its own store: a mode saved here must not reach the router's tests
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "gpu.json"))
    from assistant.api.server import create_app
    from assistant.gpu import routes, servers
    monkeypatch.setattr(routes._cards, "read", lambda max_age=0: [dict(BIG), dict(SMALL)])
    monkeypatch.setattr(servers, "urls", lambda cs, cfg=None: {c["uuid"]: URLS[c["uuid"]] for c in cs})
    monkeypatch.setattr(servers, "up", lambda url, max_age=0: False)
    monkeypatch.setattr(placement, "sizes", lambda base: {"small": 2 * GB, "huge": 16 * GB})
    monkeypatch.setattr(placement, "holding", lambda url: set())
    monkeypatch.setattr(routes, "_free_old", lambda models: None)
    return create_app().test_client()


def test_the_page_reads_cards_models_and_where_each_would_go(client):
    got = client.get("/gpu").get_json()
    assert got["kind"] == "nvidia" and got["mode"] == "ollama"
    assert [c["name"] for c in got["cards"]] == ["Card A", "Card B"]
    assert {m["name"]: m["where"] for m in got["models"]} == {"huge": "ollama", "small": "ollama"}
    got = client.put("/gpu", json={"mode": "auto"}).get_json()
    assert {m["name"]: m["where"] for m in got["models"]} == {"huge": "all", "small": "GPU-aaaa"}


def test_the_page_saves_choices_and_refuses_nonsense(client):
    got = client.put("/gpu", json={"mode": "manual", "models": {"small": "GPU-bbbb"},
                                   "off": ["GPU-aaaa"]}).get_json()
    small = next(m for m in got["models"] if m["name"] == "small")
    assert (small["choice"], small["where"]) == ("GPU-bbbb", "GPU-bbbb")
    assert [c["on"] for c in got["cards"]] == [False, True]
    assert client.put("/gpu", json={"mode": "turbo"}).status_code == 400
    assert client.put("/gpu", json={"models": {"small": "GPU-zzzz"}}).status_code == 400
    assert client.put("/gpu", json={"off": "GPU-aaaa"}).status_code == 400


def test_a_call_to_a_card_that_does_not_answer_goes_to_the_ordinary_ollama(monkeypatch):
    """The door every generating call goes through (model_hosts.router):
    a placement may slow a command but never lose one."""
    import requests

    from assistant.gpu import servers
    from assistant.model_hosts import router
    calls = []

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            calls.append((url, json))
            if url.startswith(URLS["GPU-bbbb"]):
                raise requests.ConnectionError("down")
            return "ok"

    monkeypatch.setattr(placement, "route", lambda m, base: placement.Route(
        URLS["GPU-bbbb"], "GPU-bbbb", "you chose Card B"))
    downs = []
    monkeypatch.setattr(servers, "mark_down", downs.append)
    assert router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session()) == "ok"
    assert [u for u, _ in calls] == [f"{URLS['GPU-bbbb']}/api/chat", f"{BASE}/api/chat"]
    assert downs == [URLS["GPU-bbbb"]]


def test_keep_off_the_cards_reaches_the_call(monkeypatch):
    from assistant.model_hosts import router
    sent = []

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            sent.append(json)
            return "ok"

    monkeypatch.setattr(placement, "load", lambda: {"mode": "cpu", "models": {}, "off": []})
    router.post("/api/chat", {"model": "m", "options": {"num_ctx": 8192}}, 30, BASE, session=Session())
    assert sent == [{"model": "m", "options": {"num_ctx": 8192, "num_gpu": 0}}]
