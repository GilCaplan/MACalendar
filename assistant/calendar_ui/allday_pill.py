"""Chips for events that sit behind (see `feed_events`): a shared or linked
calendar's items, all-day or timed.

A chip is the all-day strip's version of an event: one tinted, outlined line
you can click, so a team calendar's four "on leave" days are four small chips
beside the holidays, not four full-height slabs. A day with more than the
view has room for ends in "+N more", a menu of the rest — every item stays one
click away, none are dropped."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QLabel, QMenu, QSizePolicy

from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.feed_events import how_it_is_shown, when
from assistant.calendar_ui.merged_db import owner_prefix
from assistant.calendar_ui.plain import plain, rtl, tip


def _text_color() -> QColor:
    return QColor(_styles.D_GRAY_DARK if _styles._dark else _styles.GRAY_DARK)


class AllDayPill(QLabel):
    """One event from a shared or linked calendar, as a chip. Click opens it, like any event."""

    clicked = pyqtSignal(dict)

    def _about(self, event: dict) -> tuple[str, str]:
        """What the chip says, and its tooltip."""
        text = owner_prefix(event) + (event.get("title") or "")
        return text, f"{text}\n{when(event)} · {how_it_is_shown(event)}"

    def __init__(self, event: dict, font_size: int = 9, pill_height: int = 20, parent=None):
        super().__init__(parent)
        self.event = event
        self._text, about = self._about(event)
        self._font_size = font_size
        self._color = QColor(event.get("color") or _styles.BLUE)
        self.setFixedHeight(pill_height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip(about))
        f = self.font()
        f.setPointSize(font_size)
        f.setBold(True)
        # Its natural width is the whole title, taken when there is room (a day's
        # strip is wide); the layout may squeeze it down to MIN_W (a week cell
        # is narrow) and the paint then elides with "…".
        self._want = QFontMetrics(f).horizontalAdvance(self._text) + 18
        self.setMinimumWidth(min(self._want, self.MIN_W))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    #: narrower than a week column at its narrowest (80 px), so no title can push a column wider
    MIN_W = 60

    def sizeHint(self) -> QSize:                                # noqa: N802 - Qt's name
        return QSize(self._want, self.height())

    def paintEvent(self, _event):                               # noqa: N802 - Qt's name
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._color
        r = self.rect().adjusted(0, 1, -1, -2)
        p.setBrush(QBrush(QColor(c.red(), c.green(), c.blue(), 55)))
        p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), 150), 1))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(c))
        p.drawRoundedRect(r.left(), r.top(), 4, r.height(), 2, 2)      # the calendar's colour as a tab
        font = self.font()
        font.setPointSize(self._font_size)
        font.setBold(True)
        p.setFont(font)
        p.setPen(_text_color())
        text = p.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, self.width() - 16)
        if rtl(self.event.get("title")):
            p.setLayoutDirection(Qt.LayoutDirection.RightToLeft)       # from the right, its mark first
        p.drawText(self.rect().adjusted(9, 0, -6, 0),
                   Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if rtl(self.event.get("title"))
                                                    else Qt.AlignmentFlag.AlignLeft), text)

    def mouseReleaseEvent(self, e):                             # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.event)


class TodoPill(AllDayPill):
    """A to-do due that day, in Week and Day. Click goes to it in Tasks. One
    class for both: Week's own copy carried its whole title as its least width,
    so a long to-do due Wednesday was drawn over Tuesday to Thursday (UI
    critique, 2026-12-24)."""

    COLOR = "#0e9f8c"           # the deadline teal, as in Month

    def _about(self, todo: dict) -> tuple[str, str]:
        title = todo.get("title") or ""
        return f"⊙ {title}", f"Task due: {title}"

    def __init__(self, todo: dict, font_size: int = 9, pill_height: int = 20, parent=None):
        super().__init__(todo, font_size, pill_height, parent)
        plain(self).setText(self._text)          # painted by hand; read out from here
        self._color = QColor(self.COLOR)


class MorePill(QLabel):
    """"+N more": a menu of the all-day items there was no room to draw."""

    clicked = pyqtSignal(dict)

    def __init__(self, events: list[dict], font_size: int = 9, pill_height: int = 20, parent=None):
        super().__init__(parent)
        self._events = events
        self._font_size = font_size
        self._text = f"+{len(events)} more"
        self.setFixedHeight(pill_height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("\n".join(e.get("title") or "" for e in events))
        f = self.font()
        f.setPointSize(font_size)
        f.setBold(True)
        self.setMinimumWidth(QFontMetrics(f).horizontalAdvance(self._text) + 14)

    def paintEvent(self, _event):                               # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = _text_color()
        p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 90), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self.rect().adjusted(0, 1, -1, -2), 4, 4)
        font = self.font()
        font.setPointSize(self._font_size)
        p.setFont(font)
        p.setPen(col)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)

    def open_menu(self) -> None:
        menu = QMenu(self)
        for ev in self._events:
            act = menu.addAction(owner_prefix(ev) + (ev.get("title") or ""))
            act.triggered.connect(lambda _=False, e=ev: self.clicked.emit(e))
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def mouseReleaseEvent(self, e):                             # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.open_menu()


def add_pills(layout, events: list[dict], limit: int, on_click, font_size: int, pill_height: int) -> int:
    """Draw up to `limit` chips into `layout`, the rest as one "+N more".
    Returns how many widgets that took (the rows a vertical cell needs)."""
    shown, rest = events[:limit], events[limit:]
    for ev in shown:
        pill = AllDayPill(ev, font_size=font_size, pill_height=pill_height)
        pill.clicked.connect(on_click)
        layout.addWidget(pill)
    n = len(shown)
    if rest:
        more = MorePill(rest, font_size=font_size, pill_height=pill_height)
        more.clicked.connect(on_click)
        layout.addWidget(more)
        n += 1
    return n
