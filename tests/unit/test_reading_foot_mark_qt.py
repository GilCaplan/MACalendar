"""A reading's page ends with Back to top AND Mark as read beside it, the same
mark as the day's square; and a past day's pop-up has the reading's zoom
(Gil, 2026-12-06). Invented tabs, the Flask test client, never the live API;
the zoom is kept in memory, never in real settings."""
from __future__ import annotations

import datetime
import os
import pathlib

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QDialog, QLabel, QPushButton, QSlider  # noqa: E402

from tests.unit.test_tab_blocks_reading import TODAY  # noqa: E402
from tests.unit.test_tab_renderer_qt import click, panel_for  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    from assistant.playground.client import TabClient

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)

READ = {"name": "readalong", "label": "Read along",
        "fields": [{"key": "here", "type": "text"}, {"key": "there", "type": "text"},
                   {"key": "on", "type": "date"}],
        "blocks": [{"type": "text_pair", "id": "pair", "left": "here", "right": "there", "per_day": 1,
                    "start": TODAY.isoformat()},
                   {"type": "day_marks", "id": "marks", "field": "on", "days": 14, "reads": "pair"}]}


def _marked(api) -> list:
    rows = api.get("/tabs/readalong/rows").get_json()
    rows = rows.get("rows", rows) if isinstance(rows, dict) else rows
    return [str((r.get("data") or {}).get("on") or "") for r in rows if (r.get("data") or {}).get("on")]


def _panel(api, tabs):
    assert api.put("/tabs/readalong", json=READ).status_code == 200
    api.post("/tabs/readalong/rows", json={"data": {"here": "good morning", "there": "boker tov"}})
    p = panel_for(READ, api, tabs)
    p._scroll.verticalScrollBar().setMaximum(500)          # a page long enough to come back up from
    return p


def test_mark_as_read_sits_beside_back_to_top_and_marks_the_day(qapp, api, tabs):
    p = _panel(api, tabs)
    top = p.findChild(QPushButton, "pg_back_to_top")
    mark = p.findChild(QPushButton, "pg_foot_mark_read")
    assert top is not None and mark is not None
    assert top.parent() is mark.parent()                   # one row, side by side
    assert mark.text() == "Mark as read"
    click(mark)
    assert TODAY.isoformat() in _marked(api)
    again = p.findChild(QPushButton, "pg_foot_mark_read")  # redrawn: now it takes the mark back
    assert again.text() == "Unmark"
    click(again)
    assert TODAY.isoformat() not in _marked(api)


def test_no_mark_button_without_marks_for_the_reading(qapp, api, tabs):
    from tests.unit.test_tab_blocks_reading import PHRASES
    p = panel_for(PHRASES, api, tabs)
    assert p.findChild(QPushButton, "pg_back_to_top") is not None
    assert p.findChild(QPushButton, "pg_foot_mark_read") is None


def test_a_past_days_pop_up_zooms_its_text(qapp, api, tabs, monkeypatch):
    from assistant.calendar_ui.playground import blocks
    kept = {"zoom": 1.0, "zoom_on": "both", "show": "both", "layout": "auto"}
    monkeypatch.setattr(blocks, "reading_prefs", lambda: dict(kept))
    monkeypatch.setattr(blocks, "save_reading_prefs", lambda p: kept.update(p))
    p = _panel(api, tabs)
    marks = next(m for m in p.findChildren(blocks.DayMarks))
    seen = {}

    def look(dlg):
        zoom = dlg.findChild(QSlider, "pg_day_zoom")
        labs = dlg.findChildren(QLabel, "pg_day_text")
        before = [lab.styleSheet() for lab in labs]
        zoom.setValue(200)
        seen.update(before=before, after=[lab.styleSheet() for lab in labs], kept=kept["zoom"])
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(QDialog, "exec", look)            # the pop-up, looked at instead of waited on
    marks._open({"date": TODAY.isoformat(), "done": False})
    assert seen["after"] and seen["after"] != seen["before"]
    px = [int(s.split(":")[1].strip().rstrip("px;")) for s in seen["after"]]
    old = [int(s.split(":")[1].strip().rstrip("px;")) for s in seen["before"]]
    assert all(a >= 2 * b - 1 for a, b in zip(px, old))     # twice the size
    assert seen["kept"] == 2.0                             # the same zoom as the reading's own


def test_the_phone_draws_the_same_foot_and_zoom():
    root = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Playground"
    tab = (root / "PlaygroundTabView.swift").read_text()
    assert "pg-foot-mark-read" in tab and "static func footMark" in tab
    sheet = (root / "PlaygroundBlocks.swift").read_text()
    body = sheet[sheet.index("struct PlayDayReadingSheet"):sheet.index("struct PlayDayMarks")]
    assert "pg-day-zoom" in body and '@AppStorage("readingZoom")' in body


def test_the_reading_says_which_day_its_section_is_for(api, monkeypatch):
    """A corpus reading's section belongs to the reading's day (turning over at
    its hour), which is what the foot's Mark as read marks."""
    from assistant.playground import reading, routes
    monkeypatch.setattr(reading, "today", lambda *a, **k: {"items": [{"id": "1:1", "data": {}}]})

    class B:
        source, marks, set, turnover = "corpus", "", "", 6
    got = routes._text_pair(type("Db", (), {"tab_rows": lambda *a: []})(), type("S", (), {"name": "x"})(), B())
    want = (datetime.datetime.now() - datetime.timedelta(hours=6)).date().isoformat()
    assert got["day"] == want


def test_the_task_ticks_are_big_enough_to_hit():
    """Gil, 2026-12-06: "make the circles where mark as done bigger"."""
    src = (pathlib.Path(__file__).resolve().parents[2] / "assistant/calendar_ui/playground/blocks.py").read_text()
    assert "round_tick(t, done, 26)" in src and "round_tick(t, ticked, 22)" in src
    swift = (pathlib.Path(__file__).resolve().parents[2]
             / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    # 2026-12-07 "a lot smaller ... centered": one base on every row, the slider sizes it
    assert '"circle")\n                        .modifier(TickSized(base: 20)).foregroundColor' in swift
