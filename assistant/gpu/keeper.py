"""The protocol between calls: a thread in the API that looks every few seconds.

A model call places itself (`placement.route`), but nothing is calling when you
start a game, or when a game ends. So this one:

- lets a model go when a game has come to its card and the reserve is gone. A
  model split over the cards is the usual one; the command model on the card
  WITHOUT the game stays, because loading it again is slow;
- lets go what is on a card that was switched off;
- loads the command model again when it is on no card and there is room for it
  without pushing anything else out. Not on a device whose commands go to a hub:
  a Mac held 5.6 GB of its 16 for a model the PC was running (2026-12-25). It
  loads there when the hub cannot be reached and a command needs it.

It never makes room for the command model: your next command does that.
"""
from __future__ import annotations

import logging
import os
import threading
import time

from assistant.gpu import placement, protocol

logger = logging.getLogger(__name__)

EVERY_S = 5.0
#: a command model that would not load is not tried again for this long
RETRY_S = 60.0
_tried = {"at": 0.0}
_thread: threading.Thread | None = None


def step(base_url: str, *, seen=None, now: float | None = None, keep_ready: bool = True) -> list[str]:
    """One look. Returns what it did, in words (for the log and the tests)."""
    if placement.passthrough():
        return []
    now = time.time() if now is None else now
    w = seen or placement.world(base_url)
    did = []
    leaving = [(h, why) for h in w.held if (why := protocol.unsafe(w, h))]
    for h, why in leaving:
        placement.let_go([h], base_url)
        did.append(f"let go of {h.model}: {why}")
    if keep_ready and not leaving and w.command and not any(h.model == w.command for h in w.held) \
            and now - _tried["at"] >= RETRY_S and w.need(w.command):
        r = placement.decide(w.command, base_url, seen=w)
        if r.plan and r.where != "none" and not r.plan.evict:
            _tried["at"] = now
            if _load(w.command, base_url) is not False:
                did.append(f"loaded {w.command}: {r.why}")
    for line in did:
        logger.info("gpu keeper: %s", line)
    return did


def _load(model: str, base_url: str) -> bool:
    """An empty prompt loads a model and generates nothing. The room is looked at
    again when its turn comes: the card looks free while another model is still
    loading, and the chat's was let go the moment it had loaded (2026-12-26)."""
    from assistant import model_protocol
    try:
        with model_protocol.at_priority(model_protocol.BACKGROUND), placement.only_if_free():
            model_protocol.route_post("/api/generate", {"model": model, "prompt": "", "stream": False}, 120, base_url)
        return True
    except Exception as e:  # noqa: BLE001 - tried again later
        logger.info("gpu keeper: %s not loaded: %s", model, e)
        return False


def start() -> None:
    """Once per process; never in a suite."""
    global _thread
    if _thread is not None or os.environ.get("MACALENDAR_NO_WARMUP") == "1":
        return

    def loop():
        from assistant.client_route import hub_for_commands
        from assistant.config import load_config
        while True:
            time.sleep(EVERY_S)
            try:
                cfg = load_config()
                if cfg.llm_engine == "ollama":
                    step(cfg.ollama.base_url.rstrip("/"), keep_ready=hub_for_commands(cfg) is None)
            except Exception:  # noqa: BLE001 - it looks again in a few seconds
                logger.debug("gpu keeper", exc_info=True)
    _thread = threading.Thread(target=loop, daemon=True, name="gpu-keeper")
    _thread.start()
