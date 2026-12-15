"""Settings ▸ GPU: which graphics card each model runs on (assistant/gpu/).

Gil, 2026-12-15: "choose what its using and which models through ollama
models and match which gpu each model uses given whats connected ... an auto
mode if i dont want to and let it decide itself."

It shows what THIS computer's API reports (``GET /gpu``) and saves each change
as it is made (``PUT /gpu``), like the Servers panel; ``api`` is injectable so
tests hand it a fake and never reach the live server. A computer with no
NVIDIA card gets one sentence saying so, and nothing to choose.
"""
from __future__ import annotations

import html

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from assistant.host.servers_panel import Api, http_api

NO_CARDS = {
    "apple": "This Mac has one graphics chip, shared with the processor, and Ollama "
             "always uses it — there are no cards to choose between.",
    "none": "No NVIDIA graphics card was found on this computer, so models run on "
            "the processor. (A card that dropped off is not listed until it is back.)",
}


def gb(mib) -> str:
    return "?" if mib is None else f"{mib / 1024:.1f} GB"


def card_line(c: dict) -> str:
    bits = [f"{c['name']} (card {c['index']})",
            f"{gb(c.get('free_mib'))} free of {gb(c.get('total_mib'))}"]
    if c.get("temp_c") is not None:
        bits.append(f"{c['temp_c']}°C")
    if c.get("power_w") is not None:
        bits.append(f"{c['power_w']} W")
    return " · ".join(bits)


class GpuPanel(QWidget):
    def __init__(self, parent=None, port: int = 8080, api: Api | None = None):
        super().__init__(parent)
        self._api = api or http_api(port)
        self.state: dict = {}
        self._filling = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)

        self.cards_box = QVBoxLayout()
        lay.addLayout(self.cards_box)
        self.card_checks: list[QCheckBox] = []

        row = QHBoxLayout()
        row.addWidget(QLabel("Models run:"))
        self.mode = QComboBox()
        self.mode.setObjectName("gpu_mode")
        self.mode.setToolTip(
            "Ollama decides: as before, the app touches nothing.\n"
            "Keep models off the cards: everything runs on the processor, "
            "leaving the cards free for other work.\n"
            "Automatic: each model goes to the card already holding it, else the "
            "card with the most room; one too big for any card is split across them.\n"
            "I choose per model: pick a card for each below; one left on "
            "Automatic is placed as above.")
        self.mode.currentIndexChanged.connect(lambda _i: self._mode_picked())
        row.addWidget(self.mode, 1)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(lambda: self.reload())
        row.addWidget(self.refresh_btn)
        lay.addLayout(row)

        self.table = QTableWidget(0, 4)
        self.table.setObjectName("gpu_models")
        self.table.setHorizontalHeaderLabels(["Model", "Size", "Runs on", "Now"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(180)
        lay.addWidget(self.table, 1)

        self.error = QLabel("")
        self.error.setStyleSheet("color: #e5484d;")
        self.error.setWordWrap(True)
        self.error.hide()
        lay.addWidget(self.error)
        self.reload()

    # -- loading -----------------------------------------------------------------
    def reload(self) -> None:
        self.show_state(self._api("GET", "/gpu"))

    def show_state(self, got: dict) -> None:
        if got.get("error") or "mode" not in got:
            self.error.setText(got.get("error") or "The server isn't answering.")
            self.error.show()
            return
        self.error.hide()
        self.state = got
        self._filling = True
        try:
            self._fill_cards(got)
            self._fill_mode(got)
            self._fill_models(got)
        finally:
            self._filling = False

    def _fill_cards(self, got: dict) -> None:
        for cb in self.card_checks:
            cb.setParent(None)
        self.card_checks = []
        cards = got.get("cards") or []
        if not cards:
            self.summary.setText(NO_CARDS.get(got.get("kind"), NO_CARDS["none"]))
            return
        self.summary.setText(f"{len(cards)} graphics card{'s' if len(cards) > 1 else ''} "
                             "connected. Untick one to keep models off it.")
        for c in cards:
            cb = QCheckBox(card_line(c))
            cb.setObjectName(f"gpu_card_{c['index']}")
            cb.setChecked(bool(c.get("on")))
            cb.toggled.connect(lambda _on: self._cards_picked())
            self.cards_box.addWidget(cb)
            self.card_checks.append(cb)

    def _fill_mode(self, got: dict) -> None:
        self.mode.clear()
        for m in got.get("modes", []):
            self.mode.addItem(m["text"], m["id"])
        self.mode.setCurrentIndex(max(0, self.mode.findData(got["mode"])))

    def _where(self, where: str) -> str:
        names = {c["uuid"]: c["name"] for c in self.state.get("cards", [])}
        return {"ollama": "Ollama decides", "cpu": "the processor",
                "all": "all cards"}.get(where) or names.get(where, where)

    def _fill_models(self, got: dict) -> None:
        manual = got["mode"] == "manual"
        models = got.get("models", [])
        self.table.setRowCount(len(models))
        for r, m in enumerate(models):
            self.table.setItem(r, 0, QTableWidgetItem(m["name"]))
            size = QTableWidgetItem(gb(m.get("size_mib")))
            size.setToolTip(f"needs about {gb(m.get('need_mib'))} with its working memory")
            self.table.setItem(r, 1, size)
            pick = QComboBox()
            pick.addItem("Automatic", "auto")
            for c in got.get("cards", []):
                pick.addItem(f"{c['name']} (card {c['index']})", c["uuid"])
            if len(got.get("cards", [])) > 1:
                pick.addItem("All cards (split)", "all")
            pick.addItem("Processor (no card)", "cpu")
            i = pick.findData(m.get("choice", "auto"))
            pick.setCurrentIndex(max(0, i))
            pick.setEnabled(manual and bool(got.get("cards")))
            pick.currentIndexChanged.connect(
                lambda _i, name=m["name"], box=pick: self._model_picked(name, box.currentData()))
            self.table.setCellWidget(r, 2, pick)
            now = QTableWidgetItem(self._where(m["where"]))
            loaded = ", ".join(self._where(w) for w in m.get("loaded", []))
            now.setToolTip(html.escape(m.get("why", "")) + (f"\nloaded now: {loaded}" if loaded else ""))
            self.table.setItem(r, 3, now)
        self.table.setColumnHidden(2, not got.get("cards"))

    # -- changing ------------------------------------------------------------------
    def _put(self, body: dict) -> None:
        self.show_state(self._api("PUT", "/gpu", body))

    def _mode_picked(self) -> None:
        if not self._filling and self.mode.currentData():
            self._put({"mode": self.mode.currentData()})

    def _cards_picked(self) -> None:
        if self._filling:
            return
        cards = self.state.get("cards", [])
        self._put({"off": [c["uuid"] for c, cb in zip(cards, self.card_checks) if not cb.isChecked()]})

    def _model_picked(self, name: str, choice: str) -> None:
        if not self._filling:
            self._put({"models": {name: choice}})
