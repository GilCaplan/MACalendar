"""Moving, removing and asking about what is already booked, as people say it
(the 2026-12-25 device test: each of these did something else)."""
from __future__ import annotations

import datetime as dt
import types

import pytest

NOW = dt.datetime(2026, 12, 25, 19, 0)              # a friday evening


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions, monkeypatch):
    from assistant import clock
    from assistant.api.server import create_app
    from assistant.engine import llm
    monkeypatch.setattr(clock, "now", lambda: NOW)
    monkeypatch.setattr(clock, "today", lambda: NOW.date())
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    client = create_app().test_client()

    def one(text):
        return client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]
    one("add eye test on january 11 at 10am")
    one("add piano on december 29 at 6pm")
    return one


def _at(db, title):
    return [(e["date"], e["start_time"], e["end_time"]) for e in sorted(db.search_events(title), key=lambda e: e["date"])]


@pytest.mark.parametrize("said, title, now", [
    ("move the eye test to sunday", "eye test", ("2026-12-27", "10:00", "11:00")),          # looked for on the sunday
    ("move the eye test to sunday at 2pm", "eye test", ("2026-12-27", "14:00", "15:00")),
    ("move tuesday's piano to thursday", "piano", ("2026-12-31", "18:00", "19:00")),        # moved to the tuesday it is on
    ("move piano on tuesday to 7pm", "piano", ("2026-12-29", "19:00", "20:00")),
    ("postpone the eye test by a week", "eye test", ("2027-01-18", "10:00", "11:00")),
    ("push piano back two days", "piano", ("2026-12-31", "18:00", "19:00")),
    ("move the eye test a day earlier", "eye test", ("2027-01-10", "10:00", "11:00")),
    ("change the eye test to 90 minutes", "eye test", ("2027-01-11", "10:00", "11:30")),
    ("change the eye test to 9", "eye test", ("2027-01-11", "09:00", "10:00")),
    ("move the eye test to 3 on sunday", "eye test", ("2026-12-27", "15:00", "16:00")),
    ("make the eye test end at 1pm", "eye test", ("2027-01-11", "10:00", "13:00"))])
def test_a_change_lands_where_it_was_said(say, fresh_calendar, said, title, now):
    say(said)
    assert _at(fresh_calendar, title) == [now]


def test_the_place_of_an_event_is_set(say, fresh_calendar):
    say("set the location of the eye test to the clinic on main street")
    assert fresh_calendar.search_events("eye test")[0]["location"].lower() == "the clinic on main street"


def test_two_things_named_in_one_delete_both_go(say, fresh_calendar):
    say("delete the eye test and the piano")
    assert not fresh_calendar.search_events("eye test") and not fresh_calendar.search_events("piano")


def test_one_thing_with_an_and_in_it_is_one_delete(say, fresh_calendar):
    say("add dinner with sam on december 28 at 7pm")
    from assistant.actions.calendar.intent import CalendarIntent
    fresh_calendar.create_event(CalendarIntent(title="dinner with sam and dana", date="2026-12-30", start_time="19:00", end_time="20:00"))
    say("cancel the dinner with sam and dana")
    assert _at(fresh_calendar, "dinner") == [("2026-12-28", "19:00", "20:00")] and fresh_calendar.search_events("piano")
    say("cancel the dinner with sam and the piano")                       # both are there by name
    assert not fresh_calendar.search_events("dinner") and not fresh_calendar.search_events("piano")


def test_skipping_one_of_them_takes_it_out(say, fresh_calendar):
    say("skip piano on tuesday")
    assert not fresh_calendar.search_events("piano")


@pytest.mark.parametrize("said", ["delete the parnt evening on sunday at 5pm", "move the parnt evening to sunday at 5pm"])
def test_a_missing_one_is_said_to_be_missing_never_booked(say, fresh_calendar, monkeypatch, said):
    """The model's second opinion read "delete the parnt evening" as a new event."""
    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.actions.todo.intent import CreateTodoIntent
    from assistant.engine import llm
    event = ("create_event", CalendarIntent(title="Parnt evening", date="2026-12-27", start_time="17:00", end_time="18:00"))
    for new in (event, ("create_todo", CreateTodoIntent(titles=["delete parent evening"])))[:2 if said[0] == "d" else 1]:
        monkeypatch.setattr(llm, "get_parser", lambda cfg, new=new: types.SimpleNamespace(parse=lambda *_a, **_k: [new], last_llm_ms=1))
        assert "couldn't find" in say(said)
    assert not fresh_calendar.search_events("evening") and not fresh_calendar.search_todos("evening")


def test_an_end_the_model_made_up_is_not_the_end_of_a_series():
    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.engine.decompose_validate.object_rules import _rule_series_default_end
    state = types.SimpleNamespace(add_fix=lambda *a, **k: None)
    for said, kept in (("gym every other tuesday at 6pm", False), ("gym every tuesday until my trip", True)):
        intent = CalendarIntent(title="gym", date="2026-12-29", start_time="18:00", recurrence="weekly", recur_until="2027-01-03")
        _rule_series_default_end(state, intent, types.SimpleNamespace(slots={"built_by": "model"}, spoken=lambda s=said: s))
        assert (intent.recur_until == "2027-01-03") is kept


@pytest.mark.parametrize("said, reply", [
    ("when is my eye test", "eye test is on Monday, Jan 11, 2027, at 10 AM."),               # it read out today
    ("what time is piano", "piano is on Tuesday, Dec 29, 2026, at 6 PM."),
    ("when is the wombat party", "I couldn't find an event called 'wombat party'."),
    ("when is my next meeting", "Your next event is piano on Tuesday, 29 December at 6 PM."),
    ("do I have anything next weekend", "Your schedule is clear from Friday, 1 January to Saturday, 2 January. Nothing planned.")])
def test_asking_when_something_is(say, said, reply):
    assert say(said) == reply


@pytest.mark.parametrize("said, title, start, end", [
    ("block two hours for writing on sunday morning", "writing", "09:00", "11:00"),
    ("deep work on monday from 9 for three hours", "deep work", "09:00", "12:00"),
    ("book fair on sunday at 11am", "book fair", "11:00", "12:00"),
    ("can you schedule a trip to eilat on sunday at 11am", "trip to eilat", "11:00", "12:00")])
def test_how_long_and_what_it_is_called(say, fresh_calendar, said, title, start, end):
    say(said)
    (e,) = fresh_calendar.search_events(title)
    assert (e["title"].lower(), e["start_time"], e["end_time"]) == (title, start, end)


@pytest.mark.parametrize("said, words, dates", [
    ("therapy every second tuesday at 5pm", "every 2 weeks", ["2026-12-29", "2027-01-12", "2027-01-26"]),
    ("water the plants every three days", "every 3 days", ["2026-12-25", "2026-12-28", "2026-12-31"]),
    ("swim every two weeks on monday at 5pm", "every 2 weeks", ["2026-12-28", "2027-01-11", "2027-01-25"]),
    ("yoga every other monday and wednesday at 6pm", "every 2 weeks on Monday and Wednesday", ["2026-12-28", "2026-12-30", "2027-01-11"]),
    ("rent every other month on the 1st", "every 2 months", ["2027-01-01", "2027-03-01", "2027-07-01"]),       # 1 may is Shabbat
    ("standup every weekday at 9am", "every weekday, Sunday to Thursday", ["2026-12-27", "2026-12-28", "2026-12-29"])])
def test_a_repeat_comes_as_far_apart_as_said(say, fresh_calendar, said, words, dates):
    """All of these were rounded, to every day or every week (Gil, 2026-12-26)."""
    reply = say(said)
    assert words in reply and "I can only repeat" not in reply
    assert [e["date"] for e in fresh_calendar.search_events(said.split(" every")[0])][:3] == dates


def test_a_repeat_keeps_its_distance_when_changed(fresh_calendar):
    db = fresh_calendar
    first = db.create_event_from_dict({"title": "swim", "date": "2027-01-04", "start_time": "17:00", "end_time": "18:00",
                                       "recurrence": "weekly", "recur_every": 2, "recurrence_end": "2027-02-28"})
    dates = lambda: [e["date"] for e in db.get_series_events(first)]                                            # noqa: E731
    assert dates() == ["2027-01-04", "2027-01-18", "2027-02-01", "2027-02-15"]
    db.update_series(first, first, recurrence_end="2027-02-14")
    assert dates() == ["2027-01-04", "2027-01-18", "2027-02-01"]
    db.move_series_start(first, "2026-12-15")
    assert dates()[:2] == ["2026-12-21", "2027-01-04"]
    db.update_series(first, first, recurrence="daily", recurrence_end="2027-01-07")
    assert dates()[-3:] == ["2027-01-05", "2027-01-06", "2027-01-07"]


def test_the_second_tuesday_of_a_month_is_one_day(say, fresh_calendar):
    say("gym on the second tuesday of january at 5pm")
    assert _at(fresh_calendar, "gym") == [("2027-01-12", "17:00", "18:00")]


@pytest.mark.parametrize("words, day", [
    ("first monday of the month", "2027-01-04"),              # december's is past: it went a year on
    ("the last thursday of the month", "2026-12-31"),
    ("the third sunday of next month", "2027-01-17"),
    ("the first monday of every month", "2027-01-04"),
    ("the 2nd tuesday of march", "2027-03-09"),
    ("the first monday of the project", None),
])
def test_a_weekday_counted_in_its_month(words, day):
    from assistant.engine.decompose_validate.resolve import nth_weekday
    got = nth_weekday(words, NOW.date())
    assert (got and got[0].isoformat()) == day


def test_a_part_of_the_day_that_opens_a_name_stays_in_it(say, fresh_calendar):
    say("afternoon tea on monday")                            # booked as "tea"
    assert [e["title"] for e in fresh_calendar.search_events("tea")] == ["afternoon tea"]


@pytest.mark.parametrize("words, clock, window", [
    ("6 in the evening", "18:00", None),                     # it was the evening's hours, 19:00 to 22:00
    ("6:30 in the evening", "18:30", None),
    ("january 6 in the evening", "19:00", ("19:00", "22:00")),
    ("first thing in the morning", "08:00", ("08:00", "09:00")),
])
def test_an_hour_beside_a_part_of_the_day(words, clock, window):
    from assistant.engine.decompose_validate import resolve
    assert (resolve.resolve_clock(words), resolve.window_for(words)) == (clock, window)


def test_every_morning_keeps_its_hour(say, fresh_calendar):
    say("run every morning at 6")
    assert {x[1] for x in _at(fresh_calendar, "run")} == {"06:00"}


@pytest.mark.parametrize("words, title, start, end", [
    # the title's part of the day replaced the hour that was said
    ("morning run tomorrow at 10", "run", "10:00", "11:00"),
    ("night class on tuesday at 7pm", "class", "19:00", "20:00"),
    # a noun that is also a command verb was no name, so nothing was booked
    ("night shift tomorrow 8pm to 6am", "shift", "20:00", "06:00"),
    ("day shift on monday from 8 to 4", "shift", "08:00", "16:00"),
    ("night shift on monday from 8 to 4", "shift", "20:00", "04:00"),
    ("add work monday 8-4", "work", "08:00", "16:00"),
    ("school on monday from 8 to 3", "school", "08:00", "15:00"),
    # no hour, but a part of the day: it was 9 in the morning
    ("call mom tomorrow evening", "mom", "19:00", "22:00"),
    ("remind me to call mom tonight", "mom", "19:00", "22:00"),
    ("swim on monday at 6 in the morning", "swim", "06:00", "07:00"),
    # the night is the name's, not the time
    ("game night on monday at 8pm", "game night", "20:00", "21:00"),
])
def test_the_hours_said_are_the_hours_booked(say, fresh_calendar, words, title, start, end):
    say(words)
    assert [x[1:] for x in _at(fresh_calendar, title)] == [(start, end)]


@pytest.mark.parametrize("words, start, end", [
    ("move the dentist to 4", "16:00", "16:45"),                 # it went to 04:00
    ("move the dentist from 2 to 4", "16:00", "16:45"),
    ("move the dentist to 10", "10:00", "10:45"),
    ("move the dentist to monday from 3 to 5", "15:00", "17:00"),
])
def test_a_bare_hour_in_a_move_is_read_like_any_other(say, fresh_calendar, words, start, end):
    say("dentist tomorrow from 2pm to 2:45pm")
    say(words)
    assert [x[1:] for x in _at(fresh_calendar, "dentist")] == [(start, end)]


def test_a_name_that_opens_with_a_part_of_the_day_is_kept_whole():
    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.engine.llmjudge.llm_fallback import _guard_inventions
    from assistant.engine.state import EngineState, Item
    made = CalendarIntent(title="Tea Afternoon", date="2027-01-01", start_time="15:00", end_time="16:00")
    state = EngineState(raw_text="afternoon tea friday at 3pm", text="afternoon tea friday at 3pm")
    item = Item(id="1", text="tea", time="afternoon friday at 3pm", kind="event")
    assert _guard_inventions([("create_event", made)], item, state)[0][1].title == "afternoon tea"
    made = CalendarIntent(title="New Event", date="2027-01-01", start_time="15:00", end_time="16:00")
    assert _guard_inventions([("create_event", made)], item, state) == []


@pytest.mark.parametrize("words", [
    "don't cancel piano", "do not delete the piano", "i don't want to cancel piano", "did i cancel piano", "is piano cancelled",
    "should i cancel piano", "i might cancel piano", "who cancelled piano", "why was piano deleted", "remind me to cancel piano",
    "is piano moved to 4"])
def test_nothing_goes_unless_told(say, fresh_calendar, words):
    before = _at(fresh_calendar, "piano")                       # each of these deleted it
    say(words)
    assert _at(fresh_calendar, "piano") == before


@pytest.mark.parametrize("words", [
    "cancel piano", "can you cancel piano", "why don't you cancel piano", "piano is cancelled"])
def test_a_told_delete_is_still_done(say, fresh_calendar, words):
    say(words)
    assert _at(fresh_calendar, "piano") == []


@pytest.mark.parametrize("words", [
    "swap piano and the eye test", "undo that", "delete everything on tuesday", "cancel all my meetings on tuesday",
    "clear my schedule for tuesday"])
def test_what_one_change_cannot_do_is_said(words, monkeypatch):
    """"swap piano and yoga" renamed the piano lesson."""
    from assistant.actions.calendar.intent import UpdateEventIntent
    from assistant.engine.decompose_validate import object_rules as O
    from assistant.engine.state import EngineState, Item
    item = Item(text=words, id="1", kind="event", action="update_event", intent=UpdateEventIntent(match_title="piano"))
    state = EngineState(raw_text=words)
    state.text, state.items = words, [item]
    O._rule_question_mutates_nothing(state, None, [(item, item.action, item.intent)])
    assert item.intent is None and item.blocked


def test_a_series_is_still_deleted_by_name():
    from assistant.engine.decompose_validate.object_rules import _CANNOT
    for words in ("cancel all my gym classes", "delete all meetings with sam", "switch piano to 5pm", "clear my to-do list",
                  "take the bins out", "remove my calendar event at 1pm", "delete all my done tasks"):
        assert not any(p.search(words) for p, _ in _CANNOT), words


@pytest.mark.parametrize("words, start, end", [
    ("start piano half an hour earlier", "17:30", "18:30"), ("start piano an hour later", "19:00", "20:00"),
    ("finish piano 15 minutes early", "18:00", "18:45")])
def test_one_edge_moves_by_an_amount(say, fresh_calendar, words, start, end):
    say(words)
    assert _at(fresh_calendar, "piano") == [("2026-12-29", start, end)]


def test_finish_by_a_day_is_work_to_do(say, fresh_calendar):
    say("add a task email dana the slides")
    say("finish the slides before monday")                      # it ticked off the one above
    assert {t["title"]: t["completed"] for t in fresh_calendar.search_todos("slides")} == {"email dana the slides": 0, "finish the slides": 0}


@pytest.mark.parametrize("words, start, day", [
    ("piano moved to 7", "19:00", "2026-12-29"), ("piano has been moved to thursday", "18:00", "2026-12-31"),
    ("the piano is at 5 not 6", "17:00", "2026-12-29")])
def test_news_of_a_change_is_the_change(say, fresh_calendar, words, start, day):
    say(words)
    assert [x[:2] for x in _at(fresh_calendar, "piano")] == [(day, start)]


@pytest.mark.parametrize("words, title, first, last, start", [
    ("pick up the kids at 4 every day this week", "kids", "2026-12-25", "2026-12-25", "16:00"),    # saturday is kept off
    ("gym every monday this month at 7am", "gym", "2026-12-28", "2026-12-28", "07:00"),
    ("wake me up at 6:30 on sunday", "wake", "2026-12-27", "2026-12-27", "06:30"),
    ("appointment with noa 5 january 15:20", "appointment", "2027-01-05", "2027-01-05", "15:20")])         # it was the 15th
def test_days_and_hours_as_said(say, fresh_calendar, words, title, first, last, start):
    say(words)
    got = _at(fresh_calendar, title)
    assert (got[0][0], got[-1][0], got[0][1]) == (first, last, start)


@pytest.mark.parametrize("words, title, days", [
    ("gym on monday and wednesday at 7am", "gym", ["2026-12-28", "2026-12-30"]),            # only the last was booked
    ("gym on mon wed fri at 7am", "gym", ["2026-12-28", "2026-12-30", "2027-01-01"]),
    ("dentist on january 3 and january 5 at 9am", "dentist", ["2027-01-03", "2027-01-05"])])
def test_each_day_in_a_list_gets_its_own(say, fresh_calendar, words, title, days):
    say(words)
    assert [x[0] for x in _at(fresh_calendar, title)] == days


@pytest.mark.parametrize("words, title, start, end", [
    ("meeting with sam 9 to 10:30 on tuesday", "sam", "09:00", "10:30"),                    # it was 10:30 to 22:30
    ("block 9am to 10:30am on monday for writing", "writing", "09:00", "10:30"),
    ("gym on monday at 3pm to 5pm", "gym", "15:00", "17:00")])
def test_two_hours_are_a_start_and_an_end(say, fresh_calendar, words, title, start, end):
    say(words)
    assert [x[1:] for x in _at(fresh_calendar, title)] == [(start, end)]


@pytest.mark.parametrize("words, same", [
    ("move my 3pm to 5pm", True), ("call dana at 10 to 5pm", True), ("read pages 9 to 30", True),
    ("bus 5 to 6", True), ("what is on for 9 to 11am tomorrow", False)])
def test_from_is_added_only_to_hours(words, same):
    from assistant.engine.ingest.repair import _say_from
    assert (_say_from(words) == words) is same


def test_two_things_with_a_day_each_are_two():
    from assistant.intent.day_range import each_its_own_day, listed
    assert each_its_own_day("add gym on monday and yoga on wednesday")
    assert not each_its_own_day("gym on monday and wednesday at 7")
    assert listed("gym on monday, wednesday and friday") == ["monday", "wednesday", "friday"]
    assert listed("gym every monday and wednesday") == listed("gym on monday or wednesday") == []


def test_each_part_keeps_its_own_hours(registry_with_real_actions, monkeypatch):
    """The first part's range was put on the second one too."""
    from assistant import clock
    from assistant.engine import segmentation
    from assistant.engine.decompose_validate import stage
    from assistant.engine.fastrule import stage as build
    from assistant.engine.state import EngineState
    monkeypatch.setattr(clock, "now", lambda: NOW)
    monkeypatch.setattr(clock, "today", lambda: NOW.date())
    words = "gym on monday from 9am to 10:30am and lunch with dana on sunday at 1"
    state = EngineState(raw_text=words)
    state.text = words
    build.run(stage.run(segmentation.run(state, None), None), None)
    assert [(i.intent.title, i.intent.date, i.intent.start_time, i.intent.end_time) for i in state.items] == [
        ("gym", "2026-12-28", "09:00", "10:30"), ("lunch with dana", "2026-12-27", "13:00", "14:00")]


@pytest.fixture
def tasks(say, fresh_calendar):
    ids = {t: fresh_calendar.create_todo(title=t, list_name="today") for t in ("Water the plants", "Buy groceries", "Do the laundry")}

    def after(words):
        said = say(words)
        rows = {t["id"]: t for t in fresh_calendar.get_todos(include_completed=True)}
        return said, {name: rows.get(i) for name, i in ids.items()}, len(rows) - len(ids)
    return after


@pytest.mark.parametrize("words, which", [
    ("water the plants is done", "Water the plants"), ("I watered the plants", "Water the plants"),
    ("I already bought groceries", "Buy groceries"), ("I did the laundry", "Do the laundry"),
    ("mark do the laundry as done", "Do the laundry"), ("I've finished watering the plants", "Water the plants")])
def test_told_it_is_done(tasks, words, which):
    _, rows, new = tasks(words)                                 # each added a to-do called that
    assert new == 0 and [n for n, t in rows.items() if t["completed"]] == [which]


def test_a_priority_a_name_and_an_untick(tasks):
    _, rows, new = tasks("make buy groceries high priority")
    assert (rows["Buy groceries"]["priority"], new) == ("high", 0)
    said, rows, _ = tasks("rename buy groceries to weekly shop")
    assert rows["Buy groceries"]["title"] == "weekly shop" and said.startswith("'Buy groceries'")
    tasks("water the plants is done")
    assert not tasks("mark water the plants as not done")[1]["Water the plants"]["completed"]


@pytest.mark.parametrize("words", [
    "I booked a flight to rome", "I watered the plants yesterday and need more soil", "dinner is done", "I need groceries",
    "I moved to haifa", "it is done"])
def test_not_everything_told_is_a_tick(words):
    from assistant.engine.ingest.repair import _told_done
    assert _told_done(words) == words


def test_overdue_and_a_list_by_its_tag(tasks, fresh_calendar):
    fresh_calendar.create_todo(title="Call the landlord", list_name="today", due_date="2026-12-24", tags=["Errands"])
    fresh_calendar.create_todo(title="Milk", list_name="general", tags=["Groceries"])
    assert "Call the landlord" in tasks("what are my overdue tasks")[0] and "Milk" not in tasks("what are my overdue tasks")[0]
    assert tasks("what's on my shopping list")[0] == "Groceries: Milk, Buy groceries."
    assert "no list or tag" in tasks("what's on my unicorn list")[0]




def test_every_day_but_some(say, fresh_calendar):
    say("yoga every day at 7am except friday")                  # it was called "yoga except", fridays included
    assert {dt.date.fromisoformat(d).strftime("%a") for d, _, _ in _at(fresh_calendar, "yoga")} == {"Sun", "Mon", "Tue", "Wed", "Thu"}
    from assistant.engine.ingest.repair import _days_but
    for words in ("gym on monday except when it rains", "every day at 7", "cancel everything except friday"):
        assert _days_but(words) == words


@pytest.fixture
def pottery(say, fresh_calendar):
    say("pottery every tuesday at 6pm")                         # 8 weeks of it, the first on 2026-12-29
    return lambda words: (say(words), _at(fresh_calendar, "pottery"))


@pytest.mark.parametrize("words", ["cancel all pottery classes", "delete the pottery series", "cancel every pottery"])
def test_told_all_of_it_the_whole_series_goes(pottery, words):
    said, left = pottery(words)                                 # it took one and left seven
    assert left == [] and "from today on" in said


@pytest.mark.parametrize("words", ["move all pottery to 8pm", "from now on pottery is at 8pm", "push all pottery two hours later"])
def test_told_all_of_it_the_whole_series_moves(pottery, words):
    _, rows = pottery(words)
    assert len(rows) > 5 and {(a, b) for _, a, b in rows} == {("20:00", "21:00")}


def test_one_of_a_series_and_a_day_a_series_cannot_move_to(pottery):
    before = pottery("what do I have today")[1]
    said, rows = pottery("move all pottery to wednesday")
    assert rows == before and "can't move a whole series" in said
    assert pottery("cancel all pottery on tuesday")[1] == before[1:]        # a day named is that day alone
    said, rows = pottery("cancel pottery")
    assert rows == before[2:] and "the rest of the series stays" in said


def test_putting_one_back_is_not_a_second_series(pottery, fresh_calendar):
    from assistant.engine import _revert_spec
    from assistant.intent.context import context_memory
    before = pottery("cancel pottery")[1]
    fresh_calendar.create_event_from_dict(_revert_spec("event", context_memory.touched[2])["body"])
    assert len(_at(fresh_calendar, "pottery")) == len(before) + 1
    pottery("delete the pottery series")
    assert len(_at(fresh_calendar, "pottery")) == 1             # the one put back stands alone


def test_a_change_with_a_week_and_no_day_asks_which(pottery):
    before = pottery("what do I have today")[1]                 # 2026-12-29 and on; today is friday the 25th
    said, rows = pottery("cancel pottery this week")
    assert rows == before and "found no 'pottery'" in said      # it deleted next week's
    said, rows = pottery("delete pottery this month")
    assert rows == before and "Dec 29" in said and "Say which day" in said


@pytest.mark.parametrize("words, moves", [
    ("move yoga to next week", True), ("push yoga next week", True), ("reschedule the exam this month", True),
    ("cancel yoga on tuesday next week", False), ("the paper can wait till next week", False),
    ("cancel the demo and book a retro next week instead", False)])
def test_a_week_it_goes_to_is_not_one_it_is_looked_for_in(words, moves):
    from assistant.intent.day_range import part
    assert part(words, dt.date(2026, 12, 25), moves) is None


def test_a_to_do_is_moved_noted_and_made_due(tasks):
    assert tasks("move water the plants to general")[1]["Water the plants"]["list"] == "general"       # refused: "no change"
    tasks("add a note to buy groceries saying get oat milk")
    _, rows, new = tasks("add a note to buy groceries saying and eggs")
    assert (rows["Buy groceries"]["notes"], new) == ("get oat milk\nand eggs", 0)
    assert tasks("make water the plants due on sunday")[1]["Water the plants"]["due_date"] == "2026-12-27"
    assert tasks("move buy groceries to tomorrow")[1]["Buy groceries"]["due_date"] == "2026-12-26"
    assert tasks("what's due on sunday")[0] == "Due on Sunday, Dec 27, 2026: Water the plants."


def test_the_name_of_a_new_to_do_is_only_its_name(tasks, fresh_calendar):
    tasks("add task finish the slides high priority due monday")
    tasks("add eggs to groceries")
    new = {t["title"]: t for t in fresh_calendar.get_todos()}
    assert (new["finish the slides"]["priority"], new["finish the slides"]["due_date"]) == ("high", "2026-12-28")
    assert new["eggs"]["tags"] == ["Groceries"]


def test_moved_to_friday_on_a_friday_is_the_next_one(say, fresh_calendar):
    say("move piano to friday")                                 # today, three hours ago
    assert _at(fresh_calendar, "piano") == [("2027-01-01", "18:00", "19:00")]
    say("move piano to today")
    assert _at(fresh_calendar, "piano")[0][0] == "2026-12-25"


@pytest.mark.parametrize("words, title, at", [
    ("block off sunday afternoon", "blocked time", ("2026-12-27", "12:00", "18:00")),        # "couldn't make out what to create"
    ("block off monday", "blocked time", ("2026-12-28", "00:00", "23:59")),
    ("keep tuesday evening free", "blocked time", ("2026-12-29", "18:00", "22:00")),
    ("block two hours for studying on sunday at 10am", "studying", ("2026-12-27", "10:00", "12:00")),
    ("yoga on sunday at 6 or 7", "yoga", ("2026-12-27", "18:00", "19:00")),                  # called "yoga or 7"
    ("coffee with sam sometime on sunday", "coffee with sam", ("2026-12-27", "09:00", "10:00"))])
def test_a_name_holds_no_hours(say, fresh_calendar, words, title, at):
    say(words)
    assert [e["title"] for e in fresh_calendar.search_events(title)] == [title] and _at(fresh_calendar, title) == [at]


def test_the_list_is_not_in_the_name_beside_another_ask(tasks, fresh_calendar):
    tasks("add milk to my shopping list and call the plumber tomorrow")
    assert {"milk", "call the plumber"} <= {t["title"] for t in fresh_calendar.get_todos()}


def test_the_first_and_the_last_of_a_day_are_found_by_their_place(say, fresh_calendar):
    say("add yoga on december 29 at 8am")
    say("add dinner on december 30 at 7pm")
    say("move my last event on tuesday to 9pm")                 # took the one touched before it, to that day
    assert _at(fresh_calendar, "piano") == [("2026-12-29", "21:00", "22:00")] and _at(fresh_calendar, "dinner")[0][0] == "2026-12-30"
    say("push yoga tuesday by an hour")
    assert _at(fresh_calendar, "yoga")[0][:2] == ("2026-12-29", "09:00")
    assert "yoga" in say("cancel my next meeting") and _at(fresh_calendar, "yoga")          # named: nothing says it is a meeting
    say("delete my first event on tuesday")
    assert not _at(fresh_calendar, "yoga") and _at(fresh_calendar, "piano")


@pytest.mark.parametrize("words, title, days", [
    ("staff meeting on the 1st and 15th at 9am", "staff meeting", ["2027-01-01", "2027-01-15"]),           # "staff meeting and 15th"
    ("staff meeting on march 5th and 12th at 9am", "staff meeting", ["2027-03-05", "2027-03-12"]),
    ("staff meeting on the 3rd and 10th of february at 2pm", "staff meeting", ["2027-02-03", "2027-02-10"])])
def test_two_dates_share_their_month(say, fresh_calendar, words, title, days):
    say(words)
    assert [d for d, *_ in _at(fresh_calendar, title)] == days and {e["title"] for e in fresh_calendar.search_events(title)} == {title}


def test_every_guest_is_kept_and_no_model_is_needed(say, fresh_calendar):
    say("lunch with mom and dad on sunday at 1pm")
    say("dinner with Dana, Rowan and Sam on monday at 7pm")
    assert fresh_calendar.search_events("lunch")[0]["attendees"].lower() == "mom, dad"
    assert fresh_calendar.search_events("dinner")[0]["attendees"].lower() == "dana, rowan, sam"


def test_a_to_do_is_asked_for_by_its_day(tasks):
    tasks("make water the plants due on sunday")
    assert tasks("when is the plants due")[0] == "Water the plants is due on Sunday, Dec 27, 2026."


@pytest.mark.parametrize("words, title, at", [
    ("gym at ten to six on sunday", "gym", ("2026-12-27", "17:50", "18:50")),                       # was 17:50 to 21:50
    ("sales call at five past nine on sunday", "sales call", ("2026-12-27", "09:05", "10:05")),     # a to-do, "sales call past nine"
    ("review with Riley at half nine on sunday", "review with Riley", ("2026-12-27", "09:30", "10:30")),
    ("gym on sunday at twenty five past seven", "gym", ("2026-12-27", "19:25", "20:25")),
    ("meeting from five to six on sunday", "meeting", ("2026-12-27", "17:00", "18:00")),            # the hours between
    ("walk half a mile on sunday at 5", "walk half a mile", ("2026-12-27", "17:00", "18:00"))])
def test_minutes_said_in_words(say, fresh_calendar, words, title, at):
    say(words)
    assert _at(fresh_calendar, title) == [at] and fresh_calendar.search_events(title)[0]["title"] == title


@pytest.mark.parametrize("words, date", [                      # said on friday 25 december
    ("yoga a week from tomorrow at 5pm", "2027-01-02"),         # the 1st
    ("yoga a week from monday at 5pm", "2027-01-04"),           # today
    ("yoga monday week at 5pm", "2027-01-04"),                  # the 28th, called "yoga week"
    ("yoga a week on tuesday at 5pm", "2027-01-05"),
    ("yoga a fortnight today at 5pm", "2027-01-08"),            # today
    ("yoga in a fortnight at 5pm", "2027-01-08"),
    ("pop yoga in the diary on monday at 5pm", "2026-12-28")])  # called "pop yoga"
def test_a_day_counted_in_weeks(say, fresh_calendar, words, date):
    if "Want me" in (said := say(words)):         # weeks away: asked first, with the day
        assert dt.date.fromisoformat(date).strftime("%b %-d, %Y") in said and "“yoga”" in said
    else:
        assert [(e["title"], e["date"]) for e in fresh_calendar.search_events("yoga")] == [("yoga", date)]


def test_twice_a_week_on_a_day_is_no_date():
    from assistant.engine.ingest.repair import repair_command_frames
    for words in ("yoga twice a week on friday", "swim every two weeks on monday at 5pm", "add this week on tuesday", "yoga every monday week by week"):
        assert repair_command_frames(words) == words


@pytest.mark.parametrize("words, said", [
    ("set a timer for ten minutes", "I can't start a timer by voice. Use MACTimer"),                                # a to-do called "timer"
    ("remind me the day before the exam to pack a bag", "I can't count back from an event yet. Say the day to remind you")])
def test_what_cannot_be_added_says_so(say, fresh_calendar, words, said):
    assert said in say(words)
    assert not fresh_calendar.search_events("timer") and not fresh_calendar.search_events("exam")


@pytest.mark.parametrize("words, title, priority", [               # each kept the words in its name
    ("pay the rent, it's urgent", "pay the rent", "high"),
    ("urgent: pay the rent", "pay the rent", "high"),
    ("don't let me forget to pay the rent", "pay the rent", "none"),
    ("i mustn't forget to pay the rent", "pay the rent", "none"),
    ("make sure i pay the rent", "pay the rent", "none"),
    ("don't forget the bank letter", "the bank letter", "none"),
    ("add a to-do to call the plumber, high priority", "call the plumber", "high")])     # an event tomorrow at 9
def test_how_it_was_asked_is_not_its_name(say, fresh_calendar, words, title, priority):
    say(words)
    assert [(t["title"], t["priority"]) for t in fresh_calendar.get_todos()] == [(title, priority)]


def test_as_soon_as_possible_is_not_midnight(say, fresh_calendar):
    say("call mom asap")
    assert _at(fresh_calendar, "call mom") != [("2026-12-26", "00:00", "01:00")]
    say("urgent care visit on sunday at 3")
    assert _at(fresh_calendar, "urgent care visit") == [("2026-12-27", "15:00", "16:00")]


def test_nobody_elses_event_is_changed(say, fresh_calendar):
    say("lunch on sunday at 12")
    say("piano on sunday at 4")
    say("rename piano to violin and move it to 5")
    assert _at(fresh_calendar, "lunch") == [("2026-12-27", "12:00", "13:00")] and _at(fresh_calendar, "violin") == [("2026-12-27", "17:00", "18:00")]
    say("violin is going to be at 6 instead of 5 on sunday")
    assert _at(fresh_calendar, "lunch") == [("2026-12-27", "12:00", "13:00")] and _at(fresh_calendar, "violin") == [("2026-12-27", "18:00", "19:00")]
    assert "one event at a time" in say("push everything on sunday back by an hour")
    assert "it stays on your calendar" in say("I can't make it to lunch on sunday") and _at(fresh_calendar, "lunch")


@pytest.mark.parametrize("said, first", [
    ("yoga every sunday and tuesday at 4 starting in january", "2027-01-03"),     # began this week
    ("yoga every sunday at 4 until friday march 5th", "2026-12-27"),              # began on friday, and on every friday after
    ("yoga weekly at 4 starting in five days", "2026-12-30"),
    ("yoga every monday at 4 starting today", "2026-12-28"),
    ("yoga every tuesday and thursday at 4", "2026-12-29")])
def test_a_weekly_series_starts_on_a_day_it_names(say, fresh_calendar, said, first):
    say(said)
    assert _at(fresh_calendar, "yoga")[0] == (first, "16:00", "17:00")


def test_one_to_do_at_a_time_and_no_counting_back(say):
    assert "one to-do at a time" in say("move all of today's tasks to tomorrow")
    assert "count back from an event" in say("remind me 10 minutes before piano")


@pytest.mark.parametrize("said, left", [
    ("delete ear test", "eye test"),                      # one shared word took it off
    ("cancel dinner with maya", "present for maya")])
def test_one_shared_word_is_not_the_name(say, fresh_calendar, said, left):
    say("add piano lesson on sunday at 4")
    say("add present for maya to my list")
    say("add team dinner on sunday at 7")
    before = len(fresh_calendar.events_nearest("2026-12-25")), len(fresh_calendar.get_todos())
    assert "couldn't find" in say(said)
    assert (len(fresh_calendar.events_nearest("2026-12-25")), len(fresh_calendar.get_todos())) == before


@pytest.mark.parametrize("words, title, named", [
    ({"dinner", "tom"}, "Dinner with Tomas Berg", True), ({"parnt"}, "Parent evening", True), ({"budget"}, "Budget review", True),
    ({"ear", "test"}, "Eye test", False), ({"lunch", "maya"}, "Buy a gift for Maya", False)])
def test_how_much_of_a_name_is_enough(words, title, named):
    from assistant.common.naming import mostly_named
    assert mostly_named(words, title) is named


@pytest.mark.parametrize("said, now", [
    ("move my 6 o'clock on tuesday to wednesday", ("2026-12-30", "18:00", "19:00")),      # looked for "6 o'clock"
    ("push my 6pm on tuesday to 8", ("2026-12-29", "20:00", "21:00"))])
def test_an_event_by_its_hour(say, fresh_calendar, said, now):
    say(said)
    assert _at(fresh_calendar, "piano") == [now]


def test_the_verb_said_once(say, fresh_calendar):
    say("move piano to wednesday and eye test to thursday")
    assert (_at(fresh_calendar, "piano"), _at(fresh_calendar, "eye test")) == ([("2026-12-30", "18:00", "19:00")], [("2026-12-31", "10:00", "11:00")])


def test_a_week_a_part_of_a_day_and_the_busiest(say):
    assert "piano" in say("how does next week look")                      # today's to-dos
    assert say("when am I free on tuesday evening") == "You're free Tuesday, 29 December from 5 PM to 6 PM and 7 PM to 10 PM."
    assert say("what's my busiest day next week") == "Tuesday is your busiest day next week, with 1 event."
    assert say("what's on between 5 and 8 on tuesday").startswith("Tuesday, 29 December from 5 PM to 8 PM you have")


def test_several_things_for_a_list(say, fresh_calendar):
    say("add three things to my list: milk, bread and eggs")
    assert {t["title"] for t in fresh_calendar.get_todos()} == {"milk", "bread", "eggs"}


@pytest.mark.parametrize("said, now", [
    ("move tuesday's piano to 5pm", [("2026-12-29", "17:00", "18:00")]),                 # looked for "tuesday's piano"
    ("move tuesday's piano to wednesday", [("2026-12-30", "18:00", "19:00")]),           # moved to the day it was on
    ("move the piano on tuesday to wednesday at 7pm", [("2026-12-30", "19:00", "20:00")]),
    ("cancel tuesday's piano", []),
    ("add gym tomorrow at 7am and delete tuesday's piano", [])])
def test_a_day_that_owns_the_event(say, fresh_calendar, said, now):
    say(said)
    assert _at(fresh_calendar, "piano") == now


def test_a_day_that_owns_a_to_do(say, fresh_calendar):
    assert "'print agenda'" in say("remind me to print tomorrow's agenda")


def test_last_monday_is_the_one_just_gone():
    from assistant.engine.ingest.repair import repair_command_frames
    assert "December 21" in repair_command_frames("what did i have last monday")          # a friday: it was read as the 14th


@pytest.mark.parametrize("said, title, at", [
    ("add dinner with the neighbours on tuesday around 7", "dinner with the neighbours", "19:00"),       # "… around 7"
    ("can you put something in for tuesday evening, dinner with the neighbours, around 7", "dinner with the neighbours", "19:00"),
    ("gym at around 6 on tuesday", "gym", "18:00"),
    ("add a walk after dinner on tuesday", "walk after dinner", None)])                                  # "walk after"
def test_the_hour_is_not_in_the_name(say, fresh_calendar, said, title, at):
    say(said)
    (e,) = [e for e in fresh_calendar.events_nearest("2026-12-25") if e["title"] == title]
    assert e["date"] == "2026-12-29" and at in (None, e["start_time"])


def test_a_number_of_things_is_no_hour(say, fresh_calendar):
    say("pick up about 12 eggs")
    assert [t["title"] for t in fresh_calendar.get_todos()] == ["pick up about 12 eggs"]


def test_cannot_make_it_so_move_it(say, fresh_calendar):
    say("i won't make it to piano on tuesday, can you move it to wednesday")                             # booked "i won't make it to piano"
    assert _at(fresh_calendar, "piano") == [("2026-12-30", "18:00", "19:00")]


@pytest.mark.parametrize("said, title, when", [
    ("call the bank by 5pm on tuesday", "call the bank", ("2026-12-29", "17:00", "18:00")),              # booked today
    ("send the form before 3pm on monday", "send the form", ("2026-12-28", "15:00", "16:00")),
    ("block 2 hours on tuesday evening for reading", "reading", ("2026-12-29", "19:00", "21:00")),       # 9am: "for 120" was a clock
    ("add 2 hours of reading on tuesday evening", "reading", ("2026-12-29", "19:00", "21:00")),
    ("set a reminder for the oven in 20 minutes", "oven", (None, None, None))])
def test_the_day_and_the_length_are_kept(say, fresh_calendar, said, title, when):
    say(said)
    (got,) = _at(fresh_calendar, title)
    assert when[0] is None or got == when


def test_a_deadline_at_midnight_is_that_day(say, fresh_calendar):
    say("submit the lab report by thursday at midnight")                                                  # an event at 00:00 today
    assert [(t["title"], t["due_date"]) for t in fresh_calendar.get_todos()] == [("submit the lab report", "2026-12-31")]


def test_change_into_is_another_name(say, fresh_calendar):
    say("change the piano to violin practice")
    assert _at(fresh_calendar, "violin practice") == [("2026-12-29", "18:00", "19:00")] and not _at(fresh_calendar, "piano")
    say("add buy groceries to my list")
    say("change buy groceries to buy groceries and flowers")
    assert [t["title"] for t in fresh_calendar.get_todos()] == ["buy groceries and flowers"]


@pytest.mark.parametrize("said, read", [
    ("set a reminder to call mom at 5", "remind me to call mom at 5"),
    ("can you add a reminder for the dentist tomorrow", "remind me about the dentist tomorrow"),
    ("set a reminder for 5pm tomorrow", None), ("set a reminder today at 1pm to send the slides", None),          # the hour comes first: as it was
    ("set a reminder for Wednesdays at 2 p.m.", None), ("set a reminder for April 7th at 4", None)])
def test_one_way_to_ask_for_a_reminder(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == (read or said)


def test_a_reminder_is_not_called_a_reminder(say, fresh_calendar):
    say("add a reminder to pay the electricity bill")
    assert [t["title"] for t in fresh_calendar.get_todos()] == ["pay the electricity bill"]


def test_a_reminder_said_with_the_event_is_set_on_it():
    """"... with a reminder a day before" was an event called "dentist with a reminder" (2026-12-26)."""
    from assistant.intent.lead_time import split
    rest, minutes = split("add dentist on the 14th at 3 with a reminder a day before")[:2]
    assert (rest.strip(), minutes) == ("add dentist on the 14th at 3", 1440)


@pytest.mark.parametrize("said, title, start, end", [
    ("train to haifa on sunday at 8:10 arriving 9:35", "train to haifa", "08:10", "09:35"),                     # was 20:10
    ("train to haifa on sunday evening at 8:10 arriving 9:35", "train to haifa", "20:10", "21:35"),
    ("flight to rome on monday at 11:20 landing 14:05", "flight to rome", "11:20", "14:05"),
    ("dentst appointment on sunday at 3pm", "dentist appointment", "15:00", "16:00"),
    ("meetng with dana on sunday at 10", "meeting with dana", "10:00", "11:00")])
def test_a_timetable_and_a_misspelt_noun(say, fresh_calendar, said, title, start, end):
    say(said)
    (e,) = fresh_calendar.search_events(title)
    assert (e["start_time"], e["end_time"]) == (start, end)


def test_a_misspelt_noun_is_only_put_right_when_it_is_no_word():
    from assistant.engine.ingest.repair import repair_day_words
    for words in ("lunch with Doctar", "the meetings are done", "a hearing on monday", "practise the piano", "seating plan"):
        assert repair_day_words(words) == words


def test_no_such_name_offers_the_closest(say, fresh_calendar):
    assert say("cancel piamo").endswith("Did you mean 'piano'?")
    assert "mean" not in say("delete the submarine race")
    assert fresh_calendar.search_events("piano")


def test_something_typed_that_asks_for_nothing_is_answered(registry_with_real_actions):
    from assistant.api.server import create_app
    client = create_app().test_client()
    typed = lambda text, how="text": client.post(                                                                # noqa: E731
        "/voice/text", json={"transcript": text, "source": "test", "input": how}).get_json()["message"]
    assert typed("hello").startswith("Hello. I add") and typed("thanks") == "You're welcome."
    assert typed("Thank you.", "voice") == ""                                    # what a silent recording comes back as


def test_my_list_is_today_and_what_waits_on_general(say, fresh_calendar):
    fresh_calendar.create_todo("water the plants", list_name="today")
    fresh_calendar.create_todo("renew the passport", list_name="general")
    assert "1 more on General: renew the passport." in say("what is on my list")
    assert "General" not in say("what is on my list today")
