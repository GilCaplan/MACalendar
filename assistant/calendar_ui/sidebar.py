"""Left sidebar — mini-calendar navigation + New Event button."""

from __future__ import annotations

import datetime

from PyQt6.QtCore import (
    QDate,
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    QSize,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QCalendarWidget,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import assistant.calendar_ui.styles as _styles
from assistant.calendar_ui.styles import GRAY_BG, GRAY_BORDER


class MiniCalendar(QWidget):
    """Compact month-navigation calendar.

    Wraps a QCalendarWidget with its native navigation bar hidden — that
    bar's month/year dropdown is a plain QMenu that macOS renders mostly
    outside our stylesheet's reach (it stays light even in dark mode).
    A custom header replaces it, styled to match the rest of the app, and
    adds mouse-wheel month navigation plus a short fade transition so
    switching months feels responsive instead of an instant jump-cut.
    """

    selectionChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumHeight(214)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 4)
        header.setSpacing(0)

        self._prev_btn = QPushButton("‹")
        self._prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prev_btn.setFixedSize(24, 24)
        self._prev_btn.clicked.connect(lambda: self._shift_month(-1))

        self._next_btn = QPushButton("›")
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.setFixedSize(24, 24)
        self._next_btn.clicked.connect(lambda: self._shift_month(1))

        self._month_label = QLabel()
        self._month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        header.addWidget(self._prev_btn)
        header.addWidget(self._month_label, 1)
        header.addWidget(self._next_btn)
        outer.addLayout(header)

        self._cal = QCalendarWidget()
        self._cal.setGridVisible(False)
        self._cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self._cal.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.ShortDayNames)
        self._cal.setNavigationBarVisible(False)
        self._cal.setMaximumHeight(184)
        self.apply_first_day()
        self._cal.currentPageChanged.connect(self._on_page_changed)
        self._cal.selectionChanged.connect(self.selectionChanged)
        outer.addWidget(self._cal)

        # Force the internal table's header columns to stretch so day names fit
        self._table = self._cal.findChild(QTableView)
        if self._table:
            self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            # ...down to the sidebar's width: Qt's own 36 px floor per column made
            # seven columns 251 px in a 216 px view, so Saturday was cut off
            # (found rendering the window, 2026-12-06)
            self._table.horizontalHeader().setMinimumSectionSize(20)
            self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._table.viewport().installEventFilter(self)

        # Fade the grid on month change instead of an instant swap
        self._opacity = QGraphicsOpacityEffect(self._cal)
        self._opacity.setOpacity(1.0)
        self._cal.setGraphicsEffect(self._opacity)
        self._fade_anim = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade_anim.setDuration(180)
        self._fade_anim.setStartValue(0.35)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._update_label()
        self.apply_theme(False)

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------


    def apply_first_day(self) -> None:
        """The mini-calendar starts its week where the views do (Settings)."""
        from assistant.calendar_ui import view_prefs as _vp
        self._cal.setFirstDayOfWeek(Qt.DayOfWeek.Monday if _vp.first_weekday() == 0
                                    else Qt.DayOfWeek.Sunday)

    def _shift_month(self, delta: int) -> None:
        year, month = self._cal.yearShown(), self._cal.monthShown()
        month += delta
        while month < 1:
            month += 12
            year -= 1
        while month > 12:
            month -= 12
            year += 1
        self._cal.setCurrentPage(year, month)

    def _on_page_changed(self, _year: int, _month: int) -> None:
        self._update_label()
        self._fade_anim.stop()
        self._fade_anim.start()

    def _update_label(self) -> None:
        qd = QDate(self._cal.yearShown(), self._cal.monthShown(), 1)
        self._month_label.setText(qd.toString("MMMM yyyy"))

    def eventFilter(self, obj, event) -> bool:
        if self._table and obj is self._table.viewport() and event.type() == QEvent.Type.Wheel:
            self._handle_wheel(event)
            return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event) -> None:
        self._handle_wheel(event)

    def _handle_wheel(self, event) -> None:
        delta = event.angleDelta().y()
        if delta > 0:
            self._shift_month(-1)
        elif delta < 0:
            self._shift_month(1)
        event.accept()

    # ------------------------------------------------------------------
    # Public API (mirrors the QCalendarWidget surface Sidebar relies on)
    # ------------------------------------------------------------------

    def selectedDate(self) -> QDate:
        return self._cal.selectedDate()

    def setSelectedDate(self, qdate: QDate) -> None:
        self._cal.setSelectedDate(qdate)
        self._update_label()

    def apply_theme(self, dark: bool) -> None:
        bg     = _styles.D_GRAY_BG     if dark else GRAY_BG
        text   = _styles.D_GRAY_DARK   if dark else _styles.GRAY_DARK
        text2  = _styles.D_GRAY_TEXT   if dark else _styles.GRAY_TEXT
        border = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        hover  = _styles.D_GRAY_LIGHT  if dark else _styles.GRAY_LIGHT

        self._month_label.setStyleSheet(
            f"font-size: 12.5px; font-weight: 700; color: {text}; letter-spacing: -0.01em;"
        )
        nav_style = f"""
            QPushButton {{
                background: transparent;
                border: none;
                border-radius: 6px;
                color: {text2};
                font-size: 15px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: {hover};
                color: {text};
            }}
            QPushButton:pressed {{
                background-color: {border};
            }}
        """
        self._prev_btn.setStyleSheet(nav_style)
        self._next_btn.setStyleSheet(nav_style)

        # The weekday row is the calendar's own header view, which the item
        # stylesheet never reached: it drew Qt's default WHITE bar with grey
        # letters in the dark theme. Its text format sets the colours; the
        # weekend days get the same muted tone, not Qt's default red.
        from PyQt6.QtGui import QColor as _QColor
        from PyQt6.QtGui import QTextCharFormat
        head = QTextCharFormat()
        head.setBackground(_QColor(bg))
        head.setForeground(_QColor(text2))
        self._cal.setHeaderTextFormat(head)
        for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            wk = QTextCharFormat()
            wk.setForeground(_QColor(text2 if day == Qt.DayOfWeek.Sunday else _styles.BLUE))
            self._cal.setWeekdayTextFormat(day, wk)
        self._cal.setStyleSheet(f"""
            QCalendarWidget {{
                background-color: {bg};
            }}
            QCalendarWidget QHeaderView::section {{
                background-color: {bg};
                color: {text2};
                border: none;
                font-size: 10px;
                font-weight: 600;
            }}
            QCalendarWidget QAbstractItemView {{
                font-size: 11px;
                background-color: {bg};
                color: {text};
                selection-background-color: {_styles.BLUE};
                selection-color: {_styles.ON_ACCENT};
            }}
        """)


class Sidebar(QWidget):
    """
    Left panel: New Event button + mini-calendar.

    Signals:
        new_event_clicked()
        date_selected(date)
    """

    new_event_clicked = pyqtSignal()
    date_selected     = pyqtSignal(datetime.date)
    more_toggled      = pyqtSignal()               # the window restyles the rows

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(240)
        self._apply_bg(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 16)
        layout.setSpacing(14)

        self._layout = layout
        self.rail = False                           # folded to a strip of icons (`set_rail`)

        # New Event button
        new_btn = QPushButton("+ New Event")
        self._new_btn = new_btn
        new_btn.setObjectName("primary")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(self.new_event_clicked)
        layout.addWidget(new_btn)

        # The app's sections (Calendar, Tasks, Timer, Account…), added by the
        # window from the feature registry — see `CalendarWindow._build_sidebar_nav`.
        self._nav = QVBoxLayout()
        self._nav.setContentsMargins(0, 0, 0, 0)
        self._nav.setSpacing(2)
        sections = QVBoxLayout()                    # one list: the rows, then More tabs
        sections.setSpacing(2)
        sections.addLayout(self._nav)
        layout.addLayout(sections)
        # The tabs not pinned, folded under one row (T26): `arrange` fills it.
        self.more_btn = self.add_nav("More tabs", "▸")
        self.more_btn.setObjectName("nav_item")
        self._nav.removeWidget(self.more_btn)
        sections.addWidget(self.more_btn)
        self._more_box = QWidget()
        self._more_box.setObjectName("more_box")
        self._more_box.setStyleSheet("QWidget#more_box { background: transparent; }")
        self._more = QVBoxLayout(self._more_box)
        self._more.setContentsMargins(12, 0, 0, 0)
        self._more.setSpacing(2)
        sections.addWidget(self._more_box)
        self.more_open = self._opened_for_tab = False
        self.more_btn.clicked.connect(lambda: self.open_more(not self.more_open))
        self.open_more(False)

        # Mini calendar
        self._mini_cal = MiniCalendar()
        self._mini_cal.selectionChanged.connect(self._on_date_selected)
        layout.addWidget(self._mini_cal)

        # Countdowns (Settings ▸ Occasions, Q73): "12 days · Wedding".
        from assistant.calendar_ui.occasion_ui import CountdownList
        self._countdowns = CountdownList()
        layout.addWidget(self._countdowns)

        layout.addStretch()


    #: the strip's width, folded (T35: a tab with its own side panel, Ask's chats)
    RAIL_W = 56
    WIDE_W = 240

    def set_rail(self, on: bool) -> None:
        """Fold to a strip of the tabs' icons, or open out again. A tab with
        a side panel of its own asks for it (`FeaturePanel.wants_rail`), so the
        two panels are one column's width, not two (Gil, 2026-12-22)."""
        if on == self.rail:
            return
        self.rail = on
        self.setFixedWidth(self.RAIL_W if on else self.WIDE_W)
        self._layout.setContentsMargins(*((8, 16, 8, 16) if on else (12, 16, 12, 16)))
        self._new_btn.setText("+" if on else "+ New Event")
        self._new_btn.setToolTip("New event" if on else "")
        self._mini_cal.setVisible(not on)
        self._countdowns.setVisible(not on)
        self._more.setContentsMargins(0 if on else 12, 0, 0, 0)
        for btn in self.findChildren(NavButton):
            btn.rail = on
            btn.setToolTip(btn.text().strip() if on else "")
            btn.update()

    def refresh_countdowns(self) -> None:
        self._countdowns.reload()

    def apply_first_day(self) -> None:
        """Settings ▸ Appearance ▸ Week starts on — the mini-calendar too."""
        self._mini_cal.apply_first_day()
    def add_nav(self, label: str, glyph: str = "•", feature: str = "") -> QPushButton:
        """One section row; the window styles it and wires what it opens.
        The glyph becomes a fixed-size ICON (`nav_icon`), not text: as text,
        symbols of different widths ("▦", "✓", "◷", "◉") started every label
        at a different place (Gil, 2026-09-29: "these icons are not aligned")."""
        btn = NavButton("  " + label)
        btn.setProperty("feature", feature)
        btn.setObjectName("nav_item")
        btn.setProperty("glyph", glyph)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(32)
        btn.setIconSize(QSize(18, 18))
        last = getattr(self, "_last_row", None)
        if last is not None and self._nav.indexOf(last) >= 0:
            self._nav.insertWidget(self._nav.indexOf(last), btn)    # a new row goes above it
        else:
            self._nav.addWidget(btn)
        return btn

    def keep_last(self, btn: QPushButton) -> None:
        """This row stays the last one, rows added later (a tab of your own)
        going above it: Account always ends the list (Gil, 2026-12-02)."""
        self._last_row = btn
        self._nav.removeWidget(btn)
        self._nav.addWidget(btn)

    def arrange(self, front: list[QPushButton], more: list[QPushButton]) -> None:
        """The rows in order: `front` always in sight, `more` under More tabs.
        A row switched off stays hidden wherever it goes."""
        for box, rows in ((self._nav, front), (self._more, more)):
            for btn in rows:
                off = self._switched_off(btn)
                for old in (self._nav, self._more):
                    old.removeWidget(btn)
                box.addWidget(btn)
                btn.setVisible(not off)
        self.open_more(self.more_open)

    def open_more(self, on: bool) -> None:
        """Unfold or fold More tabs; the row itself goes when nothing is under it."""
        rows = [self._more.itemAt(i).widget() for i in range(self._more.count())]
        any_row = any(not self._switched_off(b) for b in rows)
        self.more_open = on
        self._opened_for_tab = False
        self.more_btn.setProperty("glyph", "▾" if on else "▸")
        self.more_btn.setVisible(any_row)
        self._more_box.setVisible(any_row and on)
        self.more_toggled.emit()

    def show_current(self, btn: QPushButton | None) -> None:
        """The tab on screen is always in sight: More tabs unfolds for one kept
        under it, and folds again on leaving if that is why it was open."""
        if self.under_more(btn):
            if not self.more_open:
                self.open_more(True)
                self._opened_for_tab = True
        elif self._opened_for_tab:
            self.open_more(False)

    def set_calendar(self, on: bool) -> None:
        """"+ New Event" is the main action on the calendar and a plain button
        on any other tab, which has a main action of its own."""
        name = "primary" if on else "secondary"
        if self._new_btn.objectName() != name:
            self._new_btn.setObjectName(name)
            self._new_btn.style().unpolish(self._new_btn)
            self._new_btn.style().polish(self._new_btn)

    def under_more(self, btn: QPushButton | None) -> bool:
        return btn is not None and self._more.indexOf(btn) >= 0

    @staticmethod
    def _switched_off(btn: QPushButton) -> bool:
        # isHidden() alone is also true of a row never shown yet
        return btn.isHidden() and btn.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)

    @staticmethod
    def nav_icon(glyph: str, color: str) -> QIcon:
        """`glyph` as an 18 px icon in `color`: a GraphicsLibrary icon when it
        names one (`calendar_ui/icons`), else the character drawn to size
        (toolbar_icons.glyph_icon)."""
        from assistant.calendar_ui import icons
        if icons.exists(glyph):
            return icons.icon(glyph, color, 18)
        from assistant.calendar_ui.toolbar_icons import glyph_icon
        return glyph_icon(glyph, color)

    def _apply_bg(self, dark: bool) -> None:
        bg     = _styles.D_GRAY_BG     if dark else GRAY_BG
        border = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        self.setStyleSheet(
            f"QWidget#sidebar {{ background-color: {bg}; border-right: 1px solid {border}; }}"
        )

    def apply_theme(self, dark: bool) -> None:
        self._apply_bg(dark)
        self._mini_cal.apply_theme(dark)

    def _on_date_selected(self) -> None:
        qd = self._mini_cal.selectedDate()
        self.date_selected.emit(datetime.date(qd.year(), qd.month(), qd.day()))


class NavButton(QPushButton):
    """A sidebar row whose name begins with MAC, drawn with MAC in colour —
    one colour for every tab, changed in Settings ▸ Tabs (`features.settings.
    mac_colour`; Gil, 2026-12-22).
    Its text is the plain name, for tests and screen readers; a row with no
    colour is a plain button."""

    colour = ""
    dark = False
    #: the rest of the name's colour, as the window styles the row: a style
    #: sheet's colour does not reach the palette, and light mode drew it white
    ink = ""

    #: folded to a strip: the icon alone, in the middle; the name is its tooltip
    rail = False

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        name = self.text().strip()
        if not self.rail and not (self.colour and name.startswith("MAC")):
            return super().paintEvent(event)
        from PyQt6.QtGui import QColor, QPainter
        from PyQt6.QtWidgets import QStyle, QStyleOptionButton
        p = QPainter(self)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        opt.text, opt.icon = "", QIcon()
        self.style().drawControl(QStyle.ControlElement.CE_PushButtonBevel, opt, p, self)
        x, mid = 10, self.height() // 2
        size = self.iconSize()
        if self.rail:
            if not self.icon().isNull():
                self.icon().paint(p, (self.width() - size.width()) // 2, mid - size.height() // 2,
                                  size.width(), size.height())
            else:                                   # More tabs: its arrow
                p.setFont(self.font())
                p.setPen(QColor(self.ink) if self.ink else self.palette().buttonText().color())
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self.property("glyph") or "⋯"))
            p.end()
            return
        if not self.icon().isNull():
            self.icon().paint(p, x, mid - size.height() // 2, size.width(), size.height())
            x += size.width() + 8
        p.setFont(self.font())
        metrics = p.fontMetrics()
        base = mid + (metrics.ascent() - metrics.descent()) // 2
        mac = QColor(self.colour)
        # a shade lighter on a dark ground and darker on a light one, so it reads on both
        p.setPen(mac.lighter(125) if self.dark else mac.darker(118))
        p.drawText(x, base, "MAC")
        wide = metrics.horizontalAdvance("MAC")
        p.setPen(QColor(self.ink) if self.ink else self.palette().buttonText().color())
        p.drawText(x + wide, base, metrics.elidedText(name[3:], Qt.TextElideMode.ElideRight, self.width() - x - wide - 6))
        p.end()
