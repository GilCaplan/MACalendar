"""The command memory a REPLICA's window reads: the hub's (Gil, 2026-12-01:
the Mac uses the PC for these). Since commands made at the Mac go to the
hub's engine (`client_route`), the hub's memory holds them; the Mac's review,
vocabulary log and History screens read and answer THAT one through the
hub's own routes, so a command is judged once, wherever you look at it.

`RemoteMemory` answers what those screens call on `CommandMemory`. Away from
the hub, every call raises `MemoryAway` with a sentence; the screens show it.
"""
from __future__ import annotations

from typing import Any

AWAY = "The command history lives on the main computer, and it isn't reachable right now."


class MemoryAway(RuntimeError):
    """The hub did not answer; nothing was read or written."""


class RemoteMemory:
    remote = True

    def __init__(self, hub: str, api_key: str = "") -> None:
        self.hub = hub.rstrip("/")
        self._headers = {"X-API-Key": api_key} if api_key else {}

    def _call(self, method: str, path: str, json: dict | None = None) -> Any:
        import requests
        try:
            r = requests.request(method, self.hub + path, json=json, headers=self._headers,
                                 timeout=(3, 30))
            r.raise_for_status()
        except requests.exceptions.RequestException as e:
            raise MemoryAway(AWAY) from e
        return r.json()

    def recent(self, limit: int = 50) -> list[dict]:
        return self._call("GET", f"/memory?limit={int(limit)}")["examples"]

    def stats(self) -> dict:
        return self._call("GET", "/memory?limit=1")["stats"]

    def unreviewed(self, limit: int = 30) -> list[dict]:
        return self._call("GET", f"/memory/unreviewed?limit={int(limit)}")["examples"]

    def set_feedback(self, example_id: int, feedback: str, correction=None, notes: str = "") -> bool:
        body = {"feedback": feedback, "notes": notes}
        if correction is not None:
            body["correction"] = correction
        self._call("POST", f"/memory/{int(example_id)}/feedback", body)
        return True

    def skip_unreviewed(self) -> int:
        return int(self._call("POST", "/memory/unreviewed/skip")["skipped"])

    def pending(self, include_done: bool = False) -> list[dict]:
        return self._call("GET", "/pending" + ("?all=1" if include_done else ""))["pending"]

    def resolve_pending(self, pending_id: int, status: str, result: str = "") -> None:
        if status != "dismissed":
            raise ValueError("only dismissing is done from this screen")
        self._call("DELETE", f"/pending/{int(pending_id)}")


def hub_and_key() -> tuple[str | None, str]:
    from assistant.client_route import hub_for_commands
    from assistant.config import load_config
    cfg = load_config()
    return hub_for_commands(cfg), getattr(cfg.sync, "api_key", "") or ""


def memory_for_this_machine():
    """The hub's memory on a replica whose default user is signed in; this
    machine's own otherwise, as before."""
    hub, key = hub_and_key()
    if hub:
        return RemoteMemory(hub, key)
    from assistant.intent.memory import get_memory
    return get_memory()
