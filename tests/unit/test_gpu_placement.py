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
    monkeypatch.setattr(placement, "sizes", lambda base: {"small": 2 * GB, "huge": 16 * GB})
    monkeypatch.setattr(placement, "holding", lambda url: set())
    monkeypatch.setattr(routes, "_free_old", lambda models: None)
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
    monkeypatch.setattr(placement, "sizes", lambda base: {"big": 11 * GB})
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
