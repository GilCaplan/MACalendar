"""Settings ▸ Server ▸ "Keep the iPhone app installed" (TASKS 66): the
auto-reinstall's state and its three settings, on the Mac and the PC alike.

It talks to THIS machine's API (`/autoreload`), which answers on the Mac that
runs the agent and asks that Mac from anywhere else, so both computers show
and change the same thing.
"""
from __future__ import annotations

import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from assistant.host.autoreload import DAYS_RANGE, INTERVAL_RANGE
from assistant.host.servers_panel import Api, Asker, AsksWhenShown, http_api


def _when(epoch) -> str:
    if not epoch:
        return "never"
    return datetime.datetime.fromtimestamp(int(epoch)).strftime("%a %-d %b, %H:%M")


def _plain(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setWordWrap(True)
    return lab


class AutoreloadPanel(AsksWhenShown, QWidget):
    def __init__(self, parent=None, port: int = 8080, api: Api | None = None):
        super().__init__(parent)
        self._api = api or http_api(port)
        self._ask = Asker(self._api, self)
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_plain(
            "The phone app is signed with a free Apple ID, which expires about every 7 days. "
            "The Mac rebuilds and reinstalls it before then, by itself, when the phone is nearby."))

        self.enabled = QCheckBox("Keep the iPhone app installed automatically")
        self.enabled.setObjectName("autoreload_enabled")
        self.enabled.setToolTip("On: the Mac reinstalls the app before its weekly signing runs out. "
                                "Off: you reinstall it yourself (Update everything).")
        lay.addWidget(self.enabled)

        row = QHBoxLayout()
        row.addWidget(QLabel("Reinstall every"))
        self.days = QSpinBox()
        self.days.setObjectName("autoreload_days")
        self.days.setRange(*DAYS_RANGE)
        self.days.setSuffix(" days")
        self.days.setToolTip("Days since the last good install. 6 leaves a day to spare before it expires.")
        row.addWidget(self.days)
        row.addWidget(QLabel("checking every"))
        self.interval = QSpinBox()
        self.interval.setObjectName("autoreload_interval")
        self.interval.setRange(*INTERVAL_RANGE)
        self.interval.setSingleStep(15)
        self.interval.setSuffix(" min")
        self.interval.setToolTip("How often the Mac looks whether one is due and the phone is reachable.")
        row.addWidget(self.interval)
        row.addStretch(1)
        lay.addLayout(row)

        self.state = _plain()
        self.state.setObjectName("autoreload_state")
        lay.addWidget(self.state)
        btns = QHBoxLayout()
        self.now_btn = QPushButton("Reinstall now")
        self.now_btn.setObjectName("autoreload_now")
        self.now_btn.clicked.connect(lambda _c=False: self._now())
        btns.addWidget(self.now_btn)
        btns.addStretch(1)
        lay.addLayout(btns)

        self.enabled.toggled.connect(lambda on: self._set(enabled=bool(on)))
        self.days.editingFinished.connect(lambda: self._set(days=self.days.value()))
        self.interval.editingFinished.connect(lambda: self._set(interval_minutes=self.interval.value()))
        self.state.setText("Checking…")
        for w in (self.enabled, self.days, self.interval, self.now_btn):  # until the server says
            w.setEnabled(False)

    # ------------------------------------------------------------------
    def _show(self, st: dict) -> None:
        self._loading = True
        try:
            usable = bool(st.get("available"))
            for w in (self.enabled, self.days, self.interval, self.now_btn):
                w.setEnabled(usable)
            if not usable:
                self.state.setText(st.get("note") or st.get("error")
                                   or "Only a Mac can rebuild the iPhone app.")
                return
            self.enabled.setChecked(bool(st.get("enabled")))
            self.days.setValue(int(st.get("days") or 6))
            self.interval.setValue(int(st.get("interval_minutes") or 60))
            where = "this Mac" if st.get("machine") == "this" else f"the Mac ({st.get('machine')})"
            lines = [f"Runs on {where}. Last good install: {_when(st.get('last_good'))}."]
            if st.get("last_try") and st.get("last_result") not in (None, "ok"):
                lines.append(f"Last try {_when(st.get('last_try'))}: {st['last_result']}.")
            if st.get("running"):
                lines.append("A reinstall is running now.")
            elif st.get("enabled"):
                lines.append(f"Next due: {_when(st.get('next_due'))}" if st.get("next_due")
                             else "Next: at the next check.")
            if not st.get("phone_chosen"):
                lines.append("No iPhone is chosen yet: pair it with the Mac in Xcode once.")
            self.state.setText(" ".join(lines))
        finally:
            self._loading = False

    def first(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self._ask.ask("GET", "/autoreload", then=self._show, key="state")

    def _set(self, **change) -> None:
        if self._loading:
            return
        self._ask.ask("PATCH", "/autoreload", change, then=self._changed)

    def _changed(self, got: dict) -> None:
        if got.get("error"):
            self.state.setText(str(got["error"]))
            return
        self._show(got)

    def _now(self) -> None:
        self._ask.ask("POST", "/autoreload/now", {}, then=self._started, key="now")

    def _started(self, got: dict) -> None:
        if got.get("error"):                    # refused or unreachable: say why, keep the state shown
            self.state.setText(str(got["error"]))
            return
        self._show(got)
        if got.get("message"):
            self.state.setText(str(got["message"]))
