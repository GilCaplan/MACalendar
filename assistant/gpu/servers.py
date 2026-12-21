"""One ollama per card.

A model placed on a card is sent to an ollama that can see ONLY that card
(``CUDA_VISIBLE_DEVICES=<uuid>``). Two ways to have them:

- **declared** — ``gpu.servers`` in config.yaml maps a card's UUID (or its
  index) to a URL, for a computer that already runs them as services;
- **started here** — with none declared, the app starts ``ollama serve`` for a
  card the first time a model is placed on it, on ``card_port_base + index``,
  reading the same model folder as the ordinary ollama (nothing is pulled
  twice). It is started detached, so the API reloading does not kill it, and
  found again by its port.

A model SPLIT over the cards has a server of its own too (`SPLIT`), told to
spread: an ollama that sees two cards puts a model whole on one of them whenever
it fits there, whatever room that card was to keep (measured 2026-12-21).

Each may hold several models: which stay and which leave is `protocol.py`'s
decision, made before a call is sent, not the server's.
"""
from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import threading
import time

logger = logging.getLogger(__name__)

#: the split server's key in `urls`, and a split's `where`
SPLIT = "all"
UP_MAX_AGE_S = 10.0
START_WAIT_S = 15.0
#: after a start that did not come up, calls go straight to the ordinary
#: ollama for this long instead of each one waiting START_WAIT_S on another try
START_BACKOFF_S = 120.0
_up: dict[str, tuple[float, bool]] = {}
_failed: dict[str, float] = {}
_children: list[subprocess.Popen] = []
_starting = threading.Lock()


def _gpu_cfg():
    from assistant.config import load_config
    return load_config().gpu


def urls(cards: list[dict], cfg=None) -> dict[str, str]:
    """{device id: its ollama's URL} for every device that can have one: a
    usable GPU that is not the ordinary ollama's own (an Apple chip is)."""
    cfg = cfg or _gpu_cfg()
    declared = {str(k): v for k, v in (cfg.servers or {}).items()}
    out = {}
    want = [c for c in cards if c.get("usable", True) and not c.get("base")]
    for c in want:
        url = declared.get(c["id"]) or (declared.get(str(c["index"])) if c["kind"] == "nvidia" else None)
        if url:
            out[c["id"]] = url.rstrip("/")
    if not declared and cfg.start_servers:
        ports = port_for([c["id"] for c in want], cfg.card_port_base)
        for c in want:
            out[c["id"]] = f"http://127.0.0.1:{ports[c['id']]}"
        if split_card(cards):
            out[SPLIT] = f"http://127.0.0.1:{port_for([SPLIT], cfg.card_port_base)[SPLIT]}"
    return out


def split_card(cards: list[dict]) -> dict | None:
    """What `ensure` starts for a split: one server over every card a split
    uses (`protocol._split_cards`), spreading each model over all of them."""
    ids = [c["id"] for c in cards if c.get("kind") == "nvidia" and c.get("usable", True)]
    if len(ids) < 2:
        return None
    from assistant.gpu.cards import NO_VULKAN
    return {"id": SPLIT, "name": "the cards together",
            "env": {**NO_VULKAN, "CUDA_VISIBLE_DEVICES": ",".join(ids), "OLLAMA_SCHED_SPREAD": "1"}}


def port_for(ids: list[str], base: int) -> dict[str, int]:
    """Each device keeps the port it was first given (in the placement
    store), so a card dropping off and the rest renumbering never sends one
    device's models to a server that sees another."""
    from assistant.gpu import placement
    data = placement.load()
    ports = dict(data.get("ports") or {})
    if all(i in ports for i in ids):
        return ports
    # Read again just before writing and change only the ports, so a choice
    # saved by Settings meanwhile is not written back over.
    data = placement.load()
    ports = dict(data.get("ports") or {})
    taken = set(ports.values())
    for i in ids:
        if i not in ports:
            p = base
            while p in taken:
                p += 1
            ports[i] = p
            taken.add(p)
    data["ports"] = ports
    placement.save(data)
    return ports


def up(url: str, max_age: float = UP_MAX_AGE_S) -> bool:
    at, ok = _up.get(url, (0.0, False))
    if time.time() - at < max_age:
        return ok
    import requests
    try:
        ok = requests.get(f"{url}/api/version", timeout=1.0).ok
    except Exception:
        ok = False
    _up[url] = (time.time(), ok)
    return ok


def mark_down(url: str) -> None:
    _up[url] = (time.time(), False)


def _run_dir() -> str:
    from assistant.single_instance import _run_dir as run_dir
    return run_dir()


def ensure(card: dict, url: str, cfg=None) -> bool:
    """True when ``url`` answers; starts this card's ollama when the app owns
    it (nothing declared) and it is not running."""
    if up(url):
        return True
    # A test never starts a real one: a suite that did (2026-12-15) left an
    # ollama holding a CUDA context on a card someone was using, for hours.
    if os.environ.get("MACALENDAR_GPU_NO_START"):
        return False
    cfg = cfg or _gpu_cfg()
    if cfg.servers or not cfg.start_servers:
        return False
    if time.time() - _failed.get(url, 0.0) < START_BACKOFF_S:
        return False
    from assistant.host.supervisor import ollama_path
    exe = ollama_path()
    if not exe:
        return False
    with _starting:
        if up(url, max_age=0):
            return True
        port = url.rsplit(":", 1)[-1]
        # The device's own env (cards.py) makes it the only one this server sees.
        env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}", OLLAMA_NUM_PARALLEL="1",
                   OLLAMA_MAX_LOADED_MODELS="4", **card.get("env", {}))
        os.makedirs(_run_dir(), exist_ok=True)
        # Reap servers that have exited (a port already taken, a card that
        # would not start), so none is left a zombie under the API.
        _children[:] = [c for c in _children if c.poll() is None]
        with open(os.path.join(_run_dir(), f"ollama-{card['id'].replace(':', '_')}.log"), "ab") as log:
            _children.append(subprocess.Popen([exe, "serve"], env=env, stdout=log,
                                              stderr=subprocess.STDOUT, start_new_session=True))
        logger.info("started ollama for %s (%s) on %s", card["name"], card["id"], url)
        end = time.time() + START_WAIT_S
        while time.time() < end:
            if up(url, max_age=0):
                _failed.pop(url, None)
                return True
            time.sleep(0.5)
        _failed[url] = time.time()
        logger.warning("ollama for %s did not come up on %s; not trying again for %ds",
                       card["name"], url, int(START_BACKOFF_S))
    return False


def loaded(url: str) -> list[dict]:
    """What one ollama has in memory now (``/api/ps``); [] when it is down."""
    import requests
    try:
        return requests.get(f"{url}/api/ps", timeout=1.5).json().get("models", [])
    except Exception:
        return []


def unload(url: str, model: str, lanes: list[str] | None = None) -> None:
    """Free a model's memory on one server, in the queues of the cards it is
    on, so a call it is answering finishes first. ``[]``: the caller holds them."""
    import requests

    from assistant import model_protocol
    try:
        with contextlib.nullcontext() if lanes == [] else model_protocol.hold(lanes=lanes):
            requests.post(f"{url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=10)
    except Exception:
        logger.debug("could not unload %s from %s", model, url, exc_info=True)
