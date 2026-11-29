"""Tests for Sunday events across CalendarDB reads, recurrences, week starts, and weekday maps."""
from __future__ import annotations

import datetime
from types import SimpleNamespace

import pytest

from assistant import clock as _clock
from assistant.actions.calendar import action as cal_action
from assistant.actions.calendar.intent import CalendarIntent, QueryScheduleIntent
from assistant.calendar_ui import view_prefs
from assistant.common import wordlists
from assistant.db import CalendarDB


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "sunday.db"))
    return CalendarDB(str(tmp_path / "sunday.db"))


@pytest.fixture(autouse=True)
def _restore_view_prefs():
    yield
    view_prefs.apply(SimpleNamespace(week_starts="sunday"))


def _titles(rows: list[dict]) -> list[str]:
    return [r["title"] for r in rows]


@pytest.mark.parametrize(
    "sunday_str,week_mode",
    [
        ("2026-02-01", "sunday"),  # Sunday on 1st of month
        ("2026-02-01", "monday"),
        ("2026-05-31", "sunday"),  # Sunday on last day of month
        ("2026-05-31", "monday"),
        ("2026-11-01", "sunday"),  # Sunday on 1st of month
        ("2026-11-01", "monday"),
    ],
)
def test_one_off_sunday_events_at_month_and_week_boundaries(
    db: CalendarDB, sunday_str: str, week_mode: str
) -> None:
    day = datetime.date.fromisoformat(sunday_str)
    assert day.weekday() == 6

    db.create_event_from_dict({
        "title": f"Sunday boundary {sunday_str}",
        "date": sunday_str,
        "start_time": "10:00",
        "end_time": "11:00",
    })

    view_prefs.apply(SimpleNamespace(week_starts=week_mode))
    ws = view_prefs.week_start(day)

    assert f"Sunday boundary {sunday_str}" in _titles(db.get_events_for_day(day))
    assert f"Sunday boundary {sunday_str}" in _titles(db.get_events_for_week(ws))
    assert f"Sunday boundary {sunday_str}" in _titles(db.get_events_for_month(day.year, day.month))
    assert f"Sunday boundary {sunday_str}" in _titles(
        db.get_events_between(day - datetime.timedelta(days=1), day + datetime.timedelta(days=1))
    )


def test_weekly_series_with_sunday_in_recur_days_appears_on_sundays(db: CalendarDB) -> None:
    # Code uses full lowercase weekday names from wordlists.WEEKDAY_INDEX (e.g. "sunday").
    db.create_event(
        CalendarIntent(
            title="Sunday & Wed Club",
            date="2026-06-10",  # Wednesday
            start_time="11:00",
            end_time="12:00",
            recurrence="weekly",
            recur_days=["wednesday", "sunday"],
            recur_until="2026-06-24",
        )
    )

    sun1 = datetime.date(2026, 6, 14)
    sun2 = datetime.date(2026, 6, 21)
    assert sun1.weekday() == 6 and sun2.weekday() == 6

    for sun in (sun1, sun2):
        assert "Sunday & Wed Club" in _titles(db.get_events_for_day(sun))
        for mode in ("sunday", "monday"):
            view_prefs.apply(SimpleNamespace(week_starts=mode))
            assert "Sunday & Wed Club" in _titles(db.get_events_for_week(view_prefs.week_start(sun)))

    month_sundays = [r["date"] for r in db.get_events_for_month(2026, 6) if r["title"] == "Sunday & Wed Club"]
    assert "2026-06-14" in month_sundays
    assert "2026-06-21" in month_sundays

    between = db.get_events_between(datetime.date(2026, 6, 13), datetime.date(2026, 6, 22))
    assert [r["date"] for r in between if r["title"] == "Sunday & Wed Club"] == [
        "2026-06-14", "2026-06-17", "2026-06-21",
    ]


def test_daily_series_spanning_sunday_includes_sunday_in_all_reads(db: CalendarDB) -> None:
    db.create_event_from_dict({
        "title": "Daily Walk",
        "date": "2026-06-12",  # Friday
        "start_time": "08:00",
        "end_time": "08:30",
        "recurrence": "daily",
        "recurrence_end": "2026-06-16",  # Tuesday (skips Saturday Shabbat, keeps Sunday)
    })

    sunday = datetime.date(2026, 6, 14)
    assert "Daily Walk" in _titles(db.get_events_for_day(sunday))
    for mode in ("sunday", "monday"):
        view_prefs.apply(SimpleNamespace(week_starts=mode))
        assert "Daily Walk" in _titles(db.get_events_for_week(view_prefs.week_start(sunday)))
    assert "2026-06-14" in [r["date"] for r in db.get_events_for_month(2026, 6)]
    assert "2026-06-14" in [
        r["date"] for r in db.get_events_between(datetime.date(2026, 6, 12), datetime.date(2026, 6, 16))
    ]


def test_view_prefs_week_start_modes_both_cover_sunday(db: CalendarDB) -> None:
    sunday = datetime.date(2026, 6, 14)
    monday = datetime.date(2026, 6, 15)
    db.create_event_from_dict({
        "title": "Sunday Morning",
        "date": sunday.isoformat(),
        "start_time": "09:00",
        "end_time": "10:00",
    })

    view_prefs.apply(SimpleNamespace(week_starts="sunday"))
    assert view_prefs.first_weekday() == 6
    assert view_prefs.week_start(sunday) == sunday
    assert view_prefs.week_start(monday) == sunday
    assert 6 in view_prefs.weekday_order()
    assert "Sunday Morning" in _titles(db.get_events_for_week(view_prefs.week_start(monday)))

    view_prefs.apply(SimpleNamespace(week_starts="monday"))
    assert view_prefs.first_weekday() == 0
    assert view_prefs.week_start(sunday) == datetime.date(2026, 6, 8)
    assert view_prefs.week_start(monday) == monday
    assert 6 in view_prefs.weekday_order()
    assert "Sunday Morning" in _titles(db.get_events_for_week(view_prefs.week_start(sunday)))


def test_sunday_weekday_index_is_consistent_across_modules() -> None:
    assert datetime.date(2026, 6, 14).weekday() == 6
    assert wordlists.WEEKDAY_INDEX["sunday"] == 6
    assert wordlists.WEEKDAY_ABBR_INDEX["sunday"] == 6
    assert wordlists.WEEKDAY_ABBR_INDEX["sun"] == 6
    assert view_prefs.SUNDAY == 6
    assert view_prefs.DAY_NAMES.index("sun") == 6
    assert "sunday" in cal_action._GENERIC_TITLE_WORDS


@pytest.mark.parametrize("starts, today, booked, shown", [
    ("sunday", datetime.date(2026, 6, 15), datetime.date(2026, 6, 14), True),   # Monday sees Sunday
    ("sunday", datetime.date(2026, 6, 14), datetime.date(2026, 6, 14), True),   # Sunday sees itself
    ("sunday", datetime.date(2026, 6, 14), datetime.date(2026, 6, 13), False),  # not last Saturday
    ("monday", datetime.date(2026, 6, 14), datetime.date(2026, 6, 8), True),    # Mon-first: Sun is the end
    ("monday", datetime.date(2026, 6, 15), datetime.date(2026, 6, 14), False),
])
def test_this_week_follows_the_persons_week_start(db: CalendarDB, monkeypatch, starts, today,
                                                  booked, shown) -> None:
    """Regression (TASKS 65): "this week" was always Monday-first."""
    db.create_event_from_dict({
        "title": "Sunday Kickoff",
        "date": booked.isoformat(),
        "start_time": "09:00",
        "end_time": "10:00",
    })
    monkeypatch.setattr(_clock, "today", lambda: today)
    monkeypatch.setattr("assistant.db.get_db", lambda: db)
    reply = cal_action.QueryScheduleAction().execute(
        QueryScheduleIntent(scope="week", query_type="full"),
        SimpleNamespace(ui=SimpleNamespace(week_starts=starts)),
    )
    assert ("Sunday Kickoff" in reply) is shown


def test_a_hand_made_multi_day_weekly_series_keeps_its_weekdays(db: CalendarDB) -> None:
    """Regression (TASKS 65): the "+" form's path stored no recur_days."""
    first = db.create_event_from_dict({
        "title": "Run", "date": "2026-06-10", "start_time": "07:00", "end_time": "08:00",
        "recurrence": "weekly", "recurrence_end": "2026-07-10",
        "recur_days": ["wednesday", "sunday"],
    })
    rows = db.get_events_between(datetime.date(2026, 6, 10), datetime.date(2026, 7, 10))
    ours = [r for r in rows if r["title"] == "Run"]
    assert ours and all(r["recur_days"] == "wednesday,sunday" for r in ours), first
