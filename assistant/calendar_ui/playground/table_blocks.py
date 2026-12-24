"""Two blocks for a tab that WORKS ON a table rather than lists items: `grid`
(a table whose columns come with the data: sort, choose columns, copy,
export, a row's why) and `drop` (files dropped, chosen or pasted, sent
through one upload action). Registered into `blocks.BLOCKS` like every other
block; nothing here knows which tab uses them.
"""
from __future__ import annotations

import csv
import io
import os

from PyQt6 import sip
from PyQt6.QtCore import QBuffer, QEvent, QIODevice, QPoint, Qt
from PyQt6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
)

from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.playground.blocks import BlockView, _soft, block, plain

#: a grid shows at least this many rows before it scrolls inside the tab
GRID_MIN_ROWS = 10
#: and at most this many before its own scroll bar takes over
GRID_MAX_ROWS = 30
GRID_ROW_PX = 30


def _tone(ctx) -> dict:
    dark = ctx.dark
    return {"line": _styles.D_GRAY_BORDER if dark else _styles.GRAY_BORDER,
            "panel": _styles.D_GRAY_LIGHT if dark else "#ffffff",
            "stripe": "#17181d" if dark else "#f7f6f2",
            "head": _styles.D_GRAY_TEXT if dark else _styles.GRAY_TEXT,
            "ink": _styles.D_GRAY_DARK if dark else _styles.GRAY_DARK,
            "accent": _styles.BLUE}


class _Cell(QTableWidgetItem):
    """A cell that sorts by its value (a number as a number), not its text."""

    def __init__(self, text: str, key) -> None:
        super().__init__(text)
        self.key = key

    def __lt__(self, other):  # noqa: D105
        a, b = self.key, getattr(other, "key", other.text())
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        if isinstance(a, (int, float)) != isinstance(b, (int, float)):
            return isinstance(a, (int, float))          # numbers before text
        return str(a).lower() < str(b).lower()


class _StayOpenMenu(QMenu):
    """A menu whose ticks can be flipped one after another without it closing."""

    def mouseReleaseEvent(self, ev):  # noqa: N802
        act = self.activeAction()
        if act is not None and act.isCheckable():
            act.trigger()
            return
        super().mouseReleaseEvent(ev)


@block("grid")
class Grid(BlockView):
    """The table as the source sends it: a summary line, the ranking's notes,
    Columns / Copy / Export, then the rows; a header click sorts on screen,
    a row's `why` is its tooltip."""

    def build(self):
        t = _tone(self.ctx)
        d = self.data
        self.columns = [c for c in d.get("columns") or [] if isinstance(c, dict)]
        rows = [r for r in d.get("rows") or [] if isinstance(r, dict)]
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.summary = plain(str(d.get("summary") or ""))
        self.summary.setObjectName("pg_grid_summary")
        self.summary.setStyleSheet(f"font-weight: 600; color: {t['ink']};")
        # the summary over the tools when the window is narrow, beside them when wide
        self.summary.setMinimumWidth(220)
        bar.addWidget(self.summary, 1)
        self.cols_btn = None
        choose = [c for c in d.get("choose") or [] if isinstance(c, dict)]
        if self.spec.get("columns", True) and choose and d.get("show_action"):
            self.cols_btn = QToolButton()
            self.cols_btn.setObjectName("pg_grid_columns")
            on = sum(bool(c.get("on")) for c in choose)
            self.cols_btn.setText(f"Columns: all {len(choose)} ▾" if on == len(choose)
                                  else f"Columns: {on} of {len(choose)} ▾")
            self.cols_btn.clicked.connect(lambda _=False: self._open_columns(choose))
            bar.addWidget(self.cols_btn)
        if rows and self.spec.get("copy_rows", True):
            b = QPushButton("Copy")
            b.setObjectName("pg_grid_copy")
            b.setToolTip("Copy the rows as shown, to paste into a sheet")
            b.clicked.connect(lambda _=False: self.copy())
            bar.addWidget(b)
        if rows and self.spec.get("export", True):
            b = QPushButton("Export CSV…")
            b.setObjectName("pg_grid_export")
            b.clicked.connect(lambda _=False: self.export())
            bar.addWidget(b)
        if rows or self.summary.text():
            self.lay.addLayout(bar)
        for name, text, colour in (("pg_grid_error", d.get("error"), "#c62828"),
                                   ("pg_grid_notes", "\n".join(map(str, d.get("notes") or [])), t["head"])):
            if text:
                lab = plain(str(text))
                lab.setObjectName(name)
                lab.setStyleSheet(f"color: {colour}; font-size: 12px;")
                self.lay.addWidget(lab)
        missing = [str(m) for m in d.get("missing") or []]
        if missing:
            row = QHBoxLayout()
            lab = plain("Not in the table: " + ", ".join(missing))
            lab.setObjectName("pg_grid_missing")
            lab.setStyleSheet(f"color: {t['head']}; font-size: 12px;")
            lab.hide()
            tog = QToolButton()
            tog.setObjectName("pg_grid_missing_toggle")
            tog.setText(f"show the {len(missing)} numbers not in the table")
            tog.setAutoRaise(True)
            tog.clicked.connect(lambda _=False: (lab.setVisible(not lab.isVisible()), tog.setText(
                "hide" if lab.isVisible() else f"show the {len(missing)} numbers not in the table")))
            row.addWidget(tog)
            row.addStretch(1)
            self.lay.addLayout(row)
            self.lay.addWidget(lab)
        if not rows:
            empty = plain(str(self.spec.get("empty") or "Nothing here yet."))
            empty.setObjectName("pg_grid_empty")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {t['head']}; padding: 22px; border: 1px dashed {t['line']};"
                                "border-radius: 10px;")
            self.table, self._wide = None, None
            self.lay.addWidget(empty)
            return
        g = QTableWidget(len(rows), len(self.columns))
        self.table = g
        g.setObjectName("pg_grid_table")
        g.setHorizontalHeaderLabels([str(c.get("label") or c.get("key")) for c in self.columns])
        g.verticalHeader().hide()
        g.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        g.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        g.setAlternatingRowColors(True)
        g.setShowGrid(False)
        g.setWordWrap(False)
        g.verticalHeader().setDefaultSectionSize(GRID_ROW_PX)
        head = g.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        # the first text column takes the spare width (a name), else the last one
        wide = next((j for j, c in enumerate(self.columns) if c.get("kind") != "number" and not c.get("pinned")),
                    None)
        head.setStretchLastSection(wide is None)
        self._wide = wide
        head.setHighlightSections(False)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        for j, c in enumerate(self.columns):
            hi = g.horizontalHeaderItem(j)
            if hi is not None:
                hi.setTextAlignment(right if c.get("kind") == "number" else left)
        for i, r in enumerate(rows):
            cells = r.get("cells") or {}
            why = str(r.get("why") or "")
            for j, c in enumerate(self.columns):
                cell = cells.get(c.get("key")) or {}
                it = _Cell(str(cell.get("text", "")), cell.get("sort", cell.get("text", "")))
                it.setTextAlignment(right if c.get("kind") == "number" else left)
                if c.get("pinned"):
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                if why:
                    it.setToolTip(why)
                g.setItem(i, j, it)
        g.setSortingEnabled(True)
        g.sortItems(0, Qt.SortOrder.AscendingOrder)
        shown = max(GRID_MIN_ROWS, min(len(rows), GRID_MAX_ROWS))
        # room for a sideways scroll bar, read from the style (never the bar itself: test_owned_scrollbars)
        extra = head.sizeHint().height() + g.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) + 8
        g.setMinimumHeight(min(len(rows), shown) * GRID_ROW_PX + extra)
        if len(rows) > GRID_MAX_ROWS:
            g.setMaximumHeight(GRID_MAX_ROWS * GRID_ROW_PX + extra)
        g.setStyleSheet(
            f"QTableWidget#pg_grid_table {{ background: {t['panel']}; alternate-background-color: {t['stripe']};"
            f" border: 1px solid {t['line']}; border-radius: 10px; color: {t['ink']}; }}"
            f" QTableWidget#pg_grid_table::item {{ padding: 0 10px; }}"
            f" QTableWidget#pg_grid_table::item:selected {{ background: {_soft(t['accent'], 0.22)}; color: {t['ink']}; }}"
            f" QHeaderView::section {{ background: transparent; border: none; border-bottom: 1px solid {t['line']};"
            f" padding: 6px 10px; color: {t['head']}; font-weight: 600; }}")
        self.lay.addWidget(g)
        g.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802 - Qt's name
        """The wide column takes the spare width only when there is some: on a
        narrow window every column keeps its text and the table scrolls."""
        if obj is self.table and ev.type() == QEvent.Type.Resize and self._wide is not None:
            head = self.table.horizontalHeader()
            head.setSectionResizeMode(self._wide, QHeaderView.ResizeMode.ResizeToContents)
            need = sum(head.sectionSize(j) for j in range(head.count()))
            if self.table.viewport().width() > need:
                head.setSectionResizeMode(self._wide, QHeaderView.ResizeMode.Stretch)
        return False

    # ------------------------------------------------------------ columns
    def _open_columns(self, choose: list) -> None:
        menu = _StayOpenMenu(self)
        menu.setObjectName("pg_grid_columns_menu")
        picked = {str(c["key"]) for c in choose if c.get("on")}
        pinned = ", ".join(str(c.get("label")) for c in self.columns if c.get("pinned") and c.get("key")[:1] != "_")
        every = menu.addAction("Show all")
        every.triggered.connect(lambda _=False: self.keep_columns([str(c["key"]) for c in choose]))
        only = menu.addAction(f"Only {pinned}" if pinned else "None")
        only.triggered.connect(lambda _=False: self.keep_columns([]))
        menu.addSeparator()
        for c in choose:
            act = menu.addAction(str(c.get("label") or c.get("key")))
            act.setCheckable(True)
            act.setChecked(str(c["key"]) in picked)
            act.toggled.connect(lambda on, k=str(c["key"]): (picked.add(k) if on else picked.discard(k)))
        menu.aboutToHide.connect(lambda: self._columns_closed(choose, picked))
        self.columns_menu = menu
        btn = self.cols_btn
        menu.popup(btn.mapToGlobal(QPoint(0, btn.height())))

    def _columns_closed(self, choose: list, picked: set) -> None:
        before = {str(c["key"]) for c in choose if c.get("on")}
        if picked != before:
            self.keep_columns([str(c["key"]) for c in choose if str(c["key"]) in picked])

    def keep_columns(self, keys: list[str]) -> None:
        """Which columns show, kept through the source's own action (then read again)."""
        action = str(self.data.get("show_action") or "")
        if action and self.ctx.ask is not None:
            self.ctx.ask(action, {"show": keys}, self.data.get("keep"), reload=True)

    # ------------------------------------------------------------ copy / export
    def visible_rows(self) -> list[list[str]]:
        """The rows as shown — header first, in the on-screen order."""
        g = self.table
        if g is None:
            return []
        out = [[g.horizontalHeaderItem(c).text() for c in range(g.columnCount())]]
        for r in range(g.rowCount()):
            out.append([(g.item(r, c).text() if g.item(r, c) else "") for c in range(g.columnCount())])
        return out

    def copy(self) -> None:
        rows = self.visible_rows()
        if rows:
            QGuiApplication.clipboard().setText("\n".join("\t".join(r) for r in rows))

    def export(self, path: str | None = None) -> str:
        rows = self.visible_rows()
        if not rows:
            return ""
        if path is None:
            path, _f = QFileDialog.getSaveFileName(self, "Export the rows", "rows.csv", "CSV (*.csv)")
        if not path:
            return ""
        buf = io.StringIO()
        csv.writer(buf).writerows(rows)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(buf.getvalue())
        return path


@block("drop")
class Drop(BlockView):
    """A drop zone with Choose files… and Paste: files of the kinds the action
    takes go to the server (off the window's thread: reading a picture takes
    a while), anything else is said and not sent. Once something is loaded it
    folds to one line saying what, still taking drops."""

    def build(self):
        t = _tone(self.ctx)
        self.setAcceptDrops(True)
        self.kinds = {k: list(v) for k, v in (self.data.get("parts") or {}).items()}
        status = str(self.data.get("status") or "")
        self.frame = QFrame()
        self.frame.setObjectName("pg_drop")
        self._style(False)
        box = QVBoxLayout(self.frame)
        box.setContentsMargins(18, 12 if status else 22, 18, 12 if status else 22)
        box.setSpacing(6)
        row = QHBoxLayout()
        if status:
            lab = plain(status)
            lab.setObjectName("pg_drop_status")
            lab.setStyleSheet(f"font-weight: 600; color: {t['ink']}; background: transparent;")
            lab.setToolTip("Drop new files here, choose them or paste them to replace it")
            row.addWidget(lab, 1)
        else:
            col = QVBoxLayout()
            title = plain(str(self.spec.get("label") or "Drop files here"))
            title.setObjectName("pg_drop_label")
            title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {t['ink']}; background: transparent;")
            col.addWidget(title)
            if self.spec.get("hint"):
                hint = plain(str(self.spec["hint"]))
                hint.setStyleSheet(f"color: {t['head']}; background: transparent;")
                col.addWidget(hint)
            row.addLayout(col, 1)
        self.said = QLabel("")
        self.said.setObjectName("pg_drop_said")
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        self.said.setStyleSheet(f"color: {t['head']}; background: transparent;")
        self.said.hide()
        for text, name, slot in (("Paste", "pg_drop_paste", self.paste),
                                 ("Choose files…", "pg_drop_choose", self.choose)):
            b = QPushButton(text)
            b.setObjectName(name)
            b.clicked.connect(lambda _=False, s=slot: s())
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(row)
        box.addWidget(self.said)
        self.lay.addWidget(self.frame)
        paste = QShortcut(QKeySequence(QKeySequence.StandardKey.Paste), self)
        paste.setContext(Qt.ShortcutContext.WindowShortcut)
        paste.activated.connect(self.paste)

    def _style(self, hot: bool) -> None:
        t = _tone(self.ctx)
        border = t["accent"] if hot else t["line"]
        bg = _soft(t["accent"], 0.14 if hot else 0.06)
        self.frame.setStyleSheet(f"QFrame#pg_drop {{ background: {bg}; border: 2px dashed {border};"
                                 " border-radius: 12px; }")

    def say(self, text: str) -> None:
        self.said.setText(text)
        self.said.setVisible(bool(text))

    def takes(self, name: str) -> bool:
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        return any(ext in v for v in self.kinds.values())

    # ------------------------------------------------------------ in
    def dragEnterEvent(self, ev):  # noqa: N802
        md = ev.mimeData()
        if md.hasUrls() or md.hasImage() or md.hasText():
            self._style(True)
            ev.acceptProposedAction()

    def dragMoveEvent(self, ev):  # noqa: N802
        ev.acceptProposedAction()

    def dragLeaveEvent(self, ev):  # noqa: N802
        self._style(False)

    def dropEvent(self, ev):  # noqa: N802
        self._style(False)
        self.take(ev.mimeData())
        ev.acceptProposedAction()

    def choose(self) -> None:
        exts = " ".join(f"*.{k}" for v in self.kinds.values() for k in v)
        paths, _f = QFileDialog.getOpenFileNames(self, "Choose files", "", f"Files it reads ({exts})")
        if paths:
            self.send_paths(paths)

    def paste(self) -> None:
        self.take(QGuiApplication.clipboard().mimeData())

    def take(self, md) -> None:
        """Files, a picture or a copied table, from a drop or the clipboard."""
        if md is None:
            return
        if md.hasUrls() and any(u.isLocalFile() for u in md.urls()):
            self.send_paths([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
            return
        if md.hasImage():
            img = md.imageData()
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            self.send([("pasted.png", bytes(buf.data()))])
            return
        text = md.text() if md.hasText() else ""
        if text.strip():
            # copied rows: tabs (a sheet), else commas
            self.send([("pasted.tsv" if "\t" in text else "pasted.csv", text.encode("utf-8"))])

    def send_paths(self, paths: list[str]) -> None:
        files, skipped = [], []
        for p in paths:
            if not self.takes(p):
                skipped.append(os.path.basename(p))
                continue
            try:
                with open(p, "rb") as f:
                    files.append((os.path.basename(p), f.read()))
            except OSError:
                skipped.append(os.path.basename(p))
        if skipped and not files:
            kinds = ", ".join("." + k for v in self.kinds.values() for k in v)
            self.say(f"Can't read {', '.join(skipped)}. It takes {kinds}.")
            return
        self.send(files, skipped)

    def send(self, files: list, skipped: list | None = None) -> None:
        if not files:
            return
        n = len(files)
        self.say(f"Reading {n} file{'s' if n != 1 else ''}…" + (f" (skipped {', '.join(skipped)})" if skipped
                                                                 else ""))
        action = str(self.spec.get("action") or "")
        ctx = self.ctx

        def done(got):
            if not sip.isdeleted(self) and got is None:
                self.say("")
            if got is not None and ctx.reload is not None:
                ctx.reload()
        if ctx.ask_later is not None:
            ctx.ask_later(action, {"files": files}, None, done)
        elif ctx.ask is not None:
            done(ctx.ask(action, {"files": files}, None))
