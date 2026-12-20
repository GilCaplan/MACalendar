"""Step 4 — one test per named rule. The rules are survivors of real bugs;
each test carries its row number so the story is findable.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

import assistant.engine.decompose_validate.stage as validate
import assistant.engine.llm as engine_llm
from assistant.engine import load_config
from assistant.engine.state import EngineState, Item


@pytest.fixture
def cfg():
    return load_config()


def _state(text, items):
    st = EngineState(raw_text=text, text=text)
    st.items = items
    return st


def _event_intent(**kw):
    base = dict(title="x", date=None, start_time=None, end_time=None,
                recurrence=None, recur_until=None, description="")
    base.update(kw)
    return SimpleNamespace(**base)


def _item(action, intent, id="item_1", kind="event", text=""):
    return Item(id=id, kind=kind, text=text, action=action, intent=intent)


def _rules_applied(st):
    return [f.rule for f in st.fixes]


# --- text repair (run pass) -------------------------------------------------

def test_text_repair_collapses_stutters_for_free(cfg, monkeypatch):
    monkeypatch.setattr(engine_llm, "call_json",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no LLM")))
    st = _state("x", [Item(id="item_1", kind="event", text="book the the meeting tomorrow")])
    validate.run(st, cfg)
    assert st.items[0].text == "book the meeting tomorrow"
    assert "text_repair" in _rules_applied(st)


def test_text_repair_llm_only_for_genuinely_mangled(cfg, monkeypatch):
    monkeypatch.setattr(engine_llm, "call_json",
                        lambda *a, **k: ({"text": "book squash tomorrow"}, 3))
    st = _state("x", [Item(id="item_1", kind="event", text="book squa- book squash tomorrow")])
    validate.run(st, cfg)
    assert st.items[0].text == "book squash tomorrow"


def test_text_repair_rejects_a_rewrite_that_grew(cfg, monkeypatch):
    monkeypatch.setattr(engine_llm, "call_json",
                        lambda *a, **k: ({"text": "book squash tomorrow at nine with David maybe"}, 3))
    st = _state("x", [Item(id="item_1", kind="event", text="book squa- tomorrow")])
    validate.run(st, cfg)
    assert st.items[0].text == "book squa- tomorrow"   # invention refused


# --- past_date_bump (row 29) ------------------------------------------------

def test_past_date_bump_recent_weekday_rolls_a_week(cfg):
    past = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    it = _item("create_event", _event_intent(date=past))
    st = _state("meeting", [it])
    validate.run_objects(st, cfg)
    bumped = dt.date.fromisoformat(it.intent.date)
    assert bumped >= dt.date.today()
    assert bumped.weekday() == dt.date.fromisoformat(past).weekday()


def test_past_date_bump_old_calendar_day_moves_a_year(cfg):
    it = _item("create_event", _event_intent(date="2026-01-15"))
    st = _state("meeting on January 15", [it])
    validate.run_objects(st, cfg)
    assert it.intent.date == "2027-01-15"


# --- until_exclusive (row 53) ----------------------------------------------

def _series_dates() -> tuple[str, str]:
    """A start and an end in the FUTURE: a fixed date goes stale and is then
    moved a year by the past-date rule (this pair said Oct 1-6 until 2026-10-07)."""
    start = dt.date.today() + dt.timedelta(days=5)
    return start.isoformat(), (start + dt.timedelta(days=5)).isoformat()


def _spoken(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d:%b} {d.day}"            # "Oct 6", as it is said


def test_until_excludes_the_day_it_names(cfg):
    start, end = _series_dates()
    it = _item("create_event", _event_intent(
        date=start, recurrence="daily", recur_until=end))
    st = _state(f"every day at 7pm until {_spoken(end)}", [it])
    validate.run_objects(st, cfg)
    assert it.intent.recur_until == (dt.date.fromisoformat(end) - dt.timedelta(days=1)).isoformat()


def test_through_keeps_the_day_it_names(cfg):
    start, end = _series_dates()
    it = _item("create_event", _event_intent(
        date=start, recurrence="daily", recur_until=end))
    st = _state(f"every day at 7pm through {_spoken(end)}", [it])
    validate.run_objects(st, cfg)
    assert it.intent.recur_until == end


# --- weekly_start_day (row 53) ----------------------------------------------

def test_weekly_series_anchors_on_the_named_day(cfg):
    wrong_day = dt.date.today()
    while wrong_day.weekday() == 6:        # any date that is not a Sunday
        wrong_day += dt.timedelta(days=1)
    it = _item("create_event", _event_intent(
        date=wrong_day.isoformat(), recurrence="weekly"))
    st = _state("standup every sunday at 9am", [it])
    validate.run_objects(st, cfg)
    assert dt.date.fromisoformat(it.intent.date).weekday() == 6


# --- at_time_is_start --------------------------------------------------------

def test_at_time_is_a_start_not_an_end(cfg):
    it = _item("create_event", _event_intent(
        title="dinner with Danny", start_time="18:00", end_time="20:00"))
    st = _state("dinner with Danny at 8 pm", [it])
    validate.run_objects(st, cfg)
    assert it.intent.start_time == "20:00"
    assert it.intent.end_time == "21:00"


# --- morning_title_guard (row 41 family) ------------------------------------

def test_shacharit_is_a_morning_event(cfg):
    it = _item("create_event", _event_intent(
        title="Shacharit", start_time="18:30", end_time="19:30"))
    st = _state("Shacharit at 6:30", [it])
    validate.run_objects(st, cfg)
    assert it.intent.start_time == "06:30"


# --- bare_hour_pm ------------------------------------------------------------

def test_bare_evening_hour_reads_pm(cfg):
    it = _item("create_event", _event_intent(
        title="Kems", date="2026-09-10", start_time="04:00"))
    st = _state("Kems tomorrow at 4", [it])
    validate.run_objects(st, cfg)
    assert it.intent.start_time == "16:00"


def test_explicit_am_is_left_alone(cfg):
    it = _item("create_event", _event_intent(
        title="gym", date="2026-09-10", start_time="07:00"))
    st = _state("book gym tomorrow at 7am", [it])
    validate.run_objects(st, cfg)
    assert it.intent.start_time == "07:00"


# --- junk_event_drop ---------------------------------------------------------

def test_generic_event_beside_real_todos_is_dropped(cfg):
    ev = _item("create_event", _event_intent(title="reminder"), id="item_1")
    td = _item("create_todo", SimpleNamespace(title="buy milk", due_date=None),
               id="item_2", kind="task")
    st = _state("remind me to buy milk", [ev, td])
    validate.run_objects(st, cfg)
    assert ev.intent is None                 # dropped as parser noise
    assert td.intent is not None


# --- max_duration_cap (engine-built events only, config: engine.max_event_hours) --

def test_a_construction_over_the_cap_is_clipped_from_the_end(cfg):
    # The speaker said only the start; the long end is the ENGINE's (a model's
    # guess), which is what the cap is for (DEVQA Q54).
    it = _item("create_event", _event_intent(
        title="offsite", date="2026-09-10", start_time="09:00", end_time="20:00"),
        text="book offsite tomorrow at 9am")
    st = _state("book offsite tomorrow at 9am", [it])
    validate.run_objects(st, cfg)
    assert it.intent.start_time == "09:00"     # the start the speaker gave stays
    assert it.intent.end_time == "13:00"       # clipped to the default 4-hour cap
    assert "max_duration_cap" in _rules_applied(st)


def test_an_end_the_speaker_stated_is_not_clipped(cfg):
    """DEVQA Q54 (Gil, 2026-09-26): up to four hours "unless the user
    purposefully states more than that" — a range, an end clock, a length."""
    for said, end in [("put physical therapy on my calendar tomorrow from 9 to 2:30", "14:30"),
                      ("offsite tomorrow at 9am until 8pm", "20:00"),
                      ("offsite tomorrow at 9am for six hours", "15:00")]:
        it = _item("create_event", _event_intent(
            title="x", date="2026-09-10", start_time="09:00", end_time=end), text=said)
        st = _state(said, [it])
        validate.run_objects(st, cfg)
        assert it.intent.end_time == end, said
        assert "max_duration_cap" not in _rules_applied(st), said


def test_a_construction_at_or_under_the_cap_is_left_alone(cfg):
    it = _item("create_event", _event_intent(
        title="workshop", date="2026-09-10", start_time="09:00", end_time="12:00"))
    st = _state("book workshop tomorrow 9 to 12", [it])
    validate.run_objects(st, cfg)
    assert it.intent.end_time == "12:00"
    assert "max_duration_cap" not in _rules_applied(st)


def test_the_cap_is_configurable(cfg):
    cfg.engine.max_event_hours = 2.0
    it = _item("create_event", _event_intent(
        title="offsite", date="2026-09-10", start_time="09:00", end_time="13:00"))
    it.text = "book offsite tomorrow at 9am"
    st = _state("book offsite tomorrow at 9am", [it])
    validate.run_objects(st, cfg)
    assert it.intent.end_time == "11:00"


def test_an_unresolved_end_before_start_is_not_this_rules_to_fix(cfg):
    # end <= start is a wraparound `end_after_start` (checks.py) left flagged,
    # not a long construction — clipping it would be a guess, not a fix.
    it = _item("create_event", _event_intent(
        title="party", date="2026-09-10", start_time="23:00", end_time="01:00"))
    st = _state("party tomorrow at 11pm until 1am", [it])
    validate.run_objects(st, cfg)
    assert "max_duration_cap" not in _rules_applied(st)


def test_an_all_day_event_is_not_clipped(cfg):
    """00:00-23:59 is the whole-day block, not a 24-hour construction: it was
    clipped to 00:00-04:00 on every fast-path "all day" (2026-09-26)."""
    it = _item("create_event", _event_intent(
        title="moving day", date="2026-09-10", start_time="00:00", end_time="23:59"))
    st = _state("block out tomorrow for moving day, all day", [it])
    validate.run_objects(st, cfg)
    assert (it.intent.start_time, it.intent.end_time) == ("00:00", "23:59")
    assert "max_duration_cap" not in _rules_applied(st)


# --- quiet_hours_flag (engine-built events only, config: engine.quiet_hours_start/_end) --

def test_a_start_time_inside_quiet_hours_is_flagged_not_changed(cfg):
    it = _item("create_event", _event_intent(
        title="flight", date="2026-09-10", start_time="05:00", end_time="06:00"))
    st = _state("book flight tomorrow at 5am", [it])
    validate.run_objects(st, cfg)
    assert it.intent.start_time == "05:00"    # a flag, never a clip
    assert it.intent.end_time == "06:00"
    assert "flag:quiet_hours" in _rules_applied(st)
    assert any(f.startswith("quiet_hours:") for f in it.slots["flags"])


def test_a_time_outside_quiet_hours_is_not_flagged(cfg):
    """FAILED ONE DAY IN SEVEN until 2026-09-18, and not for its own reason.

    `run_objects` re-resolves the date from the item's own WORDS, so the
    hard-coded `date=` above is overwritten by whatever "tomorrow" means when the
    suite runs. On a Friday that is Shabbat, the observance rule adds a flag, and
    this test asserted `"flags" not in it.slots` — so a test about QUIET HOURS
    went red over an observance flag that was entirely correct.

    Frozen to a Wednesday: "tomorrow" is then a Thursday whatever the real date,
    and the strong assertion (nothing flagged at all) can stay.
    """
    from freezegun import freeze_time
    with freeze_time("2026-09-09"):              # a Wednesday
        it = _item("create_event", _event_intent(
            title="gym", date="2026-09-10", start_time="09:00", end_time="10:00"))
        st = _state("book gym tomorrow at 9", [it])
        validate.run_objects(st, cfg)
    assert "flag:quiet_hours" not in _rules_applied(st)
    assert "flags" not in it.slots


def test_only_the_endpoint_that_falls_in_the_window_is_named(cfg):
    # 22:00-23:30: the start is a normal evening hour, only the end dips into
    # the default 23:00-06:00 window.
    it = _item("create_event", _event_intent(
        title="party", date="2026-09-10", start_time="22:00", end_time="23:30"))
    st = _state("party tomorrow 10pm to 11:30pm", [it])
    validate.run_objects(st, cfg)
    reason = next(f for f in it.slots["flags"] if f.startswith("quiet_hours:"))
    assert "end" in reason and "start" not in reason


def test_the_window_boundary_is_start_inclusive_end_exclusive(cfg):
    it = _item("create_event", _event_intent(
        title="checkin", date="2026-09-10", start_time="23:00", end_time="23:59"))
    st = _state("checkin tomorrow at exactly 11pm", [it])
    validate.run_objects(st, cfg)
    assert "flag:quiet_hours" in _rules_applied(st)     # 23:00 is inside (start of window)


def test_the_quiet_hours_window_is_configurable(cfg):
    cfg.engine.quiet_hours_start = "12:00"
    cfg.engine.quiet_hours_end = "13:00"
    it = _item("create_event", _event_intent(
        title="lunch", date="2026-09-10", start_time="12:30", end_time="13:00"))
    st = _state("book lunch tomorrow at 12:30", [it])
    validate.run_objects(st, cfg)
    assert "flag:quiet_hours" in _rules_applied(st)


def test_a_zero_width_window_never_flags(cfg):
    cfg.engine.quiet_hours_start = "23:00"
    cfg.engine.quiet_hours_end = "23:00"
    it = _item("create_event", _event_intent(
        title="party", date="2026-09-10", start_time="23:00", end_time="23:59"))
    st = _state("party tomorrow at 11pm", [it])
    validate.run_objects(st, cfg)
    assert "flag:quiet_hours" not in _rules_applied(st)


def test_update_event_is_never_flagged_by_quiet_hours(cfg):
    # Only create_event is wired to this rule (object_rules.py's own scope,
    # matching every other engine-only rule here) — an update landing at 3am
    # is the speaker moving their OWN existing event, not a new construction.
    it = _item("update_event", _event_intent(
        title="dentist", match_title="dentist", start_time="03:00", end_time="04:00"),
        kind="event")
    st = _state("move dentist to 3am", [it])
    validate.run_objects(st, cfg)
    assert "flag:quiet_hours" not in _rules_applied(st)


# --- due_date_pin ------------------------------------------------------------

def test_due_next_monday_is_deterministic(cfg):
    it = _item("create_todo", SimpleNamespace(title="pay rent", due_date="2026-01-01"),
               kind="task")
    st = _state("pay rent due next monday", [it])
    validate.run_objects(st, cfg)
    got = dt.date.fromisoformat(it.intent.due_date)
    assert got.weekday() == 0 and got > dt.date.today()


# --- cadence_round_and_announce (rows 53/64 family) --------------------------

def test_unsupported_cadence_is_announced_not_silent(cfg):
    it = _item("create_event", _event_intent(
        title="pilates", date="2026-09-08", recurrence="weekly"))
    st = _state("pilates every other tuesday at 6pm", [it])
    validate.run_objects(st, cfg)
    assert any("every other week" in m for m in st.messages)


# --- observance gate (engine rule — AI-created events only) ------------------

def _next_saturday() -> dt.date:
    d = dt.date.today() + dt.timedelta(days=1)
    while d.weekday() != 5:
        d += dt.timedelta(days=1)
    return d


def test_shabbat_meal_is_allowed(cfg):
    it = _item("create_event", _event_intent(
        title="Shabbat lunch", date=_next_saturday().isoformat(), start_time="12:00"))
    st = _state("shabbat lunch", [it])
    validate.run_objects(st, cfg)
    assert it.blocked is None


def test_shabbat_davening_is_allowed(cfg):
    it = _item("create_event", _event_intent(
        title="Shacharit at shul", date=_next_saturday().isoformat(), start_time="08:30"))
    st = _state("shacharit", [it])
    validate.run_objects(st, cfg)
    assert it.blocked is None


def test_shabbat_gym_is_flagged_with_a_reason(cfg):
    """FLAGGED, not refused (Gil, 2026-09-08).

    A blocked item is a command that silently did nothing; a flagged one is
    committed with a note the speaker can see and act on. What must NOT change is
    that the reason names Shabbat — the point was never to be quiet about it.
    """
    # ON A WEEKDAY (2026-09-26): said on a Saturday, "saturday" resolves from
    # the words to TODAY, and the passed-clock rule then moves the gym to
    # Sunday — this test failed every Saturday. Pinned to a Wednesday.
    from freezegun import freeze_time
    with freeze_time("2026-09-23 08:00"):
        it = _item("create_event", _event_intent(
            title="gym session", date=_next_saturday().isoformat(), start_time="10:00"))
        st = _state("gym on saturday morning", [it])
        validate.run_objects(st, cfg)
    assert it.blocked is None, "a flag must not block the item"
    flags = (it.slots or {}).get("flags") or []
    assert any("Shabbat" in f for f in flags), flags
    assert any(f.rule == "flag:observance" for f in st.fixes)


def test_motzei_shabbat_is_fine(cfg):
    it = _item("create_event", _event_intent(
        title="movie night", date=_next_saturday().isoformat(), start_time="22:30"))
    st = _state("movie saturday night", [it])
    validate.run_objects(st, cfg)
    assert it.blocked is None


def test_a_series_is_left_to_db_level_skipping(cfg):
    it = _item("create_event", _event_intent(
        title="gym", date=_next_saturday().isoformat(), start_time="10:00",
        recurrence="weekly"))
    st = _state("gym every saturday", [it])
    validate.run_objects(st, cfg)
    assert it.blocked is None


# --- move_time_fill (run 9: "updated successfully" while changing nothing) ---

def _upd_intent(**kw):
    base = dict(match_title="meeting", match_date=None, match_start_time=None,
                new_title=None, new_date=None, new_start_time=None)
    base.update(kw)
    return SimpleNamespace(**base)


def test_move_time_fill_takes_the_other_spoken_time(cfg):
    it = _item("update_event", _upd_intent(match_start_time="13:00"))
    st = _state("move my 1pm meeting tomorrow to 3pm", [it])
    validate.run_objects(st, cfg)
    assert it.intent.new_start_time == "15:00"
    assert "move_time_fill" in [f.rule for f in st.fixes]


def test_move_time_fill_is_minute_aware(cfg):
    """"from 9:30 to 9" — same hour, different minutes — must fill 09:00."""
    it = _item("update_event", _upd_intent(match_start_time="09:30"))
    st = _state("meeting with Guri moved from 9:30 to 9 on wednesday", [it])
    validate.run_objects(st, cfg)
    assert it.intent.new_start_time == "09:00"


def test_move_time_fill_reads_from_to_over_the_model(cfg):
    """Run 10: the parser filed "from 9:30" as the DESTINATION. The explicit
    from/to words override whatever the model filled, both sides."""
    it = _item("update_event", _upd_intent(new_date="2026-09-09",
                                           new_start_time="09:30"))
    st = _state("meeting with Guri moved from 9:30 to 9 on wednesday", [it])
    validate.run_objects(st, cfg)
    assert it.intent.match_start_time == "09:30"
    assert it.intent.new_start_time == "09:00"


def test_move_time_fill_to_phrase_beats_a_wrong_fill(cfg):
    it = _item("update_event", _upd_intent(match_start_time="13:00",
                                           new_start_time="16:00"))
    st = _state("move my 1pm meeting to 3pm", [it])
    validate.run_objects(st, cfg)
    assert it.intent.new_start_time == "15:00"   # the spoken "to 3pm" wins


def test_move_time_fill_sets_the_match_from_the_other_time(cfg):
    it = _item("update_event", _upd_intent())
    st = _state("move my 1pm meeting tomorrow to 3pm", [it])
    validate.run_objects(st, cfg)
    assert it.intent.match_start_time == "13:00"
    assert it.intent.new_start_time == "15:00"


# --- guards from the real-utterance triage (2026-09-03) ----------------------

def test_a_remove_instruction_becomes_the_delete_it_says(cfg):
    it = _item("create_todo", SimpleNamespace(title="remove table from furniture",
                                              due_date=None), kind="task")
    st = _state("remove 'table' from furniture", [it])
    validate.run_objects(st, cfg)
    assert it.action == "delete_todo"
    assert it.intent.match_title == "table"
    assert "create_from_remove_guard" in [f.rule for f in st.fixes]


def test_a_create_frame_keeps_a_remove_verb_in_the_title(cfg):
    """Cycle 45 (2026-09-22): "remind me to cancel the subscription" is a to-do
    called 'cancel the subscription'. The guard above turned it into a DELETE
    of 'the subscription' because it read the title and never the frame."""
    for words in ("remind me to cancel the subscription",
                  "hey remind me to cancel the subscription",
                  "add cancel the subscription to my list",
                  "set a reminder to delete old photos"):
        title = words.split(" to ", 1)[-1].replace(" to my list", "") if not words.startswith("add") \
            else "cancel the subscription"
        it = _item("create_todo", SimpleNamespace(title=title, titles=[title], due_date=None),
                   kind="task", text=words)
        st = _state(words, [it])
        validate.run_objects(st, cfg)
        assert it.action == "create_todo", (words, it.action)
        assert "create_from_remove_guard" not in _rules_applied(st), words


def test_a_question_item_never_creates(cfg):
    q = _item("query_schedule", SimpleNamespace(), id="item_1-1", kind="review",
              text="On the day project one is due, does my daughter have a recital?")
    junk = _item("create_todo", SimpleNamespace(title="project one", due_date=None),
                 id="item_1-2", kind="task",
                 text="On the day project one is due, does my daughter have a recital?")
    st = _state("On the day project one is due, does my daughter have a recital?",
                [q, junk])
    validate.run_objects(st, cfg)
    assert junk.intent is None
    assert q.intent is not None


def test_a_booking_next_to_a_question_survives(cfg):
    ev = _item("create_event", _event_intent(title="gym", date="2026-09-08",
                                             start_time="07:00"),
               id="item_1", text="book gym tuesday at 7am")
    q = _item("query_schedule", SimpleNamespace(), id="item_2", kind="review",
              text="what do I have on friday?")
    st = _state("book gym tuesday at 7am and what do I have on friday?", [ev, q])
    validate.run_objects(st, cfg)
    assert ev.intent is not None


def test_from_less_removes_become_deletes(cfg):
    it = _item("create_todo", SimpleNamespace(title="get rid of this list",
                                              due_date=None), kind="task")
    st = _state("get rid of this list", [it])
    validate.run_objects(st, cfg)
    assert it.action == "delete_todo"


def test_a_misheard_erase_still_guards(cfg):
    it = _item("create_event", _event_intent(title="earse the next birthday event"))
    st = _state("Please earse the next birthday event", [it])
    validate.run_objects(st, cfg)
    assert it.action == "delete_todo" or it.intent is None


def test_an_imperative_query_creates_nothing(cfg):
    it = _item("create_event", _event_intent(title="Reminder: meeting"),
               text="give me the reminders")
    st = _state("give me the reminders", [it])
    validate.run_objects(st, cfg)
    assert it.intent is None


def test_open_a_new_list_is_not_a_query(cfg):
    it = _item("create_todo", SimpleNamespace(title="new list", due_date=None),
               kind="task", text="Open up a new list")
    st = _state("Open up a new list", [it])
    validate.run_objects(st, cfg)
    assert it.intent is not None


def test_stray_quotes_are_shed_before_parsing(cfg, monkeypatch):
    monkeypatch.setattr(engine_llm, "call_json",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no LLM")))
    st = _state("x", [Item(id="item_1", kind="event", text="add 'christmas' to calendar")])
    validate.run(st, cfg)
    assert st.items[0].text == "add christmas to calendar"


def test_a_value_fix_names_the_field_not_the_whole_command():
    """The note lands in the review panel, so it is written for a reader.

    It used to be `f"{item.text!r}: {said or spoken!r}"` — and on the fast path
    `item.text` IS the whole transcript, so every fix repeated the entire
    command TWICE. Two of them filled the card with a wall of quoted text, which
    is what a screenshot of the real panel showed. `before → after` already
    carries the values; what the reader cannot otherwise see is which field
    moved.
    """
    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.engine import load_config
    from assistant.engine.decompose_validate import stage as _dv
    from assistant.engine.state import EngineState, Item

    text = "book gym tomorrow at 7 and remind me to buy milk"
    st = EngineState(raw_text=text, text=text)
    it = Item(id="item_1", kind="event", text=text,
              action="create_event",
              intent=CalendarIntent(title="gym", date="2026-09-11",
                                    start_time="19:00", end_time="20:00"))
    st.items = [it]
    _dv.run_objects(st, load_config())

    notes = [f.note for f in st.fixes if f.rule == "resolve_from_own_words"]
    for n in notes:
        assert text not in n, f"the note repeats the whole command: {n!r}"
        assert len(n) < 24, f"a note this long is a wall, not a label: {n!r}"


def test_a_new_list_goes_to_general_on_the_deep_path_too():
    """Gil, 2026-09-20 (DEVQA Q33): a new list is a to-do in GENERAL. The
    fast path reads it off its own frame; the deep path takes the list name
    from the model, which answers "today" — so "Make a new list of dog
    breeds" landed on Today whenever the command was compound enough to go
    deep, and the ruling held on one track only."""
    from freezegun import freeze_time

    import assistant.engine as engine
    from assistant.engine.state import EngineState
    from assistant.intent import rule_parser as RP

    RP._ensure_nlp(); RP._ensure_dt()
    cfg = engine.load_config()
    with freeze_time("2026-09-09 10:00:00"):
        st = EngineState(raw_text="Make a new list of dog breeds. Also, Create a new list, please",
                         text="Make a new list of dog breeds. Also, Create a new list, please")
        engine.Engine().parse(st, cfg)
        lists = [getattr(i.intent, "list_name", None) for i in st.items
                 if i.intent is not None and i.action == "create_todo"]
        assert lists and all(v == "general" for v in lists), lists
        # an item FOR an existing list is not the making of one — and with no
        # day said it is General (DEVQA Q95), not Today
        st2 = EngineState(raw_text="add milk to my list", text="add milk to my list")
        engine.Engine().parse(st2, cfg)
        assert [getattr(i.intent, "list_name", None) for i in st2.items
                if i.intent is not None] == ["general"]


# --- which list a to-do goes on (DEVQA Q95) ------------------------------------

def _todo_lists(text):
    """(list, due) per to-do, through whichever track the product takes."""
    import assistant.engine as engine
    from assistant.engine.fastrule import fast_track
    cfg = engine.load_config()
    st = EngineState(raw_text=text, text=text)
    if fast_track.fast_propose(st, cfg):
        validate.run_objects(st, cfg)
    else:
        st = EngineState(raw_text=text, text=text)
        engine.Engine().parse(st, cfg)
    return [(i.intent.list_name, i.intent.due_date or None) for i in st.items
            if i.intent is not None and i.action == "create_todo"]


@pytest.mark.parametrize("text,want", [
    # no day said: General, and not due today either — the date floor was
    # stamping today on every to-do, which is what put them all on Today
    ("buy a new charger", [("general", None)]),
    ("renew the passport", [("general", None)]),
    ("add milk to my list", [("general", None)]),
    ("add bread to the general list", [("general", None)]),
    # today said, or due today: Today
    ("buy milk today", [("today", "2026-10-25")]),
    ("water the plants tonight", [("today", "2026-10-25")]),
    # a later day is General, and keeps its day
    ("pay rent on friday", [("general", "2026-10-30")]),
    # each to-do by its own words, not its neighbour's
    ("buy milk today and renew the passport",
     [("today", "2026-10-25"), ("general", None)]),
])
def test_a_todo_is_general_unless_it_is_for_today(text, want):
    """Gil, 2026-10-25: assistant-made to-dos "should always be general unless
    explicitly said for today or tied to a task which is today"."""
    from freezegun import freeze_time

    from assistant.intent import rule_parser as RP
    RP._ensure_nlp(); RP._ensure_dt()
    with freeze_time("2026-10-25 10:00:00"):
        assert _todo_lists(text) == want


# --- a list NAMED by voice goes there (Gil, 2026-12-06) -----------------------

_MINE = [("today", "Today"), ("general", "General"), ("ideas", "Ideas"), ("movies", "Movies"),
         ("reading_list", "Reading list"), ("groceries", "Groceries")]


@pytest.mark.parametrize("text,want", [
    ("add try pottery to my ideas", ("ideas", "to my ideas")),
    ("put pottery on the ideas list", ("ideas", "on the ideas list")),
    ("put Dune on my reading list", ("reading_list", "on my reading list")),
    ("add milk to the grocery list", ("groceries", "to the grocery list")),
    ("add v8 to my groceries, and then call mom", ("groceries", "to my groceries")),
    ("what's on my movies list", ("movies", "on my movies list")),
    # the bare word is not the list: going to the movies is not the Movies list
    ("remind me to go to the movies on friday", None),
    ("add watch dune to movies", None),
    ("buy ideas for the party", None),
    ("add milk to my list", None),
    ("send my reading list to Dan by email", None),
    # read out by name, only with the word "list" (2026-12-20)
    ("show me my reading list", ("reading_list", "show me my reading list")),
    ("read the groceries list", ("groceries", "read the groceries list")),
    ("check my groceries", None),
])
def test_a_list_is_named_only_with_list_words(text, want):
    from assistant.intent.rule_parser import named_list
    got = named_list(text, _MINE)
    assert (got if got is None else (got[0], got[1].lower())) == want


def test_today_and_general_keep_their_own_rule_unless_renamed():
    from assistant.intent import rule_parser as RP
    today = dt.date(2026, 10, 25)
    orig = RP.known_lists
    try:
        RP.known_lists = lambda: _MINE
        # Q95: a day said still decides these two, so "today's list" for tomorrow is General
        assert RP.todo_list_for("add read the paper to today's list", "2026-10-26", today) == "general"
        assert RP.todo_list_for("add try pottery to my ideas", "2026-10-26", today) == "ideas"
        RP.known_lists = lambda: [("today", "Today"), ("general", "Later")]
        assert RP.todo_list_for("put taxes on my later list", None, today) == "general"
    finally:
        RP.known_lists = orig
    assert RP.strip_list_words("try pottery to my ideas", "to my ideas") == "try pottery"
    assert RP.strip_list_words("to my ideas", "to my ideas") == "to my ideas"


@pytest.mark.parametrize("text,want", [
    ("add try pottery to my ideas", [("ideas", ["try pottery"])]),
    ("add learn guitar to my ideas list", [("ideas", ["learn guitar"])]),
    ("add milk to the groceries list", [("groceries", ["milk"])]),
    # no list named: Q95 as before, even with lists of one's own
    ("remind me to go to the movies on friday", [("general", ["go to the movies"])]),
    # 2026-12-20, model off: these three were an EVENT — a capital read as a
    # name ("Dune"), and a person named inside the to-do ("call mom")
    ("put Dune on my reading list", [("reading_list", ["dune"])]),
    ("put try pottery on my ideas list", [("ideas", ["try pottery"])]),
    ("put call mom on my ideas list", [("ideas", ["call mom"])]),
])
def test_a_named_list_is_where_the_todo_goes_on_both_tracks(text, want, fresh_calendar):
    from assistant.db import get_db
    for label in ("Movies", "Groceries", "Reading list"):
        get_db().create_todo_list(label)
    st = _read_both_tracks(text)
    got = [(i.intent.list_name, i.intent.titles) for i in st.items
           if i.intent is not None and i.action == "create_todo"]
    assert got == want


def _read_both_tracks(text):
    """The product's order: the fast track first, the deep chain when it
    declines; the model off (conftest). Warmed before the clock is frozen:
    pydantic.v1 cannot subclass freezegun's `date` on a first import."""
    from freezegun import freeze_time

    import assistant.engine as engine
    from assistant.engine.fastrule import fast_track
    from assistant.intent import rule_parser as RP
    RP._ensure_nlp(); RP._ensure_dt()
    cfg = engine.load_config()
    fast_track.fast_propose(EngineState(raw_text="buy milk", text="buy milk"), cfg)
    with freeze_time("2026-10-25 10:00:00"):
        st = EngineState(raw_text=text, text=text)
        if fast_track.fast_propose(st, cfg):
            validate.run_objects(st, cfg)
        else:
            st = EngineState(raw_text=text, text=text)
            engine.Engine().parse(st, cfg)
    return st


@pytest.mark.parametrize("text,want", [
    # 2026-12-20: with the model off all of these read the CALENDAR
    ("what's on my ideas list", "ideas"),
    ("what is on my reading list", "reading_list"),
    ("show me my ideas list", "ideas"),
    ("read my reading list", "reading_list"),
    ("what's on my general list", "general"),
    ("what's on my to-do list", "all"),
])
def test_a_question_about_a_named_list_reads_that_list(text, want, fresh_calendar):
    from assistant.db import get_db
    get_db().create_todo_list("Reading list")
    st = _read_both_tracks(text)
    assert [(i.action, i.intent.list_name) for i in st.items if i.intent is not None] \
        == [("query_todos", want)]


@pytest.mark.parametrize("text,named", [
    ("move call the bank to my ideas list", True),       # a to-do moving, not an event
    ("put call mom on my ideas list", True),             # above the encounter (Q47)
    ("what's on my to-do list", True),                   # was a calendar review
    ("show me my day", False),
    ("check my groceries", False),                       # "my <label>" alone is not read out
    ("send my reading list to Dan by email", False),
    ("go to the movies on friday", False),
])
def test_the_kind_reader_names_a_todo_list_only_when_one_is_named(text, named, fresh_calendar):
    from assistant.db import get_db
    from assistant.engine.segmentation.fastseg.kind import kind_of_path
    for label in ("Reading list", "Groceries", "Movies"):
        get_db().create_todo_list(label)
    kind, path = kind_of_path(text)
    assert (path == "todo_destination") is named
    if named:
        assert kind == "task"


def test_the_reply_names_the_list_it_went_on(fresh_calendar):
    from assistant.actions.todo.action import CreateTodoAction
    from assistant.actions.todo.intent import CreateTodoIntent
    from assistant.db import get_db
    get_db().create_todo_list("Reading list")
    said = CreateTodoAction().execute(CreateTodoIntent(titles=["Dune"], list_name="reading_list"), load_config())
    assert "to Reading list" in said
    assert get_db().get_todos(list_name="reading_list")[0]["title"] == "Dune"
    said = CreateTodoAction().execute(CreateTodoIntent(titles=["Kite"], list_name="no_such_list"), load_config())
    assert "to General" in said


def test_the_list_rule_reads_the_due_day_first():
    from assistant.intent.rule_parser import todo_list_for
    today = dt.date(2026, 10, 25)
    assert todo_list_for("read today's paper", "2026-10-26", today) == "general"
    assert todo_list_for("finish the report", "2026-10-24", today) == "today"   # overdue
    assert todo_list_for("do laundry later today", None, today) == "today"
    assert todo_list_for("do laundry later", None, today) == "general"
    assert todo_list_for("someday learn piano today", None, today) == "general"


# --- series default end (DEVQA Q57) -------------------------------------------

def test_a_series_with_no_end_gets_the_cadence_default(cfg):
    """Gil, 2026-09-26: daily 2 weeks, weekly 8 weeks, monthly 12 months,
    yearly 10 years — the number is how many times it happens.

    Dates are relative to TODAY: this pinned 2026-09-28 and went red the day
    it became the past (CI's UTC clock got there first), because a past start
    is moved forward before the default end is counted from it."""
    import datetime as _d
    s = _d.date.today() + _d.timedelta(days=7)
    while s.day > 28:                                  # a month end would clamp
        s += _d.timedelta(days=1)
    day = _d.timedelta(days=1)
    rows = [("daily", s, s + 13 * day), ("weekly", s, s + 55 * day),
            ("monthly", s, s.replace(year=s.year + 1) - day),
            ("yearly", s, s.replace(year=s.year + 10) - day)]
    for cadence, start, until in [(c, a.isoformat(), b.isoformat()) for c, a, b in rows]:
        it = _item("create_event", _event_intent(
            title="gym", date=start, start_time="07:00", end_time="08:00", recurrence=cadence),
            text="gym")
        st = _state("gym", [it])
        validate.run_objects(st, cfg)
        assert it.intent.recur_until == until, cadence
        assert it.intent.series_end_defaulted is True
        assert "series_default_end" in _rules_applied(st)


def test_a_stated_series_end_wins(cfg):
    from freezegun import freeze_time
    it = _item("create_event", _event_intent(
        title="gym", date="2026-09-28", start_time="07:00", end_time="08:00",
        recurrence="weekly", recur_until="2026-10-31"), text="gym every monday through october 31")
    st = _state("gym every monday through october 31", [it])
    # Said on the day before the series starts. Unfrozen, this went red on
    # 2026-11-01: "october 31" is then next year's, read against the real today.
    with freeze_time("2026-09-27"):
        validate.run_objects(st, cfg)
    assert it.intent.recur_until == "2026-10-31"
    assert "series_default_end" not in _rules_applied(st)


def test_the_judge_does_not_call_a_default_end_invented():
    from types import SimpleNamespace

    from assistant.engine.llmjudge.render import _is_derived_end
    assert _is_derived_end("recur_until", SimpleNamespace(series_end_defaulted=True))
    assert not _is_derived_end("recur_until", SimpleNamespace(series_end_defaulted=False))
