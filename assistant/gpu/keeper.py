"""The protocol between calls: a thread in the API that looks every few seconds.

A model call places itself (`placement.route`), but nothing is calling when you
start a game, or when a game ends. So this one:

- lets a model go when a game has come to its card and the reserve is gone. A
  model split over the cards is the usual one; the command model on the card
  WITHOUT the game stays, because loading it again is slow;
- lets go what is on a card that was switched off;
- moves the command model to a card's own server when it is found in the
  ordinary ollama (after an update, or another program's call): there it counts
  as being on every card, so a game on ANY of them would send it away;
- loads the command model again when it is on no card and there is room for it
  without pushing anything else out.

It never makes room for the command model: your next command does that.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import replace

from assistant.gpu import placement, protocol

logger = logging.getLogger(__name__)

EVERY_S = 5.0
#: a command model that would not load is not tried again for this long
RETRY_S = 60.0
#: moving the command model out of the ordinary ollama is tried this often
MOVE_S = 600.0
_tried = {"at": 0.0, "moved": 0.0}
_thread: threading.Thread | None = None


def step(base_url: str, *, seen=None, now: float | None = None) -> list[str]:
    """One look. Returns what it did, in words (for the log and the tests)."""
    if placement.passthrough():
        return []
    now = time.time() if now is None else now
    w, urls = seen or placement.world(base_url)
    did = []
    leaving = [(h, why) for h in w.held if (why := protocol.unsafe(w, h))]
    for h, why in leaving:
        placement.let_go([h], base_url)
        did.append(f"let go of {h.model}: {why}")
    if not leaving and now - _tried.get("moved", 0.0) >= MOVE_S and _astray(w, urls, base_url):
        _tried["moved"] = now
        placement.let_go([h for h in w.held if h.model == w.command], base_url)
        _load(w.command, base_url)
        did.append(f"moved {w.command} from the ordinary ollama to a card's own")
        leaving = [None]                              # loaded already
    if not leaving and w.command and not any(h.model == w.command for h in w.held) \
            and now - _tried["at"] >= RETRY_S and w.need(w.command):
        # decided as a call is: a card whose server will not start is not room
        r = placement.decide(w.command, base_url, seen=(w, urls))
        if r.plan and r.where != "none" and not r.plan.evict:
            _tried["at"] = now
            _load(w.command, base_url)
            did.append(f"loaded {w.command}: {r.why}")
    for line in did:
        logger.info("gpu keeper: %s", line)
    return did


def _astray(w: protocol.World, urls: dict[str, str], base_url: str) -> bool:
    """The command model is in the ordinary ollama although a card's own server
    has room for it (and the person did not ask for a split)."""
    from assistant.gpu import servers
    mine = [h for h in w.held if h.model == w.command]
    if [(h.url, h.where) for h in mine] != [(base_url, "all")] or len(mine[0].parts) > 1:
        return False
    data = placement.load()
    choice = data["models"].get(w.command, "auto") if data["mode"] == "manual" else "auto"
    free = protocol._freed(w, {c["id"]: c.get("free_mib") or 0 for c in w.cards}, mine[0])
    after = replace(w, held=[h for h in w.held if h is not mine[0]],
                    cards=[{**c, "free_mib": free[c["id"]]} for c in w.cards])
    p = protocol.plan(after, w.command, choice)
    card = next((c for c in w.cards if c["id"] == p.where), None)
    return bool(card and not p.evict and urls.get(p.where, base_url) != base_url
                and servers.ensure(card, urls[p.where]))


def _load(model: str, base_url: str) -> None:
    """An empty prompt loads a model and generates nothing."""
    from assistant import model_protocol
    try:
        with model_protocol.at_priority(model_protocol.BACKGROUND):
            model_protocol.route_post("/api/generate", {"model": model, "prompt": "", "stream": False}, 120, base_url)
    except Exception as e:  # noqa: BLE001 - tried again later
        logger.info("gpu keeper: %s not loaded: %s", model, e)


def start() -> None:
    """Once per process; never in a suite."""
    global _thread
    if _thread is not None or os.environ.get("MACALENDAR_NO_WARMUP") == "1":
        return

    def loop():
        from assistant.config import load_config
        while True:
            time.sleep(EVERY_S)
            try:
                cfg = load_config()
                if cfg.llm_engine == "ollama":
                    step(cfg.ollama.base_url.rstrip("/"))
            except Exception:  # noqa: BLE001 - it looks again in a few seconds
                logger.debug("gpu keeper", exc_info=True)
    _thread = threading.Thread(target=loop, daemon=True, name="gpu-keeper")
    _thread.start()
