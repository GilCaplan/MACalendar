"""The phone's own reader (`MACalendar-iOS/Engine/LocalEngine.swift`, DEVQA Q85).

With no Mac, this is what a spoken or typed command means. These pin the
rulings it carries over from the Mac (Q25/Q26/Q47/Q50/Q57/Q61, the bare-hour
convention) and the one thing it must never do: act on a guess. The broad
measurement is `scripts/phone_engine_board.py` (FastRule TRAIN rows and the
HWU-64 real speech outside the sealed 300).

macOS only: it compiles the engine with `swiftc` against Foundation.
"""
from __future__ import annotations

import json
import pathlib
import platform
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
IOS = ROOT / "MACalendar-iOS"
NOW = "2026-10-02T10:00:00"          # a Friday

pytestmark = pytest.mark.skipif(platform.system() != "Darwin" or not shutil.which("swiftc"),
                                reason="needs swiftc and Apple's Foundation")


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    exe = tmp_path_factory.mktemp("engine") / "local_engine_cli"
    subprocess.run(["swiftc", "-parse-as-library", str(IOS / "MACalendar-iOS/Engine/LocalEngine.swift"),
                    str(IOS / "Tools/local_engine_cli.swift"), "-o", str(exe)], check=True, capture_output=True)

    def read(text: str, rows=None, lists=None) -> list[dict]:
        req = {"text": text, "now": NOW}
        if rows is not None:
            req["rows"] = rows
        if lists is not None:
            req["lists"] = lists
        out = subprocess.run([str(exe)], input=json.dumps(req) + "\n", capture_output=True, text=True, check=True)
        return json.loads(out.stdout)["actions"]
    return read


def one(actions):
    assert len(actions) == 1, actions
    return actions[0]


@pytest.mark.parametrize("said, kind, title, date, start", [
    ("call mom tonight", "event", "call mom", "2026-10-02", "19:00"),               # it was 9 in the morning
    ("run every morning at 6", "event", "run", "2026-10-02", "06:00"),
    ("book club on the first monday of the month at 8pm", "event", "book club", "2026-10-05", "20:00"),
    ("dinner with Dana on saturday the 10th at 7", "event", "dinner with Dana", "2026-10-10", "19:00"),
    ("dentist tomorrow at 3", "event", "dentist", "2026-10-03", "15:00"),          # bare hour 1-8 is PM
    ("gym at 7 in the morning", "event", "gym", "2026-10-02", "07:00"),
    ("lunch with Dana on monday", "event", "lunch with Dana", "2026-10-05", "09:00"),   # Q47: a person on a day
    ("remind me to water the plants tonight", "todo", "water the plants", "2026-10-02", None),   # Q47: not a clock
    ("buy milk", "todo", "buy milk", None, None),                                   # no time: a to-do
    ("pay rent friday", "todo", "pay rent", "2026-10-09", None),                    # Q26: a bare day decides nothing
    ("i need to schedule a haircut", "todo", "schedule a haircut", None, None),
    ("book a meeting with Jamie in two days at 14:00 to discuss the budget", "event",
     "meeting with Jamie about the budget", "2026-10-04", "14:00"),                 # Q56
])
def test_what_a_create_means(engine, said, kind, title, date, start):
    a = one(engine(said))
    assert (a["op"], a["kind"], a["title"]) == ("create", kind, title)
    assert a.get("date") == date and a.get("start") == start


@pytest.mark.parametrize("said, want", [                    # NOW is friday 2026-10-02
    ("gym on monday and wednesday at 6pm", [("gym", "2026-10-05", "18:00"), ("gym", "2026-10-07", "18:00")]),
    ("gym on monday at 7 and yoga on wednesday at 8", [("gym", "2026-10-05", "19:00"), ("yoga", "2026-10-07", "20:00")]),
    ("dentist on the 5th and the 7th at 9", [("dentist", "2026-10-05", "09:00"), ("dentist", "2026-10-07", "09:00")]),
    ("dentist on the 5th and 7th at 9", [("dentist", "2026-10-05", "09:00"), ("dentist", "2026-10-07", "09:00")]),
    ("dentist on the 3rd and 10th of february at 9", [("dentist", "2027-02-03", "09:00"), ("dentist", "2027-02-10", "09:00")]),
])
def test_every_day_in_a_list_is_booked(engine, said, want):
    assert [(a["title"], a["date"], a["start"]) for a in engine(said)] == want     # one, called "gym and wednesday"


@pytest.mark.parametrize("said, date, start", [             # the Mac's own answers (test_changes_by_voice)
    ("yoga a week from monday at 5pm", "2026-10-12", "17:00"),              # was that monday
    ("yoga monday week at half five", "2026-10-12", "17:30"),
    ("yoga a week from tomorrow at 5pm", "2026-10-10", "17:00"),
    ("yoga a fortnight today at 5pm", "2026-10-16", "17:00"),
    ("yoga tomorrow at ten to six", "2026-10-03", "17:50")])
def test_a_day_counted_in_weeks_and_a_clock_in_words(engine, said, date, start):
    a = one(engine(said))
    assert (a["title"], a["date"], a["start"]) == ("yoga", date, start)


def test_every_day_but_one(engine):
    a = one(engine("yoga every day at 7am except friday"))
    assert a["title"] == "yoga" and a["recur_days"] == ["sunday", "monday", "tuesday", "wednesday", "thursday"]


@pytest.mark.parametrize("said", ["don't cancel yoga", "swap piano and yoga", "undo that", "cancel all yoga classes",
                                  "delete the yoga series", "from now on yoga is at 8pm"])
def test_what_it_cannot_do_is_left_unread(engine, said):
    assert engine(said) == []                               # each was a to-do of those words, or one of the series


def test_two_weeks_from_now_on_a_calendar_is_a_date(engine):
    assert one(engine("mark two weeks from now on my calendar as my birthday"))["title"] == "my birthday"


def test_to_be_finished_by_a_day_is_still_to_do(engine):
    assert one(engine("finish the report by friday"))["op"] == "create"
    assert one(engine("finish the laundry"))["op"] == "complete"
    assert one(engine("don't forget to buy milk"))["title"] == "buy milk"


def test_a_series_gets_its_cadence_and_the_default_end(engine):
    a = one(engine("standup every weekday at 9:30"))
    assert a["recurrence"] == "weekly" and a["recur_days"] == ["monday", "tuesday", "wednesday", "thursday", "friday"]
    assert a["recurrence_end"] == "2026-11-27"                                     # Q57: weekly, 8 weeks
    b = one(engine("remind me to feed the cat once a week until this coming saturday"))
    assert b["kind"] == "event" and b["recurrence"] == "weekly"                    # Q61
    assert b["recurrence_end"] == "2026-10-02"                                     # "until" excludes its day


@pytest.mark.parametrize("said, title, first, last", [
    ("camping from january 21 to january 25", "camping", "2027-01-21", "2027-01-25"),
    ("trip to eilat from monday to wednesday", "trip to eilat", "2026-10-05", "2026-10-07"),
    ("vacation january 24-28", "vacation", "2027-01-24", "2027-01-28"),
    ("fair 5 to 9 march", "fair", "2027-03-05", "2027-03-09"),
    ("a tour december 30 through january 2", "tour", "2026-12-30", "2027-01-02"),
    ("conference from the 12th until the 15th of october", "conference", "2026-10-12", "2026-10-14"),  # its day is left out
])
def test_one_thing_over_several_days_is_on_each_of_them(engine, said, title, first, last):
    a = one(engine(said))
    assert (a["kind"], a["title"], a["date"], a["recurrence_end"]) == ("event", title, first, last)
    assert a["recurrence"] == "daily" and a["all_day"] and a.get("start") is None


@pytest.mark.parametrize("said", [
    "work from 9 to 5 on monday", "call from 3pm to 4pm march 5", "client call between 2 and 4 march 5th",
    "dinner between monday and wednesday", "reserve duty from 3/1 to 10/1", "gym january 5 at 6pm"])
def test_hours_and_a_choice_of_days_are_not_several_days(engine, said):
    assert not one(engine(said)).get("recurrence")


@pytest.mark.parametrize("said, first, last", [
    ("what do i have from monday to wednesday", "2026-10-05", "2026-10-07"),
    ("am i free between monday and wednesday?", "2026-10-05", "2026-10-07"),
    ("what do i have next week", "2026-10-04", "2026-10-10"),
    ("what's on this weekend", "2026-10-02", "2026-10-03"),
    ("what do i have next month", "2026-11-01", "2026-11-30"),
    ("what do i have on tuesday next week", "2026-10-06", None),
    ("what do i have next tuesday", "2026-10-06", None),
])
def test_a_question_covers_the_days_it_names(engine, said, first, last):
    a = one(engine(said))
    assert (a["op"], a["date"], a.get("range_end")) == ("query", first, last)


def test_what_comes_next_looks_past_today(engine):
    a = one(engine("what's my next event"))
    assert a["next_only"] and a["range_end"] == "2026-12-01"


def test_a_series_said_to_run_for_a_while_stops_then(engine):
    assert one(engine("gym every monday at 6pm for the next 6 weeks"))["recurrence_end"] == "2026-11-12"
    assert one(engine("book piano every tuesday at 5pm for a month"))["recurrence_end"] == "2026-11-01"


def test_a_call_to_a_role_is_an_event_and_a_todo(engine):
    a = one(engine("call the plumber tomorrow"))
    assert a["kind"] == "event" and a["start"] == "09:00" and a["linked_todo"]       # Q50
    b = one(engine("call Mom tomorrow"))
    assert b["kind"] == "event" and not b["linked_todo"]


def test_two_asks_in_one_breath(engine):
    acts = engine("add milk to my shopping list and then book the dentist tuesday at 4")
    assert [(a["op"], a["kind"]) for a in acts] == [("create", "todo"), ("create", "event")]
    assert len(engine("buy milk and eggs")) == 1


ROWS = [{"id": 1, "kind": "event", "title": "dentist appointment", "date": "2026-10-03", "start": "15:00"},
        {"id": 2, "kind": "event", "title": "team meeting", "date": "2026-10-05", "start": "10:00"},
        {"id": 3, "kind": "event", "title": "team meeting", "date": "2026-10-12", "start": "10:00"},
        {"id": 4, "kind": "todo", "title": "buy milk", "date": "", "start": ""}]


def test_an_edit_names_one_row_or_does_nothing(engine):
    assert one(engine("delete the dentist", ROWS))["match"] == 1
    many = one(engine("cancel the team meeting", ROWS))
    assert many.get("match_many") == [2, 3]                       # ambiguous: ask, never guess
    assert one(engine("cancel the team meeting on monday", ROWS))["match"] == 2
    gone = one(engine("delete the yoga class", ROWS))
    assert gone["op"] == "delete" and gone.get("match") is None   # nothing to point at: say so
    vague = one(engine("delete this reminder", ROWS))
    assert vague["target"] == "" and vague.get("match") is None


def test_moves_ticks_and_questions(engine):
    m = one(engine("move the dentist to monday at 4", ROWS))
    assert (m["op"], m["date"], m["start"], m["match"]) == ("update", "2026-10-05", "16:00", 1)
    p = one(engine("push the team meeting on monday back an hour", ROWS))
    assert p["shift_minutes"] == 60
    assert one(engine("push the team meeting on monday an hour later", ROWS))["shift_minutes"] == 60
    assert one(engine("push the dentist by 30 minutes", ROWS))["shift_minutes"] == 30       # was a to-do of those words
    t = one(engine("mark buy milk as done", ROWS))
    assert (t["op"], t["match"]) == ("complete", 4)
    q = one(engine("what do i have tomorrow"))
    assert (q["op"], q["date"]) == ("query", "2026-10-03")
    assert one(engine("when is my next appointment with Dr. Smith?"))["op"] == "query"


@pytest.mark.parametrize("said, title", [
    ("Buy milk. Execute.", "Buy milk"),                 # Apple's recogniser writes it like this
    ("buy milk execute", "buy milk"),
    ("buy milk, done, execute", "buy milk"),            # every trailing one, not just the last
    ("dentist tomorrow at 3 submit", "dentist"),
])
def test_the_word_that_ended_the_recording_is_not_read(engine, said, title):
    """Gil, 2026-10-12: on the phone, "execute" was not cut off the way the Mac
    cuts it — the phone's reader took it as part of the command."""
    assert one(engine(said))["title"] == title


def test_done_that_is_the_command_stays(engine):
    a = one(engine("mark pay rent as done"))
    assert a["op"] == "complete"


@pytest.mark.parametrize("said, list_name", [
    ("put Dune on my reading list", "reading_list"),
    ("add milk to the grocery list", "groceries"),
    ("add try pottery to my ideas list", "ideas"),
    ("add a kite to my holiday list", None),       # nobody has that list: not a list (the Mac's rule)
])
def test_a_list_named_offline_is_the_stored_list(engine, said, list_name):
    """DEVQA Q101 offline (2026-12-20): the phone sent the words it heard
    ("reading") as the list, which no list is called; it now matches them to
    the stored names it knows, singular or plural, as the Mac does."""
    a = one(engine(said, lists=["today", "general", "ideas", "reading_list", "groceries"]))
    assert a["kind"] == "todo"
    assert a.get("list_name") == list_name

