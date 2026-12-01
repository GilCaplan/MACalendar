"""The tab editor (T9e, desktop only): a tree of the tab's fields and blocks,
a properties panel for the one selected, a live preview drawn by the real
renderer, and the description as JSON. It saves through PUT /tabs/<name>;
the server validates again, as it does for any description.

Nothing here knows a block by name. The block types, and each one's
properties, are read off the schema (`playground/spec.py`): a block added
there appears here with an editor for each of its properties.
"""
from __future__ import annotations

import copy
import json
import typing

from pydantic import ValidationError
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui.playground.panel import TabPanel
from assistant.playground import spec as _spec
from assistant.playground.client import TabClient, TabError

#: block type -> its pydantic model, read off the schema's union
BLOCK_MODELS = {m.model_fields["type"].annotation.__args__[0]: m
                for m in typing.get_args(typing.get_args(_spec.Block)[0])}
#: the choices a property may take, where the schema lists them
CHOICES = {
    ("list", "source"): _spec.SOURCES, ("stat", "source"): _spec.SOURCES,
    ("form", "action"): ("rows.add", "todo.create"), ("button", "action"): ("rows.add", "todo.create"),
}
#: properties that name ONE of the tab's fields: picked from them, not typed
FIELD_REFS = ("field", "left", "right", "group_by", "sum")
BLANK = {"version": _spec.VERSION, "name": "", "label": "", "icon": "square.grid.2x2", "order": 900,
         "fields": [], "blocks": []}
_ROOT, _FIELD, _BLOCK = "tab", "field", "block"


def why(e: ValidationError) -> str:
    first = e.errors()[0]
    where = ".".join(str(x) for x in first.get("loc", ()))
    msg = str(first.get("msg", "not a valid tab")).removeprefix("Value error, ")
    return f"{where}: {msg}" if where else msg


def new_block(kind: str) -> dict:
    """A block of `kind` with what its schema requires filled with a placeholder."""
    out = {"type": kind}
    for key, f in BLOCK_MODELS[kind].model_fields.items():
        if key not in out and f.is_required():
            out[key] = CHOICES.get((kind, key), ("",))[0] or key.capitalize()
    return out


class TabEditor(QDialog):
    def __init__(self, client: TabClient, name: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tab editor")
        self.resize(1100, 700)
        self._client = client
        self._existing = bool(name)
        self.draft: dict = copy.deepcopy(BLANK)
        if name:
            try:
                self.draft = client.call("GET", f"/tabs/{name}")
            except TabError as e:
                QMessageBox.warning(self, "Tab editor", str(e))
        self._valid: dict | None = None

        root = QVBoxLayout(self)
        split = QSplitter()
        root.addWidget(split, 1)

        left = QWidget()
        lv = QVBoxLayout(left)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(lambda *_: self._show_props())
        lv.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.add_field_btn = QPushButton("Add field")
        self.add_field_btn.clicked.connect(lambda _=False: self._add_field())
        self.add_block_btn = QPushButton("Add block")
        menu = QMenu(self.add_block_btn)
        for kind in BLOCK_MODELS:
            menu.addAction(kind, lambda k=kind: self.add_block(k))
        self.add_block_btn.setMenu(menu)
        row.addWidget(self.add_field_btn)
        row.addWidget(self.add_block_btn)
        lv.addLayout(row)
        row = QHBoxLayout()
        for text, name_, slot in (("Up", "ed_up", lambda: self._move(-1)), ("Down", "ed_down", lambda: self._move(1)),
                                  ("Remove", "ed_remove", self._remove)):
            b = QPushButton(text)
            b.setObjectName(name_)
            b.clicked.connect(lambda _=False, s=slot: s())
            row.addWidget(b)
        lv.addLayout(row)
        split.addWidget(left)

        self.props = QWidget()
        self.props_form = QFormLayout(self.props)
        split.addWidget(self.props)

        self.tabs = QTabWidget()
        self.preview = TabPanel("preview", "Preview", TabClient(transport=self._preview_transport), sync=True)
        self.tabs.addTab(self.preview, "Preview")
        jw = QWidget()
        jl = QVBoxLayout(jw)
        self.json_edit = QPlainTextEdit()
        self.json_edit.setObjectName("ed_json")
        jl.addWidget(self.json_edit, 1)
        self.apply_json_btn = QPushButton("Use this JSON")
        self.apply_json_btn.clicked.connect(lambda _=False: self._apply_json())
        jl.addWidget(self.apply_json_btn)
        self.tabs.addTab(jw, "JSON")
        split.addWidget(self.tabs)
        split.setSizes([260, 320, 520])

        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("ed_status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("ed_save")
        self.save_btn.clicked.connect(lambda _=False: self.save())
        bottom.addWidget(self.save_btn)
        root.addLayout(bottom)
        self._rebuild()

    # ------------------------------------------------------------ model
    def _changed(self, *, tree: bool = False) -> None:
        """After any edit: validate, refresh the JSON and the preview."""
        try:
            self._valid = _spec.TabSpec.model_validate(self.draft).model_dump()
            self.status.setText("Ready to save.")
        except ValidationError as e:
            self._valid = None
            self.status.setText(why(e))
        self.save_btn.setEnabled(self._valid is not None)
        self.json_edit.setPlainText(json.dumps(self.draft, indent=2, ensure_ascii=False))
        if self._valid is not None:
            self.preview.reload()
        if tree:
            self._rebuild()

    def _preview_transport(self, method, path, body):
        if method == "GET" and self._valid is not None:
            return 200, {"tab": self._valid, "data": {}}
        return 400, {"error": "This is a preview: nothing here is saved."}

    def _rebuild(self, select: tuple | None = None) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        top = QTreeWidgetItem([self.draft.get("label") or "New tab"])
        top.setData(0, Qt.ItemDataRole.UserRole, (_ROOT, 0))
        self.tree.addTopLevelItem(top)
        groups = {}
        for kind, title, items in ((_FIELD, "Fields", self.draft.get("fields", [])),
                                   (_BLOCK, "Blocks", self.draft.get("blocks", []))):
            g = QTreeWidgetItem([title])
            g.setData(0, Qt.ItemDataRole.UserRole, None)
            top.addChild(g)
            groups[kind] = g
            for i, it in enumerate(items):
                text = it.get("key", "") if kind == _FIELD else self._block_title(it)
                c = QTreeWidgetItem([text or "(unnamed)"])
                c.setData(0, Qt.ItemDataRole.UserRole, (kind, i))
                g.addChild(c)
        self.tree.expandAll()
        self.tree.blockSignals(False)
        target = top
        if select and select[0] in groups and 0 <= select[1] < groups[select[0]].childCount():
            target = groups[select[0]].child(select[1])
        self.tree.setCurrentItem(target)
        self._show_props()
        self._changed()

    @staticmethod
    def _block_title(b: dict) -> str:
        detail = b.get("text") or b.get("label") or b.get("source") or b.get("action") or ""
        return f"{b.get('type', '?')}: {str(detail)[:24]}" if detail else str(b.get("type", "?"))

    def _selected(self) -> tuple | None:
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None

    # ------------------------------------------------------------ structure
    def _add_field(self) -> None:
        fields = self.draft.setdefault("fields", [])
        n = len(fields) + 1
        while any(f.get("key") == f"field_{n}" for f in fields):
            n += 1
        fields.append({"key": f"field_{n}", "label": "", "type": "text"})
        self._rebuild((_FIELD, len(fields) - 1))

    def add_block(self, kind: str) -> None:
        blocks = self.draft.setdefault("blocks", [])
        blocks.append(new_block(kind))
        self._rebuild((_BLOCK, len(blocks) - 1))

    def _list_of(self, sel) -> list | None:
        if not sel or sel[0] not in (_FIELD, _BLOCK):
            return None
        return self.draft.setdefault("fields" if sel[0] == _FIELD else "blocks", [])

    def _move(self, step: int) -> None:
        sel = self._selected()
        items = self._list_of(sel)
        if items is None:
            return
        j = sel[1] + step
        if 0 <= j < len(items):
            items[sel[1]], items[j] = items[j], items[sel[1]]
            self._rebuild((sel[0], j))

    def _remove(self) -> None:
        sel = self._selected()
        items = self._list_of(sel)
        if items is None:
            return
        items.pop(sel[1])
        self._rebuild((sel[0], min(sel[1], len(items) - 1)))

    # ------------------------------------------------------------ properties
    def _show_props(self) -> None:
        while self.props_form.rowCount():
            self.props_form.removeRow(0)
        sel = self._selected()
        if not sel:
            return
        kind, i = sel
        if kind == _ROOT:
            target = self.draft
            rows = [("name", "text"), ("label", "text"), ("icon", "text"), ("order", "int")]
        elif kind == _FIELD:
            target = self.draft["fields"][i]
            rows = [("key", "text"), ("label", "text"), ("type", _spec.FIELD_TYPES),
                    ("choices", "csv"), ("required", "bool")]
        else:
            target = self.draft["blocks"][i]
            btype = target.get("type")
            model = BLOCK_MODELS.get(btype)
            rows = [] if model is None else [(k, self._editor_kind(btype, k, f))
                                             for k, f in model.model_fields.items() if k != "type"]
            self.props_form.addRow("type", QLabel(str(btype)))
        for key, how in rows:
            w = self._prop_widget(target, key, how, lock=(kind == _ROOT and key == "name" and self._existing))
            w.setObjectName(f"prop_{key}")
            self.props_form.addRow(key, w)

    @staticmethod
    def _editor_kind(btype: str, key: str, f):
        if (btype, key) in CHOICES:
            return CHOICES[(btype, key)]
        if key in FIELD_REFS and f.annotation is str:
            return "fieldref"
        ann = f.annotation
        if typing.get_origin(ann) is typing.Literal:
            return typing.get_args(ann)
        if ann is int:
            return "int"
        if ann is bool:
            return "bool"
        if typing.get_origin(ann) is list:
            return "csv"
        if typing.get_origin(ann) is dict:
            return "json"
        if btype == "text" and key == "text":
            return "long"
        return "text"

    def _prop_widget(self, target: dict, key: str, how, *, lock: bool = False) -> QWidget:
        def put(v, tree=False):
            target[key] = v
            self._changed()
            if tree:                                   # a label shown in the tree changed
                it = self.tree.currentItem()
                sel = self._selected()
                if it is not None and sel:
                    text = (self.draft.get("label") if sel[0] == _ROOT else
                            target.get("key") if sel[0] == _FIELD else self._block_title(target))
                    it.setText(0, text or "(unnamed)")

        value = target.get(key)
        if isinstance(how, tuple):
            w = QComboBox()
            w.addItems([str(c) for c in how])
            if value in how:
                w.setCurrentIndex(how.index(value))
            elif how:
                target[key] = how[0]
            w.currentTextChanged.connect(lambda t: put(t, True))
        elif how == "fieldref":
            w = QComboBox()
            keys = [""] + [str(f.get("key", "")) for f in self.draft.get("fields", [])]
            w.addItems(keys)
            if value in keys:
                w.setCurrentIndex(keys.index(value))
            w.currentTextChanged.connect(lambda t: put(t, True))
        elif how == "bool":
            w = QCheckBox()
            w.setChecked(bool(value))
            w.toggled.connect(lambda on: put(on))
        elif how == "int":
            w = QSpinBox()
            w.setRange(0, 100000)
            w.setValue(int(value or 0))
            w.valueChanged.connect(lambda n: put(n))
        elif how == "long":
            w = QPlainTextEdit(str(value or ""))
            w.textChanged.connect(lambda: put(w.toPlainText(), True))
        elif how == "csv":
            w = QLineEdit(", ".join(str(v) for v in (value or [])))
            w.setPlaceholderText("comma, separated")
            w.textEdited.connect(lambda t: put([p.strip() for p in t.split(",") if p.strip()]))
        elif how == "json":
            w = QLineEdit(json.dumps(value or {}, ensure_ascii=False))
            w.textEdited.connect(lambda t: self._put_json(target, key, t))
        else:
            w = QLineEdit("" if value is None else str(value))
            w.textEdited.connect(lambda t: put(t, True))
        w.setEnabled(not lock)
        return w

    def _put_json(self, target: dict, key: str, text: str) -> None:
        try:
            v = json.loads(text or "{}")
        except ValueError:
            self.status.setText(f"{key}: not valid JSON yet")
            return
        target[key] = v
        self._changed()

    # ------------------------------------------------------------ JSON, save
    def _apply_json(self) -> None:
        try:
            got = json.loads(self.json_edit.toPlainText())
        except ValueError:
            self.status.setText("That is not valid JSON.")
            return
        if not isinstance(got, dict):
            self.status.setText("A tab is a JSON object.")
            return
        if self._existing:
            got["name"] = self.draft.get("name")      # a saved tab keeps its name: its records hang on it
        self.draft = got
        self._rebuild()

    def save(self) -> bool:
        if self._valid is None:
            return False
        try:
            self._client.call("PUT", f"/tabs/{self._valid['name']}", self._valid)
        except TabError as e:
            self.status.setText(str(e))
            return False
        self._existing = True
        self.status.setText("Saved.")
        self._show_props()
        return True


def open_editor(window, name: str | None = None) -> TabEditor:
    dlg = TabEditor(TabClient(getattr(window, "_config", None)), name, window)
    dlg.show()
    return dlg
