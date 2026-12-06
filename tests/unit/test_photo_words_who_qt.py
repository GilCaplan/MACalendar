"""Photo Finder's search by words and its Who is this? cards, on the Mac:
typed, sent through the named actions, drawn with why each photo matched;
a card answered with a typed name, a suggestion, or skipped. Invented data;
no face model runs in a test, so the people model's two calls are stood in for."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QImage  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402

TAB = {"name": "photo_finder", "label": "Photos", "blocks": [
    {"type": "photo_search", "id": "words", "k": 5},
    {"type": "who_is_this", "id": "who", "n": 3}]}
CARDS = [{"cluster": 1, "face_id": "f1", "faces": 4, "suggestions": [{"person_id": "ada", "name": "Ada",
                                                                      "similarity": 0.5}]},
         {"cluster": 2, "face_id": "f2", "faces": 2, "suggestions": []},
         {"cluster": 3, "face_id": "f3", "faces": 1, "suggestions": []}]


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


def _click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def test_words_search_and_who_cards(qapp, fresh_calendar, tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    from assistant.photos import clip, people, query
    monkeypatch.setattr(clip, "available", lambda: False)      # the metadata path (CLIP has its own tests)
    answers = []
    monkeypatch.setattr(people, "cards", lambda store, n=None: {"cards": CARDS[: n or 3], "total": 3,
                                                                "session_length": 3, "people": []})
    monkeypatch.setattr(people, "answer", lambda store, face_id, action, **kw:
                        answers.append((face_id, action, kw)) or {"ok": True})
    seen = []
    monkeypatch.setattr(query, "search", lambda store, f, k, person_ids=None: seen.append((f.text, k)) or [
        {"id": "p1", "thumb": True, "taken_at": "2025-07-01",
         "why": {"who": [], "when": "July 2025", "where": "Haifa", "matched_text": ["beach"], "similar": False},
         "score": 2.0}])
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    assert api.put("/tabs/photo_finder", json=TAB).status_code == 200
    tabs = TabClient(transport=go)
    monkeypatch.setattr(TabClient, "photo_thumb", lambda self, pid: _jpeg())
    monkeypatch.setattr(TabClient, "face_crop", lambda self, fid: _jpeg())
    p = TabPanel("photo_finder", "Photos", tabs, sync=True)
    p.resize(900, 900)
    p.show()
    p.reload()
    qapp.processEvents()

    # words: typed, sent, drawn with why it matched
    box = next(b for b in p.findChildren(QLineEdit, "pg_photo_words") if not b.isHidden())
    QTest.keyClicks(box, "beach")
    _click(next(b for b in p.findChildren(QPushButton, "pg_photo_words_go") if not b.isHidden()))
    qapp.processEvents()
    assert seen and seen[0][1] == 15, "asks for more, so k are left after hiding shirtless ones"
    words = next(x for x in p.findChildren(blocks.PhotoSearch) if not x.isHidden())
    assert words.note.text() == "1 found"
    assert len(words.findChildren(QLabel, "pg_photo_words_result")) == 1
    assert any("Haifa" in lab.text() and "beach" in lab.text() for lab in words.findChildren(QLabel))

    # who: a suggestion, then a typed name, then skip, then the end of the session
    who = next(x for x in p.findChildren(blocks.WhoIsThis) if not x.isHidden())
    qapp.processEvents()
    _click(next(b for b in who.findChildren(QPushButton, "pg_who_suggest") if not b.isHidden()))
    qapp.processEvents()
    assert answers[-1] == ("f1", "name", {"name": None, "person_id": "ada"})
    name = next(b for b in who.findChildren(QLineEdit, "pg_who_name") if not b.isHidden())
    QTest.keyClicks(name, "Ben")
    _click(next(b for b in who.findChildren(QPushButton, "pg_who_save") if not b.isHidden()))
    qapp.processEvents()
    assert answers[-1] == ("f2", "name", {"name": "Ben", "person_id": None})
    _click(next(b for b in who.findChildren(QPushButton, "pg_who_skip") if not b.isHidden()))
    qapp.processEvents()
    assert len(answers) == 2, "a skip is not sent"
    assert any(lab.objectName() == "pg_who_done" for lab in who.findChildren(QLabel) if not lab.isHidden())


def test_the_routes_refuse_an_empty_request():
    from assistant.playground.client import request_for
    with pytest.raises(ValueError):
        request_for("photo_finder", "photo.search", {"request": "   "}, None)
    assert request_for("photo_finder", "photo.who", {"answer": "name", "name": "  Ben  Ray "}, "f9") == (
        "POST", "/photos/who", {"face_id": "f9", "action": "name", "name": "Ben Ray"})


def test_one_box_sends_a_picture_and_words_together(qapp, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QDialog
    pic = tmp_path / "q.jpg"
    pic.write_bytes(_jpeg())
    sent = {}
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None, ask=lambda *a, **k: None,
                     search_face=lambda image, name, **kw: sent.update(kw, image=image) or {
                         "photos": [{"id": "p1", "taken": "2025-07-01", "match": "same object"}],
                         "steps": ["Your words: from 2026-06-01 to 2026-08-31 (3 photos).", "1 photos with something like it."]},
                     photo_thumb=lambda pid: _jpeg())
    view = blocks.PhotoSearch({"type": "photo_search", "id": "s"}, {"k": 5, "objects": True}, ctx)
    view.show()

    class Circled:                                  # the dialog, answered as a person would
        def __init__(self, image, parent=None):
            self.object, self.points = True, [(0.1, 0.1), (0.6, 0.1), (0.6, 0.6)]

        def exec(self):
            return QDialog.DialogCode.Accepted
    monkeypatch.setattr(blocks, "CircleDialog", Circled)
    view._attach(str(pic))
    QTest.keyClicks(view.box, "last summer")
    QTest.mouseClick(next(b for b in view.findChildren(QPushButton) if b.text() == "Search"), Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert sent["request"] == "last summer" and sent["object"] is True and len(sent["points"]) == 3
    assert sent["image"] == pic.read_bytes() and sent["k"] == 5
    assert view.note.text() == "1 found"
    # what the search did, step by step (2026-12-05: "show progress of search at each step")
    assert not view.steps.isHidden() and view.steps.text().startswith("1. Your words: from 2026-06-01")


def test_a_result_opens_large_and_can_be_copied_and_saved(qapp, tmp_path):
    from PyQt6.QtWidgets import QApplication, QLabel
    opened = []
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None, ask=lambda *a, **k: None,
                     photo_thumb=lambda pid: _jpeg(), photo_full=lambda pid: opened.append(pid) or _jpeg())
    view = blocks.PhotoSearch({"type": "photo_search", "id": "s"}, {"k": 5}, ctx)
    view.show()
    view.show_results({"results": [{"id": "p1", "why": {"when": "July 2025"}}]})
    qapp.processEvents()
    tile = next(x for x in view.findChildren(QLabel, "pg_photo_words_result") if not x.isHidden())
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert opened == ["p1"]
    viewer = next(w for w in QApplication.topLevelWidgets() if isinstance(w, blocks.PhotoViewer) and w.isVisible())
    QTest.mouseClick(viewer.findChild(QPushButton, "pg_viewer_copy"), Qt.MouseButton.LeftButton)
    assert not QApplication.clipboard().pixmap().isNull()
    out = viewer.save(str(tmp_path / "kept.jpg"))
    assert open(out, "rb").read() == _jpeg()
    viewer.close()


def test_a_picture_dragged_onto_the_search_is_searched_by(qapp, monkeypatch, tmp_path):
    from PyQt6.QtCore import QMimeData, QPointF, QUrl
    from PyQt6.QtGui import QDropEvent, QImage
    from PyQt6.QtWidgets import QApplication, QDialog
    pic = tmp_path / "dropped.jpg"
    pic.write_bytes(_jpeg())
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None, ask=lambda *a, **k: None)
    view = blocks.PhotoSearch({"type": "photo_search", "id": "s"}, {"k": 5, "objects": True}, ctx)
    view.show()

    class Circled:
        def __init__(self, image, parent=None):
            self.object, self.points = False, []

        def exec(self):
            return QDialog.DialogCode.Accepted
    monkeypatch.setattr(blocks, "CircleDialog", Circled)

    def drop(mime):                                      # a drag that enters, then lets go: as a hand does
        from PyQt6.QtCore import QPoint
        from PyQt6.QtGui import QDragEnterEvent
        enter = QDragEnterEvent(QPoint(10, 10), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(view, enter)
        if enter.isAccepted():
            QApplication.sendEvent(view, QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime,
                                                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    files = QMimeData()
    files.setUrls([QUrl.fromLocalFile(str(pic))])
    drop(files)
    assert view.picture is not None and view.picture[0] == pic.read_bytes() and view.picture[2] is False
    assert "Picture added" in view.note.text()
    view.picture = None
    data = QMimeData()                                   # a picture dragged out of a browser: image data
    img = QImage(30, 20, QImage.Format.Format_RGB32)
    img.fill(0x336699)
    data.setImageData(img)
    drop(data)
    assert view.picture is not None and view.picture[1] == "photo-finder-dropped.png"
    view.picture = None
    text = QMimeData()
    text.setUrls([QUrl.fromLocalFile(str(tmp_path / "notes.txt"))])
    drop(text)
    assert view.picture is None, "not a picture: nothing happens"


def test_more_options_start_empty_and_narrow_a_search_with_no_words(qapp, fresh_calendar, tmp_path, monkeypatch):
    """Gil, 2026-12-06: a date range (none by default) and the other settings
    a search can take, picked by clicks; a search may be options alone."""
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    from assistant.photos import clip, query
    from assistant.photos.store import PhotoStore
    monkeypatch.setattr(clip, "available", lambda: False)
    with PhotoStore().conn() as c:
        c.execute("INSERT INTO sources (id, kind, path, label, access, granted_at)"
                  " VALUES ('s1','folder','/x','Camera','granted',0)")
        c.execute("INSERT INTO people (id, name, created_at) VALUES ('a','Ada',0), ('b','Bo',0)")
    seen = []
    monkeypatch.setattr(query, "search", lambda store, f, k, person_ids=None: seen.append((f, person_ids)) or [])
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    assert api.put("/tabs/photo_finder", json=TAB).status_code == 200
    p = TabPanel("photo_finder", "Photos", TabClient(transport=go), sync=True)
    p.resize(900, 900)
    p.show()
    p.reload()
    qapp.processEvents()
    words = next(x for x in p.findChildren(blocks.PhotoSearch) if not x.isHidden())
    assert words.options() == {} and not words.opts.isVisible(), "nothing set, folded"
    _click(words.more)
    qapp.processEvents()
    assert words.opts.isVisible()
    _click(words.from_on)
    words.from_day.setDate(__import__("PyQt6.QtCore", fromlist=["QDate"]).QDate(2025, 7, 1))
    _click(words.people.chips["Ada"])
    _click(words.people.chips["Bo"])
    words.people_mode.setCurrentIndex(1)
    _click(words.folders.chips["s1"])
    words.sort.setCurrentIndex(1)
    qapp.processEvents()
    assert words.opts_line.text() == "2025-07-01 to now · with any of Ada, Bo · 1 folder · newest first"
    _click(next(b for b in p.findChildren(QPushButton, "pg_photo_words_go") if not b.isHidden()))
    qapp.processEvents()
    f, ids = seen[-1]
    assert (f.date_from, f.date_to, f.people_mode, f.sources, f.sort) == ("2025-07-01", None, "any", ["s1"], "newest")
    assert sorted(ids) == ["a", "b"]
    _click(next(b for b in p.findChildren(QPushButton, "pg_photo_opts_clear") if not b.isHidden()))
    assert words.options() == {} and words.opts_line.text() == ""
