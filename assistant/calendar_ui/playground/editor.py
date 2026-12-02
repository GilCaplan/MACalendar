"""The tab editor (T9e, desktop only): a tree of the tab's fields and blocks,
a properties panel for the one selected, a live preview drawn by the real
renderer, and the description as JSON. It saves through PUT /tabs/<name>;
the server validates again, as it does for any description.

It opens any tab: a new one, one of the user's own (to change or delete), or
a built-in's shipped description, which is READ ONLY here (it is part of the
app, changed in code) but can be DUPLICATED into a tab of the user's own.

Nothing here knows a block by name. The block types, and each one's
properties, are read off the schema (`playground/spec.py`): a block added
there appears here with an editor for each of its properties.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import typing

from pydantic import BaseModel, ValidationError
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QBrush, QColor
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

logger = logging.getLogger(__name__)

#: block type -> its pydantic model, read off the schema's union
BLOCK_MODELS = {m.model_fields["type"].annotation.__args__[0]: m
                for m in typing.get_args(typing.get_args(_spec.Block)[0])}
#: the choices a property may take, where the schema lists them
CHOICES = {
    ("list", "source"): _spec.SOURCES, ("stat", "source"): _spec.SOURCES,
    ("form", "action"): _spec.ADD_ACTIONS, ("button", "action"): (*_spec.ADD_ACTIONS, *_spec.BUTTON_ACTIONS),
    ("cards", "source"): tuple(_spec.SOURCE_KEYS),
    ("apply", "source"): tuple(_spec.APPLY_SOURCES),
    ("list_editor", "source"): tuple(_spec.EDITABLE),
    ("query_table", "source"): tuple(_spec.QUERY_SOURCES),
    ("query_table", "group_by"): _spec.QUERY_SOURCES["code_files"]["dimensions"],
    ("query_table", "measure"): _spec.QUERY_SOURCES["code_files"]["measures"],
}
#: list properties whose items come from a fixed set: ticked, not typed
MULTI = {("list", "actions"): _spec.ROW_ACTIONS,
         ("cards", "actions"): tuple(a for acts in _spec.ITEM_ACTIONS.values() for a in acts),
         ("query_table", "picks"): _spec.QUERY_SOURCES["code_files"]["dimensions"],
         ("flags", "checks"): _spec.FLAG_CHECKS,
         ("cards", "sorts"): tuple(k for keys in _spec.SORTS.values() for k in keys)}
#: list properties that name keys of the block's own app source (spec.SOURCE_KEYS)
SOURCE_LISTS = {("cards", "show"), ("list_editor", "show")}
#: properties that name ONE of the tab's fields: picked from them, not typed
FIELD_REFS = ("field", "left", "right", "group_by", "sum", "date_field", "period_field")
#: list properties that name SEVERAL of the tab's fields: ticked, in the tab's order
FIELD_LISTS = ("show", "fields", "series")
BLANK = {"version": _spec.VERSION, "name": "", "label": "", "icon": "square.grid.2x2", "order": 900,
         "fields": [], "blocks": []}
_ROOT, _FIELD, _BLOCK = "tab", "field", "block"
_NEW = "(new tab)"
_BLOCK_SAID = re.compile(r"^block (\d+) \((\w+)\): (.*)$", re.S)


def _where(loc: tuple, draft: dict) -> str:
    """A pydantic location in the editor's own words: "Block 2 (list), source"."""
    parts = list(loc)
    out = []
    if len(parts) >= 2 and parts[0] in ("blocks", "fields") and isinstance(parts[1], int):
        i = parts[1]
        if parts[0] == "blocks":
            items = draft.get("blocks") or []
            kind = items[i].get("type") if i < len(items) and isinstance(items[i], dict) else ""
            out.append(f"Block {i + 1}" + (f" ({kind})" if kind else ""))
            parts = parts[3:] if len(parts) > 2 and parts[2] == kind else parts[2:]
        else:
            out.append(f"Field {i + 1}")
            parts = parts[2:]
    rest = ".".join(str(x) for x in parts if not isinstance(x, int))
    if rest:
        out.append(rest)
    return ", ".join(out)


def problems(e: ValidationError, draft: dict | None = None) -> list[tuple[tuple, str]]:
    """[(location, sentence)] per problem, in our words, never the value sent."""
    out = []
    for err in e.errors():
        loc = tuple(err.get("loc", ()))
        msg = str(err.get("msg", "not a valid tab")).removeprefix("Value error, ")
        m = _BLOCK_SAID.match(msg) if not loc else None
        if m:                                          # the schema named the block itself
            loc, msg = ("blocks", int(m.group(1)) - 1), m.group(3)
        if err.get("type") == "union_tag_invalid":
            msg = "this version of the app has no block of that type"
        elif err.get("type") == "missing":
            msg = "is needed"
        where = _where(loc, draft or {})
        out.append((loc, f"{where}: {msg}" if where else msg))
    return out


def why(e: ValidationError, draft: dict | None = None) -> str:
    found = problems(e, draft)
    more = len(found) - 1
    return found[0][1] + (f" (and {more} more)" if more > 0 else "")


def new_block(kind: str) -> dict:
    """A block of `kind` with what its schema requires filled with a placeholder."""
    out = {"type": kind}
    for key, f in BLOCK_MODELS[kind].model_fields.items():
        if key not in out and f.is_required():
            out[key] = CHOICES.get((kind, key), ("",))[0] or key.capitalize()
    return out


def copy_name(name: str, taken: set[str]) -> str:
    """A name for a duplicate: never a built-in's, never one already taken."""
    base = (name or "tab")[:25]
    for n in range(1, 1000):
        cand = f"{base}_copy" + (str(n) if n > 1 else "")
        if cand not in taken and cand not in _spec.RESERVED:
            return cand
    return "tab_copy"


class TabEditor(QDialog):
    def __init__(self, client: TabClient, name: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tab editor")
        self.resize(1180, 720)
        self._client = client
        self._existing = False
        self._builtin = False
        self.draft: dict = copy.deepcopy(BLANK)
        self._loaded: dict = copy.deepcopy(BLANK)
        self._valid: dict | None = None
        self._preview_data: dict = {}
        self._listed: list[dict] = []
        #: the confirmation box on screen, if any (tests answer it with a click)
        self.confirm_box: QMessageBox | None = None

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Tab"))
        self.open_box = QComboBox()
        self.open_box.setObjectName("ed_open")
        self.open_box.setMinimumWidth(240)
        self.open_box.activated.connect(lambda i: self._open_index(i))
        top.addWidget(self.open_box)
        self.duplicate_btn = QPushButton("Duplicate")
        self.duplicate_btn.setObjectName("ed_duplicate")
        self.duplicate_btn.setToolTip("A copy of this tab, as a new tab of your own")
        self.duplicate_btn.clicked.connect(lambda _=False: self.duplicate())
        top.addWidget(self.duplicate_btn)
        self.delete_btn = QPushButton("Delete tab")
        self.delete_btn.setObjectName("ed_delete")
        self.delete_btn.clicked.connect(lambda _=False: self.delete())
        top.addWidget(self.delete_btn)
        top.addStretch(1)
        self.readonly_note = QLabel("A built-in tab ships with the app: duplicate it to make your own.")
        self.readonly_note.setObjectName("ed_readonly")
        self.readonly_note.hide()
        top.addWidget(self.readonly_note)
        root.addLayout(top)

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
        self.add_field_btn.setObjectName("ed_add_field")
        self.add_field_btn.clicked.connect(lambda _=False: self._add_field())
        self.add_block_btn = QPushButton("Add block")
        self.add_block_btn.setObjectName("ed_add_block")
        menu = QMenu(self.add_block_btn)
        for kind in BLOCK_MODELS:
            menu.addAction(kind, lambda k=kind: self.add_block(k))
        self.add_block_btn.setMenu(menu)
        row.addWidget(self.add_field_btn)
        row.addWidget(self.add_block_btn)
        lv.addLayout(row)
        row = QHBoxLayout()
        self._structure = [self.add_field_btn, self.add_block_btn]
        for text, name_, slot in (("Up", "ed_up", lambda: self._move(-1)), ("Down", "ed_down", lambda: self._move(1)),
                                  ("Remove", "ed_remove", self._remove)):
            b = QPushButton(text)
            b.setObjectName(name_)
            b.clicked.connect(lambda _=False, s=slot: s())
            row.addWidget(b)
            self._structure.append(b)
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
        self.apply_json_btn.setObjectName("ed_apply_json")
        self.apply_json_btn.clicked.connect(lambda _=False: self._apply_json())
        jl.addWidget(self.apply_json_btn)
        self.tabs.addTab(jw, "JSON")
        split.addWidget(self.tabs)
        split.setSizes([260, 340, 560])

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

        # The preview's DATA (what each block reads) comes from the server a
        # moment after the last edit, not on every key; the drawing itself is
        # immediate, over the last data read.
        self._fetch_timer = QTimer(self)
        self._fetch_timer.setSingleShot(True)
        self._fetch_timer.setInterval(250)
        self._fetch_timer.timeout.connect(self.refresh_preview_data)

        self._fill_open_box()
        if name:
            self.open_tab(name)
        else:
            self._set_draft(copy.deepcopy(BLANK), existing=False, builtin=False)

    # ------------------------------------------------------------ which tab
    def _fill_open_box(self, select: str | None = None) -> None:
        try:
            self._listed = self._client.tabs(builtin=True)
        except TabError:
            self._listed = []
        except Exception:                      # noqa: BLE001 - the editor still opens, on a new tab
            logger.exception("the tab list could not be read")
            self._listed = []
        self.open_box.blockSignals(True)
        self.open_box.clear()
        self.open_box.addItem(_NEW, None)
        for t in self._listed:
            label = str(t.get("label") or t.get("name"))
            self.open_box.addItem(f"{label} (built-in)" if t.get("builtin") else label, t.get("name"))
        i = self.open_box.findData(select) if select else 0
        self.open_box.setCurrentIndex(max(i, 0))
        self.open_box.blockSignals(False)

    def _open_index(self, i: int) -> None:
        name = self.open_box.itemData(i)
        if not self._may_discard():
            self.open_box.blockSignals(True)
            self.open_box.setCurrentIndex(max(self.open_box.findData(self.draft.get("name") or None), 0))
            self.open_box.blockSignals(False)
            return
        if name is None:
            self._set_draft(copy.deepcopy(BLANK), existing=False, builtin=False)
        else:
            self.open_tab(name)

    def open_tab(self, name: str) -> None:
        """Load a tab: a built-in's shipped description (read only) or the user's own."""
        listed = next((t for t in self._listed if t.get("name") == name), None)
        if listed is not None and listed.get("builtin"):
            d = {k: v for k, v in listed.items() if k != "builtin"}
            self._set_draft(d, existing=True, builtin=True)
        else:
            try:
                d = self._client.call("GET", f"/tabs/{name}")
            except TabError as e:
                self.status.setText(str(e))
                return
            self._set_draft(d, existing=True, builtin=False)
        i = self.open_box.findData(name)
        if i >= 0:
            self.open_box.setCurrentIndex(i)

    def _set_draft(self, draft: dict, *, existing: bool, builtin: bool) -> None:
        self.draft = draft
        self._loaded = copy.deepcopy(draft)
        self._existing, self._builtin = existing, builtin
        self._preview_data = {}
        self.readonly_note.setVisible(builtin)
        for b in self._structure:
            b.setEnabled(not builtin)
        self.json_edit.setReadOnly(builtin)
        self.apply_json_btn.setEnabled(not builtin)
        self.duplicate_btn.setEnabled(existing)
        self.delete_btn.setEnabled(existing and not builtin)
        self._rebuild()
        self.refresh_preview_data()

    def dirty(self) -> bool:
        return not self._builtin and self.draft != self._loaded

    def _may_discard(self) -> bool:
        if not self.dirty():
            return True
        return self._confirm("Discard changes", "This tab has changes that are not saved. Discard them?")

    def _confirm(self, title: str, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setTextFormat(Qt.TextFormat.PlainText)
        self.confirm_box = box
        try:
            return box.exec() == QMessageBox.StandardButton.Yes
        finally:
            self.confirm_box = None

    def duplicate(self) -> None:
        """This tab, as a NEW tab of the user's own: a fresh name, the same
        fields and blocks. Records are not copied: they belong to the original."""
        if not self._existing:
            return
        taken = {str(t.get("name")) for t in self._listed}
        d = copy.deepcopy(self.draft)
        d.pop("builtin", None)
        d["name"] = copy_name(str(d.get("name") or ""), taken)
        d["label"] = (str(d.get("label") or "Tab")[:23] + " (copy)")
        self.open_box.setCurrentIndex(0)
        self._set_draft(d, existing=False, builtin=False)
        self._loaded = {}                              # a duplicate is unsaved until saved
        self._changed()

    def delete(self) -> bool:
        """Delete this tab and every record it kept, after a confirmation."""
        if not self._existing or self._builtin:
            return False
        name = str(self._loaded.get("name") or "")
        label = str(self._loaded.get("label") or name)
        if not self._confirm("Delete tab", f"Delete the tab “{label}” and every record in it? "
                                           "This cannot be undone."):
            return False
        try:
            self._client.call("DELETE", f"/tabs/{name}")
        except TabError as e:
            self.status.setText(str(e))
            return False
        self._fill_open_box()
        self._set_draft(copy.deepcopy(BLANK), existing=False, builtin=False)
        self.status.setText("Deleted.")
        return True

    # ------------------------------------------------------------ model
    def _validate(self) -> list[tuple[tuple, str]]:
        try:
            ctx = {"builtin": True} if self._builtin else None
            self._valid = _spec.TabSpec.model_validate(self.draft, context=ctx).model_dump()
            return []
        except ValidationError as e:
            self._valid = None
            return problems(e, self.draft)

    def _changed(self, *, tree: bool = False) -> None:
        """After any edit: validate, refresh the JSON and the preview."""
        found = self._validate()
        if self._builtin:
            self.status.setText("Read only.")
        elif found:
            more = len(found) - 1
            self.status.setText(found[0][1] + (f" (and {more} more)" if more > 0 else ""))
        else:
            self.status.setText("Ready to save." if self.dirty() or not self._existing else "Saved.")
        self.save_btn.setEnabled(self._valid is not None and not self._builtin)
        self._mark_problems(found)
        self.json_edit.setPlainText(json.dumps(self.draft, indent=2, ensure_ascii=False))
        if self._valid is not None:
            self.preview.reload()
            self._fetch_timer.start()
        if tree:
            self._rebuild()

    def _mark_problems(self, found) -> None:
        """A tree row with a problem is drawn red, the problem as its tooltip."""
        bad: dict[tuple, str] = {}
        for loc, sentence in found:
            if len(loc) >= 2 and loc[0] in ("blocks", "fields") and isinstance(loc[1], int):
                bad.setdefault((_BLOCK if loc[0] == "blocks" else _FIELD, loc[1]), sentence)
            else:
                bad.setdefault((_ROOT, 0), sentence)
        it = self.tree.topLevelItem(0)
        stack = [it] if it is not None else []
        red = QBrush(QColor("#c0392b"))
        while stack:
            node = stack.pop()
            sel = node.data(0, Qt.ItemDataRole.UserRole)
            msg = bad.get(tuple(sel)) if sel else None
            node.setForeground(0, red if msg else QBrush())
            node.setToolTip(0, msg or "")
            stack.extend(node.child(i) for i in range(node.childCount()))

    def problem_rows(self) -> dict[str, str]:
        """Tree text -> its problem, for every row drawn red."""
        out = {}
        it = self.tree.topLevelItem(0)
        stack = [it] if it is not None else []
        while stack:
            node = stack.pop()
            if node.toolTip(0):
                out[node.text(0)] = node.toolTip(0)
            stack.extend(node.child(i) for i in range(node.childCount()))
        return out

    def refresh_preview_data(self) -> None:
        """What each block of the draft would read, from the server
        (POST /tabs/preview, read only). Away: the drawing keeps empty data."""
        if self._valid is None:
            return
        try:
            got = self._client.call("POST", "/tabs/preview", self._valid)
        except TabError:
            return
        except Exception:                      # noqa: BLE001 - a preview without data, never a crash
            logger.exception("the preview could not be read")
            return
        self._preview_data = got.get("data") or {}
        self.preview.reload()

    def _preview_transport(self, method, path, body):
        if method == "GET" and self._valid is not None:
            return 200, {"tab": self._valid, "data": self._preview_data}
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
                it = it if isinstance(it, dict) else {}
                text = self._field_title(it) if kind == _FIELD else self._block_title(it)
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
    def _field_title(f: dict) -> str:
        return f"{f.get('key', '')}: {f.get('type', 'text')}" if f.get("key") else ""

    @staticmethod
    def _block_title(b: dict) -> str:
        detail = b.get("text") or b.get("label") or b.get("source") or b.get("action") or ""
        return f"{b.get('type', '?')}: {str(detail)[:24]}" if detail else str(b.get("type", "?"))

    def _selected(self) -> tuple | None:
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None

    # ------------------------------------------------------------ structure
    def _add_field(self) -> None:
        if self._builtin:
            return
        fields = self.draft.setdefault("fields", [])
        n = len(fields) + 1
        while any(f.get("key") == f"field_{n}" for f in fields):
            n += 1
        fields.append({"key": f"field_{n}", "label": "", "type": "text"})
        self._rebuild((_FIELD, len(fields) - 1))

    def add_block(self, kind: str) -> None:
        if self._builtin:
            return
        blocks = self.draft.setdefault("blocks", [])
        blocks.append(new_block(kind))
        self._rebuild((_BLOCK, len(blocks) - 1))

    def _list_of(self, sel) -> list | None:
        if self._builtin or not sel or sel[0] not in (_FIELD, _BLOCK):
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
        gone = items.pop(sel[1])
        if sel[0] == _FIELD and isinstance(gone, dict):
            self._forget_field(str(gone.get("key") or ""))
        self._rebuild((sel[0], min(sel[1], len(items) - 1)))

    def _forget_field(self, key: str) -> None:
        """A removed field leaves the lists of fields that named it, so a
        block is never left pointing at a field that is gone."""
        for b in self.draft.get("blocks", []):
            for prop in FIELD_LISTS:
                if isinstance(b.get(prop), list) and key in b[prop]:
                    b[prop] = [k for k in b[prop] if k != key]
            if isinstance(b.get("values"), dict):
                b["values"].pop(key, None)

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
            rows = [("name", "text"), ("label", "text"), ("icon", "text"), ("order", "int"), ("settings", "values")]
        elif kind == _FIELD:
            target = self.draft["fields"][i]
            rows = [("key", "text"), ("label", "text"), ("type", _spec.FIELD_TYPES)]
            if target.get("type") == "choice":
                rows.append(("choices", "lines"))
            rows.append(("required", "bool"))
        else:
            target = self.draft["blocks"][i]
            btype = target.get("type")
            model = BLOCK_MODELS.get(btype)
            rows = [] if model is None else [(k, self._editor_kind(btype, k, f))
                                             for k, f in model.model_fields.items() if k != "type"]
            self.props_form.addRow("type", QLabel(str(btype)))
        for key, how in rows:
            lock = self._builtin or (kind == _ROOT and key == "name" and self._existing)
            w = self._prop_widget(target, key, how, lock=lock)
            w.setObjectName(f"prop_{key}")
            self.props_form.addRow(key, w)

    @staticmethod
    def _editor_kind(btype: str, key: str, f):
        if (btype, key) in CHOICES:
            return CHOICES[(btype, key)]
        if (btype, key) in MULTI:
            return ("multi", MULTI[(btype, key)])
        if (btype, key) in SOURCE_LISTS:
            return "sourcekeys"
        if key in ("set", "rows_set"):
            return "setref"
        args = typing.get_args(f.annotation)
        if typing.get_origin(f.annotation) is list and args and isinstance(args[0], type) \
                and issubclass(args[0], BaseModel):
            return "jsonlist"
        if key in FIELD_REFS and f.annotation is str:
            return "fieldref"
        ann = f.annotation
        if key in FIELD_LISTS and typing.get_origin(ann) is list:
            return "fieldlist"
        if typing.get_origin(ann) is typing.Literal:
            return typing.get_args(ann)
        if ann is int:
            return "int"
        if ann is bool:
            return "bool"
        if typing.get_origin(ann) is list:
            return "csv"
        if typing.get_origin(ann) is dict:
            return "values"
        if btype == "text" and key == "text":
            return "long"
        return "text"

    def _prop_widget(self, target: dict, key: str, how, *, lock: bool = False) -> QWidget:
        def put(v, tree=False, props=False):
            target[key] = v
            self._changed()
            if tree:                                   # a label shown in the tree changed
                it = self.tree.currentItem()
                sel = self._selected()
                if it is not None and sel:
                    text = (self.draft.get("label") if sel[0] == _ROOT else
                            self._field_title(target) if sel[0] == _FIELD else self._block_title(target))
                    it.setText(0, text or "(unnamed)")
            if props:                                  # which properties apply changed
                QTimer.singleShot(0, self._show_props)

        value = target.get(key)
        if isinstance(how, tuple) and how and how[0] == "multi":
            w = self._ticks(list(how[1]), value or [], lambda picked: put(picked))
        elif isinstance(how, tuple):
            w = QComboBox()
            w.addItems([str(c) for c in how])
            if value in how:
                w.setCurrentIndex(how.index(value))
            elif how:
                target[key] = how[0]
            w.currentTextChanged.connect(lambda t: put(t, True, key in ("type", "source")))
        elif how == "setref":
            w = QComboBox()
            names = [""] + [str(n) for n in (self.draft.get("sets") or {})]
            w.addItems(names)
            if value in names:
                w.setCurrentIndex(names.index(value))
            w.setToolTip("Which record set this block reads and writes (empty: the tab's fields)")
            w.currentTextChanged.connect(lambda t: put(t, True, True))
        elif how == "fieldref":
            w = QComboBox()
            keys = [""] + [str(f.get("key", "")) for f in self._fields_for(target)]
            w.addItems(keys)
            if value in keys:
                w.setCurrentIndex(keys.index(value))
            w.currentTextChanged.connect(lambda t: put(t, True))
        elif how == "sourcekeys":
            src = str(target.get("source"))
            keys = (list(_spec.EDITABLE.get(src, {}).get("keys", {})) if target.get("type") == "list_editor"
                    else [k for k in _spec.SOURCE_KEYS.get(src, {}) if k != "title"])
            w = self._ticks(keys, value or [], lambda picked: put(picked))
            w.setToolTip("None ticked: every one")
        elif how == "fieldlist":
            keys = [str(f.get("key", "")) for f in self._fields_for(target)]
            w = self._ticks(keys, value or [], lambda picked: put(picked))
            w.setToolTip("None ticked: every field")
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
        elif how == "lines":
            w = QPlainTextEdit("\n".join(str(v) for v in (value or [])))
            w.setPlaceholderText("one choice a line")
            w.setFixedHeight(90)
            w.textChanged.connect(lambda: put([p.strip() for p in w.toPlainText().split("\n") if p.strip()]))
        elif how == "csv":
            w = QLineEdit(", ".join(str(v) for v in (value or [])))
            w.setPlaceholderText("comma, separated")
            w.textEdited.connect(lambda t: put([p.strip() for p in t.split(",") if p.strip()]))
        elif how == "jsonlist":
            w = QLineEdit(json.dumps(value or [], ensure_ascii=False))
            w.setPlaceholderText('[{"key": "...", ...}]')
            w.textEdited.connect(lambda t: self._put_json(target, key, t, kind=list))
        elif how == "values":
            w = QLineEdit(json.dumps(value or {}, ensure_ascii=False))
            w.setPlaceholderText('{"field": "value"}')
            w.textEdited.connect(lambda t: self._put_json(target, key, t))
        else:
            w = QLineEdit("" if value is None else str(value))
            w.textEdited.connect(lambda t: put(t, True))
        w.setEnabled(not lock)
        return w

    def _fields_for(self, block: dict) -> list:
        """The fields a block's own record set has (the tab's, or one of `sets`)."""
        rs = str(block.get("set") or "")
        fields = (self.draft.get("sets") or {}).get(rs, []) if rs else self.draft.get("fields", [])
        return [f for f in fields if isinstance(f, dict)]

    @staticmethod
    def _ticks(options: list[str], picked: list, on_change) -> QWidget:
        """One checkbox per option; the result keeps the options' own order."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        checks = []

        def changed():
            on_change([o for o, c in zip(options, checks) if c.isChecked()])
        for o in options:
            c = QCheckBox(o)
            c.setObjectName(f"tick_{o}")
            c.setChecked(o in picked)
            c.toggled.connect(lambda _on: changed())
            lay.addWidget(c)
            checks.append(c)
        if not options:
            lay.addWidget(QLabel("(add a field first)"))
        return box

    def _put_json(self, target: dict, key: str, text: str, kind: type = dict) -> None:
        try:
            v = json.loads(text or ("{}" if kind is dict else "[]"))
        except ValueError:
            self.status.setText(f"{key}: not valid JSON yet")
            return
        if not isinstance(v, kind):
            self.status.setText(f'{key}: an object, like {{"field": "value"}}' if kind is dict
                                else f"{key}: a list, like [...]")
            return
        target[key] = v
        self._changed()

    # ------------------------------------------------------------ JSON, save
    def _apply_json(self) -> None:
        if self._builtin:
            return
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
        if self._valid is None or self._builtin:
            return False
        name = self._valid["name"]
        if not self._existing and any(t.get("name") == name for t in self._listed):
            self.status.setText("A tab with that name already exists: pick another name.")
            return False
        try:
            self._client.call("PUT", f"/tabs/{name}", self._valid)
        except TabError as e:
            self.status.setText(str(e))
            return False
        self._existing = True
        self.draft = copy.deepcopy(self._valid)
        self._loaded = copy.deepcopy(self._valid)
        self.duplicate_btn.setEnabled(True)
        self.delete_btn.setEnabled(True)
        self._fill_open_box(select=name)
        self._rebuild()
        self.status.setText("Saved.")
        return True

    def closeEvent(self, event) -> None:   # noqa: N802 - Qt's name
        if self._may_discard():
            event.accept()
        else:
            event.ignore()


def open_editor(window, name: str | None = None) -> TabEditor:
    dlg = TabEditor(TabClient(getattr(window, "_config", None)), name, window)
    dlg.show()
    return dlg
