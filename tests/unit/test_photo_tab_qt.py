"""Photo Finder's tab on the Mac: folders added (the pick is the consent),
listed and removed (asked first); a search by picture drawn as thumbnails.
Invented folder and data; the face search and thumbnails are stood in for,
since no face model runs in a test."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QImage  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402

TAB = {"name": "photo_finder", "label": "Photos", "blocks": [
    {"type": "heading", "id": "h", "text": "Folders"},
    {"type": "photo_sources", "id": "folders"},
    {"type": "face_search", "id": "find", "k": 10}]}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _jpeg() -> bytes:
    from PyQt6.QtCore import QBuffer, QIODevice
    img = QImage(20, 20, QImage.Format.Format_RGB32)
    img.fill(QColor("#336699"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG")
    return bytes(buf.data())


def test_folders_are_added_listed_removed_and_a_search_is_drawn(qapp, fresh_calendar, tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    assert api.put("/tabs/photo_finder", json=TAB).status_code == 200
    folder = tmp_path / "Holiday"
    folder.mkdir()
    tabs = TabClient(transport=go)
    monkeypatch.setattr(TabClient, "search_face", lambda self, image, name, **kw: {
        "photos": [{"id": "p1", "similarity": 0.8, "taken": "2026-11-20", "match": "same person"}],
        "undated_left_out": 2, "threshold": 0.6, "seen": kw})
    monkeypatch.setattr(TabClient, "photo_thumb", lambda self, pid: _jpeg())
    p = TabPanel("photo_finder", "Photos", tabs, sync=True)
    p.resize(900, 700)
    p.show()
    p.reload()
    qapp.processEvents()
    from PyQt6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(folder))
    QTest.mouseClick(next(b for b in p.findChildren(QPushButton, "pg_photo_add") if not b.isHidden()),
                     Qt.MouseButton.LeftButton)
    qapp.processEvents()
    srcs = api.get("/photos").get_json()["sources"]
    assert [s["label"] for s in srcs] == ["Holiday"]
    assert any(lab.text() == "Holiday" for lab in p.findChildren(QLabel) if not lab.isHidden())

    find = next(x for x in p.findChildren(blocks.FaceSearch) if not x.isHidden())
    assert find.picked == {srcs[0]["id"]}
    find.when.set_value("month")
    find.search(b"a picture", "me.jpg")
    assert "1 found" in find.note.text() and "2 without a date" in find.note.text()
    shown = [lab for lab in find.findChildren(QLabel, "pg_face_result")]
    assert len(shown) == 1 and not shown[0].pixmap().isNull()

    asked = []
    monkeypatch.setattr(blocks, "confirm", lambda _p, text: asked.append(text) or True)
    qapp.processEvents()
    QTest.mouseClick(next(b for b in p.findChildren(QPushButton, "pg_photo_remove") if not b.isHidden()),
                     Qt.MouseButton.LeftButton)
    assert asked and "Holiday" in asked[0] and api.get("/photos").get_json()["sources"] == []


def test_an_object_is_circled_with_the_mouse_and_sent_with_its_line(qapp, monkeypatch):
    from PyQt6.QtCore import QPoint
    dlg = blocks.CircleDialog(_jpeg())
    dlg.show()
    qapp.processEvents()
    canvas = dlg.canvas
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    for x, y in ((15, 3), (17, 15), (4, 17)):
        QTest.mouseMove(canvas, QPoint(x, y))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(4, 17))
    QTest.mouseClick(dlg.go, Qt.MouseButton.LeftButton)
    assert dlg.result() == dlg.DialogCode.Accepted and dlg.object is True
    assert len(dlg.points) >= 3 and all(0 <= x <= 1 and 0 <= y <= 1 for x, y in dlg.points)

    person = blocks.CircleDialog(_jpeg())
    person.show()
    QTest.mouseClick(person.as_person, Qt.MouseButton.LeftButton)
    QTest.mouseClick(person.go, Qt.MouseButton.LeftButton)
    assert person.object is False and person.points == []

    picked = blocks.CircleDialog(_jpeg())                       # a line round one person in a group
    picked.show()
    QTest.mouseClick(picked.as_person, Qt.MouseButton.LeftButton)
    QTest.mousePress(picked.canvas, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    for x, y in ((12, 3), (12, 12), (3, 12)):
        QTest.mouseMove(picked.canvas, QPoint(x, y))
    QTest.mouseClick(picked.go, Qt.MouseButton.LeftButton)
    assert picked.object is False and len(picked.points) >= 3

    sent = {}
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None, search_face=lambda image, name, **kw: sent.update(kw) or {"photos": []})
    view = blocks.FaceSearch({"type": "face_search", "id": "f"}, {"sources": [], "periods": ["all"], "objects": True}, ctx)
    view.search(_jpeg(), "q.jpg", object=True, points=[(0.1, 0.1), (0.5, 0.1), (0.5, 0.5)])
    assert sent["object"] is True and len(sent["points"]) == 3
    assert view.note.text() == "No photos match that picture."
