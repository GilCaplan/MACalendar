"""An event's earlier versions: what each change did, with a way back (`db/versions.py`)."""
from __future__ import annotations

import datetime as _dt

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from assistant.calendar_ui import styles as _styles


def when(at: str) -> str:
    return _dt.datetime.fromisoformat(at).astimezone().strftime("%a %-d %b, %H:%M")


class VersionsDialog(QDialog):
    """`changed` is True once the item was put back or a clash settled."""

    def __init__(self, db, table: str, rid: int, parent=None) -> None:
        super().__init__(parent)
        self._db, self._table, self._rid, self.changed = db, table, rid, False
        found = db.versions(table, rid)
        self.setWindowTitle("Versions")
        self.setMinimumSize(460, 360)
        rows = QVBoxLayout()
        rows.setSpacing(8)
        if any(v["clash"] for v in found):
            rows.addWidget(self._clash())
        for v in found:
            rows.addWidget(self._version(v))
        if not found:
            rows.addWidget(QLabel("Nothing has been changed since it was made."))
        rows.addStretch(1)
        inner = QWidget()
        inner.setLayout(rows)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(inner)
        lay = QVBoxLayout(self)
        lay.addWidget(area)
        close = QPushButton("Close")
        close.clicked.connect(lambda: self.reject())
        lay.addWidget(close)

    def _box(self, edge: str, lines: list[str], button: str, act) -> QFrame:
        box = QFrame()
        box.setObjectName("version")
        box.setStyleSheet(f"QFrame#version {{ border: 1px solid {edge}; border-radius: {_styles.RADIUS_MD}px; }}")
        row, words = QHBoxLayout(box), QVBoxLayout()
        for n, line in enumerate(lines):
            label = QLabel(line)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            if n == 0:
                label.setStyleSheet("font-weight: 600;")
            words.addWidget(label)
        row.addLayout(words, 1)
        b = QPushButton(button)
        b.setAutoDefault(False)
        b.clicked.connect(lambda: self._do(act))
        row.addWidget(b)
        return box

    def _clash(self) -> QFrame:
        return self._box(_styles.BLUE, ["Changed in two places at once",
                                        "The later change is the one you see. Keep it, or go back below."],
                         "Keep it", lambda: self._db.keep_version(self._table, self._rid))

    def _version(self, v: dict) -> QFrame:
        head = when(v["at"]) + (f", from {v['by']}" if v["by"] else "")
        return self._box(_styles.BLUE if v["clash"] else (_styles.D_GRAY_BORDER if _styles._dark else _styles.GRAY_BORDER),
                         [head, *v["said"]], "Go back to before this",
                         lambda: self._db.go_back(self._table, self._rid, v["id"]))

    def _do(self, act) -> None:
        act()
        self.changed = True
        self.accept()
