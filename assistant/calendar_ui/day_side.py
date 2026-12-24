"""The Day view's side: what the day holds beside its hours. Its holidays, when
Shabbat or yom tov begins and ends, the to-dos due and, on today, the late
ones. One event column stretched over a whole wide window was mostly empty
(UI critique, 2026-12-24); this is what the width is for."""

from __future__ import annotations

import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

import assistant.calendar_ui.styles as _styles
from assistant.calendar_ui import holy_times
from assistant.calendar_ui.day_things import DayThings
from assistant.calendar_ui.plain import plain, rtl


class _Line(QLabel):
    """One line of a card; a to-do's opens it in Tasks."""

    clicked = pyqtSignal()

    def __init__(self, text: str, color: str, opens: bool = False):
        super().__init__()
        plain(self).setText(text)
        self.setWordWrap(True)
        self.setObjectName("day_side_todo" if opens else "day_side_line")
        if rtl(text):
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        side = "right" if rtl(text) else "left"
        hover = _styles.D_GRAY_BORDER if _styles._dark else _styles.GRAY_BORDER
        ink = _styles.D_GRAY_DARK if _styles._dark else _styles.GRAY_DARK
        self.setStyleSheet(
            f"QLabel {{ background: transparent; color: {ink}; padding: 5px 9px;"
            f" border: none; border-{side}: 3px solid {color}; }}"
            + (f"QLabel:hover {{ background: {hover}; }}" if opens else ""))
        self._opens = opens
        if opens:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Open in Tasks")

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802 - Qt's name
        if self._opens and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class DaySide(QScrollArea):
    todo_clicked = pyqtSignal(dict)

    #: late to-dos named before the rest are a count
    LATE = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("day_side")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lines: list[_Line] = []

    def show_day(self, day: datetime.date, things: DayThings, font_size: int) -> None:
        dark = _styles._dark
        line = _styles.D_GRAY_BORDER if dark else _styles.GRAY_BORDER
        card = _styles.D_GRAY_LIGHT if dark else _styles.GRAY_LIGHT
        back = _styles.D_WHITE if dark else _styles.WHITE
        muted = _styles.D_GRAY_TEXT if dark else _styles.GRAY_TEXT
        self.setStyleSheet(
            f"QScrollArea#day_side {{ border: none; border-left: 1px solid {line}; background: {back}; }}"
            f"QWidget#day_side_body {{ background: {back}; font-size: {font_size}px; }}"
            f"QFrame#day_side_card {{ background: {card}; border: 1px solid {line}; border-radius: 8px; }}"
            f"QLabel#day_side_head {{ color: {muted}; font-size: {max(font_size - 2, 9)}px; font-weight: 700;"
            " background: transparent; }"
            f"QLabel#day_side_more {{ color: {muted}; background: transparent; padding: 4px 12px; }}")
        body = QWidget()
        body.setObjectName("day_side_body")
        self._col = QVBoxLayout(body)
        self._col.setContentsMargins(14, 12, 14, 12)
        self._col.setSpacing(12)
        self.lines = []

        today = datetime.date.today()
        yellow = holy_times.line_color(dark).name()
        names = [(n.text, n.color, None) for n in things.named(day)]
        names += [(text, yellow, None) for text in things.holy_lines(day)]
        if names:
            self._card("This day", names)
        due = [(t.get("title") or "", things.TODO_COLOR, t) for t in things.todos(day)]
        self._card("Due today" if day == today else "Due this day", due, "Nothing due")
        late = things.overdue(today) if day == today else []
        if late:
            red = _styles.DESTRUCTIVE_DARK if dark else _styles.DESTRUCTIVE
            rest = len(late) - self.LATE
            self._card(f"Overdue · {len(late)}", [(t.get("title") or "", red, t) for t in late[:self.LATE]],
                       more=f"+{rest} more in Tasks" if rest > 0 else "")
        self._col.addStretch(1)
        self.setWidget(body)

    def _card(self, head: str, rows: list[tuple], empty: str = "", more: str = "") -> None:
        card = QFrame()
        card.setObjectName("day_side_card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        title = QLabel(head)
        title.setObjectName("day_side_head")
        lay.addWidget(title)
        for text, color, todo in rows:
            row = _Line(text, color, opens=todo is not None)
            if todo is not None:
                row.clicked.connect(lambda t=todo: self.todo_clicked.emit(t))
            lay.addWidget(row)
            self.lines.append(row)
        if more or not rows:
            note = QLabel(more or empty)
            note.setObjectName("day_side_more")
            lay.addWidget(note)
        self._col.addWidget(card)
