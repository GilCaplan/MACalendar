"""A query table on the Mac: pick a group-by and a filter, the groups are
read again. Invented repository, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QComboBox, QLabel  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground import atlas  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402
from tests.unit.test_tab_code_atlas import TAB, repo  # noqa: E402, F401


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def shown(p, name):
    """The live picker (a redraw leaves the old one hidden until Qt deletes it)."""
    return next(b for b in p.findChildren(QComboBox, name) if not b.isHidden())


def choose(box: QComboBox, text: str):
    """Pick an entry the way a person does: open the list with a click, arrow
    keys to the entry, Return (one change, as a person makes it)."""
    target = box.findText(text)
    QApplication.processEvents()
    QTest.mouseClick(box, Qt.MouseButton.LeftButton)
    QTest.qWait(30)
    view = box.view()
    for _ in range(abs(target - box.currentIndex())):
        QTest.keyClick(view, Qt.Key.Key_Down if target > box.currentIndex() else Qt.Key.Key_Up)
    QTest.keyClick(view, Qt.Key.Key_Return)
    QTest.qWait(30)


def test_picking_regroups_and_filters(qapp, fresh_calendar, repo, monkeypatch):  # noqa: F811
    from assistant.api.server import create_app
    monkeypatch.setattr(atlas, "ROOT", repo)
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    api.put("/tabs/sizes", json=TAB)
    p = TabPanel("sizes", "Sizes", TabClient(transport=go), sync=True)
    p.resize(900, 600)
    p.show()
    p.reload()
    assert sorted(lab.text() for lab in p.findChildren(QLabel, "pg_q_value")) == ["5", "6", "7"]
    choose(shown(p, "pg_q_group_by"), "language")
    QApplication.processEvents()
    choose(shown(p, "pg_q_pick_layer"), "interface")
    QApplication.processEvents()
    vals = [lab.text() for lab in p.findChildren(QLabel, "pg_q_value") if not lab.isHidden()]
    assert sorted(vals) == ["5", "7"]
