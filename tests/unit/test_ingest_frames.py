"""Ingest's generic repair of misspelled COMMAND words (2026-09-24).

"updat walk the dog on my list" created a task called 'updat walk the dog'
instead of changing it (the cross-store board). Every repaired spelling is a
non-word, so no real word can ever be rewritten.
"""
from __future__ import annotations

import pathlib

import pytest

from assistant.engine.ingest.repair import _WORD_REPAIRS, repair_command_frames


@pytest.mark.parametrize("said,fixed", [
    ("updat walk the dog on my list", "update walk the dog on my list"),
    ("set a remindar to water the garden", "set a reminder to water the garden"),
    ("shedule a haircut", "schedule a haircut"),
    ("Delet the gym", "delete the gym"),
])
def test_a_misspelled_command_word_is_repaired(said, fixed):
    assert repair_command_frames(said).lower() == fixed.lower()


@pytest.mark.parametrize("said", ["the update is ready", "schedule the dentist", "cancel the gym"])
def test_real_words_are_never_touched(said):
    assert repair_command_frames(said) == said


def test_every_repaired_spelling_is_a_non_word():
    words = pathlib.Path("/usr/share/dict/words")
    if not words.exists():
        pytest.skip("no system word list")
    real = {w.strip().lower() for w in words.read_text().splitlines()}
    assert not [t for t in _WORD_REPAIRS if t in real]


@pytest.mark.parametrize("said,fixed", [
    ("note to self, book a flight", "remind me to book a flight"),
    ("Note to self: call the bank", "remind me to call the bank"),
])
def test_a_leading_note_to_self_is_a_reminder_frame(said, fixed):
    assert repair_command_frames(said) == fixed


@pytest.mark.parametrize("said", ["a note to self is useful", "send a note to self"])
def test_note_to_self_mid_sentence_is_left_alone(said):
    assert repair_command_frames(said) == said


# --- the stop keyword "done" versus the completion "done" (2026-09-24) ------

@pytest.mark.parametrize("said,kept", [
    ("mark pay rent as done", "mark pay rent as done"),
    ("the report is done", "the report is done"),
    ("check off that one, it's done", "check off that one, it's done"),
    ("take the bins out that's done", "take the bins out that's done"),
    ("mark pay rent as done, execute", "mark pay rent as done"),
    ("buy milk, done", "buy milk"),                 # still a sign-off
    ("buy milk done", "buy milk"),
    ("add bread done execute", "add bread"),
])
def test_done_is_peeled_only_when_it_is_not_the_completion(said, kept):
    from assistant.engine.ingest.repair import strip_stop_keyword
    assert strip_stop_keyword(said) == kept


# --- a chore whose verb also deletes, and other plain ways of saying it (2026-12-26) ---

@pytest.mark.parametrize("said, read", [
    ("drop off the car on monday", "remind me to drop off the car on monday"),       # looked for an event to delete
    ("drop the parcel off at the post office", "remind me to drop the parcel off at the post office"),
    ("clean out the garage on sunday", "remind me to clean out the garage on sunday"),
    ("call off yoga on sunday", "cancel yoga on sunday"),
    ("i'm seeing Dana on sunday at 3", "add seeing Dana on sunday at 3"),
    ("i'm meeting Riley on sunday at 3", "add meeting with Riley on sunday at 3"),
    ("how busy am i on sunday", "what do i have on sunday"),
    ("how long until piano", "how many days until piano"),
    ("drop milk off my list", "drop milk off my list"),                              # these do delete
    ("clear out my calendar on sunday", "clear out my calendar on sunday"),
    ("drop yoga on sunday", "drop yoga on sunday"),
    ("i'm seeing double", "i'm seeing double"),
])
def test_a_plain_way_of_saying_it(said, read):
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said, read", [
    ("book the dentist sunday at 9 and tell me what else I have that day", "book the dentist sunday at 9 and tell me what else I have on sunday"),
    ("add gym tomorrow and show me that day", "add gym tomorrow and show me tomorrow"),
    ("yoga on monday, gym on tuesday, what else is that day", "yoga on monday, gym on tuesday, what else is that day"),    # which one?
    ("what do i have that day", "what do i have that day")])
def test_that_day_is_the_day_said_before_it(said, read):
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said, read", [
    ("lunch on sunday, 1pm, with Dana, at Cafe Noir", "lunch on sunday at 1pm with Dana at Cafe Noir"),            # two events, one "with Dana"
    ("a meeting at 10 on monday, another one at 12", "a meeting at 10 on monday, a meeting at 12"),                 # an event called "another one"
    ("gym on sunday 6 to 7 then shower", "gym on sunday from 6 to 7 then shower"),
    ("the plumber is coming on monday between 9 and 11", "add the plumber coming on monday between 9 and 11"),      # nothing was made
    ("rent is due on the 1st", "add rent to my to-do list due on the 1st"),                                         # an event at midnight
    ("yoga on monday, at 5 gym", "yoga on monday, at 5 gym"),
    ("pick up the kids at 4 and drop them at grandma's at 5", "pick up the kids at 4 and take them to grandma's at 5"),
    ("christmas is coming", "christmas is coming"),
    ("who is coming on friday", "who is coming on friday"),
    ("is rent due on the 1st", "is rent due on the 1st"),
    ("do the laundry is due next tuesday now, update it", "do the laundry is due next tuesday now, update it")])
def test_news_and_commas(said, read):
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said, read", [
    ("piano is going to be at 5 instead of 4 on sunday", "move piano on sunday to 5"),           # renamed the lunch
    ("piano will be at 5 on sunday", "add piano at 5 on sunday"),                                # an event called "piano will be"
    ("the physio on monday is now an hour long", "make the physio on monday an hour long"),      # moved it to 9
    ("rename piano to violin and move it to 5", "move piano to 5 and rename piano to violin"),   # moved the event before it too
    ("move the standup on monday to 10 and make it an hour", "move the standup on monday to 10 and make the standup an hour"),
    ("move it to 5 and make it an hour", "move it to 5 and make it an hour"),
    ("I bought the milk and watered the plants", "mark buy the milk as done and mark water the plants as done"),
    ("I bought milk and eggs", "I bought milk and eggs"),
    ("is piano at 5 on sunday", "is piano at 5 on sunday")])
def test_a_change_told_as_news(said, read):
    assert repair_command_frames(said) == read


def test_what_i_did_on_a_day_is_the_one_behind():
    import datetime as dt

    from assistant import clock
    last = clock.today() - dt.timedelta(days=clock.today().weekday() or 7)
    assert repair_command_frames("what did I do on monday?") == f"what did I do on {last:%B} {last.day}, {last.year}?"
    assert repair_command_frames("what do I have on monday?") == "what do I have on monday?"


@pytest.mark.parametrize("said, read", [
    ("take vitamins every morning at 8 for the next month", "take vitamins every morning at 8 for a month"),   # began next month
    ("piano every sunday at 4 starting in january", "piano every sunday at 4 starting january 1st"),
    ("piano every sunday at 4 starting in january 5th", "piano every sunday at 4 starting in january 5th"),
    ("what's on for the next month", "what's on for the next month")])
def test_how_long_a_series_runs(said, read):
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said, read", [
    ("trash out every sunday and wednesday evening", "remind me to take the trash out every sunday and wednesday evening"),   # deleted another to-do
    ("trash the draft", "trash the draft"),
    ("homework for algorithms due next thursday", "add homework for algorithms to my to-do list due next thursday"),          # an event "... due"
    ("what homework is due thursday", "what homework is due thursday"),
    ("change the due date of rent to friday", "change the due date of rent to friday"),
    ("shiur every shabbat at 5", "shiur every saturday at 5"),                                    # once, on a friday
    ("every shabbat dinner at mum's at 7", "every friday shabbat dinner at mum's at 7"),
    ("move the eye test to the week after", "move the eye test a week later"),                    # went back a week
    ("move the eye test to the week after next", "move the eye test to the week after next"),
    ("renew the car insurance before the end of january", "renew the car insurance before january 31"),      # due on the 16th
    ("yoga every monday until the end of january", "yoga every monday until the end of january"),
    ("add a two day conference starting january 30", "add a conference from January 30 to January 31"),      # one hour
    ("flight home january 15 lands at 11pm", "flight home january 15 at 11pm"),                    # 15:00 to 23:00 on the 1st
    ("squash tuesday 19:30 90 minutes", "squash tuesday 19:30 for 90 minutes"),                   # an hour
    ("mail it at 6:30pm 4 hours in advance", "mail it at 6:30pm 4 hours in advance"),
    ("gym at 6pm 2 hours after lunch", "gym at 6pm 2 hours after lunch"),
    ("what time do i need to leave for the dentist", "when is the dentist"),                      # the whole day was listed
    ("meeting with dana 3 to 4 on monday", "meeting with dana from 3 to 4 on monday"),            # friday, 4 to 5
    ("meeting with dana 3-4 on monday", "meeting with dana from 3 to 4 on monday"),
    ("change the meeting 3 to 4 on monday", "change the meeting 3 to 4 on monday"),
    ("read pages 3 to 4 on monday", "read pages 3 to 4 on monday"),
    ("buy 3 to 4 apples on monday", "buy 3 to 4 apples on monday"),
    ("make the piano lesson longer by 15 minutes", "make the piano lesson 15 minutes longer"),    # made it 15 minutes
    ("add a weekly call with tomas on wednesdays at 11am", "add a call with tomas every wednesday at 11am"),
    ("cancel the weekly update on monday", "cancel the weekly update on monday"),
    ("a weekly run on mondays and fridays", "a weekly run on mondays and fridays"),
    ("finish the slides and send them to tomas", "remind me to finish the slides and send them to tomas"),   # ticked another to-do
    ("finish the slides", "finish the slides"),
    ("is tuesday free", "am i free on tuesday"),                                                  # an event called "Free"
    ("is tomorrow evening free?", "am i free tomorrow evening"),
    ("is the tuesday class free", "is the tuesday class free"),
    ("add bread milk eggs and cheese", "add bread, milk, eggs and cheese"),
    ("add milk eggs and olive oil to my shopping list", "add milk, eggs and olive oil to my shopping list"),
    ("buy tuna salad and bread", "buy tuna salad and bread"), ("buy coffee cake milk and eggs", "buy coffee cake milk and eggs"),
    ("add garlic bread milk and eggs", "add garlic bread milk and eggs"), ("add milk and eggs", "add milk and eggs"),
    ("add bread rent and milk", "add bread rent and milk"),
    ("remind me on friday that rent is due", "remind me on friday about rent"),                    # a to-do called "rent is"
    ("study algorithms sunday 10 to 12 and physics 1 to 3", "study algorithms sunday from 10 to 12 and physics from 1 to 3"),   # one event
    ("buy 2 to 3 apples and 4 to 5 pears", "buy 2 to 3 apples and 4 to 5 pears"),
    ("gym sunday from 6 to 7 and yoga from 8 to 9", "gym sunday from 6 to 7 and yoga from 8 to 9"),
    ("dentist on the 14th at 3 and remind me the day before", "dentist on the 14th at 3 and remind me a day before"),           # an event of its own
    ("remind me the day before the wedding", "remind me the day before the wedding"),
    ("take the eye test out of my calendar", "remove the eye test from my calendar"),             # read out today's events
    ("i don't need the dentist anymore", "cancel the dentist"),
    ("we're not doing the budget review", "cancel the budget review"),
    ("forget about the haircut", "cancel the haircut"), ("don't forget the haircut", "remind me about the haircut"),
    ("no need to call the landlord", "remove call the landlord from my list"),
    ("i don't need to call the landlord", "i don't need to call the landlord"),
    ("pills at 8:45 and 9 in the morning", "pills at 8:45 in the morning and at 9 in the morning"),        # 8:45 PM
    ("pills at quarter to nine and 9 in the morning", "pills at 8:45 in the morning and at 9 in the morning"),
    ("lunch at 12 and 3 people in the morning", "lunch at 12 and 3 people in the morning"),
    ("two days a week from monday", "two days a week from monday")])
def test_the_days_themselves(said, read):
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said", ["the slides are done", "the dishes are all done", "mark the slides as done"])
def test_done_that_says_what_is_finished_stays(said):
    from assistant.engine.ingest.repair import strip_stop_keyword
    assert strip_stop_keyword(said) == said
