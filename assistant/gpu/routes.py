"""GPU routes — HTTP only, for Settings ▸ GPU.

    GET  /gpu    the cards, the mode, every model with its choice and where
                 it would run now (and why)
    PUT  /gpu    {mode?, models?: {model: choice}, off?: [device id]}

Every reading is THIS computer's: each computer's Settings asks its own API,
and changing it is done on that computer (loopback), like the model helpers.
None of it touches which device reads a command (the phone first, the hub's
reading replacing it) — it only says where this computer's own model calls run.
"""
from __future__ import annotations

import logging
import threading

from flask import jsonify, request

from assistant.gpu import cards as _cards
from assistant.gpu import placement, servers
from assistant.pairing.routes import is_local

logger = logging.getLogger(__name__)

MODE_TEXT = {
    "ollama": "Ollama decides (as before)",
    "cpu": "Keep models off the GPUs (processor only)",
    "auto": "Automatic: the app picks a device per model",
    "manual": "I choose per model",
}


def _err(msg: str, code: int):
    return jsonify({"error": msg, "code": code}), code


def _base() -> str:
    from assistant.config import load_config
    return load_config().ollama.base_url.rstrip("/")


def snapshot() -> dict:
    """What Settings ▸ GPU draws: THIS computer's devices, each with its own
    section, and every model with where it would run now and why."""
    base = _base()
    data = placement.load()
    cards = _cards.read()
    urls = servers.urls(cards) if cards else {}
    off = set(data["off"])
    sizes = placement.sizes(base, urls.values())
    held_by: dict[str, list[str]] = {}
    for c in cards:
        url = urls.get(c["id"])
        if url and servers.up(url):
            for m in placement.holding(url):
                held_by.setdefault(m, []).append(c["id"])
    for m in placement.holding(base):
        held_by.setdefault(m, []).append("ollama")
    cpu = _cards.cpu()
    # what each device's own server would swap out for another model, by device
    swap = {}
    if servers.swaps():
        for m, where in held_by.items():
            for d in where:
                if d != "ollama":
                    swap[d] = swap.get(d, 0) + sizes.get(m, 0) // 2**20
    models = []
    for m, size in sorted(sizes.items()):
        # Reading where it WOULD go must not start a server — that is for a
        # call — so a device's server counts as there; the device list says
        # whether it is running.
        r = (placement.decide(m, base, data=data, cards=cards, urls=urls,
                              ensure=lambda _c, _u: True)
             if cards else placement.route(m, base))
        models.append({"name": m, "size_mib": size // 2**20, "need_mib": placement.need_mib(size),
                       "choice": data["models"].get(m, "auto"), "where": r.where, "why": r.why,
                       "loaded": held_by.get(m, []),
                       "cannot": placement.fits(m, size, cards, cpu, held_by, off, swap)})
    models += _app_rows(data, cards)
    devices = []
    for c in cards:
        url = urls.get(c["id"])
        devices.append({k: c.get(k) for k in (
            "id", "kind", "name", "index", "integrated", "backend", "usable", "why",
            "total_mib", "free_mib", "temp_c", "power_w", "util")}
            | {"on": c["id"] not in off, "server": url,
               "server_up": bool(url) and servers.up(url), "base": bool(c.get("base"))})
    return {
        "kind": _cards.kind(cards),
        "cards": devices,
        "cpu": cpu,
        "mode": data["mode"],
        "modes": [{"id": k, "text": v} for k, v in MODE_TEXT.items()],
        "models": models,
        "base_url": base,
        "split": sum(1 for c in cards if c["kind"] == "nvidia") > 1,
    }


def register(app) -> None:
    @app.get("/gpu")
    def gpu_get():
        return jsonify(snapshot())

    @app.put("/gpu")
    def gpu_put():
        if not is_local():
            return _err("choose the cards on the computer they are in", 403)
        body = request.get_json(silent=True) or {}
        data = placement.load()
        before = dict(data["models"])
        was = (data["mode"], sorted(data["off"]))
        if "mode" in body:
            if body["mode"] not in placement.MODES:
                return _err(f"mode must be one of {', '.join(placement.MODES)}", 400)
            data["mode"] = body["mode"]
        known = {c["id"] for c in _cards.read()}
        if "off" in body:
            off = body["off"]
            if not isinstance(off, list) or not all(isinstance(u, str) for u in off):
                return _err("off is a list of device ids", 400)
            data["off"] = sorted(set(off))
        if "models" in body:
            got = body["models"]
            if not isinstance(got, dict):
                return _err("models is {model: choice}", 400)
            snap = {x["name"]: x for x in snapshot()["models"]}
            for m, choice in got.items():
                if choice not in placement.SPECIAL and choice not in known:
                    return _err(f"{choice!r} is not auto, all, cpu or a connected device", 400)
                # The page greys these out; the server refuses them too, so a
                # stale page or another client cannot pick one either.
                why = (snap.get(placement.name(str(m))) or {}).get("cannot", {}).get(choice)
                if why:
                    return _err(f"{m} won't fit there: {why}", 409)
                data["models"][placement.name(str(m))] = choice
        # snapshot() above may have given a new device its port: keep it.
        data["ports"] = placement.load()["ports"]
        placement.save(data)
        # The app's own parts (Whisper, photos, NMT) load themselves where the
        # page says on their next use; there is no ollama copy to free.
        moved = [m for m, c in data["models"].items()
                 if before.get(m, "auto") != c and m not in placement.APP_JOBS]
        if was != (data["mode"], sorted(data["off"])):
            # A new mode or a card switched off moves every model that is
            # loaded somewhere: "keep off the GPUs" must free the cards now,
            # not when keep_alive runs out.
            moved = None
        if moved != []:
            threading.Thread(target=_free_old, args=(moved,), daemon=True).start()
        return jsonify(snapshot())


def _app_jobs_here() -> list[str]:
    """The parts of the app that run on a GPU without ollama and are in use
    on THIS computer: only those get a row."""
    from assistant.config import load_config
    cfg = load_config()
    here = []
    if cfg.stt_engine == "whisper":
        here.append("app:whisper")
    try:
        from assistant.photos import faces
        if faces.available():
            here.append("app:photos")
    except Exception:
        pass
    if cfg.translate.nmt_dir:
        here.append("app:nmt")
    return here


def _app_rows(data: dict, cards: list[dict]) -> list[dict]:
    """A row per part of the app on Settings ▸ GPU, beside the models: where
    it runs now and why. CUDA libraries only, so only NVIDIA cards fit."""
    from assistant.config import load_config
    cfg = load_config()
    own = {"app:whisper": (cfg.whisper.device, 0),
           "app:photos": (cfg.photos.face_device, int(cfg.photos.gpu_index)),
           "app:nmt": (cfg.translate.nmt_device, int(cfg.translate.nmt_gpu))}
    by_index = {c["index"]: c["id"] for c in cards if c.get("kind") == "nvidia"}
    rows = []
    for key in _app_jobs_here():
        label, need = placement.APP_JOBS[key]
        device, index, why = placement.device_for(key, *own[key], data=data, cards=cards)
        cannot = {"all": "it runs on one device"}
        for c in cards:
            if c.get("kind") != "nvidia":
                cannot[c["id"]] = "it runs on NVIDIA cards only (CUDA)"
            elif c["id"] in data["off"]:
                cannot[c["id"]] = "switched off"
            elif (c.get("free_mib") or 0) < need:
                cannot[c["id"]] = f"needs {need / 1024:.1f} GB, {(c.get('free_mib') or 0) / 1024:.1f} GB free"
        rows.append({"name": key, "label": label, "app": True, "size_mib": need, "need_mib": need,
                     "choice": data["models"].get(key, "auto"),
                     "where": by_index.get(index, "cpu") if device == "cuda" else "cpu",
                     "why": why, "loaded": [], "cannot": cannot})
    return rows


def _free_old(models: list[str] | None) -> None:
    """A model moved to another card is unloaded wherever it no longer
    belongs, so the old copy does not sit in memory beside the new one.
    None = every model loaded anywhere (the mode or the cards changed)."""
    base = _base()
    cards = _cards.read(max_age=0)
    urls = list(servers.urls(cards).values()) if cards else []
    if models is None:
        models = sorted({m for url in [base, *urls] for m in placement.holding(url)})
    for m in models:
        target = placement.route(m, base).url
        for url in [base, *urls]:
            if url != target and m in placement.holding(url):
                servers.unload(url, m)
