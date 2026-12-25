"""Settings ▸ GPU: which card each model's calls go to (assistant/gpu/).

Every reading is handed in — fake cards, fake servers — so nothing here runs
nvidia-smi, reaches an ollama or starts one. The cards are invented, two of
different sizes, so the rules are checked on a computer that is not the one
they were written on (Gil: "not every person who uses this app has the same
specs as me").
"""
from __future__ import annotations

import pytest

from assistant.gpu import cards, placement, protocol, server
from assistant.gpu.ollama import ALL_LAYERS, Ollama

BASE = "http://127.0.0.1:11434"
BIG = {"index": 0, "id": "GPU-aaaa", "uuid": "GPU-aaaa", "kind": "nvidia", "name": "Card A",
       "total_mib": 16000, "free_mib": 15000}
SMALL = {"index": 1, "id": "GPU-bbbb", "uuid": "GPU-bbbb", "kind": "nvidia", "name": "Card B",
         "total_mib": 8000, "free_mib": 7000}
#: an integrated GPU: its memory is the computer's RAM
IGPU = {"index": 0, "id": "amd-0000:0a:00.0", "kind": "amd", "name": "AMD iGPU", "integrated": True,
        "total_mib": 30000, "free_mib": 30000, "usable": True, "backend": "vulkan"}
GB = 2**30


def go(model="m", *, mode="auto", models=None, off=(), size=4 * GB, held=(), cards_=(BIG, SMALL)):
    """Where a call goes on an invented computer. ``held``: (model, device id | "all")."""
    data = {"mode": mode, "models": models or {}, "off": list(off), "measured": {}}
    w = protocol.World(cards=[dict(c) for c in cards_], floor={c["id"]: 1024 for c in cards_},
                       held=[protocol.Held(m, at) for m, at in held], off=set(off),
                       need=lambda m: protocol.need_mib(size, None, 8192) if size else 0, command="cmd")
    return placement.decide(model, BASE, data=data, seen=w)


@pytest.fixture(autouse=True)
def on_the_cards(monkeypatch):
    """The suite sends every call to the ordinary ollama; these are about the cards."""
    monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)


def test_automatic_is_the_default_and_the_two_old_modes_read_as_it(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    assert placement.load()["mode"] == "auto"
    for old in ("ollama", "cpu"):
        (tmp_path / "p.json").write_text('{"mode": "%s", "off": ["x"]}' % old)
        assert placement.load()["mode"] == "auto" and placement.load()["off"] == ["x"]


def test_a_suite_is_sent_to_the_ordinary_ollama_untouched(monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PASSTHROUGH", "1")
    r = placement.decide("m", BASE)
    assert (r.url, r.where, r.options) == (BASE, "ollama", {})
    assert placement.apply(r, {"model": "m"}) == {"model": "m"}


def test_no_model_is_ever_sent_to_the_processor():
    """Every route either puts every layer on a GPU or is refused."""
    for off in ((), ("GPU-aaaa",), ("GPU-aaaa", "GPU-bbbb")):
        for size in (1 * GB, 4 * GB, 14 * GB, 40 * GB):
            r = go(size=size, off=off)
            assert r.where == "none" or r.options["num_gpu"] == ALL_LAYERS, (off, size)


def test_a_card_a_split_or_a_refusal_with_its_reason():
    r = go(size=4 * GB)
    assert (r.where, r.options) == ("GPU-aaaa", {"num_gpu": ALL_LAYERS, "main_gpu": 0})
    r = go(size=14 * GB)                                           # a split names no card
    assert (r.where, r.options) == ("all", {"num_gpu": ALL_LAYERS}) and "Card A" in r.why and "Card B" in r.why
    r = go(size=40 * GB)
    assert r.where == "none" and "needs" in r.why and "to spare" in r.why


def test_a_switched_off_card_is_never_used_not_even_by_a_split():
    assert go(off=["GPU-aaaa"], size=4 * GB).where == "GPU-bbbb"
    assert go(off=["GPU-aaaa"], size=14 * GB).where == "none"


def test_manual_sends_a_model_to_the_card_or_the_split_chosen_for_it():
    assert go(mode="manual", models={"m": "GPU-bbbb"}, size=2 * GB).where == "GPU-bbbb"
    r = go(mode="manual", models={"m": "all"})                    # it would fit on one: still split
    assert r.where == "all" and r.why.startswith("you chose a split")
    assert go(mode="manual", models={}).where == "GPU-aaaa"        # unset = automatic
    assert go(mode="manual", models={"m": "cpu"}).where != "cpu"   # an old choice: automatic


def test_a_choice_that_cannot_be_followed_falls_back_and_says_why():
    gone = go(mode="manual", models={"m": "GPU-bbbb"}, cards_=(BIG,))
    assert gone.where == "GPU-aaaa" and gone.why.startswith("the device you chose isn't connected")
    off = go(mode="manual", models={"m": "GPU-bbbb"}, off=["GPU-bbbb"])
    assert off.where == "GPU-aaaa" and "switched off" in off.why
    full = go(mode="manual", models={"m": "GPU-bbbb"}, size=9 * GB)
    assert full.where == "GPU-aaaa" and "doesn't fit on Card B" in full.why


def test_no_cards_is_a_refusal_not_the_processor(monkeypatch):
    from assistant.exceptions import GpuUnavailableError
    r = go(cards_=())
    assert r.where == "none" and "no graphics card is answering" in r.why
    monkeypatch.setattr(placement, "decide", lambda m, b: r)
    with pytest.raises(GpuUnavailableError, match="no graphics card is answering"):
        placement.route("m", BASE)


def test_after_letting_a_model_go_the_cards_are_read_again(monkeypatch):
    held = protocol.Held("old", "GPU-aaaa")
    plans = [placement.Route("a", "GPU-aaaa", "", plan=protocol.Plan("GPU-aaaa", "", (held,))),
             placement.Route("b", "GPU-bbbb", "", plan=protocol.Plan("GPU-bbbb", ""))]
    gone = []
    monkeypatch.setattr(placement, "decide", lambda m, b: plans.pop(0))
    monkeypatch.setattr(placement, "let_go", lambda hs, b: gone.extend(hs))
    assert placement.route("m", BASE).where == "GPU-bbbb" and gone == [held]


def test_one_spelling_per_model():
    assert placement.name("llama3.2:latest") == "llama3.2"
    assert go("x:latest", held=[("x", "GPU-bbbb")]).where == "GPU-bbbb"


def test_every_caller_gets_the_models_one_context_size_and_time_loaded(monkeypatch):
    """Another size reloads the model, or takes memory nobody counted."""
    r = placement.Route("u", "GPU-aaaa", "", {"num_gpu": 999})
    cfg = placement._cfg()
    for asked in (512, 4096, 131072):
        got = placement.apply(r, {"model": "other", "messages": [], "options": {"num_ctx": asked, "seed": 7}})
        assert got["options"] == {"num_ctx": protocol.DEFAULT_CONTEXT, "seed": 7, "num_gpu": 999}
        assert got["keep_alive"] == cfg.gpu.keep_loaded
    got = placement.apply(r, {"model": cfg.ollama.model, "messages": []})
    assert got["options"]["num_ctx"] == cfg.ollama.num_ctx and got["keep_alive"] == cfg.ollama.keep_alive
    assert "num_ctx" not in placement.apply(r, {"model": "embedder", "input": ["x"]})["options"]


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
    placement.save({"mode": "manual", "models": {"m": "GPU-aaaa"}, "off": ["GPU-bbbb"], "measured": {"m@8192": 5000}})
    assert placement.load() == {"mode": "manual", "models": {"m": "GPU-aaaa"}, "off": ["GPU-bbbb"],
                                "measured": {"m@8192": 5000}, "placed": {}}
    (tmp_path / "p.json").write_text("{not json")
    assert placement.load() == placement._empty()


CPU = {"id": "cpu", "kind": "cpu", "name": "Test CPU", "cores": 8, "total_mib": 32000,
       "free_mib": 20000}


class Away(Ollama):
    def up(self, url):
        return False

    def loaded(self, url):
        return []


@pytest.fixture
def client(monkeypatch, tmp_path):
    # its own store: a mode saved here must not reach the router's tests
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "gpu.json"))
    from assistant.api.server import create_app
    from assistant.gpu import routes
    monkeypatch.setattr(routes._cards, "read", lambda max_age=0: [dict(BIG), dict(SMALL)])
    monkeypatch.setattr(routes._cards, "cpu", lambda: dict(CPU))
    monkeypatch.setattr(server, "_one", {"ollama": Away()})
    monkeypatch.setattr(placement, "sizes", lambda base: {"small": 2 * GB, "huge": 14 * GB})
    monkeypatch.setattr(placement, "_describe", lambda base, m: ({}, ""))
    monkeypatch.setattr(placement, "_reading", lambda cs: None)
    monkeypatch.setattr(placement, "_floors", lambda cs, seen: ({c["id"]: 1024 for c in cs}, {}))
    monkeypatch.setattr(routes, "_free_old", lambda models: None)
    monkeypatch.setattr(routes, "_app_jobs_here", lambda: [])   # not this computer's Whisper
    return create_app().test_client()


def test_the_page_reads_cards_models_and_where_each_would_go(client):
    got = client.get("/gpu").get_json()
    assert got["kind"] == "gpu" and got["mode"] == "auto"
    assert [m["id"] for m in got["modes"]] == ["auto", "manual"]
    assert got["cpu"]["name"] == "Test CPU"
    assert [(c["name"], c["reserve_mib"]) for c in got["cards"]] == [("Card A", 1024), ("Card B", 1024)]
    assert {m["name"]: m["where"] for m in got["models"]} == {"huge": "all", "small": "GPU-aaaa"}
    assert all(m["context"] for m in got["models"])


def test_the_page_saves_choices_and_refuses_nonsense(client):
    got = client.put("/gpu", json={"mode": "manual", "models": {"small": "GPU-bbbb"},
                                   "off": ["GPU-aaaa"]}).get_json()
    small = next(m for m in got["models"] if m["name"] == "small")
    assert (small["choice"], small["where"]) == ("GPU-bbbb", "GPU-bbbb")
    assert [c["on"] for c in got["cards"]] == [False, True]
    for mode in ("turbo", "ollama", "cpu"):                 # the last two are gone
        assert client.put("/gpu", json={"mode": mode}).status_code == 400
    assert client.put("/gpu", json={"models": {"small": "cpu"}}).status_code == 400
    assert client.put("/gpu", json={"models": {"small": "GPU-zzzz"}}).status_code == 400
    assert client.put("/gpu", json={"off": "GPU-aaaa"}).status_code == 400


def _answers(status=200):
    class R:
        status_code = status
    return R()


@pytest.fixture
def quiet(monkeypatch):
    """The router without this computer's cards: nothing measured."""
    monkeypatch.setattr(placement, "before", lambda m, r: None)
    monkeypatch.setattr(placement, "after", lambda m, r, free: None)
    monkeypatch.setattr(cards, "read", lambda max_age=0: [dict(BIG), dict(SMALL)])


def test_a_call_that_waited_its_turn_is_placed_again(monkeypatch, quiet):
    """A game can take the room while a call queues behind another."""
    import contextlib

    from assistant import model_protocol
    from assistant.model_hosts import router
    routes, sent = ["GPU-aaaa", "GPU-bbbb", "GPU-bbbb", "GPU-bbbb"], []
    monkeypatch.setattr(placement, "route", lambda m, base: (lambda w: placement.Route(BASE, w, "", {"main_gpu": w}))(routes.pop(0)))
    monkeypatch.setattr(model_protocol, "hold", lambda kind=None, lanes=None: contextlib.nullcontext(5000))

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            sent.append(json["options"]["main_gpu"])
            return _answers()
    router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session())
    assert sent == ["GPU-bbbb"]


# -- other kinds of device (Gil: "support the integrated cpu and other types") --

def test_a_device_ollama_cannot_drive_is_never_chosen():
    broken = dict(IGPU, usable=False, why="the installed Ollama has no Vulkan support")
    r = go(mode="manual", models={"m": broken["id"]}, cards_=(BIG, broken))
    assert r.where == "GPU-aaaa" and "no Vulkan support" in r.why


def test_an_apple_chip_is_chosen_on_the_ordinary_ollama_never_pinned():
    chip = {"index": 0, "id": "apple", "kind": "apple", "name": "M2 GPU", "integrated": True,
            "total_mib": 16000, "free_mib": None, "usable": True, "base": True}
    r = go(mode="manual", models={"m": "apple"}, cards_=(chip,))
    assert (r.url, r.where) == (BASE, "apple")
    assert go(cards_=(chip,)).where == "apple"

def test_a_device_without_room_for_a_model_cannot_be_picked():
    def no(size, cards_=(BIG, SMALL), off=(), held=()):
        w = protocol.World(cards=[dict(c) for c in cards_], floor={c["id"]: 1024 for c in cards_}, off=set(off),
                           need=lambda m: protocol.need_mib(size, None, 8192),
                           held=[protocol.Held(m, at) for m, at in held])
        return placement.cannot(w, "m")
    assert set(no(8 * GB)) == {"GPU-bbbb"} and "to spare" in no(8 * GB)["GPU-bbbb"]
    # what is loaded there would be let go: its memory is room
    assert "GPU-bbbb" not in no(8 * GB, held=[("x", "GPU-bbbb")])
    assert no(1 * GB, cards_=(BIG,))["all"] == "needs two or more cards"
    assert "switched off" in no(4 * GB, off=[SMALL["id"]])["all"]
    assert "all" in no(20 * GB)


def test_the_server_refuses_a_device_the_model_will_not_fit_on(client, monkeypatch):
    monkeypatch.setattr(placement, "sizes", lambda base: {"big": 9 * GB})
    got = client.get("/gpu").get_json()
    assert "GPU-bbbb" in got["models"][0]["cannot"]
    r = client.put("/gpu", json={"models": {"big": "GPU-bbbb"}})
    assert r.status_code == 409 and "won't fit" in r.get_json()["error"]
    assert client.put("/gpu", json={"models": {"big": "GPU-aaaa"}}).status_code == 200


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


def test_the_kernel_files_list_amd_and_intel_gpus_with_what_drives_each(tmp_path):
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
    assert disc["backend"] == apu["backend"] == "vulkan" and disc["usable"] and apu["usable"]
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


# -- the review of 2026-12-19: each case below was a way to lose or misplace a call

def test_an_integrated_gpu_switched_off_changes_nothing_for_the_cards():
    """The ordinary ollama never uses an integrated GPU, so switching one off
    must not stop a split or reload a model it holds."""
    three = (BIG, SMALL, dict(IGPU, usable=False))
    r = go(off=[IGPU["id"]], held=[("m", "all")], cards_=three)
    assert r.where == "all" and "already loaded" in r.why
    assert go(off=[IGPU["id"]], size=14 * GB, cards_=three).where == "all"
    assert go(off=[IGPU["id"]], size=20 * GB, cards_=three).where == "none"


def test_a_split_chosen_with_a_card_switched_off_is_not_a_split():
    r = go(mode="manual", models={"m": "all"}, off=[SMALL["id"]])
    assert r.where == "GPU-aaaa" and "switched off" in r.why


def test_a_model_that_is_not_installed_gets_ollamas_own_answer():
    r = go(size=0)
    assert (r.url, r.where) == (BASE, "ollama") and "isn't known" in r.why


def test_a_malformed_store_reads_as_the_default_and_never_stops_a_call(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    for bad in ('{"mode": "auto", "measured": {"m@1": "abc"}}', '{"models": []}', "[1, 2]"):
        (tmp_path / "p.json").write_text(bad)
        assert placement.load() == placement._empty(), bad
        assert "main" in placement.lanes(placement.Route(BASE, "ollama", ""))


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


def test_a_helper_out_of_memory_is_set_aside_and_this_computer_takes_the_call(monkeypatch):
    from assistant.model_hosts import router, store

    class Full:
        status_code = 500
    calls = []

    class Session:
        def post(self, url, json=None, timeout=None, headers=None):
            calls.append(url)
            return Full() if url.startswith("http://helper") else _answers()

    monkeypatch.setattr(router, "plan", lambda m, base: [
        ("h1", "http://helper", {}), (store.LOCAL, BASE, {})])
    downs = []
    monkeypatch.setattr(router, "_mark_down", lambda hid, why: downs.append((hid, why)))
    monkeypatch.setenv("MACALENDAR_GPU_PASSTHROUGH", "1")
    assert router.post("/api/chat", {"model": "m"}, 30, BASE, session=Session()).status_code == 200
    assert downs == [("h1", "answered 500")] and calls[-1] == f"{BASE}/api/chat"


def test_a_new_mode_frees_what_the_cards_hold(client, monkeypatch):
    import threading

    from assistant.gpu import routes
    got, done = [], threading.Event()
    monkeypatch.setattr(routes, "_free_old", lambda models: (got.append(models), done.set()))
    client.put("/gpu", json={"mode": "manual"})
    assert done.wait(5) and got == [None]           # every model, wherever it is loaded
    got.clear()
    done.clear()
    client.put("/gpu", json={"mode": "manual"})     # nothing changed: nothing to free
    assert not done.wait(0.2)


def test_a_call_on_an_apple_chip_queues_with_the_ordinary_ollama(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "p.json"))
    placement.save({"mode": "manual", "models": {"m": "apple"}, "off": []})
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


def test_devices_are_numbered_in_pci_order_not_by_card_name(tmp_path):
    _drm(tmp_path, "0000:0b:00.0", "0x1002", 16000)       # card0, the LATER slot
    _drm(tmp_path, "0000:03:00.0", "0x1002", 8000)        # card1, the earlier one
    lib = tmp_path / "lib"
    (lib / "vulkan").mkdir(parents=True)
    by = {d["slot"]: d for d in cards.sysfs(str(tmp_path / "drm"), lib=str(lib),
                                             icd=lambda k: "/icd.json", ram=lambda: 1)}
    assert (by["0000:03:00.0"]["index"], by["0000:0b:00.0"]["index"]) == (0, 1)


# -- the rest of the app follows the page too (Gil, 2026-12-19: "the gpu in
#    settings should apply everywhere"): Whisper, photos, LLMSeg

def _dev(job="app:whisper", configured="cuda", index=1, *, mode="auto", models=None, off=(),
         cards_=(BIG, SMALL, IGPU), screen=None, ram=64000):
    """``screen``: the id of the card the screen is plugged into. ``ram``: MiB free."""
    data = {"mode": mode, "models": models or {}, "off": list(off)}
    devs = [dict(c, display=c["id"] == screen) for c in cards_]
    return placement.device_for(job, configured, index, data=data, cards=devs, ram=lambda: ram)


def test_an_apps_own_job_set_to_the_processor_stays_there(monkeypatch):
    assert _dev(configured="cpu")[:2] == ("cpu", 0)
    monkeypatch.setenv("MACALENDAR_GPU_PASSTHROUGH", "1")             # a suite: its own setting
    assert _dev()[:2] == ("cuda", 1) and _dev(configured="cpu")[:2] == ("cpu", 0)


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
    assert _dev(mode="manual", models={"app:photos": "GPU-bbbb"}, job="app:photos")[:2] == ("cuda", 1)
    assert _dev(mode="manual", models={"app:photos": "cpu"}, job="app:photos")[:2] == ("cpu", 0)
    # a non-NVIDIA device is not CUDA: it falls back to automatic
    got = _dev(mode="manual", models={"app:photos": IGPU["id"]}, job="app:photos", screen=BIG["id"])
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
    where[0] = ("cpu", 0, "")                  # the person chose the processor for photos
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


# -- one server per computer (Gil, 2026-12-21), whatever program it is

def test_the_server_uses_the_graphics_cards_or_else_vulkan():
    """With both it saw every card twice, and loaded a model on the other one."""
    igpu, card = dict(IGPU), dict(BIG, backend="cuda", usable=True)
    devs = cards._one_server([card, dict(IGPU)])
    assert devs[1]["usable"] is False and "graphics card" in devs[1]["why"]
    env = Ollama().environment(devs)
    assert env["OLLAMA_VULKAN"] == "0" and env["OLLAMA_SCHED_SPREAD"] == "1"
    env = Ollama().environment(cards._one_server([igpu]))
    assert igpu["usable"] and env["OLLAMA_VULKAN"] == env["OLLAMA_IGPU_ENABLE"] == "1"


def test_a_computer_with_only_an_integrated_gpu_uses_it():
    r = go(size=20 * GB, cards_=(IGPU,))
    assert r.where == IGPU["id"] and r.options == {"num_gpu": ALL_LAYERS}
    assert go(size=40 * GB, cards_=(IGPU,)).where == "none"


def test_a_second_server_is_never_started(monkeypatch, tmp_path):
    from assistant.host import supervisor
    started, there = [], [True]
    monkeypatch.setattr(server.subprocess, "Popen", lambda *a, **k: started.append((a, k)) or "it")
    monkeypatch.setattr(supervisor, "port_open", lambda port: there[0])
    monkeypatch.setattr(supervisor, "ollama_path", lambda: "/x/ollama")
    monkeypatch.setattr(cards, "read", lambda max_age=0: [])
    assert server.start(None) is None                              # a suite starts none at all
    monkeypatch.delenv("MACALENDAR_GPU_NO_START")
    assert server.start(None) is None and started == []            # there is one already
    there[0] = False
    assert server.start(None) == "it" and started[0][0] == (["/x/ollama", "serve"],)


def test_another_program_can_be_the_server(monkeypatch):
    """Everything above the contract stays as it is: its calls go through `send`."""
    from assistant.model_hosts import router

    class Other(Away):
        def options(self, where, devices):
            return {"device": where}

        def send(self, session, url, path, payload, timeout):
            sent.append((path, payload["options"]["device"]))
            return _answers()
    sent = []
    monkeypatch.setattr(server, "SERVERS", {"ollama": ("nowhere", "X")})
    monkeypatch.setattr(server, "_one", {"ollama": Other()})
    w = protocol.World(cards=[dict(BIG)], need=lambda m: 1000)
    monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)
    monkeypatch.setattr(placement, "world", lambda *a, **k: w)
    monkeypatch.setattr(placement, "before", lambda m, r: None)
    router.post("/api/chat", {"model": "m", "messages": []}, 30, BASE)
    assert sent == [("/api/chat", "GPU-aaaa")]


def test_a_process_belongs_to_the_server_that_started_it(tmp_path):
    """Another ollama's copy of the same model is not ours."""
    o = Ollama()
    blob = "sha256-" + "a" * 64
    o.weights_of = lambda pid, url: {1: blob, 2: blob, 3: ""}[pid]
    assert o.parts(BASE, {"A": {1: 500, 3: 900}, "B": {2: 700}}) == {blob: {"A": 500, "B": 700}}


def test_cards_the_driver_gave_up_on_take_no_model_and_the_reason_says_restart(monkeypatch):
    """2026-12-21: one card fell off the bus; the other still listed its memory
    as free, but nothing could start on it and the model ran on the processor."""
    listed = "1, GPU-bbbb, Card B, 16311, 378, 15900, 41, 9.0, 150.00, 0, 00000000:06:00.0\n"
    monkeypatch.setattr(cards, "_smi", lambda fields=cards.FIELDS: listed if fields == cards.FIELDS else "1, Reboot\n")
    monkeypatch.setattr(cards, "sysfs", lambda: [])
    monkeypatch.setattr(cards, "apple", lambda: [])
    got = cards.read(0)
    assert [(c["usable"], c["why"]) for c in got] == [(False, cards.RESTART)]
    p = protocol.plan(protocol.World(cards=got, need=lambda m: 5000), "m")
    assert p.where == "none" and "restart the computer" in p.why
    # an older driver does not know the question: every card stays usable
    monkeypatch.setattr(cards, "_smi", lambda fields=cards.FIELDS: listed if fields == cards.FIELDS
                        else 'Field "gpu_recovery_action" is not a valid field to query.\n')
    assert cards.read(0)[0]["usable"]
    cards.forget()


def test_a_model_that_reached_no_card_stops_the_next_ones_and_is_not_counted_bigger(monkeypatch):
    left = []

    class Blind(Away):
        def loaded(self, url):
            return [{"name": "m", "size": 5 * GB, "size_vram": 0}]
    monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)
    monkeypatch.setattr(server, "_one", {"ollama": Blind()})
    monkeypatch.setattr(server, "unload", lambda url, m, lanes=None: left.append(m))
    monkeypatch.setattr(placement, "sizes", lambda base: {"m": 4 * GB})
    monkeypatch.setattr(placement, "_free_now", lambda: 15000)
    monkeypatch.setattr(placement, "save", lambda data: pytest.fail("nothing was learned about its size"))
    monkeypatch.setattr(placement, "_blind", {"until": 0.0})
    placement.after("m", placement.Route(BASE, "GPU-aaaa", ""), 15000)
    assert left == ["m"]
    r = placement.decide("m", BASE)
    assert r.where == "none" and "Restarting the computer" in r.why


def test_a_dead_cards_place_is_not_counted_when_the_other_is_asked_for():
    """nvidia-smi still calls the card left "1"; the model server and CUDA see one card, 0 (2026-12-24)."""
    from assistant.gpu import cards
    from assistant.gpu.ollama import Ollama
    smi = "Unable to determine the device handle for GPU0: 0000:01:00.0: Unknown Error\n" + \
        ", ".join({"index": "1", "uuid": "GPU-bbbb", "name": "Card B"}.get(f, "8000") for f in cards.FIELDS)
    (card,) = cards.parse(smi)
    assert (card["index"], cards.number(card)) == (1, 0)
    assert Ollama().options("GPU-bbbb", [card])["main_gpu"] == 0
    assert placement.device_for("app:photos", "cuda", cards=[{**card, "display": True}],
                                data={"mode": "auto", "models": {}, "off": []})[:2] == ("cuda", 0)
