"""Ollama as the app's model server (`server.ModelServer`). The only file that
knows how Ollama is started, asked and told which card to use.

    on a card   ``main_gpu``: the whole model goes there, whatever is roomier
    a split     no ``main_gpu``, on a server that spreads (`environment`)
    never the   ``num_gpu`` = every layer: a load that does not fit fails
    processor   instead of leaving the rest in ordinary memory

``main_gpu`` is one of the options a model is LOADED with: a call that names
another, or none, loads the model again. So every caller goes through
`placement.route` and `placement.apply`, which say the same each time.
(Measured 2026-12-21 on version 0.40.8.)
"""
from __future__ import annotations

import re

from assistant.gpu.cards import STRONG, number
from assistant.gpu.server import ModelServer

#: "every layer on the GPU"
ALL_LAYERS = 999
_BLOB = re.compile(r"sha256-[0-9a-f]{64}")


class Ollama(ModelServer):
    name = "Ollama"
    port = 11434

    def command(self) -> list[str]:
        from assistant.host.supervisor import ollama_path
        exe = ollama_path()
        return [exe, "serve"] if exe else []

    def environment(self, devices: list[dict]) -> dict[str, str]:
        """What the server is started with. It drives one kind of library: the
        graphics cards' own (CUDA, ROCm), else Vulkan, where ollama drops an
        integrated GPU unless told to keep it and then uses the processor without a
        word (2026-12-15)."""
        env = {"OLLAMA_NUM_PARALLEL": "1", "OLLAMA_SCHED_SPREAD": "1", "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}
        usable = [d for d in devices if d.get("usable", True)]
        if any(d.get("backend") in STRONG for d in usable):
            env["OLLAMA_VULKAN"] = "0"
        elif usable:
            env["OLLAMA_VULKAN"] = "1"
            if any(d.get("integrated") for d in usable):
                env["OLLAMA_IGPU_ENABLE"] = "1"
        return env

    def options(self, where: str, devices: list[dict]) -> dict:
        """The load options that put a model on device ``where``, or split it ("all")."""
        card = next((c for c in devices if c["id"] == where), {})
        if card.get("base"):
            return {}
        if card.get("backend", "cuda") in STRONG and card:
            return {"num_gpu": ALL_LAYERS, "main_gpu": number(card)}
        return {"num_gpu": ALL_LAYERS}

    def up(self, url: str) -> bool:
        import requests
        try:
            return requests.get(f"{url}/api/version", timeout=1.0).ok
        except Exception:  # noqa: BLE001 - away is an answer
            return False

    def installed(self, url: str) -> list[dict]:
        """Every model it has on disk. Raises when it does not answer."""
        import requests
        return requests.get(f"{url}/api/tags", timeout=2).json().get("models", [])

    def loaded(self, url: str) -> list[dict]:
        """What it has in memory now; [] when it is down."""
        import requests
        try:
            return requests.get(f"{url}/api/ps", timeout=1.5).json().get("models", [])
        except Exception:  # noqa: BLE001
            return []

    def describe(self, url: str, model: str) -> tuple[dict, str]:
        """(a model's own description, the name of its weights file). Raises when
        it does not answer."""
        import requests
        got = requests.post(f"{url}/api/show", json={"model": model}, timeout=3).json()
        info = got.get("model_info")
        weights = next((m[0] for line in str(got.get("modelfile") or "").splitlines()
                        if line.startswith("FROM") and (m := _BLOB.search(line))), "")
        return (info if isinstance(info, dict) else {}), weights

    def free(self, url: str, model: str) -> None:
        import requests
        requests.post(f"{url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=10)

    def weights_of(self, pid: int, url: str) -> str:
        """The weights file process ``pid`` runs for the server at ``url``, or "":
        another program, or another ollama's model. Linux only."""
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                m = _BLOB.search(f.read().decode(errors="ignore"))
            if not m:
                return ""
            with open(f"/proc/{pid}/stat") as f:
                parent = f.read().rsplit(")", 1)[1].split()[1]
            with open(f"/proc/{parent}/environ", "rb") as f:
                host = next((e[12:] for e in f.read().split(b"\0") if e.startswith(b"OLLAMA_HOST=")), b"")
        except (OSError, IndexError):
            return ""
        port = host.decode(errors="ignore").rsplit(":", 1)[-1] if b":" in host else str(self.port)
        return m[0] if url.rstrip("/").endswith(f":{port}") else ""

    def parts(self, url: str, on_card: dict[str, dict[int, int]]) -> dict[str, dict[str, int]]:
        """{weights file: {device: MiB}} from the driver's own figures
        (``on_card``: {device: {pid: MiB}}), for the server at ``url``."""
        out: dict[str, dict[str, int]] = {}
        seen: dict[int, str] = {}
        for device, pids in on_card.items():
            for pid, mib in pids.items():
                if pid not in seen:
                    seen[pid] = self.weights_of(pid, url)
                if seen[pid] and mib:
                    got = out.setdefault(seen[pid], {})
                    got[device] = got.get(device, 0) + mib
        return out
