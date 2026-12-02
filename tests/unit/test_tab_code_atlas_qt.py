"""A query table on the Mac: pick a group-by and a filter, the groups are
read again. Invented repository, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground import atlas  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402
from tests.unit.test_tab_code_atlas import TAB, repo  # noqa: E402, F401


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def chip(p, row: str, value: str) -> QPushButton:
    """The live chip (a redraw leaves the old ones hidden until Qt deletes them)."""
    return next(b for b in p.findChildren(QPushButton, f"pg_q_chip_{row}")
                if b.isVisibleTo(p) and b.property("value") == value)


def tap(p, row: str, value: str):
    QApplication.processEvents()
    QTest.mouseClick(chip(p, row, value), Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def values(p):
    return sorted(lab.text() for lab in p.findChildren(QLabel, "pg_q_value") if lab.isVisibleTo(p))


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
    tap(p, "group_by", "language")
    assert chip(p, "group_by", "language").isChecked()
    every = values(p)
    tap(p, "layer", "interface")
    assert chip(p, "layer", "interface").isChecked() and not chip(p, "layer", "").isChecked()
    assert values(p) == ["5", "7"]
    tap(p, "layer", "interface")              # the picked one again: every layer
    assert chip(p, "layer", "").isChecked()
    assert values(p) == every
