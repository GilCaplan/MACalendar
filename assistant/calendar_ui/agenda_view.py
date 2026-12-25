"""Agenda view — chronological list of the next 30 days' events, grouped by day."""

from __future__ import annotations

import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import assistant.calendar_ui.styles as _styles
from assistant.calendar_ui.day_things import DayThings
from assistant.calendar_ui.plain import plain, rtl
from assistant.calendar_ui.styles import GRAY_BORDER, GRAY_DARK, GRAY_TEXT, MONO_FONT, WHITE
from assistant.hebrew_calendar import hebrew_day_label

DAYS_AHEAD = 30  # the window of upcoming days the agenda lists


def _row_css(fs: int) -> str:
    """How every event row looks. On the list, once: 150 rows each reading a
    sheet of their own was most of a 0.4 s freeze when Agenda opened."""
    dark = _styles._dark
    text_main = _styles.D_GRAY_DARK if dark else GRAY_DARK
    text2 = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
    hover = _styles.D_GRAY_LIGHT if dark else _styles.GRAY_LIGHT
    return (
        f"QFrame#agenda_row {{ background: transparent; border-radius: {_styles.RADIUS_SM}px; }}"
        f"QFrame#agenda_row:hover {{ background-color: {hover}; }}"
        f"QLabel#agenda_row_time {{ color: {text2}; font-size: {fs - 1}px;"
        f" font-family: {MONO_FONT}; background: transparent; }}"
        "QLabel#agenda_row_icon { background: transparent; }"
        f"QLabel#agenda_row_title {{ color: {text_main}; font-size: {fs}px;"
        f" font-weight: 600; background: transparent; }}"
        f"QLabel#agenda_row_location {{ color: {text2}; font-size: {fs - 1}px; background: transparent; }}")


class _EventRow(QFrame):
    """One compact clickable row: category color bar, times, title, location."""

    clicked = pyqtSignal(dict)

    def __init__(self, event: dict, font_size: int = 13, compact: bool = False, parent=None):
        super().__init__(parent)
        self.event = event
        self._font_size = font_size
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("agenda_row")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, *((2, 10, 2) if compact else (5, 10, 5)))
        lay.setSpacing(10)

        self._bar = QFrame()
        self._bar.setObjectName("agenda_row_bar")
        self._bar.setFixedWidth(4)
        lay.addWidget(self._bar)

        start = event.get("start_time", "") or ""
        end = event.get("end_time", "") or ""
        from assistant.calendar_ui import view_prefs as _vp
        self._time_label = QLabel(f"{_vp.fmt_hhmm(start, compact=True)}–{_vp.fmt_hhmm(end, compact=True)}"
                                  if (start or end) else "")
        self._time_label.setObjectName("agenda_row_time")
        self._time_label.setFixedWidth(96)
        self._time_label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        lay.addWidget(self._time_label)
        if rtl(event.get("title")):         # the whole row reads from the right, not its title alone
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            self._time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        from assistant.calendar_ui import icons as _icons
        for name in _vp.title_icons(event.get("title", "")):     # label/title_icons
            art = QLabel()
            art.setObjectName("agenda_row_icon")
            art.setPixmap(_icons.pixmap(name, None, 14))
            lay.addWidget(art)

        from assistant.calendar_ui.merged_db import done_prefix, owner_prefix
        self._title_label = plain(QLabel(owner_prefix(event) + done_prefix(event) + event.get("title", "")))
        self._title_label.setObjectName("agenda_row_title")
        lay.addWidget(self._title_label)

        if event.get("series_id"):
            self._repeat = QLabel()
            self._repeat.setObjectName("agenda_row_icon")
            self._repeat.setToolTip("Repeats " + (event.get("recurrence") or ""))
            lay.addWidget(self._repeat)

        location = event.get("location") or ""
        self._location_label: QLabel | None = None
        if location:
            import html as _html
            self._location_label = QLabel(f"{_icons.html('pin', None, 12)}&nbsp;{_html.escape(location)}")
            self._location_label.setObjectName("agenda_row_location")
            lay.addWidget(self._location_label)

        lay.addStretch()
        self.apply_style()

    def apply_style(self) -> None:
        if self.event.get("series_id"):
            from assistant.calendar_ui import icons as _icons
            self._repeat.setPixmap(_icons.pixmap("repeat", _styles.D_GRAY_TEXT if _styles._dark else GRAY_TEXT,
                                                 self._font_size))
        self._bar.setStyleSheet(f"background-color: {self.event.get('color') or _styles.BLUE}; border-radius: 2px;")

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and \
                self.rect().contains(event.pos()):
            self.clicked.emit(self.event)
        super().mouseReleaseEvent(event)


class _NoteRow(QFrame):
    """A smaller, quieter line under a day: its holiday, or a to-do due then."""

    def __init__(self, text: str, color: str, font_size: int, on_click=None, tip_text: str = "", parent=None):
        super().__init__(parent)
        self.text = text
        self._on_click = on_click
        self.opens = on_click is not None
        self.setObjectName("agenda_note")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 2, 10, 2)
        lay.setSpacing(10)
        mark = QLabel("⊙" if on_click else "")
        mark.setObjectName("agenda_note_mark")
        mark.setFixedWidth(110)                 # under the times, so the words line up with the titles
        mark.setAlignment(Qt.AlignmentFlag.AlignTrailing | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(mark)
        self._label = plain(QLabel(text))
        self._label.setObjectName("agenda_note_text")
        lay.addWidget(self._label)
        lay.addStretch()
        if rtl(text):
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        if on_click:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tip_text:
            self.setToolTip(tip_text)
        text2 = _styles.D_GRAY_TEXT if _styles._dark else GRAY_TEXT
        hover = _styles.D_GRAY_LIGHT if _styles._dark else _styles.GRAY_LIGHT
        back = _styles.D_WHITE if _styles._dark else WHITE
        self.setStyleSheet(
            f"QFrame#agenda_note {{ background: transparent; border-radius: {_styles.RADIUS_SM}px; }}"
            + (f"QFrame#agenda_note:hover {{ background-color: {hover}; }}" if on_click else "")
            + f"QLabel#agenda_note_mark {{ color: {color}; font-size: {font_size}px; background: transparent; }}"
            f"QLabel#agenda_note_text {{ color: {text2 if on_click else _styles.legible(color, back)};"
            f" font-size: {font_size - 1}px; background: transparent; }}")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt's name
        if self._on_click and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self._on_click()
        super().mouseReleaseEvent(event)


class _DayHeader(QLabel):
    """Header row for one day's group, e.g. "Sun 14 Oct" (+ Hebrew date)."""

    def __init__(self, date: datetime.date, text: str, font_size: int = 12,
                 parent=None):
        super().__init__(text, parent)
        self.date = date
        self._font_size = font_size
        self.setObjectName("agenda_day_header")
        self.apply_style()

    def apply_style(self) -> None:
        dark = _styles._dark
        text2 = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
        border = _styles.D_GRAY_BORDER if dark else GRAY_BORDER
        is_today = self.date == datetime.date.today()
        color = _styles.BLUE if is_today else text2
        self.setStyleSheet(
            f"QLabel#agenda_day_header {{ color: {color};"
            f" font-size: {self._font_size}px; font-weight: 700;"
            f" padding: 10px 6px 3px 6px; background: transparent;"
            f" border-bottom: 1px solid {border}; }}"
        )


class AgendaView(QWidget):
    """
    Chronological list of the next 30 days' events, grouped by day.

    Signals:
        event_clicked(event_dict) — click on an event row opens the edit dialog
                                    (wired in CalendarWindow like the other views)
    """

    event_clicked = pyqtSignal(dict)
    todo_clicked = pyqtSignal(dict)

    def __init__(self, db, ui_config=None, parent=None):
        super().__init__(parent)
        self._db = db
        self._ui_config = ui_config
        self._hebrew_config = None
        self._start_date = datetime.date.today()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border: none;")
        self._scroll = scroll

        body = QWidget()
        # a list is read along its lines: past this they only drift apart, a
        # Hebrew row at one end of a wide screen and an English one at the other
        body.setMaximumWidth(900)
        self._body = body
        self._list_layout = QVBoxLayout(body)
        self._list_layout.setContentsMargins(8, 0, 8, 12)
        self._list_layout.setSpacing(2)
        self._list_layout.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, stretch=1)

        # Empty state — shown instead of the (empty) list when the whole
        # window of days has nothing in it.
        self._empty_label = QLabel(f"Nothing in the next {DAYS_AHEAD} days")
        self._empty_label.setObjectName("agenda_empty")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setSizePolicy(QSizePolicy.Policy.Expanding,
                                        QSizePolicy.Policy.Expanding)
        layout.addWidget(self._empty_label, stretch=1)

        self._rows: list[_EventRow] = []
        self._headers: list[_DayHeader] = []
        self._apply_theme_styles()
        self.refresh()

    # ------------------------------------------------------------------
    # Public API (mirrors the other calendar views)
    # ------------------------------------------------------------------

    def set_start_date(self, date: datetime.date) -> None:
        """Move the 30-day window's anchor and re-query."""
        self._start_date = date
        self.refresh()

    # CalendarWindow._navigate calls navigate() on every calendar view.
    navigate = set_start_date

    def refresh(self) -> None:
        """Re-query the DB and rebuild the day-grouped list."""
        # Clear everything but the trailing stretch item.
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._rows = []
        self._headers = []

        fs = 13 if not self._ui_config else self._ui_config.font_day
        from assistant.calendar_ui import view_prefs as _vp
        dense = _vp.dense(self._ui_config)
        self._list_layout.setSpacing(1 if dense else 2)
        show_hebrew = bool(self._hebrew_config
                           and self._hebrew_config.display_mode != "english")

        self._notes: list[_NoteRow] = []
        things = DayThings(self._db, self._start_date,
                           self._start_date + datetime.timedelta(days=DAYS_AHEAD - 1), self._hebrew_config)
        by_day: dict[str, list] = {}
        for ev in self._db.get_events_between(self._start_date, self._start_date + datetime.timedelta(days=DAYS_AHEAD - 1)):
            by_day.setdefault(ev["date"], []).append(ev)
        insert_at = 0
        for offset in range(DAYS_AHEAD):
            day = self._start_date + datetime.timedelta(days=offset)
            events = by_day.get(day.isoformat(), [])
            named, todos = things.named(day), things.todos(day)
            if not (events or named or todos):
                continue

            base = day.strftime("%a %-d %b")
            if day == datetime.date.today():
                base = f"Today — {base}"
            if show_hebrew:
                heb = hebrew_day_label(day)
                if heb:
                    base = f"{base}   ·   {heb}"
            header = _DayHeader(day, base, font_size=max(10, fs - 1))
            self._list_layout.insertWidget(insert_at, header)
            insert_at += 1
            self._headers.append(header)

            notes = [_NoteRow(n.text, n.color, fs) for n in named]
            notes += [_NoteRow(t.get("title") or "", things.TODO_COLOR, fs, tip_text="Due this day: open it in Tasks",
                               on_click=lambda t=t: self.todo_clicked.emit(t)) for t in todos]
            for note in notes[:len(named)]:
                self._list_layout.insertWidget(insert_at, note)
                insert_at += 1
            for ev in sorted(events, key=lambda e: e.get("start_time", "")):
                row = _EventRow(ev, font_size=fs, compact=dense)
                row.clicked.connect(self.event_clicked)
                self._list_layout.insertWidget(insert_at, row)
                insert_at += 1
                self._rows.append(row)
            for note in notes[len(named):]:
                self._list_layout.insertWidget(insert_at, note)
                insert_at += 1
            self._notes += notes

        # holidays alone are still "nothing": they are there every month
        has_events = bool(self._rows or any(n.opens for n in self._notes))
        self._scroll.setVisible(has_events)
        self._empty_label.setVisible(not has_events)

    def apply_theme(self, dark: bool) -> None:
        _styles._dark = dark
        self._apply_theme_styles()
        self.refresh()

    def apply_ui_config(self, ui_config) -> None:
        self._ui_config = ui_config
        self._apply_theme_styles()
        self.refresh()

    def apply_hebrew_config(self, hebrew_config) -> None:
        self._hebrew_config = hebrew_config
        self.refresh()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _apply_theme_styles(self) -> None:
        dark = _styles._dark
        bg = _styles.D_WHITE if dark else WHITE
        text2 = _styles.D_GRAY_TEXT if dark else GRAY_TEXT
        fs = 13 if not self._ui_config else self._ui_config.font_day
        self._body.setStyleSheet(f"QWidget {{ background-color: {bg}; }}" + _row_css(fs))
        self._empty_label.setStyleSheet(
            f"QLabel#agenda_empty {{ color: {text2}; font-size: 14px;"
            f" background-color: {bg}; }}"
        )
