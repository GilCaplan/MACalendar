"""Settings ▸ Server ▸ "Automatic updates" (Gil, 2026-12-19): what each device
runs, why it has or has not moved to main, and a pause switch per device —
on the PC, which controls them all.

It talks to THIS machine's API (`/auto_update`); `api` is injectable, so tests
hand it a fake and never reach the live server.
"""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from assistant.host.servers_panel import Api, DevicePanel, plain_label


def version_text(row: dict) -> str:
    sha = (row.get("installed") or "")[:8]
    if not sha:
        return "not known yet"
    return f"{sha} (newest)" if row.get("current") else sha


class AutoUpdatePanel(DevicePanel):
    PATH, NOW = "/auto_update", "/auto_update/run"

    def __init__(self, parent=None, port: int = 8080, api: Api | None = None):
        super().__init__(parent, port, api)
        self.rows: dict[str, dict] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(plain_label(
            "Each device moves to the newest version by itself once its own checks have passed: "
            "the PC here, the Mac over the network, the iPhone built by the Mac. A device whose "
            "checks are red, or that can't be reached, waits; the others go ahead."))

        self.timer = QCheckBox("Update devices automatically (every 15 minutes)")
        self.timer.setObjectName("auto_update_timer")
        self.timer.setToolTip("Off: devices change only when you run Update everything yourself.")
        lay.addWidget(self.timer)

        grid = QGridLayout()
        for col, title in enumerate(("Device", "Version", "Status", "")):
            head = plain_label(title)
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            grid.addWidget(head, 0, col)
        for r, (device, label) in enumerate((("pc", "PC"), ("mac", "Mac"), ("iphone", "iPhone")),
                                            start=1):
            version, status = plain_label(), plain_label()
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

        self.state = plain_label()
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

        row = QHBoxLayout()
        row.addWidget(QLabel("Backups"))
        self.backups = QComboBox()
        self.backups.setObjectName("backup_pick")
        self.backups.setToolTip("A copy of your data is made every day and before each update, and kept on the Mac too.")
        row.addWidget(self.backups)
        self.restore_btn = QPushButton("Restore…")
        self.restore_btn.setObjectName("backup_restore")
        self.restore_btn.clicked.connect(lambda _c=False: self._restore())
        row.addWidget(self.restore_btn)
        row.addStretch(1)
        lay.addLayout(row)

        self.timer.toggled.connect(lambda on: self._set(timer=bool(on)))
        self.state.setText("Checking…")
        for w in (self.timer, self.now_btn, *(r["paused"] for r in self.rows.values())):  # until the server says
            w.setEnabled(False)

    def _restore(self) -> None:
        name = self.backups.currentText()
        if QMessageBox.question(self, "Restore a backup", f"Put everything back as it was in {name}?\n\n"
                                "What you changed since then goes, on every device. A copy of today is "
                                "made first, so this can be undone.") == QMessageBox.StandardButton.Yes:
            self._ask.ask("POST", "/backups/restore", {"name": name}, then=self._changed, key="restore")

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
            self.backups.clear()
            self.backups.addItems(st.get("backups") or [])
            self.restore_btn.setEnabled(bool(st.get("backups")))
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
