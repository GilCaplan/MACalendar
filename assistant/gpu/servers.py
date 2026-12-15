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

Nothing is ever started in "ollama" or "cpu" mode: placement only asks for a
card server when the person chose a mode that uses one.
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time

logger = logging.getLogger(__name__)

UP_MAX_AGE_S = 10.0
START_WAIT_S = 15.0
_up: dict[str, tuple[float, bool]] = {}
_starting = threading.Lock()


def _gpu_cfg():
    from assistant.config import load_config
    return load_config().gpu


def urls(cards: list[dict], cfg=None) -> dict[str, str]:
    """{card uuid: its ollama's URL} for every card listed."""
    cfg = cfg or _gpu_cfg()
    declared = {str(k): v for k, v in (cfg.servers or {}).items()}
    out = {}
    for c in cards:
        url = declared.get(c["uuid"]) or declared.get(str(c["index"]))
        if url:
            out[c["uuid"]] = url.rstrip("/")
        elif not declared and cfg.start_servers:
            out[c["uuid"]] = f"http://127.0.0.1:{cfg.card_port_base + c['index']}"
    return out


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
    cfg = cfg or _gpu_cfg()
    if cfg.servers or not cfg.start_servers:
        return False
    from assistant.host.supervisor import ollama_path
    exe = ollama_path()
    if not exe:
        return False
    with _starting:
        if up(url, max_age=0):
            return True
        port = url.rsplit(":", 1)[-1]
        env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}",
                   CUDA_VISIBLE_DEVICES=card["uuid"], OLLAMA_NUM_PARALLEL="1",
                   OLLAMA_MAX_LOADED_MODELS="1")
        os.makedirs(_run_dir(), exist_ok=True)
        log = open(os.path.join(_run_dir(), f"ollama-card{card['index']}.log"), "ab")
        subprocess.Popen([exe, "serve"], env=env, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
        logger.info("started ollama for card %s (%s) on %s", card["index"], card["name"], url)
        end = time.time() + START_WAIT_S
        while time.time() < end:
            if up(url, max_age=0):
                return True
            time.sleep(0.5)
    return False


def loaded(url: str) -> list[dict]:
    """What one ollama has in memory now (``/api/ps``); [] when it is down."""
    import requests
    try:
        return requests.get(f"{url}/api/ps", timeout=1.5).json().get("models", [])
    except Exception:
        return []


def unload(url: str, model: str) -> None:
    """Free a model's memory on one server — after it was moved elsewhere."""
    import requests

    from assistant import model_protocol
    try:
        with model_protocol.hold():
            requests.post(f"{url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=10)
    except Exception:
        logger.debug("could not unload %s from %s", model, url, exc_info=True)
