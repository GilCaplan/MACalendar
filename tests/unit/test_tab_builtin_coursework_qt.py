"""The described Coursework tab on the Mac, by real input: a course added,
then an assignment added to it with the course picked by name. Invented
courses, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QDate, Qt  # noqa: E402
from PyQt6.QtGui import QAction  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def live(p, cls, name):
    return [w for w in p.findChildren(cls, name) if not w.isHidden()]


def choose(w, name):
    """A card's button that sits under More (a crowded card): the menu's own
    entry, checked to be under the card's More, triggered as a pick does."""
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import QToolButton
    act = w.findChild(QAction, name)
    assert act is not None and isinstance(act.parent().parent(), QToolButton), name
    QApplication.processEvents()
    act.trigger()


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
    due = live(p, blocks.WhenInput, "pg_input_due_date")[0]       # a picker, not typed (2026-12-17)
    assert due.value() == "" and not due.day.isVisible()
    QTest.mouseClick(due.set_btn, Qt.MouseButton.LeftButton)
    due.day.setDate(QDate(2030, 5, 1))
    QTest.mouseClick(live(p, QPushButton, "pg_submit")[0], Qt.MouseButton.LeftButton)
    got = api.get("/assignments").get_json()
    assert [(a["title"], a["due_date"]) for a in got] == [("Sheet 1", "2030-05-01")]
    assert live(p, QLabel, "pg_card_course")[0].text() == "Algebra"
    QTest.mouseClick(live(p, QPushButton, "pg_card_assignment.toggle")[0], Qt.MouseButton.LeftButton)
    assert api.get("/assignments").get_json()[0]["completed"] == 1


def test_clear_done_states_the_count_and_a_course_opens_its_assignments(qapp, fresh_calendar):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QMessageBox

    from assistant.api.server import create_app
    from assistant.calendar_ui.playground import blocks
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    c = api.post("/courses", json={"name": "Geology"}).get_json()["id"]
    for t in ("Map", "Rocks"):
        a = api.post("/assignments", json={"course_id": c, "title": t, "due_date": "2030-01-02"}).get_json()["id"]
        api.patch(f"/assignments/{a}/toggle")
    p = TabPanel("coursework", "Coursework", TabClient(transport=go), sync=True)
    p.resize(1400, 900)
    p.show()
    p.reload()
    cards = next(x for x in p.findChildren(blocks.Cards) if x.findChild(QAction, "pg_card_course.clear_completed"))

    click = lambda w: (QApplication.processEvents(), QTest.mouseClick(w, Qt.MouseButton.LeftButton))  # noqa: E731
    seen = []

    def answer():
        if getattr(cards, "confirm_box", None) is None:
            QTimer.singleShot(20, answer)
            return
        seen.append(cards.confirm_box.text())
        click(cards.confirm_box.button(QMessageBox.StandardButton.No))
    QTimer.singleShot(0, answer)
    choose(cards, "pg_card_course.clear_completed")
    assert seen == ["Delete all 2 completed assignments of “Geology”?"]
    assert len(api.get(f"/courses/{c}/assignments").get_json()) == 2          # No kept them

    # a course's first list is its card's one primary button (critique #7: nothing it changes is)
    QTest.mouseClick(live(cards, QPushButton, "pg_card_detail_assignments")[0], Qt.MouseButton.LeftButton)
    dlg = cards.detail_dialog
    rows = [w.text() for w in dlg.findChildren(QLabel, "pg_detail_title") if w.isVisibleTo(dlg)]
    assert sorted(rows) == ["Map", "Rocks"]
    click([w for w in dlg.findChildren(QPushButton, "pg_detail_assignment.to_event") if w.isVisibleTo(dlg)][0])
    assert "On the calendar" in [w.text() for w in dlg.findChildren(QLabel, "pg_detail_on_calendar")
                                 if w.isVisibleTo(dlg)]
    dlg.close()


def test_the_mac_and_the_phone_draw_coursework_from_its_description(qapp):
    """Retired 2026-12-02: the window builds the coursework panel like any
    other (`feature.panel().create`), and it is a TabPanel over the shipped
    description; no '(described)' twin is listed beside it."""
    import pathlib

    from assistant.features import registry
    from assistant.playground import catalog
    feature = next(f for f in registry.all_features() if f.name == "coursework")
    panel = feature.panel().create(None, config=None, dark=False)
    assert isinstance(panel, TabPanel) and panel.feature_name == "coursework"
    assert "coursework" in catalog.RETIRED and catalog.builtin("coursework") is not None
    root = pathlib.Path(__file__).resolve().parents[2]
    assert not (root / "assistant/calendar_ui/coursework_view.py").exists()
    ios = root / "MACalendar-iOS/MACalendar-iOS"
    assert not (ios / "Features/Coursework").exists()
    assert 'AnyView(PlaygroundTabView(name: "coursework"))' in (ios / "Features/FeatureRegistry.swift").read_text()
    assert '"coursework"' in (ios / "Features/Playground/PlaygroundStore.swift").read_text().split(
        "static let retired")[1].split("\n")[0]


def test_no_described_twin_for_a_retired_builtin(qapp):
    from PyQt6.QtWidgets import QStackedWidget, QWidget

    from assistant.calendar_ui.playground.host import CustomTabs

    class Sidebar:
        def add_nav(self, label, icon):
            self.added = [*getattr(self, "added", []), label]
            return QPushButton(label)

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self._panels, self._stack, self._sidebar = {}, QStackedWidget(), Sidebar()

        def _arrange_nav(self):
            pass

        def _restyle_view_buttons(self):
            pass

    w = Window()
    host = CustomTabs(w, TabClient(transport=lambda *a: (200, {"tabs": []})), sync=True)
    host._apply([{"name": "coursework", "label": "Coursework", "builtin": True},
                  {"name": "workout", "label": "Workout", "builtin": True},
                  {"name": "flashcards", "label": "Flashcards", "builtin": True}])
    # Workout's Mac screen is its description too (MAC_RETIRED); Flashcards still has a hand-built one
    assert [n for n, _ in [(k, v) for k, v in host._tabs.items()]] == ["flashcards~described"]
