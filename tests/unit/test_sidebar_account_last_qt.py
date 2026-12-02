"""Account ends the sidebar: a row added later (a tab of your own, listed
when the hub answers) goes above it (Gil, 2026-12-02)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402


def test_a_row_added_after_account_goes_above_it():
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held, or Qt is torn down
    from assistant.calendar_ui.sidebar import Sidebar
    side = Sidebar()
    cal, account = side.add_nav("Calendar"), side.add_nav("Account")
    side.keep_last(account)
    mine = side.add_nav("Daily reading")
    order = [side._nav.itemAt(i).widget() for i in range(side._nav.count())]
    assert [b.text().strip() for b in order if b is not None] == ["Calendar", "Daily reading", "Account"]
    assert order[-1] is account and mine is not account and cal is order[0]
