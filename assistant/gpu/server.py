"""The computer's one model server, whatever program it is.

The rest of `assistant/gpu/` decides which card a model runs on; a `ModelServer`
is told the answer. There is ONE per computer, holding every model (Gil,
2026-12-21: "make that into a singleton"): `the_server()` is it, and `start`
never starts a second.

TO USE ANOTHER PROGRAM than Ollama: write a `ModelServer` for it, add it to
`SERVERS`, and name it in config.yaml ▸ gpu.server. The rules, the queue, what a
game does and Settings stay as they are. The app writes its calls in Ollama's
format (`/api/chat`, `/api/generate`, `/api/embed`), and they all pass through
`send`, so one that speaks another format translates there, call and answer.
"""
from __future__ import annotations

import contextlib
import importlib
import json
import logging
import os
import subprocess
import threading
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)

#: config.yaml ▸ gpu.server -> where its class is
SERVERS = {"ollama": ("assistant.gpu.ollama", "Ollama")}
_starting = threading.Lock()
_one: dict[str, ModelServer] = {}


class ModelServer(ABC):
    """What the app needs of a program that runs language models. ``url`` is
    its address; ``where`` a device id from `cards.py`, or "all" for a split."""
    name = ""
    port = 0

    # -- the program
    @abstractmethod
    def command(self) -> list[str]:
        """What starts it, or [] when it is not installed."""

    def environment(self, devices: list[dict]) -> dict[str, str]:
        """What it is started with, for this computer's devices."""
        return {}

    @abstractmethod
    def up(self, url: str) -> bool:
        """It answers."""

    # -- its models
    @abstractmethod
    def installed(self, url: str) -> list[dict]:
        """Every model on disk: [{name, size (bytes)}]. Raises when it is away."""

    @abstractmethod
    def loaded(self, url: str) -> list[dict]:
        """In memory now: [{name, size, size_vram, expires_at}]; [] when away."""

    @abstractmethod
    def describe(self, url: str, model: str) -> tuple[dict, str]:
        """(the model's own description, as in a GGUF file; its weights file's
        name). Raises when it is away."""

    @abstractmethod
    def free(self, url: str, model: str) -> None:
        """Let one model out of memory."""

    # -- where they run
    @abstractmethod
    def options(self, where: str, devices: list[dict]) -> dict:
        """What a call carries so its model is on ``where`` and never on the processor."""

    def parts(self, url: str, on_card: dict[str, dict[int, int]]) -> dict[str, dict[str, int]]:
        """{weights file: {device: MiB}} for its models, from the driver's
        {device: {pid: MiB}}. {} when it cannot tell its processes apart: a
        model is then where it was sent."""
        return {}

    # -- a call
    def send(self, session, url: str, path: str, payload: dict, timeout, on_part=None):
        """One generating call, in the app's format; the reply has
        ``status_code`` and ``json()`` in the same format. With ``on_part`` the
        answer comes in pieces, each given to it as it arrives; what it raises
        ends the call, and with it the model's work."""
        if on_part is None:
            return session.post(f"{url}{path}", json=payload, timeout=timeout)
        with session.post(f"{url}{path}", json={**payload, "stream": True}, timeout=timeout, stream=True) as r:
            return Whole.of(r, on_part)


class Whole:
    """An answer that came in pieces, put together: what the same call gives
    when it is not streamed."""

    def __init__(self, status_code: int, body: dict) -> None:
        self.status_code, self._body = status_code, body
        self.ok = status_code < 400

    def json(self) -> dict:
        return self._body

    def raise_for_status(self) -> None:
        import requests
        if not self.ok:
            raise requests.HTTPError(f"{self.status_code}: {self._body.get('error', '')}")

    @classmethod
    def of(cls, r, on_part) -> Whole:
        body, said, calls = {}, [], []
        if r.status_code >= 400:
            try:
                return cls(r.status_code, r.json())
            except ValueError:
                return cls(r.status_code, {})
        for line in r.iter_lines():
            if not line:
                continue
            part = json.loads(line)
            if part.get("error"):                   # it fails half way with a 200 already sent
                return cls(500, part)
            body.update(part)
            message = part.get("message") or {}
            said.append(message.get("content") or "")
            calls += message.get("tool_calls") or []
            on_part(part)
        body["message"] = {**(body.get("message") or {}), "role": "assistant", "content": "".join(said),
                           **({"tool_calls": calls} if calls else {})}
        return cls(r.status_code, body)


def the_server() -> ModelServer:
    """The one this computer uses (config.yaml ▸ gpu.server)."""
    from assistant.config import load_config
    kind = load_config().gpu.server
    if kind not in _one:
        module, cls = SERVERS[kind]
        _one[kind] = getattr(importlib.import_module(module), cls)()
    return _one[kind]


def start(log) -> subprocess.Popen | None:
    """Start it unless this computer has one: a service of its own, a
    Terminal's, its own app's. None when there is one, or it is not installed.
    A test never starts a real one (2026-12-15: a suite left one on a card)."""
    from assistant.gpu import cards
    from assistant.host.supervisor import port_open
    it = the_server()
    with _starting:
        if os.environ.get("MACALENDAR_GPU_NO_START") or port_open(it.port) or not it.command():
            return None
        return subprocess.Popen(it.command(), env={**os.environ, **it.environment(cards.read())},
                                stdout=log, stderr=subprocess.STDOUT)


def unload(url: str, model: str, lanes: list[str] | None = None) -> None:
    """Free a model's memory, in the queues of the cards it is on, so a call it
    is answering finishes first. ``[]``: the caller holds them."""
    from assistant import model_protocol
    try:
        with contextlib.nullcontext() if lanes == [] else model_protocol.hold(lanes=lanes):
            the_server().free(url, model)
    except Exception:  # noqa: BLE001 - it leaves by itself in the end
        logger.debug("could not unload %s", model, exc_info=True)
