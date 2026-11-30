"""The phone tints the whole day by its kind, as the Mac does (TASKS 78c).

Colours come from the Mac (`GET /observance/days`), are cached so they
survive the Mac being away, and are drawn under everything in the month, week
and day views when holidays are shown. CI has no Xcode: this reads the Swift.
"""
from __future__ import annotations

import pathlib

IOS = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"


def _read(rel):
    return (IOS / rel).read_text(encoding="utf-8")


def test_the_colours_are_fetched_in_pieces_and_cached():
    src = _read("HebrewDate.swift")
    store = src[src.index("final class DayTints"):]
    assert 'UserDefaults.standard.set(colors, forKey: Self.key)' in store
    assert "value: 61" in store, "the Mac's 62-day limit"
    assert "api.dayTintColors(start:" in store
    assert "/observance/days?start=" in _read("API/APIClient.swift")


def test_every_view_draws_the_tint_when_holidays_are_shown():
    for rel in ("Features/Calendar/MonthGridView.swift", "Features/Calendar/WeekView.swift",
                "Features/Calendar/DayView.swift"):
        src = _read(rel)
        assert "settings.showHolidays" in src and "tints.tint(" in src, rel
        assert "@ObservedObject private var tints = DayTints.shared" in src, rel
