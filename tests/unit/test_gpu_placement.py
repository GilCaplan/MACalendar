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
BIG = {"index": 0, "id": "GPU-aaaa", "uuid": "GPU-aaaa", "kind": "nvidia", "name": "Card A",
       "total_mib": 16000, "free_mib": 15000}
SMALL = {"index": 1, "id": "GPU-bbbb", "uuid": "GPU-bbbb", "kind": "nvidia", "name": "Card B",
         "total_mib": 8000, "free_mib": 7000}
#: an integrated GPU: its memory is the computer's RAM
IGPU = {"index": 0, "id": "amd-0000:0a:00.0", "kind": "amd", "name": "AMD iGPU", "integrated": True,
        "total_mib": 30000, "free_mib": 30000, "usable": True}
URLS = {"GPU-aaaa": "http://127.0.0.1:11440", "GPU-bbbb": "http://127.0.0.1:11441",
        "amd-0000:0a:00.0": "http://127.0.0.1:11442"}
GB = 2**30


def go(model="m", *, mode="auto", models=None, off=(), size=4 * GB, held=None,
       cards_=(BIG, SMALL), up=True, swap=None):
    data = {"mode": mode, "models": models or {}, "off": list(off)}
    return placement.decide(model, BASE, data=data, cards=[dict(c) for c in cards_],
                            urls=URLS, held=held or {}, size=size,
                            ensure=lambda _c, _u: up, swap=swap or {})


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
    assert gone.where == "GPU-aaaa" and gone.why.startswith("the device you chose isn't connected")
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
    assert placement.load() == {"mode": "manual", "models": {"m": "GPU-aaaa"}, "off": ["GPU-bbbb"],
                                "ports": {}}
    (tmp_path / "p.json").write_text("{not json")
    assert placement.load()["mode"] == "ollama"


CPU = {"id": "cpu", "kind": "cpu", "name": "Test CPU", "cores": 8, "total_mib": 32000,
       "free_mib": 20000}


@pytest.fixture
def client(monkeypatch, tmp_path):
    # its own store: a mode saved here must not reach the router's tests
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "gpu.json"))
    from assistant.api.server import create_app
    from assistant.gpu import routes, servers
    monkeypatch.setattr(routes._cards, "read", lambda max_age=0: [dict(BIG), dict(SMALL)])
    monkeypatch.setattr(servers, "urls", lambda cs, cfg=None: {c["id"]: URLS[c["id"]] for c in cs})
    monkeypatch.setattr(routes._cards, "cpu", lambda: dict(CPU))
    monkeypatch.setattr(servers, "up", lambda url, max_age=0: False)
    monkeypatch.setattr(placement, "sizes", lambda base, others=(): {"small": 2 * GB, "huge": 16 * GB})
    monkeypatch.setattr(placement, "holding", lambda url: set())
    monkeypatch.setattr(routes, "_free_old", lambda models: None)
    monkeypatch.setattr(routes, "_app_jobs_here", lambda: [])   # not this computer's Whisper
    return create_app().test_client()


def test_the_page_reads_cards_models_and_where_each_would_go(client):
    got = client.get("/gpu").get_json()
    assert got["kind"] == "gpu" and got["mode"] == "ollama"
    assert got["cpu"]["name"] == "Test CPU"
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


# -- other kinds of device (Gil: "support the integrated cpu and other types") --

def test_auto_prefers_a_card_then_a_split_then_the_integrated_gpu():
    devs = (BIG, SMALL, IGPU)
    assert go(size=4 * GB, cards_=devs).where == "GPU-aaaa"
    assert go(size=16 * GB, cards_=devs).where == "all"
    r = go(size=22 * GB, cards_=devs)              # ~26 GiB: too big for the cards together
    assert r.where == "amd-0000:0a:00.0" and "shares the computer's memory" in r.why
    assert go(size=40 * GB, cards_=devs).where == "ollama"


def test_with_a_card_switched_off_a_big_model_goes_to_the_integrated_gpu_not_a_split():
    r = go(size=16 * GB, cards_=(BIG, SMALL, IGPU), off=["GPU-bbbb"])
    assert r.where == "amd-0000:0a:00.0"


def test_a_device_ollama_cannot_drive_is_never_chosen():
    broken = dict(IGPU, usable=False, why="the installed Ollama has no Vulkan support")
    r = go(mode="manual", models={"m": broken["id"]}, cards_=(BIG, broken))
    assert r.where == "GPU-aaaa" and "no Vulkan support" in r.why


def test_an_apple_chip_is_chosen_on_the_ordinary_ollama_never_pinned():
    chip = {"index": 0, "id": "apple", "kind": "apple", "name": "M2 GPU", "integrated": True,
            "total_mib": 16000, "free_mib": None, "usable": True, "base": True}
    r = go(mode="manual", models={"m": "apple"}, cards_=(chip,))
    assert (r.url, r.where) == (BASE, "apple")
    assert go(mode="manual", models={"m": "cpu"}, cards_=(chip,)).options == {"num_gpu": 0}


def test_a_device_without_room_for_a_model_cannot_take_it():
    cpu = dict(CPU, free_mib=6000)
    no = placement.fits("m", 8 * GB, [BIG, SMALL, IGPU], cpu)
    assert set(no) == {"GPU-bbbb", "cpu"}               # 10.2 GiB needed
    assert no["GPU-bbbb"] == "needs 10.2 GB, 6.8 GB free"
    # already loaded there: its memory IS the model
    assert "GPU-bbbb" not in placement.fits("m", 8 * GB, [BIG, SMALL], cpu, {"m": ["GPU-bbbb"]})
    assert placement.fits("m", 1 * GB, [BIG], cpu)["all"] == "needs two or more cards"


def test_the_server_refuses_a_device_the_model_will_not_fit_on(client, monkeypatch):
    monkeypatch.setattr(placement, "sizes", lambda base, others=(): {"big": 11 * GB})
    got = client.get("/gpu").get_json()
    assert "GPU-bbbb" in got["models"][0]["cannot"]
    r = client.put("/gpu", json={"models": {"big": "GPU-bbbb"}})
    assert r.status_code == 409 and "won't fit" in r.get_json()["error"]
    assert client.put("/gpu", json={"models": {"big": "GPU-aaaa"}}).status_code == 200


def test_each_device_keeps_its_own_port_when_others_come_and_go(tmp_path, monkeypatch):
    from assistant.gpu import servers
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    first = servers.port_for(["GPU-aaaa", "GPU-bbbb", "amd-x"], 11440)
    assert sorted(first.values()) == [11440, 11441, 11442]
    # GPU-aaaa drops off the bus; the others keep theirs, and it keeps its own
    again = servers.port_for(["GPU-bbbb", "amd-x"], 11440)
    assert again["GPU-bbbb"] == first["GPU-bbbb"] and again["amd-x"] == first["amd-x"]
    assert servers.port_for(["GPU-aaaa", "new"], 11440)["new"] == 11443


def _drm(tmp_path, slot, vendor, vram_mib, gtt_mib=0, temp=None):
    pci = tmp_path / "pci" / slot
    (pci / "hwmon" / "hwmon0").mkdir(parents=True)
    (pci / "vendor").write_text(vendor)
    if vram_mib is not None:
        (pci / "mem_info_vram_total").write_text(str(vram_mib * 2**20))
        (pci / "mem_info_vram_used").write_text(str(256 * 2**20))
    (pci / "mem_info_gtt_total").write_text(str(gtt_mib * 2**20))
    if temp is not None:
        (pci / "hwmon" / "hwmon0" / "temp1_input").write_text(str(temp * 1000))
    card = tmp_path / "drm" / f"card{len(list((tmp_path / 'drm').glob('card*'))) if (tmp_path / 'drm').exists() else 0}"
    card.mkdir(parents=True)
    (card / "device").symlink_to(pci)


def test_the_kernel_files_list_amd_and_intel_gpus_with_how_to_pin_each(tmp_path):
    _drm(tmp_path, "0000:01:00.0", "0x10de", 16000)                 # NVIDIA: nvidia-smi's
    _drm(tmp_path, "0000:03:00.0", "0x1002", 16368, temp=50)        # discrete AMD
    _drm(tmp_path, "0000:0a:00.0", "0x1002", 512, gtt_mib=31000)    # AMD APU
    _drm(tmp_path, "0000:00:02.0", "0x8086", None)                  # Intel integrated
    lib = tmp_path / "lib"
    (lib / "vulkan").mkdir(parents=True)
    got = cards.sysfs(str(tmp_path / "drm"), lib=str(lib),
                      icd=lambda kind: f"/icd/{kind}.json", ram=lambda: 20000)
    by = {d["id"]: d for d in got}
    assert set(by) == {"amd-0000:03:00.0", "amd-0000:0a:00.0", "intel-0000:00:02.0"}
    disc, apu, intel = by["amd-0000:03:00.0"], by["amd-0000:0a:00.0"], by["intel-0000:00:02.0"]
    assert not disc["integrated"] and disc["free_mib"] == 16368 - 256 and disc["temp_c"] == 50
    assert apu["integrated"] and apu["total_mib"] == 31512 and apu["free_mib"] == 20000
    assert intel["integrated"]
    # no ROCm in this ollama: Vulkan, this vendor's driver only, its n-th device
    assert disc["env"]["VK_DRIVER_FILES"] == "/icd/amd.json"
    assert (disc["env"]["GGML_VK_VISIBLE_DEVICES"], apu["env"]["GGML_VK_VISIBLE_DEVICES"]) == ("0", "1")
    assert disc["env"]["CUDA_VISIBLE_DEVICES"] == "-1"
    assert apu["env"]["OLLAMA_IGPU_ENABLE"] == "1" and "OLLAMA_IGPU_ENABLE" not in disc["env"]
    # with ROCm installed, the discrete AMD card uses it; the APU stays on Vulkan
    (lib / "rocm").mkdir()
    got = {d["id"]: d for d in cards.sysfs(str(tmp_path / "drm"), lib=str(lib),
                                            icd=lambda kind: f"/icd/{kind}.json", ram=lambda: 1)}
    assert got["amd-0000:03:00.0"]["backend"] == "rocm"
    assert got["amd-0000:0a:00.0"]["backend"] == "vulkan"


def test_without_vulkan_a_gpu_is_listed_with_the_reason_and_not_usable(tmp_path):
    _drm(tmp_path, "0000:0a:00.0", "0x1002", 512, gtt_mib=31000)
    got = cards.sysfs(str(tmp_path / "drm"), lib=str(tmp_path), icd=lambda k: None,
                      ram=lambda: 1)
    assert got[0]["usable"] is False and "no Vulkan support" in got[0]["why"]


def test_the_processor_is_always_a_device():
    c = cards.cpu()
    assert c["id"] == "cpu" and c["cores"] >= 1 and c["name"]


def test_a_test_run_never_starts_a_real_device_server(monkeypatch):
    """A suite once started an ollama on a real card through a leaked mode
    and left it there for hours: under pytest, ensure() refuses."""
    import os

    from assistant.gpu import servers
    assert os.environ.get("MACALENDAR_GPU_NO_START") == "1"
    monkeypatch.setattr(servers, "up", lambda url, max_age=0: False)
    started = []
    monkeypatch.setattr(servers.subprocess, "Popen", lambda *a, **k: started.append(a))
    assert servers.ensure(dict(BIG, env={}), "http://127.0.0.1:11440") is False
    assert started == []


# -- the review of 2026-12-19: each case below was a way to lose or misplace a call

def test_an_integrated_gpu_switched_off_changes_nothing_for_the_ordinary_ollama():
    """The ordinary ollama never uses an integrated GPU, so switching one off
    must not send big models to the processor or reload a model it holds."""
    three = (BIG, SMALL, IGPU)
    r = go(off=[IGPU["id"]], held={BASE: {"m"}}, cards_=three)
    assert r.where == "ollama" and "already loaded" in r.why
    assert go(off=[IGPU["id"]], size=16 * GB, cards_=three).where == "all"
    r = go(off=[IGPU["id"]], size=40 * GB, cards_=three)
    assert (r.where, r.options) == ("ollama", {})
    # a CARD switched off is out of bounds for the ordinary ollama: the processor
    assert go(off=[SMALL["id"]], size=40 * GB, cards_=three).where == "cpu"


def test_all_cards_chosen_with_a_card_switched_off_is_not_a_split():
    r = go(mode="manual", models={"m": "all"}, off=[SMALL["id"]])
    assert r.where == "GPU-aaaa" and "switched off" in r.why
    no = placement.fits("m", 4 * GB, [dict(BIG), dict(SMALL)], CPU, off=[SMALL["id"]])
    assert "switched off" in no["all"]
    assert "all" not in placement.fits("m", 4 * GB, [dict(BIG), dict(SMALL)], CPU)


def test_a_model_of_unknown_size_is_not_put_on_a_card_by_its_memory():
    r = go(size=0)
    assert r.where == "ollama" and "isn't known" in r.why
    assert go(size=0, held={URLS["GPU-bbbb"]: {"m"}}).where == "GPU-bbbb"   # where it is, still


def test_a_malformed_store_reads_as_the_default_and_never_stops_a_call(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    for bad in ('{"mode": "auto", "ports": {"GPU-x": "abc"}}', '{"models": []}', "[1, 2]"):
        (tmp_path / "p.json").write_text(bad)
        assert placement.load() == placement._empty(), bad
        assert placement.lanes(placement.Route(BASE, "ollama", "")) == ["main"]


def test_a_failed_model_list_is_asked_again_soon(monkeypatch):
    import requests
    asked, now = [], [1000.0]
    monkeypatch.setattr(placement.time, "time", lambda: now[0])
    monkeypatch.setattr(placement, "_tags", {})

    def down(*a, **k):
        asked.append(1)
        raise requests.ConnectionError("busy")
    monkeypatch.setattr(requests, "get", down)
    assert placement.sizes(BASE) == {}
    now[0] += 1
    placement.sizes(BASE)
    assert len(asked) == 1                          # not asked again at once
    now[0] += placement.FAILED_TAGS_S
    placement.sizes(BASE)
    assert len(asked) == 2                          # but not 30 s later either


def test_a_card_server_out_of_memory_falls_back_without_being_marked_down(monkeypatch):
    from assistant.gpu import servers
    from assistant.model_hosts import router

    class Full:
        status_code = 500
    calls = []

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            calls.append(url)
            return Full() if url.startswith(URLS["GPU-bbbb"]) else "ok"

    monkeypatch.setattr(placement, "route", lambda m, base: placement.Route(
        URLS["GPU-bbbb"], "GPU-bbbb", "you chose Card B"))
    downs = []
    monkeypatch.setattr(servers, "mark_down", downs.append)
    assert router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session()) == "ok"
    assert calls == [f"{URLS['GPU-bbbb']}/api/chat", f"{BASE}/api/chat"]
    assert downs == []          # it is running: "down" would make the next call start another


def test_a_helper_out_of_memory_is_set_aside_and_this_computer_takes_the_call(monkeypatch):
    from assistant.model_hosts import router, store

    class Full:
        status_code = 500
    calls = []

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            calls.append(url)
            return Full() if url.startswith("http://helper") else "ok"

    monkeypatch.setattr(router, "plan", lambda m, base: [
        ("h1", "http://helper", {}), (store.LOCAL, BASE, {})])
    downs = []
    monkeypatch.setattr(router, "_mark_down", lambda hid, why: downs.append((hid, why)))
    monkeypatch.setattr(placement, "load", lambda: placement._empty())
    assert router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session()) == "ok"
    assert downs == [("h1", "answered 500")] and calls[-1] == f"{BASE}/api/chat"


def test_a_card_server_that_will_not_start_is_not_retried_on_every_call(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from assistant.gpu import servers
    from assistant.host import supervisor
    monkeypatch.delenv("MACALENDAR_GPU_NO_START", raising=False)
    started = []

    class FakePopen:                                # never a real ollama
        def __init__(self, *a, **k):
            started.append(a)

        def poll(self):
            return 1
    monkeypatch.setattr(servers.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(servers, "up", lambda url, max_age=0: False)
    monkeypatch.setattr(servers, "_run_dir", lambda: str(tmp_path))
    monkeypatch.setattr(servers, "START_WAIT_S", 0.01)
    monkeypatch.setattr(servers, "_failed", {})
    monkeypatch.setattr(supervisor, "ollama_path", lambda: "/nonexistent/ollama")
    cfg = SimpleNamespace(servers={}, start_servers=True)
    card = dict(BIG, env={"CUDA_VISIBLE_DEVICES": "GPU-aaaa"})
    assert not servers.ensure(card, URLS["GPU-aaaa"], cfg)
    assert not servers.ensure(card, URLS["GPU-aaaa"], cfg)
    assert len(started) == 1


def test_a_new_mode_frees_what_the_cards_hold(client, monkeypatch):
    import threading

    from assistant.gpu import routes
    got, done = [], threading.Event()
    monkeypatch.setattr(routes, "_free_old", lambda models: (got.append(models), done.set()))
    client.put("/gpu", json={"mode": "auto"})
    assert done.wait(5) and got == [None]           # every model, wherever it is loaded
    got.clear()
    done.clear()
    client.put("/gpu", json={"mode": "auto"})       # nothing changed: nothing to free
    assert not done.wait(0.2)


def test_a_call_on_an_apple_chip_queues_with_the_ordinary_ollama(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    placement.save({"mode": "manual", "models": {"m": "apple"}, "off": [], "ports": {}})
    apple = {"id": "apple", "kind": "apple", "integrated": True, "backend": "metal",
             "base": True, "usable": True, "name": "Apple GPU"}
    monkeypatch.setattr(cards, "read", lambda max_age=0: [dict(apple)])
    assert "main" in placement.lanes(placement.Route(BASE, "apple", ""))


def test_an_intel_arc_card_is_a_card_not_integrated(tmp_path, monkeypatch):
    _drm(tmp_path, "0000:03:00.0", "0x8086", None)        # i915/xe: no product_name file
    monkeypatch.setattr(cards, "_pci_name", lambda slot, kind, integrated: "Intel Arc A770")
    lib = tmp_path / "lib"
    (lib / "vulkan").mkdir(parents=True)
    (d,) = cards.sysfs(str(tmp_path / "drm"), lib=str(lib), icd=lambda k: "/icd.json", ram=lambda: 1)
    assert not d["integrated"] and d["name"] == "Intel Arc A770"
    assert "OLLAMA_IGPU_ENABLE" not in d["env"]


def test_devices_are_numbered_in_pci_order_not_by_card_name(tmp_path):
    _drm(tmp_path, "0000:0b:00.0", "0x1002", 16000)       # card0, the LATER slot
    _drm(tmp_path, "0000:03:00.0", "0x1002", 8000)        # card1, the earlier one
    lib = tmp_path / "lib"
    (lib / "vulkan").mkdir(parents=True)
    by = {d["slot"]: d for d in cards.sysfs(str(tmp_path / "drm"), lib=str(lib),
                                             icd=lambda k: "/icd.json", ram=lambda: 1)}
    assert (by["0000:03:00.0"]["index"], by["0000:0b:00.0"]["index"]) == (0, 1)


def test_sizes_come_from_a_card_server_when_the_ordinary_ollama_is_stopped(monkeypatch):
    """Found live on 2026-12-19: the ordinary ollama stopped, every size read
    as unknown, and every call went to the server that was not running."""
    import requests
    monkeypatch.setattr(placement, "_tags", {})

    class Tags:
        def json(self):
            return {"models": [{"name": "m:latest", "size": 4 * GB}]}

    def get(url, timeout=None):
        if url.startswith(BASE):
            raise requests.ConnectionError("stopped")
        return Tags()
    monkeypatch.setattr(requests, "get", get)
    assert placement.sizes(BASE, [URLS["GPU-aaaa"]]) == {"m": 4 * GB}


def test_a_call_the_stopped_ordinary_ollama_refuses_runs_on_a_card_server_that_is_up(monkeypatch):
    import requests

    from assistant.gpu import servers
    from assistant.model_hosts import router
    calls = []

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            calls.append((url, json))
            if url.startswith(BASE):
                raise requests.ConnectionError("stopped")
            return "ok"

    monkeypatch.setattr(placement, "route", lambda m, base: placement.Route(
        BASE, "cpu", "kept off the GPUs", {"num_gpu": 0}))
    monkeypatch.setattr(placement, "load", lambda: {"mode": "auto", "models": {}, "off": [SMALL["id"]],
                                                    "ports": {}})
    monkeypatch.setattr(cards, "read", lambda max_age=0: [dict(BIG), dict(SMALL)])
    monkeypatch.setattr(servers, "urls", lambda cs, cfg=None: {c["id"]: URLS[c["id"]] for c in cs})
    monkeypatch.setattr(servers, "up", lambda url, max_age=0: True)
    assert router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session()) == "ok"
    assert calls[-1] == (f"{URLS['GPU-aaaa']}/api/chat", {"model": "m", "options": {"num_gpu": 0}})
    # in "Ollama decides" there is no device server to turn to: the error stands
    monkeypatch.setattr(placement, "load", lambda: placement._empty())
    with pytest.raises(requests.ConnectionError):
        router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session())


def test_a_model_a_card_server_would_swap_out_counts_as_room():
    """Found live on 2026-12-19: the command model on the card left 9 GB
    free, the translation model needed ~9.6, and went elsewhere, though the
    card's own server holds one model and would have swapped it out."""
    full = dict(BIG, free_mib=9000)
    assert go(size=7650 * 2**20, cards_=(full,)).where == "ollama"
    r = go(size=7650 * 2**20, cards_=(full,), held={URLS["GPU-aaaa"]: {"cmd"}},
           swap={URLS["GPU-aaaa"]: 4692})
    assert r.where == "GPU-aaaa"
    # the page agrees: the card is not greyed out for it
    no = placement.fits("t", 7650 * 2**20, [full], CPU, {"cmd": ["GPU-aaaa"]}, swap={"GPU-aaaa": 4692})
    assert "GPU-aaaa" not in no
    assert "GPU-aaaa" in placement.fits("t", 7650 * 2**20, [full], CPU)


def test_credit_is_the_held_models_files_and_only_for_the_apps_own_servers():
    from types import SimpleNamespace

    from assistant.gpu import servers
    own = SimpleNamespace(servers={}, start_servers=True)
    declared = SimpleNamespace(servers={"0": "http://x"}, start_servers=True)
    held = {URLS["GPU-aaaa"]: {"a", "b"}}
    assert servers.credit(held, {"a": GB, "b": 2 * GB}, own) == {URLS["GPU-aaaa"]: 3072}
    assert servers.credit(held, {"a": GB}, declared) == {}


# -- the rest of the app follows the page too (Gil, 2026-12-19: "the gpu in
#    settings should apply everywhere"): Whisper, photos, NMT, LLMSeg

def _dev(job="app:whisper", configured="cuda", index=1, *, mode="auto", models=None, off=(),
         cards_=(BIG, SMALL, IGPU), screen=None, ram=64000):
    """``screen``: the id of the card the screen is plugged into. ``ram``: MiB free."""
    data = {"mode": mode, "models": models or {}, "off": list(off)}
    devs = [dict(c, display=c["id"] == screen) for c in cards_]
    return placement.device_for(job, configured, index, data=data, cards=devs, ram=lambda: ram)


def test_the_apps_own_gpu_users_follow_the_mode():
    assert _dev(mode="ollama")[:2] == ("cuda", 1)                     # its own setting, as before
    assert _dev(mode="ollama", configured="cpu")[:2] == ("cpu", 0)
    assert _dev(mode="cpu")[:2] == ("cpu", 0)                         # kept off the GPUs
    assert _dev(configured="cpu")[:2] == ("cpu", 0)                   # auto keeps a processor job there


# Automatic, for the app's own jobs (Gil, 2026-12-20): the card the screen is
# on, else the processor, else another card.

def test_auto_puts_a_job_on_the_card_the_screen_is_on_even_the_smaller_one():
    got = _dev(screen=SMALL["id"])
    assert got[:2] == ("cuda", 1) and "screen" in got[2]


def test_auto_prefers_the_processor_to_a_card_the_screen_is_not_on():
    assert _dev()[:2] == ("cpu", 0)                                   # no screen card known
    assert _dev(screen=IGPU["id"])[:2] == ("cpu", 0)                  # the screen is on the iGPU


def test_a_full_screen_card_sends_the_job_to_the_processor():
    full = dict(SMALL, free_mib=200)
    assert _dev(screen=SMALL["id"], cards_=(BIG, full, IGPU))[:2] == ("cpu", 0)


def test_another_card_only_when_the_processors_memory_is_too_full():
    got = _dev(ram=300)
    assert got[:2] == ("cuda", 0) and "memory" in got[2]              # the roomiest other card
    assert _dev(ram=None)[:2] == ("cpu", 0)                           # RAM unknown: the processor


def test_a_switched_off_card_is_never_given_to_the_apps_own_gpu_users():
    assert _dev(screen=SMALL["id"], off=[SMALL["id"]])[:2] == ("cpu", 0)
    assert _dev(ram=300, off=[BIG["id"]])[:2] == ("cuda", 1)
    assert _dev(ram=300, off=[BIG["id"], SMALL["id"]])[:2] == ("cpu", 0)


def test_manual_mode_puts_an_apps_gpu_user_where_it_was_chosen():
    assert _dev(mode="manual", models={"app:nmt": "GPU-bbbb"}, job="app:nmt")[:2] == ("cuda", 1)
    assert _dev(mode="manual", models={"app:nmt": "cpu"}, job="app:nmt")[:2] == ("cpu", 0)
    # a non-NVIDIA device is not CUDA: it falls back to automatic
    got = _dev(mode="manual", models={"app:nmt": IGPU["id"]}, job="app:nmt", screen=BIG["id"])
    assert got[:2] == ("cuda", 0)


def test_the_kernel_says_which_card_the_screen_is_plugged_into(tmp_path):
    for card, slot, status in (("card1-DP-1", "0000:01:00.0", "disconnected"),
                               ("card1-HDMI-A-1", "0000:01:00.0", "disconnected"),
                               ("card2-DP-3", "0000:02:00.0", "connected"),
                               ("card4-eDP-1", "0000:0a:00.0", "disconnected")):
        # as the kernel lays it out: drm/card2-DP-3 -> devices/.../card2/card2-DP-3,
        # and the PCI slot is card2's own device link, not the connector's
        pci = tmp_path / "pci" / slot
        pci.mkdir(parents=True, exist_ok=True)
        owner = tmp_path / "devices" / card.split("-", 1)[0]
        if not (owner / "device").exists():
            owner.mkdir(parents=True, exist_ok=True)
            (owner / "device").symlink_to(pci)
        out = owner / card
        out.mkdir()
        (out / "status").write_text(status + "\n")
        (tmp_path / "drm").mkdir(exist_ok=True)
        (tmp_path / "drm" / card).symlink_to(out)
    assert cards.displays(str(tmp_path / "drm")) == {"0000:02:00.0"}
    assert cards.displays(str(tmp_path / "none")) == set()


def test_nvidia_cards_carry_the_kernels_slot_to_match_the_screen():
    line = "1, GPU-cccc, Card C, 16000, 100, 15900, 40, 20, 300, 0, 00000000:02:00.0"
    (card,) = cards.parse(line)
    assert card["slot"] == "0000:02:00.0" and "pci" not in card
    # a reading without the bus id still parses
    (old,) = cards.parse(line.rsplit(",", 1)[0])
    assert old["uuid"] == "GPU-cccc" and "slot" not in old


def test_cuda_numbers_cards_the_way_nvidia_smi_does(monkeypatch):
    import os
    monkeypatch.delenv("CUDA_DEVICE_ORDER", raising=False)
    _dev()
    assert os.environ["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"


def test_photo_sessions_are_made_again_when_the_page_moves_them(monkeypatch, tmp_path):
    import sys
    import types

    from assistant.photos import faces
    made = []

    class Session:
        def __init__(self, path, opts, providers):
            made.append(providers)

    fake = types.SimpleNamespace(SessionOptions=lambda: types.SimpleNamespace(),
                                 InferenceSession=Session,
                                 get_available_providers=lambda: ["CUDAExecutionProvider",
                                                                  "CPUExecutionProvider"])
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    monkeypatch.setattr(faces, "_sessions", {})
    monkeypatch.setattr(faces, "models_dir", lambda: str(tmp_path))
    where = [("cuda", 0, "")]
    monkeypatch.setattr(placement, "device_for", lambda *a, **k: where[0])
    faces._session("det.onnx")
    faces._session("det.onnx")
    assert len(made) == 1 and made[0][0][0] == "CUDAExecutionProvider"
    where[0] = ("cpu", 0, "")                  # the person chose "keep off the GPUs"
    faces._session("det.onnx")
    assert made[-1] == ["CPUExecutionProvider"]


def test_the_page_lists_the_apps_own_gpu_users_and_takes_a_choice_for_them(client, monkeypatch):
    from assistant.gpu import routes
    monkeypatch.setattr(routes, "_app_jobs_here", lambda: ["app:whisper"])
    freed = []
    monkeypatch.setattr(routes, "_free_old", freed.append)
    got = client.put("/gpu", json={"mode": "manual"}).get_json()
    row = next(m for m in got["models"] if m["name"] == "app:whisper")
    assert row["app"] and row["label"] == "Speech to text (Whisper)" and "all" in row["cannot"]
    got = client.put("/gpu", json={"models": {"app:whisper": "GPU-bbbb"}}).get_json()
    row = next(m for m in got["models"] if m["name"] == "app:whisper")
    assert (row["choice"], row["where"]) == ("GPU-bbbb", "GPU-bbbb")
    assert all(f is None for f in freed)        # no ollama copy of it to free


def test_llmseg_goes_through_the_one_door(monkeypatch):
    from assistant import model_protocol
    from assistant.engine.segmentation.llmseg import llmseg
    sent = []

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": " ok "}}
    monkeypatch.setattr(model_protocol, "route_post",
                        lambda path, payload, timeout, base: sent.append((path, base)) or R())
    assert llmseg._call_model_impl("hi") == "ok"
    assert sent == [("/api/chat", llmseg.BASE_URL)]
