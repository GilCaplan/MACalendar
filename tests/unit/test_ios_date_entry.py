"""The phone's event editor sets dates and times with native controls (TASKS 69).

It used to be three text fields ("Date (YYYY-MM-DD)", "Start (HH:MM)", "End
(HH:MM)"): a typo saved a day the server could not read. The calendar pop-up
is now the main way in, typing one tap further; times are native pickers; an
all-day switch; the end must come after the start; and a new event on today
starts at the next hour. The strings sent to the Mac are unchanged.
CI has no Xcode, so this reads the Swift; the build itself runs on the Mac.
"""
from __future__ import annotations

import pathlib
import re

IOS = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"
EDITOR = (IOS / "Features" / "Calendar" / "EventDetailView.swift").read_text(encoding="utf-8")
TAB = (IOS / "Features" / "Calendar" / "CalendarTabView.swift").read_text(encoding="utf-8")


def test_the_date_is_a_calendar_pop_up_and_typing_is_secondary():
    assert 'DatePicker("Date", selection: EventClock.day($date), displayedComponents: .date)' in EDITOR
    typed = EDITOR.index('TextField("Date (YYYY-MM-DD)"')
    assert EDITOR.rfind("if typingDate {", 0, typed) > EDITOR.rfind("DatePicker(\"Date\"", 0, typed), \
        "the typed date field is shown only on request"


def test_times_are_native_pickers_and_all_day_has_none():
    assert "TextField(\"Start (HH:MM)\"" not in EDITOR and "TextField(\"End (HH:MM)\"" not in EDITOR
    assert 'DatePicker("Starts", selection: EventClock.time($startTime)' in EDITOR
    assert 'DatePicker("Ends", selection: EventClock.time($endTime)' in EDITOR
    assert 'Toggle("All day", isOn: allDay)' in EDITOR


def test_what_is_sent_stays_the_servers_format_on_any_phone_locale():
    clock = EDITOR[EDITOR.index("enum EventClock"):]
    assert clock.count('Locale(identifier: "en_US_POSIX")') == 2
    assert clock.count("Calendar(identifier: .gregorian)") >= 2
    assert '"yyyy-MM-dd"' in clock and '"HH:mm"' in clock


def test_save_refuses_an_end_before_the_start():
    save = EDITOR[EDITOR.index("private func save()"):]
    assert save.index("EventClock.problem(") < save.index("saving = true")
    assert '"An event has to end after it starts."' in EDITOR
    assert 'return e > s || (start >= "17:00" && end <= "12:00") ? nil :' in EDITOR      # an evening may end the morning after


def test_a_new_event_today_starts_at_the_next_hour():
    assert "newEventStart(on: nav.selectedDate)" in TAB
    assert 'Calendar.current.isDateInToday(day) ? EventClock.nextHour() : "10:00"' in TAB
