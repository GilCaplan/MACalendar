"""An event that runs past midnight (2026-12-25): "night shift tomorrow 8pm to 6am"
could not be booked, "party on saturday 9pm to 1am" was read as 01:00 to 02:00, and
one that was in the calendar was drawn a quarter of an hour long."""
import datetime as dt

import pytest

from assistant.engine.decompose_validate import checks, resolve
from assistant.engine.segmentation.fastseg.fastseg import find_time_refs

FRIDAY = dt.date(2026, 12, 25)


@pytest.mark.parametrize("said, start, end", [
    ("work tomorrow from 10pm to 2am", "22:00", "02:00"),
    ("night shift tomorrow 8pm to 6am", "20:00", "06:00"),
    ("movie tomorrow 11:30 pm until midnight", "23:30", "00:00"),
    ("from 10 at night until 6 in the morning", "22:00", "06:00"),
])
def test_the_end_is_the_morning_after(said, start, end):
    got = resolve.resolve(said, FRIDAY, said, action=said)
    assert (got["start_time"], got["end_time"]) == (start, end)
    assert any(r.kind == "range" for r in find_time_refs(said))
    item = {"text": said, "time": said, "date": got["date"], "start_time": start, "end_time": end}
    fixes, flags = [], []
    checks.end_after_start(item, got, said, FRIDAY, fixes, flags)
    assert not fixes and not flags and item["end_time"] == end


@pytest.mark.parametrize("said", ["lunch from 12 to 1", "from 9 to 2:30", "dinner 7pm to 9pm", "move my 9pm to 8am",
                                  "gym from 11 to 12am", "from 3 to 4pm"])
def test_only_words_that_say_both_halves_run_past_midnight(said):
    assert resolve.overnight(said) is None


def test_the_fast_reader_books_it_on_the_evening_named(registry_with_real_actions):
    from assistant.engine.fastrule.fastrule import FastRule
    from assistant.intent.rule_parser import RULE_THRESHOLD
    got = FastRule(RULE_THRESHOLD).run("party on saturday 9pm to 1am")
    party = got.intents[0][1]
    assert got.committed and (party.start_time, party.end_time) == ("21:00", "01:00")
    assert dt.date.fromisoformat(party.date).weekday() == 5


def test_it_is_drawn_to_the_end_of_its_day():
    from assistant.calendar_ui.stack_layout import stacked_layout

    def to_min(t):
        h, m = t.split(":")
        return int(h) * 60 + int(m)
    placed = stacked_layout([{"id": 1, "title": "party", "start_time": "21:00", "end_time": "01:00"}],
                            400, 60, 20, 0, 0, 10, to_min)
    assert abs(placed[0].top - 21 * 60) < 3 and placed[0].height >= 175
