"""The phone's half of linking events and to-dos (TASKS 70, gaps 2 and 3).

Gap 2: an event whose linked to-do is ticked reads as done ("✓ " before the
title, from the Mac's `linked_todo_done`), on every surface that draws a title.
Gap 3: one tap each way: a task's "Open Event" opens its event on its day; the
event's "Show" saves, then Tasks scrolls to and lights that to-do; Cancel or a
failed save goes nowhere. CI has no Xcode: this reads the Swift; the Mac builds it.
"""
from __future__ import annotations

import pathlib

IOS = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"


def _read(rel: str) -> str:
    return (IOS / rel).read_text(encoding="utf-8")


def test_the_event_decodes_the_done_state_and_marks_its_title():
    models = _read("API/Models.swift")
    event = models[models.index("struct CalendarEvent"):models.index("struct Todo")]
    assert "var linkedTodoDone: Int? = nil" in event
    assert 'case linkedTodoDone         = "linked_todo_done"' in event
    assert 'var donePrefix: String { linkedTodoDone == 1 ? "✓ " : "" }' in event


def test_every_title_surface_carries_the_done_mark():
    for rel in ("Features/Calendar/DayView.swift", "Features/Calendar/WeekView.swift",
                "Views/SearchView.swift"):
        src = _read(rel)
        assert "event.ownerPrefix + event.title" not in src, f"{rel}: a title without the done mark"
        assert "event.ownerPrefix + event.donePrefix + event.title" in src, rel


def test_a_task_opens_its_event():
    row = _read("Features/Tasks/TaskRowView.swift")
    assert 'Label("Open Event", systemImage: "calendar")' in row
    assert "CalendarNavigator.shared.open(eventId: eventId)" in row
    tab = _read("Features/Calendar/CalendarTabView.swift")
    assert ".onReceive(nav.$openEventId)" in tab and ".sheet(item: $openedEvent)" in tab


def test_an_event_shows_its_todo_after_saving_and_cancel_goes_nowhere():
    editor = _read("Features/Calendar/EventDetailView.swift")
    assert "showTodoAfter = id\n                        save()" in editor
    assert 'Button("Cancel") { showTodoAfter = nil; dismiss() }' in editor
    assert "errorMessage = nil; showTodoAfter = nil" in editor
    assert "TaskFocus.shared.todoId = t" in editor
    tasks = _read("Features/Tasks/TasksView.swift")
    assert "ScrollViewReader { proxy in" in tasks and "proxy.scrollTo(id, anchor: .center)" in tasks
    assert ".onReceive(TaskFocus.shared.$todoId)" in tasks and ".id(todo.id)" in tasks
