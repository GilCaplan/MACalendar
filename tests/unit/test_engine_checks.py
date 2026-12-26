"""validate's rules, one test per rule, plus the property that matters most.

The headline test is `test_a_correct_item_is_left_alone`: a repair pass that
rewrites what was already right is worse than no repair pass, because it turns a
working command into a broken one. Board G's BROKE column measures it at scale;
this pins it per rule.
"""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.engine.decompose_validate import checks

ANCHOR = dt.date(2026, 9, 8)          # a Tuesday


def _run(item, transcript=None):
    items, fixes, flags = checks.run([item], transcript or item.get("time", ""),
                                     ANCHOR)
    return items[0], fixes, flags


# ---------------------------------------------------------------------------
# The property that matters most
# ---------------------------------------------------------------------------

def test_a_correct_item_is_left_alone():
    """No fix, no flag, and not one field touched."""
    item = {"kind": "event", "text": "book the dentist", "time": "next friday at 10am",
            "date": "2026-09-18", "start_time": "10:00", "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    out, fixes, flags = _run(item)
    assert fixes == []
    assert flags == []
    assert out == item


def test_silence_is_not_evidence():
    """Where the words name NO value, whatever the item holds survives.

    A producer the resolver cannot parse — the LLM, a rewritten retry — must not
    have its answer deleted just because `resolve` had nothing to say.
    """
    item = {"kind": "event", "text": "book the thing", "time": "at some point",
            "date": "2026-11-02", "start_time": "14:00", "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    out, fixes, _flags = _run(item)
    assert out["date"] == "2026-11-02"
    assert out["start_time"] == "14:00"
    assert not any(f.field in ("date", "start_time") for f in fixes)


# ---------------------------------------------------------------------------
# One test per FIX rule
# ---------------------------------------------------------------------------

def test_date_disagreeing_with_the_words_is_repaired():
    item = {"kind": "event", "text": "book the dentist", "time": "next friday",
            "date": "2026-09-21", "start_time": None, "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    out, fixes, _ = _run(item)
    assert out["date"] == "2026-09-18"       # the Friday of the next week
    assert [f.rule for f in fixes] == ["agree_with_words"]


def test_a_clock_with_no_day_gets_the_floor():
    item = {"kind": "event", "text": "book the gym", "time": "at 6pm",
            "date": None, "start_time": "18:00", "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    out, fixes, _ = _run(item)
    assert out["date"] == ANCHOR.isoformat()
    assert "date_floor" in [f.rule for f in fixes]


def test_a_day_with_no_clock_does_not_acquire_one():
    """The floor works one way only. An invented time is worse than none."""
    item = {"kind": "task", "text": "call the plumber", "time": "tomorrow",
            "date": "2026-09-09", "start_time": None, "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    out, _fixes, _ = _run(item)
    assert out["start_time"] is None


def test_a_series_cannot_start_on_a_day_it_never_names():
    item = {"kind": "event", "text": "standup", "time": "every tuesday and thursday",
            "date": "2026-09-09", "start_time": None, "end_time": None,
            "recurrence": "weekly", "recur_days": ["tuesday", "thursday"],
            "recur_until": None, "quantity": None, "reminder_minutes": None}
    out, fixes, _ = _run(item)
    assert dt.date.fromisoformat(out["date"]).weekday() in (1, 3)
    assert any(f.rule in ("agree_with_words", "series_starts_on_a_named_day")
               for f in fixes)


def test_a_bare_end_hour_before_the_start_reads_as_pm():
    item = {"kind": "event", "text": "team meeting", "time": "from 3 to 4",
            "date": "2026-09-08", "start_time": "15:00", "end_time": "04:00",
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    out, _fixes, flags = _run(item)
    assert out["end_time"] == "16:00"
    assert not [f for f in flags if f.rule == "end_after_start"]


def test_quantity_and_lead_time_are_read_from_their_own_source():
    """Concatenating them broke the lead time: the action's words landed after
    "prior", and a lead time whose tail names something else is not one."""
    item = {"kind": "task", "text": "call the plumber", "time": "next friday two days prior",
            "date": None, "start_time": None, "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": 45}
    out, _fixes, _ = _run(item)
    assert out["reminder_minutes"] == 2880


# ---------------------------------------------------------------------------
# One test per FLAG rule — and every one of them still COMMITS
# ---------------------------------------------------------------------------

def test_a_series_ending_before_it_starts_is_flagged_not_fixed():
    """Either end could be the wrong one, so guessing is not available."""
    item = {"kind": "event", "text": "standup", "time": "every monday",
            "date": "2026-09-14", "start_time": None, "end_time": None,
            "recurrence": "weekly", "recur_days": ["monday"],
            "recur_until": "2026-09-09", "quantity": None,
            "reminder_minutes": None}
    out, _fixes, flags = _run(item)
    assert "until_after_start" in [f.rule for f in flags]
    assert out["recur_until"] == "2026-09-09"     # kept, not deleted


def test_a_bound_with_no_series_is_flagged():
    item = {"kind": "event", "text": "standup", "time": "at 9am",
            "date": "2026-09-08", "start_time": "09:00", "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": "2026-09-30",
            "quantity": None, "reminder_minutes": None}
    _out, _fixes, flags = _run(item)
    assert "until_needs_recurrence" in [f.rule for f in flags]


def test_a_phrase_with_no_ruling_is_flagged_rather_than_dropped():
    """"next week" has no agreed value. Saying so beats silently choosing one."""
    item = {"kind": "event", "text": "book the dentist", "time": "next week",
            "date": None, "start_time": None, "end_time": None,
            "recurrence": None, "recur_days": [], "recur_until": None,
            "quantity": None, "reminder_minutes": None}
    _out, _fixes, flags = _run(item)
    assert "every_phrase_honoured" in [f.rule for f in flags]


def test_nothing_is_ever_blocked():
    """Flags notify; they do not refuse (Gil, 2026-09-08)."""
    item = {"kind": "event", "text": "gym", "time": "next week",
            "date": "2026-09-14", "start_time": "09:00", "end_time": "08:00",
            "recurrence": None, "recur_days": [], "recur_until": "2026-09-01",
            "quantity": None, "reminder_minutes": None}
    out, _fixes, flags = _run(item)
    assert len(flags) >= 2
    assert "blocked" not in out
    assert out["date"]           # still committable


# ---------------------------------------------------------------------------
# The perturbation dataset agrees with itself
# ---------------------------------------------------------------------------

def test_every_defect_class_is_actually_a_defect():
    """A perturbation that changes nothing would inflate board G's 'improved'."""
    from assistant.engine.decompose_validate.datasets import perturb

    item = {"kind": "event", "text": "book yoga class", "time": "every monday at 9am",
            "date": "2026-09-14", "start_time": "09:00", "end_time": "10:00",
            "recurrence": "weekly", "recur_days": ["monday"],
            "recur_until": "2026-10-12", "quantity": 3, "reminder_minutes": 30}
    for kind in perturb.KINDS:
        if kind == "none":
            assert perturb.perturb(item, kind) == item
            continue
        assert perturb.applicable(item, kind), kind
        assert perturb.perturb(item, kind) != item, kind


def test_a_third_of_items_are_left_as_controls():
    """Controls are what make the BROKE column able to see anything."""
    from assistant.engine.decompose_validate.datasets import perturb

    item = {"date": "2026-09-14", "start_time": "09:00", "end_time": "10:00",
            "recurrence": "weekly", "recur_days": ["monday"],
            "recur_until": "2026-10-12", "quantity": 3, "reminder_minutes": 30}
    kinds = [perturb.kind_for(f"row_{i}", 0, item) for i in range(400)]
    share = kinds.count("none") / len(kinds)
    assert 0.25 < share < 0.45, share


@pytest.mark.parametrize("kind", ["quantity_wrong", "lead_time_wrong",
                                  "series_day_mismatch", "until_before_date"])
def test_a_defect_that_cannot_apply_falls_back_to_a_control(kind):
    bare = {"kind": "event", "text": "gym", "time": "tomorrow",
            "date": "2026-09-09"}
    assert not perturb_applicable(kind, bare)


def perturb_applicable(kind, item):
    from assistant.engine.decompose_validate.datasets import perturb
    return perturb.applicable(item, kind)


# ---------------------------------------------------------------------------
# Q16 — a trailing date is shared only when MARKED, and only onto tasks
# ---------------------------------------------------------------------------
#
# Gil, 2026-09-11: "if explicit add, otherwise don't, for tasks" — in
# decompose_validate, "fixing the dates from item type". Asked rather than
# measured because 0 of 10,920 corpus rows carry the shape, so these cases ARE
# the specification.
#
# The rule TAKES AWAY. Segmentation's `assign_times` already gives a trailing
# reference to every ask with no time of its own, so the marked case already
# worked and the bare one shared just as eagerly. What is pinned here is the
# narrowing, and the three ways it must keep its hands off.

from assistant.engine.decompose_validate import stage as _stage  # noqa: E402

FRIDAY = "2026-09-11"                 # the friday after ANCHOR (Tue 2026-09-08)


def _scope(items, said, shared_time):
    """The rule on the dicts as `resolve_values` builds them. `shared_time` is
    the reference string `assign_times` copied onto every ask that had none."""
    dicts = [{"kind": k, "text": t, "time": tm, "date": d}
             for k, t, tm, d in items]
    fixes = _stage._scope_trailing_date(dicts, said, ANCHOR)
    return dicts, fixes


def test_a_bare_trailing_date_is_withdrawn_from_the_earlier_ask():
    dicts, fixes = _scope(
        [("task", "submit the grades", "friday", FRIDAY),
         ("task", "prepare the slides", "friday", FRIDAY)],
        "submit the grades and prepare the slides friday", "friday")
    assert dicts[0]["date"] is None, "an unmarked trailing date must not scope"
    assert dicts[1]["date"] == FRIDAY, "the ask it sits in keeps it"
    assert [f.rule for f in fixes] == ["trailing_date_scope"]
    # The COPIED REFERENCE goes too. `_words` reads an item's own `time` as
    # what it said, so leaving it behind lets `agree_with_words` hand the date
    # straight back — which is what the first cut did, with these tests green
    # and the end-to-end behaviour unchanged.
    assert dicts[0]["time"] is None, "the copied reference must go with the date"


def test_an_explicit_deadline_is_left_on_every_task():
    dicts, fixes = _scope(
        [("task", "submit the grades", "by friday", FRIDAY),
         ("task", "prepare the slides", "by friday", FRIDAY)],
        "submit the grades and prepare the slides by friday", "by friday")
    assert dicts[0]["date"] == FRIDAY and fixes == []


def test_an_event_does_not_keep_a_shared_deadline():
    """An event's date is when it HAPPENS, not when it is due."""
    dicts, fixes = _scope(
        [("event", "gym", "by friday", FRIDAY),
         ("task", "submit the grades", "by friday", FRIDAY)],
        "gym and submit the grades by friday", "by friday")
    assert dicts[0]["date"] is None
    assert "event takes a date" in fixes[0].why


def test_an_ask_that_named_its_own_day_is_untouched():
    """Its `time` is its own string, not a copy of the owner's."""
    dicts, fixes = _scope(
        [("task", "submit the grades", "wednesday", "2026-09-09"),
         ("task", "prepare the slides", "friday", FRIDAY)],
        "submit the grades wednesday and prepare the slides friday", "friday")
    assert dicts[0]["date"] == "2026-09-09" and fixes == []


def test_a_day_said_twice_is_never_withdrawn():
    """"...friday and ...friday" gives both asks the same string and neither
    got it by sharing, so the rule keeps out of it entirely."""
    dicts, fixes = _scope(
        [("task", "submit the grades", "friday", FRIDAY),
         ("task", "prepare the slides", "friday", FRIDAY)],
        "submit the grades friday and prepare the slides friday", "friday")
    assert dicts[0]["date"] == FRIDAY and fixes == []


@pytest.mark.parametrize("said", [
    "pick up milk and stop by the shops",
    "email the team and book a room by the window",
])
def test_by_that_names_no_day_is_not_a_deadline(said):
    """The RESOLVER decides whether a day was spoken, not the regex."""
    dicts, fixes = _scope(
        [("task", "first", "today", "2026-09-08"),
         ("task", "second", "today", "2026-09-08")], said, "today")
    assert fixes == []


def test_one_ask_alone_is_never_touched():
    dicts, fixes = _scope(
        [("task", "submit the grades", "friday", FRIDAY)],
        "submit the grades friday", "friday")
    assert dicts[0]["date"] == FRIDAY and fixes == []


# ---------------------------------------------------------------------------
# A question must never move or delete anything
# ---------------------------------------------------------------------------
#
# HYPOTHESES.md, open since 2026-09-06: "Is my appointment to the dentist still
# on for tomorrow morning?" produced update_event(match_title="dentist") — a
# question that reschedules a real appointment. 14 hits on the full-3000 sweep.
# `_rule_question_creates_nothing` had guarded CREATE since the dataset triage;
# this is the same rule for the half that can destroy something.

from assistant.engine.decompose_validate import object_rules as _obj  # noqa: E402
from assistant.engine.state import EngineState, Item  # noqa: E402


class _Intent:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _mutate(text, action="update_event", **fields):
    st = EngineState(raw_text=text, text=text)
    item = Item(id="item_1", kind="event", text=text)
    item.intent = _Intent(match_title="dentist", **fields)
    item.action = action
    st.items = [item]
    _obj._rule_question_mutates_nothing(st, None, [(item, action, item.intent)])
    return item, st


@pytest.mark.parametrize("action", ["update_event", "delete_event", "complete_todo"])
def test_a_question_never_mutates(action):
    item, st = _mutate("Is my appointment to the dentist still on for tomorrow morning?",
                       action=action)
    assert item.intent is None, f"{action} survived a question"
    assert [f.rule for f in st.fixes] == ["question_mutates_nothing"]


@pytest.mark.parametrize("text, kept", [
    ("take the car off the road in january", False),          # deleted "Car service"
    ("the dentist on monday", False),
    ("take the dentist off my calendar", True), ("take the dentist out of the calendar", True), ("take the dentist off", True),
    ("get the dentist off my calendar", True), ("get the car out of the garage", False),
    ("i don't need the dentist anymore", True), ("get rid of the dentist", True)])
def test_a_delete_needs_words_that_take_away(text, kept):
    item, _ = _mutate(text, action="delete_event")
    assert (item.intent is not None) == kept


def test_a_second_reading_keeps_the_day_said(monkeypatch):
    """"Remove the splinter tomorrow" came back as a to-do with no day (2026-12-26)."""
    import assistant.engine as engine
    from assistant.actions.todo.intent import CreateTodoIntent

    class Parser:
        last_llm_ms = 0

        def parse(self, _text):
            return [("create_todo", CreateTodoIntent(titles=["remove the splinter"], list_name="today"))]
    monkeypatch.setattr(engine, "_has_candidates", lambda _i: True)
    monkeypatch.setattr(engine._llm, "get_parser", lambda _c: Parser())
    item, st = _mutate("remove the splinter tomorrow", action="delete_event")
    item.slots["assumed_pm"] = 8
    _action, intent = engine._recheck_not_found(st, None, item)
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    assert (str(intent.due_date), intent.list_name, "assumed_pm" in item.slots) == (tomorrow, "general", False)


def test_a_second_reading_makes_up_no_place_and_no_length(monkeypatch):
    """"Move the couch on sunday" was booked 9 to 5, at "Home" (2026-12-26)."""
    import assistant.engine as engine
    from assistant.actions.calendar.intent import CalendarIntent

    class Parser:
        last_llm_ms = 0

        def parse(self, _text):
            return [("create_event", CalendarIntent(title="Move couch", date="2026-12-27", start_time="09:00", end_time="17:00", location="Home"))]
    monkeypatch.setattr(engine, "_has_candidates", lambda _i: True)
    monkeypatch.setattr(engine._llm, "get_parser", lambda _c: Parser())
    for said, place, end in (("move the couch on sunday", None, "10:00"), ("clear out the couch at home on sunday from 9 to 5", "Home", "17:00")):
        item, st = _mutate(said)
        _action, intent = engine._recheck_not_found(st, None, item)
        assert (intent.location, intent.end_time) == (place, end)


@pytest.mark.parametrize("text, kept", [
    ("move the standup from monday to tuesday", None),       # went to 10:00 too
    ("move the standup to tuesday at 10", "10:00"), ("move the standup to tuesday morning", "10:00")])
def test_a_move_to_a_day_keeps_its_hour(text, kept):
    item, _ = _mutate(text, new_start_time="10:00", new_end_time=None)
    assert item.intent.new_start_time == kept


def test_last_week_is_the_week_before():
    from assistant.intent.day_range import asked
    friday = dt.date(2026, 12, 25)
    got = asked("what did i have last week", friday)
    assert (dt.date.fromisoformat(got["last"]) - dt.date.fromisoformat(got["date"])).days == 6 and got["last"] < "2026-12-21"
    assert asked("what was on last month", friday) == {"scope": "today", "date": "2026-11-01", "last": "2026-11-30"}
    assert asked("what's on last weekend", friday)["date"] == "2026-12-18"


def test_a_question_word_opener_counts_even_without_the_mark():
    """Speech has no punctuation — Whisper drops the question mark constantly."""
    item, _ = _mutate("is my dentist appointment still on")
    assert item.intent is None


def test_an_instruction_wearing_a_question_mark_still_runs():
    """"can you move my dentist appointment to 3?" is an instruction. The
    mutation verb is what tells it apart from an enquiry."""
    item, st = _mutate("can you move my dentist appointment to 3?")
    assert item.intent is not None and st.fixes == []


@pytest.mark.parametrize("text", [
    "cancel my dentist appointment",
    "move the standup to 4",
    "delete the gym event",
])
def test_a_plain_instruction_is_untouched(text):
    item, st = _mutate(text)
    assert item.intent is not None and st.fixes == []


def test_a_create_is_not_this_rule_s_business():
    """`_rule_question_creates_nothing` owns that half; this one must not
    double up on it, or a question-create gets two fixes for one problem."""
    item, st = _mutate("does my daughter have a recital?", action="create_event")
    assert item.intent is not None and st.fixes == []


# ---------------------------------------------------------------------------
# "Can you shorten the event at 2pm walk Jada to be 15 minutes"
#
# Reported by Gil from his phone, 2026-09-18, with the thinking card as
# evidence: the rule parser was CONFIDENT (1.00) and produced `update_event`,
# then `question_mutates_nothing` emptied it, and the card cheerfully said the
# rules had answered in 0.3 s. Nothing happened.
#
# TWO defects stacked, and the first hid the second.
# ---------------------------------------------------------------------------

def test_the_mutate_verbs_cover_every_verb_the_router_treats_as_a_mutation():
    """The safety net's escape hatch must know every mutation verb the router
    knows, or a real command is silently vetoed.

    `_MUTATE_VERB` is what tells "is my dentist appointment still on?" (a
    question that must not move anything) from "can you move my dentist
    appointment to 3?" (an instruction). It had drifted: the whole
    extend/shorten family was missing, so every "can you shorten/extend ..."
    was thrown away.
    """
    from assistant.engine.decompose_validate.object_rules import _MUTATE_VERB
    from assistant.intent.rule_parser import _EXTEND_VERBS

    missing = sorted(v for v in _EXTEND_VERBS if not _MUTATE_VERB.search(v))
    assert not missing, f"the duration family drifted out of the safety net: {missing}"


def test_the_remaining_drift_is_deliberate_and_listed():
    """Ten router mutation verbs are still NOT exempted, and that is a choice.

    The asymmetry decides it: a false veto silently does nothing (the bug above),
    a false exemption lets a QUESTION mutate a real record. These ten are
    ambiguous between the two readings — "can you CHECK my calendar" is a
    question, "check off the gym" is an instruction — so they stay out until
    something measures them. Listed here so the gap is recorded rather than
    rediscovered.
    """
    from assistant.engine.decompose_validate.object_rules import _MUTATE_VERB
    from assistant.intent.rule_parser import INTENT_MAP

    mutating = {v for (v, _d), a in INTENT_MAP.items()
                if a.startswith(("update_", "delete_", "complete_"))}
    uncovered = sorted(v for v in mutating if not _MUTATE_VERB.search(v))
    assert uncovered == ["advance", "annotate", "check", "done", "erase",
                         "note", "rid", "scrap", "set", "skip"], uncovered


def test_shorten_to_a_LENGTH_sets_how_long_it_lasts():
    """The second defect, which the veto was hiding: "to be 15 minutes" is a
    DURATION and every reader was looking for a new end TIME, so the command
    reached execution and answered "No changes specified"."""
    # On `raw_slots`, not on `intents`: this file has no action registry, so no
    # intent object is built — and the slot filling is what changed anyway.
    slots = _update_slots("shorten the event at 2pm walk Jada to be 15 minutes")
    assert slots.get("match_start_time") == "14:00"
    assert slots.get("length_minutes") == 15 and not slots.get("new_end_time")


def test_a_duration_in_hours_and_halves_is_read():
    for said, want in (("extend the gym at 9am to be two hours", 120),
                       ("shorten standup at 10am to be half an hour", 30)):
        got = _update_slots(said).get("length_minutes")
        assert got == want, f"{said!r} -> {got}, want {want}"


def _update_slots(said: str) -> dict:
    """The `update_event` slots the rule parser fills for `said`."""
    from assistant.intent import rule_parser as rp
    rp._ensure_nlp(); rp._ensure_dt()
    parser = rp.RuleBasedParser(_EmptyRegistry())
    return parser.analyze(said).raw_slots.get("update_event", {})


class _EmptyRegistry:
    """Enough registry for slot filling: `analyze` only calls `get` when every
    required slot is present, and this returns None so no intent is built."""

    def get(self, _name):
        return None


# ---------------------------------------------------------------------------
# "every" alone is not a cadence
#
# `resolve_recurrence` ended on a catch-all `return {"cadence": "weekly", …}`,
# so anything that tripped its trigger and matched no specific cadence came
# back WEEKLY — the word "every" booked a series whatever followed it.
#
# Gil hit it from his phone on 2026-09-18: Whisper wrote "Every event tomorrow
# night at 9pm" (he never said "every"), and the engine answered "Created
# recurring weekly event". A series nobody asked for fires forever; a missed
# cadence is one event the speaker can repeat. The two failures are not equal,
# so the weekly branch now needs weekly evidence.
# ---------------------------------------------------------------------------

def test_every_followed_by_a_non_period_is_not_a_recurrence():
    from assistant.engine.decompose_validate.resolve import resolve_recurrence

    for said in ("every event",
                 "Every event tomorrow night at 9pm",
                 "every event tomorrow night at 9pm, to search for kingdoms"):
        assert resolve_recurrence(said) is None, f"{said!r} names no period"


def test_the_real_cadences_all_survive():
    from assistant.engine.decompose_validate.resolve import resolve_recurrence

    for said, cadence in (("every tuesday", "weekly"), ("every week", "weekly"),
                          ("every other week", "weekly"), ("every two weeks", "weekly"),
                          ("twice a week", "weekly"), ("biweekly", "weekly"),
                          ("every day", "daily"), ("every morning", "daily"),
                          ("every weekday", "weekly"), ("every month", "monthly"),
                          ("every year", "yearly")):
        got = resolve_recurrence(said)
        assert got and got["cadence"] == cadence, f"{said!r} -> {got}"

    # a weekly series may still name several weekdays
    assert resolve_recurrence("every tuesday and thursday")["days"] == \
        ["tuesday", "thursday"]


def test_the_two_recurrence_readers_agree_that_it_is_not_one():
    """`intent.recurrence.detect` always said None here. The disagreement is
    what let the looser reader commit a series the stricter one refused."""
    from assistant.engine.decompose_validate.resolve import resolve_recurrence
    from assistant.intent import recurrence as _recur

    for said in ("every event", "every event tomorrow"):
        assert _recur.detect(said).cadence is None
        assert resolve_recurrence(said) is None
