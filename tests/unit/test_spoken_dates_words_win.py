"""A long spoken date and a from-to range, read from the words when the model
kept only part of them (2026-12-03: 'duty is on Wednesday, January 13, 2027,
from 11:45 to 13:00' became Wednesday 9 December at 9:00)."""
from __future__ import annotations

import datetime as dt

from assistant.engine.decompose_validate import checks
from assistant.engine.decompose_validate.resolve import resolve_date

A = dt.date(2026, 12, 3)


def _item(text, time):
    return {"text": text, "time": time, "kind": "event", "date": None, "start_time": None,
            "end_time": None, "recurrence": None, "recur_days": []}


def test_the_date_reader_takes_day_month_order_and_a_spoken_year():
    assert resolve_date("wednesday, january 13, 2027", A) == "2027-01-13"
    assert resolve_date("january 13, 2028", A) == "2028-01-13"           # the year said, not the next one
    assert resolve_date("13 january 2027", A) == "2027-01-13"
    assert resolve_date("on 5 march", A) == "2027-03-05"
    assert resolve_date("february 30, 2027", A) is None                   # no such day: never a guess
    assert resolve_date("at 13 sharp tuesday", A) == "2026-12-08"         # a number beside a non-month stays out


def test_one_item_takes_the_sentences_day_and_hours_the_model_dropped():
    said = "Duty is on Wednesday, January 13, 2027, from 11:45 to 13:00."
    out, fixes, _ = checks.run([_item("duty", "Wednesday")], said, A)
    assert (out[0]["date"], out[0]["start_time"], out[0]["end_time"]) == ("2027-01-13", "11:45", "13:00")
    assert {f.rule for f in fixes} >= {"lone_item_words"}
    out, _, _ = checks.run([_item("review", "")], "book performance review on march 23rd at 4pm", A)
    assert (out[0]["date"], out[0]["start_time"]) == ("2027-03-23", "16:00")


def test_what_the_item_already_holds_is_kept_and_two_items_are_never_touched():
    out, fixes, _ = checks.run([_item("dentist", "tomorrow at 3")], "dentist tomorrow at 3", A)
    assert (out[0]["date"], out[0]["start_time"]) == ("2026-12-04", "15:00")
    assert not [f for f in fixes if f.rule == "lone_item_words"]
    two = [_item("lunch", "today at 1"), _item("dinner", "")]
    out, fixes, _ = checks.run(two, "lunch today at 1 and dinner on january 13 from 7 to 9", A)
    assert not [f for f in fixes if f.rule == "lone_item_words"]          # the range may be the dinner's
    assert out[1]["start_time"] is None
