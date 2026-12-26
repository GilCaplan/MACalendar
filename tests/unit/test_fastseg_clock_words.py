"""FastSeg: a clock said with a number word (2026-09-24)."""
# ---------------------------------------------------------------------------
# A clock said with a NUMBER WORD (2026-09-24). "ten past nine in the morning"
# read as 09:00 (the longer "nine in the morning" won), and "at seven pm",
# "at eleven.", "at four on saturday" found no clock at all — a real command,
# "tomorrow at one …", was saved with "nothing in the words said it".
# ---------------------------------------------------------------------------
import importlib as _il

import pytest

_FS = _il.import_module("assistant.engine.segmentation.fastseg.fastseg")


@pytest.mark.parametrize("said,time_has", [
    ("on tuesday at ten past nine in the morning", "ten past nine in the morning"),
    ("dinner at seven pm", "at seven pm"),
    ("dinner at eight p.m. tomorrow", "at eight p.m."),
    ("meet at eleven.", "at eleven"),
    ("haircut at four on saturday", "at four"),
    ("lunch at one tomorrow", "at one"),
    ("remind me at nine to call", "at nine"),
])
def test_a_number_word_clock_is_a_time(said, time_has):
    (item,) = _FS.fastseg(said)
    assert time_has in item["time"]
    assert time_has.split()[-1].strip(".") not in item["action"].split()


@pytest.mark.parametrize("said", [
    "add scan at twelve weeks", "at one point i need to call mom", "i am at one with nature",
])
def test_a_number_word_that_is_not_a_clock_stays_a_word(said):
    refs = [r.kind for r in _FS.find_time_refs(said)]
    assert "clock" not in refs


@pytest.mark.parametrize("said,action", [
    ("dinner at 8 p.m.", "dinner"), ("dinner at eight p.m.", "dinner"),
    ("call mom at 11 a.m.", "call mom"),
])
def test_a_meridiem_ending_the_command_leaves_the_title(said, action):
    """The cut trims the final "." off the last piece, so the clock ran one
    character past it and was read as an EDGE reference — right time, never
    stripped from the title ('dinner at 8 p.m')."""
    (item,) = _FS.fastseg(said)
    assert item["action"] == action


@pytest.mark.parametrize("said", [
    "remind me to email Drew about the conference tomorrow",
    "remind me to text Sam about the meeting tomorrow",
])
def test_a_written_message_about_an_event_stays_a_todo(said):
    """DEVQA Q47: a written message stays a to-do — the conference is what the
    email is ABOUT, not something being booked."""
    (item,) = _FS.fastseg(said)
    assert item["tag"] == "task"


def test_a_call_about_an_event_is_still_an_encounter():
    (item,) = _FS.fastseg("remind me to call Drew about the conference tomorrow")
    assert item["tag"] == "event"


def test_a_counted_list_of_hours_is_one_of_each():
    from assistant.engine.segmentation.fastseg.fastseg import fastseg
    said = [(x["action"], x["time"]) for x in fastseg("schedule three meetings on monday at 9, 11 and 2")]
    assert said == [("schedule meeting", f"on monday at {h}") for h in (9, 11, 2)]
    assert {x["action"] for x in fastseg("book two classes at 9 and 11 on monday")} == {"book class"}


def test_the_fast_reader_leaves_a_list_of_hours_to_the_split(registry_with_real_actions):
    from assistant.engine.fastrule.fastrule import FastRule
    for words in ("meetings at 9 and 11 on monday", "schedule meetings on monday at 9, 11 and 2"):
        assert not FastRule(0.75).run(words, "today").committed      # booked the first, dropped the rest
    assert FastRule(0.75).run("book gym at 6pm tomorrow", "today").committed


def test_taking_them_somewhere_at_its_own_hour_is_a_second_thing():
    from assistant.engine.segmentation.fastseg.fastseg import fastseg
    assert [x["action"] for x in fastseg("pick up the kids at 4 on sunday and drop them at grandma's at 5")] == ["pick up the kids", "drop them at grandma's"]
    assert len(fastseg("i finished the report, so take it off my list")) == 1
    assert [x["action"] for x in fastseg("meetings at 9 and 11 on monday")] == ["meeting", "meeting"]       # the bare plural asked what is on
