"""Automatic updates — HTTP only, for Settings ▸ Server on the PC.

    GET   /auto_update          main's commit, the timer, and each device: what it
                                runs, the last outcome, paused or not
    PATCH /auto_update          {device: pc|mac|iphone|all, paused: bool}
                                or {timer: bool} (turn the 15-minute rounds on/off)
    POST  /auto_update/run      a round now, in the background
    POST  /backups/restore      {name}: this user's data as it was in that copy

The PC controls every device (Gil, 2026-12-19), so these answer on the PC; a
Mac says so instead of pretending. Changing anything is the admin's, as the
auto-reinstall's controls are. The work itself is auto_update.py.
"""
from __future__ import annotations

import sqlite3

from flask import jsonify, request

from assistant.host import auto_update, backup
from assistant.host.autoreload_routes import _admin_gate
from assistant.sync import replica as sync
from assistant.users import current, registry

ON_MAC = ("The PC controls automatic updates for every device: open Settings ▸ Server "
          "on the PC.")


def _err(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


def _refused():
    """The admin gate, then "only the PC": an error response, or None to go on."""
    err = _admin_gate()
    if err:
        return err
    if not auto_update.snapshot(head="", timer=lambda: {})["available"]:
        return _err(ON_MAC, 409)
    return None


def _snapshot():
    snap = auto_update.snapshot()
    if not snap["available"]:
        snap["note"] = f"{ON_MAC} {sync.report().get('text', '')}".strip()
    snap["backups"] = backup.names() if snap["available"] else []
    return jsonify(snap)


def register(app) -> None:
    @app.get("/auto_update")
    def auto_update_status():
        return _snapshot()

    @app.patch("/auto_update")
    def auto_update_change():
        err = _refused()
        if err:
            return err
        b = request.get_json(silent=True)
        b = b if isinstance(b, dict) else {}
        if "timer" in b:
            if not isinstance(b["timer"], bool):
                return _err("timer is true or false")
            if b["timer"]:
                auto_update.install()
            else:
                auto_update.uninstall()
        if "paused" in b:
            device = b.get("device")
            if device not in (*auto_update.DEVICES, "all"):
                return _err("device is pc, mac, iphone or all")
            if not isinstance(b["paused"], bool):
                return _err("paused is true or false")
            auto_update.set_paused(device, b["paused"])
        return _snapshot()

    @app.post("/backups/restore")
    def backup_restore():
        """{name}: this user's stores as they were in that copy (`backup.restore`)."""
        err = _refused()
        if err:
            return err
        name = str((request.get_json(silent=True) or {}).get("name") or "")
        try:
            kept = backup.restore(name, current() or registry.admin_id() or "")
        except (OSError, sqlite3.Error) as e:
            return _err(str(e), 404 if isinstance(e, FileNotFoundError) else 500)
        return jsonify({**_snapshot().get_json(), "message": f"Restored {name}. What was here before is kept as {kept}."})

    @app.post("/auto_update/run")
    def auto_update_run():
        err = _refused()
        if err:
            return err
        message = auto_update.run_now()
        snap = auto_update.snapshot()
        return jsonify({**snap, "message": message})
