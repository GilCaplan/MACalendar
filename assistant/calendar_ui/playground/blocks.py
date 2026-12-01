"""The building blocks a tab description may name, drawn with native Qt
widgets (T9c). ONE registry: a block is one class and one `@block("name")`
line, and the panel never learns a block's name. A name with no class here is
drawn as a small note, never a crash (T9d).

Every text a description or a record carries is UNTRUSTED: it is shown as
plain text (`Qt.TextFormat.PlainText`), never as rich text, so a title that
says `<img src=…>` is read, not rendered.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import styles as _styles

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

    def __post_init__(self):
        self.fields = {f["key"]: f for f in self.tab.get("fields", [])}

    @property
    def muted(self) -> str:
        return _styles.D_GRAY_TEXT if self.dark else _styles.GRAY_TEXT


def plain(text: str, *, wrap: bool = True) -> QLabel:
    lab = QLabel(str(text))
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setWordWrap(wrap)
    return lab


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
    return cls(spec, data, ctx)


# ---------------------------------------------------------------- the blocks
@block("heading")
class Heading(BlockView):
    def build(self):
        lab = plain(self.spec.get("text", ""))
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
        num = plain(str(v), wrap=False)
        num.setObjectName("pg_stat_value")
        num.setStyleSheet("font-size: 24px; font-weight: 700;")
        lab = plain(self.spec.get("label", ""))
        lab.setStyleSheet(f"color: {self.ctx.muted};")
        self.lay.addWidget(num)
        self.lay.addWidget(lab)


def field_input(f: dict) -> QWidget:
    """One input for a field of the tab, by its type."""
    t = f.get("type", "text")
    if t == "bool":
        return QCheckBox()
    if t == "choice":
        box = QComboBox()
        box.addItem("")
        for c in f.get("choices", []):
            box.addItem(str(c))
        return box
    edit = QLineEdit()
    if t == "date":
        edit.setPlaceholderText("YYYY-MM-DD")
    elif t == "number":
        edit.setPlaceholderText("0")
    return edit


def input_value(w: QWidget):
    if isinstance(w, QCheckBox):
        return w.isChecked()
    if isinstance(w, QComboBox):
        return w.currentText()
    return w.text().strip()


def set_input(w: QWidget, value) -> None:
    if isinstance(w, QCheckBox):
        w.setChecked(bool(value))
    elif isinstance(w, QComboBox):
        i = w.findText("" if value is None else str(value))
        w.setCurrentIndex(max(i, 0))
    else:
        w.setText("" if value is None else str(value))


@block("form")
class Form(BlockView):
    """Adds a record (rows.add) from the tab's fields, or, from a title, a
    to-do, a timer or a counter (todo.create, timer.create, counter.create). An empty input is left out, so the server's own rule —
    required or not — decides."""

    def build(self):
        self.inputs: dict[str, QWidget] = {}
        form = QFormLayout()
        if self.spec.get("action", "rows.add") != "rows.add":      # a to-do, a timer, a counter: a title
            keys = [("title", {"key": "title", "label": "Title", "type": "text"})]
        else:
            named = self.spec.get("fields") or list(self.ctx.fields)
            keys = [(k, self.ctx.fields[k]) for k in named if k in self.ctx.fields]
        for key, f in keys:
            w = field_input(f)
            w.setObjectName(f"pg_input_{key}")
            self.inputs[key] = w
            form.addRow(plain(f.get("label") or key, wrap=False), w)
        self.lay.addLayout(form)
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


@block("button")
class Button(BlockView):
    def build(self):
        btn = QPushButton(self.spec.get("label", ""))
        btn.setObjectName("pg_button")
        btn.clicked.connect(lambda _=False: self.ctx.act(self.spec.get("action"),
                                                         dict(self.spec.get("values") or {})))
        row = QHBoxLayout()
        row.addWidget(btn)
        row.addStretch(1)
        self.lay.addLayout(row)


class EditDialog(QDialog):
    """A record's values, to change (the rows.update action)."""

    def __init__(self, ctx: Ctx, values: dict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit")
        self.inputs: dict[str, QWidget] = {}
        form = QFormLayout(self)
        for key, f in ctx.fields.items():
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
        for item in items:
            self.lay.addWidget(self._row(item, actions))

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
                                       lambda _=False, r=rid: self.ctx.act("rows.delete", None, r)))
        return row

    def _tool(self, icon: str, tip: str, name: str, slot) -> QPushButton:
        from assistant.calendar_ui import icons
        btn = QPushButton()
        btn.setObjectName(name)
        btn.setIcon(icons.icon(icon, self.ctx.muted, 14))
        btn.setToolTip(tip)
        btn.setFlat(True)
        btn.clicked.connect(slot)
        return btn

    def _edit(self, item: dict):
        dlg = EditDialog(self.ctx, item.get("data") or {}, self)
        self.dialog = dlg                       # tests reach the open dialog through this
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.ctx.act("rows.update", dlg.values(), item.get("id"))


@block("text_pair")
class TextPair(BlockView):
    """Today's section: each record's two texts side by side."""

    def build(self):
        items = self.data.get("items") or []
        total, first = self.data.get("total", 0), self.data.get("index", 0)
        where = (f"Finished: all {total} read." if self.data.get("finished") else
                 f"{first + 1}–{first + len(items)} of {total}" if items else "Nothing to read yet.")
        head = plain(where)
        head.setObjectName("pg_pair_where")
        head.setStyleSheet(f"color: {self.ctx.muted};")
        self.lay.addWidget(head)
        left, right = self.spec.get("left"), self.spec.get("right")
        for item in items:
            row = QHBoxLayout()
            data = item.get("data") or {}
            for key in (left, right):
                lab = plain(data.get(key) or "")
                lab.setObjectName("pg_pair_text")
                lab.setAlignment(Qt.AlignmentFlag.AlignTop)
                row.addWidget(lab, 1)
            self.lay.addLayout(row)


@block("day_marks")
class DayMarks(BlockView):
    """A square per day, filled when it is done; a click marks or unmarks it."""

    def build(self):
        from PyQt6.QtWidgets import QGridLayout
        top = plain(self.spec.get("label") or "")
        streak = self.data.get("streak", 0)
        top.setText(" · ".join(p for p in (self.spec.get("label") or "",
                                           f"{streak} day{'s' if streak != 1 else ''} in a row") if p))
        top.setObjectName("pg_streak")
        self.lay.addWidget(top)
        grid = QGridLayout()
        grid.setSpacing(4)
        days = self.data.get("days") or []
        accent = _styles.BLUE
        empty = _styles.D_GRAY_BORDER if self.ctx.dark else _styles.GRAY_BORDER
        for i, d in enumerate(days):
            b = QPushButton()
            b.setObjectName(f"pg_day_{d['date']}")
            b.setFixedSize(22, 22)
            b.setToolTip(d["date"] + (" — done" if d.get("done") else ""))
            ring = f"border: 2px solid {accent};" if d["date"] == self.data.get("today") else "border: none;"
            b.setStyleSheet(f"background: {accent if d.get('done') else empty}; border-radius: 4px; {ring}")
            b.clicked.connect(lambda _=False, d=d: self._toggle(d))
            grid.addWidget(b, i // 7, i % 7)
        row = QHBoxLayout()
        row.addLayout(grid)
        row.addStretch(1)
        self.lay.addLayout(row)

    def _toggle(self, d: dict):
        if d.get("done") and d.get("row"):
            self.ctx.act("rows.delete", None, d["row"])
        else:
            self.ctx.act("rows.add", {self.spec.get("field"): d["date"]})


@block("table")
class Table(BlockView):
    """One line per group: its name, its count, its sum, and a bar."""

    def build(self):
        from PyQt6.QtWidgets import QGridLayout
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
    import time
    if kind == "duration":
        secs = float(v or 0)
        if item.get("running"):
            secs += max(0.0, (now or time.time()) - float(item.get("as_of") or 0))
        secs = int(secs)
        return f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
    if kind == "money":
        amount = f"{float(v or 0):.2f}"
        return f"{amount} {item.get('currency') or ''}".strip()
    if kind == "count":
        n = float(v or 0)
        return str(int(n)) if n.is_integer() else str(n)
    if kind == "time":
        return str(v or "")[11:16]
    return "" if v is None else str(v)


#: a card's button text per item action (a running timer's says Stop)
ACTION_TEXT = {"counter.add": "+1", "counter.subtract": "-1"}


@block("cards")
class Cards(BlockView):
    """An app source's items as cards: the title, each key the server says it
    shows (its kind and label come with the data), and the item's buttons.
    A running duration ticks once a second."""

    def build(self):
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QGridLayout
        items = self.data.get("items") or []
        keys = [k for k in (self.data.get("keys") or []) if isinstance(k, dict)]
        actions = self.spec.get("actions") or []
        self._live: list[tuple[QLabel, str, dict]] = []
        if not items:
            empty = plain("Nothing here yet.")
            empty.setStyleSheet(f"color: {self.ctx.muted};")
            self.lay.addWidget(empty)
            return
        grid = QGridLayout()
        grid.setSpacing(10)
        border = _styles.D_GRAY_BORDER if self.ctx.dark else _styles.GRAY_BORDER
        for i, item in enumerate(items):
            card = QFrame()
            card.setObjectName("pg_card")
            card.setStyleSheet(f"QFrame#pg_card {{ border: 1px solid {border}; border-radius: 8px; }}")
            v = QVBoxLayout(card)
            title = plain(item.get("title") or "")
            title.setStyleSheet("font-weight: 700;")
            v.addWidget(title)
            for k in keys:
                line = QHBoxLayout()
                lab = plain(k.get("label") or "", wrap=False)
                lab.setStyleSheet(f"color: {self.ctx.muted};")
                val = plain(fmt_value(k.get("kind", "text"), item.get(k.get("key")), item), wrap=False)
                val.setObjectName(f"pg_card_{k.get('key')}")
                line.addWidget(lab)
                line.addStretch(1)
                line.addWidget(val)
                v.addLayout(line)
                if k.get("kind") == "duration" and item.get("running"):
                    self._live.append((val, k.get("key"), item))
            row = QHBoxLayout()
            for a in actions:
                text = ("Stop" if item.get("running") else "Start") if a == "timer.toggle" else ACTION_TEXT.get(a, a)
                b = QPushButton(text)
                b.setObjectName(f"pg_card_{a}")
                values = {"running": bool(item.get("running"))} if a == "timer.toggle" else None
                rid = item.get("id")
                b.clicked.connect(lambda _=False, a=a, r=rid, vals=values: self.ctx.act(a, vals, r))
                row.addWidget(b)
            row.addStretch(1)
            v.addLayout(row)
            grid.addWidget(card, i // 2, i % 2)
        self.lay.addLayout(grid)
        if self._live:
            self._tick = QTimer(self)
            self._tick.setInterval(1000)
            self._tick.timeout.connect(self._update_live)
            self._tick.start()

    def _update_live(self):
        for lab, key, item in self._live:
            lab.setText(fmt_value("duration", item.get(key), item))
