"""The toolbar search box's jump-to-date parsing (pure; the class is not
instantiated — CalendarWindow construction needs the full app stack, which
no unit test builds today)."""

from __future__ import annotations

import datetime

import pytest

pytest.importorskip("PyQt6")

from assistant.calendar_ui.window import CalendarWindow  # noqa: E402

parse = CalendarWindow._parse_jump_date


def test_iso_date():
    assert parse("2026-10-14") == datetime.date(2026, 10, 14)


@pytest.mark.parametrize("today, typed, day", [
    ("2026-12-25", "11/1", "2027-01-11"),                # it went to last January
    ("2026-12-25", "14/10", "2026-10-14"), ("2026-12-25", "11.1.2027", "2027-01-11"), ("2026-12-25", "11.1", "2027-01-11"),
    ("2026-12-25", "January 11", "2027-01-11"), ("2026-12-25", "3 december", "2026-12-03"), ("2026-12-25", "11 january 2028", "2028-01-11"),
    ("2026-12-25", "tomorrow", "2026-12-26"), ("2026-12-25", "yesterday", "2026-12-24"), ("2026-12-25", "Monday", "2026-12-28"),
    ("2026-12-25", "29/2", "2028-02-29"), ("2027-01-02", "30 december", "2026-12-30"),
    ("2026-12-25", "monday notes", None), ("2026-12-25", "march", None), ("2026-12-25", "gym tomorrow", None)])
def test_a_day_on_its_own_is_gone_to(monkeypatch, today, typed, day):
    """The box says it takes a date; it took only "11/1/2027"."""
    from assistant.calendar_ui import window
    fixed = datetime.date.fromisoformat(today)
    monkeypatch.setattr(window, "datetime", type("D", (), {
        "date": type("Day", (datetime.date,), {"today": classmethod(lambda cls: fixed)}), "timedelta": datetime.timedelta}))
    assert str(parse(typed)) == str(day)


def test_day_month_year_and_two_digit_year():
    assert parse("14/10/2027") == datetime.date(2027, 10, 14)
    assert parse("14/10/27") == datetime.date(2027, 10, 14)


def test_text_is_not_a_date():
    assert parse("dentist") is None
    assert parse("32/13") is None
    assert parse("14/10/x") is None
