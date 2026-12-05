"""Building a daily reading's plan (Gil, 2026-12-05: "make sure adding,
removing books and stuff is clean and it works, and I can build a plan like
from this book first and then the next one, even if they're different orders
... book and then the sections underneath it, like it can pop out").

The PC dialog driven by clicks and keys through the real panel and API; the
plan saved, read back, and the day's reading it makes. An invented library."""
from __future__ import annotations

import datetime
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground import reading  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402

BOOKS = {"Book A": 5, "Book B": 3, "Book C": 4}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def api(fresh_calendar, tmp_path, monkeypatch):
    root = tmp_path / "texts"
    for lang in ("en", "xx"):
        d = root / lang / "Shelf"
        d.mkdir(parents=True)
        for book, n in BOOKS.items():
            (d / f"{book}.md").write_text("".join(f"[{book} {c}:1] {lang} {book} {c}\n" for c in range(1, n + 1)),
                                          encoding="utf-8")
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: root)
    from assistant.api.server import create_app
    c = create_app().test_client()
    start = (datetime.date.today()).isoformat()
    tab = {"name": "daily", "label": "Daily", "blocks": [
        {"type": "text_pair", "id": "read", "source": "corpus", "work": "Book A", "left": "en", "right": "xx",
         "start": start}]}
    assert c.put("/tabs/daily", json=tab).status_code == 200
    return c


def _panel(qapp, api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    p = TabPanel("daily", "Daily", TabClient(transport=go), sync=True)
    p.resize(900, 700)
    p.show()
    p.reload()
    qapp.processEvents()
    return p


def _click(w):
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def test_a_plan_is_built_in_any_order_with_sections_and_read_that_way(qapp, api, monkeypatch):
    p = _panel(qapp, api)
    pair = next(x for x in p.findChildren(blocks.TextPair) if not x.isHidden())

    def build(dlg):
        names = lambda: [dlg.part(i)["work"] for i in range(dlg.parts.topLevelItemCount())]  # noqa: E731
        assert names() == ["Book A"]
        QTest.keyClicks(dlg.query, "Book C")                 # add by search
        QTest.keyClick(dlg.query, Qt.Key.Key_Return)
        item = dlg.found.item(0)
        dlg.found.itemDoubleClicked.emit(item)
        shelf = dlg.tree.topLevelItem(0)                     # add from the library's sections
        shelf.setExpanded(True)
        qapp.processEvents()
        b = next(shelf.child(i) for i in range(shelf.childCount()) if shelf.child(i).text(0) == "Book B")
        dlg.tree.itemDoubleClicked.emit(b, 0)
        assert names() == ["Book A", "Book C", "Book B"]
        # Book B first: select it, Up twice
        dlg.parts.setCurrentItem(dlg.parts.topLevelItem(2))
        up = dlg.findChild(QPushButton, "pg_plan_up")
        _click(up)
        _click(up)
        assert names() == ["Book B", "Book A", "Book C"]
        # Book A opens to its sections: from 2 to 3
        a = dlg.parts.topLevelItem(1)
        a.setExpanded(True)
        qapp.processEvents()
        holder = dlg.parts.itemWidget(a.child(0), 0)
        first, last = holder.findChild(QComboBox, "pg_plan_first"), holder.findChild(QComboBox, "pg_plan_last")
        assert [first.itemText(i) for i in range(first.count())] == ["the start", "1", "2", "3", "4", "5"]
        first.setCurrentIndex(first.findData("2"))
        last.setCurrentIndex(last.findData("3"))
        assert a.text(0) == "2. Book A   (2 to 3)"
        # Book A again at the end, its last two chapters; then Book C taken out
        QTest.keyClicks(dlg.query, "")
        dlg.query.setText("Book A")
        QTest.keyClick(dlg.query, Qt.Key.Key_Return)
        dlg.found.itemDoubleClicked.emit(dlg.found.item(0))
        end = dlg.parts.topLevelItem(3)
        end.setExpanded(True)
        qapp.processEvents()
        dlg.parts.itemWidget(end.child(0), 0).findChild(QComboBox, "pg_plan_first").setCurrentIndex(4)  # "4"
        dlg.parts.setCurrentItem(dlg.parts.topLevelItem(2))
        _click(dlg.findChild(QPushButton, "pg_plan_remove"))
        assert names() == ["Book B", "Book A", "Book A"]
        assert dlg.parts.topLevelItem(1).isExpanded(), "a book left open stays open after a move or a remove"
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(blocks.ReadingPlanDialog, "exec", lambda self: build(self))
    _click(pair.findChild(QToolButton, "pg_pair_plan"))
    plan = api.get("/tabs/daily/reading/read").get_json()
    assert [(x["work"], x["first"], x["last"]) for x in plan["parts"]] == [
        ("Book B", "", ""), ("Book A", "2", "3"), ("Book A", "4", "")]
    assert plan["parts"][1]["sections"] == ["1", "2", "3", "4", "5"]
    # the reading walks the plan: B 1, B 2, B 3, A 2, A 3, A 4, A 5, then finished
    start = datetime.date.fromisoformat(plan["start"])
    walk = []
    from assistant.playground.spec import TabSpec
    spec = TabSpec.model_validate(api.get("/tabs/daily").get_json())
    b = spec.blocks[0]
    for d in range(8):
        got = reading.today(reading.corpus_root(), b, 0, on=start + datetime.timedelta(days=d))
        walk.append("done" if got["finished"] else got["heading"].split(" (")[0])
    assert walk == ["Book B 1", "Book B 2", "Book B 3", "Book A 2", "Book A 3", "Book A 4", "Book A 5", "done"]


def test_a_plan_the_library_cannot_read_is_refused_and_nothing_changes(api):
    before = api.get("/tabs/daily/reading/read").get_json()["parts"]
    for bad, says in (([{"work": "Book A", "first": "9", "last": ""}], "9 is not a chapter of Book A"),
                      ([{"work": "No Such Book", "first": "", "last": ""}], "Not in the texts folder"),
                      ([], "parts is a list")):
        r = api.post("/tabs/daily/reading/read", json={"parts": bad})
        assert r.status_code == 400 and says in r.get_json()["error"], bad
    assert api.get("/tabs/daily/reading/read").get_json()["parts"] == before


def test_the_older_plan_shape_is_still_taken(api):
    r = api.post("/tabs/daily/reading/read", json={"works": ["Book C", "Book B"], "begin": "2"})
    assert r.status_code == 200
    parts = api.get("/tabs/daily/reading/read").get_json()["parts"]
    assert [(x["work"], x["first"]) for x in parts] == [("Book C", "2"), ("Book B", "")]


def test_a_books_sections_are_listed_for_its_from_and_to(api):
    assert api.get("/tabs/daily/reading/read/sections?work=Book%20B").get_json()["sections"] == ["1", "2", "3"]
    assert api.get("/tabs/daily/reading/read/sections?work=Nope").status_code == 404


def test_the_phone_builds_the_same_plan():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[2]
           / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text(encoding="utf-8")
    sheet = src[src.index("struct PlayReadingPlanSheet"):src.index("/// One day's section of a reading")]
    assert "DisclosureGroup(isExpanded:" in sheet and 'Picker("From", selection: $parts[i].first)' in sheet
    assert 'Picker("To", selection: $parts[i].last)' in sheet
    assert '.onDelete { parts.remove(atOffsets: $0) }' in sheet and ".onMove { parts.move(" in sheet
    assert 'path + "/sections?work="' in sheet, "an added book's sections are fetched for its From and To"
    assert '["parts": parts.map { ["work": $0.work, "first": $0.first, "last": $0.last] }]' in sheet
    assert "LibraryFolderView(path: \"\", title: \"Library\") { w in add(w) }" in sheet


@pytest.mark.parametrize("clock, said, start", [
    ("2026-12-06T00:02", "today", "2026-12-05"),       # Gil's case: after midnight, before the 06:00 turnover
    ("2026-12-06T00:02", "tomorrow", "2026-12-06"),
    ("2026-12-06T07:00", "today", "2026-12-06"),
    ("2026-12-06T07:00", "tomorrow", "2026-12-07"),
    ("2026-12-06T07:00", "2026-12-20", "2026-12-20"),
])
def test_today_is_the_readings_day_not_the_calendars(clock, said, start):
    """Gil, 2026-12-06 00:02: chose Today, and the reading said 'Starts Sunday':
    the phone sent the calendar date, a day ahead of the reading's day."""
    import types

    from assistant.playground import routes
    b = types.SimpleNamespace(turnover=6)
    assert routes._start_day(said, b, now=datetime.datetime.fromisoformat(clock)) == start


def test_the_apps_send_today_as_a_word():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    swift = (root / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text(encoding="utf-8")
    assert 'case "today", "tomorrow": body["start"] = startChoice' in swift
    py = (root / "assistant/calendar_ui/playground/blocks.py").read_text(encoding="utf-8")
    assert 'out["start"] = when' in py
