"""The building blocks a tab description may name, drawn with native Qt
widgets (T9c). ONE registry: a block is one class and one `@block("name")`
line, and the panel never learns a block's name. A name with no class here is
drawn as a small note, never a crash (T9d).

Every text a description or a record carries is UNTRUSTED: it is shown as
plain text (`Qt.TextFormat.PlainText`), never as rich text, so a title that
says `<img src=…>` is read, not rendered.
"""
from __future__ import annotations

import copy
import datetime
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from PyQt6 import sip
from PyQt6.QtCore import QDate, QDateTime, QPoint, QPointF, QRect, QRectF, QSettings, QSize, Qt, QTime, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFontInfo, QImage, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTimeEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from assistant.calendar_ui import icons
from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.playground.card_grid import CardGrid
from assistant.playground.client import TabError
from assistant.playground.listquery import query
from assistant.playground.spec import APPLY_SOURCES, CONFIRM_ACTIONS, EDITABLE, SORTS, TICK_ACTIONS

#: name -> the class that draws it. Filled by `@block`.
BLOCKS: dict[str, type] = {}


def block(name: str):
    def register(cls):
        BLOCKS[name] = cls
        cls.kind = name
        return cls
    return register


@dataclass
class Ctx:
    """What a block may use: the tab's description, and ONE way to act —
    `act(action, values, row_id)` — which the panel maps to a named action
    and then redraws. A block never builds a request itself."""
    tab: dict
    act: Callable[..., bool]
    dark: bool = False
    fields: dict = field(default_factory=dict)
    #: `ask(action, values, row_id, reload=False)` -> the answer, or None when
    #: refused: for a block that draws what the server said (a preview)
    ask: Callable[..., dict | None] | None = None

    #: `ask_later(action, values, row_id, done)`: `ask` off the window's thread,
    #: `done(answer or None)` called back on it (a slow model call)
    ask_later: Callable[..., None] | None = None
    #: the record set this block reads and writes ("" = the tab's `fields`)
    record_set: str = ""
    #: `ask_any(action, values, row_id, record_set=...)`: the panel's own door,
    #: for a block that also changes ANOTHER set (a grid editing its rows)
    ask_any: Callable[..., dict | None] | None = None
    #: `reading_plan(block_id, body=None)`: a reading's plan read (no body) or
    #: saved, through its one fixed route (TabPanel.reading_plan); raises TabError
    reading_plan: Callable[..., dict] | None = None
    #: `reading_sections(block_id, work)`: a book's sections as that reading names them
    reading_sections: Callable[[str, str], list] | None = None
    #: `search_face(image, name, sources=, period=, k=)` and `photo_thumb(id)`: Photo Finder's
    #: two fixed routes for a picture sent and a thumbnail read (TabClient); raise TabError
    search_face: Callable[..., dict] | None = None
    #: `search_job(id)`: a picture search started with job=True, its steps so far (TabClient)
    search_job: Callable[[str], dict] | None = None
    photo_thumb: Callable[[str], bytes] | None = None
    #: `face_crop(face_id)`: one found face's crop, for a Who is this? card (TabClient)
    face_crop: Callable[[str], bytes] | None = None
    #: `photo_full(photo_id)`: a found photo, large, to look at, copy and save (TabClient)
    photo_full: Callable[[str], bytes] | None = None
    #: `library_search(words)`: books in the hub's library (GET /library), for a plan's Add a book
    library_search: Callable[[str], list] | None = None
    #: `library_browse(path)`: one level of it, in Sefaria's order (GET /library/browse)
    library_browse: Callable[[str], dict] | None = None
    #: read the tab again (a block whose own slow answer changed what other blocks show)
    reload: Callable[[], None] | None = None

    def __post_init__(self):
        fields = (self.tab.get("sets") or {}).get(self.record_set, []) if self.record_set \
            else self.tab.get("fields", [])
        self.fields = {f["key"]: f for f in fields}

    def for_set(self, record_set: str) -> Ctx:
        """This context for a block of one record set: its fields, and its
        rows.* actions sent to that set."""
        if not record_set:
            return self
        act, ask = self.act, self.ask

        def ask_in_set(a, v=None, r=None, **kw):
            return ask(a, v, r, record_set=record_set, **kw) if a.startswith("rows.") else ask(a, v, r, **kw)
        # every other door is carried over as is; `fields` is re-read for the set
        return replace(self, ask=ask_in_set if ask else None, record_set=record_set,
                       ask_any=self.ask_any or ask,
                       act=lambda a, v=None, r=None: act(a, v, r, record_set=record_set)
                       if a.startswith("rows.") else act(a, v, r))

    @property
    def muted(self) -> str:
        return _styles.D_GRAY_TEXT if self.dark else _styles.GRAY_TEXT


def money(v, currency=None) -> str:
    """A number with the tab's currency code after it, when it has one."""
    text = str(v)
    return f"{text} {currency}" if currency and text else text


def plain(text: str, *, wrap: bool = True) -> QLabel:
    lab = QLabel(str(text))
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setWordWrap(wrap)
    return lab


def info_button(name: str, tip: str, on_click: Callable[[], object], style: str = "") -> QToolButton:
    """A small "i": `tip` on hover, `on_click` when pressed."""
    b = QToolButton()
    b.setObjectName(name)
    b.setText("i")
    b.setToolTip(tip)
    if style:
        b.setStyleSheet(style)
    b.clicked.connect(lambda _=False: on_click())
    return b


class BlockView(QWidget):
    """A block's widget. `spec` is the block's description, `data` what the
    server resolved for it (`items` for a list, `value` for a stat)."""
    kind = ""

    def __init__(self, spec: dict, data: dict, ctx: Ctx) -> None:
        super().__init__()
        self.spec, self.data, self.ctx = spec, data or {}, ctx
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 4, 0, 4)
        self.build()

    def build(self) -> None:
        raise NotImplementedError


def unknown(spec: dict, ctx: Ctx) -> QLabel:
    """A block this version cannot draw: said in one small line, the rest of
    the tab still drawn. The type is not echoed: it came from a description."""
    lab = plain("This tab has a part this version of the app can't show.")
    lab.setObjectName("pg_unknown")
    lab.setStyleSheet(f"color: {ctx.muted}; font-size: 11px;")
    return lab


def make(spec: dict, data: dict, ctx: Ctx) -> QWidget:
    cls = BLOCKS.get(str(spec.get("type")))
    if cls is None:
        return unknown(spec, ctx)
    return cls(spec, data, ctx.for_set(str(spec.get("set") or "")))


# ---------------------------------------------------------------- the blocks
@block("heading")
class Heading(BlockView):
    def build(self):
        lab = plain(self.spec.get("text", ""))
        if self.spec.get("sub"):               # inside a section: smaller, it does not end the fold
            lab.setObjectName("pg_subheading")
            lab.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {self.ctx.muted};")
        else:
            lab.setStyleSheet("font-size: 18px; font-weight: 700;")
        self.lay.addWidget(lab)


@block("text")
class Text(BlockView):
    def build(self):
        self.lay.addWidget(plain(self.spec.get("text", "")))


@block("stat")
class Stat(BlockView):
    def build(self):
        v = self.data.get("value", 0)
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        num = plain(money(v, self.data.get("currency")), wrap=False)
        num.setObjectName("pg_stat_value")
        num.setStyleSheet("font-size: 24px; font-weight: 700;")
        lab = plain(self.spec.get("label", ""))
        lab.setStyleSheet(f"color: {self.ctx.muted};")
        self.lay.addWidget(num)
        self.lay.addWidget(lab)


#: the swatches when the server sends none (spec.NEW_COLOURS's classic set)
CLASSIC_COLOURS = {"blue": "#1a6fc4", "green": "#2e7d32", "orange": "#ef6c00", "red": "#c62828",
                   "purple": "#6a1b9a", "teal": "#00897b", "pink": "#d81b60", "yellow": "#f9a825",
                   "brown": "#6d4c41", "grey": "#616161"}


class WhenInput(QWidget):
    """A day, a time or both, picked rather than typed (Gil, 2026-12-17: the
    typed "2026-12-17 14:05" looked ugly; the phone shows the system's pills).
    The day shows "Dec 17, 2026" with a calendar pop-up, the time "14:05".
    `value()` is still the text the server reads ("yyyy-MM-dd", "HH:mm" or
    "yyyy-MM-dd HH:mm"); empty stays empty, the server's own default, until
    Set is clicked."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.set_btn = QPushButton("Set")
        self.set_btn.setObjectName("pg_when_set")
        self.set_btn.clicked.connect(self._now)
        self.day = QDateEdit()
        self.day.setObjectName("pg_when_day")
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("MMM d, yyyy")
        self.time = QTimeEdit()
        self.time.setObjectName("pg_when_time")
        self.time.setDisplayFormat("HH:mm")
        self.clear_btn = QPushButton("\u2715")
        self.clear_btn.setObjectName("pg_when_clear")
        self.clear_btn.setToolTip("Clear")
        self.clear_btn.clicked.connect(lambda: self._show(False))
        for w in (self.set_btn, self.day, self.time, self.clear_btn):
            row.addWidget(w)
        row.addStretch(1)
        self._show(False)

    def _now(self) -> None:
        """Set: start from now."""
        now = QDateTime.currentDateTime()
        self.day.setDate(now.date())
        self.time.setTime(QTime(now.time().hour(), now.time().minute()))
        self._show(True)

    def _show(self, on: bool) -> None:
        self.on = on
        self.set_btn.setVisible(not on)
        self.day.setVisible(on and self.kind in ("date", "datetime"))
        self.time.setVisible(on and self.kind in ("time", "datetime"))
        self.clear_btn.setVisible(on)

    def value(self) -> str:
        if not self.on:
            return ""
        d, t = self.day.date().toString("yyyy-MM-dd"), self.time.time().toString("HH:mm")
        return d if self.kind == "date" else t if self.kind == "time" else f"{d} {t}"

    def set_value(self, v) -> None:
        text = str(v or "").strip().replace("T", " ")
        day = QDate.fromString(text[:10], "yyyy-MM-dd")
        clock = QTime.fromString(text[-5:] if self.kind != "date" else "", "HH:mm")
        ok = (day.isValid() or self.kind == "time") and (clock.isValid() or self.kind == "date")
        if ok:
            if day.isValid():
                self.day.setDate(day)
            if clock.isValid():
                self.time.setTime(clock)
        self._show(ok)


class ColourInput(QWidget):
    """A colour: a row of classic swatches, and Custom... for any shade. Its
    value is #rrggbb ("" when none is chosen)."""

    def __init__(self, presets: dict | None = None) -> None:
        super().__init__()
        self._value = ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.swatches: dict[str, QPushButton] = {}
        for name, hexv in (presets or CLASSIC_COLOURS).items():
            b = QPushButton()
            b.setObjectName(f"pg_swatch_{name}")
            b.setToolTip(name.capitalize())
            b.setFixedSize(22, 22)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, h=hexv: self.set_value(h))
            self.swatches[hexv.lower()] = b
            lay.addWidget(b)
        self.custom = QPushButton("Custom…")
        self.custom.setObjectName("pg_swatch_custom")
        self.custom.setToolTip("Any shade")
        self.custom.clicked.connect(lambda _=False: self._pick())
        lay.addWidget(self.custom)
        lay.addStretch(1)
        self._paint()

    def _pick(self):
        got = QColorDialog.getColor(QColor(self._value or "#1a6fc4"), self, "A colour")
        if got.isValid():
            self.set_value(got.name())

    def set_value(self, value) -> None:
        v = str(value or "").strip().lower()
        self._value = v if re.fullmatch(r"#[0-9a-f]{6}", v) else ""
        self._paint()

    def value(self) -> str:
        return self._value

    def _paint(self):
        for hexv, b in self.swatches.items():
            on = hexv == self._value
            b.setChecked(on)
            b.setStyleSheet(f"background: {hexv}; border-radius: 11px; "
                            f"border: {'3px solid palette(text)' if on else '1px solid rgba(0,0,0,0.2)'};")
        custom = self._value and self._value not in self.swatches
        self.custom.setText("Custom…" if not custom else f"Custom ({self._value})")
        self.custom.setStyleSheet(f"border-left: 14px solid {self._value};" if custom else "")


class ChipsInput(QWidget):
    """Choices as a row of toggle chips: one picked (`many` False) or several.
    Its value is the picked value, or the picked values joined by commas."""

    def __init__(self, choices: list, labels: dict | None = None, many: bool = False, extra: bool = False):
        super().__init__()
        self.many = many
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.chips: dict[str, QPushButton] = {}
        for c in choices:
            b = QPushButton(str((labels or {}).get(c, c)))
            b.setObjectName(f"pg_chip_{c}")
            b.setCheckable(True)
            b.setStyleSheet("QPushButton { border-radius: 10px; padding: 3px 10px; }"
                            f"QPushButton:checked {{ background: {_styles.BLUE}; color: white; }}")
            b.clicked.connect(lambda on=False, c=c: self._tap(c, on))
            self.chips[str(c)] = b
            row.addWidget(b)
        row.addStretch(1)
        outer.addLayout(row)
        self.new = None
        if extra:                                      # a new tag, typed
            self.new = QLineEdit()
            self.new.setObjectName("pg_chip_new")
            self.new.setPlaceholderText("A new tag")
            outer.addWidget(self.new)

    def _tap(self, c: str, on: bool):
        if not self.many:
            for k, b in self.chips.items():
                b.setChecked(k == c and on)

    def value(self) -> str:
        picked = [k for k, b in self.chips.items() if b.isChecked()]
        if self.new is not None and self.new.text().strip():
            picked.append(self.new.text().strip())
        return ",".join(picked) if self.many else (picked[0] if picked else "")

    def set_value(self, value) -> None:
        want = {v.strip() for v in str(value or "").split(",")} if self.many else {str(value or "")}
        for k, b in self.chips.items():
            b.setChecked(k in want)


class DueInput(QWidget):
    """When a task is due: quick picks (Today, Tomorrow, This weekend, Next
    week), or Pick a day... with a date. Its value is the pick or YYYY-MM-DD."""

    def __init__(self, choices: list, labels: dict):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.chips = ChipsInput([*choices, "date"], {**labels, "date": "Pick a day…"})
        lay.addWidget(self.chips, 1)
        self.date = QDateEdit(QDate.currentDate())
        self.date.setObjectName("pg_due_date")
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setVisible(False)
        lay.addWidget(self.date)
        self.chips.chips["date"].toggled.connect(self.date.setVisible)
        self.chips.set_value("none" if "none" in choices else "")

    def value(self) -> str:
        v = self.chips.value()
        if v == "date":
            return self.date.date().toString("yyyy-MM-dd")
        return "" if v == "none" else v

    def set_value(self, value) -> None:
        v = str(value or "")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            self.chips.set_value("date")
            self.date.setDate(QDate.fromString(v, "yyyy-MM-dd"))
            self.date.setVisible(True)
        else:
            self.chips.set_value(v or "none")


def field_input(f: dict) -> QWidget:
    """One input for a field of the tab, by its type."""
    t = f.get("type", "text")
    if t == "due":
        return DueInput([str(c) for c in f.get("choices") or []], f.get("choice_labels") or {})
    if t == "tags":
        return ChipsInput([str(o) for o in f.get("options") or []], many=True, extra=True)
    if t == "choice" and f.get("choice_labels") and len(f.get("choices") or []) <= 5:
        box = ChipsInput([str(c) for c in f["choices"]], f["choice_labels"])     # a few: tap one
        box.set_value(str(f["choices"][0]))
        return box
    if t == "colour":
        return ColourInput(f.get("presets") or None)
    if t in ("date", "time", "datetime"):
        return WhenInput(t)
    if t == "bool":
        return QCheckBox()
    if t == "choice":
        box = QComboBox()
        labels = f.get("choice_labels") or {}
        if labels:                                      # shown by its label, sent as its value
            box.setProperty("pick", True)
            for c in f.get("choices", []):
                box.addItem(str(labels.get(c, c)), str(c))
            return box
        box.addItem("")
        for c in f.get("choices", []):
            box.addItem(str(c))
        return box
    if t == "pick":                                     # an item of an app source, by its title
        box = QComboBox()
        box.setProperty("pick", True)
        box.addItem("", "")
        for o in f.get("options") or []:
            if isinstance(o, dict):
                box.addItem(str(o.get("title") or ""), str(o.get("id") or ""))
        return box
    edit = QLineEdit()
    if t == "date":
        edit.setPlaceholderText("YYYY-MM-DD")
    elif t == "time":
        edit.setPlaceholderText("HH:MM")
    elif t == "number":
        edit.setPlaceholderText("0")
    elif t == "datetime":
        edit.setPlaceholderText("YYYY-MM-DD HH:MM")
    elif t == "list":
        edit.setPlaceholderText("names, with commas between")
    return edit


def input_value(w: QWidget):
    if isinstance(w, (ChipsInput, DueInput)):
        return w.value()
    if isinstance(w, (ColourInput, WhenInput)):
        return w.value()
    if isinstance(w, QCheckBox):
        return w.isChecked()
    if isinstance(w, QComboBox):
        return str(w.currentData() or "") if w.property("pick") else w.currentText()
    return w.text().strip()


def set_input(w: QWidget, value) -> None:
    if isinstance(w, (ChipsInput, DueInput)):
        w.set_value(value)
    elif isinstance(w, (ColourInput, WhenInput)):
        w.set_value(value)
    elif isinstance(w, QCheckBox):
        w.setChecked(bool(value))
    elif isinstance(w, QComboBox):
        if w.property("pick"):
            i = w.findData("" if value is None else str(value))
        else:
            i = w.findText("" if value is None else str(value))
        w.setCurrentIndex(max(i, 0))
    else:
        w.setText("" if value is None else str(value))


#: the widest an add form's inputs grow
FORM_MAX_W = 560


@block("form")
class Form(BlockView):
    """Adds a record (rows.add) from the tab's fields, or an item of the app's
    own (a to-do, a timer, a course, an assignment...) from the inputs the
    server sends for its action (spec.ADD_INPUTS). An empty input is left out,
    so the server's own rule, required or not, decides."""

    def build(self):
        self.inputs: dict[str, QWidget] = {}
        form = QFormLayout()
        inputs = [i for i in (self.data.get("inputs") or []) if isinstance(i, dict) and i.get("key")]
        if inputs:                                         # an app's own item: the inputs the server sent
            keys = [(str(i["key"]), i) for i in inputs]
        elif self.spec.get("action", "rows.add") != "rows.add":     # an older answer: a title
            keys = [("title", {"key": "title", "label": "Title", "type": "text"})]
        else:
            named = self.spec.get("fields") or list(self.ctx.fields)
            keys = [(k, self.ctx.fields[k]) for k in named if k in self.ctx.fields]
        for key, f in keys:
            w = field_input(f)
            w.setObjectName(f"pg_input_{key}")
            self.inputs[key] = w
            form.addRow(plain(f.get("label") or key, wrap=False), w)
        # an add form as wide as a card row reads as one, not a page-wide strip (critique #7)
        box = QWidget()
        box.setObjectName("pg_form_box")
        box.setMaximumWidth(FORM_MAX_W)
        box.setLayout(form)
        form.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(box)
        self._follow_key = ""
        field = str(self.data.get("follow_field") or "")
        if field in self.inputs:                        # starts on (and follows) the daily line's genre
            self._follow_key = f"{self.ctx.tab.get('name', '')}/{self.data.get('follow_block') or ''}"
            w = self.inputs[field]
            picked = _PICKED.get(self._follow_key)
            if picked is None:
                picked = str(QSettings("MACalendar", "daily_line").value(self._follow_key, "") or "")

            def follow(g, w=w):
                set_input(w, g or None)
            follow(picked)
            _FOLLOWERS.setdefault(self._follow_key, []).append(follow)
            self._follow_field = field
        self.submit = QPushButton(self.spec.get("submit") or "Add")
        self.submit.setObjectName("pg_submit")
        self.submit.clicked.connect(lambda _=False: self._submit())
        row = QHBoxLayout()
        row.addWidget(self.submit)
        row.addStretch(1)
        self.lay.addLayout(row)

    def values(self) -> dict:
        out = {}
        for k, w in self.inputs.items():
            v = input_value(w)
            if v != "":
                out[k] = v
        return out

    def _submit(self):
        if self.ctx.act(self.spec.get("action", "rows.add"), self.values()):
            for w in self.inputs.values():
                set_input(w, None)
            if self._follow_key:                        # back on the genre picked
                set_input(self.inputs[self._follow_field], _PICKED.get(self._follow_key) or None)


class CreateDialog(QDialog):
    """A new item of one kind: the inputs the server sent for its action."""

    def __init__(self, label: str, inputs: list, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"New {label.lower()}")
        self.inputs: dict[str, QWidget] = {}
        form = QFormLayout(self)
        for f in inputs:
            if not isinstance(f, dict) or not f.get("key"):
                continue
            w = field_input(f)
            w.setObjectName(f"pg_new_{f['key']}")
            self.inputs[str(f["key"])] = w
            form.addRow(plain(f.get("label") or f["key"], wrap=False), w)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(f"Add {label.lower()}")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self) -> dict:
        return {k: v for k, w in self.inputs.items() if (v := input_value(w)) != ""}


@block("create")
class Create(BlockView):
    """One New button for several kinds (a timer or a counter): pick the kind
    from its menu, then fill in what that kind needs."""

    def build(self):
        options = [o for o in self.data.get("options") or [] if isinstance(o, dict) and o.get("action")]
        self.btn = QToolButton()
        self.btn.setObjectName("pg_create")
        # the screen's one main action, in the theme's colour (as the phone's Add task)
        self.btn.setStyleSheet(f"QToolButton {{ padding: 7px 16px; font-weight: 700; border: none; "
                               f"border-radius: 16px; background: {_styles.BLUE}; "
                               f"color: {_styles.on_color(_styles.BLUE)}; }}"
                               f" QToolButton:hover {{ background: {_styles.BLUE_HOVER}; }}"
                               " QToolButton::menu-indicator { image: none; width: 0px; }")
        if len(options) == 1:
            # one kind (Add task): the button opens its form, no menu to pick from first
            self.btn.setText("+  " + str(self.spec.get("submit") or "New"))
            self.btn.clicked.connect(lambda _=False, o=options[0]: self.open(o))
        else:
            self.btn.setText(f"{self.spec.get('submit') or 'New'}  ▾")
            self.btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(self.btn)
            for o in options:
                act = menu.addAction(str(o.get("label") or o["action"]))
                act.setObjectName(f"pg_create_{o['action']}")
                act.triggered.connect(lambda _=False, o=o: self.open(o))
            self.btn.setMenu(menu)
        row = QHBoxLayout()
        row.addWidget(self.btn)
        row.addStretch(1)
        self.lay.addLayout(row)

    def open(self, option: dict):
        dlg = CreateDialog(str(option.get("label") or ""), option.get("inputs") or [], self)
        self.dialog = dlg                       # tests reach the open dialog through this
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.ctx.act(option["action"], dlg.values())


@block("segments")
class Segments(BlockView):
    """A switch between groups of blocks. The tab panel draws the working one
    (`TabPanel._switch_row`, which shows and hides the blocks); this draws its
    options, for a preview with no panel around it."""

    def build(self):
        row = QHBoxLayout()
        for o in self.spec.get("options") or []:
            b = QPushButton(str(o.get("label") or ""))
            b.setEnabled(False)
            row.addWidget(b, 1)
        self.lay.addLayout(row)


def _run_text(name: str, st: dict) -> str:
    if st.get("running"):
        total = int(st.get("total") or 0)
        return f"{name}: {st.get('done', 0)} of {total}" if total else f"{name}: starting"
    if st.get("stopped") == "paused":
        return f"{name}: paused"
    return ""


@block("photo_sources")
class PhotoSources(BlockView):
    """Photo Finder's folders: each with its photo count and Remove; Add folder
    (picked here: the pick is the consent), Read new photos, Find faces."""

    def build(self):
        head = QHBoxLayout()
        counts = self.data.get("counts") or {}
        total = plain(f"{counts.get('photos', 0)} photos, {counts.get('faces', 0)} faces", wrap=False)
        total.setObjectName("pg_photo_counts")
        head.addWidget(total)
        head.addStretch(1)
        if self.data.get("info"):
            head.addWidget(info_button("pg_photo_info", str(self.data["info"]), lambda: QMessageBox.information(
                self, "Photo Finder", str(self.data["info"]))))
        self.lay.addLayout(head)
        for src in self.data.get("sources") or []:
            row = QHBoxLayout()
            name = plain(str(src.get("label") or src.get("path") or ""), wrap=False)
            name.setToolTip(str(src.get("path") or ""))
            row.addWidget(name)
            row.addStretch(1)
            n = plain(f"{src.get('photos', 0)} photos", wrap=False)
            n.setStyleSheet(f"color: {self.ctx.muted};")
            row.addWidget(n)
            rm = QPushButton("Remove")
            rm.setObjectName("pg_photo_remove")
            rm.clicked.connect(lambda _=False, s=src: self._remove(s))
            row.addWidget(rm)
            self.lay.addLayout(row)
        if not self.data.get("sources"):
            none = plain("No folders yet. Add one to start.")
            none.setStyleSheet(f"color: {self.ctx.muted};")
            self.lay.addWidget(none)
        bar = QHBoxLayout()
        for text, name, do in (("Add folder...", "pg_photo_add", self._add),
                               ("Read new photos", "pg_photo_index", lambda: self.ctx.act("photo.index")),
                               ("Look inside", "pg_photo_faces", lambda: self.ctx.act("photo.faces"))):
            b = QPushButton(text)
            b.setObjectName(name)
            b.clicked.connect(lambda _=False, do=do: do())
            if name == "pg_photo_faces" and not self.data.get("face_models"):
                b.setEnabled(False)
                b.setToolTip("The face models are not installed on this computer.")
            bar.addWidget(b)
        bar.addStretch(1)
        self.lay.addLayout(bar)
        runs = " · ".join(t for t in (_run_text("Reading", self.data.get("index") or {}),
                                      _run_text("Faces", self.data.get("faces") or {})) if t)
        if runs:
            r = plain(runs)
            r.setObjectName("pg_photo_runs")
            r.setStyleSheet(f"color: {self.ctx.muted};")
            self.lay.addWidget(r)

    def _add(self):
        path = QFileDialog.getExistingDirectory(self, "A folder of photos to search")
        if path:
            self.ctx.act("photo.source_add", {"path": path, "label": os.path.basename(path.rstrip("/")) or path})

    def _remove(self, src: dict):
        name = str(src.get("label") or src.get("path") or "this folder")
        if confirm(self, f"Remove \u201c{name}\u201d from Photo Finder? What was read from it is forgotten; "
                         "the photos themselves stay where they are."):
            self.ctx.act("photo.source_remove", None, src.get("id"))


@block("face_search")
class FaceSearch(BlockView):
    """Find a person by a picture: choose a picture, the folders and a period,
    and the best photos come back as thumbnails, each same person or possibly."""

    PERIOD_TEXT = {"week": "Last week", "month": "Last month", "year": "Last year", "all": "Any time"}

    def build(self):
        self.picked: set[str] = {str(s["id"]) for s in self.data.get("sources") or []}
        self.period = "all"
        if self.data.get("sources"):
            row = QHBoxLayout()
            row.addWidget(plain("In:", wrap=False))
            for s in self.data["sources"]:
                b = QPushButton(str(s.get("label") or s["id"]))
                b.setObjectName("pg_face_source")
                b.setCheckable(True)
                b.setChecked(True)
                b.toggled.connect(lambda on, i=str(s["id"]): (self.picked.add(i) if on else self.picked.discard(i)))
                row.addWidget(b)
            row.addStretch(1)
            self.lay.addLayout(row)
        when = ChipsInput(list(self.data.get("periods") or ["all"]), self.PERIOD_TEXT)
        when.setObjectName("pg_face_period")
        when.set_value("all")
        self.when = when
        self.lay.addWidget(when)
        go = QHBoxLayout()
        self.choose = QPushButton("Choose a picture..." if self.data.get("objects") else "Choose a picture of the face...")
        self.choose.setObjectName("pg_face_choose")
        self.choose.clicked.connect(lambda _=False: self._choose())
        go.addWidget(self.choose)
        go.addStretch(1)
        self.lay.addLayout(go)
        self.note = plain("")
        self.note.setObjectName("pg_face_note")
        self.note.setStyleSheet(f"color: {self.ctx.muted};")
        self.lay.addWidget(self.note)
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        self.lay.addLayout(self.grid)

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "A picture to search by", "",
                                              "Pictures (*.jpg *.jpeg *.png *.heic *.webp)")
        if not path:
            return
        with open(path, "rb") as f:
            image = f.read(64 * 1024 * 1024)
        if not self.data.get("objects"):
            self.search(image, path.rsplit("/", 1)[-1])
            return
        dlg = CircleDialog(image, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.search(image, path.rsplit("/", 1)[-1], object=dlg.object, points=dlg.points or None)

    def search(self, image: bytes, name: str = "picture.jpg", *, object: bool = False, points=None):
        if self.ctx.search_face is None:
            return
        try:
            extra = {"object": True, "points": points} if object else {}
            got = self.ctx.search_face(image, name, sources=sorted(self.picked), period=self.when.value() or "all",
                                       k=int(self.data.get("k") or 10), **extra)
        except TabError as e:
            self.note.setText(str(e))
            return
        self.show_results(got)

    def show_results(self, got: dict):
        _drop(self.grid)
        photos = got.get("photos") or []
        left_out = int(got.get("undated_left_out") or 0)
        bits = [f"{len(photos)} found" if photos else "No photos match that picture."]
        if left_out:
            bits.append(f"{left_out} without a date left out")
        self.note.setText(" · ".join(bits))
        for i, p in enumerate(photos):
            cell = QVBoxLayout()
            img = QLabel()
            img.setObjectName("pg_face_result")
            img.setFixedSize(150, 150)
            img.setAlignment(Qt.AlignmentFlag.AlignCenter)
            try:
                pm = QPixmap()
                pm.loadFromData(self.ctx.photo_thumb(str(p["id"])) if self.ctx.photo_thumb else b"")
                img.setPixmap(pm.scaled(150, 150, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))
            except Exception:                  # noqa: BLE001 - a missing thumbnail, not a failed search
                img.setText("(no thumbnail)")
            cell.addWidget(img)
            cap = plain(" · ".join(x for x in (str(p.get("taken") or "no date")[:10], str(p.get("match") or "")) if x),
                        wrap=False)
            cap.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
            cell.addWidget(cap)
            self.grid.addLayout(cell, i // 4, i % 4)


class CircleDrawing(QLabel):
    """A picture to draw round an object on with the mouse; the line is kept as 0..1 points."""

    def __init__(self, image: bytes, parent=None):
        super().__init__(parent)
        self.setObjectName("pg_circle_canvas")
        img = QImage.fromData(image)
        self.base = QPixmap.fromImage(img).scaled(640, 480, Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation)
        self.setFixedSize(self.base.size())
        self.points: list[tuple[float, float]] = []
        self.drawing = True
        self.redraw()

    def redraw(self):
        pm = self.base.copy()
        if self.drawing and len(self.points) > 1:
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            ring = QColor(_styles.BLUE)                 # the accent chosen in Settings
            p.setPen(QPen(ring, 3))
            ring.setAlpha(40)
            p.setBrush(ring)
            p.drawPolygon(QPolygonF([QPointF(x * pm.width(), y * pm.height()) for x, y in self.points]))
            p.end()
        self.setPixmap(pm)

    def _at(self, e):
        pos = e.position()
        return (min(max(pos.x() / max(1, self.width()), 0.0), 1.0), min(max(pos.y() / max(1, self.height()), 0.0), 1.0))

    def mousePressEvent(self, e):
        if self.drawing:
            self.points = [self._at(e)]
            self.redraw()

    def mouseMoveEvent(self, e):
        if self.drawing and len(self.points) < 1500:
            self.points.append(self._at(e))
            self.redraw()


class CircleDialog(QDialog):
    """What to look for in the chosen picture: an object drawn round with the
    mouse (or the whole picture), or the person (its largest face)."""

    def __init__(self, image: bytes, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Find by picture")
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.as_object = QRadioButton("An object")
        self.as_object.setObjectName("pg_circle_object")
        self.as_person = QRadioButton("A person")
        self.as_person.setObjectName("pg_circle_person")
        self.as_object.setChecked(True)
        row.addWidget(self.as_object)
        row.addWidget(self.as_person)
        row.addStretch(1)
        lay.addLayout(row)
        self.hint = plain("Draw around the object or the part of the picture to find.")
        lay.addWidget(self.hint)
        self.canvas = CircleDrawing(image, self)
        lay.addWidget(self.canvas)
        buttons = QHBoxLayout()
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda _=False: (setattr(self.canvas, "points", []), self.canvas.redraw()))
        whole = QPushButton("Whole picture")
        whole.setObjectName("pg_circle_whole")
        whole.clicked.connect(lambda _=False: self._go(whole_picture=True))
        self.go = QPushButton("Search")
        self.go.setObjectName("pg_circle_go")
        self.go.setDefault(True)
        self.go.clicked.connect(lambda _=False: self._go())
        for b in (clear, whole):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.go)
        lay.addLayout(buttons)
        self.as_person.toggled.connect(self._mode)
        self.object, self.points = True, []

    def _mode(self, person: bool):
        self.canvas.points = []
        self.canvas.redraw()
        self.hint.setText("Draw around the person to pick them, or Search for the largest face." if person
                          else "Draw around the object or the part of the picture to find.")

    def _go(self, whole_picture: bool = False):
        self.object = self.as_object.isChecked()
        drawn = len(self.canvas.points) >= 3
        if self.object and not whole_picture and not drawn:
            self.hint.setText("Draw around the object first, or use the whole picture.")
            return
        self.points = list(self.canvas.points) if drawn and not whole_picture else []
        self.accept()


class PhotoViewer(QDialog):
    """A found photo, large, with this computer's ways to use it: Copy (to the
    clipboard), Save as..., and Open (in the system's picture viewer)."""

    def __init__(self, data: bytes, name: str, caption: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Photo")
        self.data, self.name = data, name
        lay = QVBoxLayout(self)
        self.pix = QPixmap()
        self.pix.loadFromData(data)
        self.picture = QLabel()
        self.picture.setObjectName("pg_viewer_picture")
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setPixmap(self.pix.scaled(900, 680, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(self.picture)
        if caption:
            lay.addWidget(plain(caption))
        row = QHBoxLayout()
        for text, obj, fn in (("Copy", "pg_viewer_copy", self.copy), ("Save as...", "pg_viewer_save", self.save),
                              ("Open", "pg_viewer_open", self.open_it)):
            b = QPushButton(text)
            b.setObjectName(obj)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

    def copy(self):
        QApplication.clipboard().setPixmap(self.pix)

    def save(self, path: str | None = None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save the photo", self.name, "JPEG (*.jpg)")
        if path:
            with open(path, "wb") as f:
                f.write(self.data)
        return path

    def open_it(self):
        path = os.path.join(tempfile.gettempdir(), self.name)
        with open(path, "wb") as f:
            f.write(self.data)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class _Clickable(QLabel):
    """A thumbnail that opens its photo."""

    def __init__(self, on_click, parent=None):
        super().__init__(parent)
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, e):
        self._on_click()


class _RowFrame(QFrame):
    """A compact list's row: a click on it (not on its tick or ⋯, which take
    their own) opens the item."""

    def __init__(self, on_click=None, parent=None):
        super().__init__(parent)
        self._on_click = on_click
        if on_click is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):                # noqa: N802 - Qt's name
        super().mouseReleaseEvent(e)
        if self._on_click is not None and e.button() == Qt.MouseButton.LeftButton \
                and self.rect().contains(e.position().toPoint()):
            self._on_click()


#: a task's priority as a colour: high red, medium amber, low blue
PRIORITY_TONES = {"high": "#e5484d", "medium": "#f5a524", "low": "#3b82f6"}


def _soft(hex_colour: str, alpha: float) -> str:
    """A #rrggbb colour as a see-through rgba() of it."""
    h = hex_colour.lstrip("#")
    if len(h) != 6:
        return "transparent"
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def _jpeg_label(data: bytes, size: int, name: str, on_click=None) -> QLabel:
    """A square picture from JPEG bytes; '(no picture)' when it will not load.
    With `on_click`, a click on it calls that (a result opens)."""
    img = _Clickable(on_click) if on_click else QLabel()
    img.setObjectName(name)
    img.setFixedSize(size, size)
    img.setAlignment(Qt.AlignmentFlag.AlignCenter)
    pm = QPixmap()
    if data and pm.loadFromData(data):
        img.setPixmap(pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation))
    else:
        img.setText("(no picture)")
    return img


def photo_why(why: dict) -> str:
    """Why a photo matched, in a line: who, when, where, the words it matched."""
    looks = f"looks like {why['looks_like']}" if why.get("looks_like") else ""
    bits = [looks, ", ".join(why.get("who") or []), str(why.get("when") or ""), str(why.get("where") or ""),
            ", ".join(why.get("matched_text") or [])]
    return " · ".join(b for b in bits if b) or "matched"


@block("photo_search")
class PhotoSearch(BlockView):
    """Find photos by words: the request, then the best photos with why each matched."""

    def build(self):
        row = QHBoxLayout()
        self.box = QLineEdit()
        self.box.setObjectName("pg_photo_words")
        self.box.setPlaceholderText("Words, a picture (or drop one here), or both: e.g. the beach last summer")
        self.setAcceptDrops(True)                    # drag a picture onto the search to search by it
        self.box.setAcceptDrops(False)               # (dropped on the words, it is still a picture, not a path)
        self.box.setMaxLength(300)
        self.box.returnPressed.connect(self.search)
        row.addWidget(self.box, 1)
        self.picture = None                         # (bytes, name, object, points) when one is added
        attach = QPushButton("Add picture...")
        attach.setObjectName("pg_photo_attach")
        attach.clicked.connect(lambda _=False: self._attach())
        row.addWidget(attach)
        row.addWidget(plain("Results", wrap=False))
        self.k_box = QSpinBox()                     # how many photos to bring back, any value 1-200
        self.k_box.setObjectName("pg_photo_k")
        self.k_box.setRange(1, 200)
        self.k_box.setValue(int(self.data.get("k") or 10))
        row.addWidget(self.k_box)
        self.hide_box = QCheckBox("Hide shirtless")            # the hub's setting, for every device
        self.hide_box.setObjectName("pg_photo_hide")
        self.hide_box.setChecked(bool(self.data.get("hide_shirtless", True)))
        self.hide_box.toggled.connect(lambda on: self.ctx.act("photo.settings", {"hide_shirtless": bool(on)}))
        row.addWidget(self.hide_box)
        self.show_all = False
        go = QPushButton("Search")
        go.setObjectName("pg_photo_words_go")
        go.clicked.connect(lambda _=False: self.search())
        row.addWidget(go)
        self.lay.addLayout(row)
        self._build_options()
        self.note = plain("")
        self.note.setObjectName("pg_photo_words_note")
        self.note.setStyleSheet(f"color: {self.ctx.muted};")
        self.lay.addWidget(self.note)
        self.steps = plain("")                       # what a picture search did, step by step
        self.steps.setObjectName("pg_photo_steps")
        self.steps.setStyleSheet(f"color: {self.ctx.muted}; font-size: 12px;")
        self.steps.setVisible(False)
        self.lay.addWidget(self.steps)
        self.show_hidden = QPushButton("Show them")
        self.show_hidden.setObjectName("pg_photo_show_hidden")
        self.show_hidden.setVisible(False)
        self.show_hidden.clicked.connect(lambda _=False: self._search_all())
        self.lay.addWidget(self.show_hidden)
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        self.lay.addLayout(self.grid)

    #: how the results may be ordered (a word search; a picture search is by likeness)
    SORTS = (("relevance", "Best match"), ("newest", "Newest first"), ("oldest", "Oldest first"))

    def _build_options(self):
        """More options (Gil, 2026-12-06), folded, NOTHING set by default: a
        date range, people (all or any of them), a place, which folders, and
        the order. Each one set takes the place of what the words say about it."""
        head = QHBoxLayout()
        self.more = QPushButton("More options ▸")
        self.more.setObjectName("pg_photo_more")
        self.more.setFlat(True)
        self.more.clicked.connect(lambda _=False: self._fold_options(not self.opts.isVisible()))
        head.addWidget(self.more)
        self.opts_line = plain("")                   # what is set, one line, while folded too
        self.opts_line.setObjectName("pg_photo_opts_line")
        self.opts_line.setStyleSheet(f"color: {self.ctx.muted};")
        head.addWidget(self.opts_line, 1)
        self.lay.addLayout(head)
        self.opts = QWidget()
        self.opts.setObjectName("pg_photo_opts")
        form = QFormLayout(self.opts)

        def day(name):
            on = QCheckBox()
            on.setObjectName(f"pg_photo_{name}_on")
            d = QDateEdit(QDate.currentDate())
            d.setObjectName(f"pg_photo_{name}")
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
            d.setEnabled(False)
            on.toggled.connect(d.setEnabled)
            on.toggled.connect(lambda _=False: self._say_options())
            d.dateChanged.connect(lambda _=None: self._say_options())
            box = QHBoxLayout()
            box.addWidget(on)
            box.addWidget(d)
            box.addStretch(1)
            return on, d, box
        self.from_on, self.from_day, b = day("from")
        form.addRow(plain("From", wrap=False), b)
        self.to_on, self.to_day, b = day("to")
        form.addRow(plain("To", wrap=False), b)
        people = [str(x) for x in self.data.get("people") or []]
        self.people = ChipsInput(people, many=True)
        self.people.setObjectName("pg_photo_people")
        for chip in self.people.chips.values():
            chip.toggled.connect(lambda _=False: self._say_options())
        self.people_mode = QComboBox()
        self.people_mode.setObjectName("pg_photo_people_mode")
        self.people_mode.addItem("All of them in the photo", "all")
        self.people_mode.addItem("Any of them", "any")
        who = QVBoxLayout()
        who.addWidget(self.people if people else plain("No one named yet: name faces in Who is this?"))
        who.addWidget(self.people_mode)
        form.addRow(plain("People", wrap=False), who)
        self.place = QLineEdit()
        self.place.setObjectName("pg_photo_place")
        self.place.setPlaceholderText("A town, a region or a country")
        self.place.setMaxLength(60)
        self.place.textChanged.connect(lambda _=None: self._say_options())
        form.addRow(plain("Place", wrap=False), self.place)
        srcs = [s for s in self.data.get("sources") or [] if isinstance(s, dict)]
        self.folders = ChipsInput([str(s["id"]) for s in srcs], {str(s["id"]): str(s.get("label") or s["id"])
                                                               for s in srcs}, many=True)
        self.folders.setObjectName("pg_photo_folders")
        for chip in self.folders.chips.values():
            chip.toggled.connect(lambda _=False: self._say_options())
        form.addRow(plain("Folders", wrap=False), self.folders if srcs else plain("Every folder"))
        self.sort = QComboBox()
        self.sort.setObjectName("pg_photo_sort")
        for value, label in self.SORTS:
            self.sort.addItem(label, value)
        self.sort.currentIndexChanged.connect(lambda _=0: self._say_options())
        form.addRow(plain("Order", wrap=False), self.sort)
        clear = QPushButton("Clear options")
        clear.setObjectName("pg_photo_opts_clear")
        clear.clicked.connect(lambda _=False: self.clear_options())
        form.addRow(clear)
        self.opts.setVisible(False)
        self.lay.addWidget(self.opts)

    def _fold_options(self, open_: bool):
        self.opts.setVisible(open_)
        self.more.setText("More options ▾" if open_ else "More options ▸")

    def options(self) -> dict:
        """The options set (nothing set: {})."""
        out: dict = {}
        if self.from_on.isChecked():
            out["date_from"] = self.from_day.date().toString("yyyy-MM-dd")
        if self.to_on.isChecked():
            out["date_to"] = self.to_day.date().toString("yyyy-MM-dd")
        people = [x for x in self.people.value().split(",") if x]
        if people:
            out["people"] = people
            if len(people) > 1:
                out["people_mode"] = self.people_mode.currentData()
        if self.place.text().strip():
            out["places"] = [self.place.text().strip()]
        folders = [x for x in self.folders.value().split(",") if x]
        if folders:
            out["sources"] = folders
        if self.sort.currentData() != "relevance":
            out["sort"] = self.sort.currentData()
        return out

    def _say_options(self):
        o = self.options()
        bits = []
        if "date_from" in o or "date_to" in o:
            bits.append(f"{o.get('date_from', 'any time')} to {o.get('date_to', 'now')}")
        if o.get("people"):
            bits.append(("with any of " if o.get("people_mode") == "any" else "with ") + ", ".join(o["people"]))
        if o.get("places"):
            bits.append("in " + o["places"][0])
        if o.get("sources"):
            bits.append(f"{len(o['sources'])} folder{'s' if len(o['sources']) != 1 else ''}")
        if o.get("sort"):
            bits.append(dict(self.SORTS)[o["sort"]].lower())
        self.opts_line.setText(" · ".join(bits))

    def clear_options(self):
        self.from_on.setChecked(False)
        self.to_on.setChecked(False)
        self.people.set_value("")
        self.people_mode.setCurrentIndex(0)
        self.place.clear()
        self.folders.set_value("")
        self.sort.setCurrentIndex(0)
        self._say_options()

    #: what a dropped file may be (the same as Add picture...)
    DROP_TYPES = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff")

    def _dropped_path(self, mime) -> str | None:
        """A picture in what is being dragged: an image file, or picture data
        (dragged out of a browser or another app), saved to a temporary file."""
        for url in mime.urls() if mime.hasUrls() else []:
            if url.isLocalFile() and url.toLocalFile().lower().endswith(self.DROP_TYPES):
                return url.toLocalFile()
        if mime.hasImage():
            img = mime.imageData()
            if isinstance(img, QImage) and not img.isNull():
                path = os.path.join(tempfile.gettempdir(), "photo-finder-dropped.png")
                if img.save(path, "PNG"):
                    return path
        return None

    def dragEnterEvent(self, e):
        if self._dropped_path(e.mimeData()) or e.mimeData().hasImage():
            e.acceptProposedAction()
            self.setStyleSheet("PhotoSearch { border: 2px dashed palette(highlight); border-radius: 8px; }")
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self.setStyleSheet("")

    def dropEvent(self, e):
        self.setStyleSheet("")
        path = self._dropped_path(e.mimeData())
        if path:
            e.acceptProposedAction()
            self._attach(path)

    def _attach(self, path: str | None = None):
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "A picture to search by", "",
                                                  "Pictures (*.jpg *.jpeg *.png *.heic *.webp)")
        if not path:
            return
        with open(path, "rb") as f:
            image = f.read(64 * 1024 * 1024)
        name = path.rsplit("/", 1)[-1]
        if not self.data.get("objects"):
            self.picture = (image, name, False, None)
        else:
            dlg = CircleDialog(image, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            self.picture = (image, name, dlg.object, dlg.points or None)
        what = ("the circled object" if self.picture[3] else "what is in it") if self.picture[2] else "this person"
        self.note.setText(f"Picture added ({name}): looking for {what}. Add words to narrow it, then Search.")

    def search(self):
        words = self.box.text().strip()
        k = self.k_box.value()
        opts = self.options()
        if opts.get("date_from") and opts.get("date_to") and opts["date_from"] > opts["date_to"]:
            self.note.setText("The From date is after the To date.")
            return
        if self.picture is not None and self.ctx.search_face is not None:
            image, name, obj, points = self.picture
            live = self.ctx.search_job is not None
            try:
                got = self.ctx.search_face(image, name, sources=opts.get("sources", []), period="all", k=k,
                                           object=obj, points=points, request=words, show_all=self.show_all,
                                           options=opts, **({"job": True} if live else {}))
            except TabError as e:
                self.note.setText(str(e))
                return
            if live and got.get("job"):
                self._follow(str(got["job"]))           # its steps shown as they happen
                return
            self._picture_results(got)
            return
        if (not words and not opts) or self.ctx.ask is None:
            return
        got = self.ctx.ask("photo.search", {"request": words, "k": k, "options": opts,
                                            **({"show_all": True} if self.show_all else {})}, None)
        if got is not None:
            self.show_results(got)

    #: how often a running search is asked how far it got
    POLL_MS = 300

    def _follow(self, job: str):
        """A search running on the hub: its steps drawn as they happen (Gil,
        2026-12-05: "show progress of search at each step"), the photos at the end."""
        _drop(self.grid)
        self.note.setText("Searching...")
        self.steps.setText("")
        self.steps.setVisible(True)
        old = getattr(self, "_poll", None)
        if old is not None:
            old.stop()
        self._poll = QTimer(self)
        self._poll.setInterval(self.POLL_MS)
        self._poll.timeout.connect(lambda j=job: self._poll_once(j))
        self._poll.start()

    def _poll_once(self, job: str):
        try:
            got = self.ctx.search_job(job)
        except TabError as e:
            self._poll.stop()
            self.note.setText(str(e))
            return
        steps = [str(x) for x in got.get("steps") or []]
        self.steps.setText("\n".join(steps))
        if not got.get("done"):
            return
        self._poll.stop()
        result = got.get("result") or {}
        if int(got.get("status") or 200) >= 400:
            self.note.setText(str(result.get("error") or "The search could not finish."))
            return
        self._picture_results(result)

    def _picture_results(self, got: dict):
        self.show_results({"results": [{**p, "why": {"when": str(p.get("taken") or "")[:10],
                                                      "matched_text": [p.get("match", "")]}}
                                       for p in got.get("photos") or []],
                           "ask": got.get("ask"), "note": "", "hidden": got.get("hidden", 0),
                           "steps": got.get("steps") or []})

    def _search_all(self):
        """This one search again, with the hidden photos shown."""
        self.show_all = True
        try:
            self.search()
        finally:
            self.show_all = False

    def open_photo(self, photo_id: str, why: str = ""):
        """A result, opened large to copy, save or open."""
        if self.ctx.photo_full is None:
            return None
        try:
            data = self.ctx.photo_full(photo_id)
        except TabError as e:
            self.note.setText(str(e))
            return None
        viewer = PhotoViewer(data, f"photo-{photo_id[:8]}.jpg", why, self)
        viewer.open()
        return viewer

    def show_results(self, got: dict):
        _drop(self.grid)
        ask = (got.get("ask") or {}).get("unknown_people") or []
        found = got.get("results") or []
        if ask:
            self.note.setText(f"Not named yet: {', '.join(map(str, ask))}. Name them in Who is this? first.")
            return
        steps = [str(x) for x in got.get("steps") or []]
        self.steps.setText("\n".join(f"{n}. {x}" for n, x in enumerate(steps, 1)))
        self.steps.setVisible(bool(steps))
        hidden = int(got.get("hidden") or 0)
        bits = [f"{len(found)} found" if found else (got.get("note") or "No photos match that.")]
        if hidden:
            bits.append(f"{hidden} shirtless hidden")
        similar = int(got.get("similar") or 0)            # a burst's other shots, folded into its first
        if similar:
            bits.append(f"{similar} near-identical shot{'' if similar == 1 else 's'} folded")
        self.note.setText(" · ".join(bits))
        self.show_hidden.setVisible(bool(hidden or similar))
        for i, p in enumerate(found):
            cell = QVBoxLayout()
            data = b""
            try:
                data = self.ctx.photo_thumb(str(p["id"])) if self.ctx.photo_thumb else b""
            except Exception:              # noqa: BLE001 - a missing thumbnail, not a failed search
                data = b""
            why = photo_why(p.get("why") or {})
            tile = _jpeg_label(data, 150, "pg_photo_words_result",
                               on_click=lambda pid=str(p["id"]), w=why: self.open_photo(pid, w))
            tile.setToolTip("Open, copy or save")
            cell.addWidget(tile)
            cap = plain(photo_why(p.get("why") or {}))
            cap.setMaximumWidth(150)
            cap.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
            cell.addWidget(cap)
            self.grid.addLayout(cell, i // 4, i % 4)


@block("who_is_this")
class WhoIsThis(BlockView):
    """Name the faces found, one card at a time: suggested names, a typed name,
    Not a person, Skip, Never ask. Each answer teaches the people model."""

    def build(self):
        self.cards = list(self.data.get("cards") or [])
        self.at = 0
        self.body = QVBoxLayout()
        self.lay.addLayout(self.body)
        self.draw()

    def draw(self):
        _drop(self.body)
        if self.at >= len(self.cards):
            done = plain("No faces waiting. Look inside, under Folders, finds more." if not self.cards
                         else "That's the session. Open the tab again for more.")
            done.setObjectName("pg_who_done")
            done.setStyleSheet(f"color: {self.ctx.muted};")
            self.body.addWidget(done)
            return
        card = self.cards[self.at]
        count = plain(f"{self.at + 1} of {len(self.cards)} · {card.get('faces', 1)} photos of this face", wrap=False)
        count.setStyleSheet(f"color: {self.ctx.muted};")
        self.body.addWidget(count)
        data = b""
        try:
            data = self.ctx.face_crop(str(card["face_id"])) if self.ctx.face_crop else b""
        except Exception:                  # noqa: BLE001 - shown as no picture
            data = b""
        self.body.addWidget(_jpeg_label(data, 160, "pg_who_face"))
        sugg = QHBoxLayout()
        for s in card.get("suggestions") or []:
            b = QPushButton(str(s.get("name") or ""))
            b.setObjectName("pg_who_suggest")
            pid = s.get("person_id")
            b.clicked.connect(lambda _=False, pid=pid: self.answer("name", person_id=pid))
            sugg.addWidget(b)
        sugg.addStretch(1)
        self.body.addLayout(sugg)
        named = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setObjectName("pg_who_name")
        self.name.setPlaceholderText("Who is this?")
        self.name.setMaxLength(60)
        self.name.returnPressed.connect(lambda: self.answer("name", name=self.name.text()))
        named.addWidget(self.name, 1)
        save = QPushButton("Save")
        save.setObjectName("pg_who_save")
        save.clicked.connect(lambda _=False: self.answer("name", name=self.name.text()))
        named.addWidget(save)
        self.body.addLayout(named)
        rest = QHBoxLayout()
        for text, act, tip in (("Not a person", "not_person", "Not a face: never shown again"),
                               ("Skip", "skip", "Ask again another time"),
                               ("Never ask", "never", "Leave this face unnamed for good")):
            b = QPushButton(text)
            b.setObjectName(f"pg_who_{act}")
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, a=act: self.answer(a))
            rest.addWidget(b)
        rest.addStretch(1)
        self.body.addLayout(rest)

    def answer(self, how: str, *, name: str = "", person_id=None):
        if how == "name" and not person_id and not name.strip():
            return
        card = self.cards[self.at]
        values = {"answer": how, **({"person_id": person_id} if person_id else {}),
                  **({"name": name.strip()} if name.strip() and not person_id else {})}
        if how == "skip" or (self.ctx.ask and self.ctx.ask("photo.who", values, card["face_id"]) is not None):
            self.at += 1
            self.draw()


@block("tick_size")
class TickSizeBlock(BlockView):
    """Task circle size: a slider, drawn live on every task row in the window,
    kept on this computer (the phone has its own)."""

    def build(self):
        row = QHBoxLayout()
        lab = plain(str(self.spec.get("label") or "Task circle size"), wrap=False)
        row.addWidget(lab)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("pg_tick_size")
        self.slider.setRange(int(TICK_MIN * 100), int(TICK_MAX * 100))
        self.slider.setValue(int(round(tick_scale() * 100)))
        self.slider.setMinimumWidth(180)
        self.slider.valueChanged.connect(self._set)
        row.addWidget(self.slider, 1)
        normal = QPushButton("Normal size")
        normal.setObjectName("pg_tick_normal")
        normal.clicked.connect(lambda _=False: self.slider.setValue(int(TICK_DEFAULT * 100)))
        row.addWidget(normal)
        self.lay.addLayout(row)

    def _set(self, value: int) -> None:
        QSettings("MACalendar", "tasks").setValue("tick_scale", value / 100)
        for t in (self.window() or self).findChildren(QToolButton):
            if t.property("tick_base"):
                round_tick(t, bool(t.property("tick_done")), int(t.property("tick_base")))


class _Flow(QLayout):
    """Widgets left to right, wrapping onto the next line when the width runs out."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items, self._gap = [], spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        return size

    def _place(self, rect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            if x + hint.width() > rect.right() + 1 and line:
                x, y, line = rect.x(), y + line + self._gap, 0
            if move:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._gap
            line = max(line, hint.height())
        return y + line - rect.y()


#: per daily_line block (tab/id): the Suggest count and request typed, whether
#: a Suggest is still writing, and how many of the last one came back, kept
#: across a redraw of the whole tab (an Accept redraws it, so All lines shows the new line)
_DAILY_KEPT: dict[str, dict] = {}
#: per daily_line block (tab/id): the one drawn now, where a Suggest that was
#: asked from an earlier drawing lands (the 24B model takes 5-30s, and the tab
#: may be redrawn meanwhile: the old block is gone by then)
_DAILY_LIVE: dict[str, QWidget] = {}
#: the fold holding Suggest and its drafts (Gil: "More lines" read as "show more")
SUGGEST_FOLD = "Suggest new lines"
#: the widest a daily line's card and its Or try grow on the computer
DAILY_MAX_W = 760


@block("daily_line")
class DailyLineBlock(BlockView):
    """Today's line, per genre (Any, or one of the block's groups), with
    Shuffle; and, when the block keeps drafts, Suggest: the model writes a few
    new lines, each waiting here for Accept or Reject (or all at once).
    Every press asks the server again (block.query) and redraws this block."""

    def build(self):
        self.group = str(QSettings("MACalendar", "daily_line").value(self._key(), "") or "")
        if self.group and self.group not in (self.data.get("groups") or []):
            self.group = ""
        self.host = QWidget()
        # a comfortable reading width on a wide window (Gil's pick): the card stopped looking stretched
        self.host.setMaximumWidth(DAILY_MAX_W)
        self.inner = QVBoxLayout(self.host)
        self.inner.setContentsMargins(0, 0, 0, 0)
        # in a row with the spare width beside it: aligned left, the card still fills up to the cap
        # and wraps its line (an AlignLeft shrank it to its hint and cut the line's second row)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.host, 1)
        row.addStretch(0)
        self.lay.addLayout(row)
        _DAILY_LIVE[self._key()] = self
        _announce(self._key(), self.group)
        self._render()

    def _key(self) -> str:
        # the tab's NAME, as the phone keys it (this was the whole description)
        return f"{self.ctx.tab.get('name', '')}/{self.spec.get('id') or ''}"

    def _kept(self) -> dict:
        return _DAILY_KEPT.setdefault(self._key(), {"n": 5, "request": "", "more": None, "busy": False,
                                                    "short": ""})

    def _ask(self, values: dict, reload: bool = False) -> None:
        """`reload` when the lines themselves changed (accept, edit, remove),
        so the rest of the tab (a list of every line) is drawn again too."""
        if not self.ctx.ask:
            return
        if values.get("do") in ("accept", "reject"):
            self._kept()["short"] = ""                  # the note was about those drafts
        got = self.ctx.ask("block.query", values, str(self.spec.get("id") or ""), reload=reload)
        if isinstance(got, dict) and "picks" in got:
            self.data = got
            self._render()

    def _pick_group(self, g: str) -> None:
        self.group = g
        QSettings("MACalendar", "daily_line").setValue(self._key(), g)
        _announce(self._key(), g)
        self._render()

    def _render(self) -> None:
        _clear(self.inner)
        d = self.data
        accent = _styles.BLUE
        on = _styles.on_color(accent)                   # white on a light accent (teal, amber) could not be read
        # the genre over the line, in the accent: a light accent on the pale card, darkened to be read
        ink = accent if self.ctx.dark or on == "#ffffff" else _styles._darken(accent, 0.45)
        border = _styles.D_GRAY_BORDER if self.ctx.dark else _styles.GRAY_BORDER
        groups = [str(g) for g in d.get("groups") or []]
        if groups:                                      # genres as chips, wrapping on a narrow window
            chips = QWidget()
            chips.setObjectName("pg_daily_groups")
            flow = _Flow(chips, 6)
            for g in ["", *groups]:
                b = QPushButton((g or "Any").replace("&", "&&"))      # "&" would mark a shortcut key
                b.setObjectName("pg_daily_chip")
                b.setProperty("group", g)
                b.setCheckable(True)
                b.setChecked(g == self.group)
                b.setStyleSheet("QPushButton { border-radius: 12px; padding: 4px 12px; }"
                                f"QPushButton:checked {{ background: {accent}; color: {on}; border-color: {accent}; }}")
                b.clicked.connect(lambda _=False, g=g: self._pick_group(g))
                flow.addWidget(b)
            self.inner.addWidget(chips)
            self.inner.addSpacing(6)                    # the chips and the card were 6px apart, the card 20 from Or try
        pick = (d.get("picks") or {}).get(self.group)
        # the day's line is the page: a tall card, the line large, one strong button (Shuffle)
        card = QFrame()
        card.setObjectName("pg_daily_card")
        card.setMinimumHeight(170)
        card.setStyleSheet(f"QFrame#pg_daily_card {{ background: {_soft(accent, 0.09)}; border: 1px solid "
                           f"{_soft(accent, 0.40)}; border-radius: 14px; }}"
                           " QFrame#pg_daily_card QLabel { background: transparent; border: none; }")
        v = QVBoxLayout(card)
        v.setContentsMargins(26, 20, 22, 20)
        v.setSpacing(12)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        # the line's genre (under Any too); with no line yet, the genre picked
        tag = plain(((pick or {}).get("group") or self.group or "Today").upper(), wrap=False)
        tag.setObjectName("pg_daily_tag")
        tag.setStyleSheet(f"color: {ink}; font-size: 11px; font-weight: 700; letter-spacing: 1.5px;")
        top.addWidget(tag)
        # how many Shuffle goes through, used below; not said on the card (Gil, 2026-12-08: "What is 93
        # lines in all... i dont understand"): All lines already says how many there are
        n = int((d.get("counts") or {}).get(self.group) or 0)
        top.addStretch(1)
        if pick:                                        # the line itself: reword it, or take it off the list
            for icon, tip, oid, how in (("pencil", "Edit this line", "pg_daily_edit", self._edit),
                                        ("trash", "Remove this line", "pg_daily_remove", self._remove)):
                b = QPushButton()
                b.setObjectName(oid)
                b.setIcon(icons.icon(icon, self.ctx.muted, 15))
                b.setToolTip(tip)
                b.setFlat(True)
                b.setFixedSize(28, 28)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setStyleSheet("QPushButton { border: none; border-radius: 6px; background: transparent; }"
                                f" QPushButton:hover {{ background: {_soft(accent, 0.18)}; }}")
                b.clicked.connect(lambda _=False, h=how, p=pick: h(p))
                top.addWidget(b)
        v.addLayout(top)
        where = f"in {self.group}" if self.group else "here"
        line = plain(pick["text"] if pick else f"No lines {where} yet."
                     + (" Open Suggest new lines below to have some written." if d.get("suggest") else ""))
        line.setObjectName("pg_daily_text")
        line.setStyleSheet("font-size: 24px; font-weight: 600; line-height: 130%;" if pick
                           else f"color: {self.ctx.muted}; font-size: 15px;")
        v.addWidget(line)
        follow = (d.get("follow") or {}).get(pick["id"]) if pick else None
        if follow:                                      # what to ask once they answer
            then = plain("TO KEEP IT GOING", wrap=False)
            then.setStyleSheet(f"color: {ink}; font-size: 11px; font-weight: 700; letter-spacing: 1.5px;")
            v.addSpacing(4)                             # a margin in its style sheet indented it 3px off the line
            v.addWidget(then)
            for q in follow:                            # the bullet hangs: a wrapped question lines up under its words
                row = QHBoxLayout()
                row.setSpacing(8)
                dot = plain("\u2022", wrap=False)
                dot.setStyleSheet(f"color: {ink}; font-size: 14px;")
                row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
                f = plain(q)
                f.setObjectName("pg_daily_follow_up")
                f.setStyleSheet("font-size: 14px;")
                row.addWidget(f, 1)
                v.addLayout(row)
        v.addStretch(1)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 6, 0, 0)
        foot.setSpacing(10)
        if pick and d.get("suggest") and not follow:    # a model is there to write follow-ups
            fb = QPushButton("What to ask next")
            fb.setObjectName("pg_daily_follow")
            fb.setCursor(Qt.CursorShape.PointingHandCursor)
            fb.setToolTip("Three follow-up questions for once they answer")
            fb.setStyleSheet(f"QPushButton {{ color: {ink}; background: transparent; border: 1px solid "
                             f"{_soft(accent, 0.55)}; border-radius: 8px; padding: 7px 14px; font-weight: 600; }}"
                             f" QPushButton:hover {{ background: {_soft(accent, 0.15)}; }}")
            fb.clicked.connect(lambda _=False, b=fb, p=pick: self._follow(b, p))
            foot.addWidget(fb)
        foot.addStretch(1)
        shuffle = QPushButton("Shuffle")
        shuffle.setObjectName("pg_daily_shuffle")
        shuffle.setCursor(Qt.CursorShape.PointingHandCursor)
        # both 1px taller than their text alike, so the two buttons stand the same height
        shuffle.setStyleSheet(f"QPushButton {{ background: {accent}; color: {on}; border: 1px solid {accent};"
                              " border-radius: 8px; padding: 7px 22px; font-weight: 700; }")
        shuffle.clicked.connect(lambda _=False: self._ask({"do": "shuffle", "group": self.group}))
        # nothing to shuffle to with one line or none: a dimmed filled button read as broken, so none at all
        shuffle.setVisible(n > 1)
        foot.addWidget(shuffle)
        v.addLayout(foot)
        self.inner.addWidget(card)
        others = (d.get("more") or {}).get(self.group) or []
        if pick and others:                             # a few more to choose from, one tap to use
            head = plain("OR TRY")
            head.setObjectName("pg_daily_more_head")
            head.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px; font-weight: 700; letter-spacing: 1.5px;"
                               " padding: 10px 2px 2px 2px;")
            self.inner.addWidget(head)
            for x in others:
                self.inner.addWidget(self._other_row(x, border, ink))
        target = self.inner
        if d.get("suggest"):                            # Suggest and its drafts, folded under Suggest new lines
            waiting = len(d.get("drafts") or [])
            kept = self._kept().get("more")
            # open by itself while drafts wait, or when this genre has no line yet (Suggest is the way to some)
            shown = kept if kept is not None else (waiting > 0 or not pick)
            fold = QToolButton()
            fold.setObjectName("pg_daily_more")
            fold.setText(f"  {SUGGEST_FOLD}" + (f" ({waiting} waiting)" if waiting else ""))
            fold.setCheckable(True)
            fold.setChecked(shown)
            fold.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            fold.setArrowType(Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow)
            # as the tab's own folding headings draw (Your lines under it was a size larger)
            fold.setStyleSheet(fold_style(self.ctx.dark))
            more = QWidget()
            more.setObjectName("pg_daily_more_body")
            target = QVBoxLayout(more)
            target.setContentsMargins(0, 0, 0, 0)
            more.setVisible(shown)

            def flip(on: bool, f=fold, m=more):
                self._kept()["more"] = on
                f.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
                m.setVisible(on)
            fold.toggled.connect(flip)
            self.inner.addWidget(fold)
            self.inner.addWidget(more)
        if d.get("suggest"):
            row = QHBoxLayout()
            row.setContentsMargins(0, 6, 0, 0)
            row.addWidget(plain("Ask the model for", wrap=False))
            self.count = QSpinBox()
            self.count.setObjectName("pg_daily_count")
            self.count.setRange(1, int(d.get("max_suggest") or 20))
            self.count.setValue(int(self._kept()["n"]))
            row.addWidget(self.count)
            row.addWidget(plain("new lines" + (f" in {self.group}" if self.group else ""), wrap=False))
            row.addStretch(1)
            w = QWidget()
            w.setLayout(row)
            target.addWidget(w)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            self.prompt = QLineEdit()
            self.prompt.setObjectName("pg_daily_prompt")
            self.prompt.setMaxLength(200)
            self.prompt.setPlaceholderText(str(d.get("hint") or "What kind? e.g. a first date"))
            self.prompt.setClearButtonEnabled(True)
            self.prompt.setText(self._kept()["request"])          # kept until they clear it
            self.prompt.textChanged.connect(lambda t: self._kept().__setitem__("request", t))
            self.prompt.returnPressed.connect(lambda: self._suggest(suggest))
            row.addWidget(self.prompt, 1)
            busy = bool(self._kept()["busy"])
            suggest = QPushButton("Writing..." if busy else "Suggest")
            suggest.setObjectName("pg_daily_suggest")
            suggest.setEnabled(not busy)                # one at a time, even across a redraw
            suggest.clicked.connect(lambda _=False: self._suggest(suggest))
            row.addWidget(suggest)
            w = QWidget()
            w.setLayout(row)
            target.addWidget(w)
            if self._kept()["short"]:                   # fewer came back than were asked for: say so
                short = plain(self._kept()["short"])
                short.setObjectName("pg_daily_short")
                short.setStyleSheet(f"color: {self.ctx.muted}; font-size: 12px;")
                target.addWidget(short)
        drafts = d.get("drafts") or []
        if drafts:
            box = QFrame()
            box.setObjectName("pg_daily_drafts")
            box.setStyleSheet(f"QFrame#pg_daily_drafts {{ border: 1px solid {border}; border-radius: 10px; }}"
                              " QFrame#pg_daily_drafts QLabel { background: transparent; border: none; }")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(14, 10, 14, 10)
            title = plain(f"Suggested ({len(drafts)}): keep the ones you like")
            title.setStyleSheet("font-weight: 700;")
            bv.addWidget(title)
            for x in drafts:
                bv.addWidget(self._draft_row(x, border))
            if len(drafts) > 1:                         # one suggestion has its own Accept and Reject
                bv.addLayout(self._both())
            target.addWidget(box)

    def _other_row(self, x: dict, border: str, accent: str) -> QWidget:
        """One of "Or try": the line (and its genre under Any), and Use to make it today's.
        `accent` is the readable one (darkened on a light page: teal text on white was faint)."""
        w = QFrame()
        w.setObjectName("pg_daily_other")
        w.setStyleSheet(f"QFrame#pg_daily_other {{ border: none; border-bottom: 1px solid {border}; }}"
                        " QFrame#pg_daily_other QLabel { border: none; background: transparent; }")
        row = QHBoxLayout(w)
        row.setContentsMargins(2, 8, 0, 8)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = plain(x["text"])
        t.setObjectName("pg_daily_other_text")
        t.setStyleSheet("font-size: 14px;")
        col.addWidget(t)
        if x.get("group") and not self.group:
            g = plain(str(x["group"]), wrap=False)
            g.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
            col.addWidget(g)
        row.addLayout(col, 1)
        use = QPushButton("Use")
        use.setObjectName("pg_daily_use")
        use.setCursor(Qt.CursorShape.PointingHandCursor)
        use.setToolTip("Make this today's line")
        use.setStyleSheet(f"QPushButton {{ color: {accent}; background: transparent; border: none; font-weight: 700;"
                          " padding: 4px 10px; }"
                          f" QPushButton:hover {{ background: {_soft(accent, 0.15)}; border-radius: 6px; }}")
        use.clicked.connect(lambda _=False, i=x["id"]: self._ask({"do": "pick", "group": self.group, "id": i}))
        row.addWidget(use, 0, Qt.AlignmentFlag.AlignVCenter)
        return w

    def _both(self) -> QHBoxLayout:
        """Accept all and Reject all, under the suggestions."""
        both = QHBoxLayout()
        both.setContentsMargins(0, 6, 0, 0)
        for label, oid, accept in (("Accept all", "pg_daily_accept_all", True),
                                   ("Reject all", "pg_daily_reject_all", False)):
            b = QPushButton(label)
            b.setObjectName(oid)
            b.clicked.connect(lambda _=False, a=accept: self._ask(
                {"do": "accept" if a else "reject", "ids": "all"}, reload=a))
            both.addWidget(b)
        both.addStretch(1)
        return both

    def _draft_row(self, x: dict, border: str) -> QWidget:
        """A suggestion: its words at full width, its genre, then Accept, Edit and Reject under it."""
        w = QFrame()
        w.setObjectName("pg_daily_draft_row")
        w.setStyleSheet(f"QFrame#pg_daily_draft_row {{ border: none; border-top: 1px solid {border}; }}")
        col = QVBoxLayout(w)
        col.setContentsMargins(0, 8, 0, 0)
        col.setSpacing(4)
        text = plain(x["text"])
        text.setObjectName("pg_daily_draft")
        col.addWidget(text)
        if x.get("group") and x["group"] != self.group:    # made under Any, or for another genre
            g = plain(str(x["group"]), wrap=False)
            g.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
            col.addWidget(g)
        row = QHBoxLayout()
        row.setSpacing(6)
        for label, oid, how in (("Accept", "pg_daily_accept", "accept"), ("Edit", "pg_daily_draft_edit", "edit"),
                                ("Reject", "pg_daily_reject", "reject")):
            b = QPushButton(label)
            b.setObjectName(oid)
            if how == "accept":                         # filled, as on the phone: accent text on a light button was faint
                b.setStyleSheet(f"QPushButton {{ background: {_styles.BLUE}; color: {_styles.on_color(_styles.BLUE)};"
                                " border: none; border-radius: 6px; padding: 5px 12px; font-weight: 600; }")
                b.clicked.connect(lambda _=False, i=x["id"]: self._ask({"do": "accept", "ids": [i]}, reload=True))
            elif how == "edit":
                b.clicked.connect(lambda _=False, x=x: self._edit(x, drafts=True))
            else:
                b.clicked.connect(lambda _=False, i=x["id"]: self._ask({"do": "reject", "ids": [i]}))
            row.addWidget(b)
        row.addStretch(1)
        col.addLayout(row)
        return w

    def _follow(self, button: QPushButton, line: dict) -> None:
        """Ask for follow-up questions to today's line, off the window's thread."""
        button.setEnabled(False)
        button.setText("Writing...")
        values = {"do": "followups", "id": line["id"]}
        bid = str(self.spec.get("id") or "")

        def done(got, b=button):
            live = _DAILY_LIVE.get(self._key(), self)
            if isinstance(got, dict) and "picks" in got:
                live.data = got
                live._render()
                return
            try:
                b.setEnabled(True)
                b.setText("What to ask next")
            except RuntimeError:                        # redrawn meanwhile
                pass
        if self.ctx.ask_later:
            self.ctx.ask_later("block.query", values, bid, done)
        else:
            done(self.ctx.ask("block.query", values, bid) if self.ctx.ask else None)

    def _edit(self, line: dict, drafts: bool = False) -> None:
        """Reword a line (or a draft before it is accepted)."""
        text, ok = QInputDialog.getText(self, "Edit line", "Line:", text=str(line.get("text") or ""))
        if ok and " ".join(text.split()) and " ".join(text.split()) != line.get("text"):
            self._ask({"do": "edit", "id": line["id"], "text": text, **({"set": "drafts"} if drafts else {})},
                      reload=not drafts)

    def _remove(self, line: dict) -> None:
        """Take a line off the list, after a Yes (No by default)."""
        if confirm(self, f"Remove this line?\n\n{line.get('text') or ''}"):
            self._ask({"do": "remove", "id": line["id"]}, reload=True)

    def _suggest(self, button: QPushButton) -> None:
        """Ask for new lines; the larger model takes a while, so the window
        keeps working and the button says so until they arrive."""
        kept = self._kept()
        if kept["busy"]:                                # Enter in the request box while one is writing
            return
        button.setEnabled(False)
        button.setText("Writing...")
        kept.update(n=int(self.count.value()), more=True, busy=True, short="")
        values = {"do": "suggest", "group": self.group, "count": kept["n"],
                  "prompt": self.prompt.text().strip()}
        bid = str(self.spec.get("id") or "")
        key = self._key()

        def done(got):
            kept["busy"] = False
            if isinstance(got, dict) and "picks" in got:
                added, asked = int(got.get("added") or 0), int(got.get("asked") or 0)
                kept["short"] = ("None were new enough to keep. Suggest again, or say what kind." if not added
                                 else f"Only {added} of {asked} were new enough to keep. Suggest again for more."
                                 if added < asked else "")
            # the block drawn now: the tab may have been redrawn while the model wrote
            live = _DAILY_LIVE.get(key)
            if live is None or sip.isdeleted(live):
                return
            if isinstance(got, dict) and "picks" in got:
                live.data = got
            live._render()                              # nothing came back: the reason is shown above
        if self.ctx.ask_later:
            self.ctx.ask_later("block.query", values, bid, done)
        else:
            QApplication.processEvents()
            done(self.ctx.ask("block.query", values, bid) if self.ctx.ask else None)


@block("button")
class Button(BlockView):
    def build(self):
        btn = QPushButton(self.spec.get("label", ""))
        btn.setObjectName("pg_button")
        btn.clicked.connect(lambda _=False: self._press())
        row = QHBoxLayout()
        row.addWidget(btn)
        row.addStretch(1)
        self.lay.addLayout(row)

    def _press(self):
        """Its action; one that takes something away asks first (No by default)."""
        action = str(self.spec.get("action") or "")
        if action in CONFIRM_ACTIONS and not confirm(self, CONFIRM_TEXT.get(action, "Are you sure?")):
            return
        self.ctx.act(action, dict(self.spec.get("values") or {}))


class EditDialog(QDialog):
    """A record's values, to change (the rows.update action)."""

    def __init__(self, ctx: Ctx, values: dict, parent=None, fields: dict | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit")
        self.inputs: dict[str, QWidget] = {}
        form = QFormLayout(self)
        for key, f in (ctx.fields if fields is None else fields).items():
            w = field_input(f)
            w.setObjectName(f"pg_edit_{key}")
            set_input(w, values.get(key))
            self.inputs[key] = w
            form.addRow(plain(f.get("label") or key, wrap=False), w)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self) -> dict:
        """Every field, an emptied one as None, so clearing a value sticks."""
        return {k: (None if input_value(w) == "" else input_value(w)) for k, w in self.inputs.items()}


#: a list's search, filter and k per tab/block, kept across redraws in this window
_LIST_KEPT: dict[str, dict] = {}
#: the group a daily line shows ("<tab>/<block>" -> group), and who follows it (a form)
_PICKED: dict[str, str] = {}
_FOLLOWERS: dict[str, list] = {}


def _announce(key: str, group: str) -> None:
    """A daily line's group changed: tell the blocks that follow it (a form's genre)."""
    _PICKED[key] = group
    alive = []
    for fn in _FOLLOWERS.get(key, []):
        try:
            fn(group)
            alive.append(fn)
        except RuntimeError:                            # its widget was redrawn away
            pass
    _FOLLOWERS[key] = alive


@block("list")
class List(BlockView):
    """A source's items, one row each. A tab's own record shows the fields
    the block names; the app's sources show their title (and time)."""

    def build(self):
        items = self.data.get("items") or []
        actions = self.spec.get("actions") or []
        if not items:
            empty = plain("Nothing here yet.")
            empty.setStyleSheet(f"color: {self.ctx.muted};")
            self.lay.addWidget(empty)
            return
        sp = self.spec
        if not (sp.get("search") or sp.get("filter") or int(sp.get("top") or 0)):
            for item in items:
                self.lay.addWidget(self._row(item, actions))
            return
        self._items, self._actions = items, actions
        st = self._state()
        bar = QHBoxLayout()
        bar.setSpacing(8)
        if sp.get("search"):                           # its own row: beside the controls it was squeezed to "Sea..."
            box = QLineEdit()
            box.setObjectName("pg_list_search")
            box.setPlaceholderText("Search")
            box.setClearButtonEnabled(True)
            box.setText(st["q"])
            box.textChanged.connect(lambda t: self._set("q", t))
            self.lay.addWidget(box)
        fkey = str(sp.get("filter") or "")
        if fkey:
            choices = list((self.ctx.fields.get(fkey) or {}).get("choices") or [])
            combo = QComboBox()
            combo.setObjectName("pg_list_filter")
            combo.addItems([f"All {(self.ctx.fields.get(fkey) or {}).get('label', fkey).lower()}s", *choices])
            combo.setCurrentIndex(choices.index(st["f"]) + 1 if st["f"] in choices else 0)
            combo.currentIndexChanged.connect(lambda i, c=choices: self._set("f", "" if i <= 0 else c[i - 1]))
            bar.addWidget(combo)
        if int(sp.get("top") or 0):
            bar.addWidget(plain("Show", wrap=False))
            k = QSpinBox()
            k.setObjectName("pg_list_top")
            k.setRange(1, int(sp.get("limit") or 100))
            k.setValue(int(st["k"]))
            k.setEnabled(not st["all"])
            k.valueChanged.connect(lambda v: self._set("k", int(v)))
            bar.addWidget(k)
            # every line, or the top k typed beside it: a toggle like the genre chips (a check box's
            # tick did not show in the dark theme)
            every = QPushButton("All")
            every.setObjectName("pg_list_all")
            every.setCheckable(True)
            every.setChecked(bool(st["all"]))
            every.setStyleSheet("QPushButton { border-radius: 12px; padding: 4px 12px; }"
                                f"QPushButton:checked {{ background: {_styles.BLUE}; "
                                f"color: {_styles.on_color(_styles.BLUE)}; border-color: {_styles.BLUE}; }}")
            every.toggled.connect(lambda on, box=k: (box.setEnabled(not on), self._set("all", bool(on))))
            bar.addWidget(every)
        bar.addStretch(1)
        w = QWidget()
        w.setLayout(bar)
        bar.setContentsMargins(0, 0, 0, 4)
        self.lay.addWidget(w)
        self.count = plain("")
        self.count.setObjectName("pg_list_count")
        self.count.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
        self.lay.addWidget(self.count)
        self.rows_host = QWidget()
        self.rows_lay = QVBoxLayout(self.rows_host)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(self.rows_host)
        self._fill()

    def _state(self) -> dict:
        """The search, filter and k, kept across a redraw (an edit, a delete)."""
        key = f"{self.ctx.tab.get('name', '')}/{self.spec.get('id') or ''}"
        return _LIST_KEPT.setdefault(key, {"q": "", "f": "", "k": int(self.spec.get("top") or 0), "all": False})

    def _set(self, k: str, v) -> None:
        self._state()[k] = v
        self._fill()

    def _fill(self) -> None:
        _clear(self.rows_lay)
        st = self._state()
        rows = [(self._text(i), i.get("data") or {}) for i in self._items]
        by = {id(r[1]): i for r, i in zip(rows, self._items)}
        shown, matched = query(rows, st["q"], str(self.spec.get("filter") or ""), st["f"],
                               int(st["k"]) if int(self.spec.get("top") or 0) and not st["all"] else 0)
        for _text, data in shown:
            self.rows_lay.addWidget(self._row(by[id(data)], self._actions))
        total = len(self._items)
        if not shown:
            self.count.setText("Nothing matches." if total else "")
        elif len(shown) < matched or matched < total:
            self.count.setText(f"Showing {len(shown)} of {matched}" + (f" (of {total} in all)" if matched < total else ""))
        else:
            self.count.setText(f"{total} in all")

    def _text(self, item: dict) -> str:
        source = self.spec.get("source", "rows")
        if source == "rows":
            data = item.get("data") or {}
            show = self.spec.get("show") or list(self.ctx.fields)
            parts = []
            for k in show:
                v = data.get(k)
                if v is None or v == "":
                    continue
                if isinstance(v, bool):
                    v = self.ctx.fields.get(k, {}).get("label", k) if v else ""
                parts.append(str(v))
            return " · ".join(p for p in parts if p) or "(empty)"
        if source == "events_today":
            t = str(item.get("start_time") or "")[11:16]
            return f"{t}  {item.get('title', '')}".strip()
        return str(item.get("title", ""))

    def _row(self, item: dict, actions: list) -> QWidget:
        row = QFrame()
        row.setObjectName("pg_row")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 2, 0, 2)
        rid = item.get("id")
        if "todo.toggle" in actions and self.spec.get("source") == "todos":
            box = QCheckBox()
            box.setObjectName("pg_toggle")
            box.setChecked(bool(item.get("completed")))
            box.clicked.connect(lambda _=False, r=rid: self.ctx.act("todo.toggle", None, r))
            h.addWidget(box)
        h.addWidget(plain(self._text(item)), 1)
        if self.spec.get("source") == "rows":
            if "rows.update" in actions:
                h.addWidget(self._tool("pencil", "Edit", "pg_edit",
                                       lambda _=False, it=item: self._edit(it)))
            if "rows.delete" in actions:
                h.addWidget(self._tool("trash", "Delete", "pg_delete",
                                       lambda _=False, it=item: self._delete(it)))
        return row

    def _tool(self, icon: str, tip: str, name: str, slot) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(name)
        btn.setIcon(icons.icon(icon, self.ctx.muted, 14))
        btn.setToolTip(tip)
        btn.setFlat(True)
        btn.setFixedSize(28, 28)                        # plain icons, as on the card (they sat in grey boxes)
        btn.setStyleSheet("QPushButton { border: none; background: transparent; border-radius: 6px; }"
                          f" QPushButton:hover {{ background: {_soft(_styles.BLUE, 0.15)}; }}")
        btn.clicked.connect(slot)
        return btn

    def _delete(self, item: dict) -> None:
        """A record taken away, after a Yes (No by default), as every delete asks."""
        if confirm(self, f"Delete \u201c{self._text(item)}\u201d?"):
            self.ctx.act("rows.delete", None, item.get("id"))

    def _edit(self, item: dict):
        dlg = EditDialog(self.ctx, item.get("data") or {}, self)
        self.dialog = dlg                       # tests reach the open dialog through this
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.ctx.act("rows.update", dlg.values(), item.get("id"))


#: a reading's zoom, continuous (the magnifier's slider), as a share of the app's size
ZOOM_MIN, ZOOM_MAX = 0.7, 4.0
#: the language name shown for a code in a reading's menu
LANG_NAMES = {"en": "English", "he": "Hebrew", "ar": "Arabic", "fr": "French", "es": "Spanish", "de": "German"}


def reading_prefs() -> dict:
    """This computer's choice for every reading: zoom, which side(s) it
    applies to, which side(s) are shown, and the layout."""
    q = QSettings("MACalendar", "reading")
    try:
        zoom = float(q.value("zoom", 1.0))
    except (TypeError, ValueError):
        zoom = 1.0
    pick = {k: str(q.value(k, d)) for k, d in (("zoom_on", "both"), ("show", "both"), ("layout", "auto"))}
    return {"zoom": max(ZOOM_MIN, min(zoom, ZOOM_MAX)),
            "zoom_on": pick["zoom_on"] if pick["zoom_on"] in ("both", "left", "right") else "both",
            "show": pick["show"] if pick["show"] in ("both", "left", "right") else "both",
            "layout": pick["layout"] if pick["layout"] in ("auto", "side", "stack") else "auto"}


def save_reading_prefs(prefs: dict) -> None:
    q = QSettings("MACalendar", "reading")
    for k, v in prefs.items():
        q.setValue(k, v)


@block("text_pair")
class TextPair(BlockView):
    """Today's section, each passage's two texts. The magnifier (top right)
    zooms the text on a continuous scale, on both languages or one, shows both languages or one, and lays them side
    by side or one above the other; Auto goes one above the other once the
    text is large or the window narrow. The texts wrap to the window's width,
    so they never run into each other. The choice is this computer's."""

    def build(self):
        items = self.data.get("items") or []
        total, first = self.data.get("total", 0), self.data.get("index", 0)
        where = self.data.get("heading") or (
            f"Finished: all {total} read." if self.data.get("finished") else
            f"{first + 1}–{first + len(items)} of {total}" if items else "Nothing to read yet.")
        top = QHBoxLayout()
        head = plain(where)
        head.setObjectName("pg_pair_where")
        head.setStyleSheet(f"color: {self.ctx.muted};")
        top.addWidget(head, 1)
        self.size_btn = QToolButton()
        self.size_btn.setObjectName("pg_pair_size")
        self.size_btn.setIcon(icons.icon("search", self.ctx.muted, 18))   # a magnifier, drawn
        self.size_btn.setText("Zoom")
        self.size_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.size_btn.setToolTip("Text size, which language it applies to, and layout")
        self.size_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.size_btn)
        left, right = self.spec.get("left"), self.spec.get("right")
        ln, rn = LANG_NAMES.get(left, left), LANG_NAMES.get(right, right)
        menu.addSection("Text size")
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setObjectName("pg_pair_zoom")
        self.zoom.setRange(int(ZOOM_MIN * 100), int(ZOOM_MAX * 100))
        self.zoom.setValue(int(reading_prefs()["zoom"] * 100))
        self.zoom.setMinimumWidth(200)
        self.zoom.valueChanged.connect(lambda v: self._set(zoom=v / 100))
        holder = QWidgetAction(menu)
        holder.setDefaultWidget(self.zoom)
        menu.addAction(holder)
        self._acts = {"normal": menu.addAction("Normal size", lambda: self.zoom.setValue(100))}
        menu.addSection("Size applies to")
        for name, on in (("Both", "both"), (ln, "left"), (rn, "right")):
            self._acts["zoom_on:" + on] = menu.addAction(name, lambda v=on: self._set(zoom_on=v))
        menu.addSection("Show")
        for name, show in ((f"{ln} and {rn}", "both"), (f"{ln} only", "left"), (f"{rn} only", "right")):
            self._acts["show:" + show] = menu.addAction(name, lambda v=show: self._set(show=v))
        menu.addSection("Layout")
        for name, lay in (("Automatic", "auto"), ("Side by side", "side"), ("One above the other", "stack")):
            self._acts["layout:" + lay] = menu.addAction(name, lambda v=lay: self._set(layout=v))
        for k, act in self._acts.items():
            if ":" in k:
                act.setCheckable(True)
        self.size_btn.setMenu(menu)
        if self.spec.get("source") == "corpus" and self.ctx.reading_plan is not None:
            plan = QToolButton()
            plan.setObjectName("pg_pair_plan")
            plan.setText("Plan")
            plan.setToolTip("Which books, in what order, from which chapter, from when")
            plan.clicked.connect(lambda _=False: self.edit_plan())
            top.addWidget(plan)
        top.addWidget(self.size_btn)
        self.lay.addLayout(top)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(self.body)
        self._items = items
        self._draw_texts()

    def edit_plan(self):
        """The plan of this reading, changed in its dialog and saved on the hub."""
        bid = str(self.spec.get("id") or "")
        try:
            plan = self.ctx.reading_plan(bid)
        except TabError as e:
            QMessageBox.information(self, "Reading plan", str(e))
            return

        sections = None
        if self.ctx.reading_sections is not None:
            sections = lambda work: self.ctx.reading_sections(bid, work)      # noqa: E731
        dlg = ReadingPlanDialog(plan, self._library, self, browse=self._browse, sections=sections)
        self.dialog = dlg                       # tests reach the open dialog through this
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.body()["parts"]:
            try:
                self.ctx.reading_plan(bid, dlg.body())
            except TabError as e:
                QMessageBox.information(self, "Reading plan", str(e))

    def _browse(self, path: str) -> dict:
        """One level of the hub's library (its fixed browse route); {} when unreachable."""
        if self.ctx.library_browse is None:
            return {}
        try:
            return self.ctx.library_browse(path)
        except TabError:
            return {}

    def _library(self, q: str) -> list:
        """Books in the hub's library matching `q` (its fixed search route)."""
        if not q or self.ctx.library_search is None:
            return []
        try:
            return self.ctx.library_search(q)
        except TabError:
            return []

    def _set(self, **change):
        prefs = {**reading_prefs(), **change}
        prefs["zoom"] = max(ZOOM_MIN, min(float(prefs["zoom"]), ZOOM_MAX))
        save_reading_prefs(prefs)
        self._draw_texts()

    def stacked(self, prefs: dict | None = None) -> bool:
        prefs = prefs or reading_prefs()
        if prefs["show"] != "both":
            return False
        if prefs["layout"] != "auto":
            return prefs["layout"] == "stack"
        # automatic: one above the other once the text is large or the window narrow
        return prefs["zoom"] >= 1.5 or 0 < self.width() < 520

    def _draw_texts(self):
        _clear(self.body_lay)
        prefs = reading_prefs()
        for k, act in self._acts.items():
            if ":" in k:
                kind, v = k.split(":", 1)
                act.setChecked(prefs[kind] == v)
        base = self.base_px()
        left, right = self.spec.get("left"), self.spec.get("right")

        def size_of(key):                            # zoomed, or normal on the side it does not apply to
            on = prefs["zoom_on"] == "both" or (prefs["zoom_on"] == "left") == (key == left)
            return round(base * (prefs["zoom"] if on else 1.0))
        keys = [left, right] if prefs["show"] == "both" else [left] if prefs["show"] == "left" else [right]
        stacked = self.stacked(prefs)
        self._stacked_now = stacked
        for item in self._items:
            box = _Passage(lambda it=item: self.ask_about(it))     # held, or right-clicked: Ask Jude
            box.setObjectName("pg_pair_passage")
            row = QVBoxLayout(box) if stacked else QHBoxLayout(box)
            row.setContentsMargins(0, 2, 0, 6)
            data = item.get("data") or {}
            for key in keys:
                text = str(data.get(key) or "")
                lab = plain(text)                          # word-wrapped: it fits the window's width
                lab.setObjectName("pg_pair_text")
                lab.setAlignment(Qt.AlignmentFlag.AlignTop | (Qt.AlignmentFlag.AlignRight if _rtl(text)
                                                              else Qt.AlignmentFlag.AlignLeft))
                lab.setStyleSheet(f"font-size: {size_of(key)}px;")
                row.addWidget(lab, 1)
            self.body_lay.addWidget(box)

    def ask_about(self, item: dict):
        """A passage held down or right-clicked: highlight part of it and ask
        Jude, as on the phone (Gil, 2026-12-05: "holding to ask Jude works on
        phone, not on pc")."""
        data = item.get("data") or {}
        texts = [str(data.get(k) or "") for k in (self.spec.get("left"), self.spec.get("right"))]
        dlg = AskJudeDialog(passage_ref(item, self.spec), [t for t in texts if t], self)
        self.ask_dialog = dlg                       # held: a test fills and sends it
        dlg.open()
        return dlg

    #: a wide window on a big screen reads from further away: the normal size
    #: grows with the width, up to WIDE_MAX times, from WIDE_FROM pixels
    WIDE_FROM, WIDE_MAX = 900, 1.6

    def base_px(self, width: int | None = None) -> float:
        """The normal text size in pixels for this width (the app's own size,
        larger in a wide window); the zoom multiplies it (up to ZOOM_MAX)."""
        px = QFontInfo(self.font()).pixelSize() or 14
        w = self.width() if width is None else width
        return px * max(1.0, min(self.WIDE_MAX, w / self.WIDE_FROM)) if w > 0 else px

    def resizeEvent(self, event):                      # noqa: N802 - Qt's name
        super().resizeEvent(event)
        if not getattr(self, "_items", None):
            return
        # the layout follows the window (narrow: stacked), and so does the size on a wide one
        base = round(self.base_px())
        if (reading_prefs()["layout"] == "auto" and self.stacked() != getattr(self, "_stacked_now", None)) \
                or base != getattr(self, "_base_now", base):
            self._draw_texts()
        self._base_now = base


class _Passage(QWidget):
    """One passage of a reading: right-click, or hold the mouse down, to ask
    Jude about it (the phone's hold)."""

    HOLD_MS = 600

    def __init__(self, on_ask, parent=None):
        super().__init__(parent)
        self._on_ask = on_ask
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(self.HOLD_MS)
        self._hold.timeout.connect(self._ask)
        from assistant.features.settings import jewish_on
        self._jude = jewish_on()                      # Settings ▸ "Jewish features"
        if self._jude:
            self.setToolTip("Right-click, or hold, to ask Jude about this passage")

    def _ask(self):
        if self._jude:
            self._on_ask()

    def contextMenuEvent(self, e):                    # noqa: N802 - Qt's name
        if not self._jude:
            return
        menu = QMenu(self)
        act = menu.addAction("Ask Jude about this")
        act.setObjectName("pg_pair_ask_jude")
        act.triggered.connect(self._ask)
        self.menu = menu                              # held: a test triggers it
        menu.popup(e.globalPos())

    def mousePressEvent(self, e):                     # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._hold.start()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):                   # noqa: N802
        self._hold.stop()                             # let go before the hold: a plain click
        super().mouseReleaseEvent(e)


def passage_ref(item: dict, spec: dict) -> str:
    """Where a passage is from: "Mishneh Torah, Sheqel Dues 1:3" (the phone's ref)."""
    pid = str(item.get("id") or "")
    if "|" in pid:
        work, where = pid.split("|", 1)
        return f"{work} {where}"
    work = str(spec.get("work") or "")
    return f"{work} {pid}".strip()


def jude_question(prompt: str, passage: str, ref: str) -> str:
    """The words sent: the question, then the passage and where it is from, so
    Jude's retrieval is grounded on the text itself (the phone's JudeInbox.question)."""
    q = prompt.strip() or "Explain this passage."
    return f"{q}\n\nOn {ref}: \u201c{passage.strip()}\u201d"


def open_jude(question: str) -> None:
    """The Jude window, asking `question` (its own process, as More > Ask Jude)."""
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    subprocess.Popen([sys.executable, "-m", "assistant.jude.app", "--ask", question],
                     cwd=repo, start_new_session=True)


class AskJudeDialog(QDialog):
    """A passage to highlight in (all of it counts when nothing is) and a
    question; Ask opens Jude with both (the phone's AskJudeSheet)."""

    def __init__(self, ref: str, texts: list, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ask Jude")
        self.ref = ref
        lay = QVBoxLayout(self)
        head = plain(ref)
        head.setStyleSheet("font-weight: 700;")
        lay.addWidget(head)
        self.texts = []
        for t in texts:
            box = QTextEdit()
            box.setObjectName("pg_ask_text")
            box.setReadOnly(True)
            box.setPlainText(t)
            if _rtl(t):
                box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            box.setMinimumHeight(90)
            lay.addWidget(box)
            self.texts.append(box)
        hint = plain("Highlight the words you mean, or leave it and Jude reads the whole passage.")
        hint.setStyleSheet("font-size: 11px;")
        lay.addWidget(hint)
        self.prompt = QLineEdit()
        self.prompt.setObjectName("pg_ask_prompt")
        self.prompt.setPlaceholderText("What does this mean?")
        self.prompt.returnPressed.connect(self.send)
        lay.addWidget(self.prompt)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        ask = bb.addButton("Ask", QDialogButtonBox.ButtonRole.AcceptRole)
        ask.setObjectName("pg_ask_send")
        bb.accepted.connect(self.send)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(560, 420)

    def question(self) -> str:
        picked = [b.textCursor().selectedText().replace("\u2029", "\n") for b in self.texts]
        picked = [p for p in picked if p.strip()]
        passage = "\n".join(picked) if picked else "\n".join(b.toPlainText() for b in self.texts)
        return jude_question(self.prompt.text(), passage, self.ref)

    def send(self):
        try:
            open_jude(self.question())
        except Exception as e:                        # noqa: BLE001 - say it, do not crash the reading
            QMessageBox.information(self, "Ask Jude", f"Jude could not be opened: {e}")
            return
        self.accept()


class ReadingPlanDialog(QDialog):
    """A reading's plan, built the way the reader wants it (Gil, 2026-12-05):
    books in any order, each opening to the sections it is read from and to,
    a book more than once if wanted; Up, Down, Remove; a book added by search
    or from the library's sections; and the day it starts."""

    def __init__(self, plan: dict, search: Callable[[str], list], parent=None,
                 browse: Callable[[str], dict] | None = None,
                 sections: Callable[[str], list] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Reading plan")
        self._search, self._browse, self._sections = search, browse, sections
        self._known: dict[str, list] = {}                 # a book's sections, read once
        lay = QVBoxLayout(self)
        lay.addWidget(plain("Your plan, in order: the first book is read now, and each next one starts "
                            "when the one before it ends. Open a book to choose the sections it is read "
                            "from and to. A book can come more than once."))
        self.parts = QTreeWidget()
        self.parts.setObjectName("pg_plan_parts")
        self.parts.setHeaderHidden(True)
        self.parts.setMinimumHeight(200)
        lay.addWidget(self.parts)
        for p in plan.get("parts") or [{"work": w.get("name"), "he": w.get("he", ""),
                                        "first": plan.get("begin", "") if i == 0 else "", "last": "",
                                        "sections": plan.get("chapters") if i == 0 else None}
                                       for i, w in enumerate(plan.get("works") or [])]:
            self._add(p)
        row = QHBoxLayout()
        for text, name, do in (("Up", "pg_plan_up", lambda: self._move(-1)), ("Down", "pg_plan_down", lambda: self._move(1)),
                               ("Remove", "pg_plan_remove", self._remove)):
            b = QPushButton(text)
            b.setObjectName(name)
            b.clicked.connect(lambda _=False, do=do: do())
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(plain("Add a book:"))
        find = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setObjectName("pg_plan_query")
        self.query.setPlaceholderText("Search, e.g. Shekalim or שקלים")
        self.query.returnPressed.connect(self._find)
        find.addWidget(self.query)
        go = QPushButton("Search")
        go.clicked.connect(lambda _=False: self._find())
        find.addWidget(go)
        lay.addLayout(find)
        self.found = QListWidget()
        self.found.setObjectName("pg_plan_found")
        self.found.setMaximumHeight(120)
        self.found.setToolTip("Double-click a book to add it to the end of the plan")
        self.found.itemDoubleClicked.connect(lambda it: (self._add(it.data(Qt.ItemDataRole.UserRole)),
                                                         self.found.clear(), self.found.hide()))
        self.found.hide()                                # shown once there is something to pick
        lay.addWidget(self.found)
        if browse is not None:
            self.tree = QTreeWidget()
            self.tree.setObjectName("pg_plan_tree")
            self.tree.setHeaderHidden(True)
            self.tree.setMinimumHeight(160)
            self.tree.setToolTip("The whole library by section, in Sefaria's order; double-click a book to add it")
            self.tree.itemExpanded.connect(self._expand)
            self.tree.itemDoubleClicked.connect(self._tree_pick)
            self._fill_tree(None, "")
            lay.addWidget(plain("...or browse the library by section:"))
            lay.addWidget(self.tree)
        form = QFormLayout()
        self.when = QComboBox()
        self.when.setObjectName("pg_plan_when")
        for text, v in ((f"As set ({plan.get('start') or 'none'})", "keep"), ("Today", "today"),
                        ("Tomorrow", "tomorrow"), ("On a day...", "date")):
            self.when.addItem(text, v)
        self.day = QDateEdit(QDate.currentDate())
        self.day.setObjectName("pg_plan_day")
        self.day.setCalendarPopup(True)
        self.day.setVisible(False)                       # only when a day is to be picked
        self.when.currentIndexChanged.connect(lambda _i: self.day.setVisible(self.when.currentData() == "date"))
        form.addRow("Starting", self.when)
        form.addRow("", self.day)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(620, 700)

    # ---- the plan's books, each opening to its From and To
    def _sections_for(self, work: str, given=None) -> list:
        if given is not None:
            self._known[work] = list(given)
        if work not in self._known:
            try:
                self._known[work] = list(self._sections(work)) if self._sections else []
            except Exception:                            # noqa: BLE001 - unreachable: whole book
                self._known[work] = []
        return self._known[work]

    def _add(self, p: dict):
        """A book at the end of the plan, read whole unless its From / To say otherwise."""
        if not isinstance(p, dict):                       # "Nothing by that name" picked
            return
        work = str(p.get("work") or p.get("name") or "")
        if not work:
            return
        top = QTreeWidgetItem()
        top.setData(0, Qt.ItemDataRole.UserRole, {"work": work, "he": p.get("he", "")})
        self.parts.addTopLevelItem(top)
        child = QTreeWidgetItem(top)
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(4, 2, 4, 2)
        secs = self._sections_for(work, p.get("sections"))
        first, last = QComboBox(), QComboBox()
        first.setObjectName("pg_plan_first")
        last.setObjectName("pg_plan_last")
        first.addItem("the start", "")
        last.addItem("the end", "")
        for sec in secs:
            first.addItem(str(sec), str(sec))
            last.addItem(str(sec), str(sec))
        first.setCurrentIndex(max(first.findData(str(p.get("first") or "")), 0))
        last.setCurrentIndex(max(last.findData(str(p.get("last") or "")), 0))
        row.addWidget(plain("From", wrap=False))
        row.addWidget(first)
        row.addWidget(plain("to", wrap=False))
        row.addWidget(last)
        row.addStretch(1)
        self.parts.setItemWidget(child, 0, holder)
        top.setData(0, Qt.ItemDataRole.UserRole + 1, (first, last))
        first.currentIndexChanged.connect(lambda _i, t=top: self._label(t))
        last.currentIndexChanged.connect(lambda _i, t=top: self._label(t))
        self._label(top)

    def _label(self, top):
        d = top.data(0, Qt.ItemDataRole.UserRole)
        first, last = top.data(0, Qt.ItemDataRole.UserRole + 1)
        n = self.parts.indexOfTopLevelItem(top) + 1
        f, t = first.currentData() or "", last.currentData() or ""
        span = "all of it" if not f and not t else f"{f or 'start'} to {t or 'end'}"
        top.setText(0, f"{n}. {d['work']}" + (f"   {d['he']}" if d.get("he") else "") + f"   ({span})")

    def _current(self) -> int:
        it = self.parts.currentItem()
        if it is None:
            return -1
        top = it.parent() or it
        return self.parts.indexOfTopLevelItem(top)

    def _all(self) -> list:
        return [self.part(i) for i in range(self.parts.topLevelItemCount())]

    def _redraw(self, parts: list, opened: set, select: int):
        """The plan drawn again in a new order (Qt drops an item's From / To
        widgets when the item is taken out, so it is rebuilt, not shuffled)."""
        self.parts.clear()
        for p in parts:
            self._add({**p, "sections": self._known.get(p["work"])})
        for i in opened:
            if 0 <= i < self.parts.topLevelItemCount():
                self.parts.topLevelItem(i).setExpanded(True)
        if 0 <= select < self.parts.topLevelItemCount():
            self.parts.setCurrentItem(self.parts.topLevelItem(select))

    def _opened(self) -> set:
        return {i for i in range(self.parts.topLevelItemCount()) if self.parts.topLevelItem(i).isExpanded()}

    def _move(self, d: int):
        i = self._current()
        if i < 0 or not 0 <= i + d < self.parts.topLevelItemCount():
            return
        parts, opened = self._all(), self._opened()
        parts[i], parts[i + d] = parts[i + d], parts[i]
        swap = {i: i + d, i + d: i}
        self._redraw(parts, {swap.get(x, x) for x in opened}, i + d)

    def _remove(self):
        i = self._current()
        if i < 0:
            return
        parts, opened = self._all(), self._opened()
        del parts[i]
        self._redraw(parts, {x - (x > i) for x in opened if x != i}, min(i, len(parts) - 1))

    def part(self, i: int) -> dict:
        top = self.parts.topLevelItem(i)
        first, last = top.data(0, Qt.ItemDataRole.UserRole + 1)
        return {"work": top.data(0, Qt.ItemDataRole.UserRole)["work"], "he": top.data(0, Qt.ItemDataRole.UserRole).get("he", ""),
                "first": first.currentData() or "", "last": last.currentData() or ""}

    # ---- finding a book
    def _fill_tree(self, parent, path: str):
        got = self._browse(path) if self._browse else {}
        for f in got.get("folders") or []:
            it = QTreeWidgetItem([f"{f.get('name')}" + (f"   {f['he']}" if f.get("he") else "")
                                  + f"   ({f.get('works', 0)})"])
            it.setData(0, Qt.ItemDataRole.UserRole, {"folder": "/".join(x for x in (path, f.get("name")) if x)})
            it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            (self.tree.addTopLevelItem(it) if parent is None else parent.addChild(it))
        for w in got.get("works") or []:
            it = QTreeWidgetItem([str(w.get("name") or "") + (f"   {w['he']}" if w.get("he") else "")])
            it.setData(0, Qt.ItemDataRole.UserRole, w)
            (self.tree.addTopLevelItem(it) if parent is None else parent.addChild(it))

    def _expand(self, item):
        data = item.data(0, Qt.ItemDataRole.UserRole) or {}
        if "folder" in data and item.childCount() == 0:
            self._fill_tree(item, data["folder"])

    def _tree_pick(self, item, _col=0):
        data = item.data(0, Qt.ItemDataRole.UserRole) or {}
        if "folder" not in data and data.get("name"):
            self._add({"work": data["name"], "he": data.get("he", "")})

    def _find(self):
        self.found.clear()
        for w in self._search(self.query.text().strip())[:15]:
            # where it sits, so books with one name read as different books
            where = f"   ({w['where']})" if w.get("where") else ""
            it = QListWidgetItem(str(w.get("name") or "") + (f"   {w['he']}" if w.get("he") else "") + where)
            it.setData(Qt.ItemDataRole.UserRole, {"work": w.get("name"), "he": w.get("he", "")})
            self.found.addItem(it)
        if not self.found.count():
            self.found.addItem("Nothing in the library by that name.")
        self.found.show()

    def body(self) -> dict:
        parts = [{k: v for k, v in self.part(i).items() if k != "he"} for i in range(self.parts.topLevelItemCount())]
        out = {"parts": parts}
        when = self.when.currentData()
        if when in ("today", "tomorrow"):
            out["start"] = when                   # the hub reads it as the reading's day (its turnover hour)
        elif when == "date":
            out["start"] = self.day.date().toString("yyyy-MM-dd")
        return out


def _rtl(text: str) -> bool:
    """Whether a text's first letter is written right to left (Hebrew, Arabic):
    the app's one reading of it (`plain.rtl`, DEVQA Q102)."""
    from assistant.calendar_ui import plain as _plain
    return _plain.rtl(text)


@block("day_marks")
class DayMarks(BlockView):
    """One line (the run), opening to the days under their weekday, each with
    its date, filled when done; a click marks or unmarks it. The "i" says how
    it works (the block's `info`, else the server's default)."""

    def build(self):
        head = QHBoxLayout()
        streak = self.data.get("streak", 0)
        self.toggle = QToolButton()
        self.toggle.setObjectName("pg_marks_toggle")
        self.toggle.setCheckable(True)
        self.toggle.setChecked(bool(self.spec.get("open")))
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if self.toggle.isChecked() else Qt.ArrowType.RightArrow)
        self.toggle.setStyleSheet("QToolButton { border: none; }")
        self.toggle.setToolTip("Show the days")
        head.addWidget(self.toggle)
        top = plain(" · ".join(p for p in (self.spec.get("label") or "",
                                           f"{streak} day{'s' if streak != 1 else ''} in a row") if p), wrap=False)
        top.setObjectName("pg_streak")
        top.setStyleSheet("font-weight: 600;")
        head.addWidget(top)
        head.addStretch(1)
        head.addWidget(info_button(
            "pg_marks_info", str(self.data.get("info") or ""),
            lambda: QMessageBox.information(self, "How this works", str(self.data.get("info") or "")),
            "QToolButton { border: 1px solid gray; border-radius: 9px; min-width: 16px; "
            "max-width: 16px; min-height: 16px; max-height: 16px; font-weight: 700; }"))
        self.lay.addLayout(head)

        self.grid_box = QWidget()
        grid = QGridLayout(self.grid_box)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setSpacing(4)
        monday = self.data.get("week_starts") == "monday"
        heads = ["M", "T", "W", "T", "F", "S", "S"] if monday else ["S", "M", "T", "W", "T", "F", "S"]
        for c, h in enumerate(heads):
            lab = plain(h, wrap=False)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setStyleSheet("color: gray; font-size: 10px; font-weight: 600;")
            grid.addWidget(lab, 0, c)
        days = self.data.get("days") or []
        lead = 0
        if days:
            wd = datetime.date.fromisoformat(days[0]["date"]).weekday()      # Monday = 0
            lead = wd if monday else (wd + 1) % 7
        accent = _styles.BLUE
        empty = _styles.D_GRAY_BORDER if self.ctx.dark else _styles.GRAY_BORDER
        for i, d in enumerate(days):
            k = lead + i
            day = datetime.date.fromisoformat(d["date"])
            b = QPushButton((day.strftime("%b ") if day.day == 1 else "") + str(day.day))
            b.setObjectName(f"pg_day_{d['date']}")
            b.setFixedSize(40, 26)
            b.setToolTip(day.strftime("%A %d %B") + (" - done" if d.get("done") else ""))
            ring = f"border: 2px solid {accent};" if d["date"] == self.data.get("today") else "border: none;"
            colour = "color: white;" if d.get("done") else ""
            fill = (LATE if d.get("late") else accent) if d.get("done") else empty   # caught up later: amber
            b.setStyleSheet(f"background: {fill}; border-radius: 5px; font-size: 11px; {colour} {ring}")
            if d.get("late"):
                b.setToolTip(b.toolTip() + " (read late)")
            b.clicked.connect(lambda _=False, d=d: self._open(d) if self.data.get("reads") else self._toggle(d))
            grid.addWidget(b, 1 + k // 7, k % 7)
        row = QHBoxLayout()
        row.addWidget(self.grid_box)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.grid_box.setVisible(self.toggle.isChecked())
        self.toggle.toggled.connect(self.grid_box.setVisible)
        self.toggle.toggled.connect(lambda on: self.toggle.setArrowType(
            Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))

    def _toggle(self, d: dict):
        if d.get("done") and d.get("row"):
            self.ctx.act("rows.delete", None, d["row"])
        else:
            self.ctx.act("rows.add", {self.spec.get("field"): d["date"]})

    def _open(self, d: dict):
        """A day of a reading: its section to read, then Mark as read (or Unmark)."""
        got = self.ctx.ask("block.query", {"date": d["date"]}, str(self.data.get("reads"))) if self.ctx.ask else None
        dlg = QDialog(self)
        dlg.setWindowTitle(datetime.date.fromisoformat(d["date"]).strftime("%A %d %B"))
        lay = QVBoxLayout(dlg)
        head = plain(str((got or {}).get("heading") or ""))
        head.setStyleSheet(f"color: {self.ctx.muted};")
        lay.addWidget(head)
        # the same zoom as the reading itself (this computer's choice), here too
        pair = next((b for b in self.ctx.tab.get("blocks") or [] if isinstance(b, dict)
                     and b.get("type") == "text_pair" and b.get("id") == self.data.get("reads")), {})
        base = QFontInfo(self.font()).pixelSize() or 14
        zrow = QHBoxLayout()
        zrow.addWidget(plain("Zoom", wrap=False))
        zoom = QSlider(Qt.Orientation.Horizontal)
        zoom.setObjectName("pg_day_zoom")
        zoom.setRange(int(ZOOM_MIN * 100), int(ZOOM_MAX * 100))
        zoom.setValue(int(reading_prefs()["zoom"] * 100))
        zrow.addWidget(zoom, 1)
        normal = QPushButton("Normal size")
        normal.clicked.connect(lambda _=False: zoom.setValue(100))
        zrow.addWidget(normal)
        lay.addLayout(zrow)
        body = QWidget()
        bl = QVBoxLayout(body)
        texts: list = []                        # (label, its side)
        for item in (got or {}).get("items") or []:
            for side, text in (item.get("data") or {}).items():
                lab = plain(str(text or ""))
                lab.setObjectName("pg_day_text")
                lab.setAlignment(Qt.AlignmentFlag.AlignRight if _rtl(str(text or "")) else Qt.AlignmentFlag.AlignLeft)
                bl.addWidget(lab)
                texts.append((lab, side))

        def sized(v: int):
            prefs = {**reading_prefs(), "zoom": v / 100}
            save_reading_prefs(prefs)
            for lab, side in texts:          # zoomed, or normal on the side it does not apply to
                on = prefs["zoom_on"] == "both" or not pair or \
                    (prefs["zoom_on"] == "left") == (side == pair.get("left"))
                lab.setStyleSheet(f"font-size: {round(base * (v / 100 if on else 1.0))}px;")
        zoom.valueChanged.connect(sized)
        sized(zoom.value())
        self.day_zoom = zoom                    # tests reach the slider through this
        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setMinimumSize(520, 360)
        lay.addWidget(scroll)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        mark = bb.addButton("Unmark" if d.get("done") else "Mark as read", QDialogButtonBox.ButtonRole.AcceptRole)
        mark.setObjectName("pg_mark_read")
        bb.rejected.connect(dlg.reject)
        bb.accepted.connect(dlg.accept)
        lay.addWidget(bb)
        self.dialog = dlg                       # tests reach the open dialog through this
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._toggle(d)


#: the task circle size, a share of the drawn default (this device's, like a reading's zoom)
TICK_MIN, TICK_MAX, TICK_DEFAULT = 0.35, 1.4, 0.8


def tick_scale() -> float:
    """This computer's task circle size (Tasks ▸ Settings ▸ Task circle size)."""
    try:
        v = float(QSettings("MACalendar", "tasks").value("tick_scale", TICK_DEFAULT))
    except (TypeError, ValueError):
        v = TICK_DEFAULT
    return max(TICK_MIN, min(v, TICK_MAX))


def round_tick(t, done: bool, size: int) -> None:
    """A task's tick drawn as a real circle, not a "○" character (a glyph
    scaled up sits off-centre and looks thin; Gil, 2026-12-06): a ring in the
    accent when open, filled green with a white check when done, as the phone
    draws it."""
    t.setProperty("tick_base", size)          # redrawn at a new size by the slider
    t.setProperty("tick_done", done)
    size = max(8, round(size * tick_scale()))
    t.setText("✓" if done else "")
    t.setAccessibleName("Done" if done else "Not done")
    t.setFixedSize(size, size)
    ring = "#34c759" if done else _styles.BLUE
    fill = ring if done else _soft(_styles.BLUE, 0.22)   # open: a faded accent, like the card behind it
    t.setStyleSheet(f"QToolButton {{ border: 2px solid {ring}; border-radius: {size // 2}px; background: {fill}; "
                    f"color: white; font-size: {size // 2 + 2}px; font-weight: 700; padding: 0; }}")


#: a day marked after it had passed (a missed reading caught up)
LATE = "#e0a030"


@block("table")
class Table(BlockView):
    """One line per group: its name, its count, its sum, and a bar."""

    def build(self):
        groups = self.data.get("groups") or []
        if not groups:
            empty = plain("Nothing here yet.")
            empty.setStyleSheet(f"color: {self.ctx.muted};")
            self.lay.addWidget(empty)
            return
        by_sum = bool(self.spec.get("sum"))
        grid = QGridLayout()
        heads = [self.ctx.fields.get(self.spec.get("group_by"), {}).get("label", ""), "Count"]
        if by_sum:
            heads.append(self.ctx.fields.get(self.spec.get("sum"), {}).get("label", "Sum"))
        for c, h in enumerate(heads):
            lab = plain(h, wrap=False)
            lab.setStyleSheet(f"color: {self.ctx.muted}; font-weight: 600;")
            grid.addWidget(lab, 0, c)
        top = max((g["sum"] if by_sum else g["count"]) for g in groups) or 1
        for r, g in enumerate(groups, start=1):
            cells = [g["key"] or "(none)", str(g["count"])]
            if by_sum:
                s = g["sum"]
                cells.append(str(int(s)) if float(s).is_integer() else f"{s:.2f}")
            for c, text in enumerate(cells):
                lab = plain(text, wrap=False)
                lab.setObjectName("pg_cell")
                grid.addWidget(lab, r, c)
            if self.spec.get("chart", "bar") == "bar":
                bar = QFrame()
                bar.setObjectName("pg_bar")
                bar.setFixedHeight(10)
                bar.setFixedWidth(max(2, int(160 * (g["sum"] if by_sum else g["count"]) / top)))
                bar.setStyleSheet(f"background: {_styles.BLUE}; border-radius: 3px;")
                grid.addWidget(bar, r, len(cells))
        grid.setColumnStretch(len(heads) + 1, 1)
        self.lay.addLayout(grid)


def fmt_value(kind: str, v, item: dict, now: float | None = None) -> str:
    """One key of an app source's item, drawn as its kind (spec.SOURCE_KEYS).
    A duration of a running item adds the time since it was read."""
    if kind == "duration":
        secs = float(v or 0)
        if item.get("running"):
            secs += max(0.0, (now or time.time()) - float(item.get("as_of") or 0))
        secs = int(secs)
        return f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
    if kind == "money":
        amount = f"{float(v or 0):.2f} {item.get('currency') or ''}".strip()
        # an item that says who pays reads it in words, as the old cards did
        who = item.get("direction") if float(v or 0) else ""
        return f"you owe {amount}" if who == "i_owe" else f"owed to you {amount}" if who == "owed_to_me" else amount
    if kind == "count":
        n = float(v or 0)
        return str(int(n)) if n.is_integer() else str(n)
    if kind == "time":
        return str(v or "")[11:16]
    if kind == "due":
        return due_words(str(v or ""))
    return "" if v is None else str(v)


def _empty(v) -> bool:
    """A value a card leaves off rather than draw a label with nothing after it."""
    return v is None or v == "" or v == []


def due_words(day: str, today=None) -> str:
    """A due day as people say it: Today, Tomorrow, Yesterday, a weekday this
    week, else "Mon 14 Dec" (the year only when it is not this one). The chip
    read "2026-12-07" (Gil, 2026-12-05)."""
    try:
        d = datetime.date.fromisoformat(day[:10])
    except ValueError:
        return day
    today = today or datetime.date.today()
    left = (d - today).days
    if left in (-1, 0, 1):
        return {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}[left]
    if 1 < left < 7:
        return d.strftime("%A")
    return f"{d:%a} {d.day} {d:%b}" + ("" if d.year == today.year else f" {d.year}")


#: a card's button text per item action (a running timer's says Stop)
ACTION_TEXT = {"counter.add": "+1", "counter.subtract": "-1", "plan.unapply": "Remove",
               "assignment.toggle": "Done", "counter.cashout": "Cash out", "ranker.open": "Open", "ranker_recipe.use": "Use",
               "todo.toggle": "Done", "subtask.toggle": "Done", "device.revoke": "Revoke", "attachment.open": "Open", "todo.to_event": "To calendar", "counter.reset": "Reset count to zero",
               "course.up": "Up", "course.down": "Down", "course.clear_completed": "Clear done",
               "assignment.to_event": "To calendar", "timer_session.split": "Split",
               "todo.unlink": "Unlink", "todo.up": "Up", "todo.down": "Down", "todo.today": "Do it today",
               "todo_list.up": "Move left", "todo_list.down": "Move right",
               "todo.link": "Link", "tag_suggestion.accept": "Yes", "tag_suggestion.reject": "No", "tag_suggestion.hide": "Hide",
               "workout_template.approve": "Approve"}
#: how devices hold a task's files (todo.attachment_copies), said under its Files list
COPIES_TEXT = {"every_device": "Every device keeps a copy of these files, so they open offline.",
               "on_demand": "Each file is fetched from the hub when it is opened."}
#: an action that flips its item's state carries that state (the route picks the way) and says which way
STATE_KEY = {"timer.toggle": "running", "tag.mode": "on"}
STATE_TEXT = {"timer.toggle": ("Start", "Stop"), "tag.mode": ("Tag mode", "Stop tag mode")}
#: a bulk action's count, read off its item, so the question can state it
COUNT_KEY = {"counter.reset": "presses", "course.clear_completed": "done"}


def due_tone(day) -> str:
    """A due date's colour by how soon it is: overdue red, today orange, this
    week blue; later or no date, none."""
    try:
        d = datetime.date.fromisoformat(str(day or "")[:10])
    except ValueError:
        return ""
    left = (d - datetime.date.today()).days
    return DUE_OVERDUE if left < 0 else DUE_TODAY if left == 0 else "#2f6fd0" if left <= 7 else ""


#: the two due tones a compact row is marked with (any later date leaves it neutral)
DUE_OVERDUE, DUE_TODAY = "#d0453a", "#e08a1e"


def action_text(action: str) -> str:
    """A card button's text: every named delete reads Delete."""
    return "Delete" if action.endswith(".delete") else ACTION_TEXT.get(action, action)


def confirm_text(action: str, title: str, note: str = "", count=None) -> str:
    """The question before an action that asks first; a delete names the item,
    and a bulk one says how many it takes."""
    if action == "todo.clear_completed":
        n = int(count or 0)
        return f"Delete all {n} completed task{'' if n == 1 else 's'}?"
    if action == "course.clear_completed":
        n = int(count or 0)
        return f"Delete all {n} completed assignment{'' if n == 1 else 's'} of \u201c{title}\u201d?"
    if action == "counter.reset":
        n = int(count or 0)
        return (f"Discard the {n} unpaid press{'' if n == 1 else 'es'} of \u201c{title}\u201d? "
                "No payment is logged; Cash out keeps a record. Cashed-out presses stay.")
    if action.endswith(".delete"):
        return f"Delete \u201c{title}\u201d? {note}".strip()
    if action == "device.revoke":
        return f"Revoke \u201c{title}\u201d? It keeps working only on its own, and can never act as you again."
    return CONFIRM_TEXT.get(action, "Are you sure?")
#: what a renderer asks before an item action it confirms (spec.CONFIRM_ACTIONS)
CONFIRM_TEXT = {"plan.unapply": "Take these events off the calendar?",
                "todo.clear_synced": "Remove the tasks the calendar sync added? Tasks you typed stay.",
                "ranker.new": "Start a new search? This table and its numbers are kept in Past searches; saved rankings stay.",
                "counter.cashout": "Mark everything owed on this counter as paid?"}


def confirm(parent, text: str) -> bool:
    """Yes / No, No by default. The box is `parent.confirm_box` while open."""
    box = QMessageBox(QMessageBox.Icon.Question, "Confirm", text,
                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, parent)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    box.setTextFormat(Qt.TextFormat.PlainText)
    parent.confirm_box = box
    try:
        return box.exec() == QMessageBox.StandardButton.Yes
    finally:
        parent.confirm_box = None


#: a card shows at most this many buttons; past it, the first two actions stay
#: and the rest go under More (a counter has +1, -1, Cash out, Reset, Delete,
#: Edit and five detail lists)
CARD_BUTTONS = 4
#: card buttons drawn large (Gil, 2026-12-02: the counter's + and - were too small)
BIG_BUTTONS = ("pg_card_counter.add", "pg_card_counter.subtract")
#: an action drawn as a card's one big button, the rest as icons (a timer's Start / Stop)
PRIMARY_ACTIONS = ("timer.toggle",)
#: the icon a card's secondary option is drawn with (by its help key)
ICON_FOR = {"edit": "pencil", "detail": "list"}


def overflow(buttons: list, n_actions: int) -> tuple[list, list]:
    """(shown, under More) for a card's buttons, actions first."""
    if len(buttons) <= CARD_BUTTONS:
        return buttons, []
    keep = min(2, n_actions) or 1
    return buttons[:keep], buttons[keep:]


PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}


def sort_items(items: list, key: str, how: str) -> list:
    """The items in the order picked on screen: due soonest first (no date
    last), priority high to none; as listed when no key. Stable, so ties keep
    the list's own order."""
    if not key:
        return list(items)
    if how == "priority":
        return sorted(items, key=lambda i: PRIORITY_RANK.get(str(i.get(key) or ""), 3))
    return sorted(items, key=lambda i: (not i.get(key), str(i.get(key) or "")))


#: the filter chip for items whose key is empty ("Untagged")
NONE = "\x00none"
#: how a list key is shown (routes._item joins a list's names with it)
JOIN = " \u00b7 "


def filter_values(items: list, key: str) -> list[str]:
    """The distinct values of `key` across the items, a list's names one by one, sorted."""
    return sorted({v for i in items for v in str(i.get(key) or "").split(JOIN) if v}, key=str.casefold)


def filter_items(items: list, key: str, picked: str) -> list:
    if not picked:
        return list(items)
    if picked == NONE:
        return [i for i in items if not str(i.get(key) or "")]
    return [i for i in items if picked in str(i.get(key) or "").split(JOIN)]


def sections_of(items: list, key: str) -> list[tuple[str, list]]:
    """The items grouped by `key` ("Mine" first, then by name), each group in
    the items' own order; one group of all when no key."""
    if not key:
        return [("", list(items))]
    groups: dict[str, list] = {}
    for it in items:
        groups.setdefault(str(it.get(key) or ""), []).append(it)
    return sorted(groups.items(), key=lambda g: (g[0] != "Mine", g[0].casefold()))


def _drop(lay, held: list | None = None) -> list:
    """Empty a layout, nested ones too: its widgets leave the tree now and are
    returned, to be held until Qt deletes them later."""
    held = [] if held is None else held
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
            held.append(w)
        elif it.layout() is not None:
            _drop(it.layout(), held)
    return held


def _clear(lay, *, quiet: bool = False) -> None:
    """Empty a layout, nested ones too: its widgets hidden now and deleted by
    Qt later (`quiet`: their signals blocked first, for a redraw started by
    one of them)."""
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            if quiet:
                w.blockSignals(True)
            w.hide()
            w.deleteLater()
        elif it.layout() is not None:
            _clear(it.layout(), quiet=quiet)


@block("cards")
class Cards(BlockView):
    """An app source's items as cards: the title, each key the server says it
    shows (its kind and label come with the data), and the item's buttons.
    A running duration ticks once a second."""

    def build(self):
        items = self.data.get("items") or []
        keys = [k for k in (self.data.get("keys") or []) if isinstance(k, dict)]
        actions = self.spec.get("actions") or []
        self._live: list[tuple[QLabel, str, dict]] = []
        if self.data.get("info"):                     # an "i" that says how these come about, plain text
            self.lay.addWidget(info_button("pg_cards_info", "How this works",
                                           lambda: self._info(str(self.data["info"]))))
        clear = self.data.get("clear")
        if isinstance(clear, dict) and int(clear.get("count") or 0) > 0:
            n, act = int(clear["count"]), str(clear.get("action") or "")
            b = QPushButton(f"Clear all ({n})")
            b.setObjectName("pg_cards_clear")
            b.clicked.connect(lambda _=False, a=act, n=n: self._do(a, None, None, "", n))
            self.lay.addWidget(b)
        if not items:
            empty = plain("Nothing here yet.")
            empty.setStyleSheet(f"color: {self.ctx.muted};")
            self.lay.addWidget(empty)
            return
        sorts = [str(k) for k in self.spec.get("sorts") or []]
        fkey = str(self.spec.get("filter") or "")
        if self.spec.get("compact") and (sorts or fkey):
            self.lay.addLayout(self._sort_filter_menu(sorts, fkey, keys))
            if sorts:
                items = sort_items(items, self.order, SORTS.get(str(self.spec.get("source")), {}).get(self.order, ""))
            if fkey:
                items = filter_items(items, fkey, self.picked)
            sorts, fkey = [], ""
        if sorts:
            bar = QHBoxLayout()
            bar.addWidget(plain("Order:", wrap=False))
            for key in ("", *sorts):
                label = next((str(k.get("label") or key) for k in keys if k.get("key") == key), "As listed")
                b = QPushButton(label)
                b.setObjectName(f"pg_cards_sort_{key or 'listed'}")
                b.setCheckable(True)
                b.setChecked(key == self.order)
                b.clicked.connect(lambda _=False, k=key: self._order(k))
                bar.addWidget(b)
            bar.addStretch(1)
            self.lay.addLayout(bar)
            items = sort_items(items, self.order, SORTS.get(str(self.spec.get("source")), {}).get(self.order, ""))
        if fkey:
            bar = QHBoxLayout()
            values = filter_values(self.data.get("items") or [], fkey)
            for v, label in (("", "All"), *((x, x) for x in values), (NONE, "None")):
                b = QPushButton(label)
                b.setObjectName("pg_cards_filter")
                b.setCheckable(True)
                b.setChecked(v == self.picked)
                b.clicked.connect(lambda _=False, v=v: self._pick(v))
                bar.addWidget(b)
            bar.addStretch(1)
            self.lay.addLayout(bar)
            items = filter_items(items, fkey, self.picked)
        border = _styles.D_GRAY_BORDER if self.ctx.dark else _styles.GRAY_BORDER
        skey = str(self.spec.get("sections") or "") if self.data.get("grouped", True) else ""
        groups = sections_of(items, skey)
        compact = bool(self.spec.get("compact"))
        # a compact list (Tasks) is rows top to bottom; any other cards a grid of capped width
        grid = QVBoxLayout() if compact else CardGrid(spacing=12)
        if compact:
            grid.setSpacing(8)
        items = [it for _g, members in groups for it in members]
        firsts = {id(members[0]): g for g, members in groups if members}   # a heading over each group's first
        shape = self.data.get("shape") or {}
        for item in items:
            heading = firsts.get(id(item))
            if heading is not None and len(groups) > 1:
                head = plain(heading or "None", wrap=False)
                head.setObjectName("pg_cards_section")
                head.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {self.ctx.muted};")
                grid.addWidget(head) if compact else grid.add(head, full=True)
            buttons = self._buttons(item, actions)
            if compact:
                card = self._row_card(item, keys, buttons, border)
                grid.addWidget(card)
            else:
                card = self._card(item, keys, buttons, shape, border)
                grid.add(card)
        self.lay.addLayout(grid)
        if self._live:
            self._tick = QTimer(self)
            self._tick.setInterval(TICK_MS)
            self._tick.timeout.connect(self._update_live)
            self._tick.start()

    def _card(self, item: dict, keys: list, buttons: list, shape: dict, border: str) -> QFrame:
        """One card (critique #7): the title and ⋯, one big figure with its
        label under it, up to three facts written "label value" (an empty one
        left off), and the primary option; a running item is tinted and its
        figure ticks in the accent."""
        card = QFrame()
        card.setObjectName("pg_card")
        card.setProperty("item_id", str(item.get("id")))     # found again by TabPanel.reveal
        colour = str(item.get("color") or "")            # the item's own colour, checked by the server
        accent = f" border-left: 4px solid {colour};" if re.fullmatch(r"#[0-9a-fA-F]{6}", colour) else ""
        running = bool(item.get("running"))
        back = f" background: {_soft(_styles.BLUE, 0.12)}; border-color: {_soft(_styles.BLUE, 0.6)};" if running else ""
        # a label inside a card wears the card's colour, not the app's dark box (Gil, 2026-12-05)
        card.setStyleSheet(f"QFrame#pg_card {{ border: 1px solid {border}; border-radius: 10px;{back}{accent} }}"
                           " QFrame#pg_card QLabel { background: transparent; }")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 12, 12)
        v.setSpacing(4)
        by_key = {k.get("key"): k for k in keys}
        primary = [str(p) for p in shape.get("primary") or []]
        timer_row = any(k in PRIMARY_ACTIONS for _t, _o, _d, k in buttons)     # Gil, 2026-12-06, option B
        top = QHBoxLayout()
        top.setSpacing(6)
        title = plain(item.get("title") or "")
        title.setObjectName("pg_card_title")
        title.setStyleSheet("font-weight: 700; font-size: 14px;")
        top.addWidget(title, 1)
        if _rtl(str(item.get("title") or "")):
            title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        rest = [b for b in buttons if b[3] not in primary]
        extra = [by_key[k] for k in shape.get("more_facts") or [] if k in by_key]
        if not timer_row and (rest or extra):
            more = self._more_button("⋯", rest, facts=[(str(k.get("label") or ""), fmt_value(
                k.get("kind", "text"), item.get(k.get("key")), item)) for k in extra
                if not _empty(item.get(k.get("key")))])
            more.setMinimumSize(32, 28)
            more.setToolTip("More options")
            more.setStyleSheet(f"QToolButton {{ border: none; background: transparent; font-size: 18px; "
                               f"font-weight: 700; color: {self.ctx.muted}; padding: 0 6px; }}"
                               f" QToolButton:hover {{ color: {_styles.BLUE}; }}"
                               " QToolButton::menu-indicator { image: none; width: 0px; }")
            top.addWidget(more, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(top)
        fig = by_key.get(shape.get("figure"))
        if fig is not None:
            raw = item.get(fig.get("key"))
            val = plain(fmt_value(fig.get("kind", "text"), raw, item), wrap=False)
            val.setObjectName(f"pg_card_{fig.get('key')}")
            tone = _styles.BLUE if running else due_tone(raw) if fig.get("kind") == "due" else ""
            val.setStyleSheet(f"font-size: 26px; font-weight: 700;{f' color: {tone};' if tone else ''}")
            cap = plain(str(fig.get("label") or ""), wrap=False)
            cap.setObjectName("pg_card_figure_label")
            cap.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
            v.addSpacing(2)
            v.addWidget(val)
            v.addWidget(cap)
            if fig.get("kind") == "duration" and running:
                self._live.append((val, fig.get("key"), item))
        facts = shape.get("facts") if shape else [k.get("key") for k in keys]
        shown = [by_key[k] for k in facts or [] if k in by_key]
        if timer_row:                                 # no ⋯ to hold the rest: every fact is shown
            shown += extra
        flow = _Flow(spacing=4)
        for k in shown:
            raw = item.get(k.get("key"))
            if _empty(raw):                           # "Calendar" with nothing after it is left off
                continue
            flow.addWidget(self._fact(k, raw, item, running))
        if flow.count():
            box = QWidget()
            box.setObjectName("pg_card_facts")
            box.setStyleSheet("QWidget#pg_card_facts, QWidget#pg_card_facts QWidget { background: transparent; }")
            box.setLayout(flow)
            v.addSpacing(4)
            v.addWidget(box)
        v.addStretch(1)
        if timer_row:
            row = QHBoxLayout()
            self._primary_row(row, item, buttons)
            v.addSpacing(6)
            v.addLayout(row)
            return card
        mains = [b for b in buttons if b[3] in primary]
        if mains:
            row = QHBoxLayout()
            row.setSpacing(8)
            for text, obj, do, _key in mains:
                b = QPushButton(text)
                b.setObjectName(obj)
                b.clicked.connect(do)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                if obj in BIG_BUTTONS:              # a counter's + and -: big enough to hit without looking
                    b.setMinimumSize(64, 40)
                    b.setStyleSheet("font-size: 18px; font-weight: 700;")
                elif _key.startswith("detail:"):     # a list to open: quiet, it changes nothing
                    b.setMinimumHeight(32)
                else:
                    b.setMinimumHeight(32)
                    # outlined in the accent: the tab's own main action is its one filled
                    # accent button (DEVQA Q102), and a list of cards has many of these
                    b.setStyleSheet(f"QPushButton {{ background: transparent; color: {_styles.BLUE}; "
                                    f"border: 1.5px solid {_styles.BLUE}; border-radius: 7px; font-weight: 700; "
                                    f"padding: 0 16px; }} QPushButton:hover {{ background: {_soft(_styles.BLUE, 0.14)}; }}")
                row.addWidget(b)
            row.addStretch(1)
            v.addSpacing(6)
            v.addLayout(row)
        return card

    def _fact(self, k: dict, raw, item: dict, running: bool) -> QWidget:
        """One fact, its value right after its label ("Total 0:00:13")."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 10, 0)
        h.setSpacing(4)
        lab = plain(str(k.get("label") or ""), wrap=False)
        lab.setStyleSheet(f"color: {self.ctx.muted};")
        val = plain(fmt_value(k.get("kind", "text"), raw, item), wrap=False)
        val.setObjectName(f"pg_card_{k.get('key')}")
        tone = due_tone(raw) if k.get("kind") == "due" else ""
        val.setStyleSheet(f"font-weight: 600;{f' color: {tone};' if tone else ''}")
        h.addWidget(lab)
        h.addWidget(val)
        if k.get("kind") == "duration" and running:
            self._live.append((val, k.get("key"), item))
        return w

    def _primary_row(self, row, item: dict, buttons: list) -> None:
        """A timer's row (Gil, 2026-12-06, option B): Start / Stop as the one
        big button, red while running, and the rest as same-size icons at the
        right, on one centre line, each saying what it does on hover."""
        for text, obj, do, key in buttons:
            if key in PRIMARY_ACTIONS:
                b = QPushButton(text)
                b.setObjectName(obj)
                b.clicked.connect(do)
                b.setFixedHeight(34)
                b.setMinimumWidth(84)
                running = bool(item.get(STATE_KEY.get(key, "")))
                fill = "#e5484d" if running else _styles.BLUE
                ink = "#ffffff" if running else _styles.ON_ACCENT
                b.setStyleSheet(f"QPushButton {{ background: {fill}; color: {ink}; border: none; "
                                f"border-radius: 7px; font-weight: 700; font-size: 14px; padding: 0 16px; }}")
                row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        # edit, then the details, then delete at the far end, away from Stop
        rest = sorted((b for b in buttons if b[3] not in PRIMARY_ACTIONS),
                      key=lambda b: 2 if b[3].endswith(".delete") else 0 if b[3] == "edit" else 1)
        for text, obj, do, key in rest:
            t = QToolButton()
            t.setObjectName(obj)
            name = ICON_FOR.get(key) or ICON_FOR.get(key.split(":")[0]) or \
                ("trash" if key.endswith(".delete") else "")
            if name:
                t.setIcon(icons.icon(name, self.ctx.muted, 18))
                t.setIconSize(QSize(18, 18))
            else:
                t.setText(text)
            t.setToolTip(text)
            t.setAccessibleName(text)
            t.setFixedSize(34, 34)
            t.setCursor(Qt.CursorShape.PointingHandCursor)
            t.setStyleSheet("QToolButton { border: 1px solid rgba(128,128,128,0.35); border-radius: 7px; "
                            "background: transparent; padding: 0; }"
                            "QToolButton:hover { background: rgba(128,128,128,0.18); }")
            t.clicked.connect(do)
            row.addWidget(t, 0, Qt.AlignmentFlag.AlignVCenter)

    def _buttons(self, item: dict, actions: list) -> list:
        """The item's options in order: (text, object name, what it does, help key)."""
        out = []
        for a in actions:
            state = STATE_KEY.get(a)
            text = STATE_TEXT[a][bool(item.get(state))] if state else action_text(a)
            values = {state: bool(item.get(state))} if state else None
            rid, name, n = item.get("id"), str(item.get("title") or ""), item.get(COUNT_KEY.get(a, ""))
            out.append((text, f"pg_card_{a}",
                        lambda _=False, a=a, r=rid, vals=values, t=name, n=n: self._do(a, vals, r, t, n), a))
        if self.data.get("edit"):
            out.append(("Edit", "pg_card_edit", lambda _=False, it=item: self._edit(it), "edit"))
        for d in self.data.get("details") or []:
            name = str(d.get("name") or "")
            out.append((str(d.get("label") or ""), f"pg_card_detail_{name}",
                        lambda _=False, it=item, n=name: self._detail(it, n), "detail:" + name))
        return out

    def _more_button(self, text: str, options: list, facts: list | None = None):
        """A More: the card's facts past its three first (`facts`, read only),
        then its options sorted into groups (Money, History, Manage ...), each
        saying what it does when the pointer rests on it; a delete last, on
        its own, never beside Done (critique #7)."""
        tb = QToolButton()
        # a worded More gets its arrow as text (Qt's own sat in the corner); a
        # task row's "⋯" is its own sign and takes none
        tb.setText(text if text == "⋯" else text + "  ▾")
        tb.setObjectName("pg_card_more")
        tb.setMinimumSize(64, 34)
        tb.setStyleSheet("QToolButton { font-weight: 600; padding: 4px 12px; }"
                         " QToolButton::menu-indicator { image: none; width: 0px; }")
        tb.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(tb)
        menu.setToolTipsVisible(True)
        help_ = self.data.get("help") or {}
        order = list(self.data.get("groups") or []) + ["More"]
        if facts:
            menu.addSection("Details")
            for label, value in facts:
                menu.addAction(f"{label}: {value}").setEnabled(False)
        grouped: dict[str, list] = {}
        gone = [o for o in options if o[3].endswith(".delete")]
        for opt in options:
            if opt in gone:
                continue
            g = str((help_.get(opt[3]) or {}).get("group") or "More")
            grouped.setdefault(g, []).append(opt)
        for g in sorted(grouped, key=lambda x: order.index(x) if x in order else len(order)):
            menu.addSection(g)
            for text, obj, do, key in grouped[g]:
                act = menu.addAction(text)
                act.setObjectName(obj)
                act.setToolTip(str((help_.get(key) or {}).get("help") or ""))
                act.triggered.connect(do)
        if gone:
            menu.addSeparator()
            for text, obj, do, key in gone:
                act = menu.addAction(text)
                act.setObjectName(obj)
                act.setToolTip(str((help_.get(key) or {}).get("help") or ""))
                act.triggered.connect(do)
        tb.setMenu(menu)
        return tb

    def _row_card(self, item: dict, keys: list, buttons: list, border: str) -> QFrame:
        """One line of a compact list (Tasks, layout A): a tick, the title, a
        chip per value it has, and ⋯ for the rest. Neutral, its colour only
        for overdue and today; laid out right to left, whole, when the title
        is (a Hebrew title sat at the right with its chips at the left); a
        click anywhere else on it opens the item (critique #16)."""
        title_text = str(item.get("title") or "")
        rtl = _rtl(title_text)
        due = next((item.get(k.get("key")) for k in keys if k.get("kind") == "due"), None)
        tone = due_tone(due) if not item.get("completed") else ""
        tone = tone if tone in (DUE_OVERDUE, DUE_TODAY) else ""
        side = "right" if rtl else "left"
        mark = f" border-{side}: 3px solid {tone};" if tone else ""
        opens = self._opener(item, buttons)
        card = _RowFrame(opens)
        card.setObjectName("pg_card")
        card.setProperty("item_id", str(item.get("id")))     # found again by TabPanel.reveal
        hover = "rgba(128,128,128,0.10)"
        card.setStyleSheet(f"QFrame#pg_card {{ border: 1px solid {border}; border-radius: 8px;{mark} }}"
                           f" QFrame#pg_card:hover {{ background: {hover}; }}"
                           " QFrame#pg_card QLabel { background: transparent; }")
        if rtl:
            card.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 8, 6, 8)
        line = QHBoxLayout()
        line.setSpacing(10)
        tick = next((b for b in buttons if b[3] in TICK_ACTIONS), None)
        if tick is not None:
            t = QToolButton()
            t.setObjectName(tick[1])
            done = bool(item.get("completed"))
            round_tick(t, done, 26)
            t.setToolTip("Mark open" if done else "Tick done")
            t.clicked.connect(tick[2])
            line.addWidget(t)
        text = QVBoxLayout()
        text.setSpacing(3)
        title = plain(title_text)
        title.setObjectName("pg_card_title")
        title.setStyleSheet("font-size: 14px; font-weight: 500;")
        text.addWidget(title)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        for k in keys:
            raw = item.get(k.get("key"))
            # an unset priority reads "none": a chip that says nothing is left off
            if raw in (None, "", [], 0, "0", "none") or (k.get("key") == "quantity" and str(raw) in ("1", "")):
                continue
            chip = plain(fmt_value(k.get("kind", "text"), raw, item), wrap=False)
            chip.setObjectName(f"pg_card_{k.get('key')}")
            ctone = due_tone(raw) if k.get("kind") == "due" else PRIORITY_TONES.get(str(raw)) \
                if k.get("key") == "priority" else ""
            back = _soft(ctone, 0.16) if ctone else "rgba(128,128,128,0.15)"
            chip.setStyleSheet(f"background: {back}; border-radius: 8px; padding: 1px 8px; "
                               f"font-size: 11px; color: {ctone or self.ctx.muted};")
            chips.addWidget(chip)
        chips.addStretch(1)
        if chips.count() > 1:
            text.addLayout(chips)
        line.addLayout(text, 1)
        rest = [b for b in buttons if b is not tick]
        if rest:
            more = self._more_button("⋯", rest)
            more.setMinimumSize(36, 30)
            more.setToolTip("More: steps, files, move, put on the calendar, delete")
            more.setStyleSheet(f"QToolButton {{ border: none; background: transparent; font-size: 18px; "
                               f"font-weight: 700; color: {self.ctx.muted}; padding: 0 6px; }}"
                               f" QToolButton:hover {{ color: {_styles.BLUE}; }}"
                               " QToolButton::menu-indicator { image: none; width: 0px; }")
            line.addWidget(more)
        v.addLayout(line)
        return card

    def _opener(self, item: dict, buttons: list):
        """What a click on a row opens: its settings when it has them, else its first list."""
        if self.data.get("edit"):
            return lambda it=item: self._edit(it)
        first = next((b for b in buttons if b[3].startswith("detail:")), None)
        return first[2] if first else None

    #: the key the cards are ordered by on screen ("" = as listed), kept across redraws
    order = ""

    #: the filter value picked on screen ("" = all, NONE = items with none)
    picked = ""

    def _sort_filter_menu(self, sorts: list, fkey: str, keys: list):
        """A compact list's order and filter, in one small menu instead of two rows of chips."""
        bar = QHBoxLayout()
        bar.addStretch(1)
        tb = QToolButton()
        tb.setObjectName("pg_cards_sort_filter")
        bits = []
        if self.order:
            bits.append(next((str(k.get("label")) for k in keys if k.get("key") == self.order), self.order))
        if self.picked:
            bits.append("None" if self.picked == NONE else self.picked)
        # "&&": a single & is Qt's shortcut mark, which drew "Sort _filter" (Gil, 2026-12-05)
        tb.setText("Sort && filter" + (f" ({', '.join(bits)})".replace("&", "&&") if bits else ""))
        tb.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        tb.setStyleSheet(f"QToolButton {{ border: none; background: transparent; color: {_styles.BLUE}; "
                         "font-weight: 600; padding: 2px 4px; }"
                         " QToolButton::menu-indicator { image: none; width: 0px; }")
        menu = QMenu(tb)
        if sorts:
            menu.addSection("Order")
            for key in ("", *sorts):
                label = next((str(k.get("label") or key) for k in keys if k.get("key") == key), "As listed")
                act = menu.addAction(label)
                act.setObjectName(f"pg_cards_sort_{key or 'listed'}")
                act.setCheckable(True)
                act.setChecked(key == self.order)
                act.triggered.connect(lambda _=False, k=key: self._order(k))
        if fkey:
            menu.addSection("Show")
            values = filter_values(self.data.get("items") or [], fkey)
            for val, label in (("", "All"), *((x, x) for x in values), (NONE, "None")):
                act = menu.addAction(label)
                act.setObjectName("pg_cards_filter")
                act.setCheckable(True)
                act.setChecked(val == self.picked)
                act.triggered.connect(lambda _=False, x=val: self._pick(x))
        tb.setMenu(menu)
        bar.addWidget(tb)
        return bar

    def _pick(self, value: str):
        self.picked = value
        self._order(self.order)

    def _order(self, key: str):
        """Redraw the cards in the order picked (the click comes from a button
        being replaced: the old widgets are held until the next redraw)."""
        self.order = key
        if getattr(self, "_tick", None) is not None:
            self._tick.stop()
        self._retired = _drop(self.lay)
        self.build()

    def _do(self, action, values, rid, title="", count=None):
        """An item action; one that takes something off the calendar, settles
        money or deletes asks first (No by default)."""
        if action in CONFIRM_ACTIONS and not confirm(
                self, confirm_text(action, str(title), str(self.data.get("delete_note") or ""), count)):
            return
        self.ctx.act(action, values, rid)

    def _edit(self, item: dict):
        """The item's settings in a dialog; Save sends only those (the server
        and the client check each against its declared type)."""
        ed = self.data.get("edit") or {}
        fields = {f["key"]: f for f in ed.get("fields") or [] if isinstance(f, dict) and f.get("key")}
        dlg = EditDialog(self.ctx, item.get("settings") or {}, self, fields=fields)
        self.edit_dialog = dlg                           # held: a test fills and accepts it
        if dlg.exec():
            values = {k: v for k, v in dlg.values().items() if v is not None}
            self.ctx.act(ed.get("save") or "", values, item.get("id"))

    def _detail(self, item: dict, name: str):
        """One item's detail list, read on demand; its rows act when the
        server says they may (spec.DETAIL_ROWS): Add, Edit, Split, Delete."""
        if self.ctx.ask is None:
            return
        bid = self.spec.get("id") or ""
        got = self.ctx.ask("block.query", {"item": item.get("id"), "detail": name}, bid)
        if got is None:
            return
        dlg = DetailDialog(self.ctx, item, name, bid, got, self)
        self.detail_dialog = dlg                         # held: a test reads it
        dlg.open()

    def _info(self, text: str) -> None:
        box = QMessageBox(self)
        box.setObjectName("pg_cards_info_box")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        self.info_box = box                              # held: a test reads it
        box.open()

    def move_count(self, item_id: str, by: int = 0, answer: dict | None = None) -> None:
        """A counter's tap on its card, in place: the counts by `by` and the
        money by its price (`PlayCounter.tapped` on the phone), or the money
        the press's own `answer` says, when it speaks of the count shown (an
        answer to an earlier tap of a quick run does not)."""
        for item in self.data.get("items") or []:
            if str(item.get("id")) != item_id:
                continue
            if answer is None:
                for k in ("count", "today_count", "total_count"):
                    item[k] = (item.get(k) or 0) + by
                price = float((item.get("settings") or {}).get("price_per_unit") or 0)
                item["payout"] = round(float(item.get("payout") or 0) + by * price, 2)
            elif answer.get("count") == item.get("count") and answer.get("payout") is not None:
                item["payout"] = answer["payout"]
            for card in self.findChildren(QFrame, "pg_card"):
                if card.property("item_id") != item_id:
                    continue
                for k in self.data.get("keys") or []:
                    lab = card.findChild(QLabel, f"pg_card_{k.get('key')}")
                    if lab is not None and k.get("kind") != "due":
                        lab.setText(fmt_value(k.get("kind", "text"), item.get(k.get("key")), item))

    def _update_live(self):
        for lab, key, item in self._live:
            lab.setText(fmt_value("duration", item.get(key), item))


class DetailDialog(QDialog):
    """One item's detail rows as a grid, plain text. When the answer carries
    them, an Add button and per row Edit / Split / Delete (Delete asks first);
    after each the rows are read again, and the tab once the dialog closes."""

    def __init__(self, ctx: Ctx, item: dict, name: str, block_id: str, got: dict, parent) -> None:
        super().__init__(parent)
        self.ctx, self.item, self.name, self.block_id = ctx, item, name, block_id
        self.changed = False
        self.confirm_box = None
        self.edit_dialog: EditDialog | None = None
        self.setWindowTitle(f"{item.get('title') or ''}: {got.get('label') or ''}")
        self.outer = QVBoxLayout(self)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.outer.addWidget(self.grid_host)
        self.finished.connect(self._done)
        self._fill(got)

    def _fill(self, got: dict) -> None:
        self.got = got
        self.grid_host.hide()
        self.grid_host.setParent(None)
        self.grid_host.deleteLater()
        self.grid_host = QWidget()
        grid = self.grid = QGridLayout(self.grid_host)
        self.outer.insertWidget(0, self.grid_host)
        if got.get("checklist"):
            self._fill_checklist(got)
            self.grid_host.show()
            return
        row0 = 0
        if isinstance(got.get("add"), dict):
            add = QPushButton("Add")
            add.setObjectName("pg_detail_add")
            add.clicked.connect(lambda _=False: self._add())
            grid.addWidget(add, 0, 0)
            row0 = 1
        keys = [k for k in got.get("keys") or [] if isinstance(k, dict)]
        for c, k in enumerate(keys):
            head = plain(str(k.get("label") or ""), wrap=False)
            head.setStyleSheet(f"color: {self.ctx.muted}; font-weight: 600;")
            grid.addWidget(head, row0, c)
        rows = [r for r in got.get("rows") or [] if isinstance(r, dict)]
        cur = {"currency": got.get("currency") or ""}
        acts = [a for a in got.get("row_actions") or [] if isinstance(a, str)]
        for i, r in enumerate(rows, start=row0 + 1):
            for c, k in enumerate(keys):
                v = r.get(k.get("key"))
                cell = plain("" if v is None else fmt_value(k.get("kind", "text"), v, cur), wrap=False)
                cell.setObjectName(f"pg_detail_{k.get('key')}")
                if k.get("kind") == "due" and due_tone(v) and not r.get("done"):
                    cell.setStyleSheet(f"color: {due_tone(v)};")
                grid.addWidget(cell, i, c)
            if r.get("id") is None:
                continue
            col = len(keys)
            if isinstance(got.get("edit"), dict):
                b = QPushButton("Edit")
                b.setObjectName("pg_detail_edit")
                b.clicked.connect(lambda _=False, rr=r: self._edit(rr))
                grid.addWidget(b, i, col)
                col += 1
            for a in acts:
                b = QPushButton(action_text(a))
                b.setObjectName(f"pg_detail_{a}")
                b.clicked.connect(lambda _=False, a=a, rr=r: self._row_action(a, rr))
                grid.addWidget(b, i, col)
                col += 1
        if not rows:
            grid.addWidget(plain("Nothing here yet."), row0 + 1, 0)
        if got.get("copies") in COPIES_TEXT:             # how this device holds a task's files
            note = plain(COPIES_TEXT[got["copies"]])
            note.setObjectName("pg_detail_copies")
            note.setStyleSheet(f"color: {self.ctx.muted};")
            grid.addWidget(note, len(rows) + row0 + 2, 0, 1, max(1, len(keys)))
        self.grid_host.show()                            # filled first: a dialog already open shows it all now

    def _fill_checklist(self, got: dict) -> None:
        """A task's steps as a checklist (Gil, 2026-12-05: the grid of Add / Edit /
        Done / Delete "looks awkward"): how many are done with an "i", a tick, the
        step and a small pencil and x per row, and a line to type the next one."""
        grid = self.grid
        grid.setVerticalSpacing(4)
        rows = [r for r in got.get("rows") or [] if isinstance(r, dict)]
        acts = [a for a in got.get("row_actions") or [] if isinstance(a, str)]
        toggle = next((a for a in acts if a.endswith(".toggle")), "")
        delete = next((a for a in acts if a.endswith(".delete")), "")
        head = QHBoxLayout()
        done = int(got.get("done_count") or 0)
        count = plain(f"{done} of {len(rows)} done" if rows else "No steps yet", wrap=False)
        count.setObjectName("pg_steps_count")
        count.setStyleSheet(f"color: {self.ctx.muted}; font-weight: 600;")
        head.addWidget(count)
        head.addStretch(1)
        if got.get("info"):
            head.addWidget(info_button(
                "pg_steps_info", str(got["info"]), lambda t=str(got["info"]): self._say(t),
                f"QToolButton {{ border: 1px solid {self.ctx.muted}; border-radius: 9px; "
                f"min-width: 16px; min-height: 16px; font-weight: 700; color: {self.ctx.muted}; }}"))
        grid.addLayout(head, 0, 0, 1, 4)
        flat = ("QToolButton { border: none; background: transparent; font-size: 16px; padding: 0 4px; }")
        for n, r in enumerate(rows, start=1):
            ticked = bool(r.get("done"))
            if toggle and r.get("id") is not None:
                t = QToolButton()
                t.setObjectName("pg_step_tick")
                round_tick(t, ticked, 22)
                t.setToolTip("Mark not done" if ticked else "Tick done")
                t.clicked.connect(lambda _=False, rr=r: self._row_action(toggle, rr))
                grid.addWidget(t, n, 0)
            name = plain(str(r.get("title") or ""))
            name.setObjectName("pg_step_title")
            f = name.font()
            f.setStrikeOut(ticked)
            name.setFont(f)
            if ticked:
                name.setStyleSheet(f"color: {self.ctx.muted};")
            grid.addWidget(name, n, 1)
            if r.get("id") is None:
                continue
            if isinstance(got.get("edit"), dict):
                e = QToolButton()
                e.setObjectName("pg_step_edit")
                e.setText("✎")
                e.setToolTip("Rename")
                e.setStyleSheet(flat + f" QToolButton {{ color: {self.ctx.muted}; }}")
                e.clicked.connect(lambda _=False, rr=r: self._edit(rr))
                grid.addWidget(e, n, 2)
            if delete:
                x = QToolButton()
                x.setObjectName("pg_step_delete")
                x.setText("×")
                x.setToolTip("Remove this step")
                x.setStyleSheet(flat + f" QToolButton {{ color: {self.ctx.muted}; font-size: 18px; }}")
                x.clicked.connect(lambda _=False, rr=r: self._row_action(delete, rr))
                grid.addWidget(x, n, 3)
        grid.setColumnStretch(1, 1)
        add = got.get("add") if isinstance(got.get("add"), dict) else None
        if add:
            line = QLineEdit()
            line.setObjectName("pg_step_new")
            line.setPlaceholderText("Add a step, then Enter")
            key = next(iter(self._fields(add)), "title")
            line.returnPressed.connect(lambda: self._add_step(line, add, key))
            grid.addWidget(line, len(rows) + 1, 0, 1, 4)
            line.setFocus(Qt.FocusReason.OtherFocusReason)
        grid.setRowStretch(len(rows) + 2, 1)            # the rows stay together at the top
        self.setMinimumWidth(420)

    def _add_step(self, line, add: dict, key: str) -> None:
        text = line.text().strip()
        if text and self.ctx.ask(str(add.get("action") or ""), {key: text}, self.item.get("id")) is not None:
            self._again()

    def _say(self, text: str) -> None:
        box = QMessageBox(self)
        box.setObjectName("pg_steps_info_box")
        box.setWindowTitle("Steps")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        self.info_box = box                              # held: a test reads it
        box.open()

    def _again(self) -> None:
        self.changed = True
        got = self.ctx.ask("block.query", {"item": self.item.get("id"), "detail": self.name}, self.block_id)
        if got is not None:
            self._fill(got)

    def _fields(self, spec: dict) -> dict:
        return {f["key"]: f for f in spec.get("fields") or spec.get("inputs") or [] if isinstance(f, dict) and f.get("key")}

    def _ask_values(self, fields: dict, values: dict) -> dict | None:
        dlg = EditDialog(self.ctx, values, self, fields=fields)
        self.edit_dialog = dlg                           # held: a test fills and accepts it
        try:
            if not dlg.exec():
                return None
            return {k: v for k, v in dlg.values().items() if v is not None}
        finally:
            self.edit_dialog = None

    def _add(self) -> None:
        add = self.got.get("add") or {}
        if any(f.get("type") == "file" for f in self._fields(add).values()):
            path = pick_file(self)                       # a file on this machine, sent by the client
            if path and self.ctx.ask(str(add.get("action") or ""), {"file": path}, self.item.get("id")) is not None:
                self._again()
            return
        values = self._ask_values(self._fields(add), {})
        if values is not None and self.ctx.ask(str(add.get("action") or ""), values, self.item.get("id")) is not None:
            self._again()

    def _edit(self, row: dict) -> None:
        ed = self.got.get("edit") or {}
        values = self._ask_values(self._fields(ed), row.get("settings") or {})
        if values is not None and self.ctx.ask(str(ed.get("save") or ""), values, row.get("id")) is not None:
            self._again()

    def _row_action(self, action: str, row: dict) -> None:
        keys = [k for k in self.got.get("keys") or [] if isinstance(k, dict)]
        what = str(row.get(keys[0].get("key")) or "") if keys else ""
        if action in CONFIRM_ACTIONS and not confirm(self, confirm_text(action, what)):
            return
        if action == "attachment.open":                  # this device's copy, fetched when it has none
            got = self.ctx.ask(action, {"file": row.get("file") or {}, "copies": self.got.get("copies")},
                               row.get("id"))
            if got and got.get("open_path"):
                open_file(str(got["open_path"]))
            return
        if self.ctx.ask(action, {}, row.get("id")) is not None:
            self._again()

    def _done(self, _result=0) -> None:
        if self.changed and self.ctx.ask is not None:    # the card's totals moved: read the tab again
            self.ctx.ask("block.query", {"item": self.item.get("id"), "detail": self.name}, self.block_id,
                         reload=True)


def pick_file(parent) -> str:
    """A file this person picks on this Mac ("" when they cancel)."""
    return QFileDialog.getOpenFileName(parent, "Add a file")[0]


def open_file(path: str) -> None:
    """Open a local copy in the app this Mac opens that kind of file with."""
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


@block("apply")
class Apply(BlockView):
    """Pick an item, a start date (a date picker) and how many times; Preview
    draws what it would make, with what each overlaps; Apply makes it."""

    def build(self):
        self._preview_action, self._apply_action = APPLY_SOURCES.get(self.spec.get("source"), ("", ""))
        if self.spec.get("label"):
            self.lay.addWidget(plain(self.spec["label"]))
        form = QFormLayout()
        self.pick = QComboBox()
        self.pick.setObjectName("pg_apply_pick")
        for it in self.data.get("items") or []:
            self.pick.addItem(str(it.get("title") or ""), it.get("id"))
        form.addRow(plain("Which", wrap=False), self.pick)
        self.date = QDateEdit(QDate.currentDate())
        self.date.setObjectName("pg_apply_date")
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        form.addRow(plain("From", wrap=False), self.date)
        self.repeat = QSpinBox()
        self.repeat.setObjectName("pg_apply_repeat")
        self.repeat.setRange(1, 52)
        if self.spec.get("repeat", True):
            form.addRow(plain("Times", wrap=False), self.repeat)
        else:
            self.repeat.hide()
        self.lay.addLayout(form)
        row = QHBoxLayout()
        for text, name, slot in (("Preview", "pg_apply_preview", self.preview),
                                 ("Apply", "pg_apply_go", self.apply)):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setEnabled(self.pick.count() > 0)
            b.clicked.connect(lambda _=False, s=slot: s())
            row.addWidget(b)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.result = QVBoxLayout()
        self.lay.addLayout(self.result)

    def _values(self) -> dict:
        out = {"start": self.date.date().toString("yyyy-MM-dd")}
        if self.spec.get("repeat", True):
            out["repeat"] = self.repeat.value()
        return out

    def _show(self, lines: list[str]):
        while self.result.count():
            w = self.result.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        for line in lines:
            lab = plain(line)
            lab.setObjectName("pg_apply_line")
            self.result.addWidget(lab)

    def preview(self):
        if self.ctx.ask is None or self.pick.currentData() is None:
            return
        got = self.ctx.ask(self._preview_action, self._values(), self.pick.currentData())
        if got is None:
            return
        lines = []
        for it in got.get("items") or []:
            when = " ".join(p for p in (it.get("date", ""), "-".join(x for x in (it.get("start"), it.get("end")) if x)) if p)
            clash = it.get("clashes") or []
            lines.append(f"{when}  {it.get('title', '')}" + (f"  (overlaps: {', '.join(clash)})" if clash else ""))
        if got.get("skipped"):
            lines.append(f"{len(got['skipped']) if isinstance(got['skipped'], list) else got['skipped']} skipped")
        self._show(lines or ["Nothing to make."])

    def apply(self):
        if self.ctx.ask is None or self.pick.currentData() is None:
            return
        got = self.ctx.ask(self._apply_action, self._values(), self.pick.currentData(), reload=True)
        if got is not None:
            self._show([f"Made {got.get('events', 0)} events."])


@block("list_editor")
class ListEditor(BlockView):
    """An ordered list editor: pick an item; each of its lists as a table
    (entries moved up and down, added, changed, removed), its item-level
    values above them; Save sends the item whole, Save as under a new name,
    and "Unsaved changes" says so until then. A cell is drawn by its kind:
    text and number typed, bool ticked, choice / option picked from a menu,
    options ticked in one (the item's `options` say what there is)."""

    def build(self):
        d = self.data
        self._save_action = str(d.get("save") or EDITABLE.get(self.spec.get("source"), {}).get("save", ""))
        self._save_as = str(d.get("save_as") or "")
        self._items = [i for i in (d.get("items") or []) if isinstance(i, dict)]
        lists = [x for x in d.get("lists") or [] if isinstance(x, dict)] or [
            {"list": str(d.get("list") or "items"), "label": "", "keys": d.get("keys") or []}]
        self._fields = [f for f in d.get("fields") or [] if isinstance(f, dict)]
        self._copy = copy.deepcopy
        self._dirty = False
        top = QHBoxLayout()
        self.pick = QComboBox()
        self.pick.setObjectName("pg_le_pick")
        for it in self._items:
            self.pick.addItem(str(it.get("title") or ""), it.get("id"))
        self.pick.currentIndexChanged.connect(lambda _i: self._load())
        top.addWidget(self.pick, 1)
        self.mark = plain("", wrap=False)
        self.mark.setObjectName("pg_le_dirty")
        self.mark.setStyleSheet(f"color: {_styles.BLUE}; font-weight: 600;")
        top.addWidget(self.mark)
        self.lay.addLayout(top)
        self.field_boxes: dict[str, QWidget] = {}
        self.form = QFormLayout()
        self.form.setContentsMargins(0, 0, 0, 0)
        for f in self._fields:
            w = self._cell_widget(f, None, field=True)
            self.field_boxes[str(f.get("key"))] = w
            self.form.addRow(str(f.get("label") or f.get("key")), w)
        fields = QWidget()                       # as wide as an add form, not the page
        fields.setObjectName("pg_le_fields")
        fields.setMaximumWidth(FORM_MAX_W)
        fields.setLayout(self.form)
        self.lay.addWidget(fields)
        self.tables: list[tuple[str, list, QTableWidget]] = []
        many = len(lists) > 1
        for lst in lists:
            keys = [k for k in lst.get("keys") or [] if isinstance(k, dict)]
            row = QHBoxLayout()
            row.setSpacing(4)
            if lst.get("label") and many:
                cap = plain(str(lst["label"]), wrap=False)
                cap.setObjectName("pg_le_caption")
                cap.setStyleSheet("font-weight: 600; margin-top: 6px;")
                row.addWidget(cap)
            table = QTableWidget(0, len(keys))
            table.setObjectName("pg_le_table")
            table.setHorizontalHeaderLabels([str(k.get("label") or k.get("key")) for k in keys])
            head = table.horizontalHeader()
            head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            if keys:                             # the spare width to the first column (a name), not a tick
                head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            head.setStretchLastSection(False)
            table.verticalHeader().hide()
            table.verticalHeader().setDefaultSectionSize(32)
            # a ticked cell's box drawn in both states (an unticked one showed nothing at all)
            muted = _styles.D_GRAY_TEXT if self.ctx.dark else _styles.GRAY_TEXT
            table.setStyleSheet(
                f"QTableWidget::indicator {{ width: 16px; height: 16px; border: 1.5px solid {muted}; border-radius: 4px; }}"
                f" QTableWidget::indicator:checked {{ background: {_styles.BLUE}; border-color: {_styles.BLUE};"
                f" image: url({_styles.glyph_file('tick', _styles.ON_ACCENT)}); }}")
            table.itemChanged.connect(lambda _it: self._changed())
            # several lists: each one's buttons small, on its caption's line, above it
            row.addStretch(1)
            for text, tip, name, slot in (("↑" if many else "Up", "Move up", "pg_le_up",
                                           lambda _t=table: self._move(_t, -1)),
                                          ("↓" if many else "Down", "Move down", "pg_le_down",
                                           lambda _t=table: self._move(_t, 1)),
                                          ("+ Add" if many else "Add", "Add a row", "pg_le_add",
                                           lambda _t=table: self._add(_t)),
                                          ("✕" if many else "Remove", "Remove the picked row", "pg_le_remove",
                                           lambda _t=table: self._remove(_t))):
                b = QPushButton(text)
                b.setObjectName(name)
                b.setToolTip(tip)
                b.setEnabled(bool(self._items))
                b.clicked.connect(lambda _=False, s=slot: s())
                row.addWidget(b)
            if many:
                self.lay.addLayout(row)
                self.lay.addWidget(table)
            else:
                self.lay.addWidget(table)
                self.lay.addLayout(row)
            self.tables.append((str(lst.get("list") or "items"), keys, table))
        foot = QHBoxLayout()
        for text, name, slot, show in (("Save", "pg_le_save", self.save, True),
                                       ("Save as…", "pg_le_save_as", self.save_as_asked, bool(self._save_as))):
            if not show:
                continue
            b = QPushButton(text)
            b.setObjectName(name)
            b.setEnabled(bool(self._items))
            b.clicked.connect(lambda _=False, s=slot: s())
            foot.addWidget(b)
            if name == "pg_le_save":
                self.save_btn = b
        foot.addStretch(1)
        self.lay.addLayout(foot)
        # the first table keeps its old name for a one-list editor (the plans tab)
        self.table = self.tables[0][2] if self.tables else None
        self._keys = self.tables[0][1] if self.tables else []
        self._load()

    # ------------------------------------------------------------ cells
    def _options(self, k: dict) -> list[str]:
        it = self._current() or {}
        return [str(o) for o in (it.get("options") or {}).get(str(k.get("key")), [])]

    def _cell_widget(self, k: dict, value, *, field: bool = False):
        """A picker for a choice / option / options key; a line for an
        item-level typed value; None for a typed cell (the table's own)."""
        kind = str(k.get("kind") or "text")
        if kind.startswith("choice:") or kind in ("option", "option_new"):
            box = QComboBox()
            box.setObjectName("pg_le_choice")
            if kind == "option_new":                     # pick one, or type a new name
                box.setEditable(True)
                box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                box.lineEdit().textEdited.connect(lambda _t: self._changed())
            if kind in ("option", "option_new"):
                box.addItem("", "")
                for o in self._options(k):
                    box.addItem(o, o)
            else:
                labels = k.get("labels") or {}
                for c in kind[7:].split("|"):
                    box.addItem(str(labels.get(c, c)), c)
            if value not in (None, "") and box.findData(str(value)) < 0:
                box.addItem(str(value), str(value))          # a column this table lacks: kept, not lost
            box.setCurrentIndex(max(0, box.findData(str(value if value is not None else ""))))
            box.currentIndexChanged.connect(lambda _i: self._changed())
            return box
        if kind == "options":
            btn = QToolButton()
            btn.setObjectName("pg_le_options")
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(btn)
            chosen = [str(x) for x in (value if isinstance(value, list) else [])]
            for o in list(dict.fromkeys([*self._options(k), *chosen])):
                act = menu.addAction(o)
                act.setCheckable(True)
                act.setChecked(o in chosen)
                act.toggled.connect(lambda _on, b=btn: (self._options_text(b), self._changed()))
            btn.setMenu(menu)
            self._options_text(btn)
            return btn
        if field:
            line = QLineEdit("" if value is None else str(value))
            line.textEdited.connect(lambda _t: self._changed())
            return line
        return None

    @staticmethod
    def _options_text(btn) -> None:
        picked = [a.text() for a in btn.menu().actions() if a.isChecked()]
        btn.setText(", ".join(picked) or "(none)")

    @staticmethod
    def _widget_value(w):
        if isinstance(w, QComboBox):
            if w.isEditable():
                return " ".join(w.currentText().split())
            return w.currentData() or ""
        if isinstance(w, QToolButton) and w.menu() is not None:
            return [a.text() for a in w.menu().actions() if a.isChecked()]
        if isinstance(w, QLineEdit):
            return w.text().strip()
        return None

    def _put_row(self, table, keys: list, r: int, e: dict) -> None:
        table.blockSignals(True)
        for c, k in enumerate(keys):
            v = e.get(k.get("key")) if isinstance(e, dict) else None
            cell = QTableWidgetItem()
            if k.get("kind") == "bool":
                cell.setFlags(cell.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                cell.setCheckState(Qt.CheckState.Checked if v else Qt.CheckState.Unchecked)
            elif isinstance(v, list):
                cell.setText(", ".join(map(str, v)))
            else:
                cell.setText("" if v is None else (str(int(v)) if isinstance(v, float) and v == int(v) else str(v)))
            table.setItem(r, c, cell)
            w = self._cell_widget(k, v)
            if w is not None:
                table.setCellWidget(r, c, w)
        table.blockSignals(False)

    # ------------------------------------------------------------ the item
    def _current(self) -> dict | None:
        i = self.pick.currentIndex()
        return self._items[i] if 0 <= i < len(self._items) else None

    def _load(self):
        it = self._current()
        body = (it or {}).get("body") or {}
        self._extras = {}
        for name, keys, table in self.tables:
            entries = list(body.get(name) or [])
            table.setRowCount(0)
            for e in entries:
                r = table.rowCount()
                table.insertRow(r)
                self._put_row(table, keys, r, e)
            self._extras[name] = [{k: v for k, v in (e or {}).items() if k not in {x.get("key") for x in keys}}
                                  for e in entries]
        for f in self._fields:
            key = str(f.get("key"))
            old = self.field_boxes.get(key)
            new = self._cell_widget(f, body.get(key), field=True)
            row, role = self.form.getWidgetPosition(old)
            if row >= 0:
                self.form.removeWidget(old)
                old.hide()
                old.setParent(None)
                old.deleteLater()
                self.form.setWidget(row, role, new)
                self.field_boxes[key] = new
        self._extra = self._extras.get(self.tables[0][0], []) if self.tables else []
        self._fit()
        self._set_dirty(False)

    def _fit(self) -> None:
        """Each table as tall as its rows: two at least when there are several,
        three for one, and past twelve it scrolls (a routine's sixth set was cut
        off under a fixed 180 points)."""
        least = 2 if len(self.tables) > 1 else 3
        for _n, _k, t in self.tables:
            rows = min(max(t.rowCount(), least), 12)
            t.setFixedHeight(rows * 32 + t.horizontalHeader().sizeHint().height() + 4)

    def _changed(self) -> None:
        self._set_dirty(True)

    def _set_dirty(self, on: bool) -> None:
        self._dirty = on
        self.mark.setText("Unsaved changes" if on else "")
        if getattr(self, "save_btn", None) is not None:      # Save stands out while there is something to save
            self.save_btn.setStyleSheet(f"QPushButton {{ background: {_styles.BLUE}; color: {_styles.ON_ACCENT};"
                                        " font-weight: 600; border-radius: 6px; padding: 4px 14px; }" if on else "")

    def entries(self, which: int = 0) -> list[dict]:
        """A table as the list it edits: an empty text is left out, so the
        server's own default decides; keys the table does not show are kept."""
        name, keys, table = self.tables[which]
        extra = self._extras.get(name, [])
        out = []
        for r in range(table.rowCount()):
            e = dict(extra[r]) if r < len(extra) else {}
            for c, k in enumerate(keys):
                w = table.cellWidget(r, c)
                cell = table.item(r, c)
                if w is not None:
                    v = self._widget_value(w)
                    if v in ("", []):
                        e.pop(k["key"], None)
                    else:
                        e[k["key"]] = v
                elif k.get("kind") == "bool":
                    e[k["key"]] = cell is not None and cell.checkState() == Qt.CheckState.Checked
                else:
                    text = cell.text().strip() if cell is not None else ""
                    if text:
                        e[k["key"]] = text
                    else:
                        e.pop(k["key"], None)
            out.append(e)
        return out

    def _index(self, table) -> int:
        return next(i for i, (_n, _k, t) in enumerate(self.tables) if t is table)

    def _move(self, table, step: int):
        r = table.currentRow()
        j = r + step
        if r >= 0 and 0 <= j < table.rowCount():
            i = self._index(table)
            got = self.entries(i)
            got[r], got[j] = got[j], got[r]
            self._refill(i, got)
            table.setCurrentCell(j, max(table.currentColumn(), 0))
            self._changed()

    def _refill(self, i: int, entries: list) -> None:
        name, keys, table = self.tables[i]
        table.setRowCount(0)
        for e in entries:
            r = table.rowCount()
            table.insertRow(r)
            self._put_row(table, keys, r, e)
        self._extras[name] = [{k: v for k, v in e.items() if k not in {x.get("key") for x in keys}}
                              for e in entries]
        self._fit()

    def _add(self, table=None):
        table = table or self.table
        name, keys, _t = self.tables[self._index(table)]
        r = table.rowCount()
        table.insertRow(r)
        self._put_row(table, keys, r, {})
        self._extras.setdefault(name, []).append({})
        table.setCurrentCell(r, 0)
        self._fit()
        self._changed()

    def _remove(self, table=None):
        table = table or self.table
        r = table.currentRow()
        if r >= 0:
            name = self.tables[self._index(table)][0]
            table.removeRow(r)
            if r < len(self._extras.get(name, [])):
                self._extras[name].pop(r)
            self._fit()
            self._changed()

    def body(self) -> dict:
        it = self._current() or {}
        body = self._copy(it.get("body") or {})
        for i, (name, _k, _t) in enumerate(self.tables):
            body[name] = self.entries(i)
        for key, w in self.field_boxes.items():
            body[key] = self._widget_value(w)
        return body

    def save(self) -> bool:
        it = self._current()
        if it is None or self.ctx.ask is None:
            return False
        return self.ctx.ask(self._save_action, self.body(), it.get("id"), reload=True) is not None

    def save_as_asked(self) -> bool:
        name, ok = QInputDialog.getText(self, "Save as", "Name")
        return bool(ok and name.strip()) and self.save_as(name.strip())

    def save_as(self, name: str) -> bool:
        if self._current() is None or self.ctx.ask is None or not self._save_as:
            return False
        return self.ctx.ask(self._save_as, {**self.body(), "name": name}, None, reload=True) is not None


@block("query_table")
class QueryTable(BlockView):
    """Groups by fixed queries: a row of toggle chips for the group-by, one
    per dimension the block allows (tap a value to filter on it, tap it again
    for every value), and per group its measure, its share and a bar. A tap
    asks the server again (the named read `block.query`); the chips read
    their state from the answer, which echoes `group_by` and `where`."""

    def build(self):
        self.bar = QVBoxLayout()
        self.bar.setSpacing(6)
        self.lay.addLayout(self.bar)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.lay.addLayout(self.grid)
        self._draw(self.data)

    def _info(self, title: str, text: str):
        """An i: its text as a tooltip, and in a box when clicked."""
        return info_button("pg_q_info", text, lambda: QMessageBox.information(self, title, text),
                           "QToolButton { border: 1px solid gray; border-radius: 8px; min-width: 14px; "
                           "max-width: 14px; min-height: 14px; max-height: 14px; font-size: 10px; "
                           "font-weight: 700; }")

    def _chip_row(self, title: str, key: str, options: list[str], picked: str, all_label: str | None,
                  info: str = ""):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        cap = plain(title.upper(), wrap=False)
        cap.setMinimumWidth(80)
        cap.setStyleSheet("color: gray; font-size: 11px;")
        lay.addWidget(cap)
        if info:
            lay.addWidget(self._info(title, info))
        strip = QWidget()
        chips = QHBoxLayout(strip)
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(6)
        entries = ([(all_label, "")] if all_label is not None else []) + [(o, o) for o in options]
        for label, value in entries:
            btn = QPushButton("All" if value == "all" else label)
            btn.setObjectName(f"pg_q_chip_{key}")
            btn.setProperty("value", value)
            btn.setCheckable(True)
            btn.setChecked(value == picked)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { border-radius: 11px; padding: 3px 10px; background: rgba(128,128,128,0.18);"
                " border: none; }"
                f"QPushButton:checked {{ background: {_styles.BLUE}; color: white; }}")
            btn.clicked.connect(lambda _c=False, k=key, v=value: self.tap(k, v))
            chips.addWidget(btn)
        chips.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(strip)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedHeight(strip.sizeHint().height() + 14)
        lay.addWidget(scroll, 1)
        self.bar.addWidget(row)

    def _draw(self, data: dict):
        self.data = data or {}
        # a redraw comes from a chip's own signal: off screen now, deleted later
        for lay in (self.bar, self.grid):
            _clear(lay, quiet=True)
        self.group_by = str(self.data.get("group_by") or "")
        self.where = {str(k): str(v) for k, v in (self.data.get("where") or {}).items() if v not in (None, "")}
        info = self.data.get("info") or {}
        if info.get("about"):
            line = QHBoxLayout()
            how = plain("How to read this", wrap=False)
            how.setStyleSheet("color: gray;")
            line.addWidget(how)
            line.addWidget(self._info("How to read this", str(info["about"])))
            line.addStretch(1)
            holder = QWidget()
            holder.setLayout(line)
            self.bar.addWidget(holder)
        self._chip_row("Group by", "group_by", [str(d) for d in self.data.get("dimensions") or []],
                       self.group_by, None, "Picks what each row below is. All: everything that matches, in one row.")
        # no filter on what the rows already are (grouped by layer, a layer filter only repeats them)
        for dim, values in sorted((self.data.get("options") or {}).items()):
            if dim != self.group_by:
                self._chip_row(dim, dim, [str(v) for v in values], self.where.get(dim, ""), "All",
                               str(info.get(dim) or ""))
        measure = str(self.data.get("measure") or "lines")
        groups = self.data.get("groups") or []
        value = (lambda g: g.get("sum", 0)) if measure == "lines" else (lambda g: g.get("count", 0))
        top = max((value(g) for g in groups), default=0) or 1
        total = sum(value(g) for g in groups) or 1
        for r, g in enumerate(groups):
            name = plain(str(g.get("key") or "(none)"), wrap=False)
            num = plain(f"{value(g):,}", wrap=False)
            num.setObjectName("pg_q_value")
            num.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            share = plain(f"{round(value(g) / total * 100)}%", wrap=False)
            share.setStyleSheet("color: gray;")
            self.grid.addWidget(name, r, 0)
            self.grid.addWidget(num, r, 1)
            self.grid.addWidget(share, r, 2)
            bar = QFrame()
            bar.setFixedHeight(6)
            bar.setFixedWidth(max(4, int(240 * value(g) / top)))
            bar.setStyleSheet(f"background: {_styles.BLUE}; border-radius: 3px;")
            self.grid.addWidget(bar, r, 3)
        if not groups:
            self.grid.addWidget(plain("Nothing matches."), 0, 0)

    def tap(self, key: str, value: str):
        if key == "group_by":
            where = {k: v for k, v in self.where.items() if k != value}   # grouped by it: its filter cleared
            self.requery(group_by=value, where=where)
            return
        where = dict(self.where)
        if where.get(key) == value or not value:       # the picked one again, or All: every value
            where.pop(key, None)
        else:
            where[key] = value
        self.requery(where=where)

    def requery(self, group_by: str | None = None, where: dict | None = None):
        if self.ctx.ask is None:
            return
        values = {"group_by": group_by or self.group_by,
                  "where": self.where if where is None else where}
        got = self.ctx.ask("block.query", values, self.spec.get("id") or "")
        if got is not None:
            self._draw(got)


#: over / under colours for a grid's `colour` column (at least zero: under budget)
UNDER, OVER = "#2e7d32", "#c62828"


def fmt_num(v) -> str:
    if v is None:
        return ""
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:.2f}"


@block("period_grid")
class PeriodGrid(BlockView):
    """One month of rows against columns: the month moved with < and >, each
    editable cell saved when left (into the block's record set, one record per
    month and row), pre-filled cells drawn muted, computed columns coloured,
    and a totals row."""

    def build(self):
        bar = QHBoxLayout()
        self.prev = QPushButton("<")
        self.prev.setObjectName("pg_grid_prev")
        self.month = plain("", wrap=False)
        self.month.setObjectName("pg_grid_month")
        self.next = QPushButton(">")
        self.next.setObjectName("pg_grid_next")
        self.prev.clicked.connect(lambda _=False: self.move(-1))
        self.next.clicked.connect(lambda _=False: self.move(1))
        self.currency = plain("", wrap=False)
        self.currency.setObjectName("pg_grid_currency")
        self.currency.setStyleSheet(f"color: {self.ctx.muted};")
        for w in (self.prev, self.month, self.next, self.currency):
            bar.addWidget(w)
        bar.addStretch(1)
        self.editing = False
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setObjectName("pg_grid_edit")
        self.edit_btn.setCheckable(True)
        self.edit_btn.setToolTip("Rename, add or remove rows, here in the table")
        self.edit_btn.toggled.connect(self._set_editing)
        self.edit_btn.setVisible(bool((self.data or {}).get("editable")))
        bar.addWidget(self.edit_btn)
        self.lay.addLayout(bar)
        self.grid = QGridLayout()
        self.lay.addLayout(self.grid)
        self.add_row = QHBoxLayout()
        self.add_name = QLineEdit()
        self.add_name.setObjectName("pg_grid_add_name")
        self.add_name.setPlaceholderText("A new row's name")
        self.add_btn = QPushButton("Add row")
        self.add_btn.setObjectName("pg_grid_add")
        self.add_btn.clicked.connect(lambda _=False: self.add())
        self.add_name.returnPressed.connect(self.add)
        self.add_row.addWidget(self.add_name)
        self.add_row.addWidget(self.add_btn)
        self.add_row.addStretch(1)
        self.lay.addLayout(self.add_row)
        self.bar_grid = QGridLayout()
        self.lay.addLayout(self.bar_grid)
        self._draw(self.data)

    def _draw(self, data: dict):
        self.data = data or {}
        _clear(self.grid, quiet=True)
        self.month.setText(str(self.data.get("period") or ""))
        cur = str(self.data.get("currency") or "")
        self.currency.setText(f"Amounts in {cur}" if cur else "")
        cols = [c for c in (self.data.get("columns") or []) if isinstance(c, dict)]
        colour = self.data.get("colour")
        for c, col in enumerate([{"label": ""}] + cols):
            head = plain(str(col.get("label") or ""), wrap=False)
            head.setStyleSheet(f"color: {self.ctx.muted}; font-weight: 600;")
            self.grid.addWidget(head, 0, c)
        self.cells: dict[tuple, QLineEdit] = {}
        rows = [r for r in (self.data.get("rows") or []) if isinstance(r, dict)]
        for i, row in enumerate(rows, start=1):
            if self.editing:
                name = QLineEdit(str(row.get("label") or ""))
                name.setObjectName("pg_grid_name")
                name.editingFinished.connect(lambda r=row, e=name: self.rename(r, e.text()))
                self.grid.addWidget(name, i, 0)
            else:
                self.grid.addWidget(plain(str(row.get("label") or ""), wrap=False), i, 0)
            for c, col in enumerate(cols, start=1):
                v = (row.get("values") or {}).get(col["key"])
                if col.get("computed"):
                    lab = plain(fmt_num(v), wrap=False)
                    lab.setObjectName(f"pg_grid_{col['key']}")
                    if col["key"] == colour and v is not None:
                        lab.setStyleSheet(f"color: {UNDER if v >= 0 else OVER}; font-weight: 600;")
                    self.grid.addWidget(lab, i, c)
                    continue
                edit = QLineEdit(fmt_num(v))
                edit.setObjectName(f"pg_grid_cell_{col['key']}")
                edit.setFixedWidth(90)
                if (row.get("filled") or {}).get(col["key"]):
                    edit.setStyleSheet(f"color: {self.ctx.muted};")
                    edit.setToolTip("Pre-filled: saved when you change it")
                edit.editingFinished.connect(lambda r=row, k=col["key"], e=edit: self.save(r, k, e.text()))
                self.cells[(row.get("id"), col["key"])] = edit
                self.grid.addWidget(edit, i, c)
        note = self.data.get("note")
        if note:
            head = plain("Note", wrap=False)
            head.setStyleSheet(f"color: {self.ctx.muted}; font-weight: 600;")
            self.grid.addWidget(head, 0, len(cols) + 1)
            for i, row in enumerate(rows, start=1):
                edit = QLineEdit(str(row.get("note") or ""))
                edit.setObjectName("pg_grid_note")
                edit.editingFinished.connect(lambda r=row, e=edit, k=note: self.save_note(r, k, e.text()))
                self.grid.addWidget(edit, i, len(cols) + 1)
        off = [r for r in (self.data.get("inactive") or []) if isinstance(r, dict)] if self.editing else []
        if self.editing:                       # per row: its other fields, and removing it
            last = len(cols) + (2 if note else 1)
            base = len(rows) + 2                    # below the totals row
            for j, row in enumerate(off):
                lab = plain(f"{row.get('label') or ''} (off)", wrap=False)
                lab.setObjectName("pg_grid_inactive")
                lab.setStyleSheet(f"color: {self.ctx.muted};")
                lab.setToolTip("Switched off: not in the table. Its … switches it back on.")
                self.grid.addWidget(lab, base + j, 0)
            for i, row in [*enumerate(rows, start=1), *((base + j, r) for j, r in enumerate(off))]:
                more = QPushButton("…")
                more.setObjectName("pg_grid_more")
                more.setToolTip("This row's other fields")
                more.setFixedWidth(30)
                more.clicked.connect(lambda _=False, r=row: self.edit_row(r))
                drop = QPushButton("✕")
                drop.setObjectName("pg_grid_remove")
                drop.setToolTip("Remove this row")
                drop.setFixedWidth(30)
                drop.clicked.connect(lambda _=False, r=row: self.remove(r))
                self.grid.addWidget(more, i, last)
                self.grid.addWidget(drop, i, last + 1)
        totals = self.data.get("totals")
        if totals and rows:
            n = len(rows) + 1
            lab = plain("Total", wrap=False)
            lab.setStyleSheet("font-weight: 700;")
            self.grid.addWidget(lab, n, 0)
            for c, col in enumerate(cols, start=1):
                v = totals.get(col["key"])
                t = plain(fmt_num(v), wrap=False)
                t.setObjectName(f"pg_grid_total_{col['key']}")
                style = "font-weight: 700;"
                if col["key"] == colour and v is not None:
                    style += f" color: {UNDER if v >= 0 else OVER};"
                t.setStyleSheet(style)
                self.grid.addWidget(t, n, c)
        if not rows:
            self.grid.addWidget(plain("Nothing here yet."), 1, 0)
        self.edit_btn.setVisible(bool(self.data.get("editable")))
        for w in (self.add_name, self.add_btn):
            w.setVisible(self.editing)
        self._draw_bars(rows)

    # ------------------------------------------------------------ the rows, edited in place
    def _set_editing(self, on: bool):
        self.editing = on
        self.edit_btn.setText("Done" if on else "Edit")
        self._draw(self.data)

    def _in_rows(self, action: str, values=None, row_id=None):
        """An action on the ROWS' record set (categories), not the month's."""
        door = self.ctx.ask_any or self.ctx.ask
        if door is None:
            return None
        return door(action, values, row_id, record_set=str(self.data.get("rows_set") or ""))

    def rename(self, row: dict, text: str):
        text = text.strip()
        if not text or text == str(row.get("label") or ""):
            return
        if self._in_rows("rows.update", {self.data.get("label_field"): text}, row.get("id")) is not None:
            self.load(str(self.data.get("period")))

    def edit_row(self, row: dict):
        fields = (self.ctx.tab.get("sets") or {}).get(self.data.get("rows_set")) if self.data.get("rows_set") \
            else self.ctx.tab.get("fields")
        dlg = EditDialog(self.ctx, row.get("data") or {}, self, fields={f["key"]: f for f in fields or []})
        self.dialog = dlg                       # tests reach the open dialog through this
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if self._in_rows("rows.update", dlg.values(), row.get("id")) is not None:
                self.load(str(self.data.get("period")))

    def remove(self, row: dict):
        name = str(row.get("label") or "this row")
        sure = QMessageBox.question(self, "Remove a row",
                                    f"Remove {name}? Its past months still count in the year totals.")
        if sure == QMessageBox.StandardButton.Yes and self._in_rows("rows.delete", None, row.get("id")) is not None:
            self.load(str(self.data.get("period")))

    def add(self):
        name = self.add_name.text().strip()
        if not name:
            return
        values = {self.data.get("label_field"): name}
        if self.data.get("active_field"):
            values[self.data["active_field"]] = True
        if self._in_rows("rows.add", values) is not None:
            self.add_name.clear()
            self.load(str(self.data.get("period")))

    def _draw_bars(self, rows: list[dict]):
        """Per row its budget against its actual, as two bars on one scale."""
        _clear(self.bar_grid)
        pair = self.data.get("bars") or []
        if len(pair) != 2 or not rows:
            return
        vals = [((r.get("values") or {}).get(pair[0]), (r.get("values") or {}).get(pair[1])) for r in rows]
        top = max((abs(v) for vs in vals for v in vs if isinstance(v, (int, float))), default=0) or 1
        for i, (row, (budget, actual)) in enumerate(zip(rows, vals)):
            self.bar_grid.addWidget(plain(str(row.get("label") or ""), wrap=False), i, 0)
            bars = _PairBars(budget, actual, top, self.ctx.muted)
            bars.setObjectName("pg_grid_bar")
            self.bar_grid.addWidget(bars, i, 1)
        self.bar_grid.setColumnStretch(1, 1)

    def move(self, months: int):
        p = str(self.data.get("period") or "")
        if len(p) < 7 or self.ctx.ask is None:
            return
        y, m = int(p[:4]), int(p[5:7])
        n = y * 12 + (m - 1) + months
        self.load(f"{n // 12:04d}-{n % 12 + 1:02d}")

    def load(self, period: str):
        got = self.ctx.ask("block.query", {"period": period}, self.spec.get("id") or "")
        if got is not None:
            self._draw(got)

    def save_note(self, row: dict, key: str, text: str):
        """A row's note for the month, kept as plain text in its month record."""
        if text.strip() == str(row.get("note") or "") or self.ctx.ask is None:
            return
        if row.get("entry"):
            got = self.ctx.ask("rows.update", {key: text.strip()}, row["entry"])
        else:
            got = self.ctx.ask("rows.add", {"period": self.data.get("period"), "row": row.get("id"),
                                            key: text.strip()})
        if got is not None:
            self.load(str(self.data.get("period")))

    def save(self, row: dict, key: str, text: str):
        """One cell left: its month's record for that row, made or changed.
        Pre-filled cells of a new record are saved with it, as shown."""
        values = row.get("values") or {}
        text = text.strip()
        if text == fmt_num(values.get(key)) and not (row.get("filled") or {}).get(key):
            return                                         # nothing changed
        if self.ctx.ask is None:
            return
        value = None if text == "" else text
        if row.get("entry"):
            got = self.ctx.ask("rows.update", {key: value}, row["entry"])
        else:
            cols = [c["key"] for c in (self.data.get("columns") or []) if not c.get("computed")]
            body = {"period": self.data.get("period"), "row": row.get("id")}
            body.update({c: values.get(c) for c in cols if values.get(c) is not None})
            body[key] = value
            got = self.ctx.ask("rows.add", body)
        if got is not None:
            self.load(str(self.data.get("period")))


class _PairBars(QWidget):
    """A budget bar (muted) over an actual bar (green at most the budget, red
    above it), both on the grid's one scale."""

    def __init__(self, budget, actual, top: float, muted: str):
        super().__init__()
        num = lambda v: float(v) if isinstance(v, (int, float)) else 0.0   # noqa: E731
        self.budget, self.actual, self.top, self.muted = num(budget), num(actual), top, muted
        self.over = actual is not None and self.actual > self.budget
        self.setMinimumSize(120, 18)

    def paintEvent(self, _e):  # noqa: N802 - Qt's name
        p = QPainter(self)
        w, h = self.width(), self.height()
        half = (h - 2) / 2
        p.fillRect(QRectF(0, 0, w * max(self.budget, 0) / self.top, half), QColor(self.muted))
        p.fillRect(QRectF(0, half + 2, w * max(self.actual, 0) / self.top, half),
                   QColor(OVER if self.over else UNDER))
        p.end()


#: a series' colour, in order (drawn shapes only, no text in them)
SERIES = ("#1a6fc4", "#e07b39", "#2e7d32", "#8e44ad")


class _Chart(QWidget):
    """Bars or lines of up to four series over months, painted."""

    def __init__(self, data: dict, muted: str):
        super().__init__()
        self.data, self.muted = data, muted
        self.setMinimumHeight(180)

    def paintEvent(self, _e):  # noqa: N802 - Qt's name
        months = self.data.get("months") or []
        series = [s for s in (self.data.get("series") or []) if isinstance(s, dict)]
        if not months or not series:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, pad = self.width(), self.height(), 22
        top = max((max(s.get("values") or [0]) for s in series), default=0) or 1
        slot = (w - 2 * pad) / len(months)
        y = lambda v: h - pad - (h - 2 * pad) * (v / top)                # noqa: E731
        p.setPen(QPen(QColor(self.muted)))
        for i, m in enumerate(months):
            if i % max(1, len(months) // 6) == 0:
                p.drawText(QPointF(pad + i * slot, h - 4), str(m)[2:])
        for n, s in enumerate(series):
            colour = QColor(SERIES[n % len(SERIES)])
            vals = s.get("values") or []
            if self.data.get("style") == "lines":
                p.setPen(QPen(colour, 2))
                pts = [QPointF(pad + (i + 0.5) * slot, y(v)) for i, v in enumerate(vals)]
                for a, b in zip(pts, pts[1:]):
                    p.drawLine(a, b)
            else:
                bw = slot * 0.8 / len(series)
                for i, v in enumerate(vals):
                    p.fillRect(QRectF(pad + i * slot + slot * 0.1 + n * bw, y(v), bw, h - pad - y(v)), colour)
        p.end()


@block("time_chart")
class TimeChart(BlockView):
    """A series' sums by month as bars or lines, with a key below."""

    def build(self):
        if self.spec.get("label"):
            self.lay.addWidget(plain(self.spec["label"]))
        self.chart = _Chart(self.data, self.ctx.muted)
        self.chart.setObjectName("pg_time_chart")
        self.lay.addWidget(self.chart)
        key = QHBoxLayout()
        for n, s in enumerate(self.data.get("series") or []):
            dot = QFrame()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {SERIES[n % len(SERIES)]}; border-radius: 5px;")
            key.addWidget(dot)
            lab = plain(str(s.get("label") or ""), wrap=False)
            lab.setObjectName("pg_chart_key")
            key.addWidget(lab)
        key.addStretch(1)
        self.lay.addLayout(key)


def fold_style(dark: bool) -> str:
    """A folding heading: smaller than what it folds, in the muted grey
    (critique #16: "Done / Tags / Settings" outweighed every task)."""
    muted = _styles.D_GRAY_TEXT if dark else _styles.GRAY_TEXT
    return (f"QToolButton {{ border: none; font-size: 13px; font-weight: 700; color: {muted}; }}"
            f" QToolButton:hover {{ color: {_styles.BLUE}; }}")


def _gone(w) -> bool:
    return w is None or sip.isdeleted(w)


#: how often a running clock looks at the time. Once a second, on beats of their own, a
#: card and its totals showed two different seconds nearly all the time
TICK_MS = 250


def ticked(seconds, ticking, as_of, now: float | None = None) -> int:
    """Seconds read at `as_of`, plus a second per second for each of the
    `ticking` sessions still running: what a total says NOW (critique #6:
    the running card said 0:00:13 while the totals under it still said 0:00:05)."""
    gone = max(0.0, (now or time.time()) - float(as_of or 0)) if as_of else 0.0
    return int(float(seconds or 0) + int(ticking or 0) * gone)


def today_line(t, as_of=None, now: float | None = None) -> str:
    """The old top bar's words for today: "Today: 1:30:00 · 4 counted ·
    60.00 EUR earned · you owe 5.00 EUR · Running"."""
    if not isinstance(t, dict):
        return ""
    secs = ticked(t.get("seconds"), t.get("ticking"), as_of, now)
    parts = [f"Today: {secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}"]
    if t.get("counted"):
        parts.append(f"{int(t['counted']):,} counted")
    parts += [f"{float(e.get('amount') or 0):,.2f} {e.get('currency') or ''}".strip() + " earned"
              for e in t.get("earned") or []]
    parts += ["you owe " + f"{float(e.get('amount') or 0):,.2f} {e.get('currency') or ''}".strip()
              for e in t.get("owed") or []]
    if t.get("running"):
        parts.append("Running")
    return "  \u00b7  ".join(parts)


def save_path(parent, suggested: str) -> str:
    """Where to save an export: the person picks (a test replaces this)."""
    path, _ = QFileDialog.getSaveFileName(parent, "Export CSV",
                                          os.path.join(os.path.expanduser("~"), "Desktop", suggested),
                                          "CSV files (*.csv)")
    return path


@block("session_totals")
class SessionTotals(BlockView):
    """The timers' totals (the old Stats view): a period picked, four tiles
    (time tracked, earnings, timers, sessions), a tick per active timer (none
    ticked = all) and Export CSV, which saves the sessions behind the tiles.
    A change of pick asks the server again (the named read `block.query`)."""

    def build(self):
        if self.spec.get("label"):
            self.lay.addWidget(plain(self.spec["label"]))
        self.bar = QHBoxLayout()
        self.lay.addLayout(self.bar)
        self.tiles = QGridLayout()
        self.lay.addLayout(self.tiles)
        self.ticks_box = QVBoxLayout()
        self.lay.addLayout(self.ticks_box)
        self._draw(self.data)

    def _draw(self, data: dict):
        self.data = data or {}
        # a redraw comes from a click inside this block: the old widgets leave
        # the tree now, are held until the next redraw and deleted by Qt later
        self._retired = []
        for lay in (self.bar, self.tiles, self.ticks_box):
            while lay.count():
                w = lay.takeAt(0).widget()
                if w is not None:
                    w.blockSignals(True)
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                    self._retired.append(w)
        period = str(self.data.get("period") or "")
        for p in self.data.get("periods") or []:
            key = str(p.get("key") or "")
            b = QPushButton(str(p.get("label") or ""))
            b.setObjectName(f"pg_totals_period_{key}")
            b.setCheckable(True)
            b.setChecked(key == period)
            b.clicked.connect(lambda _=False, k=key: self.requery(period=k))
            self.bar.addWidget(b)
        self.bar.addStretch(1)
        if self.data.get("csv") is not None:
            b = QPushButton("Export CSV")
            b.setObjectName("pg_totals_export")
            b.setToolTip("Save the sessions behind these totals to a CSV file")
            b.clicked.connect(lambda _=False: self.export())
            self.bar.addWidget(b)
        as_of = self.data.get("as_of")
        line = today_line(self.data.get("today"), as_of)
        self._today_lab = None
        if line:
            lab = plain(line)
            lab.setObjectName("pg_totals_today")
            lab.setStyleSheet(f"color: {self.ctx.muted};")
            self.tiles.addWidget(lab, 1, 0, 1, 4)
            self._today_lab = lab
        secs = ticked(self.data.get("seconds"), self.data.get("ticking"), as_of)
        earned = "  \u00b7  ".join(f"{float(e.get('amount') or 0):,.2f} {e.get('currency') or ''}".strip()
                                    for e in self.data.get("earnings") or []) or "\u2014"
        border = _styles.D_GRAY_BORDER if self.ctx.dark else _styles.GRAY_BORDER
        for n, (label, value, name) in enumerate((
                ("Tracked time", f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}", "seconds"),
                ("Earnings", earned, "earnings"),
                ("Timers", str(int(self.data.get("timers") or 0)), "timers"),
                ("Sessions", str(int(self.data.get("sessions") or 0)), "sessions"))):
            tile = QFrame()
            tile.setObjectName("pg_totals_tile")
            tile.setStyleSheet(f"QFrame#pg_totals_tile {{ border: 1px solid {border}; border-radius: 8px; }}")
            v = QVBoxLayout(tile)
            lab = plain(label, wrap=False)
            lab.setStyleSheet(f"color: {self.ctx.muted};")
            val = plain(value, wrap=False)
            val.setObjectName(f"pg_totals_{name}")
            val.setStyleSheet("font-size: 18px; font-weight: 700;")
            if name == "seconds":
                self._secs_lab = val
            v.addWidget(lab)
            v.addWidget(val)
            self.tiles.addWidget(tile, 0, n)
        # while a timer runs the totals tick with its card, on the same second
        ticking = int(self.data.get("ticking") or 0) or int((self.data.get("today") or {}).get("ticking") or 0)
        if getattr(self, "_tick", None) is None:
            self._tick = QTimer(self)
            self._tick.setInterval(TICK_MS)
            self._tick.timeout.connect(self._tock)
        self._tick.start() if ticking and as_of else self._tick.stop()
        timers = self.data.get("timer_list") or []
        picked = set(self.data.get("picked") or [])
        self.ticks: dict[int, QCheckBox] = {}
        if timers:
            head = plain("Timers counted (none ticked = all)")
            head.setStyleSheet(f"color: {self.ctx.muted};")
            self.ticks_box.addWidget(head)
        for t in timers:
            box = QCheckBox(str(t.get("title") or ""))
            box.setObjectName(f"pg_totals_tick_{t.get('id')}")
            box.setChecked(t.get("id") in picked)
            colour = str(t.get("color") or "")
            if re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
                box.setStyleSheet(f"QCheckBox {{ border-left: 4px solid {colour}; padding-left: 4px; }}")
            box.toggled.connect(lambda _on: self.requery())
            self.ticks[t.get("id")] = box
            self.ticks_box.addWidget(box, 0, Qt.AlignmentFlag.AlignLeft)

    def _tock(self) -> None:
        as_of = self.data.get("as_of")
        secs = ticked(self.data.get("seconds"), self.data.get("ticking"), as_of)
        if not _gone(self._secs_lab):
            self._secs_lab.setText(f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}")
        if self._today_lab is not None and not _gone(self._today_lab):
            self._today_lab.setText(today_line(self.data.get("today"), as_of))

    def requery(self, period: str | None = None):
        if self.ctx.ask is None:
            return
        values = {"period": period or str(self.data.get("period") or "week"),
                  "timers": [i for i, b in self.ticks.items() if b.isChecked()]}
        got = self.ctx.ask("block.query", values, self.spec.get("id") or "")
        if got is not None:
            self._draw(got)

    def export(self) -> str:
        """The CSV text the server made for these totals, saved where the person says."""
        path = save_path(self, str(self.data.get("filename") or "export.csv"))
        if path:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(str(self.data.get("csv") or ""))
        return path


@block("flags")
class Flags(BlockView):
    """What stands out in a period grid's months, a heading per check and a
    line per row: its label, what (plain text) and how much, coloured."""

    def build(self):
        if self.spec.get("label"):
            self.lay.addWidget(plain(self.spec["label"]))
        sections = [s for s in (self.data.get("sections") or []) if isinstance(s, dict)]
        if not sections:
            self.lay.addWidget(plain("Nothing to flag yet."))
            return
        for s in sections:
            head = plain(str(s.get("title") or ""), wrap=False)
            head.setStyleSheet("font-weight: 700;")
            self.lay.addWidget(head)
            lines = [x for x in (s.get("lines") or []) if isinstance(x, dict)]
            if not lines:
                none = plain("Nothing here.")
                none.setStyleSheet(f"color: {self.ctx.muted};")
                self.lay.addWidget(none)
            for x in lines:
                row = QHBoxLayout()
                lab = plain(f"{x.get('label') or ''}: {x.get('detail') or ''}")
                lab.setObjectName(f"pg_flag_{s.get('key')}")
                row.addWidget(lab, 1)
                amount = plain(money(fmt_num(x.get("amount")), self.data.get("currency")), wrap=False)
                amount.setObjectName("pg_flag_amount")
                tone = {"over": OVER, "under": UNDER}.get(str(x.get("tone") or ""))
                if tone:
                    amount.setStyleSheet(f"color: {tone}; font-weight: 600;")
                row.addWidget(amount)
                self.lay.addLayout(row)


@block("pick_queue")
class PickQueue(BlockView):
    """One item of a queue at a time: its text, the app's guess AFTER it (a
    guess shown first anchors the answer), the options as buttons and Skip.
    A pick runs the queue's action and moves on; at the end of the batch,
    Keep going reads the next one, and Learn again shows once an answer said
    enough picks arrived."""

    def build(self):
        self.index, self.taught, self.due, self.shown = 0, 0, False, False
        self.note = ""                       # what the last re-learn did
        self.body = QVBoxLayout()
        self.lay.addLayout(self.body)
        self._draw()

    def _button(self, text: str, name: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName(name)
        b.clicked.connect(lambda _=False: slot())
        return b

    def _draw(self):
        _clear(self.body)
        items = [i for i in (self.data.get("items") or []) if isinstance(i, dict)]
        total = int(self.data.get("labelled") or 0) + self.taught
        if total and self.data.get("pick_key", "label") == "label":
            count = plain(f"{total} taught")
            count.setObjectName("pg_queue_total")
            count.setStyleSheet(f"color: {self.ctx.muted};")
            self.body.addWidget(count)
        if self.index >= len(items):
            said = f"{self.taught} taught this round" if self.taught else "Nothing needs you right now"
            end = plain(said)
            end.setObjectName("pg_queue_end")
            self.body.addWidget(end)
            if int(self.data.get("remaining") or 0) > 0:
                more = plain(f"{int(self.data['remaining'])} more waiting")
                more.setObjectName("pg_queue_remaining")
                more.setStyleSheet(f"color: {self.ctx.muted};")
                self.body.addWidget(more)
            if self.note:
                note = plain(self.note)
                note.setObjectName("pg_queue_note")
                self.body.addWidget(note)
            row = QHBoxLayout()
            row.addWidget(self._button("Keep going", "pg_queue_more", self.more))
            if self.due and self.data.get("again"):
                row.addWidget(self._button("Learn again", "pg_queue_again", self.again))
            row.addStretch(1)
            self.body.addLayout(row)
            return
        item = items[self.index]
        # progress through THIS batch: a bar that never visibly moves is worse than none
        bar = QProgressBar()
        bar.setObjectName("pg_queue_progress")
        bar.setRange(0, len(items))
        bar.setValue(self.index)
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        self.body.addWidget(bar)
        prompt = plain(self.spec.get("prompt") or "What kind of thing is this?")
        prompt.setStyleSheet(f"color: {self.ctx.muted};")
        self.body.addWidget(prompt)
        text = plain(str(item.get("text") or ""))
        text.setObjectName("pg_queue_text")
        text.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.body.addWidget(text)
        if item.get("suggestion"):
            what = "from" if self.data.get("reveal") else "the app guesses"
            guess = plain(f"{what} {item['suggestion']}")
            guess.setStyleSheet(f"color: {self.ctx.muted};")
            self.body.addWidget(guess)
        if self.data.get("reveal") and not self.shown:
            self.body.addWidget(self._button("Show answer", "pg_queue_reveal", self.reveal))
            return
        if self.data.get("reveal"):
            answer = plain(str(item.get("answer") or ""))
            answer.setObjectName("pg_queue_answer")
            self.body.addWidget(answer)
        grid = QGridLayout()
        values = list(self.data.get("option_values") or [])
        for n, option in enumerate(str(o) for o in (self.data.get("options") or [])):
            value = values[n] if n < len(values) else option
            grid.addWidget(self._button(option, "pg_queue_option", lambda v=value, i=item: self.pick(i, v)),
                           n // 4, n % 4)
        self.body.addLayout(grid)
        if not self.data.get("reveal"):
            self.body.addWidget(self._button("Skip, I'm not sure", "pg_queue_skip", self.skip))

    def reveal(self):
        self.shown = True
        self._draw()

    def pick(self, item: dict, value):
        if self.ctx.ask is None:
            return
        send = dict(item.get("send") or {})
        send[str(self.data.get("pick_key") or "label")] = value
        got = self.ctx.ask(self.data.get("pick") or "", send)
        if got is None:
            return
        self.taught += 1
        self.due = self.due or bool(got.get("retrain_due"))
        self.skip()

    def skip(self):
        self.index, self.shown = self.index + 1, False
        self._draw()

    def more(self):
        got = self.ctx.ask("block.query", {}, self.spec.get("id") or "") if self.ctx.ask else None
        if got is not None:
            self.data, self.index = got, 0
            self._draw()

    def again(self):
        got = self.ctx.ask(self.data.get("again") or "", {"kind": self.data.get("kind")}) if self.ctx.ask else None
        if got is not None:
            self.due, self.note = False, relearned(got)
            self._draw()


def relearned(answer: dict) -> str:
    """What a re-learn did, in a sentence (the phone's twin says the same)."""
    result = answer.get("result") if isinstance(answer, dict) else None
    if not isinstance(result, dict):
        return "Nothing new to learn from yet."
    if result.get("promoted"):
        return "Learned. The new version is better, so it's the one in use."
    return "Learned, but the old version was better, so it's kept."


# Blocks in files of their own (Ask's chat; the grid and the drop zone): they
# draw with what is above, so they are read last, and importing registers them.
from assistant.calendar_ui.playground import table_blocks  # noqa: E402,F401
from assistant.calendar_ui.playground.chat_block import Chat as Chat  # noqa: E402
