"""The described Coursework tab on the Mac, by real input: a course added,
then an assignment added to it with the course picked by name. Invented
courses, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def live(p, cls, name):
    return [w for w in p.findChildren(cls, name) if not w.isHidden()]


def test_add_a_course_then_an_assignment_to_it(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    p = TabPanel("coursework", "Coursework", TabClient(transport=go), sync=True)
    p.resize(800, 700)
    p.show()
    p.reload()
    # the course form is the second one: its title input, then its number
    titles = live(p, QLineEdit, "pg_input_title")
    QTest.keyClicks(titles[1], "Algebra")
    QTest.keyClicks(live(p, QLineEdit, "pg_input_number")[0], "101")
    QTest.mouseClick(live(p, QPushButton, "pg_submit")[1], Qt.MouseButton.LeftButton)
    assert [c["name"] for c in api.get("/courses").get_json()] == ["Algebra"]

    pick = live(p, QComboBox, "pg_input_course_id")[0]
    assert [pick.itemText(i) for i in range(pick.count())] == ["", "Algebra"]
    pick.setCurrentIndex(1)
    QTest.keyClicks(live(p, QLineEdit, "pg_input_title")[0], "Sheet 1")
    QTest.keyClicks(live(p, QLineEdit, "pg_input_due_date")[0], "2030-05-01")
    QTest.mouseClick(live(p, QPushButton, "pg_submit")[0], Qt.MouseButton.LeftButton)
    got = api.get("/assignments").get_json()
    assert [(a["title"], a["due_date"]) for a in got] == [("Sheet 1", "2030-05-01")]
    assert live(p, QLabel, "pg_card_course")[0].text() == "Algebra"
    QTest.mouseClick(live(p, QPushButton, "pg_card_assignment.toggle")[0], Qt.MouseButton.LeftButton)
    assert api.get("/assignments").get_json()[0]["completed"] == 1
