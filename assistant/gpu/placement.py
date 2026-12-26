"""Where a model's call goes: the person's choices, and the decision.

The store (``MACALENDAR_GPU_PLACEMENT``, else ``~/.assistant_tools/
gpu_placement.json``) is machine-wide — the cards belong to the computer, not
to a user — and holds:

    mode      "auto"    the app picks (DEFAULT)
              "manual"  the person picks per model; one left on "auto" is picked
    models    {model: "auto" | "all" (split) | <device id>}
    off       [device id]  devices nothing may be placed on
    measured  {"model@context": MiB}  what a load really took on the cards
                                      ("model@context/split" when split)
    placed    {model: "all" | device id}  where each was last sent: a call has to
              say the same again, or the server loads the model anew

The RULES are `protocol.py`'s; this module reads what the computer has now,
asks it, and carries the answer out: lets a model go, adds
to the call which card it is for (`server.py`), and refuses (`GpuUnavailableError`, with the reason) when no
card has room. Nothing is run on the processor (Gil, 2026-12-21). The two old
modes, "untouched" and "keep off the GPUs", are read as automatic.

``MACALENDAR_GPU_PASSTHROUGH=1`` leaves every call untouched. The test suite sets it: a suite must not depend on this
computer's cards.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import pathlib
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.gpu import protocol, server
from assistant.gpu.server import the_server

logger = logging.getLogger(__name__)

MODES = ("auto", "manual")
SPECIAL = ("auto", "all")
#: internal: the call is sent untouched
PASSTHROUGH = "ollama"
#: a reading of the cards this old is good enough to place a call by
CARDS_AGE_S = 2.0
#: how long a model let go is given to leave the card
LEAVE_S = 12.0
CACHE_S = 3.0
#: a failed read of the server's model list is asked again this soon
FAILED_TAGS_S = 5.0
def path() -> pathlib.Path:
    return pathlib.Path(os.environ.get("MACALENDAR_GPU_PLACEMENT")
                        or pathlib.Path.home() / ".assistant_tools" / "gpu_placement.json")


def _empty() -> dict:
    return {"mode": "auto", "models": {}, "off": [], "measured": {}, "placed": {}}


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
        data["measured"] = {str(k): int(v) for k, v in (raw.get("measured") or {}).items()}
        data["placed"] = {str(k): str(v) for k, v in (raw.get("placed") or {}).items()}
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


def sizes(base_url: str) -> dict[str, int]:
    """{model: file size in bytes}, cached."""
    at, got = _tags.get(base_url, (0.0, {}))
    if time.time() - at < 30:
        return got
    try:
        got = {name(m["name"]): int(m.get("size") or 0) for m in the_server().installed(base_url)}
        _tags[base_url] = (time.time(), got)
    except Exception:  # noqa: BLE001 - keep what was known, and ask again soon
        _tags[base_url] = (time.time() - 30 + FAILED_TAGS_S, got)
    return got


def holding(url: str) -> set[str]:
    at, got = _ps.get(url, (0.0, set()))
    if time.time() - at < CACHE_S:
        return got
    got = {name(m.get("name", "")) for m in the_server().loaded(url)}
    _ps[url] = (time.time(), got)
    return got


# ------------------------------------------------------------- how much a model needs
_info: dict[str, tuple[dict, str]] = {}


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


def _key(model: str, where: str = "", cfg=None) -> str:
    """What a measurement is kept under. A split takes more than one card does."""
    return f"{name(model)}@{context_for(model, cfg)}" + ("/split" if where == "all" else "")


def _describe(base_url: str, model: str) -> tuple[dict, str]:
    """(a model's own description, its weights file). Read once."""
    if model not in _info:
        try:
            _info[model] = the_server().describe(base_url, model)
        except Exception:  # noqa: BLE001 - asked again next time
            return {}, ""
    return _info[model]


def need_of(model: str, size: int, data: dict, base_url: str, cfg=None) -> int:
    """MiB ``model`` needs on the cards: what loading it was seen to take,
    else worked out from its file and its context. 0 when its size is unknown."""
    if not size:
        return 0
    ctx = context_for(model, cfg)
    seen = data.get("measured", {}).get(_key(model, cfg=cfg), 0)
    guess = protocol.need_mib(size, _describe(base_url, name(model))[0], ctx)
    # A load that went wrong can leave a figure no model of this size takes, and
    # then it fits nowhere and is never loaded again to put it right (2026-12-21)
    return min(seen, int(1.5 * guess)) if seen else guess


# ------------------------------------------------------------- what the computer has now
#: less than this on a card is not a part of the model
PART_MIB = 200


def _reading(cards: list[dict]):
    """The driver's own view (`guard.Reading`), or None without NVIDIA's."""
    from assistant.gpu import guard
    if not any(c.get("kind") == "nvidia" for c in cards):
        return None
    try:
        return guard.read(lim=guard.Limits.from_env())
    except Exception:  # noqa: BLE001 - the margins still hold; a game is not seen
        logger.debug("no NVML reading", exc_info=True)
        return None


def _held(base_url: str, cards: list[dict], seen, placed: dict[str, str]) -> list[protocol.Held]:
    """What is loaded, and where: where it was sent, and what the driver says
    it takes on each card. Asked of the driver because a guess at a split's
    share counted a game on the card as part of the model."""
    usable = [c["id"] for c in cards if c.get("usable", True)]
    by_index = {c["index"]: c["id"] for c in cards if c.get("kind") == "nvidia"}
    models = [(name(m.get("name", "")), str(m.get("expires_at") or "")) for m in the_server().loaded(base_url)]
    weights = [_describe(base_url, m)[1] for m, _last in models]
    on = the_server().parts(base_url, {by_index[i]: p for i, p in seen.computing.items() if i in by_index}) if seen else {}
    out = []
    for (m, last), w in zip(models, weights):
        # two loaded models with one weights file cannot be told apart
        there = {i: v for i, v in on.get(w, {}).items() if v >= PART_MIB} if weights.count(w) == 1 else {}
        where = usable[0] if len(usable) == 1 else placed.get(m, "")
        if where not in (*usable, "all"):
            where = next(iter(there)) if len(there) == 1 else "all"
        out.append(protocol.Held(m, where, last, tuple(there.items())))
    return out


def _floors(cards: list[dict], seen) -> tuple[dict[str, int], dict[str, str]]:
    """({device: MiB kept free}, {device: the game on it}), by the guard's rules."""
    from assistant.gpu import guard
    lim = guard.Limits.from_env()
    floor, games = {}, {}
    for c in cards:
        i = c.get("index")
        nvidia = c.get("kind") == "nvidia" and seen is not None and i in seen.cards
        floor[c["id"]] = guard.floor_mib(seen, i, lim) if nvidia else (
            lim.margin_mib + (lim.desktop_mib if c.get("display") else 0))
        if nvidia and seen.games.get(i):
            games[c["id"]] = guard.playing(seen, i)
    return floor, games


def world(base_url: str, *, data: dict | None = None, max_age: float = CARDS_AGE_S, cfg=None) -> protocol.World:
    """This computer now."""
    from assistant.gpu import cards as _cards
    cfg = cfg or _cfg()
    data = data if data is not None else load()
    cards = _cards.read(max_age)
    seen = _reading(cards)
    known = sizes(base_url)
    floor, games = _floors(cards, seen)
    return protocol.World(
        cards=cards, floor=floor, games=games, held=_held(base_url, cards, seen, data["placed"]),
        off=set(data["off"]), command=name(cfg.ollama.model),
        need=lambda m: need_of(m, known.get(name(m), 0), data, base_url, cfg),
        split=lambda m: data["measured"].get(_key(m, "all", cfg), 0))


#: until when the model server is taken to reach no card at all (`after`)
_blind = {"until": 0.0}
BLIND_S = 600.0
BLIND = "the model server can't reach the graphics cards. Restarting the computer usually fixes it"


def decide(model: str, base_url: str, *, data: dict | None = None, seen: protocol.World | None = None) -> Route:
    """Where ``model`` would run now, changing nothing. ``seen`` is a
    ``world()`` already read."""
    if passthrough():
        return Route(base_url, PASSTHROUGH, "untouched")
    if time.time() < _blind["until"]:
        return Route(base_url, "none", BLIND, plan=protocol.Plan("none", BLIND))
    data = data if data is not None else load()
    w = seen or world(base_url, data=data)
    m = name(model)
    if not w.need(m) and w.cards:
        # not installed, or no server to ask: its own answer says it best
        return Route(base_url, PASSTHROUGH, "its size isn't known")
    p = protocol.plan(w, m, data["models"].get(m, "auto") if data["mode"] == "manual" else "auto")
    return Route(base_url, p.where, p.why, {} if p.where == "none" else the_server().options(p.where, w.cards), p)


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
    elif protocol._off(w):
        no["all"] = "a card it would use is switched off"
    elif not protocol.split_shares(w, w.split_need(name(model)), free):
        no["all"] = f"needs {protocol.gb(w.split_need(name(model)))} with room for its part on every card"
    return no


# ------------------------------------------------------------- carrying it out

def forget() -> None:
    """What was read a moment ago is no longer so (a model came or went)."""
    from assistant.gpu import cards as _cards
    _ps.clear()
    _cards.forget()


def let_go(held, base_url: str) -> None:
    """Unload models and wait until the cards show it."""
    for h in held:
        logger.info("letting go of %s (%s)", h.model, h.where)
        server.unload(base_url, h.model, lanes=lanes(Route(base_url, h.where, "")))
    end = time.time() + LEAVE_S
    while held and time.time() < end:
        if not {h.model for h in held} & {name(m.get("name", "")) for m in the_server().loaded(base_url)}:
            break
        time.sleep(0.25)
    if held:
        time.sleep(0.5)                       # the driver frees it a moment after ollama says so
    forget()


_only = threading.local()


@contextlib.contextmanager
def only_if_free():
    """Calls in here load a model only where there is room: none is let go for it."""
    _only.on = True
    try:
        yield
    finally:
        _only.on = False


def route(model: str, base_url: str) -> Route:
    """Where this call goes NOW, with room made for it. Raises
    ``GpuUnavailableError`` when no card can take it."""
    from assistant.exceptions import GpuUnavailableError
    for _ in range(3):
        r = decide(model, base_url)
        if r.where == "none":
            # what has to leave anyway (a game came, a card was switched off) goes
            # first: until it has, the room it gives back is only an estimate
            w = world(base_url)
            leaving = [h for h in w.held if protocol.unsafe(w, h)]
            if leaving:
                let_go(leaving, base_url)
                continue
            raise GpuUnavailableError(f"No graphics card can take the model now: {r.why}")
        if not (r.plan and r.plan.evict):
            break
        if getattr(_only, "on", False):
            raise GpuUnavailableError("No graphics card has room for it now without letting another model go")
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
        r = decide(model, base_url)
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
        r = decide(model, base_url)
    except Exception:  # noqa: BLE001
        logger.warning("could not read where %s would run", model, exc_info=True)
        return ""
    return r.why if r.where == "none" else ""


def _placed(model: str, where: str) -> None:
    """Remember where a model is sent, for the next call to say the same."""
    data = load()
    if data["placed"].get(name(model)) != where:
        data["placed"][name(model)] = where
        save(data)


def apply(r: Route, payload: dict) -> dict:
    """The payload as it is sent: every layer on the GPU, the model's one
    context size (a caller's own would reload the model, or take more memory
    than was counted), and how long it stays loaded."""
    if r.where == PASSTHROUGH:
        return payload
    out = dict(payload)
    _placed(str(payload.get("model") or ""), r.where)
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


def _free_now() -> int:
    from assistant.gpu import cards as _cards
    return sum(c.get("free_mib") or 0 for c in _cards.read(0) if not c.get("integrated") and not c.get("base"))


def before(model: str, r: Route) -> int | None:
    """Free memory on the cards just before a call that will LOAD the model,
    to see what it takes; None when it is loaded already."""
    if r.where == PASSTHROUGH or name(model) in holding(r.url):
        return None
    return _free_now()


def refused(model: str, where: str = "") -> None:
    """A load failed for want of memory: the model needs more than was thought.
    Counted a tenth bigger, within reason; the next load that works puts the
    real figure back."""
    m = name(model)
    data, key = load(), _key(m, where)
    size = next((s[m] for _at, s in _tags.values() if m in s), 0)
    if size:
        guess = protocol.need_mib(size, _info.get(m, ({},))[0], context_for(m))
        data["measured"][key] = int(min(1.25 * guess, 1.1 * max(guess, data["measured"].get(key, 0))))
        save(data)
    forget()


def after(model: str, r: Route, free: int | None) -> None:
    """After a load: remember what it took, and refuse a model that landed
    partly on the processor (it is let go, and counted as bigger next time)."""
    if free is None:
        return
    forget()
    try:
        m = name(model)
        took = free - _free_now()
        data = load()
        size = sizes(r.url).get(m, 0)
        guess = protocol.need_mib(size, _info.get(m, ({},))[0], context_for(m)) if size else 0
        shown = next((x for x in the_server().loaded(r.url) if name(x.get("name", "")) == m), {})
        key = _key(m, r.where)
        if shown and not shown.get("size_vram"):
            # nothing of it on any card: the server sees none, which says
            # nothing about the model's size (2026-12-21)
            logger.warning("%s ran on the processor: the model server reaches no card", m)
            _blind["until"] = time.time() + BLIND_S
            server.unload(r.url, m, lanes=[])
        elif shown and (shown.get("size_vram") or 0) < 0.98 * (shown.get("size") or 0):
            logger.warning("%s did not fit on the cards: letting it go", m)
            data["measured"][key] = int(max(guess, data["measured"].get(key, 0)) * 1.15)
            save(data)
            server.unload(r.url, m, lanes=[])
        elif guess and 0.6 * guess <= took <= 1.5 * guess:        # else something else moved too
            data["measured"][key] = took
            save(data)
    except Exception:  # noqa: BLE001 - a measurement never costs an answer
        logger.debug("could not measure %s", model, exc_info=True)


#: a call that waited longer than this for its turn is placed again before it is sent
REPLAN_MS = 1000


def in_turn(model: str, base_url: str, send: Callable, kind: str | None = None):
    """One generating call, start to finish: the ONE way a call reaches a card,
    the app's own (`model_hosts/router.py`) and another program's through the
    gate (`integrations/ollama_gate.py`) alike.

    ``send(route, waited_ms)`` makes the call and returns something with a
    ``status_code``. Where it goes is decided when it is asked and AGAIN when
    its turn comes: a call can wait minutes behind another, and a game or
    another model may have taken the room meanwhile. What a load took is
    remembered, and a model that landed on the processor is let go. A server
    that answers 5xx (out of memory: another program took the card after it was
    read) is asked again somewhere else, three times at most.

    Raises ``GpuUnavailableError`` when no card has room, and what ``send`` raises."""
    from assistant import model_protocol
    got = None
    for _attempt in range(3):
        r = route(model, base_url)
        with model_protocol.hold(kind, lanes=lanes(r)) as waited:
            if waited > REPLAN_MS:
                now = route(model, base_url)
                if now.where != r.where:
                    continue
                r = now
            free = before(model, r)
            got = send(r, waited)
            if r.where == PASSTHROUGH or got.status_code < 500:
                after(model, r, free)
                return got
            logger.warning("the model server answered %s for %s; looking again", got.status_code, model)
            if free is not None:                    # it was loading: it did not fit after all
                refused(model, r.where)
            forget()
    if got is not None:
        return got
    from assistant.exceptions import GpuUnavailableError
    raise GpuUnavailableError("No graphics card can take the model now: its server is not answering")


def lanes(r: Route, cards: list[dict] | None = None) -> list[str]:
    """The queues a call on route ``r`` waits in (``model_protocol.hold``).

    A card is a queue: calls on two different cards run side by side. A split
    waits for and holds every card (Gil, 2026-12-15: "if a model is split across
    two gpu's then one queue for it"), and the main queue with them; so does a
    call nobody placed. A computer with one GPU of its own has one queue."""
    from assistant.model_protocol import MAIN_LANE
    if r.where in ("none", PASSTHROUGH) and passthrough():
        return [MAIN_LANE]
    if cards is None:
        from assistant.gpu import cards as _cards
        cards = _cards.read()
    if r.where not in (PASSTHROUGH, "all") and not any(c["id"] == r.where and c.get("base") for c in cards):
        return [r.where]
    return [MAIN_LANE] + sorted(c["id"] for c in cards if c.get("usable", True))


#: The parts of the app that run on a GPU without ollama, through CUDA
#: libraries of their own (Gil, 2026-12-19: "the gpu in settings should apply
#: everywhere"). Their key is their row on Settings ▸ GPU and their choice in
#: manual mode; the MiB is roughly what each needs on a card.
APP_JOBS = {
    "app:whisper": ("Speech to text (Whisper)", 1024),
    "app:photos": ("Photos: faces, search and objects", 1024),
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
        from assistant.gpu import cards as _cards
        if cards is None:
            cards = _cards.read()
        need = APP_JOBS.get(job, ("", 1024))[1]
        cuda = [c for c in cards if c.get("kind") == "nvidia" and c.get("usable", True)
                and c["id"] not in data["off"]]
        choice = data["models"].get(job, "auto") if mode == "manual" else "auto"
        if choice == "cpu":
            return "cpu", 0, "you chose the processor"
        chosen = next((c for c in cuda if c["id"] == choice), None)
        if chosen:
            return "cuda", _cards.number(chosen), f"you chose {chosen['name']}"
        if choice == "auto" and configured == "cpu":
            return "cpu", 0, "set to the processor"
        roomy = sorted((c for c in cuda if (c.get("free_mib") or 0) >= need),
                       key=lambda c: c.get("free_mib") or 0, reverse=True)
        screen = next((c for c in roomy if c.get("display")), None)
        if screen:
            return "cuda", _cards.number(screen), f"{screen['name']} is the card your screen is on"
        if ram is None:
            ram = _cards.ram_available_mib
        free = ram()
        if free is None or free >= need:
            return "cpu", 0, "the processor, before a card the screen isn't on"
        if roomy:
            return "cuda", _cards.number(roomy[0]), \
                f"{roomy[0]['name']}: the processor's memory is too full"
        return "cpu", 0, "no card you allow has room"
    except Exception:
        logger.warning("GPU placement failed for %s; using its own setting", job, exc_info=True)
        return configured, index, "placement failed"
