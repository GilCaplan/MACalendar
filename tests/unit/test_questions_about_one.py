"""Questions about one event or one hour: each was answered with the whole day (2026-12-26)."""
from __future__ import annotations

import datetime as dt

import pytest

NOW = dt.datetime(2026, 12, 25, 19, 0)              # a friday evening


@pytest.fixture
def ask(fresh_calendar, registry_with_real_actions, monkeypatch):
    from assistant import clock
    from assistant.api.server import create_app
    from assistant.engine import llm
    monkeypatch.setattr(clock, "now", lambda: NOW)
    monkeypatch.setattr(clock, "today", lambda: NOW.date())
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    for title, day, start, end, place in [
            ("Piano lesson", "2026-12-20", "16:00", "16:45", "Room 4"), ("Piano lesson", "2026-12-27", "16:00", "16:45", "Room 4"),
            ("Piano lesson", "2027-01-03", "16:00", "16:45", "Room 4"), ("Haircut", "2026-12-25", "12:00", "12:30", None),
            ("Packing", "2026-12-26", "20:30", "21:30", None)]:
        fresh_calendar.create_event_from_dict({"title": title, "date": day, "start_time": start, "end_time": end, "location": place or ""})
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


@pytest.mark.parametrize("words, answer", [
    ("when is my next piano", "Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("what time does piano start", "Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("when does piano end", "Piano lesson ends at 4:45 PM, on Sunday, Dec 27, 2026."),
    ("where is piano", "Piano lesson is at Room 4, on Sunday, Dec 27, 2026 at 4 PM."),
    ("how long is the piano lesson", "Piano lesson is 45 minutes, 4 PM to 4:45 PM, on Sunday, Dec 27, 2026."),
    ("when was my last piano lesson", "Piano lesson was on Sunday, Dec 20, 2026, at 4 PM."),
    ("do I have piano on sunday", "Yes, Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("do I have piano tomorrow", "No piano tomorrow. The next Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("do I have a dentist appointment", "No, there's no dentist appointment on your calendar or your lists."),
    ("how many times do I have piano this month", "Piano lesson: 2 times this month."),
    ("am I free tomorrow at 3", "Yes, you're free tomorrow at 3 PM."),
    ("am I free tomorrow at 7pm", "Yes, you're free tomorrow at 7 PM, until Packing at 8:30 PM."),
    ("am I free on sunday from 3 to 5", "No, Sunday, 27 December from 3 PM to 5 PM you have Piano lesson, 4 PM to 4:45 PM."),
    ("am I busy tomorrow at 9pm", "Yes, tomorrow at 9 PM you have Packing, 8:30 PM to 9:30 PM."),
    ("when am I free tomorrow", "You're free tomorrow from 8 AM to 8:30 PM and 9:30 PM to 10 PM."),
    ("what's left today", "Your schedule is clear for the rest of today. Nothing planned."),
    ("do I have anything on sunday", "You have one event Sunday, 27 December: Piano lesson at 4 PM."),
    ("when am I free this week", "You're free today 7 PM to 10 PM; Saturday 8 AM to 8:30 PM."),
    ("find me an hour for reading tomorrow", "You're free tomorrow from 8 AM to 8:30 PM."),
    ("do I have time for a run tomorrow", "You're free tomorrow from 8 AM to 8:30 PM and 9:30 PM to 10 PM."),
    ("when can I fit in a two hour study session on sunday", "You're free Sunday, 27 December from 8 AM to 4 PM and 4:45 PM to 10 PM."),
    ("when do I finish on sunday", "Your last event Sunday, 27 December is Piano lesson, until 4:45 PM."),
    ("anything on my calendar after 5 today", "Nothing today after 5 PM."),
    ("do I have a meeting before 10 on sunday", "Nothing Sunday, 27 December before 10 AM."),
    ("what's on tomorrow and sunday", "You have 2 events from Saturday, 26 December to Sunday, 27 December: Packing on Saturday at 8:30 PM and Piano lesson on Sunday at 4 PM."),
    ("who am I meeting tomorrow", "You have one event tomorrow: Packing at 8:30 PM."),
    ("what's the date on tuesday", "Tuesday, 29 December 2026."),
    ("what day of the week is march 3rd", "Wednesday, 3 March 2027."),
    ("how long until piano", "Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("when am I seeing piano", "Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("do I have anything with priya", "No, there's no priya on your calendar or your lists."),
    ("what time is it", "It's 7 PM."),
    ("when is purim", "Purim is on Tuesday, Mar 23, 2027."),
    ("what's the next fast", "Taanis Esther is on Monday, Mar 22, 2027."),
    ("what do I have around 4 on sunday", "You have Piano lesson, 4 PM to 4:45 PM, Sunday, 27 December."),
    ("what's my first thing on sunday", "Your first event Sunday, 27 December is Piano lesson at 4 PM."),
    ("what's the last thing i have tomorrow", "Your last event tomorrow is Packing, until 9:30 PM."),
    ("when does my day start on sunday", "Your first event Sunday, 27 December is Piano lesson at 4 PM."),
    ("what do I have after piano", "Nothing after Piano lesson, on Sunday, Dec 27, 2026."),
    ("what's my first event tomorrow afternoon", "Your schedule is clear tomorrow afternoon. Nothing planned."),
    ("what's before the packing", "Nothing before Packing, tomorrow."),
    ("what do I have after lunch tomorrow", "Tomorrow after 1 PM you have Packing, 8:30 PM to 9:30 PM."),
    ("did I already add piano", "Yes, Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("what do I have in the last week of january", "Your schedule is clear from Monday, 25 January to Sunday, 31 January. Nothing planned."),
    ("what do I have in the first week of january", "You have one event from Friday, 1 January to Thursday, 7 January: Piano lesson on Sunday at 4 PM."),
    ("what's on in january", "You have one event from Friday, 1 January to Sunday, 31 January: Piano lesson on Sunday, 3 January at 4 PM.")])
def test_what_was_asked_is_answered(ask, words, answer):
    assert ask(words) == answer


@pytest.mark.parametrize("words", [
    "do i have anything booked for tomorrow", "do I have time for a coffee", "how long does it take to boil an egg",
    "do i have anything this week and if not book gym on friday", "do i have any upcoming events", "do I have to call dana"])
def test_no_thing_is_named(words):
    from assistant.intent.one_thing import asked
    assert "title" not in asked(words, {"event", "events", "meeting"})


@pytest.mark.parametrize("words, first, last", [
    ("what do i have the week of january 10", "2027-01-10", "2027-01-16"), ("what's on in march", "2027-03-01", "2027-03-31"),
    ("what did i do in november", "2026-11-01", "2026-11-30"), ("what do i have the third week of next month", "2027-01-15", "2027-01-21")])
def test_a_week_or_a_month_by_its_name(words, first, last):
    from assistant.intent.day_range import asked
    got = asked(words, NOW.date())
    assert (got["date"], got["last"]) == (first, last)


def test_a_day_in_a_month_is_not_the_month():
    from assistant.intent.day_range import asked
    assert "last" not in asked("what do i have on january 10", NOW.date())


def test_urgent_and_finished_are_read_off_the_to_dos(ask, fresh_calendar):
    assert ask("do I have anything urgent") == "No to-do is marked high priority."
    fresh_calendar.create_todo("Renew passport", priority="high")
    fresh_calendar.update_todo(fresh_calendar.create_todo("Pay the rent"), completed=True, completed_at=NOW.isoformat())
    assert ask("what tasks are urgent") == "Urgent: Renew passport."
    assert ask("what did I finish today") == "Finished today: Pay the rent."
    assert ask("what did I finish last week").startswith("No to-do was finished from Sunday")


@pytest.mark.parametrize("words, told", [
    ("clear my calendar on sunday", "I delete one event at a time"), ("add a link to the haircut", "can't add that by voice"),
    ("make piano earlier", "need the new time")])
def test_what_cannot_be_done_changes_nothing(ask, words, told):
    assert told in ask(words)
    assert ask("where is piano").startswith("Piano lesson is at Room 4")


@pytest.mark.parametrize("said, read", [
    ("bump groceries to tomorrow", "move groceries to tomorrow"), ("put the dentist at 10 on monday not 9", "move the dentist on monday to 10"),
    ("extend the kickoff until 5", "make the kickoff end at 5"), ("remind me on my way home to buy milk", "remind me to buy milk on my way home"),
    ("delete physio and delete yoga", "delete physio and yoga"), ("delete gym on monday and delete yoga on tuesday", "delete gym on monday and delete yoga on tuesday")])
def test_a_change_in_other_words(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("words, refused", [
    ("invite dana to the haircut", True), ("split the kickoff into two", True), ("running late for piano", True),
    ("invite dana to the dinner on friday at 7", False), ("split the bill with noa", False), ("i'm running late, tell sam to start", False)])
def test_what_no_event_should_be_called(words, refused):
    from assistant.engine.decompose_validate.object_rules import _CANNOT_ADD
    assert any(p.search(words) for p, _ in _CANNOT_ADD) is refused


def test_this_or_that_is_a_question(ask):
    assert ask("is my piano at 3 or 4").startswith("Piano lesson is on Sunday, Dec 27, 2026, at 4 PM")


@pytest.mark.parametrize("said, read", [
    ("put me down for yoga on monday at 7", "add yoga on monday at 7"), ("move physio to the same time on tuesday", "move physio to tuesday"),
    ("the kickoff will be half an hour longer", "make the kickoff half an hour longer"),
    ("i need two hours for the report on sunday morning", "block two hours for the report on sunday morning"),
    ("i need an hour with sam on monday", "add meeting with sam for an hour on monday"),
    ("every first of the month pay the rent", "pay the rent on the 1st of every month"),
    ("pay the rent every month on the 15th", "pay the rent on the 15th of every month"),
    ("team lunch every month on the first monday", "team lunch every month on the first monday"),
    ("i need two hours of sleep", "i need two hours of sleep")])
def test_asked_for_in_other_words(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said, read", [
    ("what's my day like on sunday", "what do I have on sunday"), ("tell me about tuesday", "what do I have on tuesday"),
    ("where do i need to be on tuesday morning", "what do I have on tuesday morning"), ("tell me about the kickoff", "tell me about the kickoff"),
    ("which day is the quarterly planning", "when is the quarterly planning"), ("is the piano lesson still on", "when is the piano lesson"),
    ("am i free for lunch on wednesday", "am i free at 1pm on wednesday"), ("start the kickoff at 4 instead", "move the kickoff to 4"),
    ("start the laundry at 4", "start the laundry at 4"), ("new list called camping", "create a new list called camping"),
    ("write down that the wifi code is 4471", "add a task: the wifi code is 4471"), ("make a list for work", "make a list for work")])
def test_the_day_named_is_the_day_answered(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


def test_every_morning_but_one_and_one_day_or_another(ask):
    assert "'run' every week on Sunday, Monday" in ask("run every morning at 6 except saturday")
    assert "I need one day" in ask("coffee with sam on tuesday or wednesday")
    assert "I need one day" in ask("the plumber can come either sunday or monday at 10")
    assert "count back" in ask("pick up the suit two days before the wedding")
    assert "count back" in ask("remind me the day before noa's birthday")      # was due yesterday


@pytest.mark.parametrize("said, read", [
    ("lunch with maya on sunday, actually make it monday", "lunch with maya on monday"),
    ("i have a meeting at 10 tomorrow no sorry 11", "i have a meeting at 11 tomorrow"),
    ("meet dana at 5, no wait, 6", "meet dana at 6"), ("tell sam sorry on monday", "tell sam sorry on monday")])
def test_what_was_said_last_counts(said, read):
    from assistant.intent.cleanup import strip_spoken_noise
    assert strip_spoken_noise(said) == read


@pytest.mark.parametrize("said, read", [
    ("cancel physio and book a massage on monday at 3 instead", "cancel physio and book a massage on monday at 3"),
    ("can we do lunch at 2 instead", "move lunch to 2"), ("the flight is delayed by two hours", "push the flight back by two hours"),
    ("the flight leaves at 8 now", "move the flight to 8")])
def test_instead_and_delays(said, read):
    from assistant.engine.ingest.repair import repair_command_frames
    assert repair_command_frames(said) == read


def test_seven_or_eight_stays_in_the_half_of_the_day_the_event_is_in(ask, fresh_calendar):
    """Q28: a bare 7 or 8 is the evening only when nothing settles it."""
    fresh_calendar.create_event_from_dict({"title": "Flight", "date": "2026-12-29", "start_time": "07:15", "end_time": "11:40"})
    start = lambda name: next(e["start_time"] for e in fresh_calendar.get_events_for_week(dt.date(2026, 12, 27)) if e["title"] == name)
    ask("move the flight to 8")
    assert start("Flight") == "08:00"
    ask("move the flight to 8pm")
    assert start("Flight") == "20:00"
    ask("move piano to 7")
    assert start("Piano lesson") == "19:00"
