"""Where a model's call goes: the person's choices, and the decision.

The store (``MACALENDAR_GPU_PLACEMENT``, else ``~/.assistant_tools/
gpu_placement.json``) is machine-wide — the cards belong to the computer, not
to a user — and holds:

    mode      "auto"    the app picks (DEFAULT)
              "manual"  the person picks per model; one left on "auto" is picked
    models    {model: "auto" | "all" (split) | <device id>}
    off       [device id]  devices nothing may be placed on
    ports     {device id: port}  the port each device's own ollama was given
    measured  {"model@context": MiB}  what a load really took on the cards
    parts     {"server model": {device: MiB}}  the same, card by card: a split's share
              cannot be asked for, and guessing it counts a game as part of the model

The RULES are `protocol.py`'s; this module reads what the computer has now,
asks it, and carries the answer out: lets a model go, sends the call to the
right server, and refuses (`GpuUnavailableError`, with the reason) when no
card has room. Nothing is run on the processor (Gil, 2026-12-21). The two old
modes, "Ollama decides" and "keep off the GPUs", are read as automatic.

``MACALENDAR_GPU_PASSTHROUGH=1`` sends every call to the ordinary ollama
untouched. The test suite sets it: a suite must not depend on this
computer's cards.
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from assistant.gpu import protocol

logger = logging.getLogger(__name__)

MODES = ("auto", "manual")
SPECIAL = ("auto", "all")
#: internal: every call to the ordinary ollama, untouched
PASSTHROUGH = "ollama"
#: a reading of the cards this old is good enough to place a call by
CARDS_AGE_S = 2.0
#: how long a model let go is given to leave the card
LEAVE_S = 12.0
CACHE_S = 3.0
#: a failed read of the ordinary ollama's model list is asked again this soon
FAILED_TAGS_S = 5.0
#: backends the ORDINARY ollama drives itself, so it can put a model on such
#: a card whatever this page says: an integrated GPU (ollama drops one unless
#: told to keep it) and a Vulkan-only device are out of its reach.
REACHED = ("cuda", "rocm", "metal")


def reached(card: dict) -> bool:
    """True when the ordinary ollama can put a model on ``card``."""
    if card.get("base"):
        return True
    if card.get("integrated"):
        return False
    return (card.get("backend") or ("cuda" if card.get("kind") == "nvidia" else "")) in REACHED


def path() -> pathlib.Path:
    return pathlib.Path(os.environ.get("MACALENDAR_GPU_PLACEMENT")
                        or pathlib.Path.home() / ".assistant_tools" / "gpu_placement.json")


def _empty() -> dict:
    return {"mode": "auto", "models": {}, "off": [], "ports": {}, "measured": {}, "parts": {}}


def passthrough() -> bool:
    return os.environ.get("MACALENDAR_GPU_PASSTHROUGH") == "1"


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
    # A hand-edited or half-written store must not stop a model call: every
    # call reads it (lanes, decide), so anything malformed is the default.
    try:
        if raw.get("mode") in MODES:
            data["mode"] = raw["mode"]
        data["models"] = {str(k): str(v) for k, v in (raw.get("models") or {}).items()}
        data["off"] = [str(u) for u in (raw.get("off") or [])]
        data["ports"] = {str(k): int(v) for k, v in (raw.get("ports") or {}).items()}
        data["measured"] = {str(k): int(v) for k, v in (raw.get("measured") or {}).items()}
        data["parts"] = {str(k): {str(i): int(m) for i, m in v.items()} for k, v in (raw.get("parts") or {}).items()}
    except (AttributeError, TypeError, ValueError):
        logger.warning("%s is malformed; using the defaults", p)
        data = _empty()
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


@dataclass
class Route:
    url: str
    where: str                     # "all" | a device id | "none" | "ollama" (passthrough)
    why: str
    options: dict = field(default_factory=dict)
    plan: protocol.Plan | None = None


_tags: dict = {}
_ps: dict = {}


def sizes(base_url: str, others=()) -> dict[str, int]:
    """{model: file size in bytes}, cached: from the ordinary ollama, or —
    when it is not running — from any card's server, which reads the same
    model folder (found 2026-12-19: with the ordinary one stopped, every
    size read as unknown)."""
    at, got = _tags.get(base_url, (0.0, {}))
    if time.time() - at < 30:
        return got
    import requests
    for url in dict.fromkeys([base_url, *others]):
        try:
            got = {name(m["name"]): int(m.get("size") or 0)
                   for m in requests.get(f"{url}/api/tags", timeout=2).json().get("models", [])}
        except Exception:
            continue
        _tags[base_url] = (time.time(), got)
        return got
    # Keep what was known, and ask again in a few seconds rather than 30.
    _tags[base_url] = (time.time() - 30 + FAILED_TAGS_S, got)
    return got


def holding(url: str) -> set[str]:
    at, got = _ps.get(url, (0.0, set()))
    if time.time() - at < CACHE_S:
        return got
    from assistant.gpu import servers
    got = {name(m.get("name", "")) for m in servers.loaded(url)}
    _ps[url] = (time.time(), got)
    return got


# ------------------------------------------------------------- how much a model needs
_info: dict[str, dict] = {}


def _cfg():
    from assistant.config import load_config
    return load_config()


def context_for(model: str, cfg=None) -> int:
    """The one context size ``model`` is used with, whoever calls it."""
    cfg = cfg or _cfg()
    m = name(model)
    if m == name(cfg.ollama.model):
        return int(cfg.ollama.num_ctx)
    sizes_ = {name(k): int(v) for k, v in cfg.gpu.contexts.items()}
    return sizes_.get(m, protocol.DEFAULT_CONTEXT)


def _describe(model: str, urls_) -> dict:
    """A model's own description, for its context memory. Read once."""
    if model in _info:
        return _info[model]
    import requests
    for url in dict.fromkeys(urls_):
        try:
            got = requests.post(f"{url}/api/show", json={"model": model}, timeout=3).json().get("model_info")
        except Exception:
            continue
        if isinstance(got, dict):
            _info[model] = got
            return got
    return {}


def need_of(model: str, size: int, data: dict, urls_, cfg=None) -> int:
    """MiB ``model`` needs on the cards: what loading it was seen to take,
    else worked out from its file and its context. 0 when its size is unknown."""
    if not size:
        return 0
    ctx = context_for(model, cfg)
    seen = data.get("measured", {}).get(f"{name(model)}@{ctx}", 0)
    return seen or protocol.need_mib(size, _describe(name(model), urls_), ctx)


# ------------------------------------------------------------- what the computer has now
#: less than this on a card is not a part of the model
PART_MIB = 200


def _held(base_url: str, urls_: dict[str, str], cards: list[dict]) -> list[protocol.Held]:
    from assistant.gpu import servers
    base_card = next((c["id"] for c in cards if c.get("base")), "all")
    parts, there = load()["parts"], {c["id"] for c in cards}
    out = []
    for url, where in {base_url: base_card, **{u: i for i, u in urls_.items() if u != base_url}}.items():
        for m in servers.loaded(url) if url == base_url or servers.up(url) else []:
            n = name(m.get("name", ""))
            out.append(protocol.Held(n, url, where, str(m.get("expires_at") or ""),
                                     tuple((i, v) for i, v in parts.get(f"{url} {n}", {}).items() if i in there)))
    return out


def _floors(cards: list[dict]) -> tuple[dict[str, int], dict[str, str]]:
    """({device: MiB kept free}, {device: the game on it}), by the guard's rules."""
    from assistant.gpu import guard
    lim = guard.Limits.from_env()
    seen = None
    if any(c.get("kind") == "nvidia" for c in cards):
        try:
            seen = guard.read(lim=lim)
        except Exception:  # noqa: BLE001 - no NVML: the margins still hold, a game is not seen
            logger.debug("no NVML reading", exc_info=True)
    floor, games = {}, {}
    for c in cards:
        i = c.get("index")
        nvidia = c.get("kind") == "nvidia" and seen is not None and i in seen.cards
        floor[c["id"]] = guard.floor_mib(seen, i, lim) if nvidia else (
            lim.margin_mib + (lim.desktop_mib if c.get("display") else 0))
        if nvidia and seen.games.get(i):
            games[c["id"]] = guard.playing(seen, i)
    return floor, games


def world(base_url: str, *, data: dict | None = None, max_age: float = CARDS_AGE_S,
          cfg=None) -> tuple[protocol.World, dict[str, str]]:
    """(this computer now, {device id: its ollama's URL}). A device with no
    server of its own (the app may not start one) uses the ordinary ollama."""
    from assistant.gpu import cards as _cards
    from assistant.gpu import servers
    cfg = cfg or _cfg()
    data = data if data is not None else load()
    cards = _cards.read(max_age)
    urls_ = servers.urls(cards)
    if not urls_:
        urls_ = {c["id"]: base_url for c in cards if not c.get("base") and not c.get("integrated")}
    known = sizes(base_url, urls_.values())
    floor, games = _floors(cards)
    every = [base_url, *urls_.values()]
    return protocol.World(
        cards=cards, floor=floor, games=games, held=_held(base_url, urls_, cards), off=set(data["off"]),
        reached=reached, served=set(urls_), command=name(cfg.ollama.model),
        need=lambda m: need_of(m, known.get(name(m), 0), data, every, cfg)), urls_


def decide(model: str, base_url: str, *, data: dict | None = None, seen=None, ensure=None) -> Route:
    """Where ``model`` would run now, changing nothing. ``seen`` is a
    ``world()`` already read; ``ensure`` starts a device's server (a page that
    only asks passes one that says yes)."""
    if passthrough():
        return Route(base_url, PASSTHROUGH, "Ollama decides")
    from assistant.gpu import servers
    data = data if data is not None else load()
    w, urls_ = seen or world(base_url, data=data)
    m = name(model)
    if not w.need(m) and w.cards:
        # not installed, or no ollama to ask: its own answer says it best
        return Route(base_url, PASSTHROUGH, "its size isn't known")
    p = protocol.plan(w, m, data["models"].get(m, "auto") if data["mode"] == "manual" else "auto")
    if p.where == "none":
        return Route(base_url, "none", p.why, plan=p)
    ensure = ensure or servers.ensure
    card = next((c for c in w.cards if c["id"] == p.where), None)
    if card is None:                                              # split: a server that spreads
        both = {h.url for h in w.held if h.model == m and h.where == "all"}
        url = next(iter(both), "") or urls_.get(servers.SPLIT, base_url)
        if url != base_url and not ensure(servers.split_card(w.cards) or {}, url):
            url = base_url
        return Route(url, "all", p.why, {"num_gpu": ALL_LAYERS}, p)
    if card.get("base"):
        return Route(base_url, p.where, p.why, plan=p)
    options = {} if card.get("integrated") else {"num_gpu": ALL_LAYERS}
    url = urls_.get(p.where, base_url)
    if url == base_url or ensure(card, url):
        return Route(url, p.where, p.why, options, p)
    # that card's server will not start: another card, by the same rules
    rest = replace(w, served=w.served - {p.where}, held=[h for h in w.held if h.where != p.where])
    if any(c["id"] in rest.served and c["id"] not in w.off for c in w.cards):
        other = decide(model, base_url, data=data, seen=(rest, urls_), ensure=ensure)
        if other.where != "none":
            return other
    if any(c["id"] in w.off for c in w.cards if reached(c)):
        return Route(base_url, "none", f"{card['name']}'s server isn't answering", plan=p)
    return Route(base_url, p.where, f"{card['name']}'s own server isn't answering: the ordinary ollama",
                 options, p)


def cannot(w: protocol.World, model: str) -> dict[str, str]:
    """{device id | "all": why it could NEVER take this model as things are},
    counting what is loaded as room, since it would be let go. Settings greys
    these out so a person cannot pick one."""
    need, no = w.need(name(model)), {}
    free = {c["id"]: c.get("free_mib") or 0 for c in w.cards}
    for h in w.held:
        free = protocol._freed(w, free, h)
    for c in w.cards:
        i, room = c["id"], free[c["id"]] - w.floor.get(c["id"], 0)
        if not c.get("usable", True):
            no[i] = c.get("why") or "can't be used here"
        elif not c.get("base") and need > room:
            no[i] = f"needs {protocol.gb(need)}, {protocol.gb(room)} to spare"
    if len(protocol._split_cards(w)) < 2:
        no["all"] = "needs two or more cards"
    elif any(c["id"] in w.off for c in w.cards if w.reached(c)):
        no["all"] = "a card it would use is switched off"
    elif not protocol.split_shares(w, need, free):
        no["all"] = f"needs {protocol.gb(need)} with room for its part on every card"
    return no


# ------------------------------------------------------------- carrying it out
#: "every layer on the GPU": Ollama then fails to load rather than quietly
#: putting the rest on the processor
ALL_LAYERS = 999


def forget() -> None:
    """What was read a moment ago is no longer so (a model came or went)."""
    from assistant.gpu import cards as _cards
    _ps.clear()
    _cards.forget()


def let_go(held, base_url: str) -> None:
    """Unload models and wait until the cards show it."""
    from assistant.gpu import servers
    for h in held:
        logger.info("letting go of %s (%s)", h.model, h.where)
        servers.unload(h.url, h.model, lanes=lanes(Route(h.url, h.where, "")))
    end = time.time() + LEAVE_S
    while held and time.time() < end:
        if not any(name(m.get("name", "")) == h.model for h in held for m in servers.loaded(h.url)):
            break
        time.sleep(0.25)
    if held:
        time.sleep(0.5)                       # the driver frees it a moment after ollama says so
    forget()


def route(model: str, base_url: str) -> Route:
    """Where this call goes NOW, with room made for it. Raises
    ``GpuUnavailableError`` when no card can take it."""
    from assistant.exceptions import GpuUnavailableError
    for _ in range(3):
        r = decide(model, base_url)
        if r.where == "none":
            # what has to leave anyway (a game came, a card was switched off) goes
            # first: until it has, the room it gives back is only an estimate
            w, _urls = world(base_url)
            leaving = [h for h in w.held if protocol.unsafe(w, h)]
            if leaving:
                let_go(leaving, base_url)
                continue
            raise GpuUnavailableError(f"No graphics card can take the model now: {r.why}")
        if not (r.plan and r.plan.evict):
            break
        # What a model gives back was only worked out: decide again on what
        # the cards show once it has gone.
        let_go(r.plan.evict, base_url)
    if r.where == "none":
        raise GpuUnavailableError(f"No graphics card can take the model now: {r.why}")
    return r


def coming(model: str, base_url: str) -> str:
    """What a call to ``model`` will do first, as a person is told it, or ""
    when it is loaded and answers at once."""
    try:
        r = decide(model, base_url, ensure=lambda _c, _u: True)
    except Exception:  # noqa: BLE001 - only words
        return ""
    if r.where in (PASSTHROUGH, "none") or not r.plan or name(model) in holding(r.url):
        return ""
    gone = ", ".join(h.model for h in r.plan.evict if h.model != name(model))
    where = "split over the graphics cards" if r.where == "all" else "onto a graphics card"
    return (f"Making room (letting go of {gone}), then loading" if gone else "Loading") + f" {name(model)} {where}"


def blocked(model: str, base_url: str) -> str:
    """Why ``model`` cannot run now, or "". Asks; changes nothing."""
    try:
        r = decide(model, base_url, ensure=lambda _c, _u: True)
    except Exception:  # noqa: BLE001
        logger.warning("could not read where %s would run", model, exc_info=True)
        return ""
    return r.why if r.where == "none" else ""


def apply(r: Route, payload: dict) -> dict:
    """The payload as it is sent: every layer on the GPU, the model's one
    context size (a caller's own would reload the model, or take more memory
    than was counted), and how long it stays loaded."""
    if r.where == PASSTHROUGH:
        return payload
    out = dict(payload)
    options = {**(payload.get("options") or {}), **r.options}
    if "messages" in payload or "prompt" in payload or "num_ctx" in options:
        cfg = _cfg()
        model = str(payload.get("model") or "")
        options["num_ctx"] = context_for(model, cfg)
        if payload.get("keep_alive") != 0:
            out["keep_alive"] = (cfg.ollama.keep_alive if name(model) == name(cfg.ollama.model)
                                 else cfg.gpu.keep_loaded)
    out["options"] = options
    return out


def _free_now() -> dict[str, int]:
    from assistant.gpu import cards as _cards
    return {c["id"]: c.get("free_mib") or 0 for c in _cards.read(0) if not c.get("integrated") and not c.get("base")}


def before(model: str, r: Route) -> dict[str, int] | None:
    """Free memory on each card just before a call that will LOAD the model,
    to see what it takes; None when it is loaded already."""
    if r.where == PASSTHROUGH or name(model) in holding(r.url):
        return None
    return _free_now()


def refused(model: str) -> None:
    """A load failed for want of memory: the model needs more than was thought.
    Counted a tenth bigger, within reason; the next load that works puts the
    real figure back."""
    m = name(model)
    data, key = load(), f"{m}@{context_for(m)}"
    size = next((s[m] for _at, s in _tags.values() if m in s), 0)
    if size:
        guess = protocol.need_mib(size, _info.get(m), context_for(m))
        data["measured"][key] = int(min(1.25 * guess, 1.1 * max(guess, data["measured"].get(key, 0))))
        save(data)
    forget()


def after(model: str, r: Route, free: dict[str, int] | None) -> None:
    """After a load: remember what it took, and refuse a model that landed
    partly on the processor (it is let go, and counted as bigger next time)."""
    if free is None:
        return
    forget()
    try:
        from assistant.gpu import servers
        m, now = name(model), _free_now()
        each = {i: free[i] - now[i] for i in now if i in free}
        took = sum(each.values())
        data = load()
        size = sizes(r.url).get(m, 0)
        guess = protocol.need_mib(size, _info.get(m), context_for(m)) if size else 0
        shown = next((x for x in servers.loaded(r.url) if name(x.get("name", "")) == m), {})
        key = f"{m}@{context_for(m)}"
        if shown and (shown.get("size_vram") or 0) < 0.98 * (shown.get("size") or 0):
            logger.warning("%s did not fit on the cards: letting it go", m)
            data["measured"][key] = int(max(guess, data["measured"].get(key, 0)) * 1.15)
            save(data)
            servers.unload(r.url, m, lanes=[])
        elif guess and 0.6 * guess <= took <= 1.5 * guess:        # else something else moved too
            data["measured"][key] = took
            data["parts"][f"{r.url} {m}"] = {i: v for i, v in each.items() if v >= PART_MIB}
            save(data)
    except Exception:  # noqa: BLE001 - a measurement never costs an answer
        logger.debug("could not measure %s", model, exc_info=True)


def lanes(r: Route, cards: list[dict] | None = None) -> list[str]:
    """The queues a call on route ``r`` waits in (``model_protocol.hold``).

    A device's OWN server is its own lane: calls on two different cards run
    side by side. The ORDINARY ollama is the main lane, plus every card it
    can put a model on (the CUDA and ROCm ones; an Apple chip is its own) —
    a model it runs may be split across them, so it waits for and holds each
    (Gil, 2026-12-15: "if a model is split across two gpu's then one queue for
    it"). Untouched calls (passthrough) all go to the one server: one queue."""
    from assistant.model_protocol import MAIN_LANE
    if r.where in ("none", PASSTHROUGH) and passthrough():
        return [MAIN_LANE]
    if cards is None and r.where not in ("ollama", "all"):
        from assistant.gpu import cards as _cards
        cards = _cards.read()
    # A device's own server is its own lane; an Apple chip is the ordinary
    # ollama's own GPU, so a call there queues with everything else on it.
    if r.where not in ("ollama", "all") and not any(
            c["id"] == r.where and c.get("base") for c in (cards or [])):
        return [r.where]
    if cards is None:
        from assistant.gpu import cards as _cards
        cards = _cards.read()
    return [MAIN_LANE] + sorted(c["id"] for c in cards
                                if c.get("backend") in ("cuda", "rocm", "metal"))


def spare(base_url: str, r: Route) -> Route | None:
    """A device server that is ALREADY running and allowed, for a call the
    ordinary ollama refused because it is not running — the same model
    folder, so it can serve any model. None when none is up."""
    try:
        data = load()
        if passthrough():
            return None
        from assistant.gpu import cards as _cards
        from assistant.gpu import servers
        found = _cards.read()
        urls = servers.urls(found)
        for c in found:
            url = urls.get(c["id"])
            if url and c["id"] not in data["off"] and c.get("usable", True) \
                    and not c.get("base") and servers.up(url):
                return Route(url, c["id"], f"the ordinary ollama isn't running, so {c['name']}",
                             r.options)
    except Exception:
        logger.debug("no spare server", exc_info=True)
    return None


#: The parts of the app that run on a GPU without ollama, through CUDA
#: libraries of their own (Gil, 2026-12-19: "the gpu in settings should apply
#: everywhere"). Their key is their row on Settings ▸ GPU and their choice in
#: manual mode; the MiB is roughly what each needs on a card.
APP_JOBS = {
    "app:whisper": ("Speech to text (Whisper)", 1024),
    "app:photos": ("Photos: faces, search and objects", 1024),
    "app:nmt": ("Translation engine (NMT)", 2048),
}


def device_for(job: str, configured: str, index: int = 0, *, data: dict | None = None,
               cards: list[dict] | None = None,
               ram: Callable[[], int | None] | None = None) -> tuple[str, int, str]:
    """(device, CUDA ordinal, why) for one of APP_JOBS, on THIS computer.

    - Passthrough: the job's own config.yaml. (These are small models of the
      app's own, not language models: the processor is allowed for them.)
    - Automatic: a job configured for the processor stays there (whisper
      runs int8 on it on purpose). One configured for a card goes, in order
      (Gil, 2026-12-20: "only use what the dp is connected to ... otherwise
      cpu is preferred, otherwise gpu"):
        1. the card the screen is plugged into, when it can run the job and
           has room;
        2. the processor, when the computer's RAM has room for it;
        3. another allowed card with room, the roomiest;
        4. the processor anyway.
      Never a card switched off. A screen on a card these libraries can't
      drive (an AMD or Intel GPU, the processor's own graphics) is step 2.
    - Manual: the device the person chose for the job's row; "auto" as above.

    These libraries speak CUDA only, so only NVIDIA cards can be chosen. The
    ordinal is the card's nvidia-smi index, which is CUDA's numbering once
    CUDA_DEVICE_ORDER=PCI_BUS_ID (set below, before any library starts CUDA)."""
    os.environ.setdefault("CUDA_DEVICE_ORDER", "PCI_BUS_ID")
    try:
        data = data if data is not None else load()
        mode = data["mode"]
        if passthrough():
            return configured, index if configured != "cpu" else 0, "its own setting"
        if cards is None:
            from assistant.gpu import cards as _cards
            cards = _cards.read()
        need = APP_JOBS.get(job, ("", 1024))[1]
        cuda = [c for c in cards if c.get("kind") == "nvidia" and c.get("usable", True)
                and c["id"] not in data["off"]]
        choice = data["models"].get(job, "auto") if mode == "manual" else "auto"
        if choice == "cpu":
            return "cpu", 0, "you chose the processor"
        chosen = next((c for c in cuda if c["id"] == choice), None)
        if chosen:
            return "cuda", int(chosen["index"]), f"you chose {chosen['name']}"
        if choice == "auto" and configured == "cpu":
            return "cpu", 0, "set to the processor"
        roomy = sorted((c for c in cuda if (c.get("free_mib") or 0) >= need),
                       key=lambda c: c.get("free_mib") or 0, reverse=True)
        screen = next((c for c in roomy if c.get("display")), None)
        if screen:
            return "cuda", int(screen["index"]), f"{screen['name']} is the card your screen is on"
        if ram is None:
            from assistant.gpu import cards as _cards
            ram = _cards.ram_available_mib
        free = ram()
        if free is None or free >= need:
            return "cpu", 0, "the processor, before a card the screen isn't on"
        if roomy:
            return "cuda", int(roomy[0]["index"]), \
                f"{roomy[0]['name']}: the processor's memory is too full"
        return "cpu", 0, "no card you allow has room"
    except Exception:
        logger.warning("GPU placement failed for %s; using its own setting", job, exc_info=True)
        return configured, index, "placement failed"
