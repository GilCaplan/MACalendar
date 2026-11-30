"""The phone's calendar shows dated to-dos, as the Mac's does (TASKS 70, gap 4).

The day view lists each open to-do due that day (a tap opens it in Tasks); a
week column's header counts them. A linked to-do is left out on both apps: its
event already stands for it. CI has no Xcode: this reads the Swift.
"""
from __future__ import annotations

import pathlib

IOS = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"


def _read(rel):
    return (IOS / rel).read_text(encoding="utf-8")


def test_the_rule_is_open_dated_and_unlinked():
    src = _read("Features/Calendar/LinkedTodo.swift")
    rule = src[src.index("enum CalendarTodos"):]
    assert "allTodos(list: nil, includeCompleted: false)" in rule
    assert "$0.dueDate == day && $0.linkedEventId == nil" in rule
    assert 'FeatureRouter.shared.show("tasks")' in rule and "TaskFocus.shared.todoId = todo.id" in rule


def test_the_day_view_lists_them_and_the_week_counts_them():
    day = _read("Features/Calendar/DayView.swift")
    assert "ForEach(dueTodos)" in day and "CalendarTodos.open(t)" in day
    assert "dueTodos = CalendarTodos.due(on:" in day
    week = _read("Features/Calendar/WeekView.swift")
    assert "dueTodos: CalendarTodos.due(on:" in week and 'Text("⊙ \\(dueTodos)")' in week
