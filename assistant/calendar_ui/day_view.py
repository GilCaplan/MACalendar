"""Day calendar view — single-day timeline with current time indicator."""

from __future__ import annotations

import datetime
import logging
import time as _time

from PyQt6.QtCore import QByteArray, QEvent, QMimeData, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDrag, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import day_tint
from assistant.calendar_ui.allday_pill import add_pills
from assistant.calendar_ui.feed_events import behind, muted, split_all_day
from assistant.calendar_ui.feed_events import ink as feed_ink
from assistant.calendar_ui.scrollbars import own_scrollbars

logger = logging.getLogger(__name__)

import assistant.calendar_ui.styles as _styles
from assistant.calendar_ui import holy_times
from assistant.calendar_ui import view_prefs as _vp
from assistant.calendar_ui.month_view import HolidayBanner
from assistant.calendar_ui.plain import plain, tip
from assistant.calendar_ui.styles import GRAY_BORDER, GRAY_DARK, GRAY_TEXT, WHITE
from assistant.hebrew_calendar import enumerate_holidays

HOUR_HEIGHT = 60       # px per hour at full size (also the ceiling when compressing)
MIN_HOUR_HEIGHT = 24   # px per hour floor before the view falls back to scrolling
LABEL_WIDTH = 60
RESIZE_HANDLE = 8  # px at top/bottom edge that activate resize mode
_COL_GAP = 3       # px gap between side-by-side event columns
_LEFT_PAD = 4      # px left of first column
_RIGHT_PAD = 6     # px right of last column
_STACK_STEP = 14   # px each overlapping card steps in (binder tabs)
_READ_STEP = 130   # …or as far as it takes to read the buried card (stack_layout)


class EventBlock(QLabel):
    """Colored block representing one event in the day timeline."""

    clicked = pyqtSignal(dict)
    resized = pyqtSignal(int, dict)  # (event_id, {start_time, end_time})

    def __init__(self, event: dict, parent=None):
        super().__init__(parent)
        color = event.get("color", _styles.BLUE)
        start = event.get("start_time", "")
        end = event.get("end_time", "")
        location = event.get("location") or ""
        self.event = event
        self._font_size = 12
        self._hour_height = HOUR_HEIGHT

        import html as _html

        from assistant.calendar_ui import icons as _icons
        from assistant.calendar_ui.merged_db import done_prefix, owner_prefix
        ink = feed_ink(event, color, _styles.on_color, _styles._dark)
        art = "".join(_icons.html(n, ink, self._font_size) + "&nbsp;"
                      for n in _vp.title_icons(event.get("title", "")))
        # the lines, chosen to fit the block's height when it is laid out
        # (_fit): an hour-long event cut its time line in half
        self._art = art
        self._title_text = owner_prefix(event) + done_prefix(event) + event["title"]
        self._when = f"{_vp.fmt_hhmm(start, compact=True)}–{_vp.fmt_hhmm(end, compact=True)}"
        self._where = (f"<br><span style='opacity:0.8;font-size:{self._font_size - 1}px'>"
                       f"{_icons.html('pin', ink, self._font_size - 1)}&nbsp;{_html.escape(location)}</span>"
                       if location else "")
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._color = color
        self._apply_block_style()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._drag_start = None
        self._col_x = 0        # set by DayTimeline layout
        self._col_w = 0        # set by DayTimeline layout
        # Resize state
        self._resize_edge: str | None = None  # "top" or "bottom"
        self._resize_orig_top = 0
        self._resize_orig_height = 0
        self._resize_press_y = 0  # parent-relative y at press

    #: visible width when buried in a stack (0 = whole card); the text wraps
    #: inside it, so the strip that shows is readable (stack_layout)
    _strip = 0
    #: where the text starts, below a card drawn over this one's start (indent layout)
    _label_top = 0
    #: drawn as a narrow band with its name up the side (band layout)
    _band = False

    def set_layout_marks(self, label_top: int, band: bool) -> None:
        self._label_top, self._band = max(0, int(label_top)), bool(band)
        self._apply_block_style()
        self._fit()

    def paintEvent(self, event):                               # noqa: N802 - Qt's name
        if not self._band:
            super().paintEvent(event)
            return
        from PyQt6.QtWidgets import QStyle, QStyleOption
        opt = QStyleOption()
        opt.initFrom(self)
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, p, self)
        p.end()
        from assistant.calendar_ui.stack_layout import paint_band
        paint_band(self, self._title_text, self._when, feed_ink(self.event, self._color, _styles.on_color, _styles._dark))

    def _fit(self) -> None:
        """Title, time and place when they fit; title and time; else one
        line, "Title · 9a–10a", shortened with "…" to the visible width."""
        import html as _html

        from PyQt6.QtGui import QFont, QFontMetrics
        if self.width() <= 0 or self.height() <= 0:
            return
        f = QFont(self.font())
        f.setPixelSize(self._font_size)
        f.setBold(True)
        fm = QFontMetrics(f)
        if self._band:
            self.setText("")                                   # written up the side instead
            return
        room = self.height() - 5 - self._label_top - 4 - 1    # the padding and the bottom border
        width = (min(self.width(), self._strip) if self._strip else self.width()) - 10 - 8 - 6
        two = fm.height() * 2 + 2
        if room >= two and fm.horizontalAdvance(self._title_text) <= max(width, 10) * max(1, (room - fm.height()) // fm.height()):
            self.setWordWrap(True)
            where = self._where if room >= fm.height() * 3 + 4 else ""
            self.setText(f"<b>{self._art}{_html.escape(self._title_text)}</b><br>"
                         f"<span style='opacity:0.85;font-size:{self._font_size - 1}px'>"
                         f"{_html.escape(self._when)}</span>" + where)
            return
        self.setWordWrap(False)
        line = fm.elidedText(f"{self._title_text} · {self._when}", Qt.TextElideMode.ElideRight, max(width, 10))
        self.setText(f"<b>{self._art}{_html.escape(line)}</b>")

    def resizeEvent(self, event):                              # noqa: N802 - Qt's name
        super().resizeEvent(event)
        self._fit()

    def set_strip(self, strip: int) -> None:
        self._strip = max(0, int(strip))
        self._apply_block_style()
        self._fit()

    def _edge_color(self) -> str:
        """Another person's event shows WHOSE it is as its left edge, in their
        colour; the card keeps its own category colour (Gil, 2026-09-28)."""
        if self.event.get("shared") and self.event.get("owner_color"):
            return self.event["owner_color"]
        return "rgba(0,0,0,0.25)"

    def _apply_block_style(self) -> None:
        fs = self._font_size
        right = 8
        col_w = getattr(self, "_col_w", 0)
        if self._strip and col_w > self._strip:
            right += col_w - self._strip
        self.setStyleSheet(f"""
            QLabel {{
                background-color: {muted(self._color) if behind(self.event) else self._color};
                color: {feed_ink(self.event, self._color, _styles.on_color, _styles._dark)};
                border-radius: 6px;
                font-size: {fs}px;
                padding: {5 + self._label_top}px {right}px 4px {4 if self._band else 10}px;
                border-left: {6 if self.event.get("shared") else 5}px solid {self._edge_color()};
                border-bottom: 1px solid rgba(0,0,0,0.20);
            }}
        """)

    @property
    def _snap_px(self) -> int:
        return max(self._hour_height // 4, 3)  # 15-minute snap grid

    def _edge_at(self, y: int) -> str | None:
        if y <= RESIZE_HANDLE:
            return "top"
        if y >= self.height() - RESIZE_HANDLE:
            return "bottom"
        return None

    def mousePressEvent(self, event):
        edge = self._edge_at(event.pos().y())
        if edge:
            self._resize_edge = edge
            self._resize_orig_top = self.y()
            self._resize_orig_height = self.height()
            self._resize_press_y = self.mapToParent(event.pos()).y()
            event.accept()
        else:
            self._drag_start = event.pos()

    def mouseMoveEvent(self, event):
        if self._resize_edge:
            snap_px = self._snap_px
            parent_y = self.mapToParent(event.pos()).y()
            delta = parent_y - self._resize_press_y
            min_h = max(snap_px, 18)
            orig_bottom = self._resize_orig_top + self._resize_orig_height

            if self._resize_edge == "bottom":
                raw_bottom = orig_bottom + delta
                snapped_bottom = round(raw_bottom / snap_px) * snap_px
                new_h = max(snapped_bottom - self._resize_orig_top, min_h)
                self.setGeometry(self.x(), self._resize_orig_top, self.width(), new_h)
            else:  # top
                raw_top = self._resize_orig_top + delta
                snapped_top = round(raw_top / snap_px) * snap_px
                new_h = max(orig_bottom - snapped_top, min_h)
                actual_top = orig_bottom - new_h
                self.setGeometry(self.x(), actual_top, self.width(), new_h)
            event.accept()
            return

        if self._drag_start is not None:
            if (event.pos() - self._drag_start).manhattanLength() < 8:
                return
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData("application/x-event-id", QByteArray(str(self.event["id"]).encode()))
            drag.setMimeData(mime)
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
            return

        # Hover cursor update
        edge = self._edge_at(event.pos().y())
        self.setCursor(Qt.CursorShape.SizeVerCursor if edge else Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if self._resize_edge:
            top = self.y()
            bottom = top + self.height()
            start_min = round(top / self._hour_height * 60)
            end_min = round(bottom / self._hour_height * 60)
            start_min = max(0, min(start_min, 23 * 60))
            end_min = max(start_min + 15, min(end_min, 24 * 60 - 1))
            payload = {
                "start_time": f"{start_min // 60:02d}:{start_min % 60:02d}",
                "end_time":   f"{end_min   // 60:02d}:{end_min   % 60:02d}",
            }
            event_id = self.event["id"]
            self._resize_edge = None
            event.accept()
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.resized.emit(event_id, payload))
        elif self._drag_start is not None:
            self._drag_start = None
            self.clicked.emit(self.event)


_TEAL_TODO = "#0e9f8c"
_TODO_PILL_H_DEFAULT = 20


class _TodoPill(QLabel):
    """Small teal deadline pill shown in the all-day strip."""

    def __init__(self, todo: dict, font_size: int = 9, pill_height: int = _TODO_PILL_H_DEFAULT, parent=None):
        super().__init__(parent)
        self._text = f"⊙ {todo.get('title', '')}"
        self._font_size = font_size
        plain(self).setText(self._text)
        self.setStyleSheet("background: transparent;")
        self.setToolTip(tip(f"Task due: {todo.get('title', '')}"))
        self.setFixedHeight(pill_height)
        # Measured with the font it PAINTS with (bold, `font_size` pt). The
        # label's own size hint used its stylesheet font, so the pill came out
        # narrower than its text and clipped "walk jada" to "walk …".
        f = self.font()
        f.setPointSize(font_size)
        f.setBold(True)
        from PyQt6.QtGui import QFontMetrics
        self.setMinimumWidth(QFontMetrics(f).horizontalAdvance(self._text) + 16)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(_TEAL_TODO)
        painter.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 30)))
        painter.setPen(QPen(color, 1))
        painter.drawRoundedRect(self.rect().adjusted(0, 1, -1, -2), 4, 4)
        painter.setPen(color)
        font = self.font()
        font.setPointSize(self._font_size)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        elided = fm.elidedText(self._text, Qt.TextElideMode.ElideRight, self.width() - 8)
        painter.drawText(self.rect().adjusted(4, 0, -4, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)


class TimeIndicatorOverlay(QWidget):
    """Transparent overlay that paints the current-time red line on top of event blocks."""

    def __init__(self, date: datetime.date, parent: QWidget, hour_height: int = HOUR_HEIGHT):
        super().__init__(parent)
        self._date = date
        self._hour_height = hour_height
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAutoFillBackground(False)
        self.resize(parent.size())

    def set_hour_height(self, hour_height: int) -> None:
        self._hour_height = hour_height
        self.update()

    def paintEvent(self, event):
        if self._date != datetime.date.today():
            return
        now = datetime.datetime.now()
        y = int((now.hour * 60 + now.minute) / 60 * self._hour_height)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        accent = QColor(_styles.BLUE)

        # Soft glow halo behind the dot, for a less jarring, more
        # integrated feel against the event blocks it sits on top of.
        glow = QColor(accent)
        glow.setAlpha(50)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(-4, y - 9, 18, 18)

        # A faint dark halo under the line keeps it legible when it
        # crosses an event block in the same accent color family.
        halo = QColor(0, 0, 0, 70)
        halo_pen = QPen(halo, 3)
        halo_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(halo_pen)
        painter.drawLine(10, y, self.width(), y)

        # Thin, slightly translucent line with round caps.
        line_color = QColor(accent)
        line_color.setAlpha(210)
        pen = QPen(line_color, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(10, y, self.width(), y)

        # Solid dot marking "now" at the left edge.
        painter.setPen(QPen(accent, 1))
        painter.setBrush(accent)
        painter.drawEllipse(0, y - 5, 10, 10)


class DayTimeline(QWidget):
    """
    Full-width single-day timeline. Draws hour lines and places event blocks.
    A transparent TimeIndicatorOverlay child renders the red current-time line
    on top of all event blocks.
    """

    slot_double_clicked = pyqtSignal(datetime.datetime)
    event_clicked = pyqtSignal(dict)
    event_rescheduled = pyqtSignal(int, dict)

    def __init__(self, date: datetime.date, parent=None):
        super().__init__(parent)
        self.date = date
        self.hour_height = HOUR_HEIGHT
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.hour_height * 24)
        self._event_widgets: list[EventBlock] = []
        self._events: list[dict] = []
        self._drag_hover = False
        self._ui_config = None
        self._press_y: int = -1
        self._pending_click_dt: datetime.datetime | None = None
        self.setAcceptDrops(True)
        self._apply_bg()
        # Shabbat / yom tov lines (holy_times.py): wash under the events,
        # lines and labels on a mouse-transparent overlay above them.
        self._holy_windows: list = []
        self._holy_overlay = holy_times.HolyTimesOverlay(
            self.date, self, hour_height=self.hour_height, font_px=11)
        self._holy_overlay.setVisible(False)
        self._overlay = TimeIndicatorOverlay(self.date, self, hour_height=self.hour_height)
        self._raise_overlays()

    def _raise_overlays(self) -> None:
        """Keep the Shabbat lines above the events and the now-line above both."""
        self._holy_overlay.raise_()
        self._overlay.raise_()

    def set_day_tint(self, color: str) -> None:
        """The whole day's colour by its kind (TASKS 78); "" for none."""
        self._day_tint = color or ""
        self.update()

    def set_holy_windows(self, windows) -> None:
        """The Shabbat / yom tov windows touching this day (local time); [] hides them."""
        self._holy_windows = holy_times.for_day(windows, self.date)
        self._holy_overlay.set_windows(self._holy_windows)
        self._raise_overlays()
        self.update()

    def _apply_bg(self) -> None:
        dark = _styles._dark
        bg = _styles.D_WHITE if dark else WHITE
        self.setStyleSheet(f"background-color: {bg};")

    # ------------------------------------------------------------------
    # Layout helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_min(t: str) -> int:
        try:
            h, m = map(int, t.split(":"))
            return h * 60 + m
        except Exception:
            return 0

    def _compute_layout(self, events: list[dict], avail_w: int):
        """
        Returns [(event, x, w, top, height), ...].
        Overlapping events are placed in side-by-side columns (Google Calendar style).
        """
        if not events:
            return []

        def ev_s(ev): return self._to_min(ev.get("start_time", "0:00"))
        def ev_e(ev):
            s = ev_s(ev)
            e = self._to_min(ev.get("end_time", "0:00"))
            return max(e, s + 15)

        from assistant.calendar_ui.stack_layout import stacked_layout
        self._placed = stacked_layout(events, avail_w, self.hour_height, 30, _LEFT_PAD, _RIGHT_PAD,
                                      _STACK_STEP, self._to_min, read_step=_READ_STEP,
                                      mode=getattr(self._ui_config, "overlap_layout", "indent")
                                      if self._ui_config else "indent")
        return [(pl.event, pl.x, pl.w, pl.top, pl.height) for pl in self._placed]

    # ------------------------------------------------------------------

    def load_events(self, events: list[dict]) -> None:
        self._events = events  # store for re-layout on resize
        for w in self._event_widgets:
            w.deleteLater()
        self._event_widgets.clear()
        self._popped = None

        fs = 12 if not self._ui_config else self._ui_config.font_day
        layout = self._compute_layout(events, self.width())

        for ev, x, w, top, h in layout:
            block = EventBlock(ev, self)
            block._font_size = fs
            block._hour_height = self.hour_height
            block._color = ev.get("color", _styles.BLUE)
            block._apply_block_style()
            block._col_x = x
            block._col_w = w
            pl = self._placed[len(self._event_widgets)]
            block._stack = (pl.depth, pl.stack_size, pl.full_x, pl.full_w)
            block._stack_strip = pl.strip
            block.set_strip(pl.strip)
            block._marks = (pl.label_top, pl.band)
            block.clicked.connect(self._on_block_clicked)
            block.resized.connect(self.event_rescheduled)
            block.setGeometry(x, top, w, h)
            block.set_layout_marks(*block._marks)
            if not behind(ev):          # a card behind lies flat; yours lifts off the page
                shadow = QGraphicsDropShadowEffect()
                shadow.setBlurRadius(8)
                shadow.setOffset(0, 2)
                shadow.setColor(QColor(0, 0, 0, 55))
                block.setGraphicsEffect(shadow)
            block.show()
            self._event_widgets.append(block)
        self._raise_overlays()

    # -- binder pop-out ------------------------------------------------
    def _on_block_clicked(self, ev: dict) -> None:
        block = self.sender()
        depth, size, full_x, full_w = getattr(block, "_stack", (0, 1, 0, 0))
        if size > 1 and getattr(self, "_popped", None) is not block:
            self._pop(block, full_x, full_w)
            return
        self.event_clicked.emit(ev)

    def _pop(self, block, full_x: int, full_w: int) -> None:
        self._unpop()
        block._popped_geom = block.geometry()
        block.set_strip(0)
        block.set_layout_marks(0, False)          # popped out: a whole card, its name at the top
        block.setGeometry(full_x, block.y(), full_w, block.height())
        block.raise_()
        eff = block.graphicsEffect()
        if eff is not None:
            eff.setBlurRadius(22); eff.setOffset(0, 6); eff.setColor(QColor(0, 0, 0, 140))
        self._popped = block
        self._raise_overlays()

    def _unpop(self) -> None:
        block = getattr(self, "_popped", None)
        if block is None:
            return
        try:
            block.setGeometry(block._popped_geom)
            block.set_strip(getattr(block, "_stack_strip", 0))
            block.set_layout_marks(*getattr(block, "_marks", (0, False)))
            eff = block.graphicsEffect()
            if eff is not None:
                eff.setBlurRadius(8); eff.setOffset(0, 2); eff.setColor(QColor(0, 0, 0, 55))
            # restore z-order: re-raise every card above it in its stack
            for w in self._event_widgets:
                if w is not block and getattr(w, "_stack", (0,))[0] > block._stack[0]:
                    w.raise_()
            self._raise_overlays()
        except RuntimeError:
            pass
        self._popped = None

    def set_hour_height(self, hour_height: int) -> None:
        """Rescale this timeline (called by DayView when the window is resized)."""
        if hour_height == self.hour_height:
            return
        self.hour_height = hour_height
        self.setFixedHeight(hour_height * 24)
        self._holy_overlay.set_hour_height(hour_height)
        self._overlay.set_hour_height(hour_height)
        if self._events:
            self.load_events(self._events)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Re-run full layout so column widths scale correctly
        if self._event_widgets and hasattr(self, "_events"):
            layout = self._compute_layout(self._events, self.width())
            for block, item in zip(self._event_widgets, layout):
                x, w = item[1], item[2]
                block._col_x = x
                block._col_w = w
                block.setGeometry(x, block.y(), w, block.height())
        self._holy_overlay.resize(self.size())
        self._overlay.resize(self.size())
        self._raise_overlays()

    def mousePressEvent(self, event):
        self._unpop()
        self._press_y = event.pos().y()

    def mouseReleaseEvent(self, event):
        if self._press_y >= 0 and abs(event.pos().y() - self._press_y) < 10:
            y = self._press_y
            hour, minute = _vp.slot_time(y, self.hour_height)
            self._pending_click_dt = datetime.datetime.combine(
                self.date, datetime.time(hour, minute)
            )
            QTimer.singleShot(220, self._fire_slot_click)
        self._press_y = -1

    def mouseDoubleClickEvent(self, event):
        self._pending_click_dt = None  # cancel single-click on double-click

    def _fire_slot_click(self):
        if self._pending_click_dt is not None:
            self.slot_double_clicked.emit(self._pending_click_dt)
            self._pending_click_dt = None

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-event-id"):
            event.acceptProposedAction()
            self._drag_hover = True
            self.update()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat("application/x-event-id"):
            event.acceptProposedAction()

    def dragLeaveEvent(self, _event):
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
            y = max(event.position().y(), 0)
            total_min = int(y / self.hour_height * 60)
            total_min = (total_min // 30) * 30
            new_h = min(max(total_min // 60, 0), 23)
            new_m = total_min % 60
            new_start = f"{new_h:02d}:{new_m:02d}"
            self.event_rescheduled.emit(event_id, {"start_time": new_start})
            event.acceptProposedAction()
        except Exception:
            logger.exception("Dropping an event on the day view failed; drop ignored")

    def paintEvent(self, event):
        super().paintEvent(event)
        dark = _styles._dark
        border_color = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        painter = QPainter(self)

        # The whole day by its kind (TASKS 78), then the Shabbat wash over it,
        # under the events (child widgets paint after).
        day_tint.paint(painter, self.rect(), getattr(self, "_day_tint", ""), dark)
        if self._holy_windows:
            holy_times.paint_tint(painter, self.date, self._holy_windows,
                                  self.hour_height, self.width(), dark)

        # Hour grid lines
        painter.setPen(QPen(QColor(*_styles.D_GRID_LINE) if dark else QColor(border_color)))
        for h in range(25):
            y = h * self.hour_height
            painter.drawLine(0, y, self.width(), y)

        if self._drag_hover:
            tint = QColor(_styles.BLUE)
            tint.setAlpha(70)
            painter.fillRect(self.rect(), tint)


class DayView(QWidget):
    """
    Single-day ("Today") view with a full timeline and Morning Briefing button.

    Signals:
        datetime_double_clicked(datetime) — double-click on a time slot opens new-event dialog
        event_clicked(event_dict)         — click on an event opens edit/delete dialog
        briefing_requested()              — user clicked "Brief Me", handled by CalendarWindow
    """

    datetime_double_clicked = pyqtSignal(datetime.datetime)
    event_clicked = pyqtSignal(dict)
    briefing_requested = pyqtSignal()
    event_rescheduled = pyqtSignal(int, dict)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._date = datetime.date.today()
        self._timeline: DayTimeline | None = None
        self._ui_config = None
        self._hebrew_config = None
        self._hour_height = HOUR_HEIGHT
        self._holy_sig = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Header ──────────────────────────────────────────────────────
        self._header = QWidget()
        self._header.setFixedHeight(52)
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(LABEL_WIDTH + 8, 0, 12, 0)
        header_layout.setSpacing(8)

        self._date_label = QLabel()
        font = QFont()
        font.setPointSize(14)
        font.setWeight(QFont.Weight.DemiBold)
        self._date_label.setFont(font)
        header_layout.addWidget(self._date_label)

        self._count_label = QLabel()
        self._count_label.setFont(QFont())
        header_layout.addWidget(self._count_label)

        header_layout.addStretch()

        self._brief_btn = QPushButton("\U0001f305  Brief Me")
        self._brief_btn.setObjectName("flat")
        self._brief_btn.setToolTip("Read today's schedule aloud")
        self._brief_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._brief_btn.clicked.connect(self.briefing_requested)
        header_layout.addWidget(self._brief_btn)

        layout.addWidget(self._header)

        # ── All-day strip (task deadlines) ───────────────────────────────
        self._allday_strip = QWidget()
        self._allday_strip.setVisible(False)
        self._allday_strip_layout = QHBoxLayout(self._allday_strip)
        self._allday_strip_layout.setContentsMargins(LABEL_WIDTH + 4, 3, 8, 3)
        self._allday_strip_layout.setSpacing(4)
        layout.addWidget(self._allday_strip)

        # ── Scrollable body: time labels + timeline ──────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none;")

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # Time labels column
        self._time_col = QWidget()
        self._time_col.setFixedWidth(LABEL_WIDTH)
        self._time_col.setFixedHeight(self._hour_height * 24)
        self._time_labels: list[QLabel] = []
        time_layout = QVBoxLayout(self._time_col)
        time_layout.setContentsMargins(0, 0, 4, 0)
        time_layout.setSpacing(0)
        for h in range(24):
            label_text = _vp.hour_label(h)
            lbl = QLabel(label_text)
            lbl.setFixedHeight(self._hour_height)
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            self._time_labels.append(lbl)
            time_layout.addWidget(lbl)
        body_layout.addWidget(self._time_col)

        # Timeline container (rebuilt on navigate)
        self._timeline_container = QWidget()
        self._timeline_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self._timeline_container.setFixedHeight(self._hour_height * 24)
        self._tc_layout = QVBoxLayout(self._timeline_container)
        self._tc_layout.setContentsMargins(0, 0, 0, 0)
        self._tc_layout.setSpacing(0)
        body_layout.addWidget(self._timeline_container, stretch=1)

        # The body is a 24-hour canvas; the window shows only the hours
        # chosen in Settings ▸ Appearance ▸ Show hours (visible_hours.py).
        from assistant.calendar_ui.visible_hours import HourWindow
        self._hours = (0, 24)
        self._span = (0, 24)
        self._window = HourWindow(body)
        scroll.setWidget(self._window)
        layout.addWidget(scroll, stretch=1)
        self._scroll = own_scrollbars(scroll)

        # Compress hour rows to fit the available height instead of always
        # scrolling — recalculated whenever the scroll viewport is resized.
        scroll.viewport().installEventFilter(self)
        QTimer.singleShot(0, lambda: self._recalc_hour_height(scroll.viewport().height()))

        # Refresh current-time indicator every minute
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(60_000)
        self._tick_timer.timeout.connect(self._tick_time)
        self._tick_timer.start()

        self._build_timeline()
        self._apply_theme_styles()
        self._update_header()

        QTimer.singleShot(120, self._scroll_to_now)

    def eventFilter(self, obj, event):
        if obj is self._scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._recalc_hour_height(event.size().height())
        return super().eventFilter(obj, event)

    def relabel(self) -> None:
        """The clock setting changed: redraw the hour labels and the blocks."""
        for h, lbl in enumerate(self._time_labels):
            lbl.setText(_vp.hour_label(h))
        self.refresh()

    def set_visible_hours(self, first: int, last: int) -> None:
        """Show hours first…last — widened when the day has an event outside
        them (calendar_ui/visible_hours.py)."""
        self._hours = (first, last)
        self._set_span(self._widened())

    def _widened(self) -> tuple:
        from assistant.calendar_ui.visible_hours import widen
        events = (getattr(self._timeline, "_events", None) or []) if self._timeline else []
        return widen(*self._hours, events)

    def _set_span(self, span: tuple) -> None:
        self._span = span
        self._recalc_hour_height(self._scroll.viewport().height(), force=True)
        self._scroll_to_now()

    def _recalc_hour_height(self, viewport_h: int, force: bool = False) -> None:
        """Size the hour rows so the shown hours fill the window, only
        falling back to scrolling below MIN_HOUR_HEIGHT."""
        if viewport_h <= 0:
            return
        from assistant.calendar_ui.visible_hours import fit
        span = getattr(self, "_span", (0, 24))
        ceiling = HOUR_HEIGHT if span == (0, 24) else HOUR_HEIGHT * 2
        new_h = _vp.fixed_hour_height() or fit(viewport_h, *span, MIN_HOUR_HEIGHT, ceiling)
        if new_h != self._hour_height:
            self._hour_height = new_h
            self._time_col.setFixedHeight(new_h * 24)
            for lbl in self._time_labels:
                lbl.setFixedHeight(new_h)
            self._timeline_container.setFixedHeight(new_h * 24)
            if self._timeline:
                self._timeline.set_hour_height(new_h)
        elif not force:
            return
        self._window.set_window(*span, new_h)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def navigate(self, date: datetime.date) -> None:
        self._date = date
        self._build_timeline()
        self._update_header()
        QTimer.singleShot(50, self._scroll_to_now)

    def refresh(self) -> None:
        events = self._db.get_events_for_day(self._date)
        # A shared or linked calendar's items are chips in the strip, not
        # blocks over your own events on the hours (feed_events).
        timed, self._allday_events = split_all_day(events)
        if self._timeline:
            self._timeline.load_events(timed)
        self._update_count(len(events))
        self._refresh_allday()
        self._refresh_holy()
        # An event outside the chosen hours widens the window, this day only.
        span = self._widened()
        if span != self._span:
            self._set_span(span)

    def _refresh_holy(self) -> None:
        """Hand the timeline the Shabbat / yom tov windows touching this day."""
        self._holy_sig = holy_times.signature()
        if not self._timeline:
            return
        windows = []
        if holy_times.enabled(self._hebrew_config):
            israel = getattr(self._hebrew_config, "israel_holidays", True) \
                if self._hebrew_config else True
            windows = holy_times.windows_for(self._date, self._date, israel)
        self._timeline.set_holy_windows(windows)
        tint = ""
        if day_tint.enabled(self._hebrew_config):
            tint = day_tint.colors_for(self._date, self._date,
                                       getattr(self._hebrew_config, "israel_holidays", True)).get(self._date, "")
        self._timeline.set_day_tint(tint)

    #: all-day chips drawn in the strip before the rest go in "+N more"
    ALLDAY_CHIPS = 6

    def _refresh_allday(self) -> None:
        layout = self._allday_strip_layout
        while layout.count():
            w = layout.takeAt(0).widget()
            if w:
                w.deleteLater()

        date_str = self._date.isoformat()
        todos = [
            t for t in self._db.get_todos(include_completed=False)
            if t.get("due_date", "")[:10] == date_str
            and not t.get("linked_event_id")      # its event stands for it (TASKS 70)
        ]
        holidays = []
        if self._hebrew_config and self._hebrew_config.show_holidays:
            from assistant.occasions.feed import shown_holidays as _shown
            for h in _shown(enumerate_holidays(self._date, self._date, israel=self._hebrew_config.israel_holidays)):
                holidays.append(h)

        from assistant.calendar_ui.occasion_ui import OccasionBanner, banners_between
        occasions = banners_between(self._date, self._date).get(date_str, [])
        chips = getattr(self, "_allday_events", [])
        if todos or holidays or occasions or chips:
            # Scale with the user's configured Day font size like every
            # other element in this view already does, instead of a
            # hardcoded small size that ignores it.
            pill_fs = 10 if not self._ui_config else max(9, self._ui_config.font_day - 3)
            pill_h = 22 if not self._ui_config else max(22, self._ui_config.font_day + 8)
            for b in occasions:
                ob = OccasionBanner(b, font_size=pill_fs)
                ob.setFixedHeight(pill_h)
                layout.addWidget(ob)
            for h in holidays:
                is_erev = self._date == h.gregorian_erev_start
                banner = HolidayBanner(h.name_en, h.category, is_erev, font_size=pill_fs)
                banner.setFixedHeight(pill_h)
                layout.addWidget(banner)
            add_pills(layout, chips, self.ALLDAY_CHIPS, self.event_clicked.emit, pill_fs, pill_h)
            for todo in todos:
                pill = _TodoPill(todo, font_size=pill_fs, pill_height=pill_h)
                layout.addWidget(pill)
            layout.addStretch()
            self._allday_strip.setFixedHeight(pill_h + 8)
            self._allday_strip.setVisible(True)
        else:
            self._allday_strip.setVisible(False)

    def apply_theme(self, dark: bool) -> None:
        _styles._dark = dark
        self._apply_theme_styles()
        if self._timeline:
            self._timeline._apply_bg()
        self.refresh()

    def apply_hebrew_config(self, hebrew_config) -> None:
        self._hebrew_config = hebrew_config
        self._update_header()
        self.refresh()

    def apply_ui_config(self, ui_config) -> None:
        self._ui_config = ui_config
        self._apply_theme_styles()
        if self._timeline:
            self._timeline._ui_config = ui_config
        self.refresh()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_timeline(self) -> None:
        while self._tc_layout.count():
            item = self._tc_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self._timeline = DayTimeline(self._date)
        # a rebuilt timeline (a new day) keeps the settings: it started with
        # none, so the Day font size and the overlap layout were lost on
        # navigating (found 2026-12-06 rendering the overlap layouts)
        self._timeline._ui_config = self._ui_config
        if self._hour_height != self._timeline.hour_height:
            self._timeline.set_hour_height(self._hour_height)
        self._timeline.slot_double_clicked.connect(self.datetime_double_clicked)
        self._timeline.event_clicked.connect(self.event_clicked)
        self._timeline.event_rescheduled.connect(self.event_rescheduled)
        self._tc_layout.addWidget(self._timeline)
        self.refresh()

    def _update_header(self) -> None:
        today = datetime.date.today()
        if self._date == today:
            prefix = "Today"
        elif self._date == today + datetime.timedelta(days=1):
            prefix = "Tomorrow"
        elif self._date == today - datetime.timedelta(days=1):
            prefix = "Yesterday"
        else:
            prefix = None

        date_str = self._date.strftime("%A, %B %-d, %Y")
        self._date_label.setText(f"{prefix} \u2014 {date_str}" if prefix else date_str)
        # Brief Me button only makes sense for today
        self._brief_btn.setVisible(self._date == today)
        # Hebrew date is shown once, in the main window's toolbar title
        # (CalendarWindow._title_with_hebrew) \u2014 showing it here too was
        # redundant duplicate content unique to Day view.

    def _update_count(self, n: int) -> None:
        if n == 0:
            self._count_label.setText("No events")
        elif n == 1:
            self._count_label.setText("\u00b7 1 event")
        else:
            self._count_label.setText(f"\u00b7 {n} events")

    def _tick_time(self) -> None:
        # Re-sync to the OS timezone in case it changed while the app was
        # running (e.g. laptop travel) — datetime.now() can otherwise keep
        # using the zone that was active when the process started.
        _time.tzset()
        if self._timeline and self._date == datetime.date.today():
            self._timeline._overlay.update()
        # A phone that reported a new position moves the Shabbat lines.
        if self._holy_sig != holy_times.signature():
            self._refresh_holy()

    def _scroll_to_now(self) -> None:
        """Today opens near now; any other day at its top (8 AM for the whole
        day). Positions are the window's: 0 is its first hour. When the
        chosen hours fit, there is nothing to scroll and this is a no-op."""
        first, last = getattr(self, "_span", (0, 24))
        top = self._hour_height * (8 if (first, last) == (0, 24) else first)
        if self._date == datetime.date.today():
            now = datetime.datetime.now()
            y = int((now.hour * 60 + now.minute) / 60 * self._hour_height)
            if first <= now.hour < last:
                top = max(self._hour_height * first, y - 120)
        self._scroll.verticalScrollBar().setValue(max(0, top - self._hour_height * first))

    def _apply_theme_styles(self) -> None:
        dark = _styles._dark
        bg = _styles.D_WHITE if dark else WHITE
        border = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        text2 = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
        text_main = _styles.D_GRAY_DARK if dark else GRAY_DARK

        self._header.setStyleSheet(
            f"background-color: {bg}; border-bottom: 1px solid {border};"
        )
        self._allday_strip.setStyleSheet(
            f"background-color: {bg}; border-bottom: 1px solid {border};"
        )
        self._time_col.setStyleSheet(f"background-color: {bg};")
        fs = 11 if not self._ui_config else self._ui_config.font_day - 2
        for lbl in self._time_labels:
            lbl.setStyleSheet(f"font-size: {fs}px; color: {text2}; padding-top: 2px;")

        main_fs = 14 if not self._ui_config else self._ui_config.font_day + 1
        font = self._date_label.font()
        font.setPointSize(main_fs)
        self._date_label.setFont(font)
        self._date_label.setStyleSheet(f"color: {text_main};")
        self._count_label.setStyleSheet(f"color: {text2};")
