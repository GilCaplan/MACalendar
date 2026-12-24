"""Repeating events, and the cadences that cannot be represented.

recurrence is one of daily, weekly or monthly. Anything else the speaker says
gets rounded to one of those, and the rounding was happening silently — which
is fine when it is right and dangerous when it is not:

    "standup every sunday and tuesday at 9am"
        two weekly series, both starting on a Wednesday. 106 events, not one
        of them on a Sunday or a Tuesday.
    "therapy every other tuesday at 5pm"
        one event. Not a fortnightly series, not a weekly one — one.
    "daven mincha every weekday at 1:30pm"
        366 daily events, including every Shabbat.

The anchor bug is fixed. The rounding is not — it cannot be, without a richer
model — so it is announced instead.
"""
from __future__ import annotations

import datetime

import pytest

from assistant.engine.decompose_validate.resolve import resolve_until
from assistant.engine.decompose_validate.text_helpers import unsupported_cadence as _unsupported_cadence


@pytest.mark.parametrize("text, label", [
    ("therapy every other tuesday at 5pm", "every other week"),
    ("standup fortnightly at 9am", "every other week"),
    ("gym twice a week at 6am", "more than once a period"),
    ("daven mincha every weekday at 1:30pm", "weekdays only"),
    ("standup every sunday and tuesday at 9am", "two days a week"),
])
def test_cadences_the_model_cannot_express_are_detected(text, label):
    assert _unsupported_cadence(text) == label


@pytest.mark.parametrize("text", [
    "gym every monday at 6am",
    "go pray mincha-maariv every day at 1900 until oct 6th",
    "pay rent every month on the 1st",
    "lunch with Tal every friday at noon",
    "dentist on thursday at 9am",
])
def test_expressible_cadences_are_not_flagged(text):
    """A false warning on a series it handled correctly is noise, and noise on
    every event is how a warning stops being read."""
    assert _unsupported_cadence(text) is None


# ---------------------------------------------------------------- end dates

WEDNESDAY = datetime.date(2026, 9, 2)


@pytest.mark.parametrize("text, last", [
    ("go pray mincha-maariv every day at 1900 until Oct 6th", "2026-10-05"),
    ("every day until October 6", "2026-10-05"),
    ("daily standup at 9am till friday", "2026-09-03"),
    ("walk the dog every evening up to Oct 6", "2026-10-05"),
])
def test_until_excludes_the_day_it_names(text, last):
    """The owner's reading, stated plainly: "until" is the boundary you stop
    at, not the last one you keep. English supports both; this project picks
    one so it is predictable rather than guessed per sentence."""
    assert resolve_until(text, WEDNESDAY) == last


@pytest.mark.parametrize("text, last", [
    ("every day through Oct 6th", "2026-10-06"),
    ("every day including October 6", "2026-10-06"),
    ("shacharit every morning until the end of September", "2026-09-30"),
])
def test_saying_so_keeps_the_last_day(text, last):
    """"through", "including" — and "end of", where the phrase names the final
    day rather than a boundary beyond it."""
    assert resolve_until(text, WEDNESDAY) == last


@pytest.mark.parametrize("text", ["gym every monday at 6am", "mincha every day at 1900"])
def test_a_series_with_no_end_word_has_no_end(text):
    assert resolve_until(text, WEDNESDAY) is None
