"""The Versions window: the clash box, a way back, and the button on the calendar."""
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFrame, QLabel, QPushButton

from assistant.calendar_ui.versions_dialog import VersionsDialog
from assistant.db import CalendarDB


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path, app):
    d = CalendarDB(str(tmp_path / "calendar.db"))
    i = d.create_event_from_dict({"title": "Pottery", "date": "2031-03-03", "start_time": "10:00", "end_time": "11:00"})
    d.update_event(i, location="Room 2")
    d.update_event(i, location="Room 3")
    with d._conn() as c:
        c.execute("UPDATE versions SET clash = 1, by = 'the Mac' WHERE id = 2")
    return d


def _click(dlg, text, n=0):
    QTest.mouseClick([b for b in dlg.findChildren(QPushButton) if b.text() == text][n], Qt.MouseButton.LeftButton)


def test_a_clash_is_first_and_can_be_kept_or_undone(db):
    dlg = VersionsDialog(db, "events", 1)
    dlg.show()
    said = [lab.text() for box in dlg.findChildren(QFrame, "version") for lab in box.findChildren(QLabel)]
    assert said[0] == "Changed in two places at once" and "Location: Room 2 → Room 3" in said and "from the Mac" in said[2]
    _click(dlg, "Go back to before this")
    assert dlg.changed and db.get_event(1)["location"] == "Room 2" and not db.clashes()
    with db._conn() as c:
        c.execute("UPDATE versions SET clash = 1 WHERE id = 1")
    dlg = VersionsDialog(db, "events", 1)
    dlg.show()
    _click(dlg, "Keep it")
    assert db.get_event(1)["location"] == "Room 2" and not db.clashes()
