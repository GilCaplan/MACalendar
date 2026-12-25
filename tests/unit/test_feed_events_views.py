"""A team calendar's events sit BEHIND yours and its all-day items are chips
(Gil, 2026-12-13: "anything shared should be at the back … looks messy").

Before: a feed's all-day items were 12a–11:59p timed events — full-height green
slabs drawn over his own events, stretching the visible hours to a full 24.
Real views over a real scratch calendar, real clicks.
"""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.calendar_ui import feed_events as fe

pytestmark = pytest.mark.filterwarnings("ignore")

DAY = dt.date(2026, 12, 15)          # a Tuesday


# ---------------------------------------------------------------------------
# the rules, no Qt
# ---------------------------------------------------------------------------

def test_what_sits_behind():
    assert fe.behind({"source": "ics"}) and fe.behind({"shared": 1})
    assert not fe.behind({"source": "local"}) and not fe.behind({})
    assert not fe.behind({"source": "google"})            # two-way: it is your own calendar


def test_all_day_is_the_importers_convention():
    assert fe.is_all_day({"start_time": "00:00", "end_time": "23:59"})
    assert fe.is_all_day({"start_time": "00:00", "end_time": "24:00"})
    assert not fe.is_all_day({"start_time": "09:00", "end_time": "23:59"})


def test_every_event_behind_is_a_chip_and_yours_stay_on_the_hours():
    """Gil, 2026-12-15: a team calendar's items are "a small square with the
    title showing not tied to hour" — its timed ones too, not only all-day."""
    feed = {"source": "ics", "start_time": "00:00", "end_time": "23:59", "title": "leave"}
    own = {"source": "local", "start_time": "00:00", "end_time": "23:59", "title": "travel"}
    late = {"source": "ics", "start_time": "14:00", "end_time": "15:00", "title": "review"}
    timed_feed = {"source": "ics", "start_time": "09:00", "end_time": "10:00", "title": "sync"}
    mine = {"source": "local", "start_time": "09:00", "end_time": "10:00", "title": "dentist"}
    shared = {"shared": 1, "start_time": "11:00", "end_time": "12:00", "title": "lunch"}
    timed, chips = fe.split_all_day([late, feed, own, timed_feed, mine, shared])
    assert timed == [own, mine]
    assert chips == [feed, timed_feed, shared, late]          # all-day first, then by time
    assert fe.when(timed_feed) == "09:00–10:00" and fe.when(feed) == "All day"


def test_muted_colour():
    assert fe.muted("#34a853", 0.5) == "rgba(52,168,83,0.5)"
    assert fe.muted("teal") == "teal" and fe.muted("") == ""


def test_a_feed_event_is_stacked_under_your_own():
    from assistant.calendar_ui.stack_layout import stacked_layout
    own = {"title": "mine", "start_time": "09:00", "end_time": "10:00", "source": "local"}
    feed = {"title": "team", "start_time": "09:00", "end_time": "10:00", "source": "ics"}
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])                          # noqa: E731
    longer = {**feed, "end_time": "12:00"}
    for mode, other in (("stack", feed), ("indent", longer)):
        placed = stacked_layout([own, other], 400, 60, 20, 4, 4, 16, to_min, mode=mode)
        by = {p.event["title"]: p.depth for p in placed}
        assert by["team"] < by["mine"], mode             # 0 = the bottom of the stack
    # at the very same hours one would hide the other's name whole: side by side
    a, b = sorted(stacked_layout([own, feed], 400, 60, 20, 4, 4, 16, to_min, mode="indent"), key=lambda p: p.x)
    assert a.x + a.w <= b.x


# ---------------------------------------------------------------------------
# the views
# ---------------------------------------------------------------------------

@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cal(tmp_path):
    from assistant.db import CalendarDB
    return CalendarDB(path=str(tmp_path / "feed.db"))


def _own(cal, title="Dentist", start="10:00", end="11:00", day=DAY):
    from assistant.actions.calendar.intent import CalendarIntent
    return cal.create_event(CalendarIntent(title=title, date=day.isoformat(),
                                           start_time=start, end_time=end))


def _feed(cal, uid, title, start="00:00", end="23:59", day=DAY):
    cal.upsert_external_event("ics:1", uid, {
        "title": title, "date": day.isoformat(), "start_time": start, "end_time": end,
        "location": "", "description": "", "attendees": "", "color": "#34a853"})


def _pills(widget):
    from PyQt6.QtCore import QCoreApplication, QEvent

    from assistant.calendar_ui.allday_pill import AllDayPill, MorePill
    # a refresh retires its old chips with deleteLater(); until the loop runs
    # them findChildren still counts them (CI timing showed 4 chips, not 2)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return (widget.findChildren(AllDayPill), widget.findChildren(MorePill))


def test_day_view_makes_chips_of_the_all_day_items_and_keeps_the_grid_yours(app, cal):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from assistant.calendar_ui.day_view import DayView
    _own(cal)
    for i, who in enumerate(("Aviv on leave", "Alan on leave", "Ben on duty")):
        _feed(cal, f"u{i}", who)
    _feed(cal, "u9", "Team sync", "14:00", "15:00")
    day = DayView(cal)
    day.resize(900, 700)
    day.show()
    day.navigate(DAY)

    blocks = day._timeline._event_widgets
    assert [b.event["title"] for b in blocks] == ["Dentist"]        # no slabs, and no team block on the hours
    chips, more = _pills(day._allday_strip)
    assert sorted(c.event["title"] for c in chips[:3]) == ["Alan on leave", "Aviv on leave", "Ben on duty"]
    assert chips[3].event["title"] == "Team sync"                    # timed: after the all-day ones
    assert "14:00–15:00" in chips[3].toolTip() and "All day" in chips[0].toolTip()
    assert not more and day._allday_strip.isVisible()
    assert day._span == tuple(day._hours)            # the day was NOT stretched to 24 hours

    got = []
    day.event_clicked.connect(got.append)
    QTest.mouseClick(chips[0], Qt.MouseButton.LeftButton)
    assert got and got[0]["title"] == chips[0].event["title"]


def test_a_team_event_at_your_hour_is_a_chip_and_your_block_stays_whole(app, cal):
    """It used to be a muted block under yours, sharing the hour's width."""
    from assistant.calendar_ui.day_view import DayView
    _own(cal, "Mine", "09:00", "10:00")
    _feed(cal, "t", "Team sync", "09:00", "10:00")
    day = DayView(cal)
    day.resize(900, 700)
    day.show()
    day.navigate(DAY)
    assert [b.event["title"] for b in day._timeline._event_widgets] == ["Mine"]
    chips, _more = _pills(day._allday_strip)
    assert [c.event["title"] for c in chips] == ["Team sync"]


def test_your_own_all_day_event_keeps_its_block(app, cal):
    from assistant.calendar_ui.day_view import DayView
    _own(cal, "Travel day", "00:00", "23:59")
    day = DayView(cal)
    day.resize(900, 700)
    day.show()
    day.navigate(DAY)
    assert [b.event["title"] for b in day._timeline._event_widgets] == ["Travel day"]
    assert _pills(day._allday_strip) == ([], [])


def test_week_view_caps_a_days_chips_and_every_item_stays_reachable(app, cal):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from assistant.calendar_ui.week_view import WeekView
    _own(cal)
    for i in range(4):
        _feed(cal, f"w{i}", f"On leave {i}")
    _feed(cal, "w4", "On leave 4", "13:00", "14:00")       # timed: a chip too
    week = WeekView(cal)
    week.resize(1100, 700)
    week.show()
    week.navigate(DAY)
    assert [b.event["title"] for c in week._day_columns for b in c._event_widgets] == ["Dentist"]
    chips, more = _pills(week._allday_row)
    assert len(chips) == WeekView.ALLDAY_CHIPS and len(more) == 1
    assert more[0]._text == f"+{5 - WeekView.ALLDAY_CHIPS} more"
    assert week._allday_row.isVisible()

    got = []
    week.event_clicked.connect(got.append)
    QTest.mouseClick(chips[0], Qt.MouseButton.LeftButton)
    assert got[0]["title"].startswith("On leave")
    got.clear()
    shown = {c.event["title"] for c in chips}
    rest = {e["title"] for e in more[0]._events}
    assert shown | rest == {f"On leave {i}" for i in range(5)} and not shown & rest


def test_text_on_a_muted_block_is_chosen_from_the_colour_it_really_shows():
    """White on the opaque green went faint once the block was translucent over
    a light grid; the ink follows the BLENDED colour, in both themes."""
    from assistant.calendar_ui import styles
    on = styles.on_color
    team = {"source": "ics"}
    mine = {"source": "local"}
    green = "#34a853"
    assert fe.ink(mine, green, on, False) == on(green)                  # yours: unchanged
    assert fe.ink(team, green, on, False) != on(green) or on(fe.blend(green, styles.GRAY_BG)) == on(green)
    light_shown = fe.blend(green, styles.GRAY_BG)
    assert fe.ink(team, green, on, False) == on(light_shown)
    assert fe.blend("#000000", "#ffffff", 0.5) == "#808080" and fe.blend("teal", "#fff") == "teal"


def test_a_click_in_the_last_pixels_of_an_hour_never_makes_minute_60():
    """The week view's click handler computed minute 60 at an hour height of 26
    px and PyQt aborted the app (crash report, 2026-12-13). Every pixel of every
    plausible hour height must give a real time."""
    import datetime as _dt

    from assistant.calendar_ui import view_prefs as vp
    for hh in range(4, 90):
        for y in range(0, hh * 24 + hh):
            h, m = vp.slot_time(y, hh)
            _dt.time(h, m)                                   # raises if not a real time
            assert m in (0, 15, 30, 45)
    assert vp.slot_time(25, 26) == (0, 45)                   # the pixel that crashed
    assert vp.slot_time(30, 60) == (0, 30) and vp.slot_time(75, 60) == (1, 15)
    assert vp.slot_time(-5, 60) == (0, 0)


def test_the_phone_draws_the_same_calendars_as_chips():
    """The phone's copy of the rule (FeedChips.swift) must name the same feed
    source as feed_events, and both its views must go through it: until
    2026-12-15 the phone drew the team calendar as full-height slabs while the
    Mac drew chips, and nothing compared the two."""
    from pathlib import Path

    from assistant.calendar_ui.feed_events import FEED_SOURCE
    cal = Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Calendar"
    rule = (cal / "FeedChips.swift").read_text()
    assert f'feedSource = "{FEED_SOURCE}"' in rule
    assert "e.shared == true || (e.source == feedSource && ((e.onHours ?? 0) == 0 || isAllDay(e)))" in rule
    for view in ("WeekView.swift", "DayView.swift"):
        src = (cal / view).read_text()
        assert "FeedChips.split(" in src, view
    # the week's columns are handed eventsForDay, already the timed half
    assert "FeedChips.ownAllDay(timed)" in (cal / "DayView.swift").read_text()
    assert "FeedChips.ownAllDay(events)" in (cal / "WeekView.swift").read_text()
    assert "FeedChips.split(allForDay(date)).timed" in (cal / "WeekView.swift").read_text()
