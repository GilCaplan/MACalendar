"""One tab drawn from its description (T9b): a FeaturePanel like the built-in
ones, so the window reloads, themes and switches to it the same way.

It reads GET /tabs/<name>/view — the description and what each block reads,
in one answer — and draws the blocks in order through `blocks.make`. It acts
only through the named actions (`client.request_for`), then reads the view
again. The last view it drew stays on screen when the server is away, with a
line saying so.
"""
from __future__ import annotations

import logging
import threading

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from assistant.calendar_ui.feature_panel import FeaturePanel
from assistant.calendar_ui.playground import blocks
from assistant.calendar_ui.scrollbars import own_scrollbars
from assistant.playground.client import TabError

logger = logging.getLogger(__name__)


def is_long(tab: dict) -> bool:
    """A tab long enough to want a way back up: a text to read, or many
    blocks (the phone's `PlaygroundTabView.isLong` says the same)."""
    b = [x for x in tab.get("blocks") or [] if isinstance(x, dict)]
    return len(b) >= 10 or any(x.get("type") == "text_pair" for x in b)


def described(name: str, label: str) -> type:
    """A built-in tab whose hand-built Mac screen RETIRED (catalog.RETIRED):
    a panel the window builds like any other (`create`), drawing the shipped
    description through the API, as the phone does."""
    class Described(TabPanel):
        feature_name = name

        @classmethod
        def create(cls, db, *, config=None, dark: bool = False):
            from assistant.playground.client import TabClient
            return cls(name, label, TabClient(config), dark=dark)
    Described.__name__ = Described.__qualname__ = f"Described_{name}"
    return Described


class TabPanel(FeaturePanel):
    _loaded = pyqtSignal(object, str)          # (view or None, error sentence)

    def __init__(self, name: str, label: str, client, *, dark: bool = False,
                 sync: bool = False) -> None:
        super().__init__()
        self.feature_name = name
        self.title = label
        self._client, self._dark, self._sync = client, dark, sync
        self._view: dict | None = None
        self._folds: dict[str, bool] = {}      # a folding heading's id -> shown
        self._sections: dict[str, list] = {}
        self._loading = False                  # a read on its way (showEvent does not start a second)
        self._pending_reveal = None            # (item id, missing) until the first draw
        self._loaded.connect(self._on_loaded)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        #: set by the window for a tab the person may edit (`host.py`)
        self.on_edit = None
        bar = QHBoxLayout()
        bar.setContentsMargins(24, 8, 24, 0)
        bar.addStretch(1)
        self._edit_btn = QPushButton("Edit tab")
        self._edit_btn.setObjectName("pg_edit_tab")
        self._edit_btn.clicked.connect(lambda _=False: self.on_edit and self.on_edit(self.feature_name))
        self._edit_btn.hide()
        bar.addWidget(self._edit_btn)
        outer.addLayout(bar)
        self._note = QLabel()
        self._note.setObjectName("pg_note")
        self._note.setWordWrap(True)
        self._note.hide()
        outer.addWidget(self._note)
        # own scrollbars: the Back to top button reads the vertical one (scrollbars.py)
        scroll = own_scrollbars(QScrollArea())
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._body = QWidget()
        self._lay = QVBoxLayout(self._body)
        self._lay.setContentsMargins(24, 16, 24, 16)
        self._lay.setSpacing(10)
        scroll.setWidget(self._body)
        self._scroll = scroll
        outer.addWidget(scroll, 1)

    def showEvent(self, event):                        # noqa: N802 - Qt's name
        """Shown with nothing drawn yet: read now. A tab is otherwise read when
        the window reloads its panels, which happens when the calendar file
        changes, so after a restart a retired built-in (Tasks, Timer) sat
        empty until something else was saved (Gil, 2026-12-02)."""
        super().showEvent(event)
        if self._view is None and not self._loading:
            self.reload()

    # ------------------------------------------------------------ contract
    def reload(self) -> None:
        self._loading = True
        if self._sync:
            self._fetch()
        else:
            threading.Thread(target=self._fetch, daemon=True, name=f"tab-{self.feature_name}").start()

    def reveal(self, item_id, missing=None) -> bool:
        """Scroll an item's card into view (an event's linked to-do, one tap
        away); False when no card shows it (a done one, a filter).

        A tab not drawn yet (its first read is still on its way) holds the
        request and answers it when the cards arrive, calling `missing` then
        if none shows the item; it said False before, which read an open
        to-do as a done one."""
        if self._view is None:
            self._pending_reveal = (item_id, missing)
            return True
        for card in self._body.findChildren(QFrame, "pg_card"):
            if card.property("item_id") == str(item_id) and card.isVisibleTo(self):
                self._scroll.ensureWidgetVisible(card)
                return True
        return False

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        if self._view is not None:
            self._draw(self._view)

    # ------------------------------------------------------------ data
    def _fetch(self) -> None:
        try:
            view = self._client.view(self.feature_name)
            self._loaded.emit(view, "")
            self._client.keep_copies(view)     # a task's files, when every device keeps them
        except TabError as e:
            self._loaded.emit(None, str(e))
        except Exception:                      # noqa: BLE001 - a tab never takes the window down
            logger.exception("tab %s could not be read", self.feature_name)
            self._loaded.emit(None, "This tab could not be read.")

    def _on_loaded(self, view, error: str) -> None:
        self._loading = False
        self._say(error)
        self._edit_btn.setVisible(self.on_edit is not None)
        if view is not None:
            self._view = view
            self._draw(view)
            pending, self._pending_reveal = self._pending_reveal, None
            if pending is not None and not self.reveal(pending[0]) and pending[1] is not None:
                pending[1]()

    def _fold_row(self, key: str, text: str):
        """A folding heading: its arrow and text, a click shows or hides the
        blocks under it (kept across redraws)."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QToolButton
        b = QToolButton()
        b.setObjectName(f"pg_fold_{key}")
        b.setText("  " + text)
        b.setCheckable(True)
        b.setChecked(self._folds[key])
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setArrowType(Qt.ArrowType.DownArrow if self._folds[key] else Qt.ArrowType.RightArrow)
        b.setStyleSheet("QToolButton { border: none; font-size: 16px; font-weight: 700; }")

        def flip(on: bool):
            self._folds[key] = on
            b.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
            for w in self._sections.get(key, []):
                w.setVisible(on)
        b.toggled.connect(flip)
        return b

    def _say(self, sentence: str) -> None:
        self._note.setText(sentence)
        self._note.setVisible(bool(sentence))

    def act(self, action: str, values: dict | None = None, row_id=None, record_set: str = "") -> bool:
        """The one door a block acts through. False (and the reason shown)
        when the server refused or is away."""
        try:
            self._client.act(self.feature_name, action, values, row_id, record_set)
        except TabError as e:
            self._say(str(e))
            return False
        self._say("")
        self.reload()
        return True

    def ask(self, action: str, values: dict | None = None, row_id=None, *, reload: bool = False,
            record_set: str = ""):
        """A named action whose ANSWER the block draws (a preview, what an
        apply made). None, with the reason shown, when refused or away."""
        try:
            got = self._client.act(self.feature_name, action, values, row_id, record_set)
        except TabError as e:
            self._say(str(e))
            return None
        self._say("")
        if reload:
            self.reload()
        return got

    # ------------------------------------------------------------ drawing
    def _draw(self, view: dict) -> None:
        # Off the screen and out of the tree NOW (a redraw can come from a
        # click inside the very block being replaced), deleted by Qt later;
        # held until the next redraw so Python does not free one mid-signal.
        retired = []
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget() is not None:
                w = item.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
                retired.append(w)
        self._retired = retired
        tab = view.get("tab") or {}
        data = view.get("data") or {}
        ctx = blocks.Ctx(tab=tab, act=self.act, dark=self._dark, ask=self.ask, ask_any=self.ask)
        section: list | None = None            # the blocks under a folding heading
        section_key = ""
        self._sections: dict[str, list] = {}
        for i, spec in enumerate(tab.get("blocks") or []):
            if not isinstance(spec, dict):
                continue
            key = spec.get("id") or str(i)
            if spec.get("type") == "heading":
                section, section_key = None, ""
                if spec.get("fold") in ("open", "closed"):
                    if key not in self._folds:                  # its first draw: as described
                        self._folds[key] = spec["fold"] == "open"
                    w = self._fold_row(key, str(spec.get("text") or ""))
                    self._lay.addWidget(w)
                    section, section_key = self._sections.setdefault(key, []), key
                    continue
            try:
                w = blocks.make(spec, data.get(key) or {}, ctx)
            except Exception:                  # noqa: BLE001 - one bad block, not a blank tab
                logger.exception("tab %s: a block failed to draw", self.feature_name)
                w = blocks.unknown(spec, ctx)
            self._lay.addWidget(w)
            if section is not None:
                section.append(w)
                w.setVisible(self._folds.get(section_key, True))
        if is_long(tab):                       # a day's reading ends with the way back up
            top = QPushButton("Back to top")
            top.setObjectName("pg_back_to_top")
            top.clicked.connect(lambda _=False: self._scroll.verticalScrollBar().setValue(0))
            self._lay.addWidget(top)
        self._lay.addStretch(1)
