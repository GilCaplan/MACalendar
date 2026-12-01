"""TodoView — Apple Reminders-inspired task panel for MaCalendar."""

from __future__ import annotations

import datetime
import json
import os

from PyQt6.QtCore import QDate, QEvent, QMimeData, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFont, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui.dialog_utils import install_enter_confirms
from assistant.calendar_ui.plain import plain
from assistant.calendar_ui.styles import (
    BLUE,
    BLUE_DARK,
    BLUE_HOVER,
    D_GRAY_BG,
    D_GRAY_BORDER,
    D_GRAY_DARK,
    D_GRAY_MID,
    D_GRAY_TEXT,
    D_WHITE,
    DESTRUCTIVE,
    DESTRUCTIVE_DARK,
    GRAY_BG,
    GRAY_BORDER,
    GRAY_DARK,
    GRAY_MID,
    GRAY_TEXT,
    ON_ACCENT,
    WHITE,
)

_PRIORITY_COLORS = {
    "high":   "#e04040",
    "medium": "#e0a020",
    "low":    "#4a9edd",
    "none":   "",
}

_PRIORITY_LABELS = ["none", "low", "medium", "high"]

UNTAGGED_KEY = "__untagged__"


from assistant.calendar_ui.feature_panel import FeaturePanel


def _tag_colors(db) -> dict[str, str]:
    """name(lower) → hex color for every known tag (falls back to a stable hue)."""
    out: dict[str, str] = {}
    for t in db.get_tags():
        color = t.get("color") or ""
        if not color:
            h = sum(ord(c) * 31 ** i for i, c in enumerate(t["name"])) % 360
            from PyQt6.QtGui import QColor
            color = QColor.fromHsv(h, 140, 205).name()
        out[t["name"].lower()] = color
    return out


def _tag_color(colors: dict[str, str], name: str) -> str:
    return colors.get(name.lower(), "#8a8a8a")


def _chip_style(color: str, selected: bool, size: int = 11) -> str:
    """QSS for a pill-shaped tag chip (QLabel or QPushButton)."""
    if selected:
        return (
            f"background: {color}; color: #ffffff; border: 1px solid {color};"
            f" border-radius: 9px; padding: 1px 8px; font-size: {size}px; font-weight: 600;"
        )
    return (
        f"background: transparent; color: {color}; border: 1px solid {color};"
        f" border-radius: 9px; padding: 1px 8px; font-size: {size}px; font-weight: 600;"
    )

IMG_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff", ".heic"}


class _ClickableLabel(QLabel):
    """QLabel that emits a clicked signal on left mouse press (works with PyQt6 SIP dispatch)."""
    clicked = pyqtSignal()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _TodayDefaultDateEdit(QDateEdit):
    """QDateEdit that navigates the calendar popup to today when no date is set."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # Install event filter on the calendar after it's created
        QTimer.singleShot(0, self._install_cal_filter)

    def _install_cal_filter(self) -> None:
        cal = self.calendarWidget()
        if cal is not None:
            cal.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Show and obj is self.calendarWidget():
            if self.date() == self.minimumDate():
                today = QDate.currentDate()
                obj.setCurrentPage(today.year(), today.month())
        return super().eventFilter(obj, event)


# ---------------------------------------------------------------------------
# _PlainPasteTextEdit — QTextEdit that strips formatting on paste
# ---------------------------------------------------------------------------

class _PlainPasteTextEdit(QTextEdit):
    """QTextEdit that pastes as plain text so copied content can't bleed its
    source color (e.g. black text) into a dark-themed editor."""

    def insertFromMimeData(self, source: QMimeData) -> None:
        if source.hasText():
            self.insertPlainText(source.text())
        else:
            super().insertFromMimeData(source)


# ---------------------------------------------------------------------------
# InsertLinkDialog — small modal for embedding a hyperlink in notes
# ---------------------------------------------------------------------------

class InsertLinkDialog(QDialog):
    """Two-field dialog: display text + URL → returns HTML anchor on accept."""

    def __init__(self, selected_text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Insert Link")
        self.setMinimumWidth(340)
        self.setModal(True)

        form = QFormLayout(self)
        form.setContentsMargins(16, 16, 16, 12)
        form.setSpacing(10)

        self._text_edit = QLineEdit(selected_text)
        self._text_edit.setPlaceholderText("Display text")
        form.addRow("Text:", self._text_edit)

        self._url_edit = QLineEdit()
        self._url_edit.setPlaceholderText("https://…")
        form.addRow("URL:", self._url_edit)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setDefault(True)
        install_enter_confirms(self, ok_btn)
        form.addRow(btns)

    def result_link(self) -> tuple[str, str]:
        """Returns (display_text, url)."""
        return self._text_edit.text().strip(), self._url_edit.text().strip()


# ---------------------------------------------------------------------------
# SubtaskRow — compact row inside TodoDetailPanel
# ---------------------------------------------------------------------------

class SubtaskRow(QWidget):
    """Minimal task row: checkbox + inline-editable title + hover-delete."""

    toggled = pyqtSignal(int, bool)   # (subtask_id, new_completed)
    edited  = pyqtSignal(int, str)    # (subtask_id, new_title)
    deleted = pyqtSignal(int)         # (subtask_id,)

    def __init__(self, subtask: dict, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._subtask = subtask
        self._dark = dark
        self._editing = False
        self._build()
        self.setMouseTracking(True)

    def _build(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 4, 2)
        layout.setSpacing(6)

        self._check = QCheckBox()
        self._check.setChecked(bool(self._subtask["completed"]))
        self._check.setFixedSize(18, 18)
        self._check.toggled.connect(self._on_toggled)
        layout.addWidget(self._check)

        self._label = QLabel(self._subtask["title"])
        self._label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._label.setCursor(Qt.CursorShape.IBeamCursor)
        self._label.mousePressEvent = self._start_edit  # type: ignore[assignment]
        layout.addWidget(self._label)

        self._editor = QLineEdit(self._subtask["title"])
        self._editor.setObjectName("todo_editor")
        self._editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._editor.hide()
        self._editor.editingFinished.connect(self._commit_edit)
        layout.addWidget(self._editor)

        self._del_btn = QPushButton("×")
        self._del_btn.setFixedSize(18, 18)
        self._del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._del_btn.hide()
        self._del_btn.clicked.connect(lambda: self.deleted.emit(self._subtask["id"]))
        layout.addWidget(self._del_btn)

        self._apply_theme(self._dark)

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        text_color = D_GRAY_DARK if dark else GRAY_DARK
        check_border = D_GRAY_MID if dark else GRAY_MID
        del_color = DESTRUCTIVE_DARK if dark else DESTRUCTIVE

        self._check.setStyleSheet(f"""
            QCheckBox::indicator {{
                width: 13px; height: 13px;
                border-radius: 7px;
                border: 2px solid {check_border};
                background: transparent;
            }}
            QCheckBox::indicator:checked {{
                background-color: {BLUE};
                border-color: {BLUE};
            }}
        """)
        if self._subtask["completed"]:
            self._label.setStyleSheet("color: #a0a0a0; text-decoration: line-through; font-size: 12px;")
        else:
            self._label.setStyleSheet(f"color: {text_color}; font-size: 12px;")
        self._del_btn.setStyleSheet(
            f"QPushButton {{ color: {del_color}; background: transparent; border: none; "
            f"font-size: 13px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: #ff0000; }}"
        )

    def enterEvent(self, event) -> None:
        self._del_btn.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._del_btn.hide()
        super().leaveEvent(event)

    def _on_toggled(self, checked: bool) -> None:
        self._subtask["completed"] = int(checked)
        self._apply_theme(self._dark)
        self.toggled.emit(self._subtask["id"], checked)

    def _start_edit(self, _event) -> None:
        if self._editing:
            return
        self._editing = True
        self._label.hide()
        self._editor.setText(self._subtask["title"])
        self._editor.show()
        self._editor.setFocus()
        self._editor.selectAll()

    def _commit_edit(self) -> None:
        if not self._editing:
            return
        self._editing = False
        new_title = self._editor.text().strip()
        if new_title and new_title != self._subtask["title"]:
            self._subtask["title"] = new_title
            self._label.setText(new_title)
            self.edited.emit(self._subtask["id"], new_title)
        self._editor.hide()
        self._label.show()

    def apply_theme(self, dark: bool) -> None:
        self._apply_theme(dark)


# ---------------------------------------------------------------------------
# TodoDetailPanel — rich inline detail below a task title row
# ---------------------------------------------------------------------------

class TodoDetailPanel(QWidget):
    """
    Expandable panel shown below the task header row.
    Contains: rich notes (with link embedding), subtasks, attachments,
    due date picker, and priority selector.
    """

    changed = pyqtSignal()  # emitted after any persistent field change

    def __init__(self, db, todo: dict, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._todo = todo
        self._dark = dark
        self._subtask_rows: list[SubtaskRow] = []
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_notes)
        self._build()
        self.load(todo)

    # ------------------------------------------------------------------
    # Build UI
    # ------------------------------------------------------------------

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(46, 4, 12, 10)
        outer.setSpacing(8)

        # ── Notes ──────────────────────────────────────────────────────
        notes_wrap = QVBoxLayout()
        notes_wrap.setSpacing(2)

        # Toolbar row (only visible in edit mode)
        self._notes_toolbar = QHBoxLayout()
        self._notes_toolbar.setSpacing(4)

        def _make_toolbar_btn(label: str, tooltip: str) -> QPushButton:
            btn = QPushButton(label)
            btn.setToolTip(tooltip)
            btn.setFixedHeight(24)
            btn.setMinimumWidth(28)
            btn.setStyleSheet(
                "QPushButton { background: transparent; border: 1px solid #888; "
                "border-radius: 3px; font-size: 12px; font-weight: bold; "
                "color: palette(text); padding: 0 6px; }"
                "QPushButton:hover { background: rgba(128,128,128,0.2); }"
                "QPushButton:pressed { background: rgba(128,128,128,0.35); }"
            )
            return btn

        self._btn_bold   = _make_toolbar_btn("B",    "Bold (Ctrl+B)")
        self._btn_italic = _make_toolbar_btn("I",    "Italic (Ctrl+I)")
        self._btn_link   = _make_toolbar_btn("Link", "Insert link")
        self._notes_toolbar.addWidget(self._btn_bold)
        self._notes_toolbar.addWidget(self._btn_italic)
        self._notes_toolbar.addWidget(self._btn_link)
        self._notes_toolbar.addStretch()

        self._toolbar_widget = QWidget()
        self._toolbar_widget.setLayout(self._notes_toolbar)
        self._toolbar_widget.hide()
        notes_wrap.addWidget(self._toolbar_widget)

        # Stacked: browser (read) / editor (write)
        self._notes_stack = QStackedWidget()
        self._notes_stack.setMinimumHeight(48)

        self._notes_browser = QTextBrowser()
        self._notes_browser.setOpenLinks(False)
        self._notes_browser.setPlaceholderText("Add notes…")
        self._notes_browser.setFrameShape(QFrame.Shape.NoFrame)
        self._notes_browser.setFixedHeight(90)
        self._notes_browser.anchorClicked.connect(
            lambda url: QDesktopServices.openUrl(url)
        )
        self._notes_browser.mousePressEvent = self._switch_to_edit  # type: ignore[assignment]
        _notes_font = self._notes_browser.font()
        _notes_font.setPointSize(13)
        self._notes_browser.setFont(_notes_font)

        self._notes_editor = _PlainPasteTextEdit()
        self._notes_editor.setObjectName("detail_notes_editor")
        self._notes_editor.setFrameShape(QFrame.Shape.NoFrame)
        self._notes_editor.setFixedHeight(90)
        self._notes_editor.setAcceptRichText(True)
        self._notes_editor.setFont(_notes_font)
        self._notes_editor.textChanged.connect(self._on_notes_changed)

        self._notes_stack.addWidget(self._notes_browser)  # index 0 = read
        self._notes_stack.addWidget(self._notes_editor)   # index 1 = edit

        notes_wrap.addWidget(self._notes_stack)

        outer.addLayout(notes_wrap)

        # ── Subtasks ───────────────────────────────────────────────────
        sub_header = QLabel("Subtasks")
        sub_header.setStyleSheet("font-size: 11px; font-weight: 600; color: #888;")
        outer.addWidget(sub_header)

        self._subtasks_layout = QVBoxLayout()
        self._subtasks_layout.setSpacing(0)
        self._subtasks_layout.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self._subtasks_layout)

        # Add-subtask row
        add_sub_row = QHBoxLayout()
        self._add_sub_edit = QLineEdit()
        self._add_sub_edit.setObjectName("new_todo_editor")
        self._add_sub_edit.setPlaceholderText("+ Add subtask…")
        self._add_sub_edit.returnPressed.connect(self._on_add_subtask)
        add_sub_row.addWidget(self._add_sub_edit)
        outer.addLayout(add_sub_row)

        # ── Attachments ────────────────────────────────────────────────
        att_header_row = QHBoxLayout()
        self._att_lbl = QLabel("Attachments")
        att_header_row.addWidget(self._att_lbl)
        att_header_row.addStretch()
        self._add_att_btn = QPushButton("Add")
        from assistant.calendar_ui import icons as _icons
        self._add_att_btn.setIcon(_icons.icon("paperclip", None, 13))
        self._add_att_btn.setFixedHeight(22)
        self._add_att_btn.clicked.connect(self._on_add_attachment)
        att_header_row.addWidget(self._add_att_btn)
        outer.addLayout(att_header_row)

        self._att_row = QHBoxLayout()
        self._att_row.setSpacing(6)
        self._att_row.addStretch()
        outer.addLayout(self._att_row)

        # ── Tags row (toggle chips) ───────────────────────────────────
        tags_row = QHBoxLayout()
        tags_row.setSpacing(6)
        self._tags_lbl = QLabel("Tags:")
        tags_row.addWidget(self._tags_lbl)
        self._tags_chip_layout = QHBoxLayout()
        self._tags_chip_layout.setSpacing(6)
        tags_row.addLayout(self._tags_chip_layout)
        tags_row.addStretch()
        outer.addLayout(tags_row)
        self._tag_chips: list[QPushButton] = []

        # ── Metadata row (due date + priority) ────────────────────────
        meta_row = QHBoxLayout()
        meta_row.setSpacing(12)

        self._due_lbl = QLabel("Due:")
        meta_row.addWidget(self._due_lbl)

        self._due_edit = _TodayDefaultDateEdit()
        self._due_edit.setCalendarPopup(True)
        self._due_edit.setDisplayFormat("MMM d, yyyy")
        self._due_edit.setFixedWidth(130)
        self._due_edit.setSpecialValueText("No date")
        self._due_edit.setMinimumDate(QDate(2000, 1, 1))
        self._due_edit.setMaximumDate(QDate(2099, 12, 31))
        self._due_edit.dateChanged.connect(self._on_due_date_changed)
        meta_row.addWidget(self._due_edit)

        self._due_clear_btn = QPushButton("×")
        self._due_clear_btn.setFixedSize(18, 18)
        self._due_clear_btn.setToolTip("Clear due date")
        self._due_clear_btn.clicked.connect(self._clear_due_date)
        meta_row.addWidget(self._due_clear_btn)

        meta_row.addSpacing(8)

        self._pri_lbl = QLabel("Priority:")
        meta_row.addWidget(self._pri_lbl)

        self._priority_combo = QComboBox()
        self._priority_combo.setFixedWidth(100)
        for p in _PRIORITY_LABELS:
            self._priority_combo.addItem(p.capitalize(), p)
        self._priority_combo.currentIndexChanged.connect(self._on_priority_changed)
        meta_row.addWidget(self._priority_combo)

        meta_row.addStretch()
        outer.addLayout(meta_row)

        # Wire toolbar buttons
        self._btn_bold.clicked.connect(
            lambda: self._notes_editor.setFontWeight(
                700 if self._notes_editor.fontWeight() < 700 else 400
            )
        )
        self._btn_italic.clicked.connect(
            lambda: self._notes_editor.setFontItalic(not self._notes_editor.fontItalic())
        )
        self._btn_link.clicked.connect(self._on_insert_link)

        # Focus-out on editor → switch back to read mode
        self._notes_editor.focusOutEvent = self._on_notes_editor_blur  # type: ignore[assignment]

        self._apply_theme(self._dark)

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def load(self, todo: dict) -> None:
        """Populate all fields from todo dict + fetch subtasks from DB."""
        self._todo = todo

        # Notes
        notes_html = todo.get("notes", "") or ""
        self._notes_browser.setHtml(notes_html)
        self._notes_editor.blockSignals(True)
        self._notes_editor.setHtml(notes_html)
        self._notes_editor.blockSignals(False)
        self._notes_stack.setCurrentIndex(0)
        self._toolbar_widget.hide()

        # Subtasks
        self._reload_subtasks()

        # Attachments
        self._reload_attachments()

        # Due date
        due = todo.get("due_date", "") or ""
        self._due_edit.blockSignals(True)
        if due:
            try:
                d = datetime.date.fromisoformat(due)
                self._due_edit.setDate(QDate(d.year, d.month, d.day))
            except ValueError:
                self._due_edit.setDate(self._due_edit.minimumDate().addDays(-1))
        else:
            self._due_edit.setDate(self._due_edit.minimumDate().addDays(-1))
        self._due_edit.blockSignals(False)
        self._due_clear_btn.setVisible(bool(due))

        # Priority
        self._priority_combo.blockSignals(True)
        pri = todo.get("priority", "none") or "none"
        idx = _PRIORITY_LABELS.index(pri) if pri in _PRIORITY_LABELS else 0
        self._priority_combo.setCurrentIndex(idx)
        self._priority_combo.blockSignals(False)

        # Tags
        self._reload_tag_chips()

    def _reload_tag_chips(self) -> None:
        for chip in self._tag_chips:
            self._tags_chip_layout.removeWidget(chip)
            chip.deleteLater()
        self._tag_chips.clear()
        colors = _tag_colors(self._db)
        current = [t.lower() for t in (self._todo.get("tags") or [])]
        for tag in self._db.get_tags():
            name = tag["name"]
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setChecked(name.lower() in current)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(20)
            color = _tag_color(colors, name)
            btn.setStyleSheet(
                f"QPushButton {{ {_chip_style(color, False)} }}"
                f"QPushButton:checked {{ {_chip_style(color, True)} }}"
            )
            btn.toggled.connect(lambda on, n=name: self._on_tag_toggled(n, on))
            self._tags_chip_layout.addWidget(btn)
            self._tag_chips.append(btn)

    def _on_tag_toggled(self, name: str, on: bool) -> None:
        tags = [t for t in (self._todo.get("tags") or []) if t.lower() != name.lower()]
        if on:
            tags.append(name)
        self._db.update_todo(self._todo["id"], tags=tags)
        self._todo["tags"] = tags
        self.changed.emit()

    def apply_theme(self, dark: bool) -> None:
        self._apply_theme(dark)

    # ------------------------------------------------------------------
    # Internal — notes
    # ------------------------------------------------------------------

    def _switch_to_edit(self, event=None) -> None:
        self._notes_stack.setCurrentIndex(1)
        self._toolbar_widget.show()
        self._notes_editor.setFocus()
        if event:
            QTextEdit.mousePressEvent(self._notes_editor, event)

    def _on_notes_editor_blur(self, event) -> None:
        QTextEdit.focusOutEvent(self._notes_editor, event)
        # Small delay so link-toolbar clicks don't immediately close edit mode
        QTimer.singleShot(150, self._switch_to_read)

    def _switch_to_read(self) -> None:
        if self._notes_stack.currentIndex() == 1:
            self._save_notes()
            html = self._notes_editor.toHtml()
            self._notes_browser.setHtml(html)
            self._notes_stack.setCurrentIndex(0)
            self._toolbar_widget.hide()

    def _on_notes_changed(self) -> None:
        self._save_timer.start(500)

    def _save_notes(self) -> None:
        html = self._notes_editor.toHtml()
        self._db.update_todo(self._todo["id"], notes=html)
        self._todo["notes"] = html
        self.changed.emit()

    def _on_insert_link(self) -> None:
        cursor = self._notes_editor.textCursor()
        selected = cursor.selectedText()
        dlg = InsertLinkDialog(selected_text=selected, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            display, url = dlg.result_link()
            if url:
                if not display:
                    display = url
                html = f'<a href="{url}">{display}</a>'
                cursor.insertHtml(html)

    # ------------------------------------------------------------------
    # Internal — subtasks
    # ------------------------------------------------------------------

    def _reload_subtasks(self) -> None:
        # Remove existing rows
        while self._subtasks_layout.count():
            item = self._subtasks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._subtask_rows.clear()

        for sub in self._db.get_subtasks(self._todo["id"]):
            self._append_subtask_row(sub)

    def _append_subtask_row(self, subtask: dict) -> None:
        row = SubtaskRow(subtask, dark=self._dark, parent=self)
        row.toggled.connect(self._on_subtask_toggled)
        row.edited.connect(self._on_subtask_edited)
        row.deleted.connect(self._on_subtask_deleted)
        self._subtasks_layout.addWidget(row)
        self._subtask_rows.append(row)

    def _on_add_subtask(self) -> None:
        title = self._add_sub_edit.text().strip()
        if not title:
            return
        self._add_sub_edit.clear()
        subtask_id = self._db.create_subtask(self._todo["id"], title)
        self._append_subtask_row({
            "id": subtask_id, "todo_id": self._todo["id"],
            "title": title, "completed": 0, "position": 0,
        })
        self.changed.emit()

    def _on_subtask_toggled(self, subtask_id: int, checked: bool) -> None:
        self._db.update_subtask(subtask_id, completed=int(checked))
        self.changed.emit()

    def _on_subtask_edited(self, subtask_id: int, new_title: str) -> None:
        self._db.update_subtask(subtask_id, title=new_title)
        self.changed.emit()

    def _on_subtask_deleted(self, subtask_id: int) -> None:
        self._db.delete_subtask(subtask_id)
        self._reload_subtasks()
        self.changed.emit()

    # ------------------------------------------------------------------
    # Internal — attachments
    # ------------------------------------------------------------------

    def _reload_attachments(self) -> None:
        while self._att_row.count() > 1:  # keep the trailing stretch
            item = self._att_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        raw = self._todo.get("attachments", "[]") or "[]"
        try:
            paths: list[str] = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            paths = []

        for path in paths:
            self._att_row.insertWidget(self._att_row.count() - 1, self._make_thumb(path))

    def _make_thumb(self, path: str) -> QWidget:
        btn = QPushButton()
        btn.setFixedSize(60, 60)
        btn.setToolTip(os.path.basename(path))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)

        bdr = D_GRAY_BORDER if self._dark else GRAY_BORDER
        chip_bg = D_GRAY_BG if self._dark else GRAY_BG
        text = D_GRAY_DARK if self._dark else GRAY_DARK

        ext = os.path.splitext(path)[1].lower()
        if ext in IMG_EXTS and os.path.exists(path):
            pix = QPixmap(path).scaled(
                60, 60,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            btn.setIcon(pix)  # type: ignore[arg-type]
            from PyQt6.QtCore import QSize
            btn.setIconSize(QSize(58, 58))
            btn.setText("")
            btn.setStyleSheet(
                f"QPushButton {{ border: 1px solid {bdr}; border-radius: 4px; }}"
            )
        else:
            btn.setText(os.path.basename(path)[:8])
            btn.setStyleSheet(
                f"QPushButton {{ font-size: 9px; color: {text}; border: 1px solid {bdr}; "
                f"border-radius: 4px; background: {chip_bg}; }}"
            )
        btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        btn.customContextMenuRequested.connect(lambda pos, p=path: self._att_context_menu(p, btn))
        return btn

    def _att_context_menu(self, path: str, btn: QPushButton) -> None:
        menu = QMenu(self)
        menu.addAction("Remove", lambda: self._on_remove_attachment(path))
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _on_add_attachment(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Attach file", os.path.expanduser("~"),
            "Images & Files (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.pdf *.txt *.md *.*)"
        )
        if not paths:
            return
        raw = self._todo.get("attachments", "[]") or "[]"
        try:
            existing: list[str] = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            existing = []
        for p in paths:
            abs_p = os.path.abspath(p)
            if abs_p not in existing:
                existing.append(abs_p)
        self._save_attachments(existing)

    def _on_remove_attachment(self, path: str) -> None:
        raw = self._todo.get("attachments", "[]") or "[]"
        try:
            existing: list[str] = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            existing = []
        existing = [p for p in existing if p != path]
        self._save_attachments(existing)

    def _save_attachments(self, paths: list[str]) -> None:
        new_raw = json.dumps(paths)
        self._db.update_todo(self._todo["id"], attachments=new_raw)
        self._todo["attachments"] = new_raw
        self._reload_attachments()
        self.changed.emit()

    # ------------------------------------------------------------------
    # Internal — metadata
    # ------------------------------------------------------------------

    def _on_due_date_changed(self, qdate: QDate) -> None:
        if qdate < self._due_edit.minimumDate():
            value = ""
        else:
            value = f"{qdate.year():04d}-{qdate.month():02d}-{qdate.day():02d}"
        self._due_clear_btn.setVisible(bool(value))
        self._db.update_todo(self._todo["id"], due_date=value)
        self._todo["due_date"] = value
        self.changed.emit()

    def _clear_due_date(self) -> None:
        self._due_edit.blockSignals(True)
        self._due_edit.setDate(self._due_edit.minimumDate().addDays(-1))
        self._due_edit.blockSignals(False)
        self._due_clear_btn.setVisible(False)
        self._db.update_todo(self._todo["id"], due_date="")
        self._todo["due_date"] = ""
        self.changed.emit()

    def _on_priority_changed(self, _index: int) -> None:
        priority = self._priority_combo.currentData()
        self._db.update_todo(self._todo["id"], priority=priority)
        self._todo["priority"] = priority
        self.changed.emit()

    # ------------------------------------------------------------------
    # Internal — theme
    # ------------------------------------------------------------------

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        bg    = D_WHITE if dark else WHITE
        bg2   = D_GRAY_BG if dark else GRAY_BG
        text  = D_GRAY_DARK if dark else GRAY_DARK
        bdr   = D_GRAY_BORDER if dark else GRAY_BORDER

        self.setStyleSheet(f"background: {bg};")

        browser_style = (
            f"QTextBrowser {{ background: {bg2}; color: {text}; "
            f"border: 1px solid {bdr}; border-radius: 4px; padding: 4px; font-size: 12px; }}"
        )
        self._notes_browser.setStyleSheet(browser_style)

        editor_style = (
            f"QTextEdit {{ background: {bg2}; color: {text}; "
            f"border: 1px solid {BLUE}; border-radius: 4px; padding: 4px; font-size: 12px; }}"
        )
        self._notes_editor.setStyleSheet(editor_style)

        combo_style = (
            f"QComboBox {{ background: {bg}; color: {text}; border: 1px solid {bdr}; "
            f"border-radius: 4px; padding: 2px 6px; font-size: 12px; }}"
        )
        self._priority_combo.setStyleSheet(combo_style)

        date_style = (
            f"QDateEdit {{ background: {bg}; color: {text}; border: 1px solid {bdr}; "
            f"border-radius: 4px; padding: 2px 4px; font-size: 12px; }}"
        )
        self._due_edit.setStyleSheet(date_style)

        text2 = D_GRAY_TEXT if dark else GRAY_TEXT
        hover_bg = D_GRAY_BG if dark else GRAY_BG
        for lbl in (self._att_lbl, self._due_lbl, self._pri_lbl, self._tags_lbl):
            lbl.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {text2};")
        self._add_att_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid {bdr}; color: {text}; "
            f"border-radius: 4px; font-size: 11px; padding: 0 6px; }}"
            f"QPushButton:hover {{ background: {hover_bg}; }}"
        )
        self._due_clear_btn.setStyleSheet(
            f"QPushButton {{ border: none; color: {text2}; font-size: 14px; padding: 0; background: transparent; }}"
            f"QPushButton:hover {{ color: {DESTRUCTIVE_DARK if dark else DESTRUCTIVE}; }}"
        )

        for row in self._subtask_rows:
            row.apply_theme(dark)


# ---------------------------------------------------------------------------
# TodoItemWidget — one row per task
# ---------------------------------------------------------------------------

class TodoItemWidget(QWidget):
    """
    A single todo row: checkbox + title (inline editable) + priority dot +
    expand button + delete button, with an optional inline detail panel below.
    """

    toggled      = pyqtSignal(int, bool)  # (todo_id, new_completed_state)
    edited       = pyqtSignal(int, str)   # (todo_id, new_title)
    quantity_changed = pyqtSignal(int, int)  # (todo_id, new_quantity)
    deleted      = pyqtSignal(int)        # (todo_id,)
    detail_saved = pyqtSignal()           # any field in detail panel auto-saved

    def __init__(self, todo: dict, db, dark: bool = False, font_size: int = 13,
                 compact: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._todo = todo
        self._db = db
        self._dark = dark
        self._editing = False
        self._expanded = False
        self._font_size = font_size
        self._compact = compact
        self._detail_panel: TodoDetailPanel | None = None
        self._list_item: QListWidgetItem | None = None
        self._list_widget: QListWidget | None = None
        self._subtask_count: tuple[int, int] = (0, 0)  # (done, total)
        self._build()
        self._refresh_meta()
        self.setMouseTracking(True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_list_item(self, item: QListWidgetItem, list_widget: QListWidget) -> None:
        """Called by TodoListWidget after setItemWidget so we can update size hints."""
        self._list_item = item
        self._list_widget = list_widget

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------

    def _build(self) -> None:
        # Outer VBox: title row + (optional) detail panel
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Title row
        title_row = QHBoxLayout()
        title_row.setContentsMargins(14, *((2, 10, 2) if self._compact else (6, 10, 6)))
        title_row.setSpacing(10)

        # Drag grip handle
        self._grip = QLabel("⠿")
        self._grip.setFixedWidth(14)
        # OpenHand, a NATIVE macOS cursor. SizeAllCursor is one Qt draws from
        # a bundled PNG, and converting that image took the whole app down
        # (EXC_BREAKPOINT in QImage::toCGImage on hover, 2026-09-29 11:05).
        self._grip.setCursor(Qt.CursorShape.OpenHandCursor)
        self._grip.setToolTip("Drag to reorder")
        title_row.addWidget(self._grip)

        # Circular checkbox
        self._check = QCheckBox()
        self._check.setChecked(bool(self._todo["completed"]))
        self._check.setFixedSize(22, 22)
        self._check.toggled.connect(self._on_toggled)
        title_row.addWidget(self._check)

        # The title's icons (label/title_icons), then the title
        from assistant.calendar_ui import icons as _icons
        from assistant.calendar_ui import view_prefs as _vpt
        for name in _vpt.title_icons(self._todo["title"]):
            art = QLabel()
            art.setObjectName("todo_title_icon")
            art.setPixmap(_icons.pixmap(name, None, 15))
            title_row.addWidget(art)

        # Title label (click to edit)
        self._label = plain(QLabel(self._todo["title"]))
        self._label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._label.setCursor(Qt.CursorShape.IBeamCursor)
        self._label.mousePressEvent = self._start_edit  # type: ignore[assignment]
        title_row.addWidget(self._label)

        # How many of the thing, when it is more than one. It sits on the title
        # row rather than the metadata row below: a count is part of what the
        # task says, not a fact about it like a due date.
        self._qty_chip = QLabel()
        self._qty_chip.setObjectName("qty_chip")
        self._qty_chip.setToolTip("How many")
        title_row.addWidget(self._qty_chip)
        self._refresh_quantity()

        # A to-do filed beside an event (DEVQA Q50: "call the plumber" is both)
        # says so — it is renamed with the event and goes when the event does.
        self._link_chip = QLabel()
        self._link_chip.setPixmap(_icons.pixmap("link", None, 13))
        self._link_chip.setObjectName("link_chip")
        title_row.addWidget(self._link_chip)
        self._refresh_link_chip()

        self._editor = QLineEdit(self._todo["title"])
        self._editor.setObjectName("todo_editor")
        self._editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._editor.hide()
        self._editor.editingFinished.connect(self._commit_edit)
        self._editor.returnPressed.connect(self._commit_edit)
        title_row.addWidget(self._editor)

        # Priority dot
        self._priority_dot = QLabel("●")
        self._priority_dot.setFixedWidth(14)
        color = _PRIORITY_COLORS.get(self._todo.get("priority", "none"), "")
        if color:
            self._priority_dot.setStyleSheet(f"color: {color}; font-size: 10px;")
            self._priority_dot.show()
        else:
            self._priority_dot.hide()
        title_row.addWidget(self._priority_dot)

        # Expand label (▸/▾) — QLabel avoids global QPushButton padding issues
        self._expand_btn = QLabel("▸")
        self._expand_btn.setFixedWidth(16)
        self._expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._expand_btn.setToolTip("Show details")
        self._expand_btn.mousePressEvent = lambda _e: self._toggle_expand()  # type: ignore[assignment]
        title_row.addWidget(self._expand_btn)

        # No inline delete button — deletion is via right-click context menu so
        # that the margin space to the right of the expand arrow is inert.

        outer.addLayout(title_row)

        # Collapsed metadata row — shown only when detail panel is hidden
        self._meta_row = QWidget()
        self._meta_row.setContentsMargins(0, 0, 0, 0)
        meta_layout = QHBoxLayout(self._meta_row)
        meta_layout.setContentsMargins(56, 0, 14, 3 if self._compact else 5)  # left-align under title (past grip+check)
        meta_layout.setSpacing(8)

        self._meta_subtasks = QLabel()
        self._meta_subtasks.setObjectName("meta_chip")
        meta_layout.addWidget(self._meta_subtasks)

        self._meta_due = QLabel()
        self._meta_due.setObjectName("meta_chip")
        self._meta_due.setFixedWidth(90)  # always reserves space so priority stays aligned
        self._meta_due.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._meta_due.customContextMenuRequested.connect(self._on_meta_due_context_menu)
        meta_layout.addWidget(self._meta_due)

        self._meta_priority = QLabel()
        self._meta_priority.setObjectName("meta_chip")
        meta_layout.addWidget(self._meta_priority)

        # Tag chips (rebuilt in _refresh_meta)
        self._meta_tags_layout = QHBoxLayout()
        self._meta_tags_layout.setSpacing(4)
        meta_layout.addLayout(self._meta_tags_layout)
        self._meta_tag_labels: list[QLabel] = []

        meta_layout.addStretch()
        self._meta_row.hide()  # hidden until we know there's something to show
        outer.addWidget(self._meta_row)

        self._apply_completion_style()
        self._apply_theme(self._dark)

    # ------------------------------------------------------------------
    # Expand / collapse
    # ------------------------------------------------------------------

    def _refresh_meta(self) -> None:
        """Reload subtask counts from DB and update collapsed metadata chips."""
        subtasks = self._db.get_subtasks(self._todo["id"])
        total = len(subtasks)
        done = sum(1 for s in subtasks if s.get("completed"))
        self._subtask_count = (done, total)

        chips_visible = 0

        # Subtasks chip
        if total > 0:
            self._meta_subtasks.setText(f"☑ {done}/{total}")
            self._meta_subtasks.show()
            chips_visible += 1
        else:
            self._meta_subtasks.hide()

        # Due date chip — always visible (fixed width) so priority stays aligned;
        # empty text when no date is set.
        due = self._todo.get("due_date")
        if due:
            try:
                d = datetime.date.fromisoformat(due[:10])
                today = datetime.date.today()
                diff = (d - today).days
                if diff < 0:
                    label = f"⚑ {d.strftime('%b %-d')} overdue"
                elif diff == 0:
                    label = "⚑ Today"
                elif diff == 1:
                    label = "⚑ Tomorrow"
                else:
                    label = f"⚑ {d.strftime('%b %-d')}"
                self._meta_due.setText(label)
                chips_visible += 1
            except ValueError:
                self._meta_due.setText("")
        else:
            self._meta_due.setText("")

        # Priority chip
        priority = self._todo.get("priority", "none") or "none"
        if priority != "none":
            self._meta_priority.setText(priority.capitalize())
            color = _PRIORITY_COLORS.get(priority, "")
            self._meta_priority.setStyleSheet(
                f"color: {color}; font-size: {self._font_size - 3}px; font-weight: 600;"
            )
            self._meta_priority.show()
            chips_visible += 1
        else:
            self._meta_priority.hide()

        # Tag chips
        for lbl in self._meta_tag_labels:
            self._meta_tags_layout.removeWidget(lbl)
            lbl.deleteLater()
        self._meta_tag_labels.clear()
        tags = self._todo.get("tags") or []
        if tags:
            colors = _tag_colors(self._db)
            for name in tags:
                lbl = QLabel(name)
                lbl.setObjectName("meta_chip")
                lbl.setStyleSheet(_chip_style(_tag_color(colors, name), True, self._font_size - 4))
                self._meta_tags_layout.addWidget(lbl)
                self._meta_tag_labels.append(lbl)
            chips_visible += 1

        # Only show the meta row if not expanded AND there's something to display
        if not self._expanded and chips_visible > 0:
            self._meta_row.show()
        else:
            self._meta_row.hide()

    def _on_meta_due_context_menu(self, pos) -> None:
        if not self._todo.get("due_date"):
            return
        menu = QMenu(self)
        clear_action = menu.addAction("Clear due date")
        action = menu.exec(self._meta_due.mapToGlobal(pos))
        if action == clear_action:
            self._todo["due_date"] = ""
            self._db.update_todo(self._todo["id"], due_date="")
            self._refresh_meta()
            self.detail_saved.emit()

    def _toggle_expand(self) -> None:
        self._expanded = not self._expanded

        if self._expanded:
            if self._detail_panel is None:
                self._detail_panel = TodoDetailPanel(self._db, self._todo, self._dark, self)
                self._detail_panel.changed.connect(self.detail_saved)
                self._detail_panel.changed.connect(self._on_detail_changed)
                self.layout().addWidget(self._detail_panel)
            else:
                self._detail_panel.load(self._todo)
            self._detail_panel.show()
            self._meta_row.hide()
            self._expand_btn.setText("▾")
            self._expand_btn.setToolTip("Hide details")
        else:
            if self._detail_panel is not None:
                self._detail_panel.hide()
            self._expand_btn.setText("▸")
            self._expand_btn.setToolTip("Show details")
            self._refresh_meta()

        # Defer so show()/hide() fully propagates before we query sizeHint()
        QTimer.singleShot(0, self._update_item_size)

    def _on_detail_changed(self) -> None:
        """Sync todo dict from DB so meta row reflects latest changes when collapsed."""
        updated = self._db.get_todo(self._todo["id"])
        if updated:
            self._todo = updated

    def _update_item_size(self) -> None:
        """Recalculate this item's size hint and update the list widget height."""
        if self._list_item is None or self._list_widget is None:
            return
        # Do NOT call adjustSize() here — it collapses item widgets to 0-height inside QListWidget
        self._list_item.setSizeHint(self.sizeHint())
        total_h = sum(
            self._list_widget.sizeHintForRow(i) + self._list_widget.spacing()
            for i in range(self._list_widget.count())
        ) + 4
        self._list_widget.setFixedHeight(max(total_h, 10))
        self._list_widget.updateGeometry()

    # ------------------------------------------------------------------
    # Styles
    # ------------------------------------------------------------------

    def _apply_completion_style(self) -> None:
        if self._todo["completed"]:
            self._label.setStyleSheet("color: #a0a0a0; text-decoration: line-through;")
        else:
            self._label.setStyleSheet("")

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        self.setStyleSheet("background: transparent;")
        text_color = D_GRAY_DARK if dark else GRAY_DARK
        check_border = D_GRAY_MID if dark else GRAY_MID
        grip_color = D_GRAY_MID if dark else GRAY_MID
        expand_color = D_GRAY_TEXT if dark else GRAY_TEXT

        self._grip.setStyleSheet(f"color: {grip_color}; font-size: {self._font_size - 1}px;")

        self._check.setStyleSheet(f"""
            QCheckBox::indicator {{
                width: 16px; height: 16px;
                border-radius: 8px;
                border: 2px solid {check_border};
                background: transparent;
            }}
            QCheckBox::indicator:checked {{
                background-color: {BLUE};
                border-color: {BLUE};
            }}
        """)

        self._expand_btn.setStyleSheet(
            f"color: {expand_color}; font-size: 12px;"
        )

        # The count reads as a quiet accent pill, not as another word in the
        # title — it should be findable at a glance down a long list without
        # competing with the task name.
        self._qty_chip.setStyleSheet(
            f"color: {BLUE}; font-size: {max(9, self._font_size - 2)}px;"
            f" font-weight: 600; padding: 1px 6px;"
            f" border: 1px solid {BLUE}; border-radius: 8px;"
        )

        if not self._todo["completed"]:
            self._label.setStyleSheet(f"color: {text_color}; font-size: {self._font_size}px;")

        self._editor.setStyleSheet(
            f"color: {text_color}; font-size: {self._font_size}px; background: transparent; border: none; border-bottom: 1px solid {BLUE};"
        )
        self._editor.setMinimumHeight(self._font_size + 12)

        # Meta chips share a muted style; priority chip keeps its own color set in _refresh_meta
        chip_size = self._font_size - 3
        chip_color = D_GRAY_TEXT if dark else GRAY_TEXT
        chip_style = f"color: {chip_color}; font-size: {chip_size}px;"
        self._meta_subtasks.setStyleSheet(chip_style)
        self._meta_due.setStyleSheet(chip_style)
        # Priority label keeps its own color — only re-apply size
        priority = self._todo.get("priority", "none") or "none"
        if priority != "none":
            pcolor = _PRIORITY_COLORS.get(priority, chip_color)
            self._meta_priority.setStyleSheet(
                f"color: {pcolor}; font-size: {chip_size}px; font-weight: 600;"
            )

        if self._detail_panel is not None:
            self._detail_panel.apply_theme(dark)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        tags_menu = menu.addMenu("Tags")
        current = [t.lower() for t in (self._todo.get("tags") or [])]
        tag_actions = {}
        for tag in self._db.get_tags():
            act = tags_menu.addAction(tag["name"])
            act.setCheckable(True)
            act.setChecked(tag["name"].lower() in current)
            tag_actions[act] = tag["name"]
        if not tag_actions:
            tags_menu.addAction("No tags").setEnabled(False)
        # The event this task IS (Gil, 2026-09-25: "they can be linked and the
        # same thing") — see db "A to-do and an event linked as ONE THING".
        menu.addSeparator()
        link_actions = {}
        linked = self._linked_event()
        if linked:
            from assistant.calendar_ui import icons as _icons
            from assistant.calendar_ui.link_picker import event_label
            # One tap to the event it is (TASKS 70): it opens as a click on the calendar does.
            link_actions[menu.addAction(_icons.icon("link", None, 14),
                                        "Open event: " + event_label(linked))] = "open_event"
            link_actions[menu.addAction("Unlink from event")] = "unlink"
        else:
            link_actions[menu.addAction("Add to calendar (linked)")] = "to_calendar"
            link_actions[menu.addAction("Link to an event…")] = "pick_event"
        menu.addSeparator()
        delete_action = menu.addAction("Delete task")
        action = menu.exec(event.globalPos())
        if action in link_actions:
            self._on_link_action(link_actions[action])
            return
        if action in tag_actions:
            name = tag_actions[action]
            tags = [t for t in (self._todo.get("tags") or []) if t.lower() != name.lower()]
            if action.isChecked():
                tags.append(name)
            self._db.update_todo(self._todo["id"], tags=tags)
            self._todo["tags"] = tags
            self._refresh_meta()
            if self._detail_panel is not None:
                self._detail_panel._todo["tags"] = tags
                self._detail_panel._reload_tag_chips()
            self.detail_saved.emit()
            return
        if action == delete_action:
            self.deleted.emit(self._todo["id"])

    def _linked_event(self) -> dict | None:
        event_id = self._todo.get("linked_event_id")
        return self._db.get_event(event_id) if event_id else None

    def _on_link_action(self, what: str) -> None:
        todo_id = self._todo["id"]
        if what == "open_event":
            linked = self._linked_event()
            win = self.window()
            if linked and hasattr(win, "_on_event_clicked"):
                win._on_event_clicked(linked)
            return
        if what == "unlink":
            self._db.unlink_todo(todo_id)
        elif what == "to_calendar":
            self._db.create_linked_event(todo_id)
        elif what == "pick_event":
            from assistant.calendar_ui.link_picker import LinkPickerDialog, event_rows
            try:
                around = datetime.date.fromisoformat(self._todo.get("due_date") or "")
            except ValueError:
                around = None
            dlg = LinkPickerDialog("Link to an event", event_rows(self._db, around), self,
                                   empty="No events in the next two months")
            if not (dlg.exec() and dlg.chosen_id is not None):
                return
            self._db.link_todo(todo_id, dlg.chosen_id)
        fresh = self._db.get_todo(todo_id) or {}
        for key in ("linked_event_id", "due_date"):
            self._todo[key] = fresh.get(key)
        self._refresh_link_chip()
        self._refresh_meta()
        self.detail_saved.emit()

    def _refresh_link_chip(self) -> None:
        ev = self._linked_event()
        self._link_chip.setVisible(ev is not None)
        if ev is not None:
            from assistant.calendar_ui.link_picker import event_label
            self._link_chip.setToolTip(f"Linked to {event_label(ev)}")

    def _on_toggled(self, checked: bool) -> None:
        self._todo["completed"] = int(checked)
        self._apply_completion_style()
        self.toggled.emit(self._todo["id"], checked)

    def _start_edit(self, _event) -> None:
        if self._editing:
            return
        self._editing = True
        self._label.hide()
        self._editor.setText(self._todo["title"])
        self._editor.show()
        self._editor.setFocus()
        self._editor.selectAll()

    def _refresh_quantity(self) -> None:
        """Show the count, or nothing at all when there is only one."""
        try:
            qty = max(1, int(self._todo.get("quantity") or 1))
        except (TypeError, ValueError):
            qty = 1
        self._qty_chip.setText(f"×{qty}" if qty > 1 else "")
        self._qty_chip.setVisible(qty > 1)

    def _commit_edit(self) -> None:
        if not self._editing:
            return
        self._editing = False
        typed = self._editor.text().strip()
        # "pasta x5" typed here means the same as spoken: one task, five of them.
        from assistant.intent.quantity import split_quantity
        new_title, qty = split_quantity(typed)
        if new_title and (new_title != self._todo["title"] or qty > 1):
            self._todo["title"] = new_title
            self._label.setText(new_title)
            if qty > 1:
                self._todo["quantity"] = qty
                self._refresh_quantity()
                self.quantity_changed.emit(self._todo["id"], qty)
            self.edited.emit(self._todo["id"], new_title)
        self._editor.hide()
        self._label.show()

    def apply_theme(self, dark: bool) -> None:
        self._apply_theme(dark)


# ---------------------------------------------------------------------------
# TodoListWidget — draggable QListWidget for one list
# ---------------------------------------------------------------------------

class TodoListWidget(QWidget):
    """
    Displays all todos for a given list_name with add/complete/edit/delete/reorder.
    Uses a QListWidget internally for native drag-and-drop row reordering.
    """

    todo_changed  = pyqtSignal()      # bubbles up to TodoView
    count_changed = pyqtSignal(int)   # pending task count
    #: (todo_id, tags shown, tags the full labeller chose) — from a thread
    _tags_inferred = pyqtSignal(int, list, list)

    def __init__(self, db, list_name: str, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._list_name = list_name
        self._dark = dark
        self._item_widgets: list[TodoItemWidget] = []
        self._reorder_enabled = True
        self._font_size = 13
        self._compact = False            # Settings ▸ Compact layout density
        self._sort_mode: str = "manual"  # "manual" | "priority" | "due_date"
        self._tag_filter: list[str] = []  # any of: tag names | UNTAGGED_KEY (empty = all)
        self._auto_tag: str = ""         # "tag mode": tag every new task with this
        self._auto_tag_infer: bool = True   # else: infer a tag from the title
        #: whose rows this list shows (DEVQA Q65): None = everyone's, mixed in
        self._owner_filter = None
        #: a person's section: someone else's rows, in their order — no drag
        #: (a reorder would rewrite THEIR positions) and no "New Task" row
        #: (a new task would land on the viewer's own list, not theirs)
        self._fixed_order = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Draggable list
        self._list_widget = QListWidget()
        self._list_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list_widget.setDragEnabled(True)
        self._list_widget.setAcceptDrops(True)
        self._list_widget.setDropIndicatorShown(True)
        self._list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._list_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list_widget.setFrameShape(QFrame.Shape.NoFrame)
        self._list_widget.setSpacing(0)
        self._list_widget.model().rowsMoved.connect(self._on_reorder)
        outer.addWidget(self._list_widget)

        # "New Task" row below the list
        self._new_row = self._make_new_task_row()
        outer.addWidget(self._new_row)
        self._tags_inferred.connect(self._apply_inferred_tags)

    def set_owner_filter(self, fn) -> None:
        """`fn(todo) -> bool`, or None for every row the viewer can see."""
        self._owner_filter = fn

    def set_can_add(self, on: bool) -> None:
        self._new_row.setVisible(bool(on))

    def set_fixed_order(self, on: bool) -> None:
        self._fixed_order = bool(on)
        self._update_drag_enabled()

    # ------------------------------------------------------------------
    # Sort
    # ------------------------------------------------------------------

    _PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2, "none": 3, None: 3, "": 3}

    def set_sort_mode(self, mode: str) -> None:
        """mode: 'manual' | 'priority' | 'due_date'"""
        self._sort_mode = mode
        self._update_drag_enabled()

    def set_tag_filter(self, tags) -> None:
        """Empty = show all. Otherwise show todos matching ANY of the keys
        (tag names and/or UNTAGGED_KEY)."""
        if isinstance(tags, str):
            tags = [tags] if tags else []
        self._tag_filter = [t for t in (tags or []) if t]
        self._update_drag_enabled()

    def _matches_filter(self, todo: dict) -> bool:
        if not self._tag_filter:
            return True
        todo_tags = {x.lower() for x in (todo.get("tags") or [])}
        for key in self._tag_filter:
            if key == UNTAGGED_KEY:
                if not todo_tags:
                    return True
            elif key.strip().lower() in todo_tags:
                return True
        return False

    def set_auto_tag(self, tag: str, infer: bool = True) -> None:
        self._auto_tag = tag or ""
        self._auto_tag_infer = bool(infer)

    def _update_drag_enabled(self) -> None:
        # Manual reorder only makes sense when every row is visible.
        drag_on = (self._sort_mode == "manual") and not self._tag_filter \
            and not self._fixed_order and self._owner_filter is None
        self._list_widget.setDragEnabled(drag_on)
        self._list_widget.setAcceptDrops(drag_on)

    def _infers_new_task_tags(self) -> bool:
        """True when a new task's tags come from its title rather than from
        tag mode or the filter the user is looking at."""
        return not self._auto_tag and not self._tag_filter and self._auto_tag_infer

    def _new_task_tags(self, title: str = "") -> list[str]:
        """Tag mode wins; otherwise inherit the active filter tag so the new
        task doesn't vanish from the list the user is looking at; failing both,
        infer one from the title — the keyword rules here, at once; the learned
        tagger behind them follows off the GUI thread (`_label_in_background`)."""
        if self._auto_tag:
            return [self._auto_tag]
        inherited = [t for t in self._tag_filter if t != UNTAGGED_KEY]
        if not self._infers_new_task_tags():
            return inherited        # looking at Untagged means untagged is the point
        from assistant.actions.todo.tagging import suggest_tags
        return suggest_tags(title)

    def _label_in_background(self, todo_id: int, title: str, shown: list[str]) -> None:
        """Run `auto_tags` — the rules, then the learned tagger, the labeller
        voice and `POST /todos` use — on a daemon thread. The tagger's embedding
        call can take seconds, which the quick-add used to dodge by asking the
        rules alone, so a typed task was tagged worse than the same words
        spoken. The row is created first with the rules' answer; this only
        replaces it when the full labeller disagrees."""
        try:
            palette = [r["name"] for r in self._db.get_tags()]
        except Exception:
            return

        def _work():
            try:
                from assistant.actions.todo.tagging import auto_tags
                from assistant.config import load_config
                try:
                    cfg = load_config("config.yaml")
                except Exception:
                    cfg = None
                tags = auto_tags(title, palette, cfg)
            except Exception:
                return
            if tags != shown:
                try:
                    from PyQt6 import sip
                    if sip.isdeleted(self):
                        return          # the list was rebuilt meanwhile (a refresh)
                    self._tags_inferred.emit(todo_id, list(shown), list(tags))
                except RuntimeError:     # deleted between the check and the emit
                    return

        import threading
        threading.Thread(target=_work, name="quick-add-tagger", daemon=True).start()

    def _apply_inferred_tags(self, todo_id: int, shown: list, tags: list) -> None:
        """On the GUI thread. `update_todo`, not `set_todo_tags`: the latter
        files a user CORRECTION into the label feedback the classifier is
        fitted on, and this is the classifier's own answer."""
        try:
            row = self._db.get_todo(todo_id)
            if row is None or list(row.get("tags") or []) != shown:
                return          # deleted, or re-tagged by the user meanwhile
            self._db.update_todo(todo_id, tags=tags)
        except Exception:
            return
        self.todo_changed.emit()

    def _sorted_todos(self, todos: list) -> list:
        if self._sort_mode == "priority":
            return sorted(
                todos,
                key=lambda t: self._PRIORITY_ORDER.get(t.get("priority") or "none", 3),
            )
        if self._sort_mode == "due_date":
            _far = datetime.date(9999, 12, 31)
            def _due_key(t):
                raw = t.get("due_date") or ""
                try:
                    return datetime.date.fromisoformat(raw[:10]) if raw else _far
                except ValueError:
                    return _far
            return sorted(todos, key=_due_key)
        return todos  # manual — preserve DB order

    # ------------------------------------------------------------------
    # Populate
    # ------------------------------------------------------------------

    def populate(self, show_completed: bool = False) -> None:
        """Clear and rebuild the list from the database."""
        self._reorder_enabled = False
        self._list_widget.clear()
        self._item_widgets.clear()

        todos = self._db.get_todos(
            list_name=self._list_name, include_completed=show_completed,
        )
        todos = self._sorted_todos([t for t in todos if self._matches_filter(t)
                                    and (self._owner_filter is None or self._owner_filter(t))])

        for todo in todos:
            item = QListWidgetItem(self._list_widget)
            item.setData(Qt.ItemDataRole.UserRole, todo["id"])
            widget = TodoItemWidget(todo, self._db, dark=self._dark, font_size=self._font_size,
                                    compact=self._compact)
            widget.toggled.connect(self._on_toggled)
            widget.edited.connect(self._on_edited)
            widget.quantity_changed.connect(self._on_quantity_changed)
            widget.deleted.connect(self._on_deleted)
            # detail_saved fires when notes/subtasks auto-save; the panel writes
            # directly to DB so no list rebuild is needed — skip todo_changed to
            # avoid populate() collapsing the expanded row while the user types.
            item.setSizeHint(widget.sizeHint())
            self._list_widget.setItemWidget(item, widget)
            widget.set_list_item(item, self._list_widget)
            self._item_widgets.append(widget)

        # Resize list widget to fit content
        total_h = sum(
            self._list_widget.sizeHintForRow(i) + self._list_widget.spacing()
            for i in range(self._list_widget.count())
        ) + 4
        self._list_widget.setFixedHeight(max(total_h, 10))

        pending = sum(1 for t in todos if not t["completed"])
        self.count_changed.emit(pending)
        self._reorder_enabled = True

        # Refresh "New Task" label and editor to pick up any font size change
        add_color = D_GRAY_TEXT if self._dark else GRAY_TEXT
        self._plus_label.setStyleSheet(
            f"color: {add_color}; font-style: italic; font-size: {self._font_size}px;"
        )
        self._new_task_editor.setStyleSheet(f"font-size: {self._font_size}px;")
        self._new_task_editor.setMinimumHeight(self._font_size + 12)

    def _make_new_task_row(self) -> QWidget:
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(14, 6, 10, 6)
        hl.setSpacing(10)

        self._plus_label = _ClickableLabel("+ New Task")
        self._plus_label.setCursor(Qt.CursorShape.PointingHandCursor)
        add_color = D_GRAY_TEXT if self._dark else GRAY_TEXT
        self._plus_label.setStyleSheet(f"color: {add_color}; font-style: italic; font-size: {self._font_size}px;")

        self._new_task_editor = QLineEdit()
        self._new_task_editor.setObjectName("new_todo_editor")
        self._new_task_editor.setPlaceholderText("Task title…")
        self._new_task_editor.hide()

        _active = [False]  # tracks whether the editor is open

        def _start():
            _active[0] = True
            self._plus_label.hide()
            self._new_task_editor.show()
            # Defer focus so the click event that triggered _start() finishes
            # propagating first — otherwise the parent widget steals focus back.
            QTimer.singleShot(0, self._new_task_editor.setFocus)

        def _commit():
            if not _active[0]:
                return
            _active[0] = False
            title = self._new_task_editor.text().strip()
            self._new_task_editor.blockSignals(True)
            self._new_task_editor.clear()
            self._new_task_editor.hide()
            self._new_task_editor.blockSignals(False)
            self._plus_label.show()
            if title:
                tags = self._new_task_tags(title)
                new_id = self._db.create_todo(
                    title=title, list_name=self._list_name, tags=tags
                )
                if new_id and self._infers_new_task_tags():
                    self._label_in_background(new_id, title, tags)
                QTimer.singleShot(0, self.todo_changed.emit)

        def _cancel():
            if not _active[0]:
                return
            _active[0] = False
            self._new_task_editor.blockSignals(True)
            self._new_task_editor.clear()
            self._new_task_editor.hide()
            self._new_task_editor.blockSignals(False)
            self._plus_label.show()

        self._new_task_editor.returnPressed.connect(_commit)
        self._new_task_editor.editingFinished.connect(
            lambda: _commit() if self._new_task_editor.text().strip() else _cancel()
        )
        self._plus_label.clicked.connect(_start)

        hl.addWidget(self._plus_label)
        hl.addWidget(self._new_task_editor)
        hl.addStretch()
        return row

    # ------------------------------------------------------------------
    # Drag-drop reorder
    # ------------------------------------------------------------------

    def _on_reorder(self, _parent, _start, _end, _dest, _row) -> None:
        if not self._reorder_enabled:
            return
        ids = []
        for i in range(self._list_widget.count()):
            item = self._list_widget.item(i)
            if item:
                todo_id = item.data(Qt.ItemDataRole.UserRole)
                if todo_id is not None:
                    ids.append(todo_id)
        if ids and not self._tag_filter:
            self._db.reorder_todos(self._list_name, ids)

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------

    def _on_toggled(self, todo_id: int, checked: bool) -> None:
        completed_at = datetime.datetime.now().isoformat() if checked else ""
        self._db.update_todo(todo_id, completed=int(checked), completed_at=completed_at)
        QTimer.singleShot(0, self.todo_changed.emit)

    def _on_edited(self, todo_id: int, new_title: str) -> None:
        self._db.update_todo(todo_id, title=new_title)
        # If this task was synced from a calendar event, keep the event title in sync too
        # (a LINKED to-do's event follows inside `update_todo`, DEVQA Q50)
        todo = self._db.get_todo(todo_id)
        if todo and todo.get("source_event_id") and todo.get("source") == "calendar_sync":
            self._db.update_event(todo["source_event_id"], title=new_title)
        QTimer.singleShot(0, self.todo_changed.emit)

    def _on_quantity_changed(self, todo_id: int, quantity: int) -> None:
        self._db.update_todo(todo_id, quantity=quantity)
        QTimer.singleShot(0, self.todo_changed.emit)

    def _on_deleted(self, todo_id: int) -> None:
        self._db.delete_subtasks_for_todo(todo_id)
        self._db.delete_todo(todo_id)
        QTimer.singleShot(0, self.todo_changed.emit)

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        for w in self._item_widgets:
            w.apply_theme(dark)

        # Update "New Task" row colors
        add_color = D_GRAY_TEXT if dark else GRAY_TEXT
        self._plus_label.setStyleSheet(f"color: {add_color}; font-style: italic;")


# ---------------------------------------------------------------------------
# _SortBar — compact segmented sort control
# ---------------------------------------------------------------------------

class _PersonBar(QWidget):
    """Whose to-dos: Everyone · Mine · one chip per person sharing with you
    (DEVQA Q65 — "mixed in, with a filter"). Hidden while nobody shares."""

    person_changed = pyqtSignal(str)   # "" everyone | "me" | an owner's user id

    def __init__(self, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._dark = dark
        self._selected = ""
        self._people: dict = {}
        self._btns: dict = {}
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(14, 2, 14, 4)
        self._row.setSpacing(6)
        self.hide()

    def selected(self) -> str:
        return self._selected

    def set_people(self, people: dict) -> None:
        """{uid: (name, colour)} of everyone whose to-dos are in view."""
        if self._selected not in ("", "me") and self._selected not in people:
            self._selected = ""
        if people == self._people and self._btns:
            self._restyle()
            return
        self._people = dict(people)
        while self._row.count():
            it = self._row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._btns = {}
        lbl = QLabel("Whose:")
        lbl.setStyleSheet("font-size: 11px; color: #888; margin-right: 2px;")
        self._row.addWidget(lbl)
        for key, name in [("", "Everyone"), ("me", "Mine")] + [
                (uid, nc[0] or "?") for uid, nc in sorted(people.items(), key=lambda kv: kv[1][0] or "")]:
            b = QPushButton(name)
            b.setObjectName(f"person_chip_{key or 'all'}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(22)
            b.clicked.connect(lambda _=False, k=key: self._select(k))
            self._btns[key] = b
            self._row.addWidget(b)
        self._row.addStretch(1)
        self.setVisible(bool(people))
        self._restyle()

    def _select(self, key: str) -> None:
        if key == self._selected:
            return
        self._selected = key
        self._restyle()
        self.person_changed.emit(key)

    def _restyle(self) -> None:
        border = D_GRAY_BORDER if self._dark else GRAY_BORDER
        for key, b in self._btns.items():
            dot = (self._people.get(key) or (None, None))[1]
            on = key == self._selected
            edge = f"border-left: 3px solid {dot};" if dot else ""
            b.setStyleSheet(
                f"QPushButton {{ font-size: 11px; padding: 0 10px; border-radius: 11px;"
                f" border: 1px solid {BLUE if on else border}; {edge}"
                f" background: {BLUE if on else 'transparent'};"
                f" color: {'#ffffff' if on else ('#dddddd' if self._dark else '#333333')};"
                f" font-weight: {'600' if on else '400'}; }}")

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        self._restyle()


class _SortBar(QWidget):
    """Three-button segmented control: Manual | Priority | Due Date."""

    sort_changed = pyqtSignal(str)  # emits "manual" | "priority" | "due_date"

    _MODES = [("manual", "Manual"), ("priority", "Priority"), ("due_date", "Due Date")]

    def __init__(self, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._dark = dark
        self._active = "manual"
        self._btns: dict[str, QLabel] = {}

        hl = QHBoxLayout(self)
        hl.setContentsMargins(14, 4, 14, 4)
        hl.setSpacing(0)

        sort_lbl = QLabel("Sort:")
        sort_lbl.setStyleSheet("font-size: 11px; color: #888; margin-right: 6px;")
        hl.addWidget(sort_lbl)

        for i, (mode, label) in enumerate(self._MODES):
            btn = QLabel(label)
            btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(22)
            btn.setContentsMargins(10, 0, 10, 0)
            # Round left end / right end / flat middle
            if i == 0:
                radius = "border-radius: 0; border-top-left-radius: 4px; border-bottom-left-radius: 4px;"
            elif i == len(self._MODES) - 1:
                radius = "border-radius: 0; border-top-right-radius: 4px; border-bottom-right-radius: 4px;"
            else:
                radius = "border-radius: 0;"
            btn.setProperty("_radius", radius)
            btn.mousePressEvent = lambda _e, m=mode: self._select(m)  # type: ignore[assignment]
            self._btns[mode] = btn
            hl.addWidget(btn)

        hl.addStretch()
        self._apply_theme(dark)

    def _select(self, mode: str) -> None:
        if mode == self._active:
            return
        self._active = mode
        self._apply_theme(self._dark)
        self.sort_changed.emit(mode)

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        border = D_GRAY_BORDER if dark else GRAY_BORDER
        inactive_bg = D_GRAY_BG if dark else GRAY_BG
        inactive_fg = D_GRAY_TEXT if dark else GRAY_TEXT
        for mode, btn in self._btns.items():
            radius = btn.property("_radius") or ""
            if mode == self._active:
                btn.setStyleSheet(
                    f"background: {BLUE}; color: #ffffff; font-size: 11px; font-weight: 600;"
                    f" border: 1px solid {BLUE}; {radius}"
                )
            else:
                btn.setStyleSheet(
                    f"background: {inactive_bg}; color: {inactive_fg}; font-size: 11px;"
                    f" border: 1px solid {border}; {radius}"
                )

    def apply_theme(self, dark: bool) -> None:
        self._apply_theme(dark)


# ---------------------------------------------------------------------------
# _TagBar — filter chips (All | tags… | Untagged | +) and the "tag mode" combo
# ---------------------------------------------------------------------------

class _TagBar(QWidget):
    """Tag filter strip plus a "New tasks get:" combo (tag mode)."""

    filter_changed   = pyqtSignal(list)  # selected keys (tag names / UNTAGGED_KEY); empty = all
    auto_tag_changed = pyqtSignal(str)  # "" | tag name
    tags_changed     = pyqtSignal()     # palette edited (add/delete)

    def __init__(self, db, dark: bool = False, auto_tag: str = "", parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._dark = dark
        self._active: list[str] = []   # multi-select; empty = "All"
        self._auto_tag = auto_tag
        self._chips: dict[str, QLabel] = {}

        vl = QVBoxLayout(self)
        vl.setContentsMargins(14, 2, 14, 6)
        vl.setSpacing(4)

        # Row 1: filter chips (scrolls horizontally when there are many tags)
        chips_host = QWidget()
        hl = QHBoxLayout(chips_host)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)

        self._filter_lbl = QLabel("Show:")
        hl.addWidget(self._filter_lbl)
        # "How are tags chosen?" (TASKS 72e): the same words the phone shows.
        self._explain_btn = QToolButton()
        self._explain_btn.setObjectName("tags_explain_btn")
        from assistant.calendar_ui import icons as _icons
        self._explain_btn.setIcon(_icons.icon("help_circle", None, 14))
        self._explain_btn.setToolTip("How are tags chosen?")
        self._explain_btn.setAutoRaise(True)
        self._explain_btn.clicked.connect(lambda _c=False: self._show_explain())
        hl.addWidget(self._explain_btn)

        self._chip_layout = QHBoxLayout()
        self._chip_layout.setSpacing(6)
        hl.addLayout(self._chip_layout)

        self._add_btn = QLabel("+")
        self._add_btn.setToolTip("New tag")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._add_btn.setFixedSize(20, 20)
        self._add_btn.mousePressEvent = lambda _e: self._on_add_tag()  # type: ignore[assignment]
        hl.addWidget(self._add_btn)
        hl.addStretch()

        self._chips_scroll = QScrollArea()
        self._chips_scroll.setWidgetResizable(True)
        self._chips_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._chips_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._chips_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._chips_scroll.setWidget(chips_host)
        self._chips_scroll.setFixedHeight(30)
        self._chips_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        chips_host.setStyleSheet("background: transparent;")
        vl.addWidget(self._chips_scroll)

        # Row 2: tag mode
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(6)
        self._mode_lbl = QLabel("Tag mode — new tasks get:")
        mode_row.addWidget(self._mode_lbl)
        self._mode_combo = QComboBox()
        self._mode_combo.setFixedWidth(130)
        self._mode_combo.setToolTip(
            "Every task you add (here, by voice, or from the iPhone when it\n"
            "doesn't pick a tag itself) is automatically given this tag."
        )
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self._mode_combo)
        self._mode_hint = QLabel("")
        mode_row.addWidget(self._mode_hint)
        mode_row.addStretch()
        vl.addLayout(mode_row)

        self.reload()

    # -- public ---------------------------------------------------------


    def _show_explain(self) -> None:
        from PyQt6.QtWidgets import QMessageBox

        from assistant.actions.todo import tagging
        try:
            from assistant.config import load_config
            text = tagging.explain(load_config())
        except Exception:        # noqa: BLE001
            text = tagging.explain()
        box = QMessageBox(self)
        box.setObjectName("tags_explain_box")
        box.setWindowTitle("How tags are chosen")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.open()
    def auto_tag(self) -> str:
        return self._auto_tag

    def reload(self) -> None:
        """Rebuild chips + combo from the DB palette."""
        for chip in self._chips.values():
            self._chip_layout.removeWidget(chip)
            chip.deleteLater()
        self._chips.clear()

        tags = self._db.get_tags()
        names = {t["name"].lower() for t in tags}
        pruned = [k for k in self._active if k == UNTAGGED_KEY or k.lower() in names]
        if pruned != self._active:
            self._active = pruned
            self.filter_changed.emit(list(self._active))
        if self._auto_tag and self._auto_tag.lower() not in names:
            self._auto_tag = ""
            self.auto_tag_changed.emit("")

        self._make_chip("", "All")
        for t in tags:
            self._make_chip(t["name"], t["name"], builtin=bool(t.get("builtin")))
        self._make_chip(UNTAGGED_KEY, "Untagged")

        self._mode_combo.blockSignals(True)
        self._mode_combo.clear()
        self._mode_combo.addItem("Off", "")
        for t in tags:
            self._mode_combo.addItem(t["name"], t["name"])
        idx = self._mode_combo.findData(self._auto_tag)
        self._mode_combo.setCurrentIndex(max(idx, 0))
        self._mode_combo.blockSignals(False)

        self._apply_theme(self._dark)

    def apply_theme(self, dark: bool) -> None:
        self._apply_theme(dark)

    # -- internal -------------------------------------------------------

    def _make_chip(self, key: str, label: str, builtin: bool = True) -> None:
        chip = QLabel(label)
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setFixedHeight(20)
        chip.setProperty("_key", key)
        chip.setProperty("_builtin", builtin)
        chip.mousePressEvent = lambda e, k=key: self._on_chip_press(e, k)  # type: ignore[assignment]
        self._chip_layout.addWidget(chip)
        self._chips[key] = chip

    def _on_chip_press(self, event, key: str) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._chip_menu(event, key)
            return
        self._toggle(key)

    def _toggle(self, key: str) -> None:
        """Click a tag to add/remove it from the active set; "All" clears."""
        if key == "":
            if not self._active:
                return
            self._active = []
        elif key in self._active:
            self._active = [k for k in self._active if k != key]
        else:
            self._active = self._active + [key]
        self._apply_theme(self._dark)
        self.filter_changed.emit(list(self._active))

    def _select(self, key: str) -> None:
        """Make `key` the only active filter ("" = All)."""
        want = [key] if key else []
        if want == self._active:
            return
        self._active = want
        self._apply_theme(self._dark)
        self.filter_changed.emit(list(self._active))

    def _chip_menu(self, event, key: str) -> None:
        if key in ("", UNTAGGED_KEY):
            return
        menu = QMenu(self)
        if self._auto_tag.lower() == key.lower():
            mode_act = menu.addAction("Stop tag mode")
        else:
            mode_act = menu.addAction(f"Tag mode: new tasks get \u201c{key}\u201d")
        chip = self._chips.get(key)
        del_act = None
        if chip is not None and not chip.property("_builtin"):
            menu.addSeparator()
            del_act = menu.addAction("Delete tag")
        action = menu.exec(event.globalPosition().toPoint())
        if action is mode_act:
            idx = self._mode_combo.findData("" if self._auto_tag.lower() == key.lower() else key)
            self._mode_combo.setCurrentIndex(max(idx, 0))
        elif del_act is not None and action is del_act:
            self._db.delete_tag(key)
            self.reload()
            self.tags_changed.emit()

    def _on_add_tag(self) -> None:
        from PyQt6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "New tag", "Tag name:")
        name = (name or "").strip()
        if ok and name:
            self._db.create_tag(name)
            self.reload()
            self.tags_changed.emit()
            self._select(name)

    def _on_mode_changed(self, _idx: int) -> None:
        tag = self._mode_combo.currentData() or ""
        if tag == self._auto_tag:
            return
        self._auto_tag = tag
        self._apply_theme(self._dark)
        self.auto_tag_changed.emit(tag)

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        colors = _tag_colors(self._db)
        border = D_GRAY_BORDER if dark else GRAY_BORDER
        bg = D_WHITE if dark else WHITE
        text = D_GRAY_DARK if dark else GRAY_DARK
        muted = D_GRAY_TEXT if dark else GRAY_TEXT
        for key, chip in self._chips.items():
            if key == "":
                color = BLUE
            elif key == UNTAGGED_KEY:
                color = "#8a8a8a"
            else:
                color = _tag_color(colors, key)
            selected = (key in self._active) if key else not self._active
            style = _chip_style(color, selected)
            if key == self._auto_tag and key:
                style += " text-decoration: underline;"
            chip.setStyleSheet(style)
        for lbl in (self._filter_lbl, self._mode_lbl):
            lbl.setStyleSheet(f"font-size: 11px; color: {muted};")
        if self._auto_tag:
            self._mode_hint.setText("● on")
            self._mode_hint.setStyleSheet(f"font-size: 10px; color: {BLUE}; font-weight: 600;")
        else:
            self._mode_hint.setText("")
        self._add_btn.setStyleSheet(
            f"color: {muted}; border: 1px dashed {border}; border-radius: 10px; font-size: 13px;"
        )
        active_border = BLUE if self._auto_tag else border
        self._mode_combo.setStyleSheet(
            f"QComboBox {{ background: {bg}; color: {text}; border: 1px solid {active_border}; "
            f"border-radius: 4px; padding: 1px 6px; font-size: 11px; }}"
        )


# ---------------------------------------------------------------------------
# SectionHeader — bold title + sync badge + gear menu + clear-completed button
# ---------------------------------------------------------------------------

class SectionHeader(QWidget):
    """Section header with title, task count, optional sync button, gear menu, and clear-completed."""

    sync_now_clicked    = pyqtSignal()
    sync_mode_changed   = pyqtSignal(str)
    clear_completed_clicked = pyqtSignal()

    def __init__(self, title: str, show_sync_button: bool = False,
                 show_sync_gear: bool = False,
                 dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._dark = dark
        self._font_size = 13
        hl = QHBoxLayout(self)
        hl.setContentsMargins(14, 12, 12, 4)
        hl.setSpacing(6)

        # Bold section title
        self._title_lbl = QLabel(title)
        font = QFont()
        font.setPointSize(self._font_size)
        font.setBold(True)
        self._title_lbl.setFont(font)
        hl.addWidget(self._title_lbl)

        # Count badge
        self._count_lbl = QLabel()
        self._count_lbl.hide()
        hl.addWidget(self._count_lbl)

        # Sync badge (hidden by default)
        self._sync_badge = QLabel("synced")
        self._sync_badge.hide()
        hl.addWidget(self._sync_badge)

        hl.addStretch()

        # Clear Completed button (hidden until there are completed tasks)
        self._clear_btn = QPushButton("Clear Completed")
        self._clear_btn.setToolTip("Delete all completed tasks in this section")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.setFixedHeight(22)
        self._clear_btn.hide()
        self._clear_btn.clicked.connect(self.clear_completed_clicked.emit)
        hl.addWidget(self._clear_btn)

        self._sync_btn = None
        if show_sync_button:
            self._sync_btn = QPushButton("Sync Today")
            from assistant.calendar_ui import icons as _icons
            self._sync_btn.setIcon(_icons.icon("refresh", None, 14))
            self._sync_btn.setToolTip("Pull today's calendar events into this list")
            self._sync_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._sync_btn.setFixedHeight(26)
            self._sync_btn.clicked.connect(self.sync_now_clicked.emit)
            hl.addWidget(self._sync_btn)

        self._gear_btn = None
        if show_sync_gear:
            self._gear_btn = QPushButton()
            from assistant.calendar_ui import icons as _icons
            self._gear_btn.setIcon(_icons.icon("gear", None, 15))
            self._gear_btn.setFixedSize(24, 24)
            self._gear_btn.setToolTip("Sync settings")
            self._gear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._gear_btn.clicked.connect(self._show_sync_menu)
            hl.addWidget(self._gear_btn)

        self._apply_theme(dark)

    def set_count(self, n: int) -> None:
        if n > 0:
            self._count_lbl.setText(str(n))
            self._count_lbl.show()
        else:
            self._count_lbl.hide()

    def set_synced(self, synced: bool) -> None:
        self._sync_badge.setVisible(synced)

    def set_has_completed(self, has_completed: bool) -> None:
        """Show or hide the Clear Completed button."""
        self._clear_btn.setVisible(has_completed)

    def _show_sync_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Sync today's calendar events here",
                       lambda: self.sync_mode_changed.emit("today"))
        menu.addAction("Sync upcoming week to General list",
                       lambda: self.sync_mode_changed.emit("general"))
        menu.addSeparator()
        menu.addAction("Clear synced tasks",
                       lambda: self.sync_mode_changed.emit("off"))
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        text = D_GRAY_DARK if dark else GRAY_DARK
        self._title_lbl.setStyleSheet(f"color: {text};")
        font = self._title_lbl.font()
        font.setPointSize(self._font_size)
        self._title_lbl.setFont(font)

        destructive = DESTRUCTIVE_DARK if dark else DESTRUCTIVE
        hover_bg = D_GRAY_BG if dark else GRAY_BG

        self._count_lbl.setStyleSheet(
            f"color: {ON_ACCENT}; background-color: {BLUE}; border-radius: 8px;"
            f" font-size: 10px; font-weight: 600; padding: 1px 6px;"
        )
        self._sync_badge.setStyleSheet(
            f"color: {BLUE}; font-size: 10px; padding: 1px 6px;"
            f" border: 1px solid {BLUE}; border-radius: 8px;"
        )
        self._clear_btn.setStyleSheet(f"""
            QPushButton {{
                color: {destructive}; background: transparent;
                border: 1px solid {destructive}; border-radius: 4px;
                padding: 0 8px; font-size: 10px;
            }}
            QPushButton:hover {{ background-color: {destructive}; color: {ON_ACCENT}; }}
        """)
        if self._sync_btn is not None:
            self._sync_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {BLUE};
                    color: {ON_ACCENT};
                    border: none;
                    border-radius: 5px;
                    padding: 0 10px;
                    font-size: 11px;
                }}
                QPushButton:hover {{ background-color: {BLUE_HOVER}; }}
                QPushButton:pressed {{ background-color: {BLUE_DARK}; }}
            """)
        if self._gear_btn is not None:
            self._gear_btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; font-size: 13px; color: {text}; }}"
                f"QPushButton:hover {{ background-color: {hover_bg}; border-radius: 4px; }}"
            )

    def apply_theme(self, dark: bool) -> None:
        self._apply_theme(dark)


# ---------------------------------------------------------------------------
# TodoView — top-level widget
# ---------------------------------------------------------------------------

class TodoView(FeaturePanel):
    feature_name = "tasks"

    """
    Apple Reminders-style todo panel with two sections: Today and General.
    Integrates with CalendarDB for persistence and supports calendar sync.
    """

    def __init__(self, db, config=None, parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._config = config
        self._dark = False
        self._show_completed = config.todo.show_completed if config else False
        self._sync_mode = config.todo.sync.mode if config else "off"
        self._auto_tag = getattr(config.todo, "auto_tag", "") if config else ""
        self._auto_tag_infer = getattr(config.todo, "auto_tag_infer", True) if config else True
        self._ui_config = config.ui if config else None
        self._build_ui()

    # ------------------------------------------------------------------
    # Build UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        self._scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(0, 0, 0, 16)
        self._content_layout.setSpacing(0)

        # ── Sort bar ──
        self._sort_bar = _SortBar(dark=self._dark)
        self._sort_bar.sort_changed.connect(self._on_sort_changed)
        self._content_layout.addWidget(self._sort_bar)

        # ── Tag bar (filter chips + tag mode) ──
        self._tag_bar = _TagBar(self._db, dark=self._dark, auto_tag=self._auto_tag)
        self._tag_bar.filter_changed.connect(self._on_tag_filter_changed)
        self._tag_bar.auto_tag_changed.connect(self._on_auto_tag_changed)
        self._tag_bar.tags_changed.connect(self.refresh)
        self._content_layout.addWidget(self._tag_bar)

        # ── Whose (DEVQA Q65): Everyone · Mine · each person sharing ──
        self._person_bar = _PersonBar(dark=self._dark)
        self._person_bar.person_changed.connect(lambda _k: self.refresh())
        self._content_layout.addWidget(self._person_bar)

        # ── Today section ──
        self._today_header = SectionHeader(
            "Today", show_sync_button=True, show_sync_gear=True, dark=self._dark
        )
        self._today_header.sync_now_clicked.connect(self._on_sync_now)
        self._today_header.sync_mode_changed.connect(self._on_sync_mode_changed)
        self._today_header.clear_completed_clicked.connect(
            lambda: self._clear_completed("today")
        )
        self._content_layout.addWidget(self._today_header)

        self._today_list = TodoListWidget(self._db, "today", dark=self._dark)
        self._today_list.set_auto_tag(self._auto_tag, self._auto_tag_infer)
        self._today_list.todo_changed.connect(self.refresh)
        self._today_list.count_changed.connect(self._today_header.set_count)
        self._content_layout.addWidget(self._today_list)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {GRAY_BORDER};")
        self._content_layout.addWidget(sep)

        # ── General section ──
        self._general_header = SectionHeader("General", dark=self._dark)
        self._general_header.clear_completed_clicked.connect(
            lambda: self._clear_completed("general")
        )
        self._content_layout.addWidget(self._general_header)

        self._general_list = TodoListWidget(self._db, "general", dark=self._dark)
        self._general_list.set_auto_tag(self._auto_tag, self._auto_tag_infer)
        self._general_list.todo_changed.connect(self.refresh)
        self._general_list.count_changed.connect(self._general_header.set_count)
        self._content_layout.addWidget(self._general_list)

        # ── One section per person, when "group shared to-dos by person" is on
        self._people_box = QWidget()
        self._people_layout = QVBoxLayout(self._people_box)
        self._people_layout.setContentsMargins(0, 0, 0, 0)
        self._people_layout.setSpacing(0)
        self._people_sections: list = []
        self._content_layout.addWidget(self._people_box)

        self._content_layout.addStretch()

        scroll.setWidget(content)
        root.addWidget(scroll)

        self.refresh()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def reveal(self, todo_id: int) -> bool:
        """Scroll this to-do into view and flash it (TASKS 70). False when it
        is not shown (done, with completed ones hidden)."""
        for w in self.findChildren(TodoItemWidget):
            if w._todo.get("id") == todo_id and w.isVisibleTo(self):
                self._scroll.ensureWidgetVisible(w)
                w.setFocus()
                old = w.styleSheet()
                w.setStyleSheet(old + " TodoItemWidget { background: rgba(255, 200, 0, 0.35); }")
                QTimer.singleShot(1500, lambda w=w, old=old: w.setStyleSheet(old))
                return True
        return False

    def reload(self) -> None:
        """The FeaturePanel contract verb; this panel calls its own `refresh`.

        The window used to call `refresh()` on this panel and `reload()` on
        Timer and Workout — so its refresh path reached Tasks and nothing
        else. One verb for the registry, the old name kept for the callers
        that already use it.
        """
        self.refresh()

    def refresh(self) -> None:
        """Reload todos from DB and repopulate both lists — and, with users,
        decide whose rows each list shows (DEVQA Q65): mixed in, filtered to
        one person, or with shared to-dos grouped into a section per person."""
        people = self._shared_people()
        self._person_bar.set_people(people)
        who = self._person_bar.selected()
        group = bool(people) and self._group_by_owner()

        def own(t):
            return not t.get("shared")
        if who == "me":
            main = own
        elif who:
            main = lambda t, u=who: t.get("owner_id") == u      # noqa: E731
        elif group:
            main = own
        else:
            main = None
        for lst in (self._today_list, self._general_list):
            lst.set_owner_filter(main)
            lst.set_can_add(who in ("", "me"))
            lst._update_drag_enabled()
        self._today_list.populate(self._show_completed)
        self._general_list.populate(self._show_completed)
        self._rebuild_people(people if group and not who else {})
        self._apply_sync_badge()
        self._update_clear_buttons()

    def showEvent(self, event) -> None:
        # the grouping is a setting on the Account tab; coming back here must
        # show it without waiting for the next database change
        super().showEvent(event)
        self.refresh()

    def _shared_people(self) -> dict:
        """{owner id: (name, colour)} of everyone whose to-dos are in view."""
        try:
            rows = self._db.get_todos(list_name=None, include_completed=True)
        except Exception:                                   # noqa: BLE001
            return {}
        return {t["owner_id"]: (t.get("owner_name") or "", t.get("owner_color") or "")
                for t in rows if t.get("shared") and t.get("owner_id")}

    @staticmethod
    def _group_by_owner() -> bool:
        from assistant import users
        from assistant.users import registry
        uid = users.current()
        if not uid or not registry.exists():
            return False
        return bool(((registry.get(uid) or {}).get("settings") or {}).get("todos_group_by_owner"))

    def _rebuild_people(self, people: dict) -> None:
        for w in self._people_sections:
            self._people_layout.removeWidget(w)
            w.deleteLater()
        self._people_sections = []
        for uid, (name, _colour) in sorted(people.items(), key=lambda kv: kv[1][0]):
            header = SectionHeader(name or "Shared", dark=self._dark)
            lst = TodoListWidget(self._db, None, dark=self._dark)
            lst._font_size = self._today_list._font_size
            lst._compact = self._today_list._compact
            lst.set_owner_filter(lambda t, u=uid: t.get("owner_id") == u)
            lst.set_can_add(False)
            lst.set_fixed_order(True)
            lst.count_changed.connect(header.set_count)
            lst.todo_changed.connect(lambda: QTimer.singleShot(0, self.refresh))
            self._people_layout.addWidget(header)
            self._people_layout.addWidget(lst)
            self._people_sections += [header, lst]
            lst.populate(self._show_completed)

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        bg = D_WHITE if dark else WHITE
        self.setStyleSheet(f"background-color: {bg};")
        self._sort_bar.apply_theme(dark)
        self._tag_bar.apply_theme(dark)
        self._person_bar.apply_theme(dark)
        self._general_header.apply_theme(dark)
        self._today_list.apply_theme(dark)
        self._general_list.apply_theme(dark)
        self.refresh()

    def apply_ui_config(self, ui_config) -> None:
        self._ui_config = ui_config
        fs = ui_config.font_tasks
        self._today_header._font_size = fs
        self._general_header._font_size = fs
        self._today_list._font_size = fs
        self._general_list._font_size = fs
        from assistant.calendar_ui import view_prefs as _vp
        self._today_list._compact = self._general_list._compact = _vp.dense(ui_config)
        self._today_header.apply_theme(self._dark)
        self._general_header.apply_theme(self._dark)
        self.refresh()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _on_sort_changed(self, mode: str) -> None:
        self._today_list.set_sort_mode(mode)
        self._general_list.set_sort_mode(mode)
        self.refresh()

    def _on_tag_filter_changed(self, tags: list) -> None:
        self._today_list.set_tag_filter(list(tags))
        self._general_list.set_tag_filter(list(tags))
        self.refresh()

    def _on_auto_tag_changed(self, tag: str) -> None:
        self._auto_tag = tag
        self._today_list.set_auto_tag(tag, self._auto_tag_infer)
        self._general_list.set_auto_tag(tag, self._auto_tag_infer)
        if self._config is not None:
            self._config.todo.auto_tag = tag
            self._write_todo_config_key("auto_tag", tag)

    def _write_todo_config_key(self, key: str, value: str) -> None:
        """Persist a scalar under the top-level `todo:` block of config.yaml."""
        import os
        import re

        # MACALENDAR_CONFIG first (config_store.CONFIG_PATH): the cwd-relative
        # path made a UI test that clicked tag mode or the sync mode write the
        # REAL config.yaml — and two suites at once tore it (2026-10-06).
        from assistant.config_store import CONFIG_PATH as config_path
        if not os.path.exists(config_path):
            return
        try:
            with open(config_path) as f:
                txt = f.read()
            block = re.search(r"^todo:\n((?:[ \t]+.*\n|\n)*)", txt, flags=re.MULTILINE)
            if block is None:
                txt = txt.rstrip("\n") + f'\n\ntodo:\n  {key}: "{value}"\n'
            else:
                body = block.group(1)
                pat = re.compile(rf"^([ \t]+{key}:\s*)(\"[^\"]*\"|'[^']*'|[^#\n]*)", re.MULTILINE)
                if pat.search(body):
                    new_body = pat.sub(lambda m: m.group(1) + f'"{value}"', body, count=1)
                else:
                    new_body = f'  {key}: "{value}"\n' + body
                txt = txt[: block.start(1)] + new_body + txt[block.end(1):]
            with open(config_path, "w") as f:
                f.write(txt)
        except Exception:
            pass

    def _update_clear_buttons(self) -> None:
        today_todos = self._db.get_todos(list_name="today", include_completed=True)
        general_todos = self._db.get_todos(list_name="general", include_completed=True)
        self._today_header.set_has_completed(any(t["completed"] for t in today_todos))
        self._general_header.set_has_completed(any(t["completed"] for t in general_todos))

    def _clear_completed(self, list_name: str) -> None:
        self._db.delete_completed_todos(list_name=list_name)
        self.refresh()

    def _apply_sync_badge(self) -> None:
        synced = self._sync_mode != "off"
        self._today_header.set_synced(synced and self._sync_mode == "today")

    def _on_sync_now(self) -> None:
        count = self._db.sync_calendar_to_todos(list_name="today")
        self._sync_mode = "today"
        if self._config is not None:
            self._config.todo.sync.mode = "today"
            self._write_sync_mode_to_config("today")
        self.refresh()
        if hasattr(self._today_header, "_sync_btn"):
            btn = self._today_header._sync_btn
            btn.setText(f"✓ {count} synced" if count else "✓ Up to date")
            QTimer.singleShot(2000, lambda: btn.setText("Sync Today"))

    def _on_sync_mode_changed(self, mode: str) -> None:
        self._sync_mode = mode
        if mode == "off":
            self._db.delete_todos_by_source("calendar_sync")
        else:
            self._db.sync_calendar_to_todos(list_name=mode)
        if self._config is not None:
            self._config.todo.sync.mode = mode
            self._write_sync_mode_to_config(mode)
        self.refresh()

    def _write_sync_mode_to_config(self, mode: str) -> None:
        import os
        import re

        # MACALENDAR_CONFIG first (config_store.CONFIG_PATH): the cwd-relative
        # path made a UI test that clicked tag mode or the sync mode write the
        # REAL config.yaml — and two suites at once tore it (2026-10-06).
        from assistant.config_store import CONFIG_PATH as config_path
        if not os.path.exists(config_path):
            return
        try:
            with open(config_path) as f:
                txt = f.read()
            txt = re.sub(
                r'(todo:.*?sync:.*?mode:\s*")[^"]*(")',
                lambda m: m.group(1) + mode + m.group(2),
                txt,
                flags=re.DOTALL,
            )
            with open(config_path, "w") as f:
                f.write(txt)
        except Exception:
            pass
