"""Month calendar grid view."""

from __future__ import annotations

import calendar
import datetime
import logging

from PyQt6.QtCore import QByteArray, QMimeData, Qt, QTime, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDrag, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import assistant.calendar_ui.styles as _styles
from assistant.calendar_ui import day_tint
from assistant.calendar_ui.plain import plain, tip

logger = logging.getLogger(__name__)
from assistant.calendar_ui import view_prefs as _vp
from assistant.calendar_ui.styles import GRAY_BORDER, GRAY_DARK, GRAY_TEXT, WEEKEND_BG, WHITE
from assistant.hebrew_calendar import enumerate_holidays, hebrew_day_label

#: a Month chip's text never grows past this (points), whatever the Month size
PILL_MAX_PT = 10
#: weekday() → short name; the header's order comes from view_prefs.
_WEEKDAY_SHORT = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_HOLIDAY_COLORS = {
    "major": "#c9a227",
    "minor": "#0e9f8c",
    "fast": "#6b7280",
    "modern": "#2563a8",
}


class HolidayBanner(QLabel):
    """All-day banner for a Jewish/Israeli holiday.

    Erev (evening-before) cells render lighter with a dashed outline, since
    the holiday has only just begun at sundown that day rather than being
    in full swing.
    """

    def __init__(self, name: str, category: str, is_erev: bool, font_size: int = 8, parent=None):
        super().__init__(parent)
        self._color = _HOLIDAY_COLORS.get(category, "#c9a227")
        self._is_erev = is_erev
        self._font_size = font_size
        self._icon = "moon" if is_erev else "star_of_david"
        self._text = f"Erev {name}" if is_erev else name
        plain(self).setText(self._text)
        self.setFixedHeight(20)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("background: transparent;")
        self.setToolTip(tip(
            f"{name} — begins at sundown this evening" if is_erev else name
        ))

    def paintEvent(self, _event):  # noqa: ARG002
        # Solid-fill + white text, same recipe as EventPill — proven legible
        # in both themes. The alpha-outlined style used earlier was nearly
        # invisible in dark mode (category color text on a near-black bg).
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(self._color)
        if self._is_erev:
            # Mostly-opaque tint + dashed border marks "begins tonight" while
            # staying readable — not the near-transparent wash used before.
            painter.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 190)))
            painter.setPen(QPen(color.darker(130), 1, Qt.PenStyle.DashLine))
        else:
            painter.setBrush(QBrush(color))
            painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(self.rect().adjusted(0, 1, -1, -2), 4, 4)
        painter.setPen(QColor("white"))
        font = self.font()
        font.setPointSize(self._font_size)
        font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        from assistant.calendar_ui import icons as _icons
        x = _icons.draw_row(painter, 4, self.rect().adjusted(0, 1, -1, -2), [self._icon], "#ffffff", 12)
        elided = fm.elidedText(self._text, Qt.TextElideMode.ElideRight, self.width() - x - 4)
        painter.drawText(self.rect().adjusted(int(x), 0, -4, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)


class EventPill(QLabel):
    """A colored pill representing a single event in a day cell."""

    clicked = pyqtSignal(dict)

    def __init__(self, event: dict, font_size: int = 8, parent=None):
        super().__init__(parent)
        self.event = event
        self._font_size = font_size
        self._drag_start = None
        self._color = event.get("color", _styles.BLUE)
        start = event.get("start_time", "")
        # "Dana · " on a row someone shared (display only — DEVQA Q65)
        from assistant.calendar_ui.merged_db import done_prefix, owner_prefix
        _t = owner_prefix(event) + done_prefix(event) + event['title']
        from assistant.calendar_ui import view_prefs as _vp
        self._pill_text = f"{_vp.fmt_hhmm(start, compact=True)}  {_t}" if start else _t
        plain(self).setText(self._pill_text)
        self.setFixedHeight(20)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("background: transparent;")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip(
            f"{event['title']}\n{event.get('date','')}  {start} – {event.get('end_time','')}"
        ))

    def paintEvent(self, _event):  # noqa: ARG002
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(self._color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(self.rect(), 4, 4)
        ink = QColor(_styles.on_color(self._color))
        # The time is quieter than the title — smaller, lighter, no leading
        # zero — so the title keeps the room (2026-09-28 clean-up: "06:30"
        # in full weight took a third of every pill).
        start = self.event.get("start_time", "") or ""
        from assistant.calendar_ui import view_prefs as _vp
        if _vp.clock24():
            short = start[1:] if len(start) == 5 and start.startswith("0") else start
        else:
            short = _vp.fmt_hhmm(start, compact=True) if start else ""
        from assistant.calendar_ui.merged_db import owner_prefix
        title = owner_prefix(self.event) + self.event.get("title", "")
        x = 5
        if short:
            tf = self.font()
            tf.setPointSize(max(7, self._font_size - 2))
            tf.setWeight(tf.Weight.Normal)
            painter.setFont(tf)
            dim = QColor(ink)
            dim.setAlphaF(0.72)
            painter.setPen(dim)
            tw = painter.fontMetrics().horizontalAdvance(short)
            painter.drawText(self.rect().adjusted(x, 0, 0, 0),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, short)
            x += tw + 5
        # the title's icons (label/title_icons), in the title's own ink
        from assistant.calendar_ui import icons as _icons
        x = _icons.draw_row(painter, x, self.rect(), _vp.title_icons(self.event.get("title", "")),
                            ink.name(), 12)
        font = self.font()
        font.setPointSize(self._font_size)
        font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(ink)
        elided = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight,
                                                  max(0, self.width() - x - 4))
        painter.drawText(self.rect().adjusted(x, 0, -4, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

    def mousePressEvent(self, event):
        self._drag_start = event.pos()

    def mouseMoveEvent(self, event):
        if self._drag_start is None:
            return
        if (event.pos() - self._drag_start).manhattanLength() < 8:
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-event-id", QByteArray(str(self.event["id"]).encode()))
        drag.setMimeData(mime)
        # Semi-transparent drag pixmap
        pixmap = self.grab()
        transparent = QPixmap(pixmap.size())
        transparent.fill(QColor(0, 0, 0, 0))
        p = QPainter(transparent)
        p.setOpacity(0.75)
        p.drawPixmap(0, 0, pixmap)
        p.end()
        drag.setPixmap(transparent)
        self._drag_start = None
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event):
        if self._drag_start is not None:
            self._drag_start = None
            self.clicked.emit(self.event)


TEAL = "#0e9f8c"


class TodoDeadlinePill(QLabel):
    """A read-only outlined pill showing a task deadline in a day cell."""

    def __init__(self, todo: dict, font_size: int = 8, parent=None):
        super().__init__(parent)
        self.todo = todo
        self._font_size = font_size
        self._pill_text = f"⊙ {todo['title']}"
        plain(self).setText(self._pill_text)
        self.setFixedHeight(20)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("background: transparent;")
        self.setToolTip(tip(f"Task due: {todo['title']}"))

    def paintEvent(self, _event):  # noqa: ARG002
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(TEAL)
        painter.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 28)))
        painter.setPen(QPen(color, 1))
        painter.drawRoundedRect(self.rect().adjusted(0, 1, -1, -2), 4, 4)
        painter.setPen(color)
        font = self.font()
        font.setPointSize(self._font_size)
        font.setWeight(font.Weight.Medium)
        painter.setFont(font)
        fm = painter.fontMetrics()
        elided = fm.elidedText(self._pill_text, Qt.TextElideMode.ElideRight, self.width() - 8)
        painter.drawText(self.rect().adjusted(4, 0, -4, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)


class DayCell(QWidget):
    """One cell in the month grid."""

    day_clicked    = pyqtSignal(datetime.date)
    event_clicked  = pyqtSignal(dict)
    event_rescheduled = pyqtSignal(int, dict)

    def __init__(self, date: datetime.date, is_current_month: bool, parent=None):
        super().__init__(parent)
        self.date             = date
        self.is_current_month = is_current_month
        self.is_today         = date == datetime.date.today()
        self._selected        = False
        self._drag_hover      = False
        self._events: list[dict] = []
        self._todos: list[dict]  = []
        self._holidays: list[dict] = []
        self._occasions: list = []
        self._ui_config       = None

        self.setMinimumHeight(88)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 3)
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._layout = layout

        is_weekend = date.weekday() in (5, 6)
        self._num_label = DayNumberLabel(date.day, self.is_today, self.is_current_month, is_weekend=is_weekend)
        header_row = QHBoxLayout()
        header_row.setSpacing(4)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.addWidget(self._num_label)
        self._hebrew_label = QLabel()
        self._hebrew_font_size = 12
        self._apply_hebrew_label_style()
        self._hebrew_label.hide()
        header_row.addWidget(self._hebrew_label)
        header_row.addStretch()
        layout.addLayout(header_row)

        self._event_layout = QVBoxLayout()
        self._event_layout.setSpacing(2)
        self._event_layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._event_layout)
        layout.addStretch()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def set_hebrew_date(self, text: str) -> None:
        if text:
            self._hebrew_label.setText(text)
            self._hebrew_label.show()
        else:
            self._hebrew_label.hide()

    def set_hebrew_font_size(self, size: int) -> None:
        self._hebrew_font_size = size
        self._apply_hebrew_label_style()

    def _apply_hebrew_label_style(self) -> None:
        dark = _styles._dark
        color = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
        self._hebrew_label.setStyleSheet(
            f"font-size: {self._hebrew_font_size}px; color: {color}; background: transparent;"
        )

    def load_events(self, events: list[dict]) -> None:
        self._events = events
        self._render_pills()

    def load(self, events: list[dict], todos: list[dict], holidays: list[dict], occasions: list) -> None:
        """Everything the day holds, drawn once: one call per kind built every chip four times over."""
        self._todos, self._holidays, self._occasions = todos, holidays, occasions
        self.load_events(events)

    def _render_pills(self) -> None:
        while self._event_layout.count():
            item = self._event_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # The day number keeps the Month size; a chip's text is capped (Gil,
        # 2026-12-06, option A: "I don't want the text going outside the
        # borders") - at size 19 the chips drew 16 pt text in a 20 px pill.
        pill_fs = 8 if not self._ui_config else max(6, min(self._ui_config.font_month - 3, PILL_MAX_PT))
        from assistant.calendar_ui import view_prefs as _vp
        dense = _vp.dense(self._ui_config)
        pill_h = self._pill_height(pill_fs, dense)
        pill_fs = self._fits_in(pill_fs, pill_h)
        sp = 1 if dense else 2
        self._layout.setContentsMargins(*((4, 3, 4, 2) if dense else (5, 5, 5, 3)))
        self._layout.setSpacing(sp)
        self._event_layout.setSpacing(sp)
        self.setMinimumHeight(72 if dense else 88)

        from assistant.calendar_ui.occasion_ui import OccasionBanner
        items = [("occasion", b) for b in self._occasions] \
            + [("holiday", h) for h in self._holidays] \
            + [("event", e) for e in self._events] + [("todo", t) for t in self._todos]
        # AS MANY AS FIT, then "+N more". A fixed three overflowed a short
        # cell — the third pill and "+N more" drew over each other — and left
        # a tall one half empty (row 36, seen rendering both densities).
        more_h = 14 if dense else 16
        cap, with_more = self._fit(pill_h, sp, more_h)
        self._fitted_for = (self.height(), pill_h, sp, more_h)
        # the "+N more" line is shorter than a pill, so it costs less than one
        shown = len(items) if len(items) <= cap else with_more
        for tag, item in items[:shown]:
            if tag == "occasion":
                w = OccasionBanner(item, font_size=pill_fs)
            elif tag == "holiday":
                w = HolidayBanner(item["name"], item["category"], item["is_erev"], font_size=pill_fs)
            elif tag == "todo":
                w = TodoDeadlinePill(item, font_size=pill_fs)
            else:
                w = EventPill(item, font_size=pill_fs)
                w.clicked.connect(self.event_clicked)
            w.setFixedHeight(pill_h)
            self._event_layout.addWidget(w)
        if len(items) > shown:
            more_fs = 11 if not self._ui_config else self._ui_config.font_month
            text_color = _styles.D_GRAY_TEXT if _styles._dark else GRAY_TEXT
            more = QLabel(f"  +{len(items) - shown} more")
            more.setStyleSheet(f"font-size: {min(more_fs, more_h - 2)}px; color: {text_color}; "
                               f"padding: 0 2px; background: transparent;")
            more.setFixedHeight(more_h)
            more.setToolTip(tip("\n".join(
                (i.get("title") or i.get("name") or "") for _t, i in items[shown:])))
            self._event_layout.addWidget(more)

    def _fits_in(self, pill_fs: int, pill_h: int) -> int:
        """The largest point size, up to `pill_fs`, whose line fits inside a
        `pill_h` pill with a pixel to spare above and below."""
        from PyQt6.QtGui import QFont, QFontMetrics
        f = QFont(self.font())
        while pill_fs > 6:
            f.setPointSize(pill_fs)
            if QFontMetrics(f).height() <= pill_h - 2:
                break
            pill_fs -= 1
        return pill_fs

    def _pill_height(self, pill_fs: int, dense: bool) -> int:
        """Normal: the 20px pill this view always drew. Compact: the text's
        own line height and no padding — never TALLER than normal (the first
        cut added padding to the point size and made big-font pills grow)."""
        if not dense:
            return 20
        from PyQt6.QtGui import QFont, QFontMetrics
        f = QFont(self.font())
        f.setPointSize(pill_fs)
        return max(14, min(20, QFontMetrics(f).height()))

    def _room(self, height: int | None = None) -> int:
        """Pixels under the day number in this cell's height."""
        m = self._layout.contentsMargins()
        header = max(self._num_label.sizeHint().height(), 26)
        h = self.height() if height is None else height
        return max(h, self.minimumHeight()) - m.top() - m.bottom() \
            - header - self._layout.spacing()

    def _fit(self, pill_h: int, sp: int, more_h: int,
             height: int | None = None) -> tuple[int, int]:
        """(pills that fit when they all do, pills that fit above "+N more")."""
        room = self._room(height)
        cap = max(1, (room + sp) // (pill_h + sp))
        return cap, max(0, min(cap, (room - more_h) // (pill_h + sp)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        fitted = getattr(self, "_fitted_for", None)
        if not fitted or fitted[0] == self.height():
            return
        old_h, pill_h, sp, more_h = fitted
        if self._fit(pill_h, sp, more_h) != self._fit(pill_h, sp, more_h, old_h):
            self._render_pills()
        else:
            self._fitted_for = (self.height(), pill_h, sp, more_h)

    def mousePressEvent(self, event):
        # A click marks the day and a second click clears it, so the second
        # press of a double-click (Qt delivers it as a press as well as a
        # double-click) must not count as another click.
        now = QTime.currentTime().msecsSinceStartOfDay()
        last = getattr(self, "_last_press", None)
        self._last_press = now
        if last is not None and 0 <= now - last < QApplication.doubleClickInterval():
            return
        self.day_clicked.emit(self.date)

    def mouseDoubleClickEvent(self, event):
        event.accept()

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-event-id"):
            event.acceptProposedAction()
            self._drag_hover = True
            self.update()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat("application/x-event-id"):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._drag_hover = False
        self.update()

    def dropEvent(self, event):
        self._drag_hover = False
        self.update()
        if not event.mimeData().hasFormat("application/x-event-id"):
            return
        # This is an overridden Qt virtual method: PyQt6 aborts the whole
        # process if a Python exception escapes it (the C++ object is left in
        # an undefined state, so it treats that as unrecoverable) rather than
        # just failing the drop — one bad drag used to take the whole app
        # down. `self.event_rescheduled.emit(...)` below runs its connected
        # slot SYNCHRONOUSLY, so a DB error on the other end unwinds back
        # through here too; the whole body needs the guard, not just the parse.
        try:
            event_id = int(bytes(event.mimeData().data("application/x-event-id")).decode())
            self.event_rescheduled.emit(event_id, {"date": self.date.isoformat()})
            event.acceptProposedAction()
        except Exception:
            logger.exception("Dropping an event on the month view failed; drop ignored")

    def paintEvent(self, event):
        super().paintEvent(event)
        dark = _styles._dark
        border_color = _styles.D_GRAY_BORDER if dark else GRAY_BORDER

        if self._selected:
            bg = _styles.D_BLUE_LIGHT if dark else _styles.SELECTED_BG
        elif self.date.weekday() in (1, 3, 5, 6):  # Tue, Thu, Sat, Sun → shaded stripe
            bg = _styles.D_WEEKEND_BG if dark else WEEKEND_BG
        else:
            bg = _styles.D_WHITE if dark else WHITE

        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(bg))
        # The whole day by its kind (TASKS 78), over the stripe, under the pills.
        day_tint.paint(painter, self.rect(), getattr(self, "_day_tint", ""), dark)
        if self._drag_hover:
            tint = QColor(_styles.BLUE)
            tint.setAlpha(70)
            painter.fillRect(self.rect(), tint)
        painter.setPen(QPen(QColor(border_color)))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        if self._selected:
            # The marked day: a square around the whole cell.
            painter.setPen(QPen(QColor(_styles.BLUE), 2))
            painter.drawRect(self.rect().adjusted(1, 1, -2, -2))


class DayNumberLabel(QLabel):
    """Day number — blue filled circle for today, outlined ring when selected."""

    def __init__(self, day: int, is_today: bool, is_current_month: bool = True, is_weekend: bool = False, parent=None):
        super().__init__(str(day), parent)
        self.is_today         = is_today
        self.is_current_month = is_current_month
        self.is_weekend       = is_weekend
        self._selected        = False
        self._font_size       = 12
        self.setFixedSize(26, 26)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._refresh_style()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._refresh_style()

    def apply_ui_config(self, ui_config) -> None:
        self._font_size = ui_config.font_month + 1
        self._refresh_style()

    def _refresh_style(self) -> None:
        dark = _styles._dark
        if self.is_today:
            self.setStyleSheet(f"""
                QLabel {{
                    background-color: {_styles.TODAY_BG};
                    color: {_styles.TODAY_TEXT};
                    border-radius: 13px;
                    font-size: {self._font_size}px;
                    font-weight: 700;
                }}
            """)
        elif self._selected:
            self.setStyleSheet(f"""
                QLabel {{
                    background: transparent;
                    border: 2px solid {_styles.BLUE};
                    color: {_styles.BLUE};
                    border-radius: 13px;
                    font-size: {self._font_size}px;
                    font-weight: 600;
                }}
            """)
        else:
            if self.is_current_month:
                if self.is_weekend:
                    text = _styles.DESTRUCTIVE_DARK if dark else _styles.DESTRUCTIVE
                else:
                    text = _styles.D_GRAY_DARK if dark else GRAY_DARK
            else:
                text = _styles.D_OTHER_MONTH_TEXT if dark else _styles.OTHER_MONTH_TEXT

            self.setStyleSheet(f"""
                QLabel {{
                    background: transparent;
                    border: none;
                    font-size: {self._font_size}px;
                    font-weight: 400;
                    color: {text};
                }}
            """)


class MonthView(QWidget):
    """
    Full month calendar grid.
    Signals:
        date_selected(date | None)   a click marks a day; a click on it clears it
        date_double_clicked(date)
        event_clicked(event_dict)
    """

    date_selected       = pyqtSignal(object)    # the marked date, or None
    date_double_clicked = pyqtSignal(datetime.date)
    event_clicked       = pyqtSignal(dict)
    event_rescheduled   = pyqtSignal(int, dict)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db    = db
        self._year  = datetime.date.today().year
        self._month = datetime.date.today().month
        self._cells: list[DayCell]       = []
        # The day the user MARKED, or None. Nothing marks one for them.
        self._selected_date: datetime.date | None = None
        self._ui_config = None
        self._hebrew_config = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Day-of-week header row
        self._header = QWidget()
        self._header.setFixedHeight(30)
        self._header_labels: list[QLabel] = []
        self._header_grid = QGridLayout(self._header)
        self._header_grid.setContentsMargins(0, 0, 0, 0)
        self._header_grid.setSpacing(0)
        self._show_wknums = bool(getattr(self._ui_config, "show_week_numbers", True))
        layout.addWidget(self._header)

        # Grid
        self._grid_widget = QWidget()
        self._grid = QGridLayout(self._grid_widget)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(0)
        layout.addWidget(self._grid_widget, stretch=1)
        self._build_header()

        self._apply_header_style()
        self._rebuild_grid()

    def _build_header(self) -> None:
        """The weekday names (from the first day of the week) and the "wk"
        corner — rebuilt when either setting changes, not only at startup."""
        while self._header_grid.count():
            item = self._header_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._header_labels.clear()
        self._show_wknums = bool(getattr(self._ui_config, "show_week_numbers", True))
        off = 1 if self._show_wknums else 0
        for grid in (self._header_grid, self._grid):
            for k in range(8):
                grid.setColumnStretch(k, 0)
                grid.setColumnMinimumWidth(k, 0)
            if self._show_wknums:
                grid.setColumnMinimumWidth(0, 26)
            for col in range(7):
                grid.setColumnStretch(col + off, 1)
        if self._show_wknums:
            corner = QLabel("wk")
            corner.setAlignment(Qt.AlignmentFlag.AlignCenter)
            corner.setStyleSheet("color: gray; font-size: 9px;")
            self._header_grid.addWidget(corner, 0, 0)
        self._header_days = _vp.weekday_order()
        for col, wd in enumerate(self._header_days):
            lbl = QLabel(_WEEKDAY_SHORT[wd])
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._header_labels.append(lbl)
            self._header_grid.addWidget(lbl, 0, col + off)

    def _apply_header_style(self) -> None:
        dark   = _styles._dark
        bg     = _styles.D_WHITE       if dark else WHITE
        border = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        color  = _styles.D_GRAY_TEXT   if dark else GRAY_TEXT
        self._header.setStyleSheet(
            f"background-color: {bg}; border-bottom: 1px solid {border};"
        )
        fs = 11 if not self._ui_config else self._ui_config.font_month
        for i, lbl in enumerate(self._header_labels):
            # Saturday and Sunday in red, wherever the week starts
            wd = self._header_days[i] if i < len(self._header_days) else i
            lbl_color = (_styles.DESTRUCTIVE_DARK if dark else _styles.DESTRUCTIVE) if wd in (5, 6) else color
            lbl.setStyleSheet(
                f"font-size: {fs}px; font-weight: 600; color: {lbl_color};"
            )

    def apply_theme(self, dark: bool) -> None:
        _styles._dark = dark
        self._apply_header_style()
        self._rebuild_grid()

    def apply_ui_config(self, ui_config) -> None:
        self._ui_config = ui_config
        self._build_header()
        self._apply_header_style()
        self._rebuild_grid()

    def apply_hebrew_config(self, hebrew_config) -> None:
        self._hebrew_config = hebrew_config
        self.refresh()

    def navigate(self, year: int, month: int) -> None:
        self._year  = year
        self._month = month
        self._rebuild_grid()

    def refresh(self) -> None:
        events = self._db.get_events_for_month(self._year, self._month)
        events_by_date: dict[str, list] = {}
        for ev in events:
            events_by_date.setdefault(ev["date"], []).append(ev)

        month_prefix = f"{self._year:04d}-{self._month:02d}"
        todos_by_date: dict[str, list] = {}
        for t in self._db.get_todos(include_completed=False):
            if t.get("linked_event_id"):
                continue        # its event stands for it (TASKS 70): never drawn twice
            due = t.get("due_date", "")
            if due and due.startswith(month_prefix):
                todos_by_date.setdefault(due, []).append(t)

        holidays_by_date: dict[str, list] = {}
        if self._cells and self._hebrew_config and self._hebrew_config.show_holidays:
            grid_start = self._cells[0].date
            grid_end = self._cells[-1].date
            from assistant.occasions.feed import shown_holidays as _shown
            for h in _shown(enumerate_holidays(grid_start, grid_end, israel=self._hebrew_config.israel_holidays)):
                d = h.gregorian_erev_start
                while d <= h.gregorian_end:
                    holidays_by_date.setdefault(d.isoformat(), []).append({
                        "name": h.name_en,
                        "category": h.category,
                        "is_erev": d == h.gregorian_erev_start,
                    })
                    d += datetime.timedelta(days=1)

        display_mode = self._hebrew_config.display_mode if self._hebrew_config else "english"
        from assistant.calendar_ui.occasion_ui import banners_between
        occasions = banners_between(self._cells[0].date, self._cells[-1].date) if self._cells else {}

        tints = {}
        if self._cells and day_tint.enabled(self._hebrew_config):
            tints = day_tint.colors_for(self._cells[0].date, self._cells[-1].date,
                                        self._hebrew_config.israel_holidays)
        for cell in self._cells:
            date_str = cell.date.isoformat()
            cell._day_tint = tints.get(cell.date, "")
            cell.update()
            cell.load(events_by_date.get(date_str, []), todos_by_date.get(date_str, []),
                      holidays_by_date.get(date_str, []), occasions.get(date_str, []))
            if display_mode == "english":
                cell.set_hebrew_date("")
            else:
                cell.set_hebrew_date(hebrew_day_label(cell.date))

    def _rebuild_grid(self) -> None:
        # a new day starts at the size the old ones had: at Qt's own 480 px it
        # built a tall day's chips, then built them again when it was laid out
        size = self._cells[0].size() if self._cells else None
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._cells.clear()

        cal   = calendar.Calendar(firstweekday=_vp.first_weekday())
        weeks = cal.monthdatescalendar(self._year, self._month)
        while len(weeks) < 6:
            last = weeks[-1]
            weeks.append([d + datetime.timedelta(days=7) for d in last])

        off = 1 if self._show_wknums else 0
        for row, week in enumerate(weeks[:6]):
            self._grid.setRowStretch(row, 1)
            if self._show_wknums:
                # ISO weeks run Mon-Sun, so a Sunday-first row straddles two of
                # them; the row's Monday names the week most of the row belongs
                # to (week[0] when the week starts on Monday, week[1] if Sunday).
                monday = next(d for d in week if d.weekday() == 0)
                wk = QLabel(str(monday.isocalendar()[1]))
                wk.setAlignment(Qt.AlignmentFlag.AlignCenter)
                wk.setStyleSheet("color: gray; font-size: 9px;")
                self._grid.addWidget(wk, row, 0)
            for col, date in enumerate(week):
                cell = DayCell(date, date.month == self._month)
                if size is not None:
                    cell.resize(size)
                cell._ui_config = self._ui_config
                if self._ui_config:
                    cell._num_label._font_size = self._ui_config.font_month + 1
                    cell._num_label._refresh_style()
                    cell.set_hebrew_font_size(max(10, self._ui_config.font_month - 1))
                cell.set_selected(date == self._selected_date)
                cell.day_clicked.connect(self._on_cell_clicked)
                cell.event_clicked.connect(self.event_clicked)
                cell.event_rescheduled.connect(self.event_rescheduled)
                # + off: the week-number column is column 0. Without it every
                # day sat one column left — Sunday squeezed into the 26px
                # week-number slot and Saturday's column always empty.
                self._grid.addWidget(cell, row, col + off)
                self._cells.append(cell)

        self.refresh()

    def _on_cell_clicked(self, date: datetime.date) -> None:
        self.set_mark(None if date == self._selected_date else date)
        self.date_selected.emit(self._selected_date)

    @property
    def marked_date(self) -> datetime.date | None:
        return self._selected_date

    def set_mark(self, date: datetime.date | None) -> None:
        """Mark *date* (None clears it) without telling anyone."""
        self._selected_date = date
        for cell in self._cells:
            cell.set_selected(cell.date == date)
