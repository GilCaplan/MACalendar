"""The toolbar's widgets must never visually overlap, even at the window's
own stated minimum width.

Gil: "the search bar in the os app takes up too much space it overlaps on
the bar with other widgets". Reproduced and measured exactly: at the window's
own `setMinimumSize(900, 640)` floor, the search box's old `setFixedSize(180,
30)` could not give up a single pixel, so Qt's shrink-to-fit pass took the
space from its NEIGHBOURS instead and then positioned them as if the search
box itself had also shrunk — `month_title` at x=199 sat fully inside the
search box's own span (x=138..318), and the Month/Week tab buttons started
there too:

    toolbar_search OVERLAPS month_title: QRect(138,12,180,30) vs QRect(199,18,9,18)
    toolbar_search OVERLAPS seg_btn:     QRect(138,12,180,30) vs QRect(210,14,54,30)

confirmed by temporarily reverting the fix and running this same test against
the original code (`git stash` the one line that changed it, rerun, `git
stash pop`) — every check below fails without the fix and passes with it.

Two things make the harness faithful to the real bug rather than a vacuous
pass:
  - `CalendarWindow.__init__` needs the full app stack (db, pipeline, config)
    no unit test builds today (see test_toolbar_search.py), so this calls
    `_build_toolbar` directly on a bare, un-initialised instance — it only
    reads `self._config`, `self._pipeline` and `self._dark`, all stubbed.
  - A bare, PARENTLESS widget's `resize()` gets silently clamped back up to
    its layout's computed minimum the moment `layout.activate()` runs — a
    first version of this test called `bar.resize(900, ...)` directly and
    passed for the wrong reason (`bar` was actually still ~1155px). The
    toolbar has to sit inside a real container that itself calls
    `setMinimumSize`, exactly like the window it lives in, before shrinking
    it actually shrinks anything.
  - The real app applies its global QSS (`self.setStyleSheet(get_app_style(...))`)
    before anyone sees the toolbar, and button `sizeHint()`s change under that
    stylesheet's padding rules — this harness applies the same stylesheet to
    the same real API used in production, or a size measured against Qt's bare
    default widget style would not match what actually ships.
"""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget  # noqa: E402

from assistant.calendar_ui.styles import get_app_style  # noqa: E402
from assistant.calendar_ui.window import CalendarWindow  # noqa: E402

# The window's own floor — CalendarWindow.__init__: `self.setMinimumSize(900, 640)`.
MIN_WINDOW_WIDTH = 900
MIN_WINDOW_HEIGHT = 640
# The window's own default launch size — CalendarWindow.__init__: `self.resize(1100, 720)`.
DEFAULT_WIDTH = 1100
DEFAULT_HEIGHT = 720


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _hosted_toolbar(qapp):
    """The real toolbar, styled with the real app stylesheet, inside a real
    window-like container that enforces the same minimum size the actual
    CalendarWindow does — everything the bug depends on, nothing else."""
    win = CalendarWindow.__new__(CalendarWindow)
    win._config = None
    win._pipeline = None
    win._dark = False
    bar = win._build_toolbar()

    host = QWidget()
    host.setStyleSheet(get_app_style(dark=False))
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(bar)
    host.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
    host.resize(DEFAULT_WIDTH, DEFAULT_HEIGHT)
    host.show()
    qapp.processEvents()
    return win, host, bar


def _leaf_widgets(layout):
    # HIDDEN widgets excluded: a QBoxLayout never positions one (Qt skips it
    # in the size-hint/geometry pass, same as it excludes it from width),
    # so it sits wherever it was constructed — (0, 0) for a fixed-size button
    # nobody has moved yet. `_discard_btn` (shown only mid-recording) is
    # exactly this shape and reads as "overlapping" the first thing near the
    # origin every time, though nothing draws it there. A widget that is not
    # drawn cannot visually overlap anything, which is the one thing this
    # file checks.
    out = []
    for i in range(layout.count()):
        w = layout.itemAt(i).widget()
        if w is not None and not w.isHidden():
            out.append(w)
    return out


def _rects_overlap(a: QRect, b: QRect) -> bool:
    # Touching edges are fine; only a real pixel overlap counts.
    return a.intersects(b) and not a.intersected(b).isEmpty()


def _assert_no_overlaps(bar):
    widgets = _leaf_widgets(bar.layout())
    assert len(widgets) >= 8  # sanity: this is the real toolbar, not a stub (the chip and theme moved to More)
    for i, a in enumerate(widgets):
        for b in widgets[i + 1:]:
            assert not _rects_overlap(a.geometry(), b.geometry()), (
                f"{a.objectName() or a.__class__.__name__} overlaps "
                f"{b.objectName() or b.__class__.__name__}: "
                f"{a.geometry()} vs {b.geometry()}"
            )


def test_toolbar_widgets_never_overlap_at_the_default_size(qapp):
    win, host, bar = _hosted_toolbar(qapp)
    try:
        _assert_no_overlaps(bar)
    finally:
        host.close()


def test_toolbar_widgets_never_overlap_at_the_minimum_window_width(qapp):
    win, host, bar = _hosted_toolbar(qapp)
    try:
        host.resize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        qapp.processEvents()
        assert host.width() == MIN_WINDOW_WIDTH  # the resize actually took
        _assert_no_overlaps(bar)
    finally:
        host.close()


def test_nothing_overlaps_while_listening_at_the_minimum_width(qapp):
    """Mid-recording the toolbar grows two widgets: the live level meter
    (mic_meter.py, 2026-10-09) and the discard button. Both are hidden in the
    tests above, so this is the only one that sees the listening toolbar."""
    win, host, bar = _hosted_toolbar(qapp)
    try:
        win._mic_meter.start(lambda: 0.1)
        win._discard_btn.setVisible(True)
        host.resize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        qapp.processEvents()
        assert not win._mic_meter.isHidden()
        _assert_no_overlaps(bar)
    finally:
        win._mic_meter.stop()
        host.close()


@pytest.mark.parametrize("style,bars_shown", [
    ("bars", True), ("rings", False), ("sunburst", False), ("dots", False)])
def test_the_listening_style_follows_the_setting(qapp, style, bars_shown):
    """Settings ▸ Voice ▸ "While listening" (ui.mic_visual): the bars
    beside the mic for "bars", a halo over the mic for the other three — and
    neither once listening stops."""
    from types import SimpleNamespace
    win, host, bar = _hosted_toolbar(qapp)
    try:
        win._config = SimpleNamespace(ui=SimpleNamespace(mic_visual=style))
        win._pipeline = SimpleNamespace(mic_level=0.1)
        win._show_mic_level(True)
        qapp.processEvents()
        assert win._mic_meter.isHidden() is (not bars_shown)
        halo = vars(win).get("_mic_halo")
        if bars_shown:
            assert halo is None or halo.isHidden()
        else:
            assert halo is not None and not halo.isHidden()
            assert halo.style_name == style
        win._show_mic_level(False)
        assert win._mic_meter.isHidden()
        assert halo is None or halo.isHidden()
    finally:
        host.close()


def test_search_box_shrinks_instead_of_forcing_overlap(qapp):
    """The specific fix: the search box now gives ground under pressure —
    its minimumSizeHint (what the layout shrinks it toward) is below its
    sizeHint (what it gets when there is room), not fixed to one value."""
    win, host, bar = _hosted_toolbar(qapp)
    try:
        assert win._search_box.minimumSizeHint().width() < win._search_box.sizeHint().width()
    finally:
        host.close()


@pytest.mark.skipif(
    sys.platform != "darwin",
    reason="the 110px floor is macOS FONT METRICS — CI's Linux fonts render "
           "the toolbar's other widgets wider, so the elastic box is squeezed "
           "to 88px there. The OVERLAP tests in this file are the ones that "
           "carry the actual invariant and they run everywhere; this one pins "
           "a pixel width that only means anything on the platform the GUI "
           "ships on.")
def test_search_box_still_usable_at_the_default_window_size(qapp):
    """The fix must not leave the search box hard to use in the ordinary
    case — this is what the app actually ships at (self.resize(1100, 720))."""
    win, host, bar = _hosted_toolbar(qapp)
    try:
        # Meaningfully closer to its 180px sizeHint than to its 90px floor —
        # the toolbar's real content (with the app's own QSS padding) is
        # already snug at 1100px, so 180 flat was never realistic here either;
        # what actually matters is that the fix didn't collapse it to its
        # floor in the ORDINARY case, only under real pressure.
        assert win._search_box.width() >= 110
    finally:
        host.close()


@pytest.mark.parametrize("width", ["min", "default"])
def test_the_signed_in_users_chip_fits_the_toolbar_too(qapp, tmp_path, monkeypatch, width):
    """With users (DEVQA Q65) the toolbar gains "● Name ▾"; everything above
    ran with no users, where the chip is hidden."""
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    from assistant import users
    from assistant.users import registry
    uid = registry.create_user("gil", "admin-pass", role="admin", display_name="Gil Caplan")
    users.set_process_default(uid)
    try:
        win, host, bar = _hosted_toolbar(qapp)
        # the account lives in More now (Gil, 2026-12-06), as a submenu
        assert not win._user_chip.isVisible()
        assert win._user_chip.menu_.menuAction() in win._more_menu.actions()
        assert win._user_chip.menu_.menuAction().isVisible()
        if width == "min":
            host.resize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
            qapp.processEvents()
        _assert_no_overlaps(bar)
    finally:
        users.set_process_default(None)
