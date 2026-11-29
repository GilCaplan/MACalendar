"""Enrolled devices, renameable (TASKS 62): the Account tab's list of every
device that has enrolled with this server, with the name History shows for
it and a Rename button.

A client of the API like every other screen: `GET /devices` for the list,
`POST /devices/<id>/rename` for a new name (the server cleans it). A device
names itself when it enrols, so every name here came from outside: each is
set as plain text, never as markup.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

_KIND = {"ios": "iPhone", "mac": "computer", "test": "test"}


def _api(path: str, port: int, headers: dict, body: dict | None = None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={**headers, "Content-Type": "application/json"},
                                 method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode() or "{}")


def fetch_devices(port: int, headers: dict) -> dict:
    """{device_id: entry} from the local API; {} when it cannot be reached."""
    try:
        got = _api("/devices", port, headers)
    except Exception:               # noqa: BLE001 — unreachable, refused, garbled: show nothing
        logger.debug("Enrolled devices: GET /devices failed", exc_info=True)
        return {}
    devices = got.get("devices") if isinstance(got, dict) else None
    return {k: v for k, v in devices.items() if isinstance(v, dict)} if isinstance(devices, dict) else {}


def rename_device(device_id: str, label: str, port: int, headers: dict) -> str | None:
    """None on success, else what to tell the person (fixed text)."""
    try:
        _api(f"/devices/{urllib.parse.quote(device_id, safe='')}/rename", port, headers,
             {"label": label})
        return None
    except urllib.error.HTTPError as e:
        return "That name is empty." if e.code == 400 else "The server did not take the name."
    except (OSError, ValueError):
        return "The server isn't answering."


class DeviceList(QWidget):
    """Rows of (name, kind, last seen, Rename). `fetch()` and
    `rename(id, label)` are injected so tests never touch the live API."""

    def __init__(self, parent=None, *, fetch, rename, ask=None) -> None:
        super().__init__(parent)
        self._fetch, self._rename = fetch, rename
        self._ask = ask or self._ask_name
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self.note = QLabel("")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.rename_buttons: dict[str, QPushButton] = {}
        self.reload()

    def reload(self) -> None:
        while self._lay.count():
            it = self._lay.takeAt(0)
            if it.widget() is not None and it.widget() is not self.note:
                it.widget().deleteLater()
        self.rename_buttons = {}
        devices = self._fetch()
        if not devices:
            empty = QLabel("No devices have enrolled yet, or the server isn't answering.")
            empty.setTextFormat(Qt.TextFormat.PlainText)
            self._lay.addWidget(empty)
        for did, d in sorted(devices.items(), key=lambda kv: -(kv[1].get("last_seen") or 0)):
            self._lay.addWidget(self._row(did, d))
        self._lay.addWidget(self.note)

    def _row(self, did: str, d: dict) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        seen = d.get("last_seen") or 0
        when = _dt.datetime.fromtimestamp(seen).strftime("%d %b %H:%M") if seen else "never"
        kind = _KIND.get(str(d.get("source") or ""), "device")
        text = f"{d.get('label') or did} — {kind}, last seen {when}"
        if d.get("revoked"):
            text += " (revoked)"
        name = QLabel(text)
        name.setTextFormat(Qt.TextFormat.PlainText)     # a device names itself: never markup
        row.addWidget(name, 1)
        btn = QPushButton("Rename…")
        current = str(d.get("label") or "")
        btn.clicked.connect(lambda _=False, i=did, cur=current: self.rename(i, cur))
        self.rename_buttons[did] = btn
        row.addWidget(btn)
        return w

    def _ask_name(self, current: str) -> str | None:
        text, ok = QInputDialog.getText(self, "Rename device", "Name:", text=current)
        return text if ok else None

    def rename(self, device_id: str, current: str) -> None:
        name = self._ask(current)
        if name is None or not name.strip() or name.strip() == current:
            return
        err = self._rename(device_id, name.strip())
        self.note.setText(err or "Renamed. History shows the new name from now on.")
        if err is None:
            self.reload()
