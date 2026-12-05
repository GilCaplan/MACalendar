"""Gil, 2026-12-05: in Timer, clicking something sometimes opened the search
bar. A click that changes a card redraws the tab; the redraw hid the button
that had the keyboard focus, and Qt hands focus to the next widget in the tab
order, which from the tab is the toolbar's search box."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton, QVBoxLayout, QWidget  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402

TAB = {"name": "counting", "label": "Counting", "blocks": [
    {"type": "cards", "id": "c", "source": "counters", "show": ["count"], "actions": ["counter.add"]}]}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_a_click_that_redraws_the_tab_does_not_send_focus_to_the_search_box(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    assert api.put("/tabs/counting", json=TAB).status_code == 200
    assert api.post("/counters", json={"title": "Presses"}).status_code in (200, 201)
    window = QWidget()
    lay = QVBoxLayout(window)
    search = QLineEdit()                         # first in the tab order, as the toolbar's is
    search.setObjectName("toolbar_search")
    lay.addWidget(search)
    panel = TabPanel("counting", "Counting", TabClient(transport=go), sync=True)
    lay.addWidget(panel)
    window.resize(800, 500)
    window.show()
    window.activateWindow()
    panel.reload()
    qapp.processEvents()
    button = next(b for b in panel.findChildren(QPushButton) if b.text() == "+1" and not b.isHidden())
    button.setFocus()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert api.get("/counters").get_json()["counters"][0]["count"] == 1, "the click reached the counter"
    assert not search.hasFocus(), "the redraw handed the keyboard to the search box"
    window.close()
