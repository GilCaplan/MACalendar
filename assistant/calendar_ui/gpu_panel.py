"""Settings ▸ GPU: where each model runs, on THIS computer (assistant/gpu/).

Gil, 2026-12-15: "choose what its using and which models through ollama
models and match which gpu each model uses given whats connected ... an auto
mode if i dont want to and let it decide itself"; "also support the
integrated cpu and other types of gpu's or cpu's"; "split by device";
"if certain gpu/cpu doesnt have enough space/ram to run the model then dont
let user press it and show mini dashboard of whats available in each gpu/cpu
... similar to resource tab".

So: one TILE per device — every GPU, discrete or integrated, and the
processor — with a memory bar and its temperature, power and load; then each
model with a device list in which a device without room for it is greyed out
and says why. Every reading is this computer's own (``GET /gpu`` on its own
API); each change is saved as it is made (``PUT /gpu``). ``api`` is
injectable: tests hand it a fake and never reach the live server.
"""
from __future__ import annotations

import html

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui.info_tip import MUTED
from assistant.host.servers_panel import Api, Asker, AsksWhenShown, http_api

NO_GPU = ("No graphics card is answering. Models never run on the processor, so what "
          "needs one waits until a card is back; simple commands still work. "
          "(A card that dropped off is not listed until the computer restarts.)")
KIND = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel", "apple": "Apple", "cpu": "Processor"}


def gb(mib) -> str:
    return "?" if mib is None else f"{mib / 1024:.1f} GB"


def _narrow(box: QComboBox) -> None:
    """As wide as its place, not as its longest choice: that pushed the page's right side out of sight."""
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(16)


def stats_line(d: dict) -> str:
    """'8.3 GB free of 16.0 GB · 62°C · 77 W · 12% busy' — what it has."""
    bits = [f"{gb(d.get('free_mib'))} free of {gb(d.get('total_mib'))}"]
    if d.get("cores"):
        bits.append(f"{d['cores']} threads")
    if d.get("temp_c") is not None:
        bits.append(f"{d['temp_c']}°C")
    if d.get("power_w") is not None:
        bits.append(f"{d['power_w']} W")
    if d.get("util") is not None:
        bits.append(f"{d['util']}% busy")
    if d.get("reserve_mib"):
        bits.append(f"{gb(d['reserve_mib'])} always kept free")
    if d.get("game"):
        bits.append(f"game: {d['game']}")
    return " · ".join(bits)


def badge(d: dict) -> str:
    if d.get("kind") == "cpu":
        return "processor · always available"
    bits = [KIND.get(d.get("kind"), d.get("kind", "")),
            "integrated, shares the computer's memory" if d.get("integrated") else "graphics card",
            {"cuda": "CUDA", "rocm": "ROCm", "vulkan": "Vulkan", "metal": "Metal"}.get(
                d.get("backend"), d.get("backend") or "")]
    return " · ".join(b for b in bits if b)


class DeviceTile(QFrame):
    """One device's mini dashboard. A GPU's tile has a 'Use' switch; the
    processor's has none: only the app's small parts use it, never a model."""

    def __init__(self, d: dict, on_toggle=None, parent=None):
        super().__init__(parent)
        self.device = d
        self.setObjectName(f"gpu_tile_{d['id']}")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        g = QGridLayout(self)
        g.setContentsMargins(10, 8, 10, 8)
        g.setVerticalSpacing(4)
        g.addWidget(QLabel(f"<b>{html.escape(d.get('name') or '')}</b>"), 0, 0)
        self.use = None
        if d.get("kind") != "cpu":
            self.use = QCheckBox("Use")
            self.use.setObjectName(f"gpu_use_{d['id']}")
            self.use.setChecked(bool(d.get("on", True)) and bool(d.get("usable", True)))
            self.use.setEnabled(bool(d.get("usable", True)))
            self.use.setToolTip("Untick to keep every model off this device.")
            if on_toggle:
                self.use.toggled.connect(lambda _on: on_toggle())
            g.addWidget(self.use, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
        sub = QLabel(badge(d))
        sub.setStyleSheet(MUTED + " font-size: 11px;")
        sub.setWordWrap(True)
        g.addWidget(sub, 1, 0, 1, 2)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        total, free = d.get("total_mib"), d.get("free_mib")
        self.bar.setRange(0, max(int(total or 1), 1))
        self.bar.setValue(int(total - free) if total and free is not None else 0)
        self.bar.setAccessibleName(f"{d.get('name')} memory in use")
        g.addWidget(self.bar, 2, 0, 1, 2)
        self.stats = QLabel(stats_line(d))
        self.stats.setStyleSheet("font-size: 11px;")
        self.stats.setWordWrap(True)             # two tiles side by side were cut at the right
        g.addWidget(self.stats, 3, 0, 1, 2)
        if not d.get("usable", True):
            why = QLabel(f"Can't be used: {d.get('why') or ''}")
            why.setTextFormat(Qt.TextFormat.PlainText)
            why.setStyleSheet("color: #e5484d; font-size: 11px;")
            why.setWordWrap(True)
            g.addWidget(why, 4, 0, 1, 2)


class GpuPanel(AsksWhenShown, QWidget):
    def __init__(self, parent=None, port: int = 8080, api: Api | None = None):
        super().__init__(parent)
        self._api = api or http_api(port)
        self._ask = Asker(self._api, self)
        self.state: dict = {}
        self._filling = False
        self.tiles: list[DeviceTile] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)

        self.tiles_box = QGridLayout()
        self.tiles_box.setSpacing(8)
        lay.addLayout(self.tiles_box)

        row = QHBoxLayout()
        row.addWidget(QLabel("Models run:"))
        self.mode = QComboBox()
        self.mode.setObjectName("gpu_mode")
        _narrow(self.mode)
        self.mode.setToolTip(
            "Automatic: a model stays where it is loaded; else it goes to one card "
            "with room for all of it, its context counted; else it is split over "
            "the cards; else models not in use are let go, the command model last. "
            "With no room it waits: nothing runs on the processor.\n"
            "I choose per model: pick a card, or a split over all of them, for each "
            "below. One without room for the model is greyed out. If your choice "
            "doesn't fit at the moment, the automatic order is used and says so.\n"
            "The app's own small parts (speech, photos, word-for-word translation) "
            "go to the card your screen is on, else the processor.")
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
        for col in (0, 1, 2):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(200)
        lay.addWidget(self.table, 1)

        self.none = QLabel("")
        self.none.setStyleSheet(MUTED)
        self.none.setWordWrap(True)
        self.none.hide()
        lay.addWidget(self.none)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #e5484d;")
        self.error.setWordWrap(True)
        self.error.hide()
        lay.addWidget(self.error)
        self.summary.setText("Checking…")

    # -- loading -----------------------------------------------------------------
    def first(self) -> None:
        self.reload()

    def reload(self) -> None:
        self._ask.ask("GET", "/gpu", then=self.show_state, key="state")

    def show_state(self, got: dict) -> None:
        """Draw what the server said. A refused change keeps the last good
        state on screen and says why."""
        if got.get("error") or "mode" not in got:
            self.error.setText(got.get("error") or "The server isn't answering.")
            self.error.show()
            if not self.state:
                return
            got = self.state
        else:
            self.error.hide()
        self.state = got
        self._filling = True
        try:
            self._fill_tiles(got)
            self._fill_mode(got)
            self._fill_models(got)
        finally:
            self._filling = False

    @property
    def card_checks(self) -> list[QCheckBox]:
        return [t.use for t in self.tiles if t.use is not None]

    def _fill_tiles(self, got: dict) -> None:
        for t in self.tiles:
            t.setParent(None)
            t.deleteLater()
        self.tiles = []
        gpus = got.get("cards") or []
        self.summary.setText(
            f"{len(gpus)} graphics processor{'s' if len(gpus) != 1 else ''} on this computer. "
            "Each tile is what that device has free now." if gpus else NO_GPU)
        devices = gpus + ([got["cpu"]] if got.get("cpu") else [])
        for i, d in enumerate(devices):
            tile = DeviceTile(d, on_toggle=self._cards_picked, parent=self)
            self.tiles_box.addWidget(tile, i // 2, i % 2)
            self.tiles.append(tile)

    def _fill_mode(self, got: dict) -> None:
        self.mode.clear()
        for m in got.get("modes", []):
            self.mode.addItem(m["text"], m["id"])
        self.mode.setCurrentIndex(max(0, self.mode.findData(got["mode"])))

    def _where(self, where: str) -> str:
        names = {c["id"]: c["name"] for c in self.state.get("cards", [])}
        return {"ollama": "as Ollama decides", "cpu": "the processor", "none": "nowhere: it would wait",
                "all": "split over the cards", "loaded": "yes"}.get(where) or names.get(where, where)

    def _choices(self, got: dict, m: dict) -> QComboBox:
        """The model's device list; one it will not fit on cannot be picked."""
        pick = QComboBox()
        _narrow(pick)
        pick.addItem("Automatic", "auto")
        for c in got.get("cards", []):
            pick.addItem(c["name"], c["id"])
        if got.get("split"):
            pick.addItem("Split over all cards", "all")
        if m.get("app"):
            pick.addItem("Processor", "cpu")
        cannot = m.get("cannot") or {}
        model = pick.model()
        for i in range(pick.count()):
            why = cannot.get(pick.itemData(i))
            if why and pick.itemData(i) != m.get("choice"):
                item = model.item(i)
                item.setEnabled(False)
                item.setToolTip(f"Won't fit: {why}")
                pick.setItemText(i, f"{pick.itemText(i)} — won't fit")
        pick.setCurrentIndex(max(0, pick.findData(m.get("choice", "auto"))))
        return pick

    def _fill_models(self, got: dict) -> None:
        manual = got["mode"] == "manual"
        models = got.get("models", [])
        self.table.setRowCount(len(models))
        off = not (got.get("server") or {}).get("up", True)
        self.none.setText("Ollama isn't running, so its models aren't listed here. They are again once it is on."
                          if off else "No models are installed yet.")
        self.none.setVisible(off or not models)
        for r, m in enumerate(models):
            self.table.setItem(r, 0, QTableWidgetItem(m.get("label") or m["name"]))
            size = QTableWidgetItem(gb(m.get("size_mib")))
            size.setToolTip(f"needs about {gb(m.get('need_mib'))} on the cards"
                            + (f", with a context of {m['context']} tokens" if m.get("context") else ""))
            self.table.setItem(r, 1, size)
            pick = self._choices(got, m)
            pick.setEnabled(manual)
            pick.currentIndexChanged.connect(
                lambda _i, name=m["name"], box=pick: self._model_picked(name, box.currentData()))
            self.table.setCellWidget(r, 2, pick)
            now = QTableWidgetItem(self._where(m["where"]))
            loaded = ", ".join(self._where(w) for w in m.get("loaded", []))
            now.setToolTip(m.get("why", "") + (f"\nloaded now: {loaded}" if loaded else ""))
            self.table.setItem(r, 3, now)

    # -- changing ------------------------------------------------------------------
    def _put(self, body: dict) -> None:
        self._ask.ask("PUT", "/gpu", body, then=self.show_state)

    def _mode_picked(self) -> None:
        if not self._filling and self.mode.currentData():
            self._put({"mode": self.mode.currentData()})

    def _cards_picked(self) -> None:
        if self._filling:
            return
        # A device that can't be used is drawn unticked and greyed out; that
        # is not the person switching it off, so it keeps what it had.
        self._put({"off": [t.device["id"] for t in self.tiles if t.use is not None and (
            not t.use.isChecked() if t.use.isEnabled() else not t.device.get("on", True))]})

    def _model_picked(self, name: str, choice: str) -> None:
        if not self._filling:
            self._put({"models": {name: choice}})
