"""T26: a few tabs stay in the sidebar, the rest fold under More tabs."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


def _rows(layout):
    return [layout.itemAt(i).widget().text().strip() for i in range(layout.count())]


def _sidebar():
    app = QApplication.instance() or QApplication([])
    from assistant.calendar_ui.sidebar import Sidebar
    side = Sidebar()
    rows = {n: side.add_nav(n) for n in ("Calendar", "Tasks", "Timer", "Workout", "Account")}
    side.arrange([rows["Calendar"], rows["Tasks"], rows["Timer"]], [rows["Workout"], rows["Account"]])
    side.show()
    return app, side, rows


def test_the_rest_open_and_fold_on_a_click():
    _app, side, rows = _sidebar()
    assert _rows(side._nav) == ["Calendar", "Tasks", "Timer"]
    assert _rows(side._more) == ["Workout", "Account"]
    assert side.more_btn.isVisible() and not rows["Workout"].isVisible() and rows["Timer"].isVisible()
    QTest.mouseClick(side.more_btn, Qt.MouseButton.LeftButton)
    assert rows["Workout"].isVisible()
    QTest.mouseClick(side.more_btn, Qt.MouseButton.LeftButton)
    assert not rows["Workout"].isVisible()


def test_a_switched_off_tab_stays_off_wherever_it_is_moved():
    _app, side, rows = _sidebar()
    rows["Workout"].setVisible(False)
    side.arrange([rows["Calendar"], rows["Workout"]], [rows["Tasks"], rows["Timer"], rows["Account"]])
    assert not rows["Workout"].isVisible() and rows["Workout"].isHidden()
    side.open_more(True)
    assert rows["Tasks"].isVisible()


def test_nothing_under_more_means_no_more_row():
    _app, side, rows = _sidebar()
    rows["Workout"].setVisible(False)
    rows["Account"].setVisible(False)
    side.open_more(False)
    assert not side.more_btn.isVisible()


def test_the_phone_and_the_computer_start_with_the_same_tabs():
    from assistant.config import UIConfig
    from tests.unit._ios_sources import ios_source
    assert f'standard = "{",".join(UIConfig().front_tabs)}"' in ios_source("FeatureRegistry.swift")


def test_the_window_pins_what_settings_say_and_lights_more_for_a_folded_tab():
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held, or Qt is torn down
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    cfg = load_config().model_copy(deep=True)
    cfg.ui.front_tabs = ["ranker"]
    w = CalendarWindow(config=cfg)
    try:
        side = w._sidebar
        assert _rows(side._nav) == ["MACalendar", "MACTasks", "MACRanker"]
        assert "MACTimer" in _rows(side._more) and _rows(side._more)[-1] == "MACAccount"
        w._set_view("timer")
        assert side.more_open                                        # unfolded to show the open tab
        assert "font-weight: 700" not in side.more_btn.styleSheet()
        assert "font-weight: 700" in w._view_btn_timer.styleSheet()
        QTest.mouseClick(side.more_btn, Qt.MouseButton.LeftButton)
        assert "font-weight: 700" in side.more_btn.styleSheet()      # folded over the open tab
        cfg.ui.front_tabs = ["timer"]
        w._arrange_nav()
        assert _rows(side._nav) == ["MACalendar", "MACTasks", "MACTimer"]
        if os.environ.get("SHOT"):
            w.resize(1100, 760)
            w.show()
            app.processEvents()
            side.grab().save(os.environ["SHOT"])
    finally:
        w.close()
        w.deleteLater()
