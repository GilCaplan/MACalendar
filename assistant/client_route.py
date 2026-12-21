"""Which server reads a command made at THIS machine (Gil, 2026-12-01: one
brain). On a replica (the Mac, `sync.hub` set) a command typed or spoken in
the calendar window goes to the HUB's engine whenever the hub answers, as the
phone's does, so every command is read, remembered and learned from in one
place. Only when the hub cannot be reached at all does the window fall back
to this machine's own engine, which works on this machine's copy.

Three rules keep it safe:

* **Fall back only when the hub could not be CONNECTED to.** A hub that took
  the command and then answered slowly (or the answer was lost) may already
  have done it; resending it here would do it twice. That case is an error the
  person sees, never a silent second run.
* **Only the default user.** Replication carries the default user's calendar
  (sync/ARCHITECTURE.md); a different person signed in at the Mac stays on the
  Mac's own engine, or their command would land in someone else's calendar.
* **The hub's own credentials.** Its API key is `sync.api_key`, and a device
  id is ISSUED per server, so this machine enrols with the hub separately
  (`device-hub.json`, 0600, re-enrolled if the hub's address changes).
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import socket

logger = logging.getLogger(__name__)


class Unreachable(Exception):
    """The hub could not be connected to: nothing was sent, falling back is safe."""


def hub_for_commands(config) -> str | None:
    """The hub's base URL when this machine's commands should go there, else None."""
    hub = (getattr(getattr(config, "sync", None), "hub", "") or "").strip().rstrip("/")
    if not hub:
        return None
    if not hub.startswith("http"):
        hub = "http://" + hub
    try:
        from assistant.users import local_session, registry
        who = local_session.current_user()
        if who is not None and who != registry.admin_id():
            return None
    except Exception:  # noqa: BLE001 — no registry: one person, the default
        logger.debug("no user registry; commands follow the default user", exc_info=True)
    return hub


def _device_file() -> pathlib.Path:
    return pathlib.Path(os.environ.get("MACALENDAR_HUB_DEVICE_FILE")
                        or (pathlib.Path.home() / ".assistant_tools" / "device-hub.json"))


def save_identity(path: pathlib.Path, got: dict) -> None:
    """Write an issued (device_id, token) file. The token is a bearer
    credential, so the file is created 0600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(got).encode())
    finally:
        os.close(fd)


def hub_identity(hub: str, api_key: str = "") -> tuple[str, str]:
    """(device_id, token) issued by THE HUB, enrolling once. ("", "") on failure:
    the request still works, isolated rather than refused, as with the Mac's own."""
    import requests
    path = _device_file()
    try:
        got = json.loads(path.read_text())
        if got.get("device_id") and got.get("hub") == hub:
            return got["device_id"], got.get("token", "")
    except (OSError, ValueError):
        pass
    try:
        r = requests.post(f"{hub}/devices/enroll",
                          json={"source": "mac", "label": f"Mac · {socket.gethostname()}"},
                          headers={"X-API-Key": api_key} if api_key else {}, timeout=(3, 10))
        r.raise_for_status()
        got = {**r.json(), "hub": hub}
        save_identity(path, got)
        return got["device_id"], got.get("token", "")
    except Exception:  # noqa: BLE001 — enrolment is retried with the next command
        logger.debug("hub enrolment deferred", exc_info=True)
        return "", ""


def post(hub: str, path: str, body: dict, api_key: str = "", device_token: str = "",
         timeout: float = 180) -> dict:
    """POST to the hub. Raises Unreachable when it could not be connected to
    (nothing sent); any other failure is raised as it is."""
    import requests
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-API-Key"] = api_key
    if device_token:
        headers["X-Device-Token"] = device_token
    try:
        r = requests.post(hub + path, json=body, headers=headers, timeout=(3, timeout))
    except (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError) as e:
        if isinstance(e, requests.exceptions.ConnectionError) and not _never_connected(e):
            raise
        raise Unreachable(str(e)) from e
    r.raise_for_status()
    return r.json()


def _never_connected(e: Exception) -> bool:
    """Whether a ConnectionError happened before anything was sent: refused,
    no route, no such host (urllib3's NewConnectionError, of which a failed
    name lookup is one) or a connect timeout. A connection dropped while the
    hub was answering is NOT one: the command may already have run."""
    from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
    reason = getattr(e.args[0], "reason", None) if e.args else None
    return isinstance(reason, (NewConnectionError, ConnectTimeoutError))


#: What the hub's answer carries into this machine's trace bus, so the HUD and
#: its History show a command the hub read exactly as one read here.
_RESULT_KEYS = ("transcript", "boundaries", "message", "actions", "corrections", "memory_id",
                "brain", "parse", "committed", "pending_id", "uncertain_words")


def mirror_trace(hub: str, answer: dict, run: str | None) -> None:
    """Write the hub's run into this machine's trace bus (the HUD tails it).
    The result names the hub as its `server`, so feedback on it goes back there."""
    try:
        from assistant import trace_bus
        result = {k: answer[k] for k in _RESULT_KEYS if k in answer}
        result["server"] = hub
        if run:
            trace_bus.publish_result(run, result)
        trace_bus.publish("mac", answer.get("trace") or [], result, run=run)
    except Exception:  # noqa: BLE001 — the card missing a run never fails the command
        logger.warning("Could not copy the hub's run to the trace bus", exc_info=True)
