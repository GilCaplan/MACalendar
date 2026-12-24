"""Assistant "thinking" panel (Mac) — the desktop twin of the iOS timeline.

The iPhone renders each pipeline stage (STT → vocab → rule/LLM → validate →
execute → verify) as a timeline with icons, per-stage timings and a result
card. The Mac used to surface the same run as a single emoji on the mic
button plus a 3-second toast, so there was no way to see *why* it did what
it did. This renders the identical trace, in the app's own "moody dev-tool"
language: a card that fills in live while a command runs.

The widget itself is just the card. It used to live inside the calendar
window; it is now the whole content of `assistant.thinking_hud`, a separate
always-on-top app, so a command spoken from the phone while you are in another
application is still visible — and still visible with the calendar closed. The
HUD feeds it from `assistant.trace_bus`.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import logging
import time as _time

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from assistant import trace as _trace
from assistant.calendar_ui import icons
from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.command_graph import CommandGraphView, build_graph
from assistant.calendar_ui.scrollbars import own_scrollbars

PANEL_WIDTH = 400
PANEL_HEIGHT = 440

# How many widgets from finished commands to keep behind the current one. Each
# is a live Qt widget, and roughly seven make up one command, so this is about
# the last dozen commands — far more than anyone scrolls back through.
MAX_HISTORY_WIDGETS = 90

# How many past commands the History list offers. The bus keeps more; this is
# about how long the list takes to build and how far anyone actually scrolls.
HISTORY_LIMIT = 200

# stage -> icon file in calendar_ui/icons (same names the iOS AssistantIcon uses)
_STAGE_ICONS = {
    "stt": "heard", "vocab": "vocab", "rule": "rule", "memory": "memory",
    "llm": "llm", "validate": "validate", "execute": "execute",
    "verify": "verify", "done": "done", "error": "error",
}

logger = logging.getLogger(__name__)


def _fmt_ms(ms: int) -> str:
    """Always seconds. Two decimals under a second so a fast step still reads
    as a duration rather than flattening to "0.0 s"; one decimal above, where
    a hundredth is noise."""
    secs = ms / 1000
    # Branch on the rounded value, or 999 ms prints "1.00 s" while 1000 ms
    # prints "1.0 s" right next to it.
    return f"{secs:.2f} s" if round(secs, 2) < 1 else f"{secs:.1f} s"




# What the producers call themselves → what to call it on screen. The API
# server publishes `Trace.source`, which is "ios"; the calendar window used to
# hardcode "iPhone" on its way past, and nothing did once the HUD started
# reading the source off the bus itself.
_SOURCE_LABELS = {"watch": "Apple Watch", "watchos": "Apple Watch"}


def _source_label(source: str) -> str:
    """The name a run's `source` is shown as. The desktop category is THIS
    machine by its own name — a Linux hub was shown as "Mac" (TASKS item 62)."""
    from assistant import device_identity
    return _SOURCE_LABELS.get((source or "").strip().lower()) or device_identity.label(source)


def _spoken_here(source: str) -> bool:
    """A run from THIS machine's own desktop client — the one you are sitting
    at, so the card needs no "from your …". It used to compare the label with
    "Mac", which stopped meaning anything once the label became the machine's
    own name (TASKS item 62)."""
    return (source or "").strip().lower() in ("", "mac", "macos", "desktop", "laptop")


def _scroll_area() -> QScrollArea:
    """A scroll area whose scrollbars PyQt can track; see `scrollbars`."""
    return own_scrollbars(QScrollArea())



def _retry_on(server: str, pending_id: int) -> None:
    """Retry a command parked on the hub, on the hub, off the UI thread."""
    import threading

    def _post() -> None:
        try:
            import requests

            from assistant.config import load_config
            key = getattr(load_config().sync, "api_key", "") or ""
            requests.post(f"{server}/pending/{pending_id}/retry",
                          headers={"X-API-Key": key} if key else {}, timeout=(3, 60))
        except Exception:  # noqa: BLE001 — the card stays; the hub keeps the command parked
            logger.warning("Retry of parked command %s on %s failed", pending_id, server, exc_info=True)
    threading.Thread(target=_post, daemon=True, name="retry-on-hub").start()

class _Theme:
    """Resolved colors for one theme pass — passed down to every child."""

    def __init__(self, dark: bool) -> None:
        s = _styles
        self.dark = dark
        self.bg = s.D_GRAY_BG if dark else s.WHITE
        self.surface = s.D_GRAY_LIGHT if dark else s.GRAY_LIGHT
        self.border = s.D_GRAY_BORDER if dark else s.GRAY_BORDER
        self.text = s.D_GRAY_DARK if dark else s.GRAY_DARK
        self.text2 = s.D_GRAY_TEXT if dark else s.GRAY_TEXT
        self.accent = s.get_accent()
        self.on_accent = s.on_color(self.accent)
        self.destructive = s.DESTRUCTIVE_DARK if dark else s.DESTRUCTIVE
        self.purple = "#a78bfa" if dark else "#7c58b0"
        self.green = "#3ecf7f" if dark else "#2fae5c"
        self.orange = "#f0a35e" if dark else "#b84e0e"

    def stage_color(self, stage: str, ok: bool) -> str:
        # Red is reserved for something FATAL — the error stage. A step that
        # merely "didn't fully succeed" (the cross-check finding a gap, a
        # held-back item, a loop-back) is the system reviewing itself, not a
        # failure: that reads amber, not alarm-red.
        if stage == "error":
            return self.destructive
        if not ok:
            return self.orange
        return {"rule": self.accent, "llm": self.purple,
                "done": self.green, "verify": self.orange}.get(stage, self.text2)


# ------------------------------------------------------------------ layout

class FlowLayout(QLayout):
    """Left-to-right layout that wraps — for the tappable transcript words.

    Qt ships no wrapping layout; this is the standard minimal implementation
    (measure in `_do_layout`, place when not in test-only mode).
    """

    def __init__(self, parent=None, spacing: int = 5) -> None:
        super().__init__(parent)
        self._items: list = []
        self._space = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:      # noqa: N802 (Qt API)
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i):                  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):                  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):        # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:   # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:          # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:       # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, whole: QRect, test_only: bool) -> int:
        rect = whole.marginsRemoved(self.contentsMargins())
        x, y, line_height = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._space
            if next_x - self._space > rect.right() and line_height > 0:
                x = rect.x()
                y += line_height + self._space
                next_x = x + hint.width() + self._space
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - whole.y() + self.contentsMargins().bottom()


# ------------------------------------------------------------------ pieces

class _Spinner(QWidget):
    """Small rotating arc — shown while the run is still in flight."""

    def __init__(self, color: str, size: int = 14, parent=None) -> None:
        super().__init__(parent)
        self._color = color
        self._angle = 0
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(60)

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def set_running(self, running: bool) -> None:
        """Stop ticking when parked in a row that isn't the active one.

        A `_ChainRail` gives every slot its own spinner so no widget is ever
        reparented between rows; left on a free-running timer, a history of
        finished runs (each with its own rail, kept behind the current one)
        would mean dozens of spinners repainting 16 times a second for
        nothing on screen. Idle ones are simply not ticking.
        """
        if running and not self._timer.isActive():
            self._timer.start(60)
        elif not running and self._timer.isActive():
            self._timer.stop()

    def _tick(self) -> None:
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, _event) -> None:   # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self._color))
        pen.setWidthF(1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        r = self.rect().adjusted(2, 2, -2, -2)
        # Qt angles are 1/16th of a degree, counter-clockwise from 3 o'clock
        p.drawArc(r, -self._angle * 16, 270 * 16)
        p.end()


class _DetailLabel(QLabel):
    """Wrapped detail text, clamped to 3 lines until clicked (like iOS).

    The clamp is a `maximumHeight`, which on its own CLIPS: a four-line note
    simply stopped mid-sentence with nothing to say it had. Measured on a real
    command — the observance flags on "book gym tomorrow at 7" need 70px in a
    44px box — and in the card it reads as text running into the row below
    rather than as something you can open. So the text is ELIDED to what fits
    and ends in an ellipsis, which is the whole difference between "there is
    more here" and "this is broken".

    Kept as a height clamp plus elision rather than a plain `setMaximumHeight`
    on its own, because the full text still has to be there to expand to.
    """

    LINES = 3

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text, parent)
        self._full = text
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._expanded = False
        self._clamp()

    def _clamp_height(self) -> int:
        return int(self.fontMetrics().lineSpacing() * self.LINES) + 2

    def _fits(self, text: str, width: int) -> bool:
        """Does `text` wrap into the clamp at `width`?

        Measured with QFontMetrics rather than by setting the text and asking
        the widget — that would relayout on every probe of the binary search
        below, and re-enter this from `resizeEvent`.
        """
        rect = self.fontMetrics().boundingRect(
            0, 0, max(1, width), 0,
            int(Qt.TextFlag.TextWordWrap), text)
        return rect.height() <= self._clamp_height()

    def _elided(self, width: int) -> str:
        """The longest prefix of the full text that fits, plus an ellipsis.

        Binary search on the cut point: the alternative is laying the text out
        by hand with QTextLayout to find the third line's end, and this is a
        handful of cheap measurements on a string that is already short.
        """
        if self._fits(self._full, width):
            return self._full
        lo, hi = 0, len(self._full)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._fits(self._full[:mid].rstrip() + "…", width):
                lo = mid
            else:
                hi = mid - 1
        return self._full[:lo].rstrip() + "…"

    def _clamp(self) -> None:
        if self._expanded:
            self.setMaximumHeight(16777215)
            if self.text() != self._full:
                self.setText(self._full)
            self.setToolTip("")
            return
        self.setMaximumHeight(self._clamp_height())
        width = self.width()
        if width <= 1:
            return              # not laid out yet; resizeEvent does it
        shown = self._elided(width)
        if self.text() != shown:
            self.setText(shown)
        # The whole note on hover, so the clipped half is readable without
        # committing to expanding the row.
        self.setToolTip(self._full if shown != self._full else "")

    def resizeEvent(self, event) -> None:        # noqa: N802
        super().resizeEvent(event)
        self._clamp()

    def is_clipped(self) -> bool:
        """Showing less than it has — what a test should ask, rather than
        comparing pixel heights."""
        return self.text() != self._full

    def mousePressEvent(self, _event) -> None:   # noqa: N802
        self._expanded = not self._expanded
        self._clamp()
        self.updateGeometry()


class _StepRow(QWidget):
    """One timeline entry: badge + connector on the left, text on the right.

    The badge and the connector line are painted rather than laid out so the
    line always spans the row's real height, however far the detail text wraps.

    A step carrying `data["outcome"]` — an item that left the object stage
    without an object — also gets a worded chip beside its title. See
    `_OUTCOMES`.
    """

    BADGE = 28
    GUTTER = 40

    # The two non-object outcomes (`engine/fastrule/objects.py`), and the only
    # place the panel decides what they LOOK like. They are rendered apart on
    # purpose: one is a correct reading and one is an upstream defect, and a
    # card that draws them the same way tells the reader that "this wasn't
    # calendar work" and "this reached me broken" are the same event.
    #
    # Colour follows this file's standing rule — red is reserved for fatal.
    # "not calendar work" is the assistant behaving properly, so it is muted,
    # the same weight as a timing; "reached me damaged" is the system
    # reporting a defect on itself, which is the amber case.
    _OUTCOMES = {
        "not_an_ask": ("not calendar work", "text2"),
        "bad_item":   ("reached me damaged", "orange"),
        # A REFUSAL at the end of the loop (2026-09-22): the words never named
        # the thing, so nothing was written and the reply said so. Amber, like
        # the damaged case — the speaker has something to fix, and the panel
        # is where they see WHICH part.
        "held_back":  ("held back — names nothing", "orange"),
    }

    def __init__(self, step: dict, theme: _Theme, parent=None) -> None:
        super().__init__(parent)
        self._step = step
        self._theme = theme
        self._is_last = True

        lay = QVBoxLayout(self)
        # The bottom gap was 14px. Seven rows of a two-item command is 98px of
        # it — a quarter of the card's height spent on the space between
        # rows — and the painted connector line already separates them, so the
        # gap was doing the job twice. 8 still reads as separate steps.
        lay.setContentsMargins(self.GUTTER, 2, 4, 8)
        lay.setSpacing(2)

        head = QHBoxLayout()
        head.setSpacing(8)
        self._title = QLabel(step.get("title", ""))
        f = self._title.font()
        f.setPointSize(f.pointSize())
        f.setWeight(QFont.Weight.DemiBold)
        self._title.setFont(f)
        head.addWidget(self._title)

        # The outcome chip, if this step carries one. A LAID-OUT label beside
        # the title, not a glyph squeezed into a fixed box — the rail's
        # "skipped" clipped to "pp" for exactly that reason, and this text is
        # longer. It wraps to the row rather than truncating.
        self._outcome = None
        self._outcome_role = "text2"
        outcome = ((step.get("data") or {}).get("outcome") or "").strip()
        if outcome in self._OUTCOMES:
            text, self._outcome_role = self._OUTCOMES[outcome]
            self._outcome = QLabel(text)
            of = self._outcome.font()
            of.setPointSize(max(9, of.pointSize() - 2))
            of.setWeight(QFont.Weight.DemiBold)
            self._outcome.setFont(of)
            head.addWidget(self._outcome)

        head.addStretch(1)
        self._ms = QLabel(_fmt_ms(int(step.get("ms", 0))))
        mf = QFont()
        mf.setFamilies(["SF Mono", "Menlo", "Consolas", "monospace"])
        mf.setPointSize(max(9, self._ms.font().pointSize() - 2))
        self._ms.setFont(mf)
        head.addWidget(self._ms)
        lay.addLayout(head)

        detail = (step.get("detail") or "").strip()
        self._detail = _DetailLabel(detail) if detail else None
        if self._detail is not None:
            df = self._detail.font()
            df.setPointSize(max(9, df.pointSize() - 1))
            self._detail.setFont(df)
            lay.addWidget(self._detail)

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.apply_theme(theme)

    def set_last(self, is_last: bool) -> None:
        self._is_last = is_last
        self.update()

    def apply_theme(self, theme: _Theme) -> None:
        self._theme = theme
        ok = bool(self._step.get("ok", True))
        stage = self._step.get("stage", "")
        self._title.setStyleSheet(f"color: {theme.text};")
        self._ms.setStyleSheet(f"color: {theme.text2};")
        if self._outcome is not None:
            colour = {"text2": theme.text2, "orange": theme.orange}[self._outcome_role]
            self._outcome.setStyleSheet(
                f"color: {colour}; border: 1px solid {colour};"
                f" border-radius: {_styles.RADIUS_SM}px; padding: 0px 5px;")
        if self._detail is not None:
            # Fatal (error stage) reads red; a review-stage note or soft
            # not-ok reads amber, not alarm-red.
            if stage == "error":
                color = theme.destructive
            elif not ok:
                color = theme.orange
            else:
                color = theme.text
            self._detail.setStyleSheet(f"color: {color};")
        self.update()

    def paintEvent(self, _event) -> None:   # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = self._theme
        stage = self._step.get("stage", "")
        ok = bool(self._step.get("ok", True))
        color = QColor(theme.stage_color(stage, ok))

        d = self.BADGE
        top = 2
        halo = QColor(color)
        halo.setAlphaF(0.18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(4, top, d, d)

        pm = icons.pixmap(_STAGE_ICONS.get(stage, "pending"), color.name(), 14)
        p.drawPixmap(4 + (d - 14) // 2, top + (d - 14) // 2, pm)

        if not self._is_last:
            pen = QPen(QColor(theme.border))
            pen.setWidthF(1.5)
            p.setPen(pen)
            x = 4 + d / 2
            p.drawLine(int(x), top + d + 3, int(x), self.height())
        p.end()


class _InfoDot(QLabel):
    """A small ⓘ beside a chain step — tap it for the in-depth "what this step
    is", the same explanation the published explorer page gives. Shown as a
    tooltip on tap (and on hover), so it costs no space until asked for."""

    def __init__(self, heading: str, body: str, theme: _Theme, parent=None) -> None:
        super().__init__("ⓘ", parent)   # ⓘ
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Rich text so the tooltip wraps instead of running off the screen edge.
        self._rich = (f"<div style='max-width:260px'><b>{heading}</b><br>{body}</div>")
        self.setToolTip(self._rich)
        self.apply_theme(theme)

    def apply_theme(self, theme: _Theme) -> None:
        self.setStyleSheet(f"color: {theme.text2}; background: transparent;")

    def mousePressEvent(self, _event) -> None:   # noqa: N802
        QToolTip.showText(self.mapToGlobal(QPoint(self.width(), self.height())),
                          self._rich, self)


class _FlowStrip(QWidget):
    """X0 → X1 → X2 → X3 → X4: the VALUE each stage handed the next.

    The chain rail above it shows what the engine DID. This shows what it was
    holding while it did it, which is the thing `engine/ARCHITECTURE.md` names
    in every contract and nothing has ever displayed:

        X1  one repaired command string
        X2  typed items — the time still as spoken
        X3  items, complete — every field resolved
        X4  the objects, ready to write

    Each boundary lands as it happens (`Trace.on_boundary` → the bus →
    `add_boundary`), so on a slow command you watch the value move rather than
    seeing it assembled at the end. A pill is dim until its value arrives and
    lights when it does — the fast track never produces X2 or X3, and leaving
    those dim is the honest way to show a path that skipped them.
    """

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._pills: dict = {}
        self._expanded: str | None = None
        lay = QVBoxLayout()
        lay.setContentsMargins(0, 2, 0, 6)
        lay.setSpacing(4)
        self.setLayout(lay)

        row = QWidget(self)
        self._row_lay = QHBoxLayout()
        self._row_lay.setContentsMargins(0, 0, 0, 0)
        self._row_lay.setSpacing(3)
        row.setLayout(self._row_lay)
        for i, label in enumerate(("X0", "X1", "X2", "X3", "X4")):
            if i:
                arrow = QLabel("\u2192", row)
                arrow.setStyleSheet(f"color:{theme.text2}; font-size:9px;")
                self._row_lay.addWidget(arrow)
            # A BUTTON, not a QLabel with `mousePressEvent` reassigned. That
            # monkeypatch shadows a C++ virtual from Python and aborted the
            # interpreter the moment the panel was rebuilt under a click
            # (test_hud_history_view, 2026-09-10). CLAUDE.md already says it:
            # connect `clicked` through a lambda.
            pill = QPushButton(label, row)
            pill.setFlat(True)
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            pill.setToolTip("waiting")
            pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self._style(pill, lit=False)
            pill.clicked.connect(lambda _checked=False, k=label: self._toggle(k))
            self._pills[label] = pill
            self._row_lay.addWidget(pill)
        self._row_lay.addStretch(1)
        lay.addWidget(row)

        # The expanded value of whichever pill was last clicked. One at a time:
        # the card is a few hundred pixels wide and four open values is a wall.
        self._detail = QLabel("", self)
        self._detail.setWordWrap(True)
        self._detail.setStyleSheet(
            f"color:{theme.text2}; font-size:9px; padding:3px 5px;"
            f"background:{theme.surface}; border-radius:4px;")
        self._detail.hide()
        lay.addWidget(self._detail)
        self._values: dict = {}

    def _style(self, pill, lit: bool) -> None:
        t = self._theme
        colour = t.accent if lit else t.text2
        pill.setStyleSheet(
            f"color:{colour}; font-size:9px; font-weight:600;"
            f"border:1px solid {colour}; border-radius:7px; padding:1px 5px;"
            f"background:{'transparent' if not lit else t.surface};")

    def add_boundary(self, b: dict) -> None:
        label = str(b.get("label") or "")
        pill = self._pills.get(label)
        if pill is None:                    # "verdict" and anything newer
            return
        value = str(b.get("value") or "")
        self._values[label] = (value, str(b.get("detail") or ""))
        self._style(pill, lit=True)
        pill.setToolTip(f"{b.get('detail') or label}\n\n{value}")
        if self._expanded == label:
            self._toggle(label, force_open=True)

    def seed_input(self, text: str) -> None:
        """X0 is the raw transcript — nothing produces it, so it is set from
        the input rather than waiting for a stage that never emits it."""
        self._values["X0"] = (text, "what was heard, before anything is repaired")
        self._style(self._pills["X0"], lit=True)
        self._pills["X0"].setToolTip(f"the raw transcript\n\n{text}")

    def _toggle(self, label: str, force_open: bool = False) -> None:
        got = self._values.get(label)
        if got is None:
            return
        if self._expanded == label and not force_open:
            self._expanded = None
            self._detail.hide()
            return
        self._expanded = label
        value, detail = got
        self._detail.setText(f"{label} \u00b7 {detail}\n{value}" if detail
                             else f"{label}\n{value}")
        self._detail.show()


class _ChainRail(QFrame):
    """The engine's canonical chain of thought (assistant.trace.CHAINS[brain]),
    drawn as a compact scaffold that lights up as the live steps arrive — so the
    card reads as the diagram's flow (fix words → rules first → split · split
    again → …) and names the brain version, rather than as a bare list of raw
    step titles. Each slot carries an ⓘ with the in-depth explanation.

    It sits above the live per-step timeline, which still shows the real titles,
    timings and details; this is the map, those are the journey. The mapping
    from a live step to a slot is by stage, in order — so the two `rule` slots
    and any stage the deep track self-skips resolve correctly.

    **While the run is in flight it shows every slot** — the unlit ones are
    what is still ahead, which is the whole use of a map. **Once it finishes
    they stop being a forecast and become dead weight**: a fast-lane answer
    reaches four of the eight, and the other four were drawing an icon, a
    label and a mark each for a road not taken — 42% of the card's height on
    a chain nothing walked. So on `finish()` a run of two or more unreached
    slots folds into one muted line naming how many; clicking it puts them
    back. Nothing is removed, and while it matters it is all still there."""

    # The mark on a slot the run never reached. It shares a 14×14 box with the
    # ✓ and the spinner, so it has to be ONE glyph: the word "skipped" used to
    # go in here and rendered as "pp" — clipped to the two middle characters,
    # green-lit by a test that read the label's text back instead of looking
    # at it. Anything put here is a single character, and the row says the
    # rest in its tooltip.
    SKIP_MARK = "·"
    SKIP_TIP = "not needed for this command"

    # A fold is only worth a line of its own when it hides more than one slot.
    _MIN_FOLD = 2

    def __init__(self, brain: str, theme: _Theme, parent=None) -> None:
        super().__init__(parent)
        self._brain = brain
        self._theme = theme
        self._slots: list[tuple[str, str]] = list(_trace.CHAINS.get(brain, []))
        self._done: set[int] = set()
        self._active: int | None = None
        self._active_since: float | None = None   # time.monotonic() when it lit
        self._durations: dict[int, int] = {}        # slot index -> frozen ms
        self._ptr = 0
        self._finished = False
        # (index, stage, icon, label, time label, mark stack, mark label, spinner)
        self._rows: list[tuple[int, str, QLabel, QLabel, QLabel, QStackedLayout, QLabel, _Spinner]] = []
        # slot index -> the widget holding that row, so a row can be hidden as
        # a unit. Parallel to `_rows` rather than an extra element in its
        # tuples: those are unpacked positionally by the tests that drive this.
        self._hosts: dict[int, QWidget] = {}
        # slot index -> the "N steps not needed" line that stands in for the
        # run of unreached slots STARTING at that index. Built for every slot
        # up front and hidden, so folding later never has to re-index the
        # layout; only the ones a finished run actually needs are shown.
        self._folds: dict[int, QPushButton] = {}
        self._folded: dict[int, list[int]] = {}    # fold index -> slots it hides

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(2)

        head = QHBoxLayout()
        head.setSpacing(6)
        self._cap = QLabel("chain of thought")
        cf = self._cap.font()
        cf.setPointSize(max(9, cf.pointSize() - 2))
        cf.setWeight(QFont.Weight.DemiBold)
        self._cap.setFont(cf)
        head.addWidget(self._cap)
        head.addStretch(1)
        self._ver = QLabel(brain)
        vf = QFont()
        vf.setFamilies(["SF Mono", "Menlo", "Consolas", "monospace"])
        vf.setPointSize(max(8, self._ver.font().pointSize() - 3))
        self._ver.setFont(vf)
        head.addWidget(self._ver)
        lay.addLayout(head)

        for i, (stage, label) in enumerate(self._slots):
            # The fold that can stand in for a run of unreached slots starting
            # here. Built hidden; `finish()` decides which ones are needed.
            fold = QPushButton("")
            fold.setFlat(True)
            fold.setCursor(Qt.CursorShape.PointingHandCursor)
            fold.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            ff = fold.font()
            ff.setPointSize(max(9, ff.pointSize() - 1))
            fold.setFont(ff)
            fold.setToolTip("Show these steps")
            fold.clicked.connect(lambda _=False, at=i: self._unfold(at))
            fold.hide()
            self._folds[i] = fold
            lay.addWidget(fold)

            host = QWidget()
            row = QHBoxLayout(host)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            icon = QLabel()
            icon.setFixedSize(14, 14)
            row.addWidget(icon)
            text = QLabel(label)
            tf = text.font()
            tf.setPointSize(max(9, tf.pointSize() - 1))
            text.setFont(tf)
            row.addWidget(text)
            row.addStretch(1)

            # Duration — right-aligned monospace, same recipe as _StepRow._ms,
            # so a slot's number reads identically whether it's on the rail or
            # on the raw step below it.
            time_lbl = QLabel("")
            tmf = QFont()
            tmf.setFamilies(["SF Mono", "Menlo", "Consolas", "monospace"])
            tmf.setPointSize(max(8, time_lbl.font().pointSize() - 2))
            time_lbl.setFont(tmf)
            row.addWidget(time_lbl)

            # The ✓ / not-needed mark and the in-flight spinner share one
            # fixed-size slot (a QStackedLayout) so swapping between them never
            # resizes the row — only one of the two is ever showing. 14×14 is
            # room for one glyph and no more: see SKIP_MARK.
            mark_box = QWidget()
            mark_box.setFixedSize(14, 14)
            mark_stack = QStackedLayout(mark_box)
            mark_stack.setContentsMargins(0, 0, 0, 0)
            state = QLabel("")
            state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sf = QFont()
            sf.setPointSize(max(8, state.font().pointSize() - 2))
            state.setFont(sf)
            spinner = _Spinner(theme.accent, size=12)
            spinner.set_running(False)
            mark_stack.addWidget(state)
            mark_stack.addWidget(spinner)
            mark_stack.setCurrentWidget(state)
            row.addWidget(mark_box)

            info = _trace.stage_info(brain, label)
            if info:
                dot = _InfoDot(info[0], info[1], theme)
                # The ⓘ used to carry the widget default font, which is a point
                # larger than the label beside it — and a row is as tall as its
                # tallest child, so the smallest thing on the row was setting
                # the height of all eight.
                dot.setFont(tf)
                row.addWidget(dot)
            lay.addWidget(host)
            self._hosts[i] = host
            self._rows.append((i, stage, icon, text, time_lbl, mark_stack, state, spinner))

        self.apply_theme(theme)
        self._render()

    # -- state, driven by the live steps -----------------------------------

    def observe(self, step: dict) -> None:
        stage = step.get("stage", "")
        if stage in ("stt", "memory", "error"):
            return
        # A step arriving after finish() — the background self-check reopening
        # the timeline — means the run is walking again, so the folds' "not
        # needed" is no longer a fact. Put the whole chain back before lighting
        # anything, or the slot that lights next may be inside a fold.
        self._unfold_all()
        for i in range(self._ptr, len(self._slots)):
            if self._slots[i][0] == stage:
                self._advance_to(i, freeze_ms=step.get("ms", 0))
                return
        # A stage that repeats past the pointer (a loop-back, an extra rule
        # pass) re-lights the last slot of that stage rather than falling off.
        for i in range(len(self._slots) - 1, -1, -1):
            if self._slots[i][0] == stage:
                self._finished = False
                self._active = i
                self._active_since = _time.monotonic()
                self._render()
                return

    def _advance_to(self, i: int, freeze_ms: int) -> None:
        """A new slot lit up — the previous active one (if any) is done.

        Its duration is the arriving step's own `ms`: that step's `ms` is
        "time since the previous step" (assistant.trace.Trace.step), which is
        exactly the span the previous slot spent glowing as active — the same
        number whether this is a live run or a replayed history entry, so a
        completed slot's seconds are never a locally-reconstructed guess.
        """
        if self._active is not None:
            self._done.add(self._active)
            self._durations[self._active] = int(freeze_ms or 0)
        self._finished = False
        self._active = i
        self._ptr = i + 1
        self._active_since = _time.monotonic()
        self._render()

    def finish(self) -> None:
        if self._active is not None:
            self._done.add(self._active)
            # No further step to source a duration from (this is the chain's
            # last live slot) — the wall-clock span it spent active is the
            # only number there is, and it's the same live counter the row
            # was already showing, simply no longer advancing.
            if self._active_since is not None and self._active not in self._durations:
                elapsed = int((_time.monotonic() - self._active_since) * 1000)
                self._durations[self._active] = elapsed
        self._active = None
        self._active_since = None
        self._finished = True
        self._fold_unreached()
        self._render()

    # -- folding the road not taken ----------------------------------------

    def _fold_unreached(self) -> None:
        """Stand one line in for each run of slots the finished run never hit.

        Only runs of `_MIN_FOLD` or more: folding a lone slot trades a row for
        a row and costs the reader its name. An isolated unreached slot stays
        where it is, muted, with its SKIP_MARK — so the chain still reads in
        order either way.
        """
        run: list[int] = []
        for i in range(len(self._slots) + 1):
            reached = i < len(self._slots) and (i in self._done or i == self._active)
            if i < len(self._slots) and not reached:
                run.append(i)
                continue
            if len(run) >= self._MIN_FOLD:
                self._fold(run)
            run = []

    def _fold(self, run: list[int]) -> None:
        at = run[0]
        for i in run:
            self._hosts[i].hide()
        self._folded[at] = list(run)
        fold = self._folds[at]
        names = ", ".join(self._slots[i][1] for i in run)
        fold.setText(f"{len(run)} steps not needed  ›")
        fold.setToolTip(f"Not needed for this command: {names}. Click to show them.")
        fold.show()

    def _unfold(self, at: int) -> None:
        """Put a folded run back — the reader asked to see the whole chain."""
        for i in self._folded.pop(at, []):
            self._hosts[i].show()
        self._folds[at].hide()
        self._render()

    def _unfold_all(self) -> None:
        for at in list(self._folded):
            self._unfold(at)

    def folded_slots(self) -> set[int]:
        """Which slot indices are currently hidden behind a fold — the thing a
        test should read, rather than poking at widget visibility."""
        return {i for run in self._folded.values() for i in run}


    def _render(self) -> None:
        theme = self._theme
        for i, stage, icon, text, time_lbl, mark_stack, state, spinner in self._rows:
            # `mark_col` is the mark's own colour, separate from the row's,
            # because the two part company on an unreached slot: the icon greys
            # all the way to the border colour, but a border-coloured mark on
            # the surface behind it would be invisible — and a slot showing
            # nothing at all in its mark column reads as one still to come.
            mark_col = None
            if i in self._done:
                color, label_col = theme.green, theme.text
                mark_stack.setCurrentWidget(state)
                state.setText("✓")            # ✓
                state.setToolTip("")
                spinner.set_running(False)
                dur = self._durations.get(i)
                time_lbl.setText(_fmt_ms(dur) if dur is not None else "")
            elif i == self._active and not self._finished:
                color, label_col = theme.accent, theme.text
                spinner.set_color(theme.accent)
                mark_stack.setCurrentWidget(spinner)
                spinner.set_running(True)
                # No number while it runs. A counter ticking at 10Hz is the
                # most eye-catching thing on the card and says nothing you
                # can act on — the SPINNER already says "this is the step in
                # progress", and the duration is worth reading once it is
                # final. (Gil, 2026-09-11: "remove the elapsed time thing
                # its annoying".) `_active_since` stays: `finish()` still
                # needs it to freeze the last slot's real span.
                time_lbl.setText("")
            elif self._finished:
                color, label_col, mark_col = theme.border, theme.text2, theme.text2
                mark_stack.setCurrentWidget(state)
                state.setText(self.SKIP_MARK)
                state.setToolTip(self.SKIP_TIP)
                spinner.set_running(False)
                time_lbl.setText("")
            else:
                color, label_col = theme.border, theme.text2
                mark_stack.setCurrentWidget(state)
                state.setText("")
                state.setToolTip("")
                spinner.set_running(False)
                time_lbl.setText("")
            icon.setPixmap(icons.pixmap(_STAGE_ICONS.get(stage, "pending"), color, 12))
            text.setStyleSheet(f"color: {label_col}; background: transparent;")
            state.setStyleSheet(f"color: {mark_col or color}; background: transparent;")
            time_lbl.setStyleSheet(f"color: {theme.text2}; background: transparent;")

    def apply_theme(self, theme: _Theme) -> None:
        self._theme = theme
        self.setStyleSheet(
            f"_ChainRail {{ background-color: {theme.surface}; border: 1px solid {theme.border};"
            f" border-radius: {_styles.RADIUS_MD}px; }}"
        )
        self._cap.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        self._ver.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        for fold in self._folds.values():
            # Indented past the icon column so it lines up with the slot labels
            # it stands in for, rather than starting a column of its own.
            fold.setStyleSheet(
                f"QPushButton {{ color: {theme.text2}; background: transparent;"
                f" border: none; text-align: left; padding: 0px 0px 0px 20px; }}"
            )
        self._render()


class _RevertBar(QFrame):
    """A visible "I changed this behind your answer — Revert?" notice for a
    destructive background patch (the cross-check undid a row it decided you
    didn't ask for). The button re-creates what was removed via the signal the
    HUD wires to the API. Amber, not red: the system reviewing itself, and it's
    undoable — nothing fatal."""

    reverted = pyqtSignal(list)

    def __init__(self, specs: list, message: str, theme: _Theme, parent=None) -> None:
        super().__init__(parent)
        self._specs = specs
        self._theme = theme
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)
        self._msg = QLabel(message.strip() or "Undid an item.")
        self._msg.setWordWrap(True)
        lay.addWidget(self._msg, 1)
        self._btn = QPushButton("Revert")
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.clicked.connect(self._do_revert)
        lay.addWidget(self._btn)
        self.apply_theme(theme)

    def _do_revert(self) -> None:
        self.reverted.emit(self._specs)
        self._btn.setEnabled(False)
        self._btn.setText("Reverted")
        self._msg.setText("Put it back.")

    def apply_theme(self, theme: _Theme) -> None:
        self._theme = theme
        on_orange = _styles.on_color(theme.orange)
        self.setStyleSheet(
            f"_RevertBar {{ background-color: {theme.surface}; border: 1px solid {theme.orange};"
            f" border-radius: {_styles.RADIUS_MD}px; }}"
        )
        self._msg.setStyleSheet(f"color: {theme.orange}; background: transparent; border: none;")
        self._btn.setStyleSheet(
            f"QPushButton {{ background-color: {theme.orange}; color: {on_orange};"
            f" border: none; border-radius: {_styles.RADIUS_SM}px; padding: 4px 12px;"
            f" font-weight: 700; }}"
            f"QPushButton:disabled {{ background: transparent; color: {theme.text2};"
            f" border: 1px solid {theme.border}; }}"
        )


class _WordChip(QLabel):
    """One transcript word — click to teach the assistant the right spelling.

    A QLabel rather than a QPushButton: buttons carry a platform minimum
    width, which spaced the words out far enough that the sentence stopped
    reading as a sentence.
    """

    clicked = pyqtSignal()

    def __init__(self, word: str, theme: _Theme, parent=None) -> None:
        super().__init__(word, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._hover = False
        self.apply_theme(theme)

    def apply_theme(self, theme: _Theme) -> None:
        self._theme = theme
        color = theme.accent if self._hover else theme.text
        border = theme.accent if self._hover else "transparent"
        self.setStyleSheet(
            f"QLabel {{ background: transparent; border: 1px solid {border};"
            f" border-radius: {_styles.RADIUS_SM}px; padding: 1px 3px; color: {color}; }}"
        )
        self.adjustSize()

    def enterEvent(self, _event) -> None:    # noqa: N802
        self._hover = True
        self.apply_theme(self._theme)

    def leaveEvent(self, _event) -> None:    # noqa: N802
        self._hover = False
        self.apply_theme(self._theme)

    def mousePressEvent(self, _event) -> None:   # noqa: N802
        self.clicked.emit()


class QuickFixDialog(QDialog):
    """"heard X → should be Y" — the Mac twin of the iOS QuickFixSheet."""

    def __init__(self, wrong: str, parent=None) -> None:
        super().__init__(parent)
        self._wrong = wrong
        self.setWindowTitle("Fix a word")
        self.setMinimumWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(10)

        title = QLabel(f"Fix “{wrong}”")
        tf = title.font()
        tf.setWeight(QFont.Weight.Bold)
        title.setFont(tf)
        lay.addWidget(title)

        self._edit = QLineEdit(wrong)
        self._edit.selectAll()
        self._edit.returnPressed.connect(self._save)
        lay.addWidget(self._edit)

        hint = QLabel("Added to your vocabulary — future commands will use this spelling.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {_styles.D_GRAY_TEXT if _styles._dark else _styles.GRAY_TEXT};")
        lay.addWidget(hint)

        btn = QPushButton("Teach it")
        btn.setObjectName("primary")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self._save)
        lay.addWidget(btn)

    def _save(self) -> None:
        right = self._edit.text().strip()
        if not right or right == self._wrong:
            self.reject()
            return
        try:
            from assistant.stt.vocab import get_vocab
            get_vocab().add_alias(self._wrong, right)
        except Exception:
            # The person's correction is lost if this fails, so it is never
            # silent (TASKS 58; found by the delegated sweep 2026-11-29).
            logger.warning("Could not save the vocabulary fix for a misheard word",
                           exc_info=True)
        self.accept()


class _ResultCard(QFrame):
    """What the run produced: transcript, corrections, spoken reply, feedback."""

    fix_word = pyqtSignal(str)
    feedback = pyqtSignal(str)
    retry = pyqtSignal(int)
    open_item = pyqtSignal(dict)    # a "go to" button: {kind, id, title, date}

    #: Buttons drawn in full; the rest of a long command go in one menu.
    GO_VISIBLE = 3

    def __init__(self, result: dict, theme: _Theme, parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._labels: list[tuple[QLabel, str]] = []
        self._chips: list[_WordChip] = []
        self._go_buttons: list[QPushButton] = []
        self._feedback_sent: str | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        transcript = (result.get("transcript") or "").strip()
        if transcript:
            # "Click a word to fix it" used to be its own line under the chips.
            # It is a permanent instruction for an occasional action, and it
            # read as a third thing in a card that already had too many — so it
            # rides on the heading it belongs to instead of costing a row.
            heard = QLabel("I heard · click a word to fix it")
            self._labels.append((heard, "text2"))
            lay.addWidget(heard)
            chips_host = QWidget()
            chips_host.setStyleSheet("background: transparent; border: none;")
            flow = FlowLayout(chips_host, spacing=3)
            for word in transcript.split():
                chip = _WordChip(word, theme)
                chip.clicked.connect(lambda w=word: self.fix_word.emit(w.strip(".,!?;:")))
                flow.addWidget(chip)
                self._chips.append(chip)
            lay.addWidget(chips_host)

        corrections = result.get("corrections") or []
        if corrections:
            text = "Auto-corrected: " + ", ".join(f"{c['from']} → {c['to']}" for c in corrections)
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            self._labels.append((lbl, "green"))
            lay.addWidget(lbl)

        message = (result.get("message") or "").strip()
        if message:
            lbl = QLabel(message)
            lbl.setWordWrap(True)
            mf = lbl.font()
            mf.setWeight(QFont.Weight.DemiBold)
            lbl.setFont(mf)
            self._labels.append((lbl, "text"))
            lay.addWidget(lbl)

        uncertain = result.get("uncertain_words") or []
        if uncertain:
            warn = QLabel("Not sure about these — click to type the right word")
            self._labels.append((warn, "orange"))
            lay.addWidget(warn)
            # WHY IT IS WORTH CLICKING (Gil, 2026-09-20): this box "is another
            # visual way to add fixes, i.e. finetuned words to the vocab
            # list", and nobody would guess that from a row of orange chips.
            # A word corrected here is stored WITH the mishearing as an alias,
            # so the same mistake repairs itself from then on.
            how = QLabel("Fixing one adds it to your vocabulary, so it is "
                         "corrected automatically next time.")
            how.setWordWrap(True)
            how.setToolTip("Words the transcription was unsure of, or did not "
                           "recognise at all. Correcting one teaches it.")
            self._labels.append((how, "muted"))
            lay.addWidget(how)
            host = QWidget()
            host.setStyleSheet("background: transparent; border: none;")
            flow = FlowLayout(host, spacing=4)
            for w in uncertain:
                heard = w.get("heard", "") if isinstance(w, dict) else str(w)
                cand = w.get("candidate") if isinstance(w, dict) else None
                chip = _WordChip(f"{heard} → {cand}?" if cand else heard, theme)
                chip.setToolTip(
                    "Not a word I know. Click to type it — it joins your "
                    "vocabulary." if not cand else
                    "Click to confirm or correct — either way I learn it.")
                chip.clicked.connect(lambda h=heard: self.fix_word.emit(h))
                flow.addWidget(chip)
                self._chips.append(chip)
            lay.addWidget(host)

        self._retry_btn: QPushButton | None = None
        if result.get("pending_id"):
            # Styled inline rather than via objectName="primary": inside this
            # card the app stylesheet's #primary rule applied `color` but not
            # `background-color`, leaving dark text on a dark button. (Same
            # PyQt6 QSS quirk the toolbar's _style_seg_btn works around.)
            self._retry_btn = QPushButton("Retry now")
            self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if result.get("server"):
                # Parked on the hub (one brain, 2026-12-01): retry it THERE;
                # the same id here is some other command.
                self._retry_btn.clicked.connect(
                    lambda _=False, pid=int(result["pending_id"]), srv=result["server"]:
                    _retry_on(srv, pid))
            else:
                self._retry_btn.clicked.connect(
                    lambda _=False, pid=int(result["pending_id"]): self.retry.emit(pid))
            lay.addWidget(self._retry_btn)

        if result.get("memory_id") and result.get("actions"):
            self._fb_row = QHBoxLayout()
            self._fb_row.setSpacing(8)
            ask = QLabel("Was this right?")
            self._labels.append((ask, "text2"))
            self._fb_row.addWidget(ask)
            self._fb_row.addStretch(1)
            self._up = QPushButton()
            self._up.setIcon(icons.icon("thumbs_up", theme.text2, 15))
            self._down = QPushButton()
            self._down.setIcon(icons.icon("thumbs_down", theme.text2, 15))
            for b, value in ((self._up, "approved"), (self._down, "rejected")):
                b.setFlat(True)
                b.setFixedSize(26, 24)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, v=value: self._send_feedback(v))
                self._fb_row.addWidget(b)
            self._fb_thanks = QLabel("")
            self._fb_thanks.hide()
            self._labels.append((self._fb_thanks, "text2"))
            self._fb_row.addWidget(self._fb_thanks)
            lay.addLayout(self._fb_row)

        # AT THE BOTTOM, after the question (Gil, 2026-12-13): one button to
        # open what the command made. See `_add_go_to` for several.
        self._add_go_to(lay, result.get("go_to") or [])

        self.apply_theme(theme)

    @staticmethod
    def _go_label(row: dict, only: bool) -> str:
        """The button's words. One row: "Go to event · Tue 15 Dec". Several:
        each says WHICH ("Call the plumber · Tue 15 Dec", "To-do · call the
        plumber") — "Go to event" twice would not tell them apart."""
        import datetime as _dt
        is_todo = row.get("kind") == "todo"
        when = ""
        try:
            when = _dt.date.fromisoformat(row.get("date") or "").strftime("%a %-d %b")
        except ValueError:
            pass
        title = (row.get("title") or "").strip()
        if len(title) > 26:
            title = title[:25].rstrip() + "…"
        if only:
            head = "Go to to-do" if is_todo else "Go to event"
        else:
            head = f"To-do · {title}" if is_todo else (title or "Event")
        return f"{head} · {when}" if when and not is_todo else head

    def _add_go_to(self, lay: QVBoxLayout, rows: list) -> None:
        """One button per row the command wrote, so a spoken list of three
        events gets three ways in, not one that guesses. Past GO_VISIBLE the
        rest sit in a single "N more" menu — a card the width of a phone cannot
        stack twelve buttons — and every row is still one click away."""
        rows = [r for r in rows if isinstance(r, dict) and r.get("id") is not None]
        if not rows:
            return
        only = len(rows) == 1
        shown, rest = rows[:self.GO_VISIBLE], rows[self.GO_VISIBLE:]
        for row in shown:
            btn = QPushButton(self._go_label(row, only))
            btn.setIcon(icons.icon("calendar" if row.get("kind") != "todo" else "clipboard_check",
                                   self._theme.text2, 14))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setObjectName("go_to_button")
            btn.setToolTip("Open it in the calendar")
            btn.clicked.connect(lambda _=False, r=row: self.open_item.emit(dict(r)))
            self._go_buttons.append(btn)
            lay.addWidget(btn)
        if rest:
            more = QPushButton(f"{len(rest)} more…")
            more.setObjectName("go_to_more")
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            menu = QMenu(more)
            for row in rest:
                act = menu.addAction(self._go_label(row, False))
                act.triggered.connect(lambda _=False, r=row: self.open_item.emit(dict(r)))
            more.setMenu(menu)
            self._go_buttons.append(more)
            lay.addWidget(more)

    def _send_feedback(self, value: str) -> None:
        if self._feedback_sent:
            return
        self._feedback_sent = value
        self._up.hide()
        self._down.hide()
        self._fb_thanks.setText("Thanks" if value == "approved" else "Noted")
        self._fb_thanks.show()
        self.feedback.emit(value)

    def apply_theme(self, theme: _Theme) -> None:
        self._theme = theme
        self.setStyleSheet(
            f"QFrame {{ background-color: {theme.surface}; border: 1px solid {theme.border};"
            f" border-radius: {_styles.RADIUS_MD}px; }}"
        )
        for lbl, role in self._labels:
            # "muted" is the fix-a-word note under the chips. It had no entry
            # here, so a result with any doubted word raised KeyError and the
            # card dropped the whole command (found 2026-10-29).
            color = {"text": theme.text, "text2": theme.text2, "muted": theme.text2,
                     "green": theme.green, "orange": theme.orange}[role]
            size = "font-size: 11px;" if role in ("text2", "muted") else ""
            lbl.setStyleSheet(f"color: {color}; border: none; {size}")
        for chip in self._chips:
            chip.apply_theme(theme)
        if self._retry_btn is not None:
            self._retry_btn.setStyleSheet(
                f"QPushButton {{ background-color: {theme.accent}; color: {theme.on_accent};"
                f" border: 1px solid {theme.accent}; border-radius: {_styles.RADIUS_MD}px;"
                f" padding: 6px 14px; font-weight: 700; }}"
            )
        for btn in self._go_buttons:
            # Quiet, outlined: a way out of the card, not its main answer.
            btn.setStyleSheet(
                f"QPushButton {{ background-color: transparent; color: {theme.text};"
                f" border: 1px solid {theme.border}; border-radius: {_styles.RADIUS_MD}px;"
                f" padding: 5px 10px; text-align: left; font-size: 12px; }}"
                f"QPushButton:hover {{ border-color: {theme.accent}; }}"
                f"QPushButton::menu-indicator {{ image: none; }}"
            )


# ------------------------------------------------------------------- panel

class _HistoryRow(QFrame):
    """One past command in the history list: what you said, what it did.

    A QFrame rather than a QPushButton. A button's sizeHint comes from its
    text, not from any layout put inside it, so building one as a container
    collapsed every row to 15px — two hundred of them, present and correct and
    showing nothing at all.
    """

    clicked = pyqtSignal()

    def __init__(self, entry: dict, theme, parent=None) -> None:
        super().__init__(parent)
        self.entry = entry
        result = entry.get("result") or {}
        said = (result.get("transcript") or "").strip() or "(no transcript)"
        did = (result.get("message") or "").strip() or "—"
        when = _dt.datetime.fromtimestamp(entry.get("ts") or 0).strftime("%d %b %H:%M")
        src = _source_label(entry.get("source") or "mac")
        where = "" if _spoken_here(entry.get("source") or "mac") else f" · {src}"

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)   # or :hover never fires
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)

        self._when = QLabel(f"{when}{where}", self)
        f = self._when.font(); f.setPointSize(max(9, f.pointSize() - 2)); self._when.setFont(f)
        lay.addWidget(self._when)

        self._said = QLabel(said if len(said) < 70 else said[:69] + "…", self)
        self._said.setWordWrap(True)
        lay.addWidget(self._said)

        self._did = QLabel(did if len(did) < 90 else did[:89] + "…", self)
        self._did.setWordWrap(True)
        f = self._did.font(); f.setPointSize(max(9, f.pointSize() - 1)); self._did.setFont(f)
        lay.addWidget(self._did)

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.apply_theme(theme)

    def mouseReleaseEvent(self, event) -> None:   # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def apply_theme(self, theme) -> None:
        self._when.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        self._said.setStyleSheet(f"color: {theme.text}; background: transparent; font-weight: 600;")
        self._did.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        self.setStyleSheet(
            f"_HistoryRow {{ border: none; border-radius: 6px; background: transparent; }}"
            f"_HistoryRow:hover {{ background: {theme.surface}; }}"
        )


class _RunDivider(QWidget):
    """Heads each command in the timeline once more than one is shown.

    Without it the steps of three commands run together into one list and you
    cannot tell where an answer stopped and the next question started.
    """

    def __init__(self, text: str, theme, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 6)
        lay.setSpacing(8)
        self._label = QLabel(text)
        f = self._label.font()
        f.setPointSize(max(9, f.pointSize() - 1))
        self._label.setFont(f)
        lay.addWidget(self._label)
        self._line = QFrame()
        self._line.setFrameShape(QFrame.Shape.HLine)
        self._line.setFixedHeight(1)
        lay.addWidget(self._line, 1)
        self.apply_theme(theme)

    def apply_theme(self, theme) -> None:
        self._label.setStyleSheet(f"color: {theme.text2};")
        self._line.setStyleSheet(f"background: {theme.text2}; border: none;")


class _LLMRow(QFrame):
    """One model call, or one protocol event, in the LLM console.

    Collapsed it answers the three questions a reader has at a glance — WHERE
    in the system it came from, how long it took, and whether it was
    schema-constrained. Clicking expands the prompts and the response, which is
    the part no existing surface shows at all: the trace says a stage ran, the
    boards say how long, and nothing anywhere says what was actually sent.

    A protocol event (a lock wait, a coalesce) renders in the same list rather
    than a separate one, because the value is seeing a concatenation and the
    calls it produced in one ordered sequence.
    """

    def __init__(self, entry: dict, theme, parent=None) -> None:
        super().__init__(parent)
        self._entry = entry
        self._theme = theme
        self._expanded = False
        self.setFrameShape(QFrame.Shape.NoFrame)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(3)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        self._who = QLabel(self._headline())
        self._who.setWordWrap(False)
        head.addWidget(self._who, 1)
        self._meta = QLabel(self._timing())
        head.addWidget(self._meta)
        lay.addLayout(head)

        self._detail = QLabel("")
        self._detail.setWordWrap(True)
        self._detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._detail.hide()
        lay.addWidget(self._detail)

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_theme(theme)

    # -- what the row says ------------------------------------------------
    def _is_protocol(self) -> bool:
        return self._entry.get("transport") == "protocol"

    def _headline(self) -> str:
        e = self._entry
        when = _dt.datetime.fromtimestamp(e.get("ts", 0)).strftime("%H:%M:%S")
        if self._is_protocol():
            return f"{when}  {e.get('kind', 'event')} — {e.get('detail', '')}"
        return f"{when}  {e.get('caller') or 'unknown'}"

    def _timing(self) -> str:
        e = self._entry
        if self._is_protocol():
            return ""
        if e.get("error"):
            return "failed"
        ms = e.get("ms") or 0
        mark = " · schema" if e.get("schema") else ""
        return (f"{ms / 1000:.1f}s{mark}" if ms >= 1000 else f"{ms}ms{mark}")

    def matches(self, needle: str, slow_only: bool, errors_only: bool) -> bool:
        e = self._entry
        if slow_only and (e.get("ms") or 0) < 5000:
            return False
        if errors_only and not e.get("error"):
            return False
        if not needle:
            return True
        hay = " ".join(str(e.get(k, "")) for k in
                       ("caller", "user", "system", "response", "detail", "kind",
                        "model", "transport")).lower()
        return needle.lower() in hay

    # -- expand ------------------------------------------------------------
    def mousePressEvent(self, event):       # noqa: N802 (Qt naming)
        self._expanded = not self._expanded
        if self._expanded and not self._detail.text():
            self._detail.setText(self._body())
        self._detail.setVisible(self._expanded)
        super().mousePressEvent(event)

    def _body(self) -> str:
        e = self._entry
        if self._is_protocol():
            extra = {k: v for k, v in e.items()
                     if k not in ("ts", "transport", "kind", "detail", "caller",
                                  "model", "ms")}
            return "\n".join(f"{k}: {v}" for k, v in extra.items()) or "(no detail)"

        def block(label, text, full_len):
            text = text or ""
            # Say what was TRUNCATED rather than showing a clipped prompt as if
            # it were the whole thing — a 12 KB system prompt shown as 4 KB with
            # no note is a lie about what the model was sent.
            note = (f"  [{full_len:,} chars, showing {len(text):,}]"
                    if full_len > len(text) else f"  [{full_len:,} chars]")
            return f"▸ {label}{note}\n{text}" if text else ""

        parts = [
            f"model: {e.get('model', '?')}   transport: {e.get('transport', '?')}"
            + ("   schema-constrained" if e.get("schema") else "   free-form"),
            block("SYSTEM", e.get("system"), e.get("system_len", 0)),
            block("USER", e.get("user"), e.get("user_len", 0)),
            block("RESPONSE", e.get("response"), e.get("response_len", 0)),
        ]
        if e.get("error"):
            parts.append(f"▸ ERROR\n{e['error']}")
        return "\n\n".join(p for p in parts if p)

    def apply_theme(self, theme) -> None:
        self._theme = theme
        e = self._entry
        if self._is_protocol():
            colour = theme.purple
        elif e.get("error"):
            colour = theme.destructive
        elif (e.get("ms") or 0) >= 5000:
            colour = theme.orange          # the 40-second calls stand out
        else:
            colour = theme.text
        self.setStyleSheet(
            f"_LLMRow {{ background: {theme.surface}; border-radius: 6px; }}")
        self._who.setStyleSheet(f"color: {colour}; font-size: 11px;")
        self._meta.setStyleSheet(f"color: {theme.text2}; font-size: 11px;")
        self._detail.setStyleSheet(
            f"color: {theme.text2}; font-family: Menlo, monospace; font-size: 10px;")



class ThinkingPanel(QFrame):
    """Floating card that mirrors the iOS thinking timeline.

    Parented to the window's central widget and positioned by the window, so
    it floats over whichever view is active without stealing focus.
    """

    closed = pyqtSignal()
    retry_requested = pyqtSignal(int)
    open_requested = pyqtSignal(dict)     # a "go to" button on a result card
    revert_requested = pyqtSignal(list)   # undo a destructive background patch
    resized = pyqtSignal()          # so the window can re-anchor it to its corner

    def __init__(self, parent=None, dark: bool = True) -> None:
        super().__init__(parent)
        self._theme = _Theme(dark)
        self._rows: list[_StepRow] = []
        self._rail: _ChainRail | None = None
        self._notices: list[_RevertBar] = []   # revert bars for the current run
        self._result_card: _ResultCard | None = None
        # Everything from earlier commands: step rows, dividers, result cards.
        # Kept only so it can be trimmed and re-themed; nothing reads it back.
        self._history: list[QWidget] = []
        self._source = "Mac"
        self._minimised = False
        self._finished = True
        self.setFixedSize(PANEL_WIDTH, PANEL_HEIGHT)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 150 if dark else 60))
        self.setGraphicsEffect(shadow)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # header
        self._header = QWidget()
        head = QHBoxLayout(self._header)
        head.setContentsMargins(14, 10, 8, 10)
        # 4, not 8: the header holds five controls since the Graph button, and
        # at 8 they clipped "Thinking · from your iPhone" to "…from your".
        head.setSpacing(4)
        self._title = QLabel("Thinking")
        tf = self._title.font()
        tf.setWeight(QFont.Weight.Bold)
        self._title.setFont(tf)
        head.addWidget(self._title)
        self._count = QLabel("")
        head.addWidget(self._count)
        head.addStretch(1)
        # Minimise to the title bar. The header keeps showing the live step
        # count, so a command still in flight is visible while it's out of the way.
        # The same command as a GRAPH (Gil, 2026-09-28): the sentence, the asks
        # it split into, who decided each, what each became. The list below is
        # the journey step by step; the graph is the shape of it.
        self._graph_btn = QPushButton("Graph")
        self._graph_btn.setFlat(True)
        self._graph_btn.setFixedHeight(24)
        self._graph_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._graph_btn.setToolTip("This command as a graph: each ask, who decided it, what it became")
        self._graph_btn.clicked.connect(lambda: self.toggle_graph())
        head.addWidget(self._graph_btn)

        self._hist_btn = QPushButton("History")
        self._hist_btn.setFlat(True)
        self._hist_btn.setFixedHeight(24)
        self._hist_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hist_btn.setToolTip("Every command the assistant has run")
        # Through a lambda, not connected directly: QPushButton.clicked emits a
        # `checked` bool, which binds to toggle_history's `on` argument as
        # False — so every click meant "hide history" and the button did
        # nothing. The minimise button beside it already does this.
        self._hist_btn.clicked.connect(lambda: self.toggle_history())
        head.addWidget(self._hist_btn)

        self._llm_btn = QPushButton("LLM")
        self._llm_btn.setFlat(True)
        self._llm_btn.setFixedHeight(24)
        self._llm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._llm_btn.setToolTip("Every model call: where it came from, what was "
                                 "sent, what came back")
        # Through a lambda for the same reason as History above.
        self._llm_btn.clicked.connect(lambda: self.toggle_llm())
        head.addWidget(self._llm_btn)

        self._min_btn = QPushButton("–")
        self._min_btn.setFlat(True)
        self._min_btn.setFixedSize(24, 24)
        self._min_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._min_btn.setToolTip("Minimise")
        # `clicked` carries the checked state — a bool, False here — and
        # toggle_minimised's first parameter would swallow it as an explicit
        # "restore", so the button did nothing at all. Drop the argument.
        self._min_btn.clicked.connect(lambda: self.toggle_minimised())
        head.addWidget(self._min_btn)

        self._close_btn = QPushButton("×")
        self._close_btn.setFlat(True)
        self._close_btn.setFixedSize(24, 24)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self._on_close)
        head.addWidget(self._close_btn)
        root.addWidget(self._header)

        self._header.mouseDoubleClickEvent = lambda _e: self.toggle_minimised()

        self._rule = QFrame()
        self._rule.setFixedHeight(1)
        root.addWidget(self._rule)

        # timeline
        self._scroll = _scroll_area()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(12, 12, 12, 12)
        self._body_lay.setSpacing(0)

        self._working = QWidget()
        w_lay = QHBoxLayout(self._working)
        w_lay.setContentsMargins(40, 2, 0, 8)
        w_lay.setSpacing(8)
        self._spinner = _Spinner(self._theme.accent)
        w_lay.addWidget(self._spinner)
        self._working_lbl = QLabel("Working…")
        w_lay.addWidget(self._working_lbl)
        w_lay.addStretch(1)
        self._body_lay.addWidget(self._working)
        self._working.hide()

        self._empty = QLabel("Press the mic (or ⌘J) and the assistant's steps show up here.")
        self._empty.setWordWrap(True)
        self._body_lay.addWidget(self._empty)

        self._body_lay.addStretch(1)
        self._scroll.setWidget(self._body)
        root.addWidget(self._scroll, 1)

        # The history list is its own scroll area rather than more rows in the
        # timeline: 300 past commands as step rows would be unreadable, and the
        # question "what has it done" is a different one from "what is it doing".
        # Search and filters live above the list, in their own widget so the
        # whole lot can be hidden with it.
        self._hist_tools = QWidget()
        tools = QVBoxLayout(self._hist_tools)
        tools.setContentsMargins(8, 6, 8, 4)
        tools.setSpacing(4)

        self._hist_search = QLineEdit()
        self._hist_search.setPlaceholderText("Search what you said, or what it did…")
        self._hist_search.setClearButtonEnabled(True)
        self._hist_search.textChanged.connect(self._apply_history_filter)
        tools.addWidget(self._hist_search)

        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(4)
        # Kept to five, and each one answers a question actually worth asking of
        # a command log: where did it come from, what kind of thing was it, and
        # did it go wrong. Anything more is a query builder.
        self._hist_chips: dict[str, QPushButton] = {}
        for key, text in (("mac", "Mac"), ("ios", "iPhone"), ("events", "Events"),
                          ("tasks", "Tasks"), ("failed", "Failed"), ("tests", "Tests")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(20)
            # Through a lambda: clicked emits `checked`, which would bind to the
            # first positional argument of the slot. Same trap as the History
            # button, which shipped broken for exactly this reason.
            b.clicked.connect(lambda _=False: self._apply_history_filter())
            self._hist_chips[key] = b
            chips.addWidget(b)
        chips.addStretch(1)
        tools.addLayout(chips)

        self._hist_count = QLabel("")
        f = self._hist_count.font(); f.setPointSize(max(9, f.pointSize() - 2))
        self._hist_count.setFont(f)
        tools.addWidget(self._hist_count)

        self._hist_tools.hide()
        root.addWidget(self._hist_tools)

        self._hist_scroll = _scroll_area()
        self._hist_scroll.setWidgetResizable(True)
        self._hist_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._hist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._hist_body = QWidget()
        self._hist_lay = QVBoxLayout(self._hist_body)
        self._hist_lay.setContentsMargins(8, 8, 8, 8)
        self._hist_lay.setSpacing(2)
        self._hist_empty = QLabel("Nothing yet — commands show up here once you use it.")
        self._hist_empty.setWordWrap(True)
        self._hist_lay.addWidget(self._hist_empty)
        self._hist_lay.addStretch(1)
        self._hist_scroll.setWidget(self._hist_body)
        self._hist_scroll.hide()
        root.addWidget(self._hist_scroll, 1)
        self._showing_history = False
        self._hist_rows: list = []

        # -- the command graph ----------------------------------------------
        # Built here with the other views, for the same reason as the LLM
        # console below: the HUD's read-only sweep runs once over the tree.
        self._graph_scroll = _scroll_area()
        self._graph_scroll.setWidgetResizable(True)
        self._graph_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._graph_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._graph_body = QWidget()
        g_lay = QVBoxLayout(self._graph_body)
        g_lay.setContentsMargins(0, 4, 0, 8)
        g_lay.setSpacing(4)
        self._graph = CommandGraphView(self._theme, self._graph_body)
        self._graph.picked.connect(self._on_graph_pick)
        g_lay.addWidget(self._graph)
        # What is behind the node last clicked. One at a time, under the graph,
        # never on it: the canvas stays one row per ask.
        self._graph_detail = QLabel("")
        self._graph_detail.setWordWrap(True)
        self._graph_detail.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._graph_detail.hide()
        g_lay.addWidget(self._graph_detail)
        self._graph_hint = QLabel("Hover an ask to follow it · click anything for detail")
        g_lay.addWidget(self._graph_hint)
        g_lay.addStretch(1)
        self._graph_scroll.setWidget(self._graph_body)
        self._graph_scroll.hide()
        root.addWidget(self._graph_scroll, 1)
        # The current command, as the graph reads it — fed by the same calls
        # that feed the timeline, so the two can never show different runs.
        self._g_steps: list = []
        self._g_bounds: list = []
        self._g_input = ""
        self._g_result: dict | None = None
        self._main_view = "timeline"      # where History / LLM go "Back" to

        # -- the LLM console ------------------------------------------------
        # Built here, not lazily on first open: the HUD's _make_read_only()
        # sweep runs once over the whole tree and forces NoFocus on every child
        # except QLineEdit, so a view created later would miss it.
        self._llm_tools = QWidget()
        ltools = QVBoxLayout(self._llm_tools)
        ltools.setContentsMargins(8, 6, 8, 4)
        ltools.setSpacing(4)
        self._llm_search = QLineEdit()
        self._llm_search.setPlaceholderText("Search a caller, a prompt, a response…")
        self._llm_search.setClearButtonEnabled(True)
        self._llm_search.textChanged.connect(self._apply_llm_filter)
        ltools.addWidget(self._llm_search)

        lchips = QHBoxLayout()
        lchips.setContentsMargins(0, 0, 0, 0)
        lchips.setSpacing(4)
        self._llm_chips: dict[str, QPushButton] = {}
        # Two filters, not five. "Slow" is the one that matters — it is how the
        # 40-second not-found recheck would have been visible instead of hiding
        # behind an llm_ms of 0 — and "Failed" is the other question worth
        # asking of a call log.
        for key, text in (("slow", "Slow (>5s)"), ("failed", "Failed")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(20)
            b.clicked.connect(lambda _=False: self._apply_llm_filter())
            self._llm_chips[key] = b
            lchips.addWidget(b)
        lchips.addStretch(1)
        self._llm_clear = QPushButton("Clear")
        self._llm_clear.setFlat(True)
        self._llm_clear.setFixedHeight(20)
        self._llm_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._llm_clear.setToolTip("Empty the call log")
        self._llm_clear.clicked.connect(lambda _=False: self.clear_llm_log())
        lchips.addWidget(self._llm_clear)
        ltools.addLayout(lchips)

        self._llm_count = QLabel("")
        f = self._llm_count.font(); f.setPointSize(max(9, f.pointSize() - 2))
        self._llm_count.setFont(f)
        ltools.addWidget(self._llm_count)
        self._llm_tools.hide()
        root.addWidget(self._llm_tools)

        self._llm_scroll = _scroll_area()
        self._llm_scroll.setWidgetResizable(True)
        self._llm_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._llm_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._llm_body = QWidget()
        self._llm_lay = QVBoxLayout(self._llm_body)
        self._llm_lay.setContentsMargins(8, 8, 8, 8)
        self._llm_lay.setSpacing(3)
        self._llm_empty = QLabel(
            "No model calls yet. The fast path answers without one — this fills "
            "up when a command takes the deep track.")
        self._llm_empty.setWordWrap(True)
        self._llm_lay.addWidget(self._llm_empty)
        self._llm_lay.addStretch(1)
        self._llm_scroll.setWidget(self._llm_body)
        self._llm_scroll.hide()
        root.addWidget(self._llm_scroll, 1)
        self._llm_rows: list = []
        self._view = "timeline"

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(160)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.apply_theme(dark)
        self.hide()

    # ------------------------------------------------------------- feeding

    def begin(self, source: str = "Mac") -> None:
        """A new command started — clear the timeline.

        `source` says which device it came from: the Mac runs the phone's
        commands too, so the panel labels them rather than leaving you to guess
        why a timeline appeared while you weren't talking to it. A command you
        spoke at the Mac is just "Thinking" — you know where it came from.
        """
        self._source = label = _source_label(source)
        here = _spoken_here(source)
        self._title.setText("Thinking" if here else f"Thinking · from your {label}")

        # The timeline used to be wiped here, so the only command you could
        # ever see was the one running. Glance away while it works and the
        # answer was gone — and with it any chance of noticing that the thing
        # it did three commands ago was wrong. Previous commands stay, headed
        # by a divider, and the card scrolls.
        if self._rows or self._result_card is not None:
            when = _dt.datetime.now().strftime("%H:%M")
            head = "Thinking" if here else f"from your {label}"
            div = _RunDivider(f"{when} · {head}", self._theme, self._body)
            self._history.append(div)
            self._body_lay.insertWidget(self._body_lay.indexOf(self._working), div)

        self._history.extend(self._rows)
        self._history.extend(self._notices)
        if self._rail is not None:
            self._history.append(self._rail)
        if self._result_card is not None:
            self._history.append(self._result_card)
        self._rows = []
        self._notices = []
        self._flow = None
        self._rail = None
        self._result_card = None
        self._trim_history()

        # The canonical chain for this run, lit up as its steps arrive. Built
        # with the current brain — the version is corrected in finish() if an
        # (older) trace names a different one.
        self._rail = _ChainRail(_trace.BRAIN_VERSION, self._theme, self._body)
        self._body_lay.insertWidget(self._body_lay.indexOf(self._working), self._rail)
        # The DATA moving between the boxes, under the chain that shows the
        # boxes themselves. Two different questions, so two rows.
        self._flow = _FlowStrip(self._theme, self._body)
        self._body_lay.insertWidget(self._body_lay.indexOf(self._working), self._flow)

        self._finished = False
        self._empty.hide()
        self._working.show()
        self._update_count()
        self._g_steps, self._g_bounds, self._g_input, self._g_result = [], [], "", None
        self._graph_detail.hide()
        self._refresh_graph()

    def _trim_history(self) -> None:
        """Keep the card from growing without limit.

        A fixed-size panel scrolls rather than stretches, so this is about
        memory and scroll length rather than layout: past some depth nobody is
        scrolling back that far, and every row is a live widget.
        """
        while len(self._history) > MAX_HISTORY_WIDGETS:
            w = self._history.pop(0)
            w.setParent(None)
            w.deleteLater()

    def add_step(self, step: dict) -> None:
        if self._finished:      # a late step (self-check) reopens the timeline
            self._finished = False
            self._working.show()
        self._empty.hide()
        row = _StepRow(step, self._theme, self._body)
        for prev in self._rows:
            prev.set_last(False)
        row.set_last(True)
        self._rows.append(row)
        if self._rail is not None:
            self._rail.observe(step)
        # keep the working row and the trailing stretch below the steps
        self._body_lay.insertWidget(self._body_lay.indexOf(self._working), row)
        # A destructive background patch carries what it undid — show a Revert.
        revert = (step.get("data") or {}).get("revert")
        if revert:
            bar = _RevertBar(revert, step.get("detail", ""), self._theme, self._body)
            bar.reverted.connect(self.revert_requested)
            self._notices.append(bar)
            self._body_lay.insertWidget(self._body_lay.indexOf(self._working), bar)
        self._update_count()
        self._g_steps.append(step)
        self._refresh_graph()
        QTimer.singleShot(0, self._scroll_to_bottom)

    def add_boundary(self, b: dict) -> None:
        """One X_i value, as it crosses. Live — this is the point of it."""
        if self._flow is not None:
            self._flow.add_boundary(b)
        self._g_bounds.append(b)
        self._refresh_graph()

    def set_input(self, text: str) -> None:
        if self._flow is not None and text:
            self._flow.seed_input(text)
        self._g_input = text or self._g_input
        self._refresh_graph()

    def _refresh_graph(self) -> None:
        """Re-read the run into the graph. Cheap — a handful of dicts — so it
        runs on every step rather than only while the graph is showing, and
        switching to the graph mid-command shows it already filled in."""
        self._graph.set_graph(build_graph(
            self._g_steps, self._g_bounds, self._g_result,
            heard=self._g_input, running=not self._finished))

    def _on_graph_pick(self, heading: str, text: str) -> None:
        if not heading:
            self._graph_detail.hide()
            return
        self._graph_detail.setText(f"<b>{_html.escape(heading)}</b><br>"
                                   + _html.escape(text).replace("\n", "<br>"))
        self._graph_detail.show()

    def finish(self, result: dict | None = None) -> None:
        # The brain that produced this run (assistant.trace.BRAIN_VERSION),
        # stamped on the result. The key the panel matches its render format
        # to, so an engine trace and an older one can display differently.
        self._brain = (result or {}).get("brain")
        self._finished = True
        self._working.hide()
        if self._rail is not None:
            self._rail.finish()
        if result:
            card = _ResultCard(result, self._theme, self._body)
            card.fix_word.connect(self._on_fix_word)
            card.feedback.connect(lambda v, r=result: self._on_feedback(r, v))
            card.retry.connect(self.retry_requested)
            card.open_item.connect(self.open_requested)
            self._result_card = card
            self._body_lay.insertWidget(self._body_lay.count() - 1, card)
        self._update_count()
        self._g_result = result or {}
        self._refresh_graph()
        QTimer.singleShot(0, self._scroll_to_bottom)

    @property
    def step_count(self) -> int:
        return len(self._rows)

    @property
    def running(self) -> bool:
        return not self._finished

    def _set_view(self, view: str) -> None:
        """THE one place view visibility is decided.

        It used to be decided in two — toggle_history and toggle_minimised each
        recomputed setVisible() for every view widget from (_showing_history,
        _minimised). With two views that was a duplicated pair of booleans; with
        three it is a truth table, and the second copy is where it would drift.
        A third view arriving would have had to be added to both, correctly, or
        the card shows two views at once.

        `_showing_history` is kept as a property so existing callers and tests
        that read it still work.
        """
        self._view = view
        if view in ("timeline", "graph"):
            self._main_view = view
        shown = {} if self._minimised else {view}
        self._scroll.setVisible("timeline" in shown)
        self._graph_scroll.setVisible("graph" in shown)
        # the step count describes the list; the graph shows asks, not steps
        self._count.setVisible(view != "graph")
        self._graph_btn.setText("List" if view == "graph" else "Graph")
        self._graph_btn.setToolTip(
            "Back to the step-by-step list" if view == "graph"
            else "This command as a graph: each ask, who decided it, what it became")
        self._hist_scroll.setVisible("history" in shown)
        self._hist_tools.setVisible("history" in shown)
        self._llm_scroll.setVisible("llm" in shown)
        self._llm_tools.setVisible("llm" in shown)
        self._rule.setVisible(not self._minimised)
        self._hist_btn.setText("Back" if view == "history" else "History")
        self._hist_btn.setToolTip("Back to the current command" if view == "history"
                                  else "Every command the assistant has run")
        self._llm_btn.setText("Back" if view == "llm" else "LLM")
        self._llm_btn.setToolTip(
            "Back to the current command" if view == "llm"
            else "Every model call: where it came from, what was sent, what came back")

    @property
    def _showing_history(self) -> bool:
        return getattr(self, "_view", "timeline") == "history"

    @_showing_history.setter
    def _showing_history(self, on: bool) -> None:
        self._view = "history" if on else "timeline"

    def toggle_history(self, on: bool | None = None) -> None:
        """Swap the timeline for the list of everything it has ever run."""
        want = (self._view != "history") if on is None else on
        if want:
            self._load_history()
        self._set_view("history" if want else self._main_view)

    def toggle_llm(self, on: bool | None = None) -> None:
        """Swap to the LLM console — every model call, newest last."""
        want = (self._view != "llm") if on is None else on
        if want:
            self._load_llm()
        self._set_view("llm" if want else self._main_view)

    def toggle_graph(self, on: bool | None = None) -> None:
        """Swap between the step list and the graph of the same command. The
        choice sticks: History and LLM come Back to it, and the next command
        opens in it."""
        want = (self._view != "graph") if on is None else on
        self._refresh_graph()
        self._set_view("graph" if want else "timeline")

    def clear_llm_log(self) -> None:
        """Empty the call log and the view with it."""
        from assistant import llm_bus
        llm_bus.clear()
        self._load_llm()

    def _load_llm(self) -> None:
        """Rebuild the console from the call log — the durable record.

        Read fresh each time, like the history view: it is the only copy that
        survives this process restarting, and the HUD is a separate process
        from the one making the calls.
        """
        from assistant import llm_bus
        for row in self._llm_rows:
            row.setParent(None)
            row.deleteLater()
        self._llm_rows = []
        entries = llm_bus.read_history(200)
        for entry in entries:
            row = _LLMRow(entry, self._theme, self._llm_body)
            self._llm_lay.insertWidget(self._llm_lay.count() - 1, row)
            self._llm_rows.append(row)
        self._llm_empty.setVisible(not entries)
        self._apply_llm_filter()
        # Deferred: the scrollbar maximum is wrong until the layout pass has
        # run, the same reason add_step defers _scroll_to_bottom.
        QTimer.singleShot(0, self._scroll_llm_to_bottom)

    def _scroll_llm_to_bottom(self) -> None:
        bar = self._llm_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _apply_llm_filter(self) -> None:
        needle = self._llm_search.text().strip()
        slow = self._llm_chips["slow"].isChecked()
        failed = self._llm_chips["failed"].isChecked()
        shown = 0
        for row in self._llm_rows:
            ok = row.matches(needle, slow, failed)
            row.setVisible(ok)
            shown += 1 if ok else 0
        total = len(self._llm_rows)
        self._llm_count.setText(
            f"{shown} of {total} call(s)" if shown != total else f"{total} call(s)")

    def _load_history(self) -> None:
        """Rebuild the list from the bus file — the durable record.

        Read fresh each time rather than kept in memory: it is the only copy
        that survives this process restarting, and it holds everything from
        before the card was ever opened.
        """
        for row in self._hist_rows:
            row.setParent(None)
            row.deleteLater()
        self._hist_rows.clear()

        try:
            from assistant import trace_bus
            entries = trace_bus.read_history(HISTORY_LIMIT)
        except Exception:
            entries = []

        self._hist_empty.setVisible(not entries)
        for entry in entries:
            row = _HistoryRow(entry, self._theme, self._hist_body)
            row.clicked.connect(lambda _=False, e=entry: self._open_history_entry(e))
            self._hist_rows.append(row)
            self._hist_lay.insertWidget(len(self._hist_rows) - 1, row)
        self._apply_history_filter()

    def _apply_history_filter(self) -> None:
        """Show only the rows that match the search box and the active chips.

        Rows are hidden rather than rebuilt: retyping a search should not cost
        two hundred widget constructions per keystroke.

        Chips are OR within a group and AND across groups — Mac+Events means
        "from the Mac, and about an event", which is what anyone would expect
        of two filters both switched on.
        """
        needle = self._hist_search.text().strip().lower()
        on = {k for k, b in self._hist_chips.items() if b.isChecked()}
        sources = {k for k in ("mac", "ios") if k in on}
        # Commands from a script or a curl while developing are not things you
        # asked the assistant, and they swamp the ones that are — an audit run
        # is 89 of them. Hidden unless asked for.
        show_tests = "tests" in on
        kinds = {k for k in ("events", "tasks") if k in on}

        shown = 0
        for row in self._hist_rows:
            entry = row.entry
            result = entry.get("result") or {}
            haystack = f"{result.get('transcript', '')} {result.get('message', '')}".lower()
            actions = [str(a) for a in (result.get("actions") or [])]

            is_test = (entry.get("source") or "").lower() not in ("mac", "ios")
            ok = (show_tests == is_test) if show_tests else (not is_test)
            if ok:
                ok = (not needle) or needle in haystack
            if ok and sources:
                ok = (entry.get("source") or "mac").lower() in sources
            if ok and kinds:
                is_event = any("event" in a for a in actions)
                is_task = any("todo" in a for a in actions)
                ok = (("events" in kinds and is_event) or ("tasks" in kinds and is_task))
            if ok and "failed" in on:
                # No action taken, or an answer that says it could not.
                msg = str(result.get("message", "")).lower()
                ok = (not actions) or "couldn't" in msg or "could not" in msg or "error" in msg
            row.setVisible(ok)
            shown += ok

        total = len(self._hist_rows)
        hidden_tests = sum(
            1 for r in self._hist_rows
            if (r.entry.get("source") or "").lower() not in ("mac", "ios"))
        yours = total - hidden_tests
        if show_tests:
            self._hist_count.setText(f"{shown} of {total} (including tests)")
        elif shown == yours:
            self._hist_count.setText(
                f"{yours} command{'' if yours == 1 else 's'}"
                + (f" · {hidden_tests} test run{'' if hidden_tests == 1 else 's'} hidden"
                   if hidden_tests else ""))
        else:
            self._hist_count.setText(f"{shown} of {yours}")
        self._hist_empty.setVisible(total > 0 and shown == 0)
        if total and not shown:
            self._hist_empty.setText("Nothing matches that.")
        elif not total:
            self._hist_empty.setText("Nothing yet — commands show up here once you use it.")

    def _open_history_entry(self, entry: dict) -> None:
        """Show one past command in the timeline, as it looked when it ran."""
        self.begin(source=entry.get("source") or "mac")
        for step in entry.get("steps") or []:
            self.add_step(step)
        self._g_bounds = list((entry.get("result") or {}).get("boundaries") or [])
        self.finish(entry.get("result") or {})
        self.toggle_history(False)

    def _update_count(self) -> None:
        n = len(self._rows)
        self._count.setText("" if not n else f"{n} step{'' if n == 1 else 's'}")

    def _scroll_to_bottom(self) -> None:
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _on_fix_word(self, word: str) -> None:
        QuickFixDialog(word, self.window()).exec()

    def _on_feedback(self, result: dict, value: str) -> None:
        if result.get("server"):
            # Read by the hub (one brain, 2026-12-01): its memory_id is the
            # HUB's, and the same number here would be some other command.
            self._feedback_to(result["server"], int(result["memory_id"]), value)
            return
        try:
            from assistant.intent.memory import get_memory
            get_memory().set_feedback(int(result["memory_id"]), value)
        except Exception:
            # The person's verdict on a command is lost if this fails (TASKS 58).
            logger.warning("Could not save feedback %r on command %r", value,
                           result.get("memory_id"), exc_info=True)

    @staticmethod
    def _feedback_to(server: str, memory_id: int, value: str) -> None:
        """The verdict, to the server that read the command, off the UI thread."""
        import threading

        def _post() -> None:
            try:
                import requests

                from assistant.config import load_config
                key = getattr(load_config().sync, "api_key", "") or ""
                requests.post(f"{server}/memory/{memory_id}/feedback", json={"feedback": value},
                              headers={"X-API-Key": key} if key else {}, timeout=(3, 10)).raise_for_status()
            except Exception:  # noqa: BLE001 — TASKS 58: never lose it silently
                logger.warning("Could not send feedback %r on command %r to %s", value,
                               memory_id, server, exc_info=True)
        threading.Thread(target=_post, daemon=True, name="feedback-to-hub").start()

    # ------------------------------------------------------------ presence

    def toggle_minimised(self, minimised: bool | None = None) -> None:
        """Collapse to the title bar, or restore."""
        self._minimised = (not self._minimised) if minimised is None else minimised
        # Delegates rather than recomputing: one truth table, one place.
        self._set_view(self._view)
        self._min_btn.setText("+" if self._minimised else "–")
        self._min_btn.setToolTip("Restore" if self._minimised else "Minimise")
        if self._minimised:
            self.setFixedSize(PANEL_WIDTH, self._header.sizeHint().height() + 2)
        else:
            self.setFixedSize(PANEL_WIDTH, PANEL_HEIGHT)
        self.resized.emit()

    @property
    def minimised(self) -> bool:
        return self._minimised

    @property
    def header_widget(self) -> QWidget:
        """The title bar. The HUD makes it the drag handle for its frameless
        window — a card with no title bar has to be movable by something."""
        return self._header

    def reveal(self) -> None:
        self.show()
        self.raise_()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

    def _on_close(self) -> None:
        self.hide()
        self.closed.emit()

    # --------------------------------------------------------------- theme

    def apply_theme(self, dark: bool) -> None:
        theme = _Theme(dark)
        self._theme = theme
        self.setStyleSheet(
            f"ThinkingPanel {{ background-color: {theme.bg}; border: 1px solid {theme.border};"
            f" border-radius: {_styles.RADIUS_LG}px; }}"
        )
        self._header.setStyleSheet("background: transparent;")
        self._title.setStyleSheet(f"color: {theme.text}; background: transparent;")
        self._count.setStyleSheet(f"color: {theme.text2}; background: transparent; font-size: 11px;")
        for _btn, _size in ((self._min_btn, 18), (self._close_btn, 16)):
            _btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {theme.text2};"
                f" font-size: {_size}px; }} QPushButton:hover {{ color: {theme.text}; }}"
            )
        for _b in (self._hist_btn, self._graph_btn):
            _b.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {theme.text2};"
                f" font-size: 11px; padding: 0 3px; }}"
                f"QPushButton:hover {{ color: {theme.text}; }}"
            )
        self._graph.apply_theme(theme)
        self._graph_body.setStyleSheet(f"background-color: {theme.bg};")
        self._graph_scroll.setStyleSheet(f"QScrollArea {{ background-color: {theme.bg}; border: none; }}")
        self._graph_detail.setStyleSheet(
            f"color: {theme.text}; background: {theme.surface}; border-radius: 6px;"
            f" padding: 6px 8px; margin: 0 12px; font-size: 11px;")
        self._graph_hint.setStyleSheet(
            f"color: {theme.text2}; background: transparent; padding: 0 12px; font-size: 10px;")
        self._rule.setStyleSheet(f"background-color: {theme.border}; border: none;")
        self._hist_tools.setStyleSheet("background: transparent;")
        self._hist_count.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        self._hist_search.setStyleSheet(
            f"QLineEdit {{ background: {theme.surface}; border: 1px solid {theme.border};"
            f" border-radius: 6px; padding: 3px 6px; color: {theme.text}; }}"
            f"QLineEdit:focus {{ border-color: {theme.accent}; }}"
        )
        for _chip in self._hist_chips.values():
            _chip.setStyleSheet(
                f"QPushButton {{ background: transparent; border: 1px solid {theme.border};"
                f" border-radius: 10px; padding: 0 8px; font-size: 11px; color: {theme.text2}; }}"
                f"QPushButton:hover {{ color: {theme.text}; }}"
                f"QPushButton:checked {{ background: {theme.accent};"
                f" border-color: {theme.accent}; color: {theme.on_accent}; }}"
            )
        # The card carries its own scrollbar style. Inside the calendar app it
        # inherited one from the application stylesheet; as its own window
        # (assistant.thinking_hud) there is no application stylesheet to
        # inherit, and the native scrollbar's arrow buttons drew outside the
        # card's rounded corners.
        self._scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {theme.bg}; border: none; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 8px;"
            f" border: none; margin: 4px 2px 4px 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {theme.border};"
            f" border-radius: 4px; min-height: 30px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: {theme.text2}; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}"
            f"QScrollBar:horizontal {{ height: 0; }}"
        )
        self._body.setStyleSheet(f"background-color: {theme.bg};")
        self._working.setStyleSheet("background: transparent;")
        self._working_lbl.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        self._empty.setStyleSheet(f"color: {theme.text2}; background: transparent;")
        self._spinner.set_color(theme.accent)
        if self._rail is not None:
            self._rail.apply_theme(theme)
        for row in self._rows:
            row.apply_theme(theme)
        for notice in self._notices:
            notice.apply_theme(theme)
        if self._result_card is not None:
            self._result_card.apply_theme(theme)
        effect = self.graphicsEffect()
        if isinstance(effect, QGraphicsDropShadowEffect):
            effect.setColor(QColor(0, 0, 0, 150 if dark else 60))

        # The new view's persistent widgets. apply_theme on the PANEL takes a
        # bool and builds a _Theme; on a child it takes the _Theme. Mixing them
        # is silent until first use, so rows get `theme`, never `dark`.
        for _row in getattr(self, "_llm_rows", []):
            _row.apply_theme(theme)
        if hasattr(self, "_llm_count"):
            self._llm_count.setStyleSheet(f"color: {theme.text2}; background: transparent;")
            self._llm_empty.setStyleSheet(f"color: {theme.text2}; background: transparent;")
            self._llm_btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {theme.text2};"
                f" font-size: 11px; }} QPushButton:hover {{ color: {theme.text}; }}")
            for _c in self._llm_chips.values():
                _c.setStyleSheet(
                    f"QPushButton {{ background: transparent; border: 1px solid {theme.border};"
                    f" border-radius: 9px; padding: 0 7px; color: {theme.text2}; font-size: 10px; }}"
                    f"QPushButton:checked {{ background: {theme.accent}; color: {theme.on_accent};"
                    f" border-color: {theme.accent}; }}")
            self._llm_clear.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {theme.destructive};"
                f" font-size: 10px; }} QPushButton:hover {{ text-decoration: underline; }}")
