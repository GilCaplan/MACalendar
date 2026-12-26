"""The Assistant Settings dialog — extracted verbatim from window.py.

Convolution fix #3 (Gil-approved, 2026-09-06): window.py was a ~2,300-line
god-file and this dialog was ~450 of them. Moved whole, unchanged — the
function still takes the window as `self` so every `self._config` /
`self.show_toast` reference works exactly as before; window.py keeps a
3-line delegate. Persistence goes through assistant/config_store.

No longer verbatim: the move carried over a read of `self._pipeline._confirmer`,
an attribute the real Pipeline lost in e3ea4f6, which aborted the whole app on
open (PyQt6 → qFatal on an exception in a slot). Fixed here, and the rows built
from config.yaml / categories.json are now tolerant of what those hand-editable
files actually contain — see tests/unit/test_settings_real_shapes.py.
"""
from __future__ import annotations

import logging
import os
import sys
import zoneinfo

from PyQt6.QtCore import QDate, QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDateEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import icons
from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.styles import GRAY_TEXT

logger = logging.getLogger(__name__)

# The "Personal" grey, used when a category's own colour is missing or unparseable.
_CAT_DOT_FALLBACK = "#64748b"


def _ui_state() -> QSettings:
    """Which settings sections are folded shut — per machine, not per calendar.

    `QSettings` and not `config.yaml` on purpose: the phone reads that file, and
    it would be odd for folding a box on the Mac to travel. Not
    `~/.assistant_tools` either, which holds the DB, the vocabulary and the
    command memory — window chrome does not belong beside personal data.

    **Built per call, never cached in a module global.** A `QSettings` held at
    module scope is destroyed with the `QApplication` that outlived it, and every
    later use then raises `RuntimeError: wrapped C/C++ object ... has been
    deleted`. That is invisible in a single test and breaks the three that build
    a real dialog after another test has torn an app down — which is exactly how
    it showed up.

    **`MACALENDAR_UI_STATE` redirects it**, like every other store this project
    owns, because the default writes to the user's real macOS preferences and a
    test run has no business folding boxes in the app Gil is using.
    """
    path = os.environ.get("MACALENDAR_UI_STATE")
    if path:
        return QSettings(path, QSettings.Format.IniFormat)
    return QSettings("MACalendar", "CalendarUI")


#: The phone's grouping (MACalendar-iOS Views/SettingsView.swift), so the two
#: Settings screens read alike. A section missing here lands under "More".
_SECTION_GROUPS = (
    ("Calendar", ("Appearance", "Events", "Tasks", "Hebrew Calendar", "Occasions",
                  "Connected Calendars")),
    ("Notifications & tabs", ("Notifications", "Tabs")),
    ("Assistant", ("Assistant", "Voice")),
    ("Connection", ("Server", "GPU")),
    ("Just for fun", ("Easter egg",)),
)
_SECTION_LABELS = {"Hebrew Calendar": "Hebrew & Shabbat",
                   "Connected Calendars": "Connected calendars"}
#: The coloured tile before each row, as the phone's SettingsIcon draws them.
_SECTION_TILES = {
    "Appearance": ("#0a84ff", "palette"), "Events": ("#ff453a", "calendar"),
    "Hebrew Calendar": ("#5e5ce6", "moon"), "Connected Calendars": ("#0a84ff", "refresh"),
    "Notifications": ("#ff453a", "bell"), "Tabs": ("#8e8e93", "list"),
    "Assistant": ("#bf5af2", "sparkle"), "Voice": ("#bf5af2", "soundwave"),
    "Server": ("#8e8e93", "monitor"), "GPU": ("#30d158", "memory"),
    "Occasions": ("#ec4899", "cake"),
    "Easter egg": ("#ff2d55", "wizard_hat"),
}


#: National holidays offered in Settings ▸ Occasions (any code the `holidays`
#: package knows works in config.yaml; these are the common ones).
_COUNTRIES = [("IL", "Israel"), ("US", "United States"), ("GB", "United Kingdom"),
              ("CA", "Canada"), ("AU", "Australia"), ("NZ", "New Zealand"), ("IE", "Ireland"),
              ("ZA", "South Africa"), ("FR", "France"), ("DE", "Germany"), ("NL", "Netherlands"),
              ("BE", "Belgium"), ("CH", "Switzerland"), ("AT", "Austria"), ("IT", "Italy"),
              ("ES", "Spain"), ("PT", "Portugal"), ("SE", "Sweden"), ("NO", "Norway"),
              ("DK", "Denmark"), ("PL", "Poland"), ("RU", "Russia"), ("UA", "Ukraine"),
              ("AR", "Argentina"), ("BR", "Brazil"), ("MX", "Mexico"), ("IN", "India"),
              ("JP", "Japan")]


def _tile_icon(color: str, glyph: str):
    """A rounded square in `color` with `glyph` in white — the phone's tile."""
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
    pm = QPixmap(44, 44)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(0, 0, 22, 22), 5.5, 5.5)
    from assistant.calendar_ui import icons as _icons
    if _icons.exists(glyph):                    # a GraphicsLibrary icon, in white
        p.drawPixmap(4, 4, _icons.pixmap(glyph, "#ffffff", 14))
        p.end()
        return QIcon(pm)
    f = QFont()
    f.setPixelSize(14)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(0, 0, 22, 22), int(Qt.AlignmentFlag.AlignCenter), glyph)
    p.end()
    return QIcon(pm)


#: How the sidebar's groups start: Appearance ▸ "Settings groups start".
_FOLD_STARTS = (("open", "All open"), ("closed", "All closed"), ("last", "As I left them"))


def _folded_at_start() -> set[str]:
    """The groups shut when Settings opens: none, all, or as last left.
    All, unless changed — Gil's standing call (2026-09-18, "Default is
    minimized please"); the headings are then the sidebar's contents."""
    state = _ui_state()
    start = state.value("settings/fold_start", "closed", type=str)
    if start == "closed":
        return {g for g, _ in _SECTION_GROUPS}
    if start == "last":
        return set(filter(None, state.value("settings/folded", "", type=str).split("|")))
    return set()


#: A test's way in: called with the dialog the moment it is up, before the
#: modal loop waits for a person. Tests used to find the dialog by asking Qt
#: for the active modal widget and walking it, and that segfaulted Linux CI
#: inside the walk again and again (2026-09-30, PR #20, PR #36): a reference
#: handed over cannot be stale. Always None in the running app.
ON_OPEN = None


def open_settings(self) -> None:
    if not self._pipeline:
        return

    from PyQt6.QtWidgets import QFormLayout, QFrame, QScrollArea

    dialog = QDialog(self)
    dialog.setObjectName("settings_dialog")
    dialog.setWindowTitle("Settings")
    dialog.setMinimumSize(780, 540)
    dialog.resize(900, 680)

    # LIKE THE PHONE'S SETTINGS (Gil, 2026-09-29: "fix UI of settings on macos
    # app to be like ios app UI of settings"): a sidebar of rows with coloured
    # icon tiles, grouped as the phone groups them, and one page per row. It
    # replaced a single scrolling column of folding sections (2026-09-17/18),
    # whose list of names was the whole screen once everything was folded —
    # the sidebar keeps that list on screen AND shows the page beside it.
    # Test & Save stay pinned under both.
    from PyQt6.QtWidgets import QButtonGroup, QStackedWidget
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    body_row = QHBoxLayout()
    body_row.setContentsMargins(0, 0, 0, 0)
    body_row.setSpacing(0)
    sidebar = QWidget()
    sidebar.setObjectName("settings_sidebar")
    sidebar.setFixedWidth(230)
    side = QVBoxLayout(sidebar)
    side.setContentsMargins(10, 14, 10, 14)
    side.setSpacing(2)
    pages = QStackedWidget()
    pages.setObjectName("settings_pages")
    body_row.addWidget(sidebar)
    body_row.addWidget(pages, 1)
    outer.addLayout(body_row, 1)
    _dark = getattr(_styles, "_dark", True)
    _surface = _styles.D_GRAY_LIGHT if _dark else _styles.GRAY_LIGHT
    _border = _styles.D_GRAY_BORDER if _dark else _styles.GRAY_BORDER
    sidebar.setStyleSheet(
        f"QWidget#settings_sidebar {{ background: {_surface}; border-right: 1px solid {_border}; }}")

    group = QButtonGroup(dialog)
    group.setExclusive(True)
    made: list[tuple[str, QToolButton, QWidget]] = []     # (title, row, page)
    groups: list[QVBoxLayout] = []                        # each page's controls

    def fold(page: QVBoxLayout, title: str) -> QVBoxLayout:
        """A sub-group of a long page that folds (Gil, 2026-10-01: "minimize
        the sections … it takes too much time to scroll down to find the right
        thing"): a heading that opens and closes the controls under it. Starts
        as "Settings groups start" says — open, closed (the default), or as it
        was left, remembered per machine like the page that was open."""
        key = title.lower().replace(" ", "_")
        start = _ui_state().value("settings/fold_start", "closed", type=str)
        remembered = _ui_state().value(f"settings/subfold/{key}", "", type=str)
        is_open = (start == "open") or (start == "last" and remembered == "open")
        head = QToolButton()
        head.setObjectName(f"subfold_{key}")
        head.setCheckable(True)
        head.setChecked(is_open)
        head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        head.setStyleSheet("QToolButton { border: none; font-weight: 600; padding: 6px 0 2px 0; "
                           "text-align: left; background: transparent; }")
        body = QWidget()
        body.setObjectName(f"subfold_body_{key}")
        inner = QVBoxLayout(body)
        inner.setContentsMargins(14, 0, 0, 4)
        inner.setSpacing(10)

        def show(on: bool) -> None:
            head.setText(("▾  " if on else "▸  ") + title)
            body.setVisible(on)
            _ui_state().setValue(f"settings/subfold/{key}", "open" if on else "closed")
        head.toggled.connect(show)
        show(is_open)
        page.addWidget(head)
        page.addWidget(body)
        return inner

    def section(title: str) -> QVBoxLayout:
        """One page and its sidebar row; returns the layout for its controls.

        The row keeps the name the fold header had (`section_header_<title>`)
        and is checked while its page shows, so everything that opened a
        section by clicking its header still does. Which page was open last is
        remembered in QSettings, per machine — window chrome, not a setting."""
        key = title.lower().replace(" ", "_")
        page = QScrollArea()
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        page.setWidget(holder)
        col = QVBoxLayout(holder)
        col.setContentsMargins(26, 22, 26, 22)
        col.setSpacing(12)
        heading = QLabel(_SECTION_LABELS.get(title, title))
        heading.setStyleSheet("font-size: 22px; font-weight: 700; padding-bottom: 2px;")
        col.addWidget(heading)
        card = QFrame()
        card.setObjectName("settings_card")
        # A rounded group like the phone's, drawn by its border: its controls
        # paint the page's own background, so a filled card would show a
        # strip behind every label.
        card.setStyleSheet(
            f"QFrame#settings_card {{ border: 1px solid {_border}; border-radius: 12px; }}")
        inner = QVBoxLayout(card)
        inner.setContentsMargins(18, 14, 18, 14)
        inner.setSpacing(10)
        groups.append(inner)
        col.addWidget(card)
        col.addStretch(1)
        pages.addWidget(page)

        row = QToolButton()
        row.setObjectName(f"section_header_{key}")
        # "&&": a single & is Qt's shortcut marker ("Hebrew _Shabbat")
        row.setText("  " + _SECTION_LABELS.get(title, title).replace("&", "&&"))
        color, glyph = _SECTION_TILES.get(title, ("#8e8e93", "•"))
        row.setIcon(_tile_icon(color, glyph))
        row.setIconSize(QSize(22, 22))
        row.setCheckable(True)
        row.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        row.setAccessibleName(f"{title} section")
        row.setStyleSheet(
            "QToolButton { border: none; border-radius: 7px; padding: 5px 8px;"
            " text-align: left; background: transparent; }"
            f"QToolButton:hover {{ background: {'rgba(255,255,255,0.06)' if _dark else 'rgba(0,0,0,0.05)'}; }}"
            f"QToolButton:checked {{ background: {_styles.get_accent()}33; font-weight: 600; }}")
        group.addButton(row)

        def _show(on: bool, _p=page, _k=key) -> None:
            if on:
                pages.setCurrentWidget(_p)
                _ui_state().setValue("settings/page", _k)
        row.toggled.connect(_show)
        made.append((title, row, page))
        return inner

    def _build_sidebar() -> None:
        """The rows, in the phone's groups, once every section exists."""
        placed = set()
        # Each group's heading folds it (TASKS 50, Gil 2026-09-30: "minimize
        # options … default keep it closed/open, or as last status"). How
        # they start is Appearance ▸ "Settings groups start"; per machine.
        folded = _folded_at_start()
        for heading, titles in _SECTION_GROUPS:
            present = [m for t in titles for m in made if m[0] == t]
            if not present:
                continue
            h = QPushButton()               # not a QToolButton: that one centres its text
            h.setFlat(True)
            h.setObjectName(f"settings_group_{heading.lower().replace(' & ', '_').replace(' ', '_')}")
            h.setCheckable(True)
            h.setChecked(heading not in folded)
            h.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            h.setCursor(Qt.CursorShape.PointingHandCursor)
            h.setAccessibleName(f"{heading} group")
            h.setStyleSheet(
                f"QPushButton {{ color: {'#8a8a90' if _dark else '#6e6e73'}; font-size: 11px;"
                " font-weight: 600; padding: 12px 8px 4px 8px; background: transparent; border: none;"
                " text-align: left; }")
            side.addWidget(h)
            rows = [row for _t, row, _p in present]

            def _fold(open_: bool, _h=h, _rows=rows, _name=heading) -> None:
                _h.setText(("▾  " if open_ else "▸  ") + _name.upper().replace("&", "&&"))
                for r in _rows:
                    r.setVisible(open_)
                state = _ui_state()
                shut = set(filter(None, state.value("settings/folded", "", type=str).split("|")))
                shut.discard(_name) if open_ else shut.add(_name)
                state.setValue("settings/folded", "|".join(sorted(shut)))
            h.toggled.connect(_fold)
            for title, row, _page in present:
                side.addWidget(row)
                placed.add(title)
            _fold(h.isChecked())
        rest = [m for m in made if m[0] not in placed]
        if rest:
            h = QLabel("MORE")
            h.setStyleSheet(f"color: {'#8a8a90' if _dark else '#6e6e73'}; font-size: 11px;"
                            " font-weight: 600; padding: 12px 8px 4px 8px; background: transparent;")
            side.addWidget(h)
            for _t, row, _p in rest:
                side.addWidget(row)
        side.addStretch(1)
        last = _ui_state().value("settings/page", "", type=str)
        first = next((r for t, r, _ in made if t.lower().replace(" ", "_") == last), None)
        (first or made[0][1]).setChecked(True)

    def _apply(obj, field: str, value) -> None:
        """Set a config field in memory, skipping one this object does not have.

        **The calendar GUI does not reload itself** (CLAUDE.md), so it can be
        running a config module from before a setting existed while lazily
        importing THIS file fresh from disk the moment Settings is opened. That
        mismatch made a brand-new checkbox raise `"NotificationsConfig" object
        has no field "agenda_card"` on a machine whose config.yaml had just been
        written perfectly well.

        Skipping is right rather than lenient: the value is already persisted to
        disk by the time this runs, so the only thing lost is the in-memory
        update that a restart supplies anyway.
        """
        try:
            setattr(obj, field, value)
        except (AttributeError, ValueError, TypeError):
            pass

    def hint(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setObjectName("muted")
        lbl.setStyleSheet(
            f"color: {_styles.D_GRAY_TEXT if self._dark else GRAY_TEXT}; font-size: 11px;")
        return lbl

    # ── Appearance ────────────────────────────────────────────────
    appearance = section("Appearance")
    appearance_form = QFormLayout()
    appearance_form.setSpacing(8)
    appearance_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    theme_combo = QComboBox()
    theme_combo.addItems(["Light", "Dark"])
    theme_combo.setCurrentText("Dark" if (self._config.theme == "dark") else "Light")
    theme_combo.setMaximumWidth(160)
    appearance_form.addRow("Theme on startup:", theme_combo)

    # Window chrome, not a setting: saved per machine the moment it changes.
    fold_combo = QComboBox()
    fold_combo.setObjectName("settings_fold_start")
    for key, label in _FOLD_STARTS:
        fold_combo.addItem(label, key)
    fold_combo.setCurrentIndex(max(0, fold_combo.findData(
        _ui_state().value("settings/fold_start", "closed", type=str))))
    fold_combo.setMaximumWidth(160)
    fold_combo.currentIndexChanged.connect(
        lambda _i: _ui_state().setValue("settings/fold_start", fold_combo.currentData()))
    appearance_form.addRow("Settings groups start:", fold_combo)

    accent_state = {"hex": self._config.ui.accent_color or "#f5a524"}
    swatch_row = QHBoxLayout()
    swatch_row.setSpacing(8)
    swatch_buttons: list[QPushButton] = []

    def make_swatch(hex_color: str) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(24, 24)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)

        def refresh():
            selected = accent_state["hex"].lower() == hex_color.lower()
            ring = "#ffffff" if selected else "transparent"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_color}; border-radius: 12px; "
                f"padding: 0; border: 2px solid {ring}; }}"
            )
        btn._refresh = refresh
        refresh()

        def on_click():
            accent_state["hex"] = hex_color
            custom_btn.setStyleSheet("")
            for b in swatch_buttons:
                b._refresh()
        btn.clicked.connect(on_click)
        return btn

    for _name, hex_color in _styles.ACCENT_PRESETS:
        b = make_swatch(hex_color)
        b.setToolTip(_name)
        swatch_buttons.append(b)
        swatch_row.addWidget(b)

    custom_btn = QPushButton("Custom…")
    custom_btn.setObjectName("flat")

    def pick_custom():
        initial = QColor(accent_state["hex"])
        color = QColorDialog.getColor(initial, dialog, "Choose Accent Color")
        if color.isValid():
            accent_state["hex"] = color.name()
            for b in swatch_buttons:
                b._refresh()
            custom_btn.setStyleSheet(f"QPushButton#flat {{ border: 2px solid {color.name()}; }}")
    custom_btn.clicked.connect(pick_custom)
    swatch_row.addWidget(custom_btn)
    swatch_row.addStretch(1)
    swatch_holder = QWidget()
    swatch_holder.setLayout(swatch_row)
    appearance_form.addRow("Accent colour:", swatch_holder)
    start_view_combo = QComboBox()
    start_view_combo.setObjectName("start_view")
    for _label, _mode in (("Month", "month"), ("Week", "week"), ("Day", "day"), ("Agenda", "agenda")):
        start_view_combo.addItem(_label, _mode)
    start_view_combo.setCurrentIndex(max(0, start_view_combo.findData(
        getattr(self._config.ui, "start_view", "week"))))
    start_view_combo.setToolTip("The view the calendar shows when the app opens")
    appearance_form.addRow("Open calendar on:", start_view_combo)

    # Which hours Week and Day fit to the window (Gil, 2026-09-29): the rest
    # stay a scroll away, so nothing outside them is ever hidden.
    from assistant.calendar_ui.visible_hours import label as _hour_label
    from assistant.calendar_ui.visible_hours import span as _span
    _first, _last = _span(self._config.ui)
    hours_from_combo, hours_to_combo = QComboBox(), QComboBox()
    hours_from_combo.setObjectName("hours_from")
    hours_to_combo.setObjectName("hours_to")
    for _h in range(0, 24):
        hours_from_combo.addItem(_hour_label(_h), _h)
    for _h in range(1, 25):
        hours_to_combo.addItem(_hour_label(_h), _h)
    hours_from_combo.setCurrentIndex(hours_from_combo.findData(_first))
    hours_to_combo.setCurrentIndex(hours_to_combo.findData(_last))
    _hours_row = QHBoxLayout()
    _hours_row.addWidget(hours_from_combo)
    _hours_row.addWidget(QLabel("to"))
    _hours_row.addWidget(hours_to_combo)
    _hours_row.addStretch(1)
    hours_from_combo.setToolTip("Week and Day show only these hours, filling the window.\n"
                                "An event outside them still shows: that week or day\n"
                                "grows to include it.")
    hours_to_combo.setToolTip(hours_from_combo.toolTip())
    appearance_form.addRow("Show hours:", _hours_row)

    # How overlapping events are drawn (Gil, 2026-12-06: "configurable with all
    # 4 options, like the microphone"): tiles drawn by the real layout, click
    # one; the hidden combo is the value Save reads (ui.overlap_layout).
    from assistant.calendar_ui.overlap_tile import OverlapTile as _OverlapTile
    from assistant.calendar_ui.stack_layout import MODES as _OVERLAP_MODES
    overlap_combo = QComboBox()
    overlap_combo.setObjectName("overlap_layout")
    for _mode, _label in _OVERLAP_MODES:
        overlap_combo.addItem(_label, _mode)
    overlap_combo.setCurrentIndex(max(0, overlap_combo.findData(
        getattr(self._config.ui, "overlap_layout", "indent"))))
    overlap_combo.setVisible(False)
    from PyQt6.QtWidgets import QButtonGroup as _OvGroup
    from PyQt6.QtWidgets import QGridLayout as _OvGrid
    overlap_tiles = QWidget()
    _ov_grid = _OvGrid(overlap_tiles)
    _ov_grid.setContentsMargins(0, 0, 0, 0)
    _ov_grid.setSpacing(8)
    _ov_group = _OvGroup(overlap_tiles)
    _ov_group.setExclusive(True)
    for _i, (_mode, _label) in enumerate(_OVERLAP_MODES):
        _btn = QPushButton()
        _btn.setObjectName(f"overlap_{_mode}")
        _btn.setCheckable(True)
        _btn.setChecked(_mode == overlap_combo.currentData())
        _btn.setAccessibleName(_label)
        _btn.setFixedSize(170, 132)
        _btn.setStyleSheet(
            "QPushButton { border: 1px solid rgba(128,128,128,0.35); border-radius: 12px; }"
            f"QPushButton:checked {{ border: 2px solid {_styles.get_accent()}; }}")
        _col = QVBoxLayout(_btn)
        _col.setContentsMargins(10, 8, 10, 6)
        _col.addWidget(_OverlapTile(_mode), alignment=Qt.AlignmentFlag.AlignHCenter)
        _name = QLabel(_label)
        _name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        _col.addWidget(_name)
        _btn.clicked.connect(lambda _c=False, m=_mode: overlap_combo.setCurrentIndex(overlap_combo.findData(m)))
        _ov_group.addButton(_btn)
        _ov_grid.addWidget(_btn, _i // 2, _i % 2)
    _ov_grid.addWidget(overlap_combo, 2, 0)
    appearance_form.addRow("Overlapping events:", overlap_tiles)

    # How the calendar is drawn (calendar_ui/view_prefs.py; Gil, 2026-09-29:
    # "sure can add all those").
    _ui = self._config.ui
    week_starts_combo = QComboBox()
    week_starts_combo.setObjectName("week_starts")
    for _label, _v in (("Sunday", "sunday"), ("Monday", "monday")):
        week_starts_combo.addItem(_label, _v)
    week_starts_combo.setCurrentIndex(max(0, week_starts_combo.findData(
        str(getattr(_ui, "week_starts", "sunday")))))
    appearance_form.addRow("Week starts on:", week_starts_combo)

    clock_combo = QComboBox()
    clock_combo.setObjectName("clock")
    clock_combo.addItem("12-hour (2:30 PM)", "12h")
    clock_combo.addItem("24-hour (14:30)", "24h")
    clock_combo.setCurrentIndex(max(0, clock_combo.findData(str(getattr(_ui, "clock", "12h")))))
    appearance_form.addRow("Clock:", clock_combo)
    zone_combo = QComboBox()
    zone_combo.setObjectName("timezone")
    zone_combo.addItem("The computer's own", "")
    for _z in sorted(zoneinfo.available_timezones()):
        zone_combo.addItem(_z.replace("_", " "), _z)
    zone_combo.setCurrentIndex(max(0, zone_combo.findData(str(getattr(_ui, "timezone", "")))))
    zone_combo.setToolTip("What today and now mean in the app. Used from the next start.")
    appearance_form.addRow("Time zone:", zone_combo)

    _day_order = [("sun", "S"), ("mon", "M"), ("tue", "T"), ("wed", "W"),
                  ("thu", "T"), ("fri", "F"), ("sat", "S")]
    _shown_days = {str(d).lower()[:3] for d in (getattr(_ui, "week_days", None) or [])} \
        or {d for d, _ in _day_order}
    week_day_boxes: dict = {}
    _days_row = QHBoxLayout()
    for _d, _letter in _day_order:
        _cb = QCheckBox(_d.capitalize())
        _cb.setObjectName(f"week_day_{_d}")
        _cb.setChecked(_d in _shown_days)
        week_day_boxes[_d] = _cb
        _days_row.addWidget(_cb)
    from assistant.calendar_ui.info_tip import info_button as _info_button
    _days_row.addWidget(_info_button(
        "The days the Week view draws a column for — untick Saturday, say, to\n"
        "give the other days more room. Month and Day are unaffected. Nothing\n"
        "ticked shows all seven."))
    _days_row.addStretch(1)
    appearance_form.addRow("Days in Week:", _days_row)

    hour_height_combo = QComboBox()
    hour_height_combo.setObjectName("hour_height")
    for _label, _v in (("Fit the shown hours to the window", 0), ("Small (32 px)", 32),
                       ("Medium (48 px)", 48), ("Large (64 px)", 64),
                       ("Extra large (88 px)", 88)):
        hour_height_combo.addItem(_label, _v)
    _hh = int(getattr(_ui, "hour_height", 0) or 0)
    if hour_height_combo.findData(_hh) < 0:
        hour_height_combo.addItem(f"{_hh} px", _hh)
    hour_height_combo.setCurrentIndex(hour_height_combo.findData(_hh))
    hour_height_combo.setToolTip("Week and Day: fit the shown hours to the window, or a "
                                 "fixed size that scrolls")
    appearance_form.addRow("Hour rows:", hour_height_combo)

    week_numbers_cb = QCheckBox("Show week numbers in Month")
    week_numbers_cb.setObjectName("show_week_numbers")
    week_numbers_cb.setChecked(bool(getattr(_ui, "show_week_numbers", True)))
    week_numbers_cb.setToolTip("A narrow column at the left of Month with each row's ISO week\n"
                               "number (ISO weeks run Monday to Sunday).")
    appearance_form.addRow("", week_numbers_cb)
    appearance.addLayout(appearance_form)

    compact_cb = QCheckBox("Compact layout density")
    compact_cb.setChecked(self._config.ui.compact_ui)
    compact_cb.setToolTip("Tighter rows in Month (a fourth event before \"+N more\"), Tasks\n"
                          "and the agenda, and on these Settings pages. Week and Day are\n"
                          "sized by Hour rows.")
    appearance.addWidget(compact_cb)

    def update_style(compact: bool):
        # Every page's group (the one scrolling column this tightened is gone
        # — referring to it crashed the app on this click, 2026-09-29).
        for g in groups:
            g.setSpacing(6 if compact else 10)
    compact_cb.toggled.connect(update_style)

    appearance.addWidget(hint("Font sizes"))
    font_grid = QGridLayout()
    font_grid.setVerticalSpacing(6)
    font_grid.setHorizontalSpacing(14)
    font_spins: dict[str, QSpinBox] = {}
    for i, (label, attr) in enumerate((("Month", "font_month"), ("Week", "font_week"),
                                       ("Day", "font_day"), ("Tasks", "font_tasks"),
                                       ("Coursework", "font_coursework"))):
        spin = QSpinBox()
        spin.setRange(8, 24)
        spin.setValue(getattr(self._config.ui, attr))
        font_spins[attr] = spin
        row, col = divmod(i, 2)
        font_grid.addWidget(QLabel(f"{label}:"), row, col * 2,
                            alignment=Qt.AlignmentFlag.AlignRight)
        font_grid.addWidget(spin, row, col * 2 + 1)
    font_grid.setColumnStretch(4, 1)
    appearance.addLayout(font_grid)
    month_spin, week_spin = font_spins["font_month"], font_spins["font_week"]
    day_spin, tasks_spin = font_spins["font_day"], font_spins["font_tasks"]
    coursework_spin = font_spins["font_coursework"]

    # ── Tabs ──────────────────────────────────────────────────────
    tabs = section("Tabs")
    # One switch per tab that CAN be hidden, straight from the feature
    # registry — the three hand-written boxes this replaced knew nothing of
    # Account, and wrote the old `ui.show_*` keys, which stop being read once
    # `features:` has an entry for the name.
    from assistant.features import registry as _feature_registry
    tab_boxes: dict = {}
    # Beside each switch, whether the tab stays in the sidebar or goes under
    # More tabs (T26, 2026-12-21).
    front_boxes: dict = {}

    def _tab_row(name: str, cb: QCheckBox) -> None:
        pin = QCheckBox("Keep in sidebar")
        pin.setObjectName(f"tab_front_{name}")
        pin.setChecked(name in self._config.ui.front_tabs)
        pin.setEnabled(cb.isChecked())
        cb.toggled.connect(pin.setEnabled)
        line = QHBoxLayout()
        line.addWidget(cb)
        line.addStretch()
        line.addWidget(pin)
        tabs.addLayout(line)
        front_boxes[name] = pin

    def _front_tabs() -> list[str]:
        """The pinned names; one not listed now (its hub is away) is kept."""
        kept = [n for n in self._config.ui.front_tabs if n not in front_boxes]
        return [n for n, pin in front_boxes.items() if pin.isChecked()] + kept

    _tabs_note = QLabel("Calendar and Tasks are always in the sidebar. A tab not kept there is under More tabs.")
    _tabs_note.setWordWrap(True)
    tabs.addWidget(_tabs_note)
    for _f in _feature_registry.all_features():
        if _f.pinned or not _f.has_mac_panel:
            continue
        _cb = QCheckBox(f"Show {_f.label} tab")
        _cb.setObjectName(f"tab_cb_{_f.name}")
        _cb.setChecked(_f.visible())
        if _f.name != "account":                 # Account goes last, after your own tabs
            _tab_row(_f.name, _cb)
        tab_boxes[_f.name] = _cb

    # The person's own tabs, from the last listing, each with its switch:
    # a new tab is listed here by itself (Gil, 2026-12-02).
    _custom = vars(self).get("_custom_tabs")
    custom_boxes: dict = {}
    for _name, _label, _on in (getattr(_custom, "listed", None) or []):
        _cb = QCheckBox(f"Show {_label} tab")
        _cb.setObjectName(f"tab_cb_custom_{_name}")
        _cb.setChecked(_on)
        _tab_row(_name, _cb)
        custom_boxes[_name] = (_cb, _on)
    if "account" in tab_boxes:
        _tab_row("account", tab_boxes["account"])

    # The colour of MAC in every tab's name, on this computer and the phone
    # (Gil, 2026-12-22: one colour for all of them, "can edit in settings").
    from assistant.features import settings as _feature_settings
    mac_row = QHBoxLayout()
    mac_row.addWidget(QLabel("Colour of MAC in the tab names:"))
    mac_swatch = QPushButton()
    mac_swatch.setObjectName("mac_colour")
    mac_swatch.setFixedSize(28, 16)
    mac_swatch.setToolTip("Click to change")

    def _paint_mac(hex_: str) -> None:
        mac_swatch.setProperty("hex", hex_)
        mac_swatch.setStyleSheet(f"background: {hex_}; border-radius: 4px; border: none;")
    _paint_mac(_feature_settings.mac_colour())

    def _pick_mac() -> None:
        _c = QColorDialog.getColor(QColor(mac_swatch.property("hex")), dialog, "Colour of MAC in the tab names")
        if _c.isValid():
            _paint_mac(_c.name())
    mac_swatch.clicked.connect(lambda _c=False: _pick_mac())
    mac_row.addWidget(mac_swatch)
    mac_reset = QPushButton("Default")
    mac_reset.setObjectName("mac_colour_reset")
    mac_reset.clicked.connect(lambda _c=False: _paint_mac(_feature_settings.DEFAULT_MAC_COLOUR))
    mac_row.addWidget(mac_reset)
    mac_row.addStretch(1)
    tabs.addLayout(mac_row)

    def _tab_shown(name: str) -> bool:
        cb = tab_boxes.get(name)
        return cb.isChecked() if cb is not None else True

    # ── Hebrew calendar ───────────────────────────────────────────
    hebrew = section("Hebrew Calendar")
    # ONE switch for everything Jewish in the app (Gil, 2026-10-02 and
    # 2026-12-26: "anything including animations, shabbat times, macjude").
    # On, each part below stays its own control; off, `config.jewish_in` reads
    # every part as off and its controls leave the window (`_jewish_all`).
    jewish_cb = QCheckBox("Jewish features")
    jewish_cb.setObjectName("jewish_calendar_cb")
    jewish_cb.setToolTip("Hebrew dates, Jewish holidays, Shabbat times and what is kept off\n"
                         "them, the weekly extras, MACJude, the Jewish icons, animations,\n"
                         "word packs and categories — in the whole app, or in none of it.")
    jewish_cb.setChecked(_feature_settings.jewish_on())
    hebrew.addWidget(jewish_cb)
    jewish_parts = QWidget()
    hebrew.addWidget(jewish_parts)
    hebrew = QVBoxLayout(jewish_parts)
    hebrew.setContentsMargins(0, 0, 0, 0)
    hebrew.setSpacing(10)
    hebrew_form = QFormLayout()
    hebrew_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    hebrew_mode_combo = QComboBox()
    hebrew_mode_combo.addItem("English only", "english")
    hebrew_mode_combo.addItem("Hebrew only", "hebrew")
    hebrew_mode_combo.addItem("Both", "both")
    idx = hebrew_mode_combo.findData(self._config.hebrew_calendar.display_mode)
    hebrew_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
    hebrew_mode_combo.setMaximumWidth(180)
    hebrew_form.addRow("Show dates as:", hebrew_mode_combo)
    hebrew.addLayout(hebrew_form)
    hebrew_holidays_cb = QCheckBox("Show Jewish / Israeli holidays")
    hebrew_holidays_cb.setChecked(self._config.hebrew_calendar.show_holidays)
    hebrew.addWidget(hebrew_holidays_cb)
    hebrew_israel_cb = QCheckBox("Israel holiday schedule (uncheck for Diaspora)")
    hebrew_israel_cb.setToolTip("Israel keeps one day of each yom tov; outside Israel the\n"
                                "second day is kept too. This decides which days are marked\n"
                                "and kept free.")
    hebrew_israel_cb.setChecked(self._config.hebrew_calendar.israel_holidays)
    hebrew.addWidget(hebrew_israel_cb)
    shabbat_lines_cb = QCheckBox("Mark when Shabbat && yom tov begin and end")
    shabbat_lines_cb.setObjectName("shabbat_lines_cb")
    shabbat_lines_cb.setToolTip(
        "Yellow lines on the Day and Week views at the exact minute of candle\n"
        "lighting and of nightfall, computed for the phone's location when it\n"
        "reports one (iPhone → Settings → Sundown follows this device), else\n"
        "for the place in config.yaml's observance section.")
    shabbat_lines_cb.setChecked(bool(getattr(self._config.hebrew_calendar,
                                             "show_shabbat_times", True)))
    hebrew.addWidget(shabbat_lines_cb)
    # TASKS 78: each kind of day tinted, the whole day, with its legend.
    tint_days_cb = QCheckBox("Colour each day by its kind")
    tint_days_cb.setObjectName("tint_days_cb")
    tint_days_cb.setToolTip(
        "Shabbat, chag, chol hamoed, fasts, festive days (Chanukah, Purim …)\n"
        "and Israeli national days each get their own colour, the whole day.\n"
        "Only how the day looks: booking is never blocked by it. Click a\n"
        "colour below to change it.")
    tint_days_cb.setChecked(bool(getattr(self._config.hebrew_calendar, "tint_days", True)))
    hebrew.addWidget(tint_days_cb)
    from assistant import observance as _ob
    # The legend IS the colour setting (Gil, 2026-11-30: "make it configurable
    # what colors gets each one"): click a swatch to pick its colour; only a
    # colour that differs from the built-in one is saved.
    day_colour_buttons: dict[str, QPushButton] = {}
    legend = QGridLayout()
    legend.setHorizontalSpacing(12)
    legend.setVerticalSpacing(4)
    _current = _ob.day_colors()
    for _i, (_kind, _words) in enumerate(_ob.DISPLAY_KINDS):
        sw = QPushButton()
        sw.setObjectName(f"day_colour_{_kind}")
        sw.setFixedSize(28, 16)
        sw.setToolTip(f"Colour for {_words}: click to change")
        sw.setProperty("hex", _current[_kind])
        sw.setStyleSheet(f"background: {_current[_kind]}; border-radius: 4px; border: none;")

        def _pick_day(_b=sw, _w=_words):
            _c = QColorDialog.getColor(QColor(_b.property("hex")), dialog, f"Colour for {_w}")
            if _c.isValid():
                _b.setProperty("hex", _c.name())
                _b.setStyleSheet(f"background: {_c.name()}; border-radius: 4px; border: none;")
        sw.clicked.connect(lambda _c=False, _f=_pick_day: _f())
        day_colour_buttons[_kind] = sw
        lab = QLabel(_words)
        lab.setTextFormat(Qt.TextFormat.PlainText)
        lab.setObjectName(f"day_kind_legend_{_kind}")
        legend.addWidget(sw, _i // 2, (_i % 2) * 2)
        legend.addWidget(lab, _i // 2, (_i % 2) * 2 + 1)
    hebrew.addLayout(legend)
    reset_day_colours = QPushButton("Default colours")
    reset_day_colours.setObjectName("day_colours_reset")

    def _reset_day_colours():
        for _k, _b in day_colour_buttons.items():
            _h = _ob.DEFAULT_DAY_COLORS[_k]
            _b.setProperty("hex", _h)
            _b.setStyleSheet(f"background: {_h}; border-radius: 4px; border: none;")
    reset_day_colours.clicked.connect(lambda _c=False: _reset_day_colours())
    hebrew.addWidget(reset_day_colours, alignment=Qt.AlignmentFlag.AlignLeft)

    def _day_colour_overrides() -> dict:
        return {k: str(b.property("hex")) for k, b in day_colour_buttons.items()
                if str(b.property("hex")).lower() != _ob.DEFAULT_DAY_COLORS[k].lower()}
    # DEVQA Q59 (Gil, 2026-09-26): the rule is a master switch. The label says
    # what it does NOW — a one-off is added with a note, not refused.
    observance_cb = QCheckBox("Keep the assistant's events off Shabbat && yom tov")
    observance_cb.setObjectName("observance_enabled_cb")
    observance_cb.setToolTip(
        "For what the assistant books by voice (never your own edits):\n"
        "on a day kept off, a repeating series skips it and a one-off is\n"
        "still added, with a note. Shabbat and yom tov are kept off by\n"
        "default, chol hamoed and ordinary days are not; flip any date\n"
        "below. Uncheck to switch all of it off, whatever the days say.")
    observance_cb.setChecked(bool(getattr(getattr(self._config, "observance", None),
                                          "enabled", True)))
    hebrew.addWidget(observance_cb)

    # THE PER-DAY SWITCH (DEVQA Q60, Gil 2026-09-26): every day has one —
    # "keep engine events off this day" — on by default for Shabbat and yom
    # tov, off for chol hamoed and ordinary days, and any date can be flipped
    # either way. The label and the defaults live in `assistant.observance`
    # (SWITCH_LABEL / DEFAULT_KEPT_OFF); this section only draws them. The
    # overrides are a personal store, not config.yaml, read from the FILE so
    # a change the phone made while this dialog was closed is what you see.
    import datetime as _dt

    from assistant import observance as _ob
    ov_state: dict = dict(_ob.day_overrides())
    ov_loaded = dict(ov_state)

    def _kept_off(d) -> bool:
        v = ov_state.get(d)
        return _ob.default_kept_off(d) if v is None else v == _ob.KEEP_OFF

    def _set_day(d, kept: bool) -> None:
        """One place both lists write through; an override equal to the
        day's default is not an override."""
        if kept == _ob.default_kept_off(d):
            ov_state.pop(d, None)
        else:
            ov_state[d] = _ob.KEEP_OFF if kept else _ob.ALLOW

    def _day_text(d, year: bool = False) -> str:
        fmt = "%a %-d %b %Y" if year else "%a %-d %b"
        name = _ob.day_name(d)
        return f"{d.strftime(fmt)} — {name}" if name else d.strftime(fmt)

    # ── "This week", folded by default; widened over Sukkot / Pesach ──
    wk_start, wk_end, wk_festival = _ob.week_span()
    week_header = QToolButton()
    week_header.setObjectName("observance_week_header")
    week_title = "This week" + (f" — all of {wk_festival}" if wk_festival else "")
    week_header.setText(week_title)
    week_header.setCheckable(True)
    week_header.setChecked(False)
    week_header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    week_header.setArrowType(Qt.ArrowType.RightArrow)
    week_header.setCursor(Qt.CursorShape.PointingHandCursor)
    week_header.setStyleSheet(
        "QToolButton { border: none; background: transparent; padding: 2px 0; }")
    week_header.setAccessibleName("This week's days")
    hebrew.addWidget(week_header)

    week_body = QWidget()
    week_body.setObjectName("observance_week_body")
    week_grid = QGridLayout(week_body)
    week_grid.setContentsMargins(16, 0, 0, 0)
    week_grid.setHorizontalSpacing(10)
    week_grid.setVerticalSpacing(4)
    week_grid.setColumnStretch(0, 1)
    week_caption = QLabel(f"Checked: {_ob.SWITCH_LABEL.lower()}")
    week_caption.setObjectName("muted")
    week_grid.addWidget(week_caption, 0, 0, 1, 2)
    week_rows: dict = {}                    # date -> (label, checkbox)
    _d = wk_start
    while _d <= wk_end:
        lbl = QLabel()
        lbl.setWordWrap(True)
        cb = QCheckBox("Keep off")          # the caption above says the rest
        cb.setObjectName(f"observance_day_{_d.isoformat()}")
        cb.setAccessibleName(f"{_ob.SWITCH_LABEL}: {_d.strftime('%A %-d %B')}")
        cb.toggled.connect(lambda on, _day=_d: (_set_day(_day, on), _ov_render()))
        r = len(week_rows) + 1
        week_grid.addWidget(lbl, r, 0)
        week_grid.addWidget(cb, r, 1)
        week_rows[_d] = (lbl, cb)
        _d += _dt.timedelta(days=1)
    week_body.setVisible(False)
    hebrew.addWidget(week_body)

    def _week_toggled(on: bool) -> None:
        week_body.setVisible(on)
        week_header.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.adjustSize()

    week_header.toggled.connect(_week_toggled)

    # ── the days you changed, either way ──
    ov_title = QLabel("Days you changed")
    ov_title.setObjectName("observance_overrides_title")
    hebrew.addWidget(ov_title)
    ov_list = QListWidget()
    ov_list.setObjectName("observance_overrides_list")
    ov_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    ov_list.setMaximumHeight(110)
    ov_list.setAccessibleName("Days you changed")
    hebrew.addWidget(ov_list)

    ov_row = QHBoxLayout()
    ov_row.setSpacing(8)
    ov_date = QDateEdit()
    ov_date.setObjectName("observance_override_date")
    ov_date.setCalendarPopup(True)
    ov_date.setDisplayFormat("ddd d MMM yyyy")
    _today = _dt.date.today()
    ov_date.setDate(QDate(_today.year, _today.month, _today.day))
    ov_date.setMaximumWidth(160)
    ov_row.addWidget(ov_date)
    ov_mode = QComboBox()
    ov_mode.setObjectName("observance_override_mode")
    ov_mode.addItem("Keep off", _ob.KEEP_OFF)
    ov_mode.addItem("Allow", _ob.ALLOW)
    ov_mode.setToolTip("Keep off: keep engine events off the picked day.\n"
                       "Allow: let the engine book it as any day.")
    ov_row.addWidget(ov_mode)
    ov_add = QPushButton("Add")
    ov_add.setObjectName("observance_override_add")
    ov_add.setToolTip("Set the picked day as chosen")
    ov_row.addWidget(ov_add)
    ov_remove = QPushButton("Remove")
    ov_remove.setObjectName("observance_override_remove")
    ov_remove.setToolTip("Put the selected day back to its default")
    ov_row.addWidget(ov_remove)
    ov_row.addStretch(1)
    hebrew.addLayout(ov_row)
    ov_status = hint("")
    ov_status.setObjectName("observance_override_status")
    ov_status.setVisible(False)
    hebrew.addWidget(ov_status)

    def _ov_render() -> None:
        ov_list.clear()
        for d in sorted(ov_state):
            what = "kept off" if ov_state[d] == _ob.KEEP_OFF else "engine may book"
            item = QListWidgetItem(f"{_day_text(d, year=True)}: {what}")
            item.setData(Qt.ItemDataRole.UserRole, d.isoformat())
            ov_list.addItem(item)
        ov_remove.setEnabled(ov_list.currentRow() >= 0)
        # the week rows follow the same state; a changed day reads bold
        for d, (lbl, cb) in week_rows.items():
            changed = d in ov_state
            lbl.setText(_day_text(d) + ("  (changed)" if changed else ""))
            f = lbl.font()
            f.setBold(changed)
            lbl.setFont(f)
            cb.blockSignals(True)
            cb.setChecked(_kept_off(d))
            cb.blockSignals(False)

    def _ov_add() -> None:
        q = ov_date.date()
        d = _dt.date(q.year(), q.month(), q.day())
        kept = ov_mode.currentData() == _ob.KEEP_OFF
        _set_day(d, kept)
        if d not in ov_state:
            ov_status.setText(f"{d:%a %-d %b} is already "
                              f"{'kept off' if kept else 'open to the engine'} by default.")
        else:
            ov_status.setText("")
        ov_status.setVisible(bool(ov_status.text()))
        _ov_render()

    def _ov_remove() -> None:
        item = ov_list.currentItem()
        if item is None:
            return
        ov_state.pop(_dt.date.fromisoformat(item.data(Qt.ItemDataRole.UserRole)), None)
        _ov_render()

    ov_add.clicked.connect(lambda _=False: _ov_add())
    ov_remove.clicked.connect(lambda _=False: _ov_remove())
    ov_list.currentRowChanged.connect(lambda row: ov_remove.setEnabled(row >= 0))
    _ov_render()
    hebrew.addWidget(hint(
        "On a day kept off, a series skips it and a one-off is added with a note; "
        "Shabbat and yom tov run candle lighting to nightfall (meals, leyning and "
        "davening excepted), any other day you keep off is the whole day. "
        "Saved with Save."))

    # ── Events ────────────────────────────────────────────────────
    # DEVQA Q51 (Gil, 2026-09-25): how long an event lasts when nobody said,
    # and the gap between chained events ("gym at 9, then lunch"). Both are
    # read through `assistant/event_defaults.py`, by the engine and by the New
    # Event dialog; a category can override either in Event Colours &
    # Categories, which is where "each category its own" lives.
    from assistant.config import MAX_EVENT_MINUTES, MIN_EVENT_LENGTH
    # ── Occasions (DEVQA Q73) ─────────────────────────────────────
    occ = section("Occasions")
    occ_page = occ
    from assistant.calendar_ui.occasion_ui import OccasionsList
    occ.addWidget(hint("Birthdays, anniversaries, yahrzeits, countdowns and other yearly "
                       "dates — all-day banners; click one on the calendar to edit it."))
    occ.addWidget(OccasionsList(dialog))
    _ocfg = getattr(self._config, "occasions", None)
    _types = set(getattr(_ocfg, "holiday_types", None) or ["major", "minor", "fast", "modern"])
    occ = fold(occ_page, "Jewish holidays shown")
    holiday_type_boxes: dict = {}
    _types_row = QHBoxLayout()
    for _k, _label in (("major", "Festivals"), ("minor", "Minor holidays"),
                       ("fast", "Fast days"), ("modern", "Modern Israeli days")):
        _cb = QCheckBox(_label)
        _cb.setObjectName(f"holiday_type_{_k}")
        _cb.setChecked(_k in _types)
        holiday_type_boxes[_k] = _cb
        _types_row.addWidget(_cb)
    _types_row.addStretch(1)
    occ.addLayout(_types_row)
    occ.addWidget(hint("Only what the calendar shows — Shabbat and yom tov are kept free "
                       "whatever is hidden here."))
    occ = fold(occ_page, "Jewish weekly extras")
    extras_boxes: dict = {}
    _extras_row = QHBoxLayout()
    for _k, _label, _tip in (
            ("parasha", "Parasha", "The weekly Torah portion, on each Shabbat."),
            ("omer", "Omer count", "Day 1–49 between Pesach and Shavuot, on the day whose\n"
                                   "evening before it is counted."),
            ("rosh_chodesh", "Rosh Chodesh", "The 30th of a month and the 1st of the next."),
            ("daf_yomi", "Daf Yomi", "Today's daf in the seven-and-a-half-year cycle of the\n"
                                     "Babylonian Talmud (a banner every day).")):
        _cb = QCheckBox(_label)
        _cb.setObjectName(f"occasions_{_k}")
        _cb.setChecked(bool(getattr(_ocfg, _k, _k != "daf_yomi")))
        _cb.setToolTip(_tip)
        extras_boxes[_k] = _cb
        _extras_row.addWidget(_cb)
    _extras_row.addStretch(1)
    occ.addLayout(_extras_row)
    occ = fold(occ_page, "Other calendars")
    other_form = QFormLayout()
    country_combo = QComboBox()
    country_combo.setObjectName("occasions_country")
    country_combo.addItem("Off", "")
    for _code, _name in _COUNTRIES:
        country_combo.addItem(_name, _code)
    country_combo.setCurrentIndex(max(0, country_combo.findData(
        str(getattr(_ocfg, "country", "") or "").upper())))
    country_combo.setToolTip("Public holidays of one country, as banners.")
    other_form.addRow("National holidays:", country_combo)
    christian_cb = QCheckBox("Christian holidays")
    christian_cb.setObjectName("occasions_christian")
    christian_cb.setChecked(bool(getattr(_ocfg, "christian", False)))
    christian_cb.setToolTip("Easter and the dates that move with it, and the fixed feasts\n"
                            "(Epiphany, All Saints, Christmas).")
    islamic_cb = QCheckBox("Islamic holidays")
    islamic_cb.setObjectName("occasions_islamic")
    islamic_cb.setChecked(bool(getattr(_ocfg, "islamic", False)))
    islamic_cb.setToolTip("By the Umm al-Qura calendar. Marked \"expected\": where they are\n"
                          "kept by sighting the moon they can fall a day either way.")
    _rel_row = QHBoxLayout()
    _rel_row.addWidget(christian_cb)
    _rel_row.addWidget(islamic_cb)
    _rel_row.addStretch(1)
    other_form.addRow("", _rel_row)
    occ.addLayout(other_form)
    occ = fold(occ_page, "Days you can say by name")
    occ.addWidget(hint("\"Dinner on erev Pesach\", \"dentist on 12 Adar\", \"brunch on Easter\", "
                       "\"dinner on Dana's birthday\" — booked on that day. Switch a family off "
                       "and its names are just words again."))
    _by_name = dict(getattr(_ocfg, "by_name", None) or {})
    by_name_boxes: dict = {}
    _by_row = QHBoxLayout()
    for _k, _label, _tip in (
            ("jewish", "Jewish days", "Hebrew dates (\"12 Adar\", \"5 Tishrei\"), holidays, erev / motzei,\n"
                                      "Rosh Chodesh, \"the first night of Chanukah\", Shabbat."),
            ("christian", "Christian days", "Easter and the dates that move with it."),
            ("islamic", "Islamic days", "Eid al-Fitr, Eid al-Adha, Ramadan … (expected dates)."),
            ("mine", "My occasions", "Your own birthdays, anniversaries and yahrzeits:\n"
                                     "\"on Dana's birthday\", \"on our anniversary\".")):
        _cb = QCheckBox(_label)
        _cb.setObjectName(f"occasions_by_name_{_k}")
        _cb.setChecked(bool(_by_name.get(_k, True)))
        _cb.setToolTip(_tip)
        by_name_boxes[_k] = _cb
        _by_row.addWidget(_cb)
    _by_row.addStretch(1)
    occ.addLayout(_by_row)
    _teach_row = QHBoxLayout()
    teach_btn = QPushButton("Add holiday and Hebrew-month names to my vocabulary")
    teach_btn.setObjectName("occasions_teach_vocab")
    teach_btn.setToolTip("So a misheard \"Cheshvan\" or \"Shavuot\" is corrected before it is read —\n"
                         "the Holidays and Hebrew months word packs (Settings ▸ Vocabulary).")
    teach_note = QLabel("")
    teach_note.setObjectName("occasions_teach_note")

    def _teach() -> None:
        from assistant.stt import vocab_onboarding as _ob
        from assistant.stt.vocab import get_vocab
        try:
            got = _ob.apply(get_vocab(), {}, ["chagim", "hebrew_months"], mark_done=False)
            teach_note.setText(f"Added {got['added']} word{'s' if got['added'] != 1 else ''}."
                               if got["added"] else "Already in your vocabulary.")
        except Exception as exc:                     # a settings button never crashes the app
            teach_note.setText(f"Couldn't add them: {exc}")
    teach_btn.clicked.connect(lambda _c=False: _teach())
    _teach_row.addWidget(teach_btn)
    _teach_row.addWidget(teach_note)
    _teach_row.addStretch(1)
    occ.addLayout(_teach_row)
    occ = fold(occ_page, "Colours and reminders")
    occ.addWidget(hint("Reminders arrive in the daily summary (Notifications), on the "
                       "day chosen — \"Dana's 30th birthday — in 3 days\"."))
    _colors = dict(getattr(_ocfg, "colors", None) or {})
    _reminds = dict(getattr(_ocfg, "remind_days", None) or {})
    colour_buttons: dict = {}
    colour_labels: dict = {}
    remind_combos: dict = {}
    style_grid = QGridLayout()
    style_grid.setHorizontalSpacing(12)
    for _i, (_k, _label) in enumerate((("birthday", "Birthdays"), ("anniversary", "Anniversaries"),
                                        ("yahrzeit", "Yahrzeits"), ("countdown", "Countdowns"),
                                        ("custom", "Other dates"), ("jewish", "Jewish extras"),
                                        ("national", "National"), ("christian", "Christian"),
                                        ("islamic", "Islamic"))):
        colour_labels[_k] = QLabel(_label)
        style_grid.addWidget(colour_labels[_k], _i, 0)
        _btn = QPushButton()
        _btn.setObjectName(f"occasion_colour_{_k}")
        _btn.setFixedSize(40, 20)
        _btn.setProperty("hex", _colors.get(_k, "#8b5cf6"))
        _btn.setStyleSheet(f"background: {_btn.property('hex')}; border-radius: 5px; border: none;")

        def _pick(_b=_btn):
            _c = QColorDialog.getColor(QColor(_b.property("hex")), dialog, "Banner colour")
            if _c.isValid():
                _b.setProperty("hex", _c.name())
                _b.setStyleSheet(f"background: {_c.name()}; border-radius: 5px; border: none;")
        _btn.clicked.connect(lambda _c=False, _f=_pick: _f())
        colour_buttons[_k] = _btn
        style_grid.addWidget(_btn, _i, 1)
        if _k in ("birthday", "anniversary", "yahrzeit", "countdown", "custom"):
            _rc = QComboBox()
            _rc.setObjectName(f"occasion_remind_{_k}")
            _rc.addItem("No reminder", -1)
            _rc.addItem("On the day", 0)
            for _n in (1, 2, 3, 7, 14):
                _rc.addItem(f"{_n} day{'s' if _n > 1 else ''} before", _n)
            _rc.setCurrentIndex(max(0, _rc.findData(int(_reminds.get(_k, 1)))))
            remind_combos[_k] = _rc
            style_grid.addWidget(_rc, _i, 2)
    style_grid.setColumnStretch(3, 1)
    occ.addLayout(style_grid)

    def _occasions_values() -> dict:
        return {"holiday_types": [k for k, cb in holiday_type_boxes.items() if cb.isChecked()],
                **{k: cb.isChecked() for k, cb in extras_boxes.items()},
                "country": country_combo.currentData() or "",
                "christian": christian_cb.isChecked(), "islamic": islamic_cb.isChecked(),
                "colors": {k: b.property("hex") for k, b in colour_buttons.items()},
                "remind_days": {k: c.currentData() for k, c in remind_combos.items()},
                "by_name": {k: cb.isChecked() for k, cb in by_name_boxes.items()}}

    events_box = section("Events")
    events_cfg = getattr(self._config, "events", None)
    events_form = QFormLayout()
    events_form.setSpacing(8)
    events_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def _minutes_spin(name: str, low: int, value) -> QSpinBox:
        spin = QSpinBox()
        spin.setObjectName(name)
        spin.setRange(low, MAX_EVENT_MINUTES)
        spin.setSingleStep(5)
        spin.setSuffix(" min")
        spin.setMaximumWidth(120)
        try:
            spin.setValue(int(value))
        except (TypeError, ValueError):
            pass                     # hand-edited to something unreadable
        return spin

    # Shown from the FILE (through event_defaults), not from `self._config`:
    # the phone can change these while the calendar is open, and the GUI's
    # config object is only read at startup — Save would otherwise write the
    # stale startup value back over the phone's.
    from assistant import event_defaults as _event_defaults
    event_length_spin = _minutes_spin(
        "events_length_spin", MIN_EVENT_LENGTH, _event_defaults.length_minutes(None))
    events_form.addRow("Default length (minutes):", event_length_spin)
    chain_gap_spin = _minutes_spin(
        "events_gap_spin", 0, _event_defaults.gap_minutes(None))
    events_form.addRow("Gap between chained events (minutes):", chain_gap_spin)
    events_box.addLayout(events_form)
    events_box.addWidget(hint(
        "An event with no end said lasts the default length. In “gym at 9, then "
        "lunch”, lunch starts this gap after the gym ends. A category can set its "
        "own of either — Assistant › Event Colours & Categories."))

    # A SERIES WITH NO END GETS A DEFAULT ONE (DEVQA Q57, Gil 2026-09-26: *"for
    # daily up to 2 weeks default, for weekly up to 8 weeks, monthly up to 12
    # months, yearly up to 10 years. can be changed in settings."*). Each is a
    # count in its cadence's own unit, so it is also how many times the series
    # happens. Bounds come from SERIES_END_BOUNDS — the table PATCH /config
    # validates against — and the values from the FILE, as above.
    from assistant.config import SERIES_END_BOUNDS
    series_title = QLabel("A repeating event with no end stops after")
    series_title.setObjectName("events_series_title")
    events_box.addWidget(series_title)
    series_form = QFormLayout()
    series_form.setSpacing(8)
    series_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    series_spins: dict = {}              # config key -> QSpinBox
    for cadence, unit in (("daily", "days"), ("weekly", "weeks"),
                          ("monthly", "months"), ("yearly", "years")):
        key = _event_defaults.SERIES_END[cadence][0]
        default, top = SERIES_END_BOUNDS[key]
        spin = QSpinBox()
        spin.setObjectName(f"events_series_{cadence}_spin")
        spin.setRange(1, top)
        spin.setSuffix(f" {unit}")
        spin.setMaximumWidth(120)
        spin.setValue(_event_defaults.series_count(cadence) or default)
        series_form.addRow(f"{cadence} —", spin)
        series_spins[key] = spin
    events_box.addLayout(series_form)
    events_box.addWidget(hint(
        "Only when the words say no end — “until …” always wins — and the reply "
        "names the end it chose."))

    # ── Tasks ─────────────────────────────────────────────────────
    # A to-do's second tag (DEVQA Q100, Gil 2026-11-30: default on, the
    # threshold tunable, "make sure intuitive where the switch is").
    tasks_box = section("Tasks")
    todo_cfg = getattr(self._config, "todo", None)
    second_tag_cb = QCheckBox("Add a second tag when another one fits on its own")
    second_tag_cb.setObjectName("second_tag_cb")
    second_tag_cb.setChecked(bool(getattr(todo_cfg, "second_tag", True)))
    tasks_box.addWidget(second_tag_cb)
    sure_row = QHBoxLayout()
    sure_row.addSpacing(24)
    sure_row.addWidget(QLabel("How sure it must be:"))
    second_tag_spin = QSpinBox()
    second_tag_spin.setObjectName("second_tag_threshold_spin")
    second_tag_spin.setRange(30, 99)
    second_tag_spin.setSuffix(" %")
    second_tag_spin.setValue(round(100 * float(getattr(todo_cfg, "second_tag_threshold", 0.6))))
    second_tag_spin.setEnabled(second_tag_cb.isChecked())
    second_tag_cb.toggled.connect(second_tag_spin.setEnabled)
    sure_row.addWidget(second_tag_spin)
    sure_row.addStretch()
    tasks_box.addLayout(sure_row)
    tasks_box.addWidget(hint(
        "Every to-do keeps its main tag. A second is added only when that tag "
        "alone scores this high, judged without the first. Higher = fewer second tags."))

    # ── Notifications ─────────────────────────────────────────────
    notif = section("Notifications")
    notif_cfg = getattr(self._config, "notifications", None)

    notif_enabled_cb = QCheckBox("Pre-event notifications")
    notif_enabled_cb.setObjectName("notif_enabled_cb")
    notif_enabled_cb.setToolTip(
        "A heads-up before an event starts. The lead time below is the\n"
        "default; each category can override it or opt out entirely.")
    notif_enabled_cb.setChecked(bool(getattr(notif_cfg, "enabled", True)))
    notif.addWidget(notif_enabled_cb)

    notif_form = QFormLayout()
    notif_form.setSpacing(8)
    notif_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    notif_lead_combo = QComboBox()
    notif_lead_combo.setObjectName("notif_default_lead_combo")
    notif_lead_combo.addItem("Off", 0)
    for _mins in (5, 10, 15, 30, 60):
        notif_lead_combo.addItem(f"{_mins} minutes", _mins)
    try:
        _lead = int(getattr(notif_cfg, "default_lead_minutes", 0) or 0)
    except (TypeError, ValueError):
        _lead = 0                    # hand-edited to something unreadable
    _lead_idx = notif_lead_combo.findData(_lead)
    if _lead_idx < 0:
        # A hand-edited value keeps itself rather than snapping to Off.
        notif_lead_combo.addItem(f"{_lead} minutes", _lead)
        _lead_idx = notif_lead_combo.count() - 1
    notif_lead_combo.setCurrentIndex(_lead_idx)
    notif_lead_combo.setMaximumWidth(160)
    notif_form.addRow("Default lead time:", notif_lead_combo)
    notif.addLayout(notif_form)

    # The iPhone's lock-screen agenda card. The Mac draws no Live Activity, so
    # this control does not change anything here — it is offered so the two
    # settings screens cannot disagree about a shared value (Gil, 2026-09-17:
    # "make sure toggle value is synced with calendar app accordingly"). The
    # label says whose screen it is, or it reads as a broken Mac setting.
    notif_agenda_cb = QCheckBox("Agenda card on the iPhone lock screen")
    notif_agenda_cb.setObjectName("notif_agenda_card_cb")
    notif_agenda_cb.setToolTip(
        "Today's remaining events on the phone's lock screen, with the one\n"
        "running lit up. Clearing it on the phone hides it until 6am.\n"
        "Nothing on the Mac shows this — the switch lives here so both\n"
        "apps agree on it.")
    notif_agenda_cb.setChecked(bool(getattr(notif_cfg, "agenda_card", True)))
    notif.addWidget(notif_agenda_cb)

    # Calendars shared WITH you (Gil, 2026-12-20, amending Q67): shown, but in
    # their own section, and each surface is its own switch — the lock screen
    # on by default, the day panel and per-event reminders off.
    notif.addWidget(hint("Calendars shared with you, and ones linked by address — always kept in their own "
                         "section, apart from your events and to-dos."))
    notif_shared_cbs = {}
    for _key, _label, _default in (
            ("shared_lock_screen", "Shared on the lock screen and widgets", True),
            ("shared_day_panel", "Shared in the day panel", False),
            ("shared_reminders", "Reminders for shared events", False)):
        _cb = QCheckBox(_label)
        _cb.setObjectName(f"notif_{_key}_cb")
        _cb.setChecked(bool(getattr(notif_cfg, _key, _default)))
        notif.addWidget(_cb)
        notif_shared_cbs[_key] = _cb

    notif_speak_cb = QCheckBox("Spoken heads-up (uses the assistant voice)")
    notif_speak_cb.setObjectName("notif_speak_cb")
    notif_speak_cb.setChecked(bool(getattr(notif_cfg, "speak", False)))
    notif.addWidget(notif_speak_cb)

    notif_observance_cb = QCheckBox("Hold on Shabbat && yom tov")
    notif_observance_cb.setObjectName("notif_observance_cb")
    notif_observance_cb.setToolTip(
        "No banners or speech inside Shabbat / yom tov; anything missed\n"
        "waits and is delivered after it goes out.")
    notif_observance_cb.setChecked(bool(getattr(notif_cfg, "respect_observance", True)))
    notif.addWidget(notif_observance_cb)

    notif = fold(notif, "Reminders by category")
    notif.addWidget(hint("Per category — Muted silences it outright; Default "
                         "follows the lead time above."))
    from assistant.actions.calendar.categories import all_categories
    cat_grid = QGridLayout()
    cat_grid.setVerticalSpacing(4)
    cat_grid.setHorizontalSpacing(10)
    cat_lead_combos: dict[str, QComboBox] = {}
    # ~/.assistant_tools/categories.json is hand-editable and merged over the
    # defaults, so an entry here can be anything: no name, a null colour, a
    # colour Qt cannot parse, a duplicate of a default's name. None of that is
    # worth aborting the whole app for (PyQt6 qFatal()s on an exception in this
    # slot), so a bad row degrades to the default dot / Default lead instead.
    try:
        _cat_leads_now = dict(getattr(notif_cfg, "category_leads", None) or {})
    except (TypeError, ValueError):
        _cat_leads_now = {}
    try:
        _all_cats = list(all_categories() or [])
    except Exception:
        _all_cats = []
    _row = 0
    for _cat in _all_cats:
        if not isinstance(_cat, dict):
            continue
        _cname = str(_cat.get("name") or "").strip()
        if not _cname or _cname in cat_lead_combos:
            continue                 # nameless, or a name already given a row
        _dot = QLabel()
        _pm = QPixmap(12, 12)
        _pm.fill(Qt.GlobalColor.transparent)
        _color = QColor(str(_cat.get("color") or "") or _CAT_DOT_FALLBACK)
        if not _color.isValid():     # "", "blue-ish", a truncated hex…
            _color = QColor(_CAT_DOT_FALLBACK)
        _painter = QPainter(_pm)
        try:
            _painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            _painter.setPen(Qt.PenStyle.NoPen)
            _painter.setBrush(_color)
            _painter.drawEllipse(0, 0, 12, 12)
        finally:
            _painter.end()           # never leave a painter active on the pixmap
        _dot.setPixmap(_pm)
        cat_grid.addWidget(_dot, _row, 0)
        cat_grid.addWidget(QLabel(_cname), _row, 1)
        _cc = QComboBox()
        _cc.setObjectName(f"notif_cat_lead_{_cname}")
        _cc.addItem("Default", None)     # absent from category_leads
        _cc.addItem("Muted", 0)          # 0 = category muted (Gil's rule)
        for _mins in (5, 10, 15, 30, 60):
            _cc.addItem(f"{_mins} minutes", _mins)
        if _cname in _cat_leads_now:
            try:
                _v = int(_cat_leads_now[_cname])
            except (TypeError, ValueError):
                _v = None            # unreadable lead → show Default
            if _v is not None:
                _j = _cc.findData(_v)
                if _j < 0:
                    _cc.addItem(f"{_v} minutes", _v)
                    _j = _cc.count() - 1
                _cc.setCurrentIndex(_j)
        _cc.setMaximumWidth(130)
        cat_grid.addWidget(_cc, _row, 2)
        cat_lead_combos[_cname] = _cc
        _row += 1
    cat_grid.setColumnStretch(3, 1)
    notif.addLayout(cat_grid)

    # ── Voice ─────────────────────────────────────────────────────
    voice = section("Voice")
    mute_cb = QCheckBox("Mute voice output")
    mute_cb.setChecked(self._pipeline._tts.mute)
    voice.addWidget(mute_cb)

    voice_form = QFormLayout()
    voice_form.setSpacing(8)
    voice_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    speed_spin = QSpinBox()
    speed_spin.setRange(50, 400)
    speed_spin.setValue(self._pipeline._tts.rate)
    speed_spin.setSuffix(" wpm")
    speed_spin.setMaximumWidth(120)
    voice_form.addRow("Talking speed:", speed_spin)

    voice_combo = QComboBox()
    import subprocess

    from assistant.tts import speaker as _speaker
    try:
        if _speaker.engine() != "say":   # Linux, Windows: one voice, nothing to choose
            voice_combo.setEnabled(False)
            raise FileNotFoundError("say")
        voices = subprocess.check_output(["say", "-v", "?"], text=True).splitlines()
        voice_names = []
        for v in voices:
            if v.strip():
                name = v.split()[0]
                if name not in voice_names:
                    voice_names.append(name)
        voice_combo.addItems(voice_names)
    except Exception:
        voice_combo.addItems(["Samantha", "Daniel", "Alex", "Ava", "Zari"])
    current_voice = self._pipeline._tts.voice
    if current_voice in [voice_combo.itemText(i) for i in range(voice_combo.count())]:
        voice_combo.setCurrentText(current_voice)
    else:
        voice_combo.addItem(current_voice)
        voice_combo.setCurrentText(current_voice)
    voice_combo.setMaximumWidth(200)
    voice_form.addRow("Voice:", voice_combo)
    voice.addLayout(voice_form)

    review_cb = QCheckBox("Ask before sending (Redo / Add more / Send)")
    review_cb.setToolTip("When you stop talking, what was heard waits a few seconds with\n"
                         "Redo / Add more / Send before it goes — and sends by itself when\n"
                         "the time runs out. Off: it is sent the moment you stop.")
    review_cb.setChecked(getattr(self._config.audio, "review_before_send", True))
    voice.addWidget(review_cb)

    review_row = QHBoxLayout()
    review_row.addSpacing(20)
    review_row.addWidget(QLabel("Sends by itself after"))
    review_spin = QSpinBox()
    review_spin.setRange(1, 15)
    review_spin.setSuffix(" s")
    review_spin.setValue(getattr(self._config.audio, "review_seconds", 3))
    review_spin.setMaximumWidth(80)
    review_row.addWidget(review_spin)
    review_row.addStretch(1)
    voice.addLayout(review_row)
    review_cb.toggled.connect(review_spin.setEnabled)
    review_spin.setEnabled(review_cb.isChecked())
    voice.addWidget(hint("A spoken stop word — “execute”, “done” — always sends straight "
                         "away, with no wait."))

    phrase_form = QFormLayout()
    phrase_form.setSpacing(8)
    phrase_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    # With the other recording options, as on the phone (Settings ▸ Voice):
    # how the mic shows it is hearing you. Stored as ui.mic_visual.
    from assistant.calendar_ui.mic_meter import STYLES as _MIC_STYLES
    mic_visual_combo = QComboBox()
    mic_visual_combo.setObjectName("mic_visual")
    for _mode, _label in _MIC_STYLES:
        mic_visual_combo.addItem(_label, _mode)
    mic_visual_combo.setCurrentIndex(max(0, mic_visual_combo.findData(
        getattr(self._config.ui, "mic_visual", "bars"))))
    # Shown as live demos, not names (Gil, 2026-10-10): each style moving to
    # a made-up voice, click one to use it on this Mac. The combo stays as
    # the value Save reads, hidden.
    from PyQt6.QtWidgets import QButtonGroup as _QButtonGroup
    from PyQt6.QtWidgets import QGridLayout as _QGrid

    from assistant.calendar_ui.mic_meter import MicStyleTile as _MicStyleTile
    mic_visual_combo.setVisible(False)
    mic_tiles = QWidget()
    mic_tiles_grid = _QGrid(mic_tiles)
    mic_tiles_grid.setContentsMargins(0, 0, 0, 0)
    mic_tiles_grid.setSpacing(8)
    mic_tile_group = _QButtonGroup(mic_tiles)
    mic_tile_group.setExclusive(True)
    for _i, (_mode, _label) in enumerate(_MIC_STYLES):
        _btn = QPushButton()
        _btn.setObjectName(f"mic_style_{_mode}")
        _btn.setCheckable(True)
        _btn.setChecked(_mode == mic_visual_combo.currentData())
        _btn.setAccessibleName(_label)
        _btn.setFixedSize(170, 132)
        _btn.setStyleSheet(
            "QPushButton { border: 1px solid rgba(128,128,128,0.35); border-radius: 12px; }"
            f"QPushButton:checked {{ border: 2px solid {_styles.get_accent()}; }}")
        _col = QVBoxLayout(_btn)
        _col.setContentsMargins(10, 6, 10, 6)
        _col.addWidget(_MicStyleTile(_mode), alignment=Qt.AlignmentFlag.AlignHCenter)
        _name = QLabel(_label)
        _name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        _col.addWidget(_name)
        _btn.clicked.connect(lambda _c=False, m=_mode: mic_visual_combo.setCurrentIndex(
            mic_visual_combo.findData(m)))
        mic_tile_group.addButton(_btn)
        mic_tiles_grid.addWidget(_btn, _i // 2, _i % 2)
    mic_tiles_note = QLabel("This Mac's choice — your phone has its own.")
    mic_tiles_note.setStyleSheet(f"color: {GRAY_TEXT}; font-size: 11px;")
    mic_tiles_grid.addWidget(mic_tiles_note, 2, 0, 1, 2)
    mic_tiles_grid.addWidget(mic_visual_combo, 3, 0)      # hidden: the saved value
    mic_visual_combo.setVisible(False)
    phrase_form.addRow("While listening:", mic_tiles)

    stop_phrases_edit = QLineEdit()
    stop_phrases_edit.setPlaceholderText("e.g. finish, that's all, stop recording")
    stop_phrases_edit.setText(", ".join(self._config.audio.stop_phrases or []))
    stop_phrases_edit.setToolTip("Extra words that stop the mic, on top of the built-in ones")
    phrase_form.addRow("Stop phrases:", stop_phrases_edit)

    sep_edit = QLineEdit()
    sep_edit.setPlaceholderText('e.g. "next event" — blank to disable')
    sep_edit.setText(self._config.audio.event_separator or "")
    sep_edit.setToolTip('Say: "meeting at 10am next event lunch at noon"')
    phrase_form.addRow("Event separator:", sep_edit)

    keywords_edit = QLineEdit()
    keywords_edit.setPlaceholderText("e.g. meeting, appointment, activity")
    keywords_edit.setText(", ".join(self._config.nlu.event_keywords or []))
    keywords_edit.setToolTip("Create instantly with this as a placeholder title, then let the LLM improve it")
    phrase_form.addRow("Event keywords:", keywords_edit)
    voice.addLayout(phrase_form)

    # ── Assistant ─────────────────────────────────────────────────
    # Easter egg (DEVQA Q75): its settings are the helper's own window — the
    # same controls as the phone's, drawn by the same code — so this page is
    # the door to it.
    egg = section("Easter egg")
    egg.addWidget(hint("Say a magic word — “dragon”, “dog”, “fireworks”, “sukkah” — and its "
                       "picture plays across the screen, wherever you say or type it. A command that names one still "
                       "runs; a magic word on its own isn't sent."))
    _egg_row = QHBoxLayout()
    _egg_demo = QPushButton("Play a demo")
    _egg_demo.setObjectName("magic_words_demo")

    def _egg(fn):
        def run():
            from assistant import magic_words
            magic_words.start()
            fn(magic_words)
        return run

    if sys.platform == "darwin":
        _egg_open = QPushButton("Magic words settings…")
        _egg_open.setObjectName("magic_words_settings")
        _egg_open.clicked.connect(lambda: _egg(lambda m: m.open_settings())())
    else:                                            # their pictures and motions are set on the phone and the Mac
        from assistant import magic_words as _magic
        _egg_open = QCheckBox("Play them on this computer")
        _egg_open.setObjectName("magic_words_on")
        _egg_open.setChecked(_magic.on_here())
        _egg_open.toggled.connect(_magic.switch_here)
    _egg_demo.clicked.connect(lambda: _egg(lambda m: m.demo())())
    _egg_row.addWidget(_egg_open)
    _egg_row.addWidget(_egg_demo)
    _egg_row.addStretch(1)
    egg.addLayout(_egg_row)

    # Emoji in titles (TASKS 51) — the same setting here and under Assistant,
    # kept in step: Gil asked for it in both places.
    _emoji_now = int(getattr(getattr(self._config, "title_emoji", None), "count", 0) or 0)
    emoji_combos: list[QComboBox] = []

    def _emoji_combo(name: str) -> QComboBox:
        cb = QComboBox()
        cb.setObjectName(name)
        for label, n in (("None", 0), ("One", 1), ("Two", 2)):
            cb.addItem(label, n)
        cb.setCurrentIndex(cb.findData(_emoji_now))
        cb.setToolTip("An event or to-do whose title clearly names something gets its\n"
                      "icon drawn beside it — a dog for “walk my dog”, a heart for “date\n"
                      "with Noa”. A word with two meanings only gets one in the right one:\n"
                      "“due date” stays plain. The title itself stays words.")

        def follow(_i, me=cb):
            for other in emoji_combos:
                if other is not me and other.currentData() != me.currentData():
                    other.blockSignals(True)
                    other.setCurrentIndex(other.findData(me.currentData()))
                    other.blockSignals(False)
        cb.currentIndexChanged.connect(follow)
        emoji_combos.append(cb)
        return cb

    # Which KINDS get one (Gil, 2026-10-01) — one state behind both pages'
    # "Which kinds…" buttons, saved with everything else.
    from assistant.engine.label.title_icons import GROUPS as _EMOJI_GROUPS
    _te_cfg = getattr(self._config, "title_emoji", None)
    emoji_groups = {g: bool(getattr(_te_cfg, g, True)) for g in _EMOJI_GROUPS}

    def _emoji_kinds(name: str) -> QPushButton:
        btn = QPushButton("Which kinds…")
        btn.setObjectName(name)
        btn.setToolTip("Choose which kinds of words get an icon — "
                       "animals, food, travel…")

        def open_kinds():
            from PyQt6.QtWidgets import QDialog, QDialogButtonBox
            d = QDialog(btn.window())
            d.setObjectName("title_emoji_kinds_dialog")
            d.setWindowTitle("Icons beside titles — which kinds")
            lay = QVBoxLayout(d)
            lay.addWidget(QLabel("Draw an icon for these kinds of words:"))
            boxes = {}
            from assistant.engine.label.title_icons import GROUP_ICONS as _GI
            for g, label in _EMOJI_GROUPS.items():
                cb = QCheckBox(label)
                cb.setIcon(icons.icon(_GI[g], None, 16))
                cb.setObjectName(f"title_emoji_kind_{g}")
                cb.setChecked(emoji_groups[g])
                lay.addWidget(cb)
                boxes[g] = cb
            bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                  | QDialogButtonBox.StandardButton.Cancel)
            bb.accepted.connect(d.accept)
            bb.rejected.connect(d.reject)
            lay.addWidget(bb)
            if d.exec():
                for g, cb in boxes.items():
                    emoji_groups[g] = cb.isChecked()
        btn.clicked.connect(lambda: open_kinds())
        return btn

    _emoji_egg_row = QHBoxLayout()
    _emoji_egg_row.addWidget(QLabel("Icons beside titles:"))
    _emoji_egg_row.addWidget(_emoji_combo("title_emoji_egg"))
    _emoji_egg_row.addWidget(_emoji_kinds("title_emoji_kinds_egg"))
    _emoji_egg_row.addStretch(1)
    egg.addLayout(_emoji_egg_row)

    assistant = section("Assistant")
    # The switch (Gil, 2026-09-29): off, no command reaches the engine — from
    # this Mac or the phone — and the mics stay shut. The calendar still works.
    assistant_on_cb = QCheckBox("Assistant on — voice and typed commands")
    assistant_on_cb.setObjectName("assistant_on")
    assistant_on_cb.setChecked(bool(getattr(getattr(self._config, "engine", None), "enabled", True)))
    assistant_on_cb.setToolTip("Off: nothing you say or type is acted on — here or on your\n"
                               "phone — until it is switched back on. The mics are shut; the\n"
                               "calendar and to-dos work as usual.")
    assistant.addWidget(assistant_on_cb)
    assistant.addWidget(hint("Off: nothing you say or type is acted on, here or on your phone, "
                             "until you switch it back on. Your calendar and to-dos work as usual."))
    _emoji_row = QHBoxLayout()
    _emoji_row.addWidget(QLabel("Icons beside titles:"))
    _emoji_row.addWidget(_emoji_combo("title_emoji"))
    _emoji_row.addWidget(_emoji_kinds("title_emoji_kinds"))
    _emoji_row.addStretch(1)
    assistant.addLayout(_emoji_row)
    auto_cb = QCheckBox("Auto-approve actions (no confirmations)")
    # config.confirmation_level is the source of truth, not the pipeline.
    # Pipeline._confirmer was deleted in e3ea4f6 ("Delete the Mac's dead half")
    # when parse+execute moved into the API process — reading it here raised
    # AttributeError inside the toolbar button's slot, and PyQt6 turns an
    # unhandled exception in a slot into qFatal(), so the whole calendar app
    # aborted (SIGABRT) the moment Settings was opened. It stayed green because
    # both settings test doubles had invented a `_confirmer` the real object
    # has not had for months.
    auto_cb.setChecked(int(getattr(self._config, "confirmation_level", 0) or 0) == 0)
    assistant.addWidget(auto_cb)

    thinking_cb = QCheckBox("Show assistant thinking (floating step-by-step HUD)")
    thinking_cb.setToolTip("A small card that floats over any app and shows each step the\n"
                           "assistant takes on a command — from this Mac or your phone — and\n"
                           "keeps a History of them. Show it again from the calendar icon in\n"
                           "the menu bar.")
    thinking_cb.setToolTip(
        "A timeline of what the assistant heard, parsed and did.\n"
        "It is its own always-on-top window, so it shows commands you gave\n"
        "from your phone while you were in another app.")
    thinking_cb.setChecked(getattr(self._config.ui, "show_thinking", True))
    assistant.addWidget(thinking_cb)

    thinking_row = QHBoxLayout()
    thinking_row.addSpacing(20)
    thinking_row.addWidget(QLabel("Park it in the"))
    thinking_corner_combo = QComboBox()
    for _label, _value in (("bottom right", "bottom-right"), ("bottom left", "bottom-left"),
                           ("top right", "top-right"), ("top left", "top-left")):
        thinking_corner_combo.addItem(_label, _value)
    _idx = thinking_corner_combo.findData(
        getattr(self._config.ui, "thinking_corner", "bottom-right"))
    thinking_corner_combo.setCurrentIndex(_idx if _idx >= 0 else 0)
    thinking_row.addWidget(thinking_corner_combo)
    thinking_row.addWidget(QLabel("of the screen"))
    thinking_row.addStretch(1)
    assistant.addLayout(thinking_row)

    # It fades away this long after a command (0 = stays until closed), so it
    # stops cluttering the screen (Gil, 2026-10-29).
    thinking_hide_row = QHBoxLayout()
    thinking_hide_row.addSpacing(20)
    thinking_hide_row.addWidget(QLabel("Fade it away"))
    # A float box over the HUD's whole range, so opening and saving Settings
    # never rewrites a hand-set value (2.5 s, 300 s) to what an int box holds.
    from PyQt6.QtWidgets import QDoubleSpinBox

    from assistant.config import THINKING_HIDE_MAX_SEC
    thinking_hide_spin = QDoubleSpinBox()
    thinking_hide_spin.setObjectName("thinking_hide_spin")
    thinking_hide_spin.setDecimals(1)
    thinking_hide_spin.setRange(0, THINKING_HIDE_MAX_SEC)
    thinking_hide_spin.setSuffix(" s")
    thinking_hide_spin.setSpecialValueText("never")
    try:
        thinking_hide_spin.setValue(float(getattr(self._config.ui, "thinking_hide_after_sec", 6)))
    except (TypeError, ValueError):
        thinking_hide_spin.setValue(6)
    thinking_hide_spin.setToolTip(
        "How long the card stays after a command finishes. It stays while\n"
        "the pointer is on it, and when the result needs you (an error, a\n"
        "word to fix, a question, a queued command, a Revert).")
    thinking_hide_row.addWidget(thinking_hide_spin)
    thinking_hide_row.addWidget(QLabel("after a command finishes"))
    thinking_hide_row.addStretch(1)
    assistant.addLayout(thinking_hide_row)

    def _thinking_toggled(on: bool) -> None:
        thinking_corner_combo.setEnabled(on)
        thinking_hide_spin.setEnabled(on)
    thinking_cb.toggled.connect(_thinking_toggled)
    _thinking_toggled(thinking_cb.isChecked())

    confirm_cb = QCheckBox("Check doubted words with me before acting")
    confirm_cb.setToolTip(
        "When the vocabulary isn't sure it heard a word right, show the\n"
        "transcription for a quick fix before anything is executed.\n"
        "Off: act on the best guess (you can still tap a word to fix it).")
    confirm_cb.setChecked(bool(getattr(getattr(self._config, "engine", None),
                                       "confirm_transcript", False)))
    assistant.addWidget(confirm_cb)

    vocab_btn = QPushButton(icons.icon("vocab"), "Vocabulary && Assistant Log…")
    vocab_btn.setToolTip("Teach the assistant names and words it mishears; review recent commands")
    vocab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def _open_vocab():
        from assistant.calendar_ui.vocab_dialog import VocabDialog
        VocabDialog(self, pipeline=self._pipeline).exec()
    vocab_btn.clicked.connect(_open_vocab)

    lexicon_btn = QPushButton(icons.icon("vocab"), "How I Say Things…")
    lexicon_btn.setObjectName("lexicon_btn")
    lexicon_btn.setToolTip(
        "The words the assistant recognises for shortening, naming and the\n"
        "rest — add the ones you use. Yours are added to what it already\n"
        "knows, never instead of them.")
    lexicon_btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def _open_lexicon():
        from assistant.calendar_ui.lexicon_dialog import LexiconDialog
        LexiconDialog(self, dark=self._dark).exec()
    lexicon_btn.clicked.connect(_open_lexicon)

    review_btn = QPushButton(icons.icon("thumbs_up"), "Review Commands…")
    review_btn.setToolTip("Say whether recent voice commands did the right thing — the assistant learns from it")
    review_btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def _open_review():
        from assistant.calendar_ui.review_dialog import ReviewDialog
        ReviewDialog(self, dark=self._dark).exec()
        _refresh_review_label()

    def _refresh_review_label():
        try:
            from assistant.calendar_ui.review_dialog import unreviewed
            n = len(unreviewed(limit=50))
        except Exception:
            n = 0
        review_btn.setText(f"Review Commands… ({n})" if n else "Review Commands…")

    review_btn.clicked.connect(_open_review)
    _refresh_review_label()

    colors_btn = QPushButton(icons.icon("corrected"), "Event Colours && Categories…")
    colors_btn.setToolTip("Categories, their colours and the keywords that pick them")
    colors_btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def _open_categories():
        from assistant.calendar_ui.categories_dialog import CategoriesDialog
        if CategoriesDialog(self, dark=self._dark).exec():
            self.refresh_calendar()
    colors_btn.clicked.connect(_open_categories)

    tips_btn = QPushButton(icons.icon("question"), "How to Talk to Me…")
    tips_btn.setToolTip("A few short tips on phrasing voice commands so they land right the first time")
    tips_btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def _open_tips():
        from assistant.calendar_ui.tips_dialog import TipsDialog
        TipsDialog(self).exec()
    tips_btn.clicked.connect(_open_tips)

    for btn in (vocab_btn, lexicon_btn, review_btn, colors_btn, tips_btn):
        assistant.addWidget(btn)

    # ── Connected Calendars ───────────────────────────────────────
    # Google / Outlook two-way and the read-only ICS links. The phone has the
    # same section; both only start a sign-in and show status — the brain
    # holds the tokens and runs the sync (assistant/calendar_sync/).
    calendars = section("Connected Calendars")
    calendars.addWidget(hint(
        "Keep Google or Outlook in step with this calendar automatically. "
        "Each needs a one-time free client registration — “Set-up steps…” "
        "walks through it."))
    from assistant.calendar_ui.connected_calendars import ConnectedCalendarsSection
    calendars.addWidget(ConnectedCalendarsSection(
        dialog, self._config, toast=self.show_toast,
        on_links=getattr(self, "_on_connected_calendars", None),
        on_synced=self.refresh_calendar))

    # Which computers run the model, and the server's log (DEVQA Q70) — the
    # same panel as the menu-bar app's "Servers & logs".
    server = section("Server")
    server.addWidget(hint(
        "This computer is the primary — the brain. Other computers can lend it their "
        "model: open MACalendar Server on them and choose “A model helper”."))
    from assistant.calendar_ui.device_name_row import DeviceNameRow
    server.addWidget(hint("This computer's name, as the phone and History show it:"))
    dialog.device_name_row = DeviceNameRow(dialog)
    server.addWidget(dialog.device_name_row)
    from assistant.host.servers_panel import ServersPanel
    server.addWidget(ServersPanel(
        dialog, port=getattr(getattr(self._config, "api", None), "port", 8080)))
    # Keeping the phone app installed (TASKS 66): the same controls on the Mac
    # and the PC; the PC's API asks the Mac that runs it.
    server.addWidget(hint("Keep the iPhone app installed:"))
    from assistant.host.autoreload_panel import AutoreloadPanel
    dialog.autoreload_panel = AutoreloadPanel(
        dialog, port=getattr(getattr(self._config, "api", None), "port", 8080))
    server.addWidget(dialog.autoreload_panel)
    # Each device updates itself when its checks pass; the PC controls them
    # all (Gil, 2026-12-19). On a Mac the panel says to open it on the PC.
    server.addWidget(hint("Automatic updates:"))
    from assistant.host.auto_update_panel import AutoUpdatePanel
    dialog.auto_update_panel = AutoUpdatePanel(
        dialog, port=getattr(getattr(self._config, "api", None), "port", 8080))
    server.addWidget(dialog.auto_update_panel)

    # Which graphics card each model runs on (assistant/gpu/; Gil, 2026-12-15).
    gpu = section("GPU")
    gpu.addWidget(hint(
        "Choose which graphics card each model uses, keep them off the cards, or let "
        "the app decide. The default leaves everything to Ollama, as before."))
    from assistant.calendar_ui.gpu_panel import GpuPanel
    dialog.gpu_panel = GpuPanel(
        dialog, port=getattr(getattr(self._config, "api", None), "port", 8080))
    gpu.addWidget(dialog.gpu_panel)

    _build_sidebar()
    # ⓘ beside every setting that explains itself (Gil, 2026-09-29: "add info
    # tooltip for non trivial features") — the text is each control's own
    # tooltip, so the two can never disagree.
    from assistant.calendar_ui.info_tip import attach as _attach_info
    _attach_info(pages)
    # Test & Save
    btn_layout = QHBoxLayout()
    test_btn = QPushButton("Test Audio")
    def run_test():
        if mute_cb.isChecked():
            self.show_toast("Muted. Uncheck to test.")
            return
        from assistant.config import TTSConfig
        from assistant.tts import speaker as _speaker
        if not _speaker.available():
            self.show_toast("This computer has no voice for replies; they show on screen.")
            return
        _speaker.Speaker(TTSConfig(mute=False, voice=voice_combo.currentText(),
                                   rate=speed_spin.value())).speak("Hello, I am ready.")
    test_btn.clicked.connect(run_test)
    btn_layout.addWidget(test_btn)

    save_btn = QPushButton("Save Config")
    save_btn.setDefault(True)
    # Held on the dialog: a test that found it by walking findChildren() met an
    # intermittent segfault on Linux CI (TASKS 53) — a stale wrapper for a
    # Qt-owned widget, read mid-walk. A direct reference walks nothing.
    dialog.save_button = save_btn
    dialog.hours_from_combo, dialog.hours_to_combo = hours_from_combo, hours_to_combo

    def _jewish_shown(on: bool) -> None:
        jewish_parts.setVisible(on)
        for w in (by_name_boxes["jewish"], notif_observance_cb, teach_btn, teach_note,
                  colour_buttons["jewish"], colour_labels["jewish"]):
            w.setVisible(on)
        for key in ("jewish_holidays_shown", "jewish_weekly_extras"):
            head = dialog.findChild(QToolButton, f"subfold_{key}")
            head.setVisible(on)
            dialog.findChild(QWidget, f"subfold_body_{key}").setVisible(on and head.isChecked())

    def _jewish_all(on: bool) -> None:
        """The Jewish features switch: every part of it at once."""
        _jewish_shown(on)
        hebrew_mode_combo.setCurrentIndex(hebrew_mode_combo.findData("both" if on else "english"))
        for cb in (hebrew_holidays_cb, shabbat_lines_cb, tint_days_cb, observance_cb,
                   by_name_boxes["jewish"], notif_observance_cb):
            cb.setChecked(on)
        for k in ("parasha", "omer", "rosh_chodesh"):
            if k in extras_boxes:
                extras_boxes[k].setChecked(on)
        emoji_groups["jewish"] = on
    jewish_cb.toggled.connect(_jewish_all)
    _jewish_shown(jewish_cb.isChecked())

    def _checked_days() -> list:
        """The ticked days, Sunday first; none ticked means all seven — an
        empty week is never what someone meant."""
        days = [d for d, cb in week_day_boxes.items() if cb.isChecked()]
        return days or list(week_day_boxes)

    def _checked_hours() -> tuple:
        """The two boxes as (first, last); "to" at or before "from" means the
        whole day rather than an empty view."""
        a, b = hours_from_combo.currentData(), hours_to_combo.currentData()
        return (a, b) if b > a else (0, 24)

    def save_config():
        # Only if this pipeline still has one — see the note by auto_cb above.
        _confirmer = getattr(self._pipeline, "_confirmer", None)
        if _confirmer is not None:
            _confirmer.level = 0 if auto_cb.isChecked() else 1
        self._pipeline._tts.mute = mute_cb.isChecked()
        self._pipeline._tts.rate = speed_spin.value()
        self._pipeline._tts.voice = voice_combo.currentText()
        # Parse event keywords and stop phrases from text fields
        raw_keywords = [k.strip() for k in keywords_edit.text().split(",") if k.strip()]
        self._config.nlu.event_keywords = raw_keywords
        raw_phrases = [p.strip() for p in stop_phrases_edit.text().split(",") if p.strip()]
        self._config.audio.stop_phrases = raw_phrases
        self._config.audio.event_separator = sep_edit.text().strip()
        self._config.hebrew_calendar.display_mode = hebrew_mode_combo.currentData()
        self._config.hebrew_calendar.show_holidays = hebrew_holidays_cb.isChecked()
        if todo_cfg is not None:
            todo_cfg.second_tag = second_tag_cb.isChecked()
            todo_cfg.second_tag_threshold = second_tag_spin.value() / 100
        self._config.hebrew_calendar.israel_holidays = hebrew_israel_cb.isChecked()
        self._config.hebrew_calendar.show_shabbat_times = shabbat_lines_cb.isChecked()
        self._config.hebrew_calendar.tint_days = tint_days_cb.isChecked()
        self._config.hebrew_calendar.day_colors = _day_colour_overrides()
        # Persist — one section-scoped, comment-preserving write
        # (assistant/config_store). Each setting names its section, so a
        # `rate:` under tts can never clobber a rate elsewhere, and keys
        # missing from an older config are inserted instead of dropped.
        # Default = absent from the map; Muted / a lead land in it as 0 / n.
        cat_leads = {name: int(combo.currentData())
                     for name, combo in cat_lead_combos.items()
                     if combo.currentData() is not None}
        try:
            from assistant.config import JEWISH_OFF
            from assistant.config_store import set_values
            values = {
                "": {"confirmation_level": 0 if auto_cb.isChecked() else 1,
                     "theme": theme_combo.currentText().lower()},
                "tts": {"mute": mute_cb.isChecked(),
                        "voice": voice_combo.currentText(),
                        "rate": speed_spin.value()},
                "ui": {"start_view": start_view_combo.currentData(),
                       "mic_visual": mic_visual_combo.currentData(),
                       "overlap_layout": overlap_combo.currentData(),
                       "hours_from": _checked_hours()[0],
                       "hours_to": _checked_hours()[1],
                       "week_starts": week_starts_combo.currentData(),
                       "clock": clock_combo.currentData(),
                       "timezone": zone_combo.currentData(),
                       "week_days": _checked_days(),
                       "hour_height": hour_height_combo.currentData(),
                       "show_week_numbers": week_numbers_cb.isChecked(),
                       "font_month": month_spin.value(),
                       "font_week": week_spin.value(),
                       "font_day": day_spin.value(),
                       "font_tasks": tasks_spin.value(),
                       "font_coursework": coursework_spin.value(),
                       "compact_ui": compact_cb.isChecked(),
                       "accent_color": accent_state["hex"],
                       "front_tabs": _front_tabs(),
                       "show_coursework": _tab_shown("coursework"),
                       "show_workout": _tab_shown("workout"),
                       "show_timer": _tab_shown("timer"),
                       "show_thinking": thinking_cb.isChecked(),
                       "thinking_corner": thinking_corner_combo.currentData(),
                       "thinking_hide_after_sec": thinking_hide_spin.value()},
                "audio": {"review_before_send": review_cb.isChecked(),
                          "review_seconds": review_spin.value(),
                          "stop_phrases": raw_phrases,
                          "event_separator": sep_edit.text().strip()},
                "nlu": {"event_keywords": raw_keywords},
                "occasions": _occasions_values(),
                "engine": {"confirm_transcript": confirm_cb.isChecked(),
                           "enabled": assistant_on_cb.isChecked()},
                # Read by event_defaults in whichever process asks (the API
                # re-reads on the file's mtime), and by the New Event dialog.
                "todo": {"second_tag": second_tag_cb.isChecked(),
                         "second_tag_threshold": second_tag_spin.value() / 100},
                "events": {"event_length_minutes": event_length_spin.value(),
                           "chain_gap_minutes": chain_gap_spin.value(),
                           **{k: sp.value() for k, sp in series_spins.items()}},
                "hebrew_calendar": {"display_mode": hebrew_mode_combo.currentData(),
                                    "show_holidays": hebrew_holidays_cb.isChecked(),
                                    "israel_holidays": hebrew_israel_cb.isChecked(),
                                    "show_shabbat_times": shabbat_lines_cb.isChecked(),
                                    "tint_days": tint_days_cb.isChecked(),
                                    "day_colors": _day_colour_overrides()},
                # Read by observance.is_enabled() in the API process, which
                # loads config.yaml itself — nothing to apply in-memory here.
                "observance": {"enabled": observance_cb.isChecked()},
                "title_emoji": {"count": int(emoji_combos[0].currentData() or 0),
                                **emoji_groups},
                # Scalars here; `category_leads`, a mapping, goes through the
                # same writer in `_persist_category_leads` below (one call
                # since 2026-09-22, when config_store learned the dict case).
                "notifications": {
                    "enabled": notif_enabled_cb.isChecked(),
                    "default_lead_minutes": int(notif_lead_combo.currentData() or 0),
                    "respect_observance": notif_observance_cb.isChecked(),
                    "agenda_card": notif_agenda_cb.isChecked(),
                    **{k: cb.isChecked() for k, cb in notif_shared_cbs.items()},
                    "speak": notif_speak_cb.isChecked(),
                    # No widget for sound yet — round-trip the config value.
                    "sound": bool(getattr(notif_cfg, "sound", True)),
                },
            }
            if not jewish_cb.isChecked():        # the parts keep their own lines, for when it comes back
                for sec, off in JEWISH_OFF.items():
                    values[sec] = {k: v for k, v in values.get(sec, {}).items() if k not in off}
                values["occasions"].pop("by_name")
            values["hebrew_calendar"]["enabled"] = jewish_cb.isChecked()
            ok = set_values({sec: v for sec, v in values.items() if v})
            if ok:
                # Only when the days were edited here, so opening and saving
                # never writes back over days the phone changed meanwhile.
                if ov_state != ov_loaded:
                    try:
                        _ob.set_day_overrides(ov_state)
                    except (OSError, ValueError) as e:
                        QMessageBox.warning(self, "Days not saved",
                                            f"Could not save the days you changed: {e}")
                _persist_category_leads(cat_leads)
                if notif_cfg is not None:
                    _apply(notif_cfg, "enabled", notif_enabled_cb.isChecked())
                    _apply(notif_cfg, "default_lead_minutes",
                           int(notif_lead_combo.currentData() or 0))
                    _apply(notif_cfg, "respect_observance",
                           notif_observance_cb.isChecked())
                    _apply(notif_cfg, "agenda_card", notif_agenda_cb.isChecked())
                    for _key, _cb in notif_shared_cbs.items():
                        _apply(notif_cfg, _key, _cb.isChecked())
                    _apply(notif_cfg, "speak", notif_speak_cb.isChecked())
                    _apply(notif_cfg, "category_leads", cat_leads)
                if events_cfg is not None:
                    _apply(events_cfg, "event_length_minutes", event_length_spin.value())
                    _apply(events_cfg, "chain_gap_minutes", chain_gap_spin.value())
                    for _key, _spin in series_spins.items():
                        _apply(events_cfg, _key, _spin.value())

                # Apply changes immediately
                self._config.confirmation_level = 0 if auto_cb.isChecked() else 1
                self._config.ui.start_view = start_view_combo.currentData()
                self._config.ui.mic_visual = mic_visual_combo.currentData()
                self._config.ui.overlap_layout = overlap_combo.currentData()
                self._config.ui.hours_from, self._config.ui.hours_to = _checked_hours()
                _occ_cfg = getattr(self._config, "occasions", None)
                for _k, _v in _occasions_values().items():
                    _apply(_occ_cfg, _k, _v)
                for _k, _v in (("week_starts", week_starts_combo.currentData()),
                               ("clock", clock_combo.currentData()),
                               ("week_days", _checked_days()),
                               ("hour_height", hour_height_combo.currentData()),
                               ("show_week_numbers", week_numbers_cb.isChecked())):
                    _apply(self._config.ui, _k, _v)
                if hasattr(self, "_apply_view_prefs"):
                    self._apply_view_prefs()
                _apply(getattr(self._config, "engine", None), "enabled", assistant_on_cb.isChecked())
                _apply(getattr(self._config, "title_emoji", None), "count",
                       int(emoji_combos[0].currentData() or 0))
                for _g, _on in emoji_groups.items():
                    _apply(getattr(self._config, "title_emoji", None), _g, _on)
                if hasattr(self, "_apply_assistant_switch"):
                    self._apply_assistant_switch(assistant_on_cb.isChecked())
                if hasattr(self, "_apply_visible_hours"):
                    self._apply_visible_hours()
                self._config.ui.font_month = month_spin.value()
                self._config.ui.font_week = week_spin.value()
                self._config.ui.font_day = day_spin.value()
                self._config.ui.font_tasks = tasks_spin.value()
                self._config.ui.font_coursework = coursework_spin.value()
                self._config.ui.compact_ui = compact_cb.isChecked()
                self._config.ui.accent_color = accent_state["hex"]
                self._config.ui.front_tabs = _front_tabs()
                self._config.ui.show_coursework = _tab_shown("coursework")
                self._config.ui.show_workout = _tab_shown("workout")
                self._config.ui.show_timer = _tab_shown("timer")
                # The HUD is a separate process; it notices config.yaml
                # changing and re-reads these itself.
                self._config.ui.show_thinking = thinking_cb.isChecked()
                self._config.ui.thinking_corner = thinking_corner_combo.currentData()
                self._config.audio.review_before_send = review_cb.isChecked()
                self._config.audio.review_seconds = review_spin.value()
                _mac = str(mac_swatch.property("hex") or "")
                if _mac != _feature_settings.mac_colour():
                    # the default is saved as nothing, so a later default can change it
                    _feature_settings.set_mac_colour("" if _mac == _feature_settings.DEFAULT_MAC_COLOUR else _mac)
                    if hasattr(self, "_restyle_view_buttons"):
                        self._restyle_view_buttons()
                for _mode, _cb in tab_boxes.items():
                    _visible = _cb.isChecked()
                    _feature_registry.get(_mode).set_visible(_visible)
                    _btn = getattr(self, f"_view_btn_{_mode}", None)
                    if _btn is not None:
                        _btn.setVisible(_visible)
                    if not _visible and self._view_mode == _mode:
                        self._set_view("month")
                for _name, (_cb, _was) in custom_boxes.items():
                    if _cb.isChecked() != _was:
                        try:
                            _custom.set_visible(_name, _cb.isChecked())
                        except Exception:              # noqa: BLE001 - the hub away: say so, keep the rest
                            logger.warning("tab %s could not be switched: the assistant is away", _name)
                            self.show_toast("Couldn't switch that tab: the assistant is away.")
                        if not _cb.isChecked() and self._view_mode == _name:
                            self._set_view("month")
                if hasattr(self, "_arrange_nav"):
                    self._arrange_nav()
                _styles.set_accent(accent_state["hex"])
                self._apply_ui_config()
                self._apply_theme(self._dark)

        except Exception as e:
            # The YAML write happens FIRST and has its own `ok`; everything after
            # it only updates the objects already in memory. So this message has
            # to say which half failed, or a successful save reads as a lost one
            # — which is exactly what Gil saw (2026-09-18): config.yaml had been
            # written correctly and the dialog said "Could not save config.yaml".
            QMessageBox.critical(
                self, "Error Saving",
                f"config.yaml was written, but applying the settings to the "
                f"running app failed: {e}\n\nRestart the calendar to pick them "
                f"up." if ok else f"Could not save config.yaml: {e}")

        self.show_toast("Settings applied!")
        self.refresh_calendar()
        dialog.accept()

    save_btn.clicked.connect(save_config)
    btn_layout.addWidget(save_btn)
    btn_layout.setContentsMargins(18, 10, 18, 14)
    outer.addLayout(btn_layout)

    if ON_OPEN is not None:
        hook = ON_OPEN
        QTimer.singleShot(0, lambda: hook(dialog))
    dialog.exec()


# ------------------------------------------------------------------
# category_leads persistence
# ------------------------------------------------------------------

def _persist_category_leads(leads: dict[str, int], path: str | None = None) -> bool:
    """`notifications.category_leads`, written by the ordinary config writer.

    Until 2026-09-22 this file carried its own YAML writer for the mapping
    because `config_store._literal` had no dict case (a dict came out as a
    quoted Python repr, which YAML read back as a string). The writer learned
    the flow mapping and how to consume a block mapping's child lines, so this
    is one call now. 0 mutes the category outright; an absent name follows the
    default lead."""
    from assistant import config_store
    kwargs = {"path": path} if path else {}
    return config_store.set_values(
        {"notifications": {"category_leads": {str(k): int(v) for k, v in leads.items()}}}, **kwargs)


# ------------------------------------------------------------------
# ICS / macOS Calendar import
# ------------------------------------------------------------------

