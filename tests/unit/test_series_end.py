"""Where a series stops, as both readers hear it (`intent/series_end.py`)."""
import datetime as dt

import pytest

from assistant.engine.decompose_validate.resolve import resolve_until
from assistant.engine.ingest.repair import repair_command_frames
from assistant.intent.rule_parser import RuleBasedParser, _extract_temporal

WED = dt.date(2026, 9, 9)


@pytest.mark.parametrize("said, last", [
    ("every day until october 6", "2026-10-05"),
    ("every day up to and including october 6", "2026-10-06"),
    ("every friday until and including the 1st of november", "2026-11-01"),
    ("weekly until december 1 inclusive", "2026-12-01"),
    ("every monday ending on december 7", "2026-12-07"),
    ("every monday before december 1", "2026-11-30"),
    ("every other week before november 15", "2026-11-14"),
    ("every day before friday", "2026-09-10"),
    # How long it runs, from today or from its first day (it took the default of 8 weeks).
    ("every tuesday at 5pm for a month", "2026-10-08"),
    ("every monday for 3 weeks", "2026-09-29"),
    ("every day for the next 10 days", "2026-09-18"),
    ("every sunday starting september 20 for two weeks", "2026-10-03"),
    ("every month for a year", "2027-09-08"),
    ("every monday for 2 hours", None),
    ("every year for two weeks", None),
    # When in the cycle, not where the series stops: the day comes round as
    # often as the series does.
    ("every friday before shabbat", None),
    ("every month before the 5th", None),
    ("every year before december 1", None),
    # No day named, a lead time, or no series at all.
    ("every monday before lunch", None),
    ("every day at 7 remind me a day before", None),
    ("finish the essay before december 1", None),
])
def test_both_readers_agree_where_it_stops(said, last):
    text = repair_command_frames(said)
    assert resolve_until(text, WED) == last
    assert _extract_temporal(text, WED)["recur_until"] == last


@pytest.mark.parametrize("end", ["until february 1", "up to and including february 1", "before february 1"])
def test_the_end_stays_out_of_the_title(end, registry_with_real_actions):
    said = repair_command_frames(f"schedule yoga every sunday at 5pm {end}")
    got = RuleBasedParser(registry_with_real_actions).analyze(said, current_view="month").raw_slots["create_event"]
    assert got["title"].lower() == "yoga"


def test_all_inclusive_is_not_an_end():
    said = "book the resort until sunday all inclusive"
    assert repair_command_frames(said) == said
