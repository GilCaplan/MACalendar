"""Saved plans on the Mac: make, edit, import and apply them (local plan T17).

The same store and engine as the server (`assistant/plans/`): the plan list,
an editor (name, kind, span, where its cycle starts, repeat, the items), JSON
in and out, and applying with a preview first. Plain widgets only, so the
screen can become a playground tab later without being rewritten. Every
text a plan carries is shown as plain text.
"""
from __future__ import annotations

import datetime
import json

from pydantic import ValidationError
from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from assistant.plans import apply as plan_apply
from assistant.plans import capture as plan_capture
from assistant.plans.model import WEEKDAYS, SavedPlan

COLUMNS = ("Day", "Start", "End", "Title", "Category", "To-do")
WEEKDAY_NAMES = {"sun": "Sunday", "mon": "Monday", "tue": "Tuesday", "wed": "Wednesday",
                 "thu": "Thursday", "fri": "Friday", "sat": "Saturday"}


def _why(e: ValidationError) -> str:
    first = e.errors()[0]
    where = ".".join(str(x) for x in first.get("loc", ()) if not isinstance(x, int))
    msg = str(first.get("msg", "not a valid plan")).removeprefix("Value error, ")
    return f"{where}: {msg}" if where else msg


def _cell(text) -> QTableWidgetItem:
    return QTableWidgetItem("" if text is None else str(text))


class PlansDialog(QDialog):
    def __init__(self, db, parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._plan_id: str | None = None
        self.setWindowTitle("Saved plans")
        self.resize(980, 640)

        root = QHBoxLayout(self)
        # -- the list ------------------------------------------------------------
        left = QVBoxLayout()
        self.plans_list = QListWidget()
        self.plans_list.setObjectName("plans_list")
        self.plans_list.currentItemChanged.connect(lambda cur, _prev: self._open(cur))
        left.addWidget(self.plans_list)
        row = QHBoxLayout()
        for name, words, fn in (("plans_new", "New", self._new),
                                ("plans_capture", "From the calendar", self._from_calendar),
                                ("plans_import", "Import JSON…", self._import),
                                ("plans_delete", "Delete", self._delete)):
            b = QPushButton(words)
            b.setObjectName(name)
            b.clicked.connect(lambda _c=False, f=fn: f())
            row.addWidget(b)
        left.addLayout(row)
        root.addLayout(left, 1)

        # -- the editor ----------------------------------------------------------
        right = QVBoxLayout()
        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("plan_name")
        self.kind_edit = QLineEdit()
        self.kind_edit.setPlaceholderText("workout, meals, festival … any word")
        self.span_combo = QComboBox()
        self.span_combo.setObjectName("plan_span")
        for key, words in (("week", "A week"), ("month", "A month"), ("days", "A number of days")):
            self.span_combo.addItem(words, key)
        self.span_combo.currentIndexChanged.connect(lambda _i: self._span_changed())
        self.anchor_week = QComboBox()
        for w in WEEKDAYS:
            self.anchor_week.addItem(WEEKDAY_NAMES[w], w)
        self.anchor_month = QSpinBox()
        self.anchor_month.setRange(1, 31)
        self.span_days = QSpinBox()
        self.span_days.setRange(1, 366)
        self.span_days.setValue(7)
        self.repeat_spin = QSpinBox()
        self.repeat_spin.setObjectName("plan_repeat")
        self.repeat_spin.setRange(1, 52)
        anchor_row = QHBoxLayout()
        anchor_row.addWidget(self.anchor_week)
        anchor_row.addWidget(self.anchor_month)
        anchor_row.addWidget(self.span_days)
        anchor_host = QWidget()
        anchor_host.setLayout(anchor_row)
        form.addRow("Name:", self.name_edit)
        form.addRow("Kind:", self.kind_edit)
        form.addRow("Covers:", self.span_combo)
        self.anchor_label = QLabel("Starts on:")
        form.addRow(self.anchor_label, anchor_host)
        form.addRow("Each use fills:", self.repeat_spin)
        self.capture_note = QLabel()
        self.capture_note.setObjectName("plan_capture_note")
        self.capture_note.setWordWrap(True)
        self.capture_note.setVisible(False)
        right.addWidget(self.capture_note)
        right.addLayout(form)

        self.items_table = QTableWidget(0, len(COLUMNS))
        self.items_table.setObjectName("plan_items")
        self.items_table.setHorizontalHeaderLabels(COLUMNS)
        self.items_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        right.addWidget(self.items_table, 1)
        items_row = QHBoxLayout()
        for name, words, fn in (("plan_add_item", "Add item", self._add_item),
                                ("plan_remove_item", "Remove item", self._remove_item)):
            b = QPushButton(words)
            b.setObjectName(name)
            b.clicked.connect(lambda _c=False, f=fn: f())
            items_row.addWidget(b)
        items_row.addStretch()
        # Shown only when the plan is applied to the current week/month (Gil).
        self.also_current_cb = QCheckBox("Also change the current week/month")
        self.also_current_cb.setObjectName("plan_also_current")
        self.also_current_cb.setVisible(False)
        items_row.addWidget(self.also_current_cb)
        save = QPushButton("Save")
        save.setObjectName("plan_save")
        save.clicked.connect(lambda _c=False: self._save())
        items_row.addWidget(save)
        export = QPushButton("Export JSON")
        export.setObjectName("plan_export")
        export.clicked.connect(lambda _c=False: self._export())
        items_row.addWidget(export)
        right.addLayout(items_row)

        # -- applying ------------------------------------------------------------
        apply_row = QHBoxLayout()
        apply_row.addWidget(QLabel("Put it on the calendar from:"))
        self.start_edit = QDateEdit(QDate.currentDate())
        self.start_edit.setObjectName("plan_start")
        self.start_edit.setCalendarPopup(True)
        apply_row.addWidget(self.start_edit)
        prev_btn = QPushButton("Preview")
        prev_btn.setObjectName("plan_preview")
        prev_btn.clicked.connect(lambda _c=False: self._preview())
        apply_row.addWidget(prev_btn)
        apply_btn = QPushButton("Apply")
        apply_btn.setObjectName("plan_apply")
        apply_btn.clicked.connect(lambda _c=False: self._apply())
        apply_row.addWidget(apply_btn)
        apply_row.addStretch()
        right.addLayout(apply_row)
        self.preview_list = QListWidget()
        self.preview_list.setObjectName("plan_preview_list")
        self.preview_list.setMaximumHeight(130)
        right.addWidget(self.preview_list)
        uses_row = QHBoxLayout()
        uses_row.addWidget(QLabel("Applied:"))
        self.uses_list = QListWidget()
        self.uses_list.setObjectName("plan_uses")
        self.uses_list.setMaximumHeight(80)
        uses_row.addWidget(self.uses_list, 1)
        remove_use = QPushButton("Take off the calendar")
        remove_use.setObjectName("plan_remove_use")
        remove_use.clicked.connect(lambda _c=False: self._remove_use())
        uses_row.addWidget(remove_use)
        right.addLayout(uses_row)
        root.addLayout(right, 3)

        self._span_changed()
        self._reload()

    # -- the list ----------------------------------------------------------------
    def _reload(self, select: str | None = None) -> None:
        self.plans_list.blockSignals(True)
        self.plans_list.clear()
        for p in self._db.plans():
            it = QListWidgetItem(p["name"] + (f"  ({p['kind']})" if p.get("kind") else ""))
            it.setData(Qt.ItemDataRole.UserRole, p["id"])
            self.plans_list.addItem(it)
            if p["id"] == (select or self._plan_id):
                self.plans_list.setCurrentItem(it)
        self.plans_list.blockSignals(False)
        if self.plans_list.currentItem() is None:
            self._new()
        else:
            self._open(self.plans_list.currentItem())
        self._reload_uses()

    def _reload_uses(self) -> None:
        self.uses_list.clear()
        for a in self._db.plan_applications():
            if self._plan_id and a["plan_id"] != self._plan_id:
                continue
            it = QListWidgetItem(f"{a['plan_name']} from {a['start_date']} · {a['events']} events")
            it.setData(Qt.ItemDataRole.UserRole, a["id"])
            self.uses_list.addItem(it)

    def _open(self, item) -> None:
        if item is None:
            return
        plan = self._db.plan(item.data(Qt.ItemDataRole.UserRole))
        if plan:
            self._fill(plan)

    def _fill(self, plan: dict) -> None:
        self.capture_note.setVisible(False)
        self._plan_id = plan.get("id")
        self.name_edit.setText(plan.get("name", ""))
        self.kind_edit.setText(plan.get("kind", ""))
        self.span_combo.setCurrentIndex(max(0, self.span_combo.findData(plan.get("span", "week"))))
        if plan.get("span") == "week":
            self.anchor_week.setCurrentIndex(max(0, self.anchor_week.findData(plan.get("anchor") or "sun")))
        elif plan.get("span") == "month":
            self.anchor_month.setValue(int(plan.get("anchor") or 1))
        self.span_days.setValue(int(plan.get("span_days") or 7))
        self.repeat_spin.setValue(int(plan.get("repeat") or 1))
        self.items_table.setRowCount(0)
        for it in plan.get("items", []):
            self._add_item(it)
        cur = plan_apply.current_use(self._db, plan) if self._plan_id else None
        self.also_current_cb.setChecked(False)
        self.also_current_cb.setVisible(cur is not None)
        self._reload_uses()

    def _new(self) -> None:
        self._fill({"name": "", "span": "week", "items": [], "repeat": 1})
        self.plans_list.clearSelection()

    def _from_calendar(self, around: datetime.date | None = None) -> None:
        """"Save this week as a plan": the events of the current week (or
        month, or N days — whatever the editor's span and start say) as a NEW,
        unsaved plan in the editor, to name, trim and save."""
        shape = self._plan_dict()
        try:
            got = plan_capture.from_calendar(
                self._db, span=shape["span"], anchor=shape["anchor"],
                around=around or datetime.date.today(), span_days=shape["span_days"],
                name=self.name_edit.text().strip() if not self._plan_id else "",
                kind=self.kind_edit.text())
        except ValidationError as e:
            QMessageBox.warning(self, "Nothing taken", _why(e))
            return
        self._fill({**got["plan"], "id": None})
        self.plans_list.clearSelection()
        lines = [f"{len(got['plan']['items'])} events from {got['first']} to {got['last']}. "
                 "Name it and press Save; nothing is saved until you do."]
        if got["skipped"]:
            lines.append("Left out:\n" + "\n".join(got["skipped"][:12]))
        self.capture_note.setText("\n".join(lines))
        self.capture_note.setVisible(True)

    def _span_changed(self) -> None:
        span = self.span_combo.currentData()
        self.anchor_week.setVisible(span == "week")
        self.anchor_month.setVisible(span == "month")
        self.span_days.setVisible(span == "days")
        self.anchor_label.setText("Starts on:" if span != "days" else "Days:")

    # -- items -------------------------------------------------------------------
    def _add_item(self, it: dict | None = None) -> None:
        it = it or {"day": "sun" if self.span_combo.currentData() == "week" else 1, "title": ""}
        r = self.items_table.rowCount()
        self.items_table.insertRow(r)
        day = it.get("day")
        self.items_table.setItem(r, 0, _cell(WEEKDAY_NAMES.get(day, day) if isinstance(day, str) else day))
        self.items_table.setItem(r, 1, _cell(it.get("start")))
        end = it.get("end") or ""
        if not end and it.get("minutes") and it.get("start"):
            end = plan_apply._end(it)
        self.items_table.setItem(r, 2, _cell(end))
        self.items_table.setItem(r, 3, _cell(it.get("title")))
        self.items_table.setItem(r, 4, _cell(it.get("category")))
        todo = QTableWidgetItem()
        todo.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        todo.setCheckState(Qt.CheckState.Checked if it.get("also_todo") else Qt.CheckState.Unchecked)
        self.items_table.setItem(r, 5, todo)

    def _remove_item(self) -> None:
        r = self.items_table.currentRow()
        if r >= 0:
            self.items_table.removeRow(r)

    def _items(self) -> list[dict]:
        out = []
        for r in range(self.items_table.rowCount()):
            def txt(c, r=r):
                cell = self.items_table.item(r, c)
                return cell.text().strip() if cell else ""
            day = txt(0)
            out.append({"day": int(day) if day.lstrip("-").isdigit() else day,
                        "start": txt(1) or None, "end": txt(2) or None, "title": txt(3),
                        "category": txt(4),
                        "also_todo": bool(self.items_table.item(r, 5)
                                          and self.items_table.item(r, 5).checkState() == Qt.CheckState.Checked)})
        return out

    def _plan_dict(self) -> dict:
        span = self.span_combo.currentData()
        return {"id": self._plan_id, "name": self.name_edit.text(), "kind": self.kind_edit.text(),
                "span": span, "span_days": self.span_days.value() if span == "days" else None,
                "anchor": (self.anchor_week.currentData() if span == "week"
                           else self.anchor_month.value() if span == "month" else None),
                "repeat": self.repeat_spin.value(), "items": self._items()}

    # -- save, import, export -------------------------------------------------------
    def _save(self) -> dict | None:
        try:
            plan = SavedPlan.model_validate(self._plan_dict())
        except ValidationError as e:
            QMessageBox.warning(self, "Not saved", _why(e))
            return None
        saved = self._db.save_plan(plan)
        if self.also_current_cb.isVisible() and self.also_current_cb.isChecked():
            plan_apply.redo_current(self._db, saved)
        self._plan_id = saved["id"]
        self._reload(select=saved["id"])
        return saved

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import a plan", "", "JSON (*.json)")
        text = ""
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read(1_000_000)
            except OSError as e:
                QMessageBox.warning(self, "Not imported", f"The file could not be read ({e.strerror}).")
                return
        else:
            text, ok = QInputDialog.getMultiLineText(self, "Import a plan", "Paste the plan's JSON:")
            if not ok or not text.strip():
                return
        try:
            data = json.loads(text)
            plan = SavedPlan.model_validate({**(data if isinstance(data, dict) else {}), "id": None})
        except ValueError as e:
            QMessageBox.warning(self, "Not imported",
                                _why(e) if isinstance(e, ValidationError) else "That is not JSON.")
            return
        saved = self._db.save_plan(plan)
        self._reload(select=saved["id"])

    def export_json(self) -> str:
        plan = self._db.plan(self._plan_id) if self._plan_id else None
        if not plan:
            return ""
        return json.dumps({k: v for k, v in plan.items() if k not in ("id", "created_at", "updated_at")},
                          ensure_ascii=False, indent=2)

    def _export(self) -> None:
        text = self.export_json()
        if not text:
            QMessageBox.information(self, "Export", "Save the plan first.")
            return
        QApplication.clipboard().setText(text)
        path, _ = QFileDialog.getSaveFileName(self, "Export the plan", f"{self.name_edit.text() or 'plan'}.json",
                                              "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)

    def _delete(self) -> None:
        if not self._plan_id:
            return
        if QMessageBox.question(self, "Delete plan", "Delete this plan? Events it already made stay."
                                ) != QMessageBox.StandardButton.Yes:
            return
        self._db.delete_plan(self._plan_id)
        self._plan_id = None
        self._reload()

    # -- applying ----------------------------------------------------------------
    def _start(self) -> datetime.date:
        return self.start_edit.date().toPyDate()

    def _preview(self) -> None:
        saved = self._save() if not self._plan_id else self._db.plan(self._plan_id)
        if not saved:
            return
        got = plan_apply.preview(self._db, saved, self._start(), saved.get("repeat") or 1)
        self.preview_list.clear()
        self.preview_list.addItem(f"Starts {got['starts']}")
        for i in got["items"]:
            when = f"{i['date']} {i['start']}–{i['end']}" if i["start"] else f"{i['date']} all day"
            clash = f"   overlaps: {', '.join(i['clashes'])}" if i["clashes"] else ""
            self.preview_list.addItem(f"{when}  {i['title']}{clash}")
        for s in got["skipped"]:
            self.preview_list.addItem(f"skipped: {s}")

    def _apply(self) -> None:
        saved = self._db.plan(self._plan_id) if self._plan_id else self._save()
        if not saved:
            return
        got = plan_apply.apply(self._db, saved, self._start(), saved.get("repeat") or 1)
        self.preview_list.clear()
        self.preview_list.addItem(f"Added {got['events']} events from {got['starts']}.")
        self._reload_uses()
        if self.parent() is not None and hasattr(self.parent(), "refresh_calendar"):
            self.parent().refresh_calendar()

    def _remove_use(self) -> None:
        it = self.uses_list.currentItem()
        if it is None:
            return
        n = plan_apply.remove(self._db, it.data(Qt.ItemDataRole.UserRole))
        self.preview_list.clear()
        self.preview_list.addItem(f"Took {n} events off the calendar.")
        self._reload_uses()
        if self.parent() is not None and hasattr(self.parent(), "refresh_calendar"):
            self.parent().refresh_calendar()


def open_plans(window) -> None:
    PlansDialog(window._db, window).exec()
