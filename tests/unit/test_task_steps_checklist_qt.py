"""A task's steps as a checklist (Gil, 2026-12-05: the steps part "looks
awkward"; "an icon with information explaining what it is and how it works").
Real clicks and keys on the PC dialog; the phone's copy is read from its source.
Invented tasks, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_steps_are_a_checklist_with_an_explanation(qapp, fresh_calendar, monkeypatch):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tid = api.post("/todos", json={"title": "Plan the trip", "list_name": "today", "source": "test"}).get_json()["id"]
    api.post(f"/todos/{tid}/subtasks", json={"title": "Book flights"})
    p = TabPanel("tasks", "Tasks", TabClient(transport=go), sync=True)
    p.resize(800, 600)
    p.show()
    p.reload()
    qapp.processEvents()
    cards = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    cards._detail(cards.data["items"][0], "subtasks")
    qapp.processEvents()
    d = cards.detail_dialog

    def count():
        return d.findChild(QLabel, "pg_steps_count").text()
    assert count() == "0 of 1 done"
    QTest.mouseClick(d.findChild(QToolButton, "pg_steps_info"), Qt.MouseButton.LeftButton)
    assert "Steps break a task into smaller parts" in d.info_box.text()
    d.info_box.close()
    new = d.findChild(QLineEdit, "pg_step_new")
    QTest.keyClicks(new, "Find a hotel")
    QTest.keyClick(new, Qt.Key.Key_Return)
    qapp.processEvents()
    assert [x.text() for x in d.findChildren(QLabel, "pg_step_title")] == ["Book flights", "Find a hotel"]
    QTest.mouseClick(d.findChildren(QToolButton, "pg_step_tick")[0], Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert count() == "1 of 2 done"
    assert d.findChildren(QLabel, "pg_step_title")[0].font().strikeOut()
    monkeypatch.setattr(blocks, "confirm", lambda *a, **k: True)
    QTest.mouseClick(d.findChildren(QToolButton, "pg_step_delete")[1], Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert [x.text() for x in d.findChildren(QLabel, "pg_step_title")] == ["Book flights"]


def test_the_phone_draws_steps_as_a_checklist_too():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[2]
           / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text(encoding="utf-8")
    sheet = src[src.index("struct PlayDetailSheet"):]
    assert 'if shown["checklist"].bool {' in sheet and "checklist(rows, acts)" in sheet
    for ident in ("pg-steps-count", "pg-steps-info", "pg-step-tick", "pg-step-new"):
        assert f'"{ident}"' in sheet, ident
    assert 'TextField("Add a step", text: $newStep)' in sheet and ".swipeActions" in sheet
