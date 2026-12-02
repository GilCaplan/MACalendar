"""History, on the Mac (TASKS 63b): what the assistant did, on which device,
how it was asked, and what the hub fixed — the Account tab's History section.

A client of `GET /history` like every other screen (the brain is the API).
Grouped by day; expand an entry for what it did and, when the hub re-read a
phone's command and changed it, both readings. Every string is set as plain
text on a tree item, never as markup: the words are the person's own and the
device names come from outside.
"""
from __future__ import annotations

import datetime as _dt
import json
import threading
import urllib.request

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

#: The filter's choices: (value, label). "fixed" is a view, not a type.
FILTERS = (("all", "Everything"), ("voice", "Spoken"), ("text", "Typed"),
           ("prompt", "Other prompts"), ("manual", "By hand"), ("upload", "Uploaded"),
           ("photo_search", "Photo searches"), ("fixed", "Fixed by the hub"))
_KIND = {"voice": "Spoken", "text": "Typed", "prompt": "Prompt", "manual": "By hand",
         "upload": "Uploaded", "photo_search": "Photo search"}
#: Done in an editor or a JSON upload (TASKS 63d): nothing was said, so the
#: row's heading is what was done.
_NOT_SAID = ("manual", "upload")


def fetch_history(port: int, headers: dict, days: int = 30) -> list[dict]:
    """GET /history: from the hub on a replica (one brain, 2026-12-01: commands
    made at the Mac are read and recorded there), from this machine's own API
    otherwise. [] when it cannot be reached."""
    from assistant.intent.remote_memory import hub_and_key
    hub, key = hub_and_key()
    if hub:
        base, headers = hub, ({"X-API-Key": key} if key else {})
    else:
        base = f"http://127.0.0.1:{port}"
    req = urllib.request.Request(f"{base}/history?days={int(days)}&limit=500", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            got = json.loads(r.read().decode() or "{}")
    except Exception:               # noqa: BLE001 — unreachable, refused, garbled: show nothing
        return []
    entries = got.get("entries") if isinstance(got, dict) else None
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _day(at: str) -> str:
    try:
        when = _dt.datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return "Unknown day"
    today = _dt.date.today()
    if when.date() == today:
        return "Today"
    if when.date() == today - _dt.timedelta(days=1):
        return "Yesterday"
    return when.strftime("%A %-d %B")


def _clock(at: str) -> str:
    try:
        return _dt.datetime.fromisoformat(at).strftime("%H:%M")
    except (TypeError, ValueError):
        return "--:--"


def _text(value, limit: int = 300) -> str:
    """A stored value as one line of plain text, capped."""
    s = " ".join(str(value or "").split())
    return s if len(s) <= limit else s[:limit - 1] + "…"


class HistoryView(QWidget):
    loaded = pyqtSignal(list)

    def __init__(self, parent=None, *, fetch=None) -> None:
        super().__init__(parent)
        self._fetch = fetch
        self._entries: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.filter_combo = QComboBox()
        for value, label in FILTERS:
            self.filter_combo.addItem(label, value)
        self.refresh_button = QPushButton("Refresh")
        row.addWidget(self.filter_combo)
        row.addStretch(1)
        row.addWidget(self.refresh_button)
        lay.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(220)
        lay.addWidget(self.tree)
        self.empty = QLabel("Nothing yet. Commands you give, spoken or typed, appear here.")
        self.empty.setWordWrap(True)
        lay.addWidget(self.empty)
        self.filter_combo.currentIndexChanged.connect(lambda _i: self._render())
        self.refresh_button.clicked.connect(lambda: self.reload())
        self.loaded.connect(self._show)

    def reload(self) -> None:
        """Fetch in the background; the tree redraws when the answer lands."""
        fetch = self._fetch
        if fetch is None:
            return

        def _work() -> None:
            got = fetch()
            try:
                self.loaded.emit(got)
            except RuntimeError:     # the widget closed while this ran
                pass
        threading.Thread(target=_work, daemon=True).start()

    def reload_now(self) -> None:
        """Fetch on this thread (tests, and a first paint that must not flicker)."""
        if self._fetch is not None:
            self._show(self._fetch())

    def _show(self, entries: list) -> None:
        self._entries = list(entries or [])
        self._render()

    def _render(self) -> None:
        want = self.filter_combo.currentData()
        rows = [e for e in self._entries
                if want == "all" or (want == "fixed" and e.get("fixed"))
                or e.get("type") == want]
        self.tree.clear()
        self.empty.setVisible(not rows)
        days: dict[str, QTreeWidgetItem] = {}
        for e in rows:
            day = _day(e.get("at", ""))
            if day not in days:
                days[day] = QTreeWidgetItem(self.tree, [day])
                days[day].setExpanded(True)
            mark = "" if e.get("ok", True) else "  (did not work)"
            not_said = e.get("type") in _NOT_SAID
            words = _text(e.get("did") if not_said else e.get("said"), 120)
            head = (f"{_clock(e.get('at', ''))}  {_KIND.get(e.get('type'), 'Prompt')} on "
                    f"{_text(e.get('device'), 60)}: {words}{mark}")
            if e.get("fixed"):
                head += f"  [fixed by {_text(e['fixed'].get('by'), 60)}]"
            item = QTreeWidgetItem(days[day], [head])
            item.setData(0, 0x0100, e.get("id"))             # Qt.UserRole
            if not not_said:
                QTreeWidgetItem(item, ["Did: " + (_text(e.get("did")) or "nothing")])
            for c in e.get("changes") or []:
                QTreeWidgetItem(item, [f"Changed: {_text(c.get('action'), 40)} "
                                       f"{_text(c.get('record_type'), 20)} {c.get('record_id')}"])
            fix = e.get("fixed")
            if fix:
                QTreeWidgetItem(item, ["The phone heard: " + _text(fix.get("phone_said"))])
                QTreeWidgetItem(item, ["The hub read: " + _text(fix.get("hub_said"))])
                fields = (fix.get("differences") or {}).get("fields") or []
                if isinstance(fields, dict):            # {field: [before, after]}
                    for field, pair in fields.items():
                        if isinstance(pair, (list, tuple)) and len(pair) == 2:
                            QTreeWidgetItem(item, [f"{_text(field, 30)}: {_text(pair[0], 60)} "
                                                   f"became {_text(pair[1], 60)}"])
                elif isinstance(fields, list) and fields:
                    # What the offline reconcile actually stores: the names of
                    # the fields that differed (offline/reconcile.py). Read as
                    # a dict, it crashed the window on start once a real
                    # corrected reading reached History (2026-12-02).
                    QTreeWidgetItem(item, ["Differed in: " + ", ".join(
                        _text(f, 30) for f in fields[:12] if isinstance(f, str))])
