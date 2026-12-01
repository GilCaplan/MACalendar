"""The log viewer's two filters ask the server for what they say (TASKS 76).
Driven through the real combo boxes, held by reference, with a fake API."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    from assistant.host.servers_panel import ServersPanel
    asked = []

    def api(method, path, body=None):
        asked.append(path)
        if path.startswith("/servers/logs"):
            return {"lines": [f"asked {path}"]}
        return {"error": "offline"}
    p = ServersPanel(api=api)
    p.show()
    yield p, asked
    p.close()
    p.deleteLater()


def _pick(combo, value):
    """Choose an entry the way a person does: open the list, arrow to it, Enter."""
    combo.setFocus()
    target = combo.findData(value)
    while combo.currentIndex() != target:
        key = Qt.Key.Key_Down if combo.currentIndex() < target else Qt.Key.Key_Up
        QTest.keyClick(combo, key)


def test_it_starts_at_info_and_all_requests(panel):
    p, asked = panel
    p.refresh_log()
    assert asked[-1].endswith("&level=info&requests=all&since=1h")


def test_changing_a_filter_asks_again_with_it(panel):
    p, asked = panel
    _pick(p.level_combo, "error")
    assert asked[-1].endswith("&level=error&requests=all&since=1h")
    _pick(p.requests_combo, "POST")
    assert asked[-1].endswith("&level=error&requests=POST&since=1h")
    assert "asked /servers/logs" in p.log.toPlainText()


def test_the_time_filter_offers_the_servers_choices_and_asks_with_it(panel):
    """Gil, 2026-12-01: the filters capture the time axis too."""
    from assistant.host import logs
    p, asked = panel
    assert {p.since_combo.itemData(i) for i in range(p.since_combo.count())} == set(logs.SINCE)
    _pick(p.since_combo, "7d")
    assert asked[-1].endswith("&level=info&requests=all&since=7d")
