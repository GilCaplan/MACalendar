"""The iPhone auto-reinstall over HTTP (TASKS 66): HTTP only, no parsing.

    GET   /autoreload          its state: on, every how many days, check interval, last good install …
    PATCH /autoreload          {enabled?, days?, interval_minutes?}
    POST  /autoreload/now      reinstall now (in the background)

Answered on the machine that runs the agent (a Mac that can build). Anywhere
else (the PC) the request goes to a replica the hub knows from its sync
(`/sync/replicas`, addresses the replica itself reported), never to an address
taken from the request; `?here=1` marks a forwarded call so it never travels
twice. Changing it from another machine needs the admin, like the server log.
"""
from __future__ import annotations

import logging
import time

from flask import jsonify, request

from assistant.host import autoreload
from assistant.pairing.routes import is_local

logger = logging.getLogger(__name__)


def _err(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


def _from_my_hub() -> bool:
    """The request comes from this machine's own sync hub (`sync.hub` in its
    config). The hub forwards the controls it was given (its own Settings, or
    a phone it already checked for the admin); over Tailscale an address is
    tied to its machine, so the hub's address is the hub. Found 2026-12-01:
    without this, every change made on the PC or the phone was refused by the
    Mac with "log in first", the session being the PC's, not the Mac's."""
    try:
        from urllib.parse import urlsplit

        from assistant.config import load_config
        hub = (load_config().sync.hub or "").strip()
        host = urlsplit(hub if "//" in hub else "http://" + hub).hostname if hub else None
    except Exception:  # noqa: BLE001 — no config: no hub to trust
        return False
    return bool(host) and request.remote_addr == host


def _admin_gate():
    from assistant.users import registry
    if not is_local() and not _from_my_hub() and registry.exists():
        from assistant.users.routes import _need_admin
        _uid, err = _need_admin()
        return err
    return None


def _replica_urls() -> list[tuple[str, list[str]]]:
    try:
        from assistant.sync.routes import known_replicas
        return [(r["name"], r["urls"]) for r in known_replicas()]
    except Exception:  # noqa: BLE001 — no sync set up: nobody to ask
        logger.debug("no replicas to ask about the auto-reinstall", exc_info=True)
        return []


#: How long a Mac that did not answer is believed away. Every Settings ▸
#: Server look used to try it again, 3 s per address it reported, so the page
#: waited 6 s whenever the Mac was asleep (Gil, 2026-12-22). A CHANGE (PATCH,
#: POST) always tries again: it was asked for, and the Mac may be back.
AWAY_S = 60.0
_away_until = 0.0


def _forward(method: str, path: str, body: dict | None):
    """The first replica that answers; (answer, its name) or (None, None)."""
    global _away_until
    if method == "GET" and time.monotonic() < _away_until:
        return None, None, 503
    got = _ask_replicas(method, path, body)
    _away_until = time.monotonic() + AWAY_S if got[0] is None else 0.0
    return got


def _ask_replicas(method: str, path: str, body: dict | None):
    import requests
    for name, urls in _replica_urls():
        for url in urls:
            if not str(url).startswith("http"):
                continue
            try:
                r = requests.request(method, f"{url.rstrip('/')}{path}?here=1", json=body,
                                     timeout=(3, 10))
            except requests.exceptions.RequestException:
                continue
            try:
                return r.json(), name, r.status_code
            except ValueError:
                continue
    return None, None, 503


NOT_HERE = ("Only a Mac can rebuild the iPhone app, and no Mac that syncs with this computer "
            "is answering right now.")


def _answer(method: str, path: str, body: dict | None, local):
    if autoreload.available():
        return jsonify({**local(), "machine": "this"})
    if request.args.get("here") == "1":
        return _err("This computer cannot build the iPhone app.", 404)
    got, name, code = _forward(method, path, body)
    if got is None:
        return jsonify({"available": False, "machine": None, "note": NOT_HERE})
    if code >= 400:
        return jsonify(got), code
    return jsonify({**got, "machine": name})


def register(app) -> None:
    @app.get("/autoreload")
    def autoreload_status():
        return _answer("GET", "/autoreload", None, autoreload.status)

    @app.patch("/autoreload")
    def autoreload_update():
        err = _admin_gate()
        if err:
            return err
        b = request.get_json(silent=True)
        b = b if isinstance(b, dict) else {}
        kw = {}
        try:
            if "enabled" in b:
                if not isinstance(b["enabled"], bool):
                    raise ValueError("enabled is true or false")
                kw["enabled"] = b["enabled"]
            for k in ("days", "interval_minutes"):
                if k in b:
                    if isinstance(b[k], bool) or not isinstance(b[k], int):
                        raise ValueError(f"{k} is a whole number")
                    kw[k] = b[k]
            if kw and autoreload.available():
                autoreload.update(**kw)
        except ValueError as e:
            return _err(str(e))
        return _answer("PATCH", "/autoreload", kw, autoreload.status)

    @app.post("/autoreload/now")
    def autoreload_now():
        err = _admin_gate()
        if err:
            return err
        return _answer("POST", "/autoreload/now", {}, lambda: {**autoreload.status(),
                                                             "message": autoreload.run_now()})
