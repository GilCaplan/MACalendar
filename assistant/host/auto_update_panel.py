"""Settings ▸ Server ▸ "Automatic updates" (Gil, 2026-12-19): what each device
runs, why it has or has not moved to main, and a pause switch per device —
on the PC, which controls them all.

It talks to THIS machine's API (`/auto_update`); `api` is injectable, so tests
hand it a fake and never reach the live server.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from assistant.host.servers_panel import Api, Asker, AsksWhenShown, http_api


def _plain(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setWordWrap(True)
    return lab


def version_text(row: dict) -> str:
    sha = (row.get("installed") or "")[:8]
    if not sha:
        return "not known yet"
    return f"{sha} (newest)" if row.get("current") else sha


class AutoUpdatePanel(AsksWhenShown, QWidget):
    def __init__(self, parent=None, port: int = 8080, api: Api | None = None):
        super().__init__(parent)
        self._api = api or http_api(port)
        self._ask = Asker(self._api, self)
        self._loading = False
        self.rows: dict[str, dict] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_plain(
            "Each device moves to the newest version by itself once its own checks have passed: "
            "the PC here, the Mac over the network, the iPhone built by the Mac. A device whose "
            "checks are red, or that can't be reached, waits; the others go ahead."))

        self.timer = QCheckBox("Update devices automatically (every 15 minutes)")
        self.timer.setObjectName("auto_update_timer")
        self.timer.setToolTip("Off: devices change only when you run Update everything yourself.")
        lay.addWidget(self.timer)

        grid = QGridLayout()
        for col, title in enumerate(("Device", "Version", "Status", "")):
            head = _plain(title)
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            grid.addWidget(head, 0, col)
        for r, (device, label) in enumerate((("pc", "PC"), ("mac", "Mac"), ("iphone", "iPhone")),
                                            start=1):
            version, status = _plain(), _plain()
            paused = QCheckBox("Paused")
            paused.setObjectName(f"auto_update_pause_{device}")
            paused.setToolTip(f"Paused: the {label} stays on the version it has until you un-pause it.")
            paused.toggled.connect(lambda on, d=device: self._set(device=d, paused=bool(on)))
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(version, r, 1)
            grid.addWidget(status, r, 2)
            grid.addWidget(paused, r, 3)
            self.rows[device] = {"version": version, "status": status, "paused": paused}
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)

        self.state = _plain()
        self.state.setObjectName("auto_update_state")
        lay.addWidget(self.state)
        btns = QHBoxLayout()
        self.now_btn = QPushButton("Check now")
        self.now_btn.setObjectName("auto_update_now")
        self.now_btn.setToolTip("Look for a newer version now instead of at the next round.")
        self.now_btn.clicked.connect(lambda _c=False: self._now())
        btns.addWidget(self.now_btn)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setObjectName("auto_update_refresh")
        self.refresh_btn.clicked.connect(lambda _c=False: self.refresh())
        btns.addWidget(self.refresh_btn)
        btns.addStretch(1)
        lay.addLayout(btns)

        self.timer.toggled.connect(lambda on: self._set(timer=bool(on)))
        self.state.setText("Checking…")
        for w in (self.timer, self.now_btn, *(r["paused"] for r in self.rows.values())):  # until the server says
            w.setEnabled(False)

    # ------------------------------------------------------------------
    def _show(self, st: dict) -> None:
        self._loading = True
        try:
            if st.get("error") and "devices" not in st:
                self.state.setText(str(st["error"]))
                return
            usable = bool(st.get("available"))
            for w in (self.timer, self.now_btn, *(r["paused"] for r in self.rows.values())):
                w.setEnabled(usable)
            timer = st.get("timer") or {}
            self.timer.setChecked(bool(timer.get("on")))
            for row in st.get("devices") or []:
                ui = self.rows.get(row.get("device"))
                if not ui:
                    continue
                ui["version"].setText(version_text(row))
                status = row.get("result") or ("up to date" if row.get("current") else "-")
                ui["status"].setText(status + (f" · {row['at']}" if row.get("at") else ""))
                ui["paused"].setChecked(bool(row.get("paused")))
            if not usable:
                self.state.setText(st.get("note") or "The PC controls automatic updates.")
                return
            main = (st.get("main") or "")[:8]
            bits = [f"Newest version: {main}." if main else "The newest version can't be read right now."]
            if timer.get("on"):
                bits.append(f"Next round: {timer['next']}." if timer.get("next") else "")
            else:
                bits.append("Automatic updates are off.")
            self.state.setText(" ".join(b for b in bits if b))
        finally:
            self._loading = False

    def first(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self._ask.ask("GET", "/auto_update", then=self._show, key="state")

    def _set(self, **change) -> None:
        if self._loading:
            return
        self._ask.ask("PATCH", "/auto_update", change, then=self._changed)

    def _changed(self, got: dict) -> None:
        if got.get("error"):
            self.state.setText(str(got["error"]))
            return
        self._show(got)

    def _now(self) -> None:
        self._ask.ask("POST", "/auto_update/run", {}, then=self._started, key="now")

    def _started(self, got: dict) -> None:
        if got.get("error"):
            self.state.setText(str(got["error"]))
            return
        self._show(got)
        if got.get("message"):
            self.state.setText(str(got["message"]))
