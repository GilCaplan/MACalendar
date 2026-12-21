"""The assistant's thinking HUD — its own app.

The trace used to be drawn inside the calendar window, which meant you only
saw what the assistant did if you happened to be looking at the calendar. But
a command spoken to the phone is usually given *while doing something else* —
the whole point of talking to it — and the calendar app may not even be
running. So this is a separate process: a small always-on-top card that floats
over whatever you are actually working in, fed by `assistant.trace_bus`.

    python -m assistant.thinking_hud

It is started alongside the API server by `Launch Calendar.command`. It draws
the same `ThinkingPanel` widget the calendar app used to embed, so the Mac's
timeline and the iPhone's stay identical.

Behaviour: it appears by itself when a command starts, fills in live, and
fades away a few seconds after it finishes (`ui.thinking_hide_after_sec`, 6 by
default; 0 keeps it until closed). It stays while the pointer is over it and
when the result needs you — an error, a word to fix, a question, a queued
command, a Revert — because a card that stayed after every command cluttered
the screen (Gil, 2026-10-29: "the review panel kinda clutters and gets in the
way"). The menu bar's Show thinking card brings it back with its history.
Closing hides it until reopened; right-click quits.
"""

from __future__ import annotations

import json
import logging
import os
import sys

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
)
from PyQt6.QtGui import QAction, QCursor, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QLineEdit,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from assistant import trace_bus
from assistant.calendar_ui.thinking_panel import ThinkingPanel
from assistant.config import THINKING_HIDE_MAX_SEC

logger = logging.getLogger(__name__)

POLL_MS = 120                    # how often the bus is tailed
SHADOW_MARGIN = 26               # room around the panel for its drop shadow
SCREEN_MARGIN = 24               # gap from the screen edge

# It should read as "there, but not what you are on": slightly see-through
# while you carry on working, solid the moment you look at it. Kept high —
# at 0.86 a busy page behind it bled through the card and the trace became
# hard to read, which defeats the point of showing it.
IDLE_OPACITY = 0.94
HOVER_OPACITY = 1.0
FADE_MS = 140
FADE_AWAY_MS = 400   # the auto-hide's fade (ui.thinking_hide_after_sec)

# Where the user dragged it, if they did. Kept out of config.yaml: it is window
# state, not a setting, and it changes every time the card is moved.
STATE_PATH = os.environ.get("MACALENDAR_HUD_STATE") or os.path.expanduser(
    "~/.assistant_tools/hud_position.json")


def _load_position() -> tuple[int, int] | None:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return int(d["x"]), int(d["y"])
    except Exception:
        return None


def _save_position(x: int, y: int) -> None:
    try:
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"x": int(x), "y": int(y)}, f)
        os.replace(tmp, STATE_PATH)
    except Exception:
        pass


# A press that wanders less than this is a click, not a drag.
DRAG_SLOP = 4


class _DragFilter(QObject):
    """Drag the frameless window by its header, the way a title bar would."""

    def __init__(self, window: ThinkingHUD) -> None:
        super().__init__(window)
        self._window = window
        self._grab: QPoint | None = None
        self._origin: QPoint | None = None

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.globalPosition().toPoint()
            self._grab = self._origin - self._window.frameGeometry().topLeft()
        elif event.type() == QEvent.Type.MouseMove and self._grab is not None:
            self._window.move(event.globalPosition().toPoint() - self._grab)
        elif event.type() == QEvent.Type.MouseButtonRelease and self._grab is not None:
            moved = (event.globalPosition().toPoint() - self._origin).manhattanLength()
            self._grab = self._origin = None
            # Only a real drag pins the card. A stray click on the header used
            # to save a position and silently opt out of corner parking for good.
            if moved >= DRAG_SLOP:
                pos = self._window.pos()
                _save_position(pos.x(), pos.y())
                self._window.mark_moved()
        return False


class ThinkingHUD(QWidget):
    """Top-level, always on top, and never steals focus.

    `WA_ShowWithoutActivating` is what makes it usable: the card appearing must
    not take the keyboard away from whatever you were typing in when you spoke
    to the assistant.
    """

    def __init__(self, config=None) -> None:
        super().__init__(None)
        self._config = config
        self._dark = (getattr(config, "theme", "dark") == "dark") if config else True
        self._moved = _load_position() is not None
        self._current_run: str | None = None
        self._dismissed_run: str | None = None
        # Only sticky while something can bring it back — see
        # allow_reappear_without_tray().
        self._sticky_hide = True

        # Deliberately NOT Qt.Tool: on macOS a tool window hides whenever its
        # application is not the active one, and this app is never active (it
        # is an accessory with no Dock icon), so a Tool window is invisible in
        # exactly the situation the HUD exists for.
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Assistant thinking")
        # Read-only until you deliberately use it. The card is something you
        # glance at while working in something else, so nothing inside it may
        # accept the keyboard: its buttons still take clicks, but a click never
        # moves the caret out of whatever you were typing in. Without this,
        # clicking anywhere on the card — or the card merely appearing under a
        # pointer — pulled focus and the next keystroke went into the void.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN)
        self.panel = ThinkingPanel(self, dark=self._dark)
        self.panel.closed.connect(self._on_panel_closed)
        self.panel.retry_requested.connect(self._on_retry)
        self.panel.open_requested.connect(self._on_open_item)
        self.panel.revert_requested.connect(self._on_revert)
        self.panel.resized.connect(self._fit)
        lay.addWidget(self.panel)
        self.panel.show()          # the panel hides itself on construction
        self._make_read_only()

        self._drag = _DragFilter(self)
        self.panel.header_widget.installEventFilter(self._drag)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setWindowOpacity(IDLE_OPACITY)

        # Fades the card away a while after a command finishes (see the
        # module docstring); stopped by a new command and by the pointer.
        self._auto_hide = QTimer(self)
        self._auto_hide.setSingleShot(True)
        self._auto_hide.timeout.connect(self._hide_if_idle)
        self._hold = False              # the result on screen needs the user
        self._fade_away = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_away.setDuration(FADE_AWAY_MS)
        self._fade_away.setEasingCurve(QEasingCurve.Type.InCubic)
        # The hide rides its own timer rather than the animation's finished
        # signal: Qt's animation clock can stall (seen under the offscreen
        # platform), and a card that never finishes fading never goes.
        self._fade_away_done = QTimer(self)
        self._fade_away_done.setSingleShot(True)
        self._fade_away_done.timeout.connect(self._faded_away)

        self._fit()
        self.hide()

    # ------------------------------------------------------------- presence

    #: A result with any of these is left on screen: it asks something of
    #: the user, and a card that fades away would hide the question.
    NEEDS_YOU = ("error", "needs_edit", "confirm_create")

    def _hide_after_sec(self) -> float:
        ui = getattr(self._config, "ui", None)
        try:
            secs = float(getattr(ui, "thinking_hide_after_sec", 6))
        except (TypeError, ValueError):
            return 6.0
        if secs != secs:                # NaN
            return 6.0
        return min(THINKING_HIDE_MAX_SEC, max(0.0, secs))

    @staticmethod
    def _needs_you(res: dict, steps=()) -> bool:
        """The result asks something of the user: an error, a word to fix
        (needs_edit, or the advisory chips uncertain_words draws), a create
        question, a queued command, or a Revert from the background check."""
        return (res.get("parse") in ThinkingHUD.NEEDS_YOU
                or bool(res.get("pending_id")) or bool(res.get("error"))
                or bool(res.get("uncertain_words"))
                or any((st.get("data") or {}).get("revert") for st in steps))

    # The card's own record of where the run on it stands. Not the panel's
    # `running`: a late background step flips that back to running though
    # the command is done.
    _done = False

    def _on_begin(self) -> None:
        """A run starts on the card — however it arrived (begin, an orphan
        step or boundary, a whole-run trace)."""
        self._auto_hide.stop()
        self._cancel_fade_out()
        self._hold = False
        self._done = False

    def _on_result(self, res: dict, steps=()) -> None:
        """A command's result is on the card: arm the fade, or hold it."""
        self._done = True
        self._hold = self._hold or self._needs_you(res, steps)
        self._arm_auto_hide()

    def _on_step(self, step: dict) -> None:
        """A step after the result is the background check speaking: it
        restarts the countdown, and a Revert holds the card for the user."""
        if self._needs_you({}, (step,)):
            self._hold = True
            self._auto_hide.stop()
        elif self._done:
            self._arm_auto_hide()

    def _arm_auto_hide(self) -> None:
        secs = self._hide_after_sec()
        if secs <= 0 or self._hold or not self._done or not self.isVisible():
            self._auto_hide.stop()
            return
        self._auto_hide.start(int(secs * 1000))

    # Set by enterEvent / leaveEvent: what the card was told, not Qt's
    # underMouse(), which reads a pointer position left over from elsewhere.
    _hovered = False

    def _hide_if_idle(self) -> None:
        if self._hovered:
            return                      # leaveEvent re-arms it
        if getattr(self.panel, "_view", "timeline") not in ("timeline", "graph"):
            self._arm_auto_hide()       # reading History or the LLM log: later
            return
        # Fade, then hide. Not _on_panel_closed: fading is not closing, so
        # the next command brings the card back.
        self._fade.stop()
        self._fade_away.stop()
        self._fade_away.setStartValue(self.windowOpacity())
        self._fade_away.setEndValue(0.0)
        self._fade_away.start()
        self._fade_away_done.start(FADE_AWAY_MS)

    def _faded_away(self) -> None:
        self.hide()
        self.setWindowOpacity(IDLE_OPACITY)

    def _cancel_fade_out(self) -> None:
        if self._fade_away_done.isActive():
            self._fade_away_done.stop()
            self._fade_away.stop()
            self.setWindowOpacity(IDLE_OPACITY)

    def _follow_every_space(self) -> None:
        """Show on every Space, including over another app's full-screen window.

        Without this the card belongs to the Space it was created on: switch to
        a full-screen app — which is exactly when you are working in something
        else and want to see what the assistant did — and it is simply not
        there. Cocoa-only, so it is best effort; without pyobjc the HUD still
        works, it just stays on its own Space.
        """
        # winId() is a real NSView pointer only under the Cocoa platform. Under
        # the offscreen platform the tests use there is no NSWindow behind it,
        # and handing that pointer to pyobjc segfaults the interpreter.
        if QApplication.platformName() != "cocoa":
            return
        try:
            import ctypes

            import objc
            from AppKit import (
                NSWindowCollectionBehaviorCanJoinAllSpaces,
                NSWindowCollectionBehaviorFullScreenAuxiliary,
                NSWindowCollectionBehaviorStationary,
            )
            view = objc.objc_object(c_void_p=ctypes.c_void_p(int(self.winId())))
            window = view.window()
            if window is None:
                return
            window.setCollectionBehavior_(
                NSWindowCollectionBehaviorCanJoinAllSpaces
                | NSWindowCollectionBehaviorFullScreenAuxiliary
                | NSWindowCollectionBehaviorStationary
            )
        except Exception as exc:
            logger.debug("Could not make the HUD span Spaces: %s", exc)

    def _order_front_without_activating(self) -> None:
        """Put the card in front without making this app frontmost.

        Cocoa's orderFront_ does exactly that; Qt's raise_() goes through
        makeKeyAndOrderFront on some paths and takes the keyboard with it.
        Best effort — without pyobjc the window is already top-most from
        WindowStaysOnTopHint, it simply may not jump above a sibling.
        """
        if QApplication.platformName() != "cocoa":
            return
        try:
            import ctypes

            import objc
            from AppKit import NSFloatingWindowLevel

            view = objc.objc_object(c_void_p=ctypes.c_void_p(int(self.winId())))
            window = view.window()
            if window is None:
                return
            window.setLevel_(NSFloatingWindowLevel)
            window.orderFront_(None)
        except Exception as exc:
            logger.debug("Could not order the HUD front without activating: %s", exc)

    def _fade_to(self, opacity: float) -> None:
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(opacity)
        self._fade.start()

    def enterEvent(self, event):            # noqa: N802 - Qt naming
        self._fade_to(HOVER_OPACITY)
        self._hovered = True
        self._auto_hide.stop()
        self._cancel_fade_out()
        super().enterEvent(event)

    def leaveEvent(self, event):            # noqa: N802 - Qt naming
        self._fade_to(IDLE_OPACITY)
        self._hovered = False
        self._arm_auto_hide()
        super().leaveEvent(event)

    # ----------------------------------------------------------- geometry

    def mark_moved(self) -> None:
        self._moved = True

    def _fits(self, pos: tuple[int, int], area) -> bool:
        """Is there room for the card anywhere near where it was left?"""
        return area.width() >= self.width() and area.height() >= self.height()

    def _make_read_only(self) -> None:
        """Stop anything inside the card from accepting the keyboard.

        setFocusPolicy on the window alone does not reach its children, and a
        QPushButton defaults to StrongFocus — so clicking Close or Retry took
        the caret out of whatever was being typed. Buttons still receive their
        clicks; they just never become the focus widget.

        Re-run whenever the panel grows, because trace steps are added as they
        arrive and a widget built after construction would miss the sweep.
        """
        self.panel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for child in self.panel.findChildren(QWidget):
            if isinstance(child, QLineEdit):
                # A text field is the one thing here that *must* take the
                # keyboard, or it cannot be typed into — which is exactly what
                # NoFocus did to the history search box. ClickFocus is the
                # distinction that matters: it accepts focus when you click it
                # and never grabs it when the card merely appears, which is
                # what "read-only until you use it" was supposed to mean.
                child.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            else:
                child.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _fit(self) -> None:
        self.setFixedSize(self.panel.width() + 2 * SHADOW_MARGIN,
                          self.panel.height() + 2 * SHADOW_MARGIN)
        self._make_read_only()
        self._park()

    def _park(self) -> None:
        """Sit in the configured screen corner — unless the user moved it,
        in which case leave it where they put it, as far as the screen allows."""
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        if self._moved:
            saved = _load_position()
            if saved and self._fits(saved, area):
                # Clamped, not trusted: a position saved against a screen you no
                # longer have — an unplugged monitor, a resolution change — left
                # the card drawn off the edge, invisible, with nothing to say so.
                x = min(max(saved[0], area.left()), area.right() + 1 - self.width())
                y = min(max(saved[1], area.top()), area.bottom() + 1 - self.height())
                self.move(int(x), int(y))
                return
            self._moved = False        # it cannot fit at all — back to the corner
        corner = getattr(getattr(self._config, "ui", None), "thinking_corner", "bottom-right")
        # The shadow margin is already transparent padding inside the window, so
        # it counts toward the gap from the edge — but never let it push the
        # window off the screen, which a margin smaller than the shadow would.
        m = max(0, SCREEN_MARGIN - SHADOW_MARGIN)
        x = area.left() + m if corner.endswith("left") else area.right() + 1 - self.width() - m
        y = area.top() + m if corner.startswith("top") else area.bottom() + 1 - self.height() - m
        self.move(max(area.left(), int(x)), max(area.top(), int(y)))

    # -------------------------------------------------------------- feeding

    def apply_llm_calls(self, calls: list) -> None:
        """New model calls arrived — refresh the console if it is open.

        Only when it is OPEN. The console reads the log fresh each time it is
        shown, so a background refresh while the user is looking at the
        timeline would rebuild rows nobody is watching, on every poll, at 120
        ms. The log is durable; the view catches up when it is opened.
        """
        if not calls:
            return
        try:
            if getattr(self.panel, "_view", "timeline") == "llm":
                self.panel._load_llm()
        except Exception as exc:
            logger.debug("LLM console refresh failed: %s", exc)

    def apply_entry(self, entry: dict) -> None:
        """Render one bus line. See assistant/trace_bus.py for the shapes."""
        kind = entry.get("kind", "trace")
        run = entry.get("run")
        if kind == "trace":
            # A streamed run ALSO writes a whole-run `trace` line at the end,
            # so History has something durable to read back. Rendering it again
            # would replay the command the user just watched arrive.
            # getattr, not attribute access: _start creates this list, so on
            # the very first entry it does not exist yet — and an AttributeError
            # here is swallowed by the reader's try/except, which silently drops
            # the entry and the card never appears at all.
            if run and run in getattr(self, "_rendered_runs", ()):
                return
            self._on_begin()
            self.panel.begin(source=entry.get("source") or "mac")
            for step in entry.get("steps") or []:
                self.panel.add_step(step)
            res = entry.get("result") or {}
            # A finished run carries its boundaries in the result payload rather
            # than as separate lines; replay them so a run published all at once
            # draws the same strip a streamed one does.
            if res.get("transcript"):
                self.panel.set_input(res["transcript"])
            for b in res.get("boundaries") or []:
                self.panel.add_boundary(b)
            self.panel.finish(res)
            self._start(run)
            self._on_result(res, entry.get("steps") or ())
        elif kind == "begin":
            self._on_begin()
            self.panel.begin(source=entry.get("source") or "mac")
            self._start(run)
        elif kind == "step":
            # A trim can rewrite the file between the producer's begin and our
            # poll, so a step for a run we never saw open starts one.
            if run != self._current_run:
                self._on_begin()
                self.panel.begin(source=entry.get("source") or "mac")
                self._start(run)
            step = entry.get("step") or {}
            self.panel.add_step(step)
            self._on_step(step)
        elif kind == "boundary":
            # Same tolerance as a step: a trim between the producer's begin and
            # our poll can leave us seeing a boundary for a run we never opened.
            if run != self._current_run:
                self._on_begin()
                self.panel.begin(source=entry.get("source") or "mac")
                self._start(run)
            self.panel.add_boundary(entry.get("boundary") or {})
        elif kind == "result":
            if run == self._current_run:
                res = entry.get("result") or {}
                if res.get("transcript"):
                    self.panel.set_input(res["transcript"])
                self.panel.finish(res)
                self._on_result(res)

    def _start(self, run: str | None) -> None:
        """A new run has begun. Appear only if appearing is warranted.

        This used to show the card unconditionally, "even if the last one was
        closed" — so it reappeared for every command, re-parked itself, and
        faded in over whatever you were doing. Two changes:

        - Already open? Do nothing but keep feeding it. The timeline updates
          underneath you instead of the window being torn down and rebuilt in
          front of you.
        - Closed by hand? Stay closed. Closing it is an instruction, not a
          per-command dismissal, and it survives until you reopen from the menu.

        The panel is fed either way — panel.begin() runs in apply_entry before
        this — so a command that happens while the card is closed is still in
        the history when you next open it.
        """
        # Remember which runs have been DRAWN. A streamed run also writes a
        # trailing whole-run `trace` line so History has something durable to
        # read back, and without this the card would replay the command the
        # user just watched arrive.
        seen = getattr(self, "_rendered_runs", None)
        if seen is None:
            seen = self._rendered_runs = []
        if run:
            seen.append(run)
            del seen[:-64]
        self._current_run = run
        if not self._enabled():
            return
        if self.isVisible():
            return                      # already up: update in place
        if self._dismissed_run is not None and self._sticky_hide:
            return                      # you closed it; it stays closed
        self._park()
        self._hovered = False           # Qt sends Enter if the pointer is there
        self.setWindowOpacity(0.0)
        self.show()
        # The NSWindow only exists once shown, and macOS resets the behaviour
        # when a window is re-shown, so this is re-applied on every appearance.
        self._follow_every_space()
        # Deliberately NOT raise_(). On macOS raising a window from an app that
        # is not frontmost pulls the whole app forward, which is what made the
        # card steal the keyboard mid-sentence: you speak a command, the card
        # appears, and the next thing you type goes nowhere. WindowStaysOnTopHint
        # already keeps it above everything, so raising bought nothing and cost
        # the thing the class docstring promises.
        self._order_front_without_activating()
        self.panel.show()
        # Under the pointer already? Then the user is looking at it; otherwise
        # it settles at the idle translucency and stays out of the way.
        self._fade_to(HOVER_OPACITY if self.underMouse() else IDLE_OPACITY)

    def _enabled(self) -> bool:
        ui = getattr(self._config, "ui", None)
        return bool(getattr(ui, "show_thinking", True)) if ui else True

    # -------------------------------------------------------------- actions

    def _on_panel_closed(self) -> None:
        # Sticky until reopened. Previously this only suppressed the run that
        # was on screen, so the very next command popped the card straight back
        # up and closing it achieved nothing.
        self._dismissed_run = self._current_run or "closed"
        self._auto_hide.stop()
        self._cancel_fade_out()
        self.hide()

    def allow_reappear_without_tray(self) -> None:
        """Fall back to the old behaviour when there is no menu bar item.

        Sticky hiding is only safe when something can un-hide it. If the tray
        failed to start, "Hide" going permanent would strand the card until the
        process restarts, so it reverts to reappearing on the next command.
        """
        self._sticky_hide = False

    def reopen(self) -> None:
        """Show the card again after it was closed, with its history intact.

        Asked for by hand, so no countdown left over from before hides it.
        """
        self._dismissed_run = None
        self._auto_hide.stop()
        self._cancel_fade_out()
        # Size to what is actually in it. Reopening skipped this, so an idle
        # card opened at whatever height the last run had left behind — a
        # one-line "press the mic" message in a half-screen of empty panel.
        self.panel.show()
        self._fit()
        self._park()
        self._hovered = False
        self.show()
        self._follow_every_space()
        self._order_front_without_activating()
        self._fade_to(IDLE_OPACITY)

    #: How long a "go to" waits for a calendar it had to start, and how often
    #: it knocks. The window builds in a few seconds; 30 is generous.
    _OPEN_TRIES = 30

    def _on_open_item(self, row: dict) -> None:
        """A "go to" button on a result card: tell the calendar window to show
        that row. The card is a separate process that talks to nothing, so this
        is the one thing it says, over the calendar's own local socket
        (`single_instance.tell`). A closed calendar is started first and asked
        again once it listens — the card floats over full-screen apps with the
        calendar closed, which is exactly when the button gets pressed."""
        from assistant import single_instance
        msg = {"do": "show_item", "kind": row.get("kind"), "id": row.get("id"),
               "date": row.get("date", ""), "title": row.get("title", "")}
        if single_instance.tell(single_instance.CALENDAR, msg):
            return
        if not self._start_calendar():
            return
        tries = {"n": 0}
        timer = QTimer(self)

        def _knock() -> None:
            tries["n"] += 1
            if single_instance.tell(single_instance.CALENDAR, msg) or tries["n"] >= self._OPEN_TRIES:
                timer.stop()
                timer.deleteLater()

        timer.timeout.connect(_knock)
        timer.start(1000)

    @staticmethod
    def _start_calendar() -> bool:
        """Start the calendar window for a "go to" pressed while it is closed.

        On a Mac, the launcher app by its bundle id (scripts/build_apps.sh),
        wherever the person put the apps. Elsewhere (the Linux PC), the window
        itself, as its menu entry runs it: this interpreter, `-m assistant.main`,
        from the checkout, detached so closing the card doesn't close it. It used
        to only log there, so the button did nothing with the calendar closed."""
        import platform
        import subprocess
        import sys
        if platform.system() == "Darwin":
            cmd, cwd = ["open", "-b", "com.macalendar.app.launcher"], None
        else:
            cmd = [sys.executable, "-m", "assistant.main"]
            cwd = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        try:
            subprocess.Popen(cmd, cwd=cwd, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            logger.warning("Could not start the calendar: %s", exc)
            return False
        return True

    def _on_retry(self, pending_id: int) -> None:
        """Re-run a command that was queued while the assistant was offline.

        The pipeline that can run it lives in another process, so this goes
        through the API server the phone already uses.
        """
        import threading

        def _post() -> None:
            try:
                import requests
                port = os.environ.get("MACALENDAR_API_PORT") or str(
                    getattr(getattr(self._config, "api", None), "port", 8080))
                key = getattr(getattr(self._config, "api", None), "key", None)
                from assistant.users import local_session as _ls
                requests.post(
                    f"http://127.0.0.1:{port}/pending/{pending_id}/retry",
                    headers={**({"X-API-Key": key} if key else {}), **_ls.headers()},
                    timeout=60,
                )
            except Exception as exc:
                logger.warning("Retry of pending command %s failed: %s", pending_id, exc)

        threading.Thread(target=_post, daemon=True, name="hud-retry").start()

    def _on_revert(self, specs: list) -> None:
        """Undo a destructive background patch by re-creating what it removed.

        Like retry, the write path lives in the API process, so each captured
        body is re-POSTed to the endpoint that first created it (POST /events or
        /todos). The GUI's change-poll picks the row back up."""
        import threading

        def _post() -> None:
            try:
                import requests
                port = os.environ.get("MACALENDAR_API_PORT") or str(
                    getattr(getattr(self._config, "api", None), "port", 8080))
                key = getattr(getattr(self._config, "api", None), "key", None)
                from assistant.users import local_session as _ls
                headers = {**({"X-API-Key": key} if key else {}), **_ls.headers()}
                for spec in specs or []:
                    path = "/events" if spec.get("kind") == "event" else "/todos"
                    requests.post(f"http://127.0.0.1:{port}{path}",
                                  json=spec.get("body") or {}, headers=headers, timeout=30)
            except Exception as exc:
                logger.warning("Revert failed: %s", exc)

        threading.Thread(target=_post, daemon=True, name="hud-revert").start()

    def _show_menu(self, pos) -> None:
        menu = QMenu(self)
        hide = QAction("Hide", menu)
        hide.triggered.connect(self._on_panel_closed)
        menu.addAction(hide)
        reset = QAction("Reset position", menu)

        def _reset() -> None:
            self._moved = False
            try:
                os.remove(STATE_PATH)
            except OSError:
                pass
            self._park()
        reset.triggered.connect(_reset)
        menu.addAction(reset)
        menu.addSeparator()
        quit_action = QAction("Quit thinking HUD", menu)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(quit_action)
        menu.exec(QCursor.pos())

    # ---------------------------------------------------------------- theme

    def set_dark(self, dark: bool) -> None:
        if dark != self._dark:
            self._dark = dark
            self.panel.apply_theme(dark)


class _BusReader:
    """Tails the bus, and notices when config.yaml changes underneath it.

    The calendar app's Settings dialog writes the theme and the HUD's corner;
    re-reading them here is what makes those settings take effect without
    restarting a second app the user did not know they were running.
    """

    def __init__(self, hud: ThinkingHUD, config_path: str) -> None:
        self._hud = hud
        self._path = config_path
        # The Mac's signed-in person (DEVQA Q65): their History, their live
        # commands. Adopted BEFORE the offsets, which are into their bus.
        from assistant.users import local_session
        local_session.adopt()
        self._session_mtime = self._session_stat()
        self._offset = trace_bus.size()      # only what happens from now on
        # A SECOND OFFSET for the LLM stream. trace_bus.read_since closes over
        # the module-global BUS_PATH and takes no path argument, and this
        # reader holds one scalar offset — so two streams need two offsets,
        # tracked separately. Seeded the same way: only what happens from now.
        from assistant import llm_bus as _llm_bus
        self._llm_offset = _llm_bus.size()
        self._cfg_mtime = self._mtime()

    def _mtime(self) -> float:
        try:
            return os.path.getmtime(self._path)
        except OSError:
            return -1.0

    @staticmethod
    def _session_stat() -> float:
        from assistant.users import local_session
        try:
            return os.path.getmtime(local_session.path())
        except OSError:
            return -1.0

    def _follow_session(self) -> None:
        """Someone else signed in at the Mac: switch to their bus, from now."""
        m = self._session_stat()
        if m == self._session_mtime:
            return
        self._session_mtime = m
        from assistant import llm_bus as _llm_bus
        from assistant.users import local_session
        local_session.adopt()
        self._offset = trace_bus.size()
        self._llm_offset = _llm_bus.size()

    def poll(self) -> None:
        # A liveness beat for `assistant doctor`, throttled well below the
        # 120ms poll so it costs nothing.
        import time as _t
        if _t.time() - getattr(self, "_last_beat", 0) > 5:
            self._last_beat = _t.time()
            try:
                from assistant.heartbeat import beat
                beat("hud")
            except Exception:
                pass
        self._follow_session()
        # The LLM stream, drained first so a call that a step refers to is
        # already in the console when the step arrives.
        try:
            from assistant import llm_bus as _llm_bus
            calls, self._llm_offset = _llm_bus.read_since(self._llm_offset)
            if calls:
                self._hud.apply_llm_calls(calls)
        except Exception as exc:
            logger.debug("LLM stream poll failed: %s", exc)

        entries, self._offset = trace_bus.read_since(self._offset)
        for entry in entries:
            try:
                self._hud.apply_entry(entry)
            except Exception as exc:         # a malformed line must not kill the HUD
                # Warning, not debug: a KeyError in the result card hid here
                # unnoticed, dropping every command with a doubted word from
                # the card (found 2026-10-29).
                logger.warning("Could not draw a trace entry (%s): %s",
                               entry.get("kind"), exc, exc_info=True)

        m = self._mtime()
        if m != self._cfg_mtime:
            self._cfg_mtime = m
            try:
                from assistant.config import load_config
                cfg = load_config(self._path)
            except Exception:
                return
            self._hud._config = cfg
            self._hud.set_dark(cfg.theme == "dark")
            self._hud._arm_auto_hide()      # a new fade delay, or none
            if not self._hud._enabled():
                self._hud.hide()



def needs_own_icon() -> bool:
    """Show the ✦? Only while MACalendar Server's menu — which has the card's
    Show/Hide — is not there (its heartbeat is stale or missing)."""
    try:
        from assistant.heartbeat import is_fresh
        return not is_fresh("host", within=15)
    except Exception:
        return True

def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Assistant thinking HUD")
    parser.add_argument("--config", default="config.yaml")
    # Launching the app IS a request to see the card. Without this the HUD
    # starts invisible — it only appears when a command arrives — so clicking
    # the icon looked identical to the app failing to start, which is exactly
    # how it was reported. Closing the card is still sticky; this only says
    # that an explicit launch is not a "closed" state.
    parser.add_argument("--show", action="store_true",
                        help="show the card immediately instead of waiting for a command")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s")

    try:
        from assistant.config import load_config
        config = load_config(args.config)
    except Exception as exc:
        logger.warning("Running with defaults — could not read %s: %s", args.config, exc)
        config = None

    app = QApplication(sys.argv if argv is None else [sys.argv[0]])
    # No Dock icon and no menu bar: this is an overlay, not something you
    # switch to. Best effort — without pyobjc it simply shows up in the Dock.
    try:
        from AppKit import NSApp, NSApplicationActivationPolicyAccessory
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    except Exception:
        pass
    app.setQuitOnLastWindowClosed(False)

    # One card per computer: opening it again shows the one that is running.
    from assistant import single_instance
    instance = single_instance.claim(single_instance.HUD)
    if instance is None:
        return 0
    app.aboutToQuit.connect(instance.release)

    hud = ThinkingHUD(config)

    # A menu bar item, because closing the card is now sticky and this app has
    # no Dock icon and no menu bar of its own — without somewhere to reopen
    # from, "Hide" would mean "gone until you restart the assistant".
    tray = None
    try:
        from assistant.calendar_ui import icons as _icons
        tray = QSystemTrayIcon(QIcon(_icons.pixmap("llm", size=18)), app)
        tray.setToolTip("Assistant thinking")
        tmenu = QMenu()
        show_act = QAction("Show thinking card", tmenu)
        show_act.triggered.connect(hud.reopen)
        tmenu.addAction(show_act)
        hide_act = QAction("Hide", tmenu)
        hide_act.triggered.connect(hud._on_panel_closed)
        tmenu.addAction(hide_act)
        tmenu.addSeparator()
        quit_act = QAction("Quit", tmenu)
        quit_act.triggered.connect(app.quit)
        tmenu.addAction(quit_act)
        tray.setContextMenu(tmenu)
        # Clicking the icon itself is the obvious gesture; make it the same as
        # "Show", since a menu you have to open to find one item is friction.
        tray.activated.connect(
            lambda reason: hud.reopen()
            if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
    except Exception as exc:
        logger.warning("No menu bar item (%s) — the card will reappear on the "
                       "next command instead of staying hidden", exc)
        hud.allow_reappear_without_tray()

    # ONE MACalendar icon in the menu bar (Gil, 2026-09-29: "there are two
    # icons, should be consolidated"). MACalendar Server's menu carries the
    # card's Show/Hide, so this ✦ steps aside while that app is alive (its
    # heartbeat), and comes back if it quits — the card must always have
    # somewhere to be reopened from. The server reaches the card through its
    # instance's socket: "show", "hide".
    def _on_hud_message(message: dict) -> None:
        if message.get("do") == "show":
            hud.reopen()
        elif message.get("do") == "hide":
            hud._on_panel_closed()
    instance.on_message(_on_hud_message)

    def _one_icon():
        if tray is not None:
            tray.setVisible(needs_own_icon())
    icon_timer = QTimer()
    icon_timer.timeout.connect(_one_icon)
    icon_timer.start(3000)
    _one_icon()
    if args.show:
        hud.reopen()

    reader = _BusReader(hud, args.config)
    timer = QTimer()
    timer.timeout.connect(reader.poll)
    timer.start(POLL_MS)

    logger.info("Thinking HUD listening on %s", trace_bus.BUS_PATH)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
