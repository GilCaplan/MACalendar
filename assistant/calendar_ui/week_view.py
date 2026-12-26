"""Week calendar view with hourly time slots."""

from __future__ import annotations

import datetime
import html as _html
import logging
import time as _time

from PyQt6.QtCore import QByteArray, QEvent, QMimeData, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGridLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import day_tint
from assistant.calendar_ui.allday_pill import TodoPill, add_pills
from assistant.calendar_ui.feed_events import CHIP_EDGE, behind, muted, split_all_day
from assistant.calendar_ui.feed_events import ink as feed_ink
from assistant.calendar_ui.scrollbars import own_scrollbars

logger = logging.getLogger(__name__)

import assistant.calendar_ui.styles as _styles
from assistant.calendar_ui import holy_times
from assistant.calendar_ui import view_prefs as _vp
from assistant.calendar_ui.month_view import HolidayBanner
from assistant.calendar_ui.styles import GRAY_BORDER, GRAY_DARK, GRAY_TEXT, WEEKEND_BG, WHITE
from assistant.hebrew_calendar import (
    enumerate_holidays,
    hebrew_day_label,
    hebrew_month_name,
    hebrew_month_year_string,
)

HOUR_HEIGHT = 48       # px per hour at full size (also the ceiling when compressing)
MIN_HOUR_HEIGHT = 22   # px per hour floor before the view falls back to scrolling
LABEL_WIDTH = 52   # px for time labels on left
RESIZE_HANDLE = 7  # px at top/bottom edge that activate resize mode
_COL_GAP = 2       # px between side-by-side overlapping event columns
_LEFT_PAD = 2
_RIGHT_PAD = 2
_STACK_STEP = 8    # px each overlapping card steps in (binder tabs)
_READ_STEP = 120   # …or as far as it takes to read the buried card (stack_layout)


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


class EventBlock(QLabel):
    """Colored block representing an event in the week grid."""

    clicked = pyqtSignal(dict)
    resized = pyqtSignal(int, dict)  # (event_id, {start_time, end_time})

    # Roomy padding is used when there's space for the full two-line
    # title+time label; tight padding kicks in for compact, short-event
    # blocks so every spare pixel goes to the text instead of whitespace.
    # Each tuple is (top, right, bottom, left) to match CSS padding order.
    _PAD_ROOMY = (3, 5, 3, 8)
    _PAD_TIGHT = (1, 4, 1, 6)

    def __init__(self, event: dict, font_size: int = 11, hour_height: int = HOUR_HEIGHT, parent=None):
        super().__init__(parent)
        self.event = event
        self._color = event.get("color", _styles.BLUE)
        from assistant.calendar_ui.merged_db import done_prefix, owner_prefix  # display only
        self._title_raw = owner_prefix(event) + done_prefix(event) + event.get("title", "")
        self._title_html = _html.escape(self._title_raw)
        from assistant.calendar_ui import view_prefs as _vpt
        self._icons = _vpt.title_icons(event.get("title", ""))
        self._start = event.get("start_time", "")
        self._end = event.get("end_time", "")
        self._font_size = font_size
        self._hour_height = hour_height
        self._drag_start = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        # Resize state
        self._resize_edge: str | None = None  # "top" or "bottom"
        self._resize_orig_top = 0
        self._resize_orig_height = 0
        self._resize_press_y = 0  # parent-relative y at press
        #: visible width when buried in a stack (0 = whole card) — the text
        #: wraps or elides inside it, so the strip that shows is readable
        self._strip = 0
        #: text starts this far down (indent layout); a band writes up its side
        self._label_top = 0
        self._band = False
        self._label_cut = 0                  # …and stops this far above the bottom
        self._update_display()

    def set_layout_marks(self, label_top: int, band: bool, label_cut: int = 0) -> None:
        self._label_top, self._band = max(0, int(label_top)), bool(band)
        self._label_cut = max(0, int(label_cut))
        self._update_display()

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
        paint_band(self, self._title_raw,
                   f"{_vp.fmt_hhmm(self._start, compact=True)}–{_vp.fmt_hhmm(self._end, compact=True)}",
                   feed_ink(self.event, self._color, _styles.on_color, _styles._dark))

    def set_strip(self, strip: int) -> None:
        self._strip = max(0, int(strip))
        self._update_display()

    def _edge_color(self) -> str:
        """Another person's event shows WHOSE it is as its left edge, in their
        colour; the card keeps its own category colour (Gil, 2026-09-28)."""
        if self.event.get("shared") and self.event.get("owner_color"):
            return self.event["owner_color"]
        return "rgba(0,0,0,0.30)"

    def _apply_style(self, pad: tuple[int, int, int, int]) -> None:
        top, right, bottom, left = pad
        top += self._label_top
        bottom += self._label_cut
        if self._strip and self.width() > self._strip:
            right += self.width() - self._strip
        self.setStyleSheet(
            f"""
            QLabel {{
                {CHIP_EDGE if self._chip else ""}
                background-color: {muted(self._color) if behind(self.event) else self._color};
                color: {feed_ink(self.event, self._color, _styles.on_color, _styles._dark)};
                border-radius: 4px;
                font-size: {self._font_size}px;
                font-weight: 700;
                padding: {top}px {right}px {bottom}px {left}px;
                border-left: {5 if self.event.get("shared") else 4}px solid {self._edge_color()};
                border-bottom: 1px solid rgba(0,0,0,0.20);
            }}
            """
        )

    def _update_display(self) -> None:
        """Pick a one-line or two-line label depending on the block's actual
        height, so events stay readable no matter how short their duration or
        how far the user has dragged a resize handle. Runs from resizeEvent,
        so it re-evaluates live during interactive resize, window resize, and
        the initial layout pass alike."""
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return

        title_font = QFont(self.font())
        title_font.setPixelSize(self._font_size)
        title_font.setBold(True)
        title_fm = QFontMetrics(title_font)

        sub_size = max(self._font_size - 2, 8)
        sub_font = QFont(self.font())
        sub_font.setPixelSize(sub_size)
        sub_fm = QFontMetrics(sub_font)

        if self._band:                       # written up the side by paintEvent
            self._apply_style(self._PAD_TIGHT)
            self.setText("")
            return

        def content_h(pad):
            return h - pad[0] - self._label_top - self._label_cut - pad[2] - 1  # -1 for the border-bottom

        two_line_h = title_fm.height() + 2 + sub_fm.height()

        if content_h(self._PAD_ROOMY) >= two_line_h:
            self._apply_style(self._PAD_ROOMY)
            self.setFont(QFont())  # let the rich-text spans own size/weight
            self.setWordWrap(True)
            self.setTextFormat(Qt.TextFormat.RichText)
            self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            # the title wraps onto the lines above the time when it fits them;
            # else one line shortened with "…" ("Team standu" was cut mid-word)
            pad = self._PAD_ROOMY
            vis_w = min(w, self._strip) if self._strip else w
            avail_w = max(vis_w - pad[1] - pad[3] - 6 - (self._font_size + 3) * len(self._icons), 10)
            lines = max(1, (content_h(pad) - 2 - sub_fm.height()) // title_fm.height())
            words = self._title_raw.split()
            fits = all(title_fm.horizontalAdvance(x) <= avail_w for x in words) and \
                title_fm.boundingRect(0, 0, avail_w, 10_000, Qt.TextFlag.TextWordWrap,
                                      self._title_raw).height() <= lines * title_fm.height()
            title = self._title_raw if fits else \
                title_fm.elidedText(self._title_raw, Qt.TextElideMode.ElideRight, avail_w)
            self.setText(
                f"<b style='font-size:{self._font_size}px'>{self._icon_html()}{_html.escape(title)}</b>"
                f"<br><span style='font-size:{sub_size}px;"
                f"opacity:0.82'>{_vp.fmt_hhmm(self._start, compact=True)}–{_vp.fmt_hhmm(self._end, compact=True)}</span>"
            )
        else:
            # Not enough vertical room for both lines: drop the time-range
            # subtitle and show a single, vertically-centered, elided title
            # instead of letting the two-line rich text get clipped.
            pad = self._PAD_TIGHT
            self._apply_style(pad)
            self.setFont(title_font)
            self.setWordWrap(False)
            self.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            vis_w = min(w, self._strip) if self._strip else w
            avail_w = max(vis_w - pad[1] - pad[3] - 4, 10)  # -4 for the border-left strip
            avail_w = max(avail_w - (self._font_size + 3) * len(self._icons), 10)
            elided = title_fm.elidedText(self._title_raw, Qt.TextElideMode.ElideRight, avail_w)
            if self._icons:
                self.setTextFormat(Qt.TextFormat.RichText)
                self.setText(self._icon_html() + _html.escape(elided))
            else:
                self.setTextFormat(Qt.TextFormat.PlainText)
                self.setText(elided)

    def _icon_html(self) -> str:
        """The title's icons as rich text, in the block's text colour."""
        from assistant.calendar_ui import icons as _icons
        ink = feed_ink(self.event, self._color, _styles.on_color, _styles._dark)
        return "".join(_icons.html(n, ink, self._font_size) + "&nbsp;" for n in self._icons)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_display()

    @property
    def _snap_px(self) -> int:
        return max(self._hour_height // 4, 3)  # 15-minute snap grid

    #: a day's further all-day event (stack_layout): its height is not its hours,
    #: so it has no edges to pull
    _chip = False

    def _edge_at(self, y: int) -> str | None:
        if self._chip:
            return None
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


class DayColumn(QWidget):
    """One vertical day column in the week view."""

    slot_double_clicked = pyqtSignal(datetime.datetime)
    event_clicked = pyqtSignal(dict)
    event_rescheduled = pyqtSignal(int, dict)

    def __init__(self, date: datetime.date, parent=None):
        super().__init__(parent)
        self.date = date
        self.hour_height = HOUR_HEIGHT
        self.setMinimumWidth(80)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.hour_height * 24)

        self.is_today = date == datetime.date.today()
        self.is_weekend = date.weekday() >= 5
        self._event_widgets: list[EventBlock] = []
        self._events: list[dict] = []
        self._drag_hover = False
        self._ui_config = None
        self._press_y: int = -1
        self._pending_click_dt: datetime.datetime | None = None
        self.setAcceptDrops(True)
        self._apply_bg()
        # Shabbat / yom tov lines (holy_times.py): the wash is painted by this
        # column under its events, the lines by a mouse-transparent overlay
        # above them. Created hidden; `set_holy_windows` shows it.
        self._holy_windows: list = []
        self._holy_overlay = holy_times.HolyTimesOverlay(
            self.date, self, hour_height=self.hour_height, font_px=9)
        self._holy_overlay.setVisible(False)
        self._overlay: TimeIndicatorOverlay | None = None
        if self.is_today:
            self._overlay = TimeIndicatorOverlay(self.date, self, hour_height=self.hour_height)
        self._raise_overlays()

    def _raise_overlays(self) -> None:
        """Keep the Shabbat lines above the events and the now-line above both."""
        self._holy_overlay.raise_()
        if self._overlay:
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
        if self.is_today:
            bg = _styles.D_BLUE_LIGHT if dark else _styles.BLUE_LIGHT
        elif self.is_weekend:
            bg = _styles.D_WEEKEND_BG if dark else WEEKEND_BG
        else:
            bg = _styles.D_WHITE if dark else WHITE
        self.setStyleSheet(f"background-color: {bg};")

    @staticmethod
    def _to_min(t: str) -> int:
        try:
            h, m = map(int, t.split(":"))
            return h * 60 + m
        except Exception:
            return 0

    def _compute_layout(self, events: list[dict], avail_w: int, font_size: int = 11):
        """Returns [(event, x, w, top, height), ...] with overlap columns."""
        if not events:
            return []

        # Floor scales with the configured font so a larger Week font size
        # still leaves room for at least one readable line; EventBlock itself
        # adapts its label (drops the time subtitle) whenever a block ends up
        # too short for two lines, so this only needs to guarantee that much.
        min_block_h = max(20, font_size + 9)

        from assistant.calendar_ui.stack_layout import CHIP_TOP, stacked_layout
        self._placed = stacked_layout(events, avail_w, self.hour_height, min_block_h, _LEFT_PAD, _RIGHT_PAD,
                                      _STACK_STEP, self._to_min, read_step=_READ_STEP,
                                      mode=getattr(self._ui_config, "overlap_layout", "indent")
                                      if self._ui_config else "indent", chip_top=max(CHIP_TOP, 3 * font_size + 23))
        return [(pl.event, pl.x, pl.w, pl.top, pl.height) for pl in self._placed]

    def load_events(self, events: list[dict]) -> None:
        self._events = events
        for w in self._event_widgets:
            w.deleteLater()
        self._event_widgets.clear()
        self._popped = None

        fs = 11 if not self._ui_config else self._ui_config.font_week
        self._fs = fs
        for ev, x, w, top, h in self._compute_layout(events, self.width(), fs):
            block = EventBlock(ev, font_size=fs, hour_height=self.hour_height, parent=self)
            pl = self._placed[len(self._event_widgets)]
            block._chip = pl.chip                # before the marks below, which restyle it
            block._stack = (pl.depth, pl.stack_size, pl.full_x, pl.full_w)
            block.clicked.connect(self._on_block_clicked)
            block.resized.connect(self.event_rescheduled)
            block.setGeometry(x, top, w, h)
            block._stack_strip = pl.strip
            # set_strip refreshes the label, which setGeometry() on a still-
            # hidden widget doesn't reliably do through resizeEvent.
            block.set_strip(pl.strip)
            block._marks = (pl.label_top, pl.band, pl.label_cut)
            block.set_layout_marks(*block._marks)
            if not behind(ev):          # a card behind lies flat; yours lifts off the page
                shadow = QGraphicsDropShadowEffect()
                shadow.setBlurRadius(6)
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
        block._strip = 0
        block._label_top, block._band, block._label_cut = 0, False, 0   # popped out: a whole card, its name at the top
        block.setGeometry(full_x, block.y(), full_w, block.height())
        block._update_display()
        block._update_display()
        block.raise_()
        eff = block.graphicsEffect()
        if eff is not None:
            eff.setBlurRadius(18); eff.setOffset(0, 5); eff.setColor(QColor(0, 0, 0, 140))
        self._popped = block
        self._raise_overlays()

    def _unpop(self) -> None:
        block = getattr(self, "_popped", None)
        if block is None:
            return
        try:
            block.setGeometry(block._popped_geom)
            block.set_strip(getattr(block, "_stack_strip", 0))
            block.set_layout_marks(*getattr(block, "_marks", (0, False, 0)))
            eff = block.graphicsEffect()
            if eff is not None:
                eff.setBlurRadius(6); eff.setOffset(0, 2); eff.setColor(QColor(0, 0, 0, 55))
            for w in self._event_widgets:
                if w is not block and getattr(w, "_stack", (0,))[0] > block._stack[0]:
                    w.raise_()
            self._raise_overlays()
        except RuntimeError:
            pass
        self._popped = None

    def set_hour_height(self, hour_height: int) -> None:
        """Rescale this column's timeline (called by WeekView when the window is resized)."""
        if hour_height == self.hour_height:
            return
        self.hour_height = hour_height
        self.setFixedHeight(hour_height * 24)
        self._holy_overlay.set_hour_height(hour_height)
        if self._overlay:
            self._overlay.set_hour_height(hour_height)
        if self._events:
            self.load_events(self._events)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._events:
            layout = self._compute_layout(self._events, self.width(), getattr(self, "_fs", 11))
            for block, item in zip(self._event_widgets, layout):
                block.setGeometry(item[1], block.y(), item[2], block.height())
                block._update_display()
        self._holy_overlay.resize(self.size())
        if self._overlay:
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
        self._pending_click_dt = None  # cancel single-click timer on double-click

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
            y = max(event.position().y(), 0)
            total_min = int(y / self.hour_height * 60)
            total_min = (total_min // 30) * 30
            new_h = min(max(total_min // 60, 0), 23)
            new_m = total_min % 60
            new_start = f"{new_h:02d}:{new_m:02d}"
            self.event_rescheduled.emit(event_id, {"date": self.date.isoformat(), "start_time": new_start})
            event.acceptProposedAction()
        except Exception:
            logger.exception("Dropping an event on the week view failed; drop ignored")

    def paintEvent(self, event):
        super().paintEvent(event)
        dark = _styles._dark
        border_color = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        painter = QPainter(self)
        # The whole day by its kind (TASKS 78), then the Shabbat wash over it,
        # both under the events (they are child widgets and paint after this).
        day_tint.paint(painter, self.rect(), getattr(self, "_day_tint", ""), dark)
        if self._holy_windows:
            holy_times.paint_tint(painter, self.date, self._holy_windows,
                                  self.hour_height, self.width(), dark)
        painter.setPen(QPen(QColor(*_styles.D_GRID_LINE) if dark else QColor(border_color)))
        # Hour lines
        for h in range(25):
            y = h * self.hour_height
            painter.drawLine(0, y, self.width(), y)
        # Right border
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        if self._drag_hover:
            tint = QColor(_styles.BLUE)
            tint.setAlpha(70)
            painter.fillRect(self.rect(), tint)


class WeekView(QWidget):
    """
    Full week view with a time axis on the left and 7 day columns.
    Signals:
        datetime_double_clicked(datetime) — double-click on a time slot
        event_clicked(event_dict)
    """

    datetime_double_clicked = pyqtSignal(datetime.datetime)
    event_clicked = pyqtSignal(dict)
    todo_clicked = pyqtSignal(dict)
    event_rescheduled = pyqtSignal(int, dict)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        today = datetime.date.today()
        self._week_start = _vp.week_start(today)
        self._day_columns: list[DayColumn] = []
        self._ui_config = None
        self._hebrew_config = None
        self._hour_height = HOUR_HEIGHT
        self._holy_sig = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Day header row
        self._header = QWidget()
        self._header.setFixedHeight(48)
        self._header_layout = QGridLayout(self._header)
        self._header_layout.setContentsMargins(0, 4, 0, 4)
        self._header_layout.setSpacing(0)
        layout.addWidget(self._header)

        # All-day strip (task deadlines) — hidden until there are due tasks
        self._allday_row = QWidget()
        self._allday_row.setVisible(False)
        self._allday_layout = QGridLayout(self._allday_row)
        self._allday_layout.setContentsMargins(LABEL_WIDTH, 2, 0, 2)
        self._allday_layout.setSpacing(0)
        layout.addWidget(self._allday_row)
        self._allday_cells: list[QWidget] = []

        # Scrollable body
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none;")

        body = QWidget()
        body_layout = QGridLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # Time labels column
        self._time_col = QWidget()
        time_col = self._time_col
        time_col.setFixedWidth(LABEL_WIDTH)
        time_col.setFixedHeight(self._hour_height * 24)
        self._time_labels: list[QLabel] = []
        time_layout = QVBoxLayout(time_col)
        time_layout.setContentsMargins(0, 0, 4, 0)
        time_layout.setSpacing(0)
        for h in range(24):
            lbl = QLabel(_vp.hour_label(h))
            lbl.setFixedHeight(self._hour_height)
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            self._time_labels.append(lbl)
            time_layout.addWidget(lbl)

        body_layout.addWidget(time_col, 0, 0)
        body_layout.setColumnStretch(0, 0)

        self._col_container = QWidget()
        self._col_layout = QGridLayout(self._col_container)
        self._col_layout.setContentsMargins(0, 0, 0, 0)
        self._col_layout.setSpacing(0)
        body_layout.addWidget(self._col_container, 0, 1)
        body_layout.setColumnStretch(1, 1)

        # The body is a 24-hour canvas; the window shows only the hours
        # chosen in Settings ▸ Appearance ▸ Show hours (visible_hours.py).
        from assistant.calendar_ui.visible_hours import HourWindow
        self._window = HourWindow(body)
        scroll.setWidget(self._window)
        layout.addWidget(scroll, stretch=1)
        self._scroll = own_scrollbars(scroll)

        # Compress hour rows to fit the available height instead of always
        # scrolling — recalculated whenever the scroll viewport is resized.
        scroll.viewport().installEventFilter(self)

        # Open at the first chosen hour (Settings ▸ Appearance ▸ Show hours),
        # or 8am when the whole day is shown.
        self._hours = (0, 24)
        #: the hours on screen: the chosen ones, widened to hold this week's events
        self._span = (0, 24)
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(100, self._scroll_to_first_hour)
        QTimer.singleShot(0, lambda: self._recalc_hour_height(scroll.viewport().height()))

        self._rebuild_columns()
        self._apply_theme_styles()

        # Refresh current-time indicator every minute
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(60_000)
        self._tick_timer.timeout.connect(self._tick_time)
        self._tick_timer.start()

    def eventFilter(self, obj, event):
        if obj is self._scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._recalc_hour_height(event.size().height())
        return super().eventFilter(obj, event)

    def relabel(self) -> None:
        """The view settings changed (clock, first day, shown days): redraw
        the hour labels and rebuild the columns."""
        for h, lbl in enumerate(self._time_labels):
            lbl.setText(_vp.hour_label(h))
        self._week_start = _vp.week_start(self._week_start + datetime.timedelta(days=3))
        self._rebuild_columns()

    def set_visible_hours(self, first: int, last: int) -> None:
        """Show hours first…last — widened when this week has an event
        outside them (calendar_ui/visible_hours.py)."""
        self._hours = (first, last)
        self._set_span(self._widened())

    def _widened(self) -> tuple:
        from assistant.calendar_ui.visible_hours import widen
        events = [ev for col in self._day_columns for ev in getattr(col, "_events", [])]
        return widen(*self._hours, events)

    def _set_span(self, span: tuple) -> None:
        self._span = span
        self._recalc_hour_height(self._scroll.viewport().height(), force=True)
        self._scroll_to_first_hour()

    def _scroll_to_first_hour(self) -> None:
        # The whole day opens at 8 AM; chosen hours are all there is — the top.
        top = self._hour_height * 8 if self._span == (0, 24) else 0
        self._scroll.verticalScrollBar().setValue(top)

    def _recalc_hour_height(self, viewport_h: int, force: bool = False) -> None:
        """Size the hour rows so the shown hours fill the window, only
        falling back to scrolling below MIN_HOUR_HEIGHT."""
        if viewport_h <= 0:
            return
        from assistant.calendar_ui.visible_hours import fit
        span = getattr(self, "_span", (0, 24))
        # a short span may grow its rows past the full-day size, to fill
        ceiling = HOUR_HEIGHT if span == (0, 24) else HOUR_HEIGHT * 2
        new_h = _vp.fixed_hour_height() or fit(viewport_h, *span, MIN_HOUR_HEIGHT, ceiling)
        if new_h != self._hour_height:
            self._hour_height = new_h
            self._time_col.setFixedHeight(new_h * 24)
            for lbl in self._time_labels:
                lbl.setFixedHeight(new_h)
            for col in self._day_columns:
                col.set_hour_height(new_h)
        elif not force:
            return
        self._window.set_window(*span, new_h)

    def _tick_time(self) -> None:
        # Re-sync to the OS timezone in case it changed while the app was
        # running (e.g. laptop travel) — datetime.now() can otherwise keep
        # using the zone that was active when the process started.
        _time.tzset()
        for col in self._day_columns:
            if col._overlay:
                col._overlay.update()
        # The phone may have reported a new position to the API (it writes
        # location.json); when that moves the minutes, redraw the lines.
        if self._holy_sig != holy_times.signature():
            self._refresh_holy()

    def _refresh_holy(self) -> None:
        """Recompute and hand each column the Shabbat / yom tov windows it overlaps."""
        self._holy_sig = holy_times.signature()
        windows = []
        if holy_times.enabled(self._hebrew_config):
            israel = getattr(self._hebrew_config, "israel_holidays", True) \
                if self._hebrew_config else True
            windows = holy_times.windows_for(
                self._week_start, self._week_start + datetime.timedelta(days=6), israel)
        tints = {}
        if day_tint.enabled(self._hebrew_config):
            tints = day_tint.colors_for(self._week_start, self._week_start + datetime.timedelta(days=6),
                                        getattr(self._hebrew_config, "israel_holidays", True))
        for col in self._day_columns:
            col.set_holy_windows(windows)
            col.set_day_tint(tints.get(col.date, ""))

    def apply_theme(self, dark: bool) -> None:
        """Switch between light and dark theme and rebuild."""
        _styles._dark = dark
        self._apply_theme_styles()
        self._rebuild_columns()

    def apply_ui_config(self, ui_config) -> None:
        self._ui_config = ui_config
        self._apply_theme_styles()
        self._rebuild_columns()

    def apply_hebrew_config(self, hebrew_config) -> None:
        self._hebrew_config = hebrew_config
        self._rebuild_columns()
        self.refresh()

    def _apply_theme_styles(self) -> None:
        """Reapply stylesheet constants that depend on the current theme."""
        dark = _styles._dark
        bg = _styles.D_WHITE if dark else WHITE
        border = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        text2 = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
        self._header.setStyleSheet(
            f"background-color: {bg}; border-bottom: 1px solid {border};"
        )
        self._allday_row.setStyleSheet(
            f"background-color: {bg}; border-bottom: 1px solid {border};"
        )
        self._time_col.setStyleSheet(f"background-color: {bg};")
        fs = 11 if not self._ui_config else self._ui_config.font_week
        for lbl in self._time_labels:
            lbl.setStyleSheet(f"font-size: {fs}px; color: {text2}; padding-top: 2px;")

    def navigate(self, week_start: datetime.date) -> None:
        self._week_start = week_start
        self._rebuild_columns()

    #: all-day chips a day's cell draws before the rest go in "+N more" — a
    #: week cell is narrow and a row of them would grow the whole strip
    ALLDAY_CHIPS = 3

    def refresh(self) -> None:
        events = self._db.get_events_for_week(self._week_start)
        by_date: dict[str, list] = {}
        chips_by_date: dict[str, list] = {}
        timed, chips = split_all_day(events)      # a shared or linked calendar's items are chips (feed_events)
        for ev in timed:
            by_date.setdefault(ev["date"], []).append(ev)
        for ev in chips:
            chips_by_date.setdefault(ev["date"], []).append(ev)

        week_end = self._week_start + datetime.timedelta(days=6)
        todos_by_date: dict[str, list] = {}
        for t in self._db.get_todos(include_completed=False):
            if t.get("linked_event_id"):
                continue        # its event stands for it (TASKS 70): never drawn twice
            due = t.get("due_date", "")
            if due:
                try:
                    due_d = datetime.date.fromisoformat(due)
                except ValueError:
                    continue
                if self._week_start <= due_d <= week_end:
                    todos_by_date.setdefault(due, []).append(t)

        holidays_by_date: dict[str, list] = {}
        if self._hebrew_config and self._hebrew_config.show_holidays:
            from assistant.occasions.feed import shown_holidays as _shown
            for h in _shown(enumerate_holidays(self._week_start, week_end, israel=self._hebrew_config.israel_holidays)):
                d = h.gregorian_erev_start
                while d <= h.gregorian_end:
                    holidays_by_date.setdefault(d.isoformat(), []).append(h)
                    d += datetime.timedelta(days=1)

        # Deadline/holiday pills default larger than the old hardcoded 7pt —
        # and now scale with the user's configured Week font size like every
        # other element in this view already does, instead of ignoring it.
        pill_fs = 9 if not self._ui_config else max(8, self._ui_config.font_week - 2)
        pill_h = 20 if not self._ui_config else max(20, self._ui_config.font_week + 8)

        from assistant.calendar_ui.occasion_ui import OccasionBanner, banners_between
        occasions = banners_between(self._week_start, week_end)
        max_items = 0
        for i, col in enumerate(self._day_columns):
            date_str = col.date.isoformat()
            col.load_events(by_date.get(date_str, []))

            todos = todos_by_date.get(date_str, [])
            holidays = holidays_by_date.get(date_str, [])
            occ = occasions.get(date_str, [])
            day_chips = chips_by_date.get(date_str, [])
            shown_chips = min(len(day_chips), self.ALLDAY_CHIPS) + (1 if len(day_chips) > self.ALLDAY_CHIPS else 0)
            max_items = max(max_items, len(todos) + len(holidays) + len(occ) + shown_chips)
            cell = self._allday_cells[i]
            cell_layout = cell.layout()
            while cell_layout.count():
                w = cell_layout.takeAt(0).widget()
                if w:
                    w.deleteLater()
            for b in occ:
                ob = OccasionBanner(b, font_size=pill_fs)
                ob.setFixedHeight(pill_h)
                cell_layout.addWidget(ob)
            for h in holidays:
                is_erev = col.date == h.gregorian_erev_start
                banner = HolidayBanner(h.name_en, h.category, is_erev, font_size=pill_fs)
                banner.setFixedHeight(pill_h)
                cell_layout.addWidget(banner)
            add_pills(cell_layout, day_chips, self.ALLDAY_CHIPS, self.event_clicked.emit, pill_fs, pill_h)
            for todo in todos:
                pill = TodoPill(todo, font_size=pill_fs, pill_height=pill_h)
                pill.clicked.connect(self.todo_clicked)
                cell_layout.addWidget(pill)
            # pinned to the top: a day with one chip sat centred while its
            # neighbours' first chips were higher, so the row read ragged
            cell_layout.addStretch(1)

        if max_items > 0:
            self._allday_row.setFixedHeight(max_items * (pill_h + 1) + 6)
            self._allday_row.setVisible(True)
        else:
            self._allday_row.setVisible(False)

        self._refresh_holy()
        # An event outside the chosen hours widens the window, this week only.
        span = self._widened()
        if span != self._span:
            self._set_span(span)

    def _rebuild_columns(self) -> None:
        # Clear header
        while self._header_layout.count():
            item = self._header_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # Clear allday strip
        while self._allday_layout.count():
            item = self._allday_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._allday_cells.clear()

        # Clear columns
        while self._col_layout.count():
            item = self._col_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._day_columns.clear()

        # Settings ▸ Appearance ▸ Days in Week: a hidden day gets no column;
        # stretches from a wider week are cleared or they leave empty space.
        # Header col 0 is the row-label gutter; days sit in cols 1..7.
        for k in range(8):
            self._header_layout.setColumnStretch(k, 0)
        for lay in (self._col_layout, self._allday_layout):
            for k in range(7):
                lay.setColumnStretch(k, 0)
        self._header_layout.setColumnMinimumWidth(0, LABEL_WIDTH)
        today = datetime.date.today()
        shown = [self._week_start + datetime.timedelta(days=k) for k in range(7)]
        shown = [d for d in shown if _vp.shows(d)]

        dark = _styles._dark
        text2 = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
        text_main = _styles.D_GRAY_DARK if dark else GRAY_DARK
        show_hebrew = bool(self._hebrew_config and self._hebrew_config.display_mode != "english")

        # Left-gutter row labels so each header row states what it shows
        # (weekday / English month / Hebrew month), avoiding mistaking the
        # Hebrew day-of-month gematria (e.g. ג׳–ט׳) for weekday names.
        def _gutter_label(text: str, tooltip: str, font_px: int) -> QLabel:
            lbl = QLabel(text)
            lbl.setFixedWidth(LABEL_WIDTH)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setToolTip(tooltip)
            lbl.setStyleSheet(
                f"font-size: {font_px}px; color: {text2}; font-weight: 600;"
            )
            return lbl

        eng_months = list(dict.fromkeys(d.strftime("%b").upper() for d in shown))
        eng_full = " / ".join(dict.fromkeys(d.strftime("%B %Y") for d in shown))
        eng_text = "\n".join(eng_months)

        row_heights = [0, 0] + ([0] if show_hebrew else [])
        gutter_items: list[tuple[int, QLabel]] = [
            (0, _gutter_label("DAY", "Day of week", 9)),
            (1, _gutter_label(eng_text, eng_full, 9)),
        ]
        if show_hebrew:
            heb_months = [m for m in dict.fromkeys(hebrew_month_name(d) for d in shown) if m]
            heb_full = " / ".join(
                m for m in dict.fromkeys(hebrew_month_year_string(d) for d in shown) if m
            )
            heb_text = "\n".join(heb_months)
            gutter_items.append((2, _gutter_label(heb_text, heb_full, 9)))

        for r, glbl in gutter_items:
            self._header_layout.addWidget(glbl, r, 0)
            row_heights[r] = max(row_heights[r], glbl.sizeHint().height())

        for i, date in enumerate(shown):
            is_today = date == today

            day_name = QLabel(date.strftime("%a").upper())
            day_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            day_name.setStyleSheet(f"font-size: 11px; color: {text2}; font-weight: 600;")

            day_num = QLabel(str(date.day))
            day_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if is_today:
                day_num.setStyleSheet(
                    f"font-size: 22px; font-weight: 700; color: {_styles.TODAY_BG};"
                )
            else:
                day_num.setStyleSheet(f"font-size: 22px; font-weight: 300; color: {text_main};")

            self._header_layout.addWidget(day_name, 0, i + 1)
            self._header_layout.addWidget(day_num, 1, i + 1)
            row_heights[0] = max(row_heights[0], day_name.sizeHint().height())
            row_heights[1] = max(row_heights[1], day_num.sizeHint().height())

            if show_hebrew:
                hebrew_lbl = QLabel(hebrew_day_label(date))
                hebrew_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                hebrew_lbl.setStyleSheet(f"font-size: 10px; color: {text2};")
                self._header_layout.addWidget(hebrew_lbl, 2, i + 1)
                row_heights[2] = max(row_heights[2], hebrew_lbl.sizeHint().height())

            self._header_layout.setColumnStretch(i + 1, 1)

            # Day column
            col = DayColumn(date)
            col._ui_config = self._ui_config
            if self._hour_height != col.hour_height:
                col.set_hour_height(self._hour_height)
            col.slot_double_clicked.connect(self.datetime_double_clicked)
            col.event_clicked.connect(self.event_clicked)
            col.event_rescheduled.connect(self.event_rescheduled)
            self._col_layout.addWidget(col, 0, i)
            self._col_layout.setColumnStretch(i, 1)
            self._day_columns.append(col)

            # Allday cell for this column
            allday_cell = QWidget()
            allday_cell_layout = QVBoxLayout(allday_cell)
            allday_cell_layout.setContentsMargins(2, 0, 2, 0)
            allday_cell_layout.setSpacing(1)
            self._allday_layout.addWidget(allday_cell, 0, i)
            self._allday_layout.setColumnStretch(i, 1)
            self._allday_cells.append(allday_cell)

        # The row is as tall as its tallest cell per row (+ top/bottom margin):
        # a fixed 48px squeezed the date when the Hebrew line showed or the
        # fonts ran larger (Linux).
        self._header.setFixedHeight(max(48, sum(row_heights) + 8))

        self.refresh()
        self._apply_theme_styles()
