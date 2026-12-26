"""A follow-up says "it": the last thing touched (`ingest/follow_up`)."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.engine.ingest.follow_up import _reworded, name_it


@pytest.mark.parametrize("said, read", [
    ("make it 5", "move eye test to 5"),                                  # a to-do called "make it 5"
    ("no, make it 6:30pm", "move eye test to 6:30pm"),
    ("that's wrong, make that 4", "move eye test to 4"),
    ("sorry I meant 4", "move eye test to 4"),
    ("not tuesday, wednesday", "move eye test to wednesday"),
    ("make it an hour and a half", "make eye test an hour and a half"),
    ("move it to the week after", "postpone eye test by a week"),
    ("rename it to eye exam", "rename eye test to eye exam"),
    ("it's at the clinic", "set the location of eye test to the clinic"),
    ("it's at 6", "move eye test to 6"),
    ("delete the last thing I added", "delete eye test"),
    ("cancel that", "delete eye test"),
    ("reschedule that appointment to friday at 5 pm", "reschedule eye test to friday at 5 pm"),
    ("no, 5", "move eye test to 5"),
    ("when is it?", "when is eye test"),
    ("how long is it", "how long is eye test"),
    ("call it eye exam", "rename eye test to eye exam"),
    ("delete this", None),                                                # it may be the one on the screen
    ("delete that, the one from today", None),
    ("move that standup to 5", None),                                     # it has its own name
    ("make it to the gym by 7", None),
    ("make it blue", None), ("make it weekly", None),
    ("move it to 5 and make it an hour", None),
    ("it's due tuesday", None)])
def test_an_event_is_put_in_for_it(said, read):
    assert _reworded(said, "event", "eye test") == read


@pytest.mark.parametrize("said, read", [
    ("make it urgent", "make buy milk high priority"),                    # a to-do called "it urgent"
    ("make it high priority", "make buy milk high priority"),
    ("it's due sunday", "make buy milk due sunday"),
    ("I meant sunday", "make buy milk due sunday"),
    ("mark it as done", "mark buy milk as done"),
    ("tick it off", "mark buy milk as done"),
    ("make it 3", None)])                                                 # how many, not when
def test_a_to_do_is_put_in_for_it(said, read):
    assert _reworded(said, "todo", "buy milk") == read


@pytest.fixture
def last(monkeypatch):
    from assistant.intent.context import context_memory
    context_memory.reset()
    yield context_memory
    context_memory.reset()


def test_only_a_plain_name_said_lately(last, monkeypatch):
    assert name_it("make it 5") == "make it 5" and last.meant == ()       # nothing before it
    last.update_event(7, "eye test", "2026-12-29")
    assert name_it("make it 5") == "move eye test to 5" and last.meant == (("event", 7),)
    assert name_it("lunch at 5") == "lunch at 5" and last.meant == ()     # the next command means nobody
    last.update_event(8, "lunch and coffee", "2026-12-29")
    assert name_it("make it 5") == "make it 5"
    last.update_event(9, "eye test", "2026-12-29")
    import time
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 601)
    assert name_it("delete it") == "delete it"


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions, monkeypatch, last):
    from assistant import clock
    from assistant.api.server import create_app
    from assistant.engine import llm
    now = dt.datetime(2026, 12, 25, 19, 0)
    monkeypatch.setattr(clock, "now", lambda: now)
    monkeypatch.setattr(clock, "today", lambda: now.date())
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


def _at(db, title):
    return sorted((e["date"], e["start_time"]) for e in db.search_events(title))


def test_the_one_just_added_and_not_its_namesake(say, fresh_calendar):
    say("add eye test on sunday at 9")
    say("add eye test on tuesday at 3")
    assert "there is another" not in say("make it 5")
    assert _at(fresh_calendar, "eye test") == [("2026-12-27", "09:00"), ("2026-12-29", "17:00")]
    say("delete it")
    assert _at(fresh_calendar, "eye test") == [("2026-12-27", "09:00")]


def test_what_cannot_be_done_adds_nothing(say, fresh_calendar):
    say("add eye test on tuesday at 3")
    assert "a note by voice" in say("add a note to it bring the scans")
    assert "what to change" in say("make it blue")
    assert not fresh_calendar.get_todos()


def test_a_to_do_is_changed_and_done(say, fresh_calendar):
    say("add buy batteries to my list")
    say("make it urgent")
    say("mark it as done")
    (todo,) = fresh_calendar.get_todos(include_completed=True)
    assert todo["priority"] == "high" and todo["completed"]


def test_another_day_moves_it_and_makes_no_second_one(say, fresh_calendar):
    say("add haircut on wednesday at 5")
    for said, now in (("actually make it tuesday", ("2026-12-29", "17:00")), ("make it thursday at 3", ("2026-12-31", "15:00")), ("no, make it 6", ("2026-12-31", "18:00"))):
        say(said)
        assert _at(fresh_calendar, "haircut") == [now]


def test_the_same_again_and_one_more(say, fresh_calendar):
    say("add yoga on sunday at 9")
    say("and on tuesday")                                                 # did nothing
    say("same time on thursday")                                          # an event called "same time"
    say("do the same next week")
    assert _at(fresh_calendar, "yoga") == [("2026-12-27", "09:00"), ("2026-12-29", "09:00"), ("2026-12-31", "09:00"), ("2027-01-07", "09:00")]
    say("add milk to my list")
    say("and bread")
    say("also eggs")
    say("mark it as done")
    assert {t["title"]: t["completed"] for t in fresh_calendar.get_todos(include_completed=True)} == {"milk": 0, "bread": 0, "eggs": 1}


def test_a_question_goes_on_to_the_next_day(say, fresh_calendar):
    say("add yoga on tuesday at 9")
    say("what do I have on monday")
    assert "yoga" in say("and tuesday?")
    assert _at(fresh_calendar, "yoga") == [("2026-12-29", "09:00")]
    assert say("and bread") == ""                                         # no list was being added to


def test_both_of_them(say, fresh_calendar):
    say("add milk and eggs to my list")
    say("mark them as done")
    assert all(t["completed"] for t in fresh_calendar.get_todos(include_completed=True))
    say("delete both")
    assert not fresh_calendar.get_todos(include_completed=True)


def test_two_names_are_two_things(say, fresh_calendar):
    """The second was left where it was, and nobody said so."""
    for said in ("add eye test on sunday at 3", "add yoga on monday at 6"):
        say(said)
    say("move eye test and yoga to wednesday")
    assert _at(fresh_calendar, "eye test") + _at(fresh_calendar, "yoga") == [("2026-12-30", "15:00"), ("2026-12-30", "18:00")]
    say("delete eye test and yoga")
    assert not fresh_calendar.search_events("eye test") and not fresh_calendar.search_events("yoga")
    say("add milk and cookies party on sunday at 4")
    before = len(fresh_calendar.search_events("cookies"))
    say("add milk to my list")
    assert name_it("delete milk and cookies party") == "delete milk and cookies party" and before


def test_all_the_names_with_one_day_are_taken(say, fresh_calendar):
    """"Cancel A, B and C on Monday" took off A and said nothing of the others (2026-12-26)."""
    for said in ("add eye test on monday at 3", "add yoga on monday at 6", "add physio on monday at 11"):
        say(said)
    assert name_it("cancel eye test, physio, and yoga on monday") == "cancel the eye test on monday and cancel the physio on monday and cancel the yoga on monday"
    say("cancel eye test and yoga on monday")
    assert not fresh_calendar.search_events("eye test") and not fresh_calendar.search_events("yoga") and fresh_calendar.search_events("physio")


@pytest.mark.parametrize("said", ["add Dan to the yoga", "add Priya and Dan to yoga", "add a note to yoga: bring the mat", "set a reminder for the yoga 3 hours before"])
def test_what_cannot_be_added_to_an_event_makes_nothing(say, fresh_calendar, said):
    """Each was booked: "Dan to the kickoff", at 9 the next day (2026-12-26)."""
    say("add yoga on monday at 6")
    say(said)
    assert not fresh_calendar.search_events("dan") and len(fresh_calendar.search_events("yoga")) == 1 and not fresh_calendar.get_todos()


@pytest.mark.parametrize("said, want", [
    ("lunch with Noa at 1 and dinner with Dan at 8 on sunday", "lunch with Noa at 1 on sunday and dinner with Dan at 8 on sunday"),
    ("add gym at 7am and yoga at 6:30 pm tomorrow", "add gym at 7am tomorrow and yoga at 6:30 pm tomorrow"),
    ("move yoga to 5 and piano at 6 on monday", None), ("am I free at 3 and at 5 tomorrow", None), ("lunch at 1 today and gym at 5 on monday", None),
    ("put 30 minutes of reading on my calendar tomorrow at 9pm", "add reading for 30 minutes tomorrow at 9pm"),
    ("change physio's location to Main Street", "change the location of physio to Main Street"),
    ("add an event called team sync on monday at 4", "add team sync on monday at 4"), ("set a meeting for 9 tomorrow morning called sprint review", "add sprint review at 9 tomorrow morning"),
    ("create an event on monday at 4 called team sync", "add team sync on monday at 4"), ("book a meeting with a guy called Dan", None),
    ("add an urgent task to call the bank", "add a task to call the bank with high priority"), ("add a task called fix the sink", "add a task to fix the sink"),
    ("add call the dentist to today's list", "add call the dentist to my list for today"), ("how many tasks do I have", "show me all my tasks"),
    ("buy two loaves of bread and a dozen eggs", "buy two loaves of bread and buy a dozen eggs"), ("buy a box of mac and cheese", None), ("buy a bottle of wine and go home", None),
    ("physio is at 4 now", "move physio to 4"), ("start physio at 3:30 instead", "move physio to 3:30"), ("the store is at 4 king street", None),
    ("yoga will be an hour and a half on tuesday", "make yoga on tuesday an hour and a half long"), ("change yoga to 7pm every week", "move every yoga to 7pm"),
    ("am I seeing Maya this week", "do I have a meeting with Maya this week"), ("am I seeing anyone this week", None), ("when do I land in Lisbon", "when does my flight to Lisbon end"),
    ("change the location to Main Street", None), ("what's left to do today", "what do I have to do today")])
def test_said_the_way_it_is_read(said, want):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == (want or said)


def test_a_series_begins_at_an_hour_still_to_come(monkeypatch):
    """Said on a Friday at 19:00, "pills at 8 every morning" began that morning; not on the Shabbat after either."""
    import datetime as dt
    from types import SimpleNamespace

    from assistant import observance
    from assistant.engine.decompose_validate.object_rules import _series_from_the_next_one
    monkeypatch.setattr(observance, "is_enabled", lambda: True)
    monkeypatch.setattr(observance, "kept_off", lambda d, *_a: d.weekday() == 5)

    def first(said, cadence, start, days=()):
        one = SimpleNamespace(date="2026-12-25", start_time=start, recurrence=cadence, recur_days=list(days))
        _series_from_the_next_one(SimpleNamespace(add_fix=lambda *a, **k: None), SimpleNamespace(source=said, time="", text=""), one, dt.datetime(2026, 12, 25, 19))
        return one.date
    assert first("pills at 8 every morning", "daily", "08:00") == "2026-12-27"
    assert first("gym every friday at 5pm", "weekly", "17:00") == "2027-01-01"
    assert first("yoga every tuesday and friday at 7am", "weekly", "07:00", ["tuesday", "friday"]) == "2026-12-29"
    assert first("gym every friday at 9pm", "weekly", "21:00") == first("water the plants every friday", "weekly", "09:00") == "2026-12-25"
    assert first("budget review every week at 9:15", "weekly", "09:15") == first("moving day every friday until the 21st", "weekly", "09:00") == "2026-12-25"
    assert first("gym every friday at 5pm starting today", "weekly", "17:00") == "2026-12-25"


def test_said_to_be_off_it_is_cancelled(say, fresh_calendar):
    for one in ("add dinner with Tomas on monday at 8", "add yoga on monday at 6"):
        say(one)
    assert name_it("yoga's off on monday") == "cancel yoga on monday" and name_it("the light is off") == "the light is off"
    say("dinner with Tomas is off")
    assert not fresh_calendar.search_events("dinner") and fresh_calendar.search_events("yoga")


def test_names_keep_the_capitals_they_were_said_with(say, fresh_calendar):
    say("Book dinner with Ada tomorrow at 8pm")
    assert [e["title"] for e in fresh_calendar.search_events("dinner")] == ["dinner with Ada"]
    say("Rename dinner with Ada to Supper with Ada")
    assert [e["title"] for e in fresh_calendar.search_events("supper")] == ["Supper with Ada"]
    say("Change the supper place to Cafe Birch")
    assert fresh_calendar.search_events("supper")[0]["location"] == "Cafe Birch"


@pytest.mark.parametrize("value, said, want", [
    ("dinner with ada", "Dinner with Ada tomorrow", "dinner with Ada"), ("call noga", "Ok. Call Noga at 5", "call Noga"),
    ("Dinner With Ada", "dinner with ada", "Dinner With Ada"), ("physio", "PHYSIO", "physio"), ("gym", "Gym at 5", "gym")])
def test_a_first_word_is_no_name(value, said, want):
    from types import SimpleNamespace

    from assistant.common.naming import keep_capitals
    keep_capitals(one := SimpleNamespace(title=value, attendees=[]), said)
    assert one.title == want


@pytest.mark.parametrize("said, eye, yoga", [
    ("move eye test to 5 and move yoga to 8", ("2026-12-27", "17:00"), ("2026-12-28", "20:00")),          # both at 5
    ("move eye test to 5 and move yoga to wednesday", ("2026-12-27", "17:00"), ("2026-12-30", "18:00")),  # an event called "wednesday"
    ("push eye test back an hour and move yoga to 8", ("2026-12-27", "16:00"), ("2026-12-28", "20:00"))])
def test_each_change_has_its_own_words(say, fresh_calendar, said, eye, yoga):
    say("add eye test on sunday at 3")
    say("add yoga on monday at 6pm")
    say(said)
    assert (_at(fresh_calendar, "eye test"), _at(fresh_calendar, "yoga")) == ([eye], [yoga])


def test_two_new_names(say, fresh_calendar):
    say("add eye test on sunday at 3")
    say("add yoga on monday at 6pm")
    say("rename eye test to eye exam and rename yoga to pilates")
    assert {e["title"] for e in fresh_calendar.search_events("e")} >= {"eye exam"} and fresh_calendar.search_events("pilates")


def test_the_one_on_that_day_and_not_the_last_touched(say, fresh_calendar):
    say("add gym on monday at 7am")
    say("add gym on wednesday at 7am")
    say("cancel the monday one")
    assert [e["date"] for e in fresh_calendar.search_events("gym")] == ["2026-12-30"]


def test_a_day_an_hour_and_a_place_after_a_booking(say, fresh_calendar):
    say("add lunch on monday at 1pm")
    say("actually tuesday")
    say("at 2")
    say("at Cafe Birch")
    lunch, = fresh_calendar.search_events("lunch")
    assert (lunch["date"], lunch["start_time"], lunch["location"]) == ("2026-12-29", "14:00", "Cafe Birch")


def test_a_name_that_is_not_there_is_said(say, fresh_calendar):
    say("add yoga on monday at 6pm")
    assert "gym" in say("cancel yoga and gym")


def test_a_can_with_more_after_it_stays():
    from assistant.engine.ingest.repair import repair_command_frames
    said = "buy a can of paint and return the ladder"
    assert repair_command_frames(said) == said


@pytest.mark.parametrize("said", ["reply to noa by sunday", "hand in the essay by monday", "register for the course by sunday", "ask tal about the keys",
                                  "replace the light bulb on sunday", "organize the closet on sunday"])
def test_a_chore_is_a_to_do_under_its_own_words(say, fresh_calendar, said):
    say(said)
    todo, = fresh_calendar.get_todos()
    assert said.startswith(todo["title"]) and len(todo["title"].split()) >= 3 and not fresh_calendar.search_events(todo["title"])


@pytest.mark.parametrize("said, read", [
    ("move the dentist to 5 and tell noa to bring a cake", "move the dentist to 5 and tell noa to bring a cake"),      # "and move tell noa"
    ("move physio to wednesday and yoga to thursday", "move physio to wednesday and move yoga to thursday"),
    ("can you tell me when piano is", "when is piano"), ("do you know what time physio starts?", "what time does physio start"),
    ("tell me when I am free", "tell me when I am free")])
def test_the_second_verb_and_the_question(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said", ["buy milk and add gym on tuesday at 7am", "delete piano and add gym on tuesday at 7am"])
def test_the_morning_said_last_is_kept(say, fresh_calendar, said):
    say("add piano on sunday at 4")
    say(said)
    assert _at(fresh_calendar, "gym") == [("2026-12-29", "07:00")]
    assert bool(_at(fresh_calendar, "piano")) == said.startswith("buy")


@pytest.mark.parametrize("said", ["if it rains cancel piano", "cancel piano if it rains", "if noa comes add dinner on sunday at 7"])
def test_nothing_waits_for_an_if(say, fresh_calendar, said):
    say("add piano on sunday at 4")
    assert "if" in say(said)
    assert _at(fresh_calendar, "piano") == [("2026-12-27", "16:00")] and not fresh_calendar.search_events("dinner")


@pytest.mark.parametrize("said, read", [
    ("is physio on monday", "when is physio"), ("is anything on monday", "is anything on monday"), ("is noa coming on sunday", "is noa coming on sunday"),
    ("what do I have on sunday and is monday free", "what do I have on sunday and am I free on monday"),
    ("add dinner on sunday at 7 and invite noa", "add dinner on sunday at 7 with noa"),
    ("add dinner on sunday at 7 and invite noa to lunch", "add dinner on sunday at 7 and invite noa to lunch")])
def test_asked_and_invited(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


def test_two_questions_are_two(say):
    from assistant.engine.fastrule.build import build
    from assistant.engine.ingest.repair import repair_command_frames
    from assistant.engine.state import Item
    assert repair_command_frames("when is physio and when is piano") == '("when is physio")and("when is piano")'
    assert repair_command_frames("when and where is piano") == "when and where is piano"
    one = build(Item(id="item_2", kind="review", text="when is piano", source="when is piano")).intent
    assert (one.about, one.title, one.date) == ("when", "piano", None)          # it was today's events


def test_the_clock_is_not_the_last_event(say):
    say("add piano on sunday at 4")
    assert "piano" in say("what time does it end") and "piano" not in say("what time is it")


def test_what_waits_for_the_model_is_not_dropped_by_a_question(say, fresh_calendar):
    say("add piano on sunday at 4")
    assert "Want me to" not in say("delete piano and add gym on monday at 7") and not _at(fresh_calendar, "piano")


@pytest.mark.parametrize("said, titles, due", [
    ("pay the electricity bill before the 5th", ["pay the electricity bill"], "2027-01-05"),
    ("add 3 eggs and 2 loaves of bread", ["2 loaves of bread", "3 eggs"], ""),
    ("add milk and a loaf of bread to my list", ["a loaf of bread", "milk"], "")])
def test_all_of_what_was_said_is_on_the_list(say, fresh_calendar, said, titles, due):
    say(said)
    todos = fresh_calendar.get_todos()
    assert sorted(t["title"] for t in todos) == titles and {t["due_date"] for t in todos} == {due}


def test_by_noon_keeps_its_day(say, fresh_calendar):
    say("return the books by noon on monday")
    assert _at(fresh_calendar, "books") == [("2026-12-28", "12:00")]
    assert "books" in say("what do I have after 11am on monday") and "Monday" in say("what do I have on monday after 5pm")


@pytest.mark.parametrize("said, hours", [
    ("make the kickoff from 4 to 6", ("16:00", "18:00")), ("make the kickoff start at 4 and end at 6", ("16:00", "18:00")), ("move the kickoff to 9 to 11", ("09:00", "11:00")),
    ("move the kickoff to 9am until 10am", ("09:00", "10:00")), ("change kickoff to monday 2026-12-28 at 4 and end at 6", ("16:00", "18:00")), ("the kickoff should last two hours", ("15:00", "17:00"))])
def test_both_ends_of_a_change(say, fresh_calendar, said, hours):
    say("add kickoff on monday at 3")
    say(said)
    one, = fresh_calendar.search_events("kickoff")
    assert (one["date"], one["start_time"], one["end_time"]) == ("2026-12-28", *hours)


def test_tomorrow_and_the_day_after(say, fresh_calendar):
    say("add gym tomorrow and the day after at 7pm")
    assert _at(fresh_calendar, "gym") == [("2026-12-26", "19:00"), ("2026-12-27", "19:00")]


@pytest.mark.parametrize("said, read", [
    ("change yoga to wednesdays", "move every yoga to wednesday"), ("yoga is every tuesday at 7 from now on", "move every yoga to tuesday at 7"),
    ("stop the yoga series", "delete the yoga series"), ("rent is due on the 1st of every month", "add a task rent on the 1st of every month"),
    ("change yoga to wednesday", "change yoga to wednesday"), ("the report is due on monday", "add the report to my to-do list due on monday")])
def test_a_series_said_as_one(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


def test_short_words_after_a_booking(say, fresh_calendar):
    say("call dana tomorrow at 3")
    assert name_it("with ruth too") == "add ruth to call dana"          # refused by name, with how to do it
    say("at her office")
    say("for two hours")
    one, = fresh_calendar.search_events("dana")
    assert (one["location"], one["start_time"], one["end_time"]) == ("her office", "15:00", "17:00")
    say("same on tuesday")
    assert ("2026-12-29", "15:00") in _at(fresh_calendar, "dana")
    from assistant.engine.ingest.repair import is_ignorable, repair_command_frames
    assert not is_ignorable("undo") and repair_command_frames("undo") == "undo that"
    assert not fresh_calendar.get_todos()


def test_a_deleted_event_already_over_is_dated(say, fresh_calendar):
    fresh_calendar.create_event_from_dict({"title": "Coffee", "date": "2026-12-22", "start_time": "10:00", "end_time": "11:00"})
    assert "already over" in say("cancel the coffee")
    assert not fresh_calendar.search_events("coffee")


def test_whatever_is_at_an_hour(say, fresh_calendar):
    say("add eye test on tuesday at 2pm")
    say("cancel whatever I have on tuesday")                              # no hour: nothing is guessed
    assert _at(fresh_calendar, "eye test")
    say("cancel whatever I have on tuesday at 2")
    assert not _at(fresh_calendar, "eye test")
