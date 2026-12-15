"""Where a model's call goes: the person's choices, and the decision.

The store (``MACALENDAR_GPU_PLACEMENT``, else ``~/.assistant_tools/
gpu_placement.json``) is machine-wide — the cards belong to the computer, not
to a user — and holds:

    mode    "ollama"  the ordinary ollama decides, as before (DEFAULT)
            "cpu"     keep every model off the cards (Gil, 2026-12-15: "keep
                      off the gpu's ... im using it for other things now")
            "auto"    the app picks a card per model
            "manual"  the person picks per model; one left on "auto" is picked
    models  {model: "auto" | "all" | "cpu" | <device id>}   (manual mode)
    off     [device id]  devices nothing may be placed on
    ports   {device id: port}  the port each device's own ollama was given

"auto" for one model, in order: the card already holding it (no reload); the
allowed card with the most free memory that fits it; ALL cards, split, when it
fits on none alone but on them together (Gil: "split when needed"); else the
ordinary ollama's own choice. The ordinary ollama can see every card, so with
a card switched off a split would reach it: the CPU is used instead.

Every failure falls back to ``base_url`` unchanged — a slow command is better
than none — and the decision says why, for the Settings page.
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import threading
import time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

MODES = ("ollama", "cpu", "auto", "manual")
SPECIAL = ("auto", "all", "cpu")
#: room a model needs beyond its file: the KV cache at the app's context and
#: the compute buffers. Deliberately generous — a wrong "fits" loads half the
#: model on the CPU, a wrong "doesn't fit" only picks another card.
HEADROOM = 0.15
COMPUTE_MIB = 1024
CACHE_S = 3.0


def path() -> pathlib.Path:
    return pathlib.Path(os.environ.get("MACALENDAR_GPU_PLACEMENT")
                        or pathlib.Path.home() / ".assistant_tools" / "gpu_placement.json")


def _empty() -> dict:
    return {"mode": "ollama", "models": {}, "off": [], "ports": {}}


_store: dict = {"key": None, "data": None}
_lock = threading.Lock()


def load() -> dict:
    p = path()
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return _empty()
    with _lock:
        if _store["key"] == key and _store["data"] is not None:
            return json.loads(json.dumps(_store["data"]))
    try:
        raw = json.loads(p.read_text())
    except (OSError, ValueError):
        return _empty()
    data = _empty()
    if raw.get("mode") in MODES:
        data["mode"] = raw["mode"]
    data["models"] = {str(k): str(v) for k, v in (raw.get("models") or {}).items()}
    data["off"] = [str(u) for u in (raw.get("off") or [])]
    data["ports"] = {str(k): int(v) for k, v in (raw.get("ports") or {}).items()}
    with _lock:
        _store.update(key=key, data=data)
    return json.loads(json.dumps(data))


def save(data: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
    os.replace(tmp, p)
    with _lock:
        _store.update(key=None, data=None)


def name(model: str) -> str:
    """One spelling per model: ollama answers to "x" and "x:latest" alike."""
    return model[:-7] if model.endswith(":latest") else model


def need_mib(size_bytes: int) -> int:
    mib = size_bytes / 2**20
    return int(mib * (1 + HEADROOM) + COMPUTE_MIB)


@dataclass
class Route:
    url: str
    where: str                     # "ollama" | "cpu" | "all" | a device id
    why: str
    options: dict = field(default_factory=dict)


_tags: dict = {}
_ps: dict = {}


def sizes(base_url: str) -> dict[str, int]:
    """{model: file size in bytes}, from the ordinary ollama, cached."""
    at, got = _tags.get(base_url, (0.0, {}))
    if time.time() - at < 30:
        return got
    import requests
    try:
        got = {name(m["name"]): int(m.get("size") or 0)
               for m in requests.get(f"{base_url}/api/tags", timeout=2).json().get("models", [])}
    except Exception:
        pass
    _tags[base_url] = (time.time(), got)
    return got


def holding(url: str) -> set[str]:
    at, got = _ps.get(url, (0.0, set()))
    if time.time() - at < CACHE_S:
        return got
    from assistant.gpu import servers
    got = {name(m.get("name", "")) for m in servers.loaded(url)}
    _ps[url] = (time.time(), got)
    return got


def decide(model: str, base_url: str, *, data: dict | None = None,
           cards: list[dict] | None = None, urls: dict[str, str] | None = None,
           held: dict[str, set[str]] | None = None, size: int | None = None,
           ensure=None) -> Route:
    """Where ``model`` runs now, on THIS computer. Everything after
    ``base_url`` is for tests; the app passes none of it and reads live.

    Devices are any kind cards.py finds: a discrete card, an integrated GPU,
    an Apple chip (``base``: the ordinary ollama's own, chosen, never
    pinned). Automatic, in order: the device already holding the model; the
    discrete card with the most room that fits it; all the ordinary ollama's
    cards together (a split) when no discrete card is switched off; an
    integrated GPU or Apple chip that fits; else the processor (or, with
    nothing switched off, Ollama's own choice)."""
    data = data if data is not None else load()
    mode = data["mode"]
    if mode == "ollama":
        return Route(base_url, "ollama", "Ollama decides")
    if mode == "cpu":
        return Route(base_url, "cpu", "kept off the GPUs", {"num_gpu": 0})
    from assistant.gpu import cards as _cards
    from assistant.gpu import servers
    cards = _cards.read() if cards is None else cards
    if not cards:
        return Route(base_url, "ollama", "no GPU to choose from")
    urls = servers.urls(cards) if urls is None else urls
    ensure = ensure or (lambda card, url: servers.ensure(card, url))
    m = name(model)
    off = set(data["off"])
    by_id = {c["id"]: c for c in cards}
    allowed = [c for c in cards if c["id"] not in off and c.get("usable", True)
               and (c.get("base") or c["id"] in urls)]

    def on(card: dict, why: str) -> Route | None:
        if card.get("base"):
            return Route(base_url, card["id"], why)
        url = urls[card["id"]]
        return Route(url, card["id"], why) if ensure(card, url) else None

    choice = data["models"].get(m, "auto") if mode == "manual" else "auto"
    lead = ""
    if choice == "cpu":
        return Route(base_url, "cpu", "you chose the processor", {"num_gpu": 0})
    if choice == "all":
        return Route(base_url, "all", "you chose all cards")
    if choice not in SPECIAL:
        card = by_id.get(choice)
        if card and card in allowed:
            got = on(card, f"you chose {card['name']}")
            if got:
                return got
            lead = f"{card['name']}'s server isn't answering, so "
        elif card and not card.get("usable", True):
            lead = f"{card['name']} can't be used here ({card.get('why')}), so "
        elif card:
            lead = f"{card['name']} is switched off, so "
        else:
            lead = "the device you chose isn't connected, so "

    held = held if held is not None else {
        **{urls[c["id"]]: holding(urls[c["id"]]) for c in allowed if not c.get("base")},
        base_url: holding(base_url)}
    for c in allowed:
        if not c.get("base") and m in held.get(urls[c["id"]], set()):
            got = on(c, lead + f"already loaded on {c['name']}")
            if got:
                return got
    if m in held.get(base_url, set()) and not off:
        return Route(base_url, "ollama", lead + "already loaded by the ordinary ollama")

    need = need_mib(size if size is not None else sizes(base_url).get(m, 0))
    room = lambda c: c.get("free_mib") or 0          # noqa: E731
    discrete = [c for c in allowed if not c.get("integrated")]
    shared = [c for c in allowed if c.get("integrated")]
    for c in sorted((c for c in discrete if room(c) >= need), key=room, reverse=True):
        got = on(c, lead + f"{c['name']} has the most room ({room(c) // 1024} GB free)")
        if got:
            return got
    # The ordinary ollama sees every card it was started with, so a split
    # would reach one switched off: then it is not offered.
    cards_off = any(c["id"] in off for c in cards if not c.get("integrated"))
    nvidia = [c for c in cards if c["kind"] == "nvidia"]
    if len(nvidia) > 1 and not cards_off and sum(room(c) for c in nvidia) >= need:
        return Route(base_url, "all", lead + "too big for one card: split across all of them")
    for c in sorted((c for c in shared if room(c) >= need), key=room, reverse=True):
        got = on(c, lead + f"no card has room, so {c['name']} (it shares the computer's memory)")
        if got:
            return got
    if off:
        return Route(base_url, "cpu", lead + "it fits on no GPU you allow", {"num_gpu": 0})
    return Route(base_url, "ollama", lead + "it fits on no GPU: Ollama decides")


def fits(model: str, size: int, cards: list[dict], cpu: dict,
         held_by: dict[str, list[str]] | None = None) -> dict[str, str]:
    """{device id | "cpu" | "all": why it CANNOT take this model} — absent
    means it can. A device already holding the model can, whatever its free
    memory says (that memory is the model). Settings greys the rest out so
    a person cannot pick a device the model will not fit on."""
    m = name(model)
    need = need_mib(size)
    there = set((held_by or {}).get(m, []))
    gb = lambda mib: f"{mib / 1024:.1f} GB"          # noqa: E731
    no = {}
    for c in cards:
        free = c.get("free_mib")
        if c["id"] in there:
            continue
        if not c.get("usable", True):
            no[c["id"]] = c.get("why") or "can't be used here"
        elif free is not None and free < need:
            no[c["id"]] = f"needs {gb(need)}, {gb(free)} free"
    free = cpu.get("free_mib")
    if free is not None and free < need:
        no["cpu"] = f"needs {gb(need)} of memory, {gb(free)} free"
    nvidia = [c for c in cards if c["kind"] == "nvidia"]
    together = sum(c.get("free_mib") or 0 for c in nvidia)
    if len(nvidia) < 2:
        no["all"] = "needs two or more cards"
    elif together < need and "ollama" not in there:
        no["all"] = f"needs {gb(need)}, {gb(together)} free on all cards together"
    return no


def lanes(r: Route, cards: list[dict] | None = None) -> list[str]:
    """The queues a call on route ``r`` waits in (``model_protocol.hold``).

    A device's OWN server is its own lane: calls on two different cards run
    side by side. The ORDINARY ollama is the main lane, plus every card it
    can put a model on (the CUDA and ROCm ones; an Apple chip is its own) —
    a model it runs may be split across them, so it waits for and holds each
    (Gil, 2026-12-15: "if a model is split across two gpu's then one queue for
    it"). Off the GPUs it uses no card: the main lane only. "Ollama decides"
    sends everything to the one server, so everything is in one queue, as
    before Settings ▸ GPU existed."""
    from assistant.model_protocol import MAIN_LANE
    if r.where == "cpu" or r.where == "ollama" and load()["mode"] == "ollama":
        return [MAIN_LANE]
    if r.where not in ("ollama", "all") and not any(
            c["id"] == r.where and c.get("base") for c in (cards or [])):
        return [r.where]
    if cards is None:
        from assistant.gpu import cards as _cards
        cards = _cards.read()
    return [MAIN_LANE] + sorted(c["id"] for c in cards
                                if c.get("backend") in ("cuda", "rocm", "metal"))


def route(model: str, base_url: str) -> Route:
    """``decide``, never raising: any failure is the ordinary ollama."""
    try:
        return decide(model, base_url)
    except Exception:
        logger.warning("GPU placement failed for %s; using the ordinary ollama", model,
                       exc_info=True)
        return Route(base_url, "ollama", "placement failed")


def apply(r: Route, payload: dict) -> dict:
    """The payload with the route's options merged into its own."""
    if not r.options:
        return payload
    return dict(payload, options={**(payload.get("options") or {}), **r.options})
