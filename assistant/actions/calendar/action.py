"""Calendar voice actions — create, update, and delete events."""

import datetime as _dt_module
import re as _re
from typing import ClassVar

from assistant import clock as _clock  # the moment the command was SAID
from assistant.actions import register
from assistant.actions.base import BaseAction, BaseIntent
from assistant.actions.calendar.intent import CalendarIntent, DeleteEventIntent, QueryScheduleIntent, UpdateEventIntent
from assistant.common.naming import did_you_mean, for_another, mostly_named, says
from assistant.db.series import cadence_words
from assistant.exceptions import TargetNotFound
from assistant.intent.context import context_memory


def _fmt_date(date_str: str) -> str:
    """Format 'YYYY-MM-DD' as 'Monday, Apr 14, 2026'."""
    try:
        d = _dt_module.date.fromisoformat(date_str)
        return d.strftime("%A, %b %-d, %Y")
    except (ValueError, TypeError):
        return date_str

# Anaphoric pronouns that trigger the memory fallback
_ANAPHORS = {"it", "that", "this", "this event", "that event", "the last one", "the last event", "the event"}

# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

@register
class CreateEventAction(BaseAction):
    action_name: ClassVar[str] = "create_event"
    description: ClassVar[str] = (
        "Schedule or add a new event to the calendar. Triggers on phrases like "
        "'schedule a meeting', 'add an event', 'remind me to', 'set up a call'."
    )
    intent_model: ClassVar[type[BaseIntent]] = CalendarIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short, clear title of the event."},
            "date": {"type": "string", "description": "ISO 8601 date, e.g. YYYY-MM-DD."},
            "start_time": {"type": "string", "description": "24-hour HH:MM formatted start time."},
            "end_time": {"type": "string", "description": "24-hour HH:MM formatted end time."},
            "attendees": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of names or emails attending.",
            },
            "location": {"type": "string", "description": "Meeting link, room, or location address."},
            "description": {"type": "string", "description": "Detailed notes or agenda."},
            "recurrence": {"type": "string", "description": "Optional: 'daily', 'weekly', 'monthly', or 'yearly'"},
            "recur_until": {"type": "string", "description": "Optional: ISO 8601 end date for recurrence"},
        },
        "required": ["title"],
    }

    def execute(self, intent: CalendarIntent, _config) -> str:  # type: ignore[override]
        """
        Save the event to the local SQLite database.
        """
        from assistant.db import get_db
        db = get_db()

        # NO COLOUR IS PASSED, and that is the point: a spoken command never
        # carries a colour choice, so claiming one suppresses the category
        # colour. This used to pass `styles.BLUE`, which stopped meaning "the
        # default blue" when the accent became configurable and started meaning
        # "the user picked amber" — every voice-created event then came out the
        # same colour whatever its category (2026-09-10).
        #
        # The SAME event already there is not booked again (Gil, 2026-09-28:
        # one queued command, four identical series). Said so in the reply,
        # and "it" still means that event, so "move it" works next.
        dup = db.find_duplicate_event(intent.title, intent.date, intent.start_time,
                                      getattr(intent, "recurrence", None) or "")
        if dup is not None:
            context_memory.update_event(dup["id"], dup["title"], dup["date"])
            what = f"'{dup['title']}' is already on your calendar"
            when = (f"every {'day' if dup['recurrence'] == 'daily' else dup['recurrence'].removesuffix('ly')}"
                    f" from {_fmt_date(dup['date'])}" if dup.get("recurrence")
                    else f"on {_fmt_date(dup['date'])} at {_fmt_time(dup['start_time'])}")
            return f"{what} {when} — I didn't add it again."
        # The title is stored as words: its icons (TASKS 51,
        # `label/title_icons`) are drawn by the views, never written in.
        event_id = db.create_event(intent)

        context_memory.update_event(event_id, intent.title, intent.date)

        if intent.several_days:
            return f"Created event '{intent.title}', all day from {_fmt_date(intent.date)} to {_fmt_date(intent.recur_until)}."
        if intent.recurrence:
            kind = f"Created recurring {intent.recurrence} event '{intent.title}'"
            if intent.recur_every > 1 or len(intent.recur_days) > 1:
                kind = f"Created event '{intent.title}' {cadence_words(intent.recurrence, intent.recur_every, intent.recur_days)},"
            reply = (f"{kind} starting on {_fmt_date(intent.date)}")
            if intent.recur_until:
                reply += f", until {_fmt_date(intent.recur_until)}"
                if getattr(intent, "series_end_defaulted", False):
                    # DEVQA Q57: a default end is announced, never silent
                    reply += " — the default end; say \"until …\" to change it"
            reply += "."
            if _files_linked_todo(intent):
                # DEVQA Q61: ONE to-do for the series, on its first date; the
                # database rolls it to the next date each time it is ticked.
                db.create_linked_todo(event_id)
                reply += " The next one is on your to-do list, and moves on when you tick it."
            return reply
        hours = ("all day" if (intent.start_time, intent.end_time) == ("00:00", "23:59")
                 else f"from {_fmt_time(intent.start_time)} to {_fmt_time(intent.end_time)}")
        reply = f"Created event '{intent.title}' on {_fmt_date(intent.date)} {hours}."
        if _files_linked_todo(intent):
            db.create_linked_todo(event_id)
            reply += " Also on your to-do list, linked to it."
        return reply


def _files_linked_todo(intent: CalendarIntent) -> bool:
    """File the linked to-do the ENGINE decided on (`linked_todo`). The
    decision — a call to a role (Q50), a to-do chained into a sequence (Q51),
    a to-do that repeats (Q61) — is decompose_validate's
    (`stage._files_linked_todo`); the executor does not re-read the title to
    make it a second time."""
    return bool(getattr(intent, "linked_todo", False))


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------

@register
class UpdateEventAction(BaseAction):
    action_name: ClassVar[str] = "update_event"
    description: ClassVar[str] = (
        "Modify an existing calendar event. Triggers on phrases like "
        "'move my meeting', 'reschedule', 'change the time of', 'rename', "
        "'update my appointment', 'shift the standup', 'extend the 2pm event to 4pm', "
        "'lengthen my meeting', 'shorten the appointment', 'stretch the call to 3pm'. "
        "If modifying the last interacted event, title may be 'it'. "
        "EXTEND/LENGTHEN/SHORTEN: 'to Xpm' means new_end_time, NOT new_start_time. "
        "Identify the event with match_start_time when no title is given (e.g. 'extend the 1pm event')."
    )
    intent_model: ClassVar[type[BaseIntent]] = UpdateEventIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "match_title": {"type": "string", "description": "The event's actual name words only (e.g. 'dentist', 'standup', 'team sync'). Omit generic words ('event', 'meeting', 'appointment') and NEVER include dates, days, or times here. If the user says 'the event at 1pm on Sunday', leave this empty and use match_date/match_start_time instead. Use 'it' to refer to the last created/modified event."},
            "match_date": {"type": "string", "description": "ISO 8601 date of the event. Always provide when the user mentions a specific day or date — this is the primary way to locate the event."},
            "match_start_time": {"type": "string", "description": "24-hour HH:MM start time. Always provide when the user identifies the event by time (e.g. 'the 1pm event', 'event starting at 2'). Combined with match_date, this uniquely locates the event without needing a title."},
            "new_title": {"type": "string", "description": "Replacement title. Omit if unchanged."},
            "new_date": {"type": "string", "description": "New ISO 8601 date. Omit if unchanged."},
            "new_start_time": {"type": "string", "description": "New start time HH:MM. Omit if unchanged. For move/reschedule only — NOT for extend/shorten."},
            "new_end_time": {"type": "string", "description": "New end time HH:MM. For extend/lengthen/shorten, 'to Xpm' always sets this. Duration is preserved automatically when only new_start_time changes."},
            "new_location": {"type": "string", "description": "New location. Omit if unchanged."},
            "new_description": {"type": "string", "description": "New notes. Omit if unchanged."},
        },
        "required": [],
    }

    def execute(self, intent: UpdateEventIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        if intent.within:
            return _named_in(db, intent)
        event = _find_event(db, intent.match_title or "", intent.match_date, intent.match_start_time)
        if intent.whole_series and event:
            event = _its_series(db, event)
        if event is None:
            if intent.match_title and intent.match_title.lower() in _ANAPHORS:
                return "I can't do that. I don't remember the last event."
            if intent.match_title:
                raise TargetNotFound(f"I couldn't find an event matching '{intent.match_title}'." + did_you_mean(
                    intent.match_title, db.upcoming_event_titles(_clock.today().isoformat())))
            parts = []
            if intent.match_start_time:
                parts.append(f"at {intent.match_start_time}")
            if intent.match_date:
                parts.append(f"on {intent.match_date}")
            info = " " + " ".join(parts) if parts else ""
            raise TargetNotFound(f"I couldn't find an event{info}.")

        updates: dict = {}
        if intent.new_title:      updates["title"] = intent.new_title
        if intent.new_date:       updates["date"] = intent.new_date
        if intent.new_start_time: updates["start_time"] = intent.new_start_time
        if intent.either_half and event["start_time"] < "12:00" and (intent.new_start_time or "") >= "12:00":
            # a flight at 7:15 "leaves at 8 now" went to 8 in the evening (2026-12-26)
            updates["start_time"] = f"{int(intent.new_start_time[:2]) - 12:02d}{intent.new_start_time[2:]}"
        if intent.new_end_time:   updates["end_time"] = intent.new_end_time
        if intent.new_location:   updates["location"] = intent.new_location
        if intent.new_description: updates["description"] = intent.new_description
        by = (intent.shift_minutes or 0, intent.stretch_minutes or 0, intent.length_minutes or 0)
        if any(by):
            from assistant.intent.amounts import changed
            got = changed(event["start_time"], event["end_time"], event["date"], *by)
            if isinstance(got, str):
                return f"I left '{event['title']}' as it is: {got}."
            updates.update({k: v for k, v in got.items() if v != event[k]})

        # An end time that isn't after the start is not an end time. The model
        # answers "move my 8am appointment to 9am" with new_start_time AND
        # new_end_time both 09:00, which slipped past the duration-preserving
        # branch below and left a zero-length event on the calendar.
        if "end_time" in updates:
            try:
                eff_start = updates.get("start_time", event["start_time"])
                sh, sm = map(int, eff_start.split(":"))
                eh, em = map(int, updates["end_time"].split(":"))
                if eh * 60 + em <= sh * 60 + sm:
                    updates.pop("end_time")
            except Exception:
                pass

        # Preserve original duration when only the start time changes
        if "start_time" in updates and "end_time" not in updates:
            try:
                orig_sh, orig_sm = map(int, event["start_time"].split(":"))
                orig_eh, orig_em = map(int, event["end_time"].split(":"))
                duration_min = (orig_eh * 60 + orig_em) - (orig_sh * 60 + orig_sm)
                if duration_min > 0:
                    new_sh, new_sm = map(int, updates["start_time"].split(":"))
                    from assistant.common.timeutil import clamp_day, to_hhmm
                    updates["end_time"] = to_hhmm(clamp_day(new_sh * 60 + new_sm + duration_min))
            except Exception:
                pass

        if not updates:
            return f"No changes specified for '{event['title']}'."

        if intent.whole_series and event.get("series_id"):
            if updates.pop("date", event["date"]) != event["date"]:
                return f"I can't move a whole series to another day, so '{event['title']}' is as it was. Its days are in the event's own editor."
            context_memory.note_touched("event", event)
            n = db.update_series_range(event["series_id"], _clock.today().isoformat(), _FOR_GOOD, **updates)
            return f"Changed '{updates.get('title', event['title'])}': {_how_many(n)}."

        context_memory.note_touched("event", event)
        db.update_event(event["id"], **updates)
        context_memory.update_event(event["id"], updates.get("title", event["title"]), updates.get("date", event["date"]))

        display = updates.get("title", event["title"])
        return f"Updated '{display}' successfully." + _another_one(db, event, intent)


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------

@register
class DeleteEventAction(BaseAction):
    action_name: ClassVar[str] = "delete_event"
    description: ClassVar[str] = (
        "Remove a calendar event. Triggers on phrases like "
        "'cancel my meeting', 'delete the appointment', 'delete it'."
    )
    intent_model: ClassVar[type[BaseIntent]] = DeleteEventIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "match_title": {"type": "string", "description": "The event's actual name words only (e.g. 'dentist', 'team sync'). Omit generic words ('event', 'meeting', 'appointment') and NEVER include dates, days, or times here. If the user says 'the event at 3pm' or 'the meeting on Friday', leave this empty and use match_date/match_start_time instead. Use 'it' to refer to the last event."},
            "match_date": {"type": "string", "description": "ISO 8601 date of the event. Always provide when the user mentions a specific day or date."},
            "match_start_time": {"type": "string", "description": "24-hour HH:MM start time. Always provide when the user identifies the event by time (e.g. 'the 3pm event', 'event at 6')."},
        },
        "required": [],
    }

    def execute(self, intent: DeleteEventIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        if intent.within:
            return _named_in(db, intent)
        event = _find_event(db, intent.match_title or "", intent.match_date, intent.match_start_time)
        if event and (m := _BY_ITS_PLACE.match(intent.match_title or "")) and (what := m["what"].lower()) in ("meeting", "appointment") \
                and not event.get("attendees") and what not in event["title"].lower():
            # "my next meeting" when what is next is "Pack for the cabin": named, not deleted
            return (f"That would be '{event['title']}' on {_fmt_date(event['date'])} at {_fmt_time(event['start_time'])}. "
                    "Say its name to delete it; nothing was changed.")
        if intent.whole_series and event:
            event = _its_series(db, event)
        if event is None:
            if intent.match_title and intent.match_title.lower() in _ANAPHORS:
                return "I can't do that. I don't remember the last event."
            if intent.match_title:
                raise TargetNotFound(f"I couldn't find an event matching '{intent.match_title}'." + did_you_mean(
                    intent.match_title, db.upcoming_event_titles(_clock.today().isoformat())))
            parts = []
            if intent.match_start_time:
                parts.append(f"at {intent.match_start_time}")
            if intent.match_date:
                parts.append(f"on {intent.match_date}")
            info = " " + " ".join(parts) if parts else ""
            raise TargetNotFound(f"I couldn't find an event{info}.")

        if intent.whole_series and event.get("series_id"):
            today = _clock.today().isoformat()
            first = min((e for e in db.get_series_events(event["series_id"]) if e["date"] >= today),
                        key=lambda e: e["date"], default=event)
            context_memory.note_touched("event", first)          # put back, it is the series again
            n = db.delete_series_range(event["series_id"], today, _FOR_GOOD)
            context_memory.clear_event()
            return f"Deleted '{event['title']}': {_how_many(n)}."

        # put back, it is this one alone: its repeat would build a second series
        context_memory.note_touched("event", {**event, "recurrence": "", "recurrence_end": ""})
        other = _another_one(db, event, intent)      # asked first: a series without its first event gets a new id
        db.delete_event(event["id"])
        context_memory.clear_event()
        if event.get("series_id") and not (other or intent.match_date or intent.match_start_time):
            other = f" That was the one on {_fmt_date(event['date'])}; the rest of the series stays."
        if _BY_ITS_PLACE.match(intent.match_title or ""):
            other = f" It was on {_fmt_date(event['date'])} at {_fmt_time(event['start_time'])}."
        if not other and not intent.match_date and event["date"] < _clock.today().isoformat():
            other = f" It was on {_fmt_date(event['date'])}, already over."
        return f"Deleted '{event['title']}' from your calendar." + other


# ---------------------------------------------------------------------------
# Query Schedule
# ---------------------------------------------------------------------------

def _week_start(today: _dt_module.date, config) -> _dt_module.date:
    """The first day of "this week", by the person's own setting (ui.week_starts,
    Sunday unless they chose Monday). It was always Monday, so on a Sunday,
    with a Sunday-first week, "what's on this week" read the week before and
    left out the day's own events (TASKS 65, found by the Sunday tests)."""
    starts = str(getattr(getattr(config, "ui", None), "week_starts", "sunday") or "sunday")
    first = 0 if starts.lower() == "monday" else 6          # date.weekday(): Mon 0 .. Sun 6
    return today - _dt_module.timedelta(days=(today.weekday() - first) % 7)


#: the hours a question about a part of the day covers
_PARTS = {"morning": ("05:00", "12:00"), "afternoon": ("12:00", "18:00"), "evening": ("17:00", "23:59"),
          "night": ("18:00", "23:59")}


@register
class QueryScheduleAction(BaseAction):
    action_name: ClassVar[str] = "query_schedule"
    view_switch: ClassVar[str] = "switch_today"
    description: ClassVar[str] = (
        "Query and read out the user's schedule. Triggers on phrases like "
        "'what does my day look like', 'what's on my schedule', 'when is my first meeting', "
        "'how many events do I have today', 'read my schedule', 'what's next'."
    )
    intent_model: ClassVar[type[BaseIntent]] = QueryScheduleIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "scope": {
                "type": "string",
                "enum": ["today", "tomorrow", "week"],
                "description": "Time range to query. Default: 'today'.",
            },
            "query_type": {
                "type": "string",
                "enum": ["full", "first", "next", "count"],
                "description": (
                    "'full' = read all events, 'first' = first event only, "
                    "'next' = next upcoming event, 'count' = how many events."
                ),
            },
            "date": {
                "type": "string",
                "description": (
                    "A specific day as YYYY-MM-DD, when one is named — "
                    "'what do I have on friday', 'anything on the 14th'. "
                    "Overrides scope. Leave out for today/tomorrow/this week."
                ),
            },
        },
        "required": [],
    }

    def execute(self, intent: QueryScheduleIntent, _config) -> str:  # type: ignore[override]
        import datetime as dt

        from assistant.db import get_db
        db = get_db()

        today = _clock.today()
        # A named day wins over scope: scope can only say today/tomorrow/week,
        # so "friday" used to arrive as the default and answer for today.
        named = None
        if getattr(intent, "date", None):
            try:
                named = dt.date.fromisoformat(str(intent.date))
            except ValueError:
                named = None

        if named is not None:
            target_date = named
            day_label = ("today" if named == today
                         else "tomorrow" if named == today + dt.timedelta(days=1)
                         else named.strftime("%A, %-d %B"))
        elif intent.scope == "tomorrow":
            target_date = today + dt.timedelta(days=1)
            day_label = "tomorrow"
        else:
            target_date = today
            day_label = "today"

        last = None                                      # the last of several days
        if named and intent.last:
            last = dt.date.fromisoformat(intent.last)
            day_label = f"from {named:%A, %-d %B} to {last:%A, %-d %B}"
        elif named is None and intent.scope in ("week", "next week"):
            target_date = _week_start(today, _config) + dt.timedelta(days=7 * (intent.scope == "next week"))
            last, day_label = target_date + dt.timedelta(days=6), "next week" if intent.scope == "next week" else "this week"
        elif named is None and intent.scope in ("this month", "next month"):
            target_date, day_label = today.replace(day=1), intent.scope
            if intent.scope == "next month":
                target_date = (target_date + dt.timedelta(days=32)).replace(day=1)
            last = (target_date + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
        elif named is None and intent.query_type == "next":
            last, day_label = today + dt.timedelta(days=60), "in the next two months"
        from assistant.actions.calendar import questions
        if intent.title:
            return questions.about_one(db, intent, target_date, last or target_date, day_label)
        if intent.about in questions.SAID:
            return questions.SAID[intent.about]
        if intent.about in ("time", "holiday", "fast", "shabbat"):
            return questions.clock_and_feasts(intent.about, max(target_date, today))
        if intent.about == "date":
            return f"{target_date:%A, %-d %B %Y}."
        events = db.get_events_between(target_date, last or target_date)
        if not last and intent.at:
            return questions.at_an_hour(events, intent, day_label)
        if intent.about == "gaps":
            return questions.gaps(events, target_date, last or target_date, day_label, intent.minutes or (60 if last else 30), intent.part)
        if intent.about == "busiest" and last:
            return questions.busiest(events, target_date, last, day_label)
        if not last and not intent.part and intent.about in ("starts", "ends"):
            return questions.edge_of_day(events, intent.about, day_label)
        if intent.about == "rest" and target_date == today and not last:
            events, day_label = [e for e in events if e["end_time"] > _clock.now().strftime("%H:%M")], "for the rest of today"

        def when(ev: dict) -> str:
            hours = "all day" if (ev["start_time"], ev["end_time"]) == ("00:00", "23:59") else f"at {_fmt_time(ev['start_time'])}"
            return f"on {dt.date.fromisoformat(ev['date']):{'%A' if (last - target_date).days < 7 else '%A, %-d %B'}} {hours}" if last and ev["date"] != today.isoformat() else hours

        events = sorted(events, key=lambda e: (e["date"], e.get("start_time", "")))
        if intent.part in _PARTS and not last:
            lo, hi = _PARTS[intent.part]
            events = [e for e in events if e["start_time"] < hi and (e.get("end_time") or e["start_time"]) > lo]
            day_label = {"today": f"this {intent.part}", "tomorrow": f"tomorrow {intent.part}"}.get(
                day_label, f"{day_label}, in the {intent.part}").replace("this night", "tonight").replace("in the night", "at night")
        n = len(events)

        if intent.query_type == "count":
            if n == 0:
                return f"You have no events {day_label}."
            return f"You have {n} event{'s' if n != 1 else ''} {day_label}."

        if n == 0:
            return f"Your schedule is clear {day_label}. Nothing planned."

        if intent.query_type == "first":
            ev = events[0]
            return f"Your first event {day_label} is {ev['title']} {when(ev)}."

        if intent.query_type == "next":
            now = _clock.now().strftime("%Y-%m-%d %H:%M")
            upcoming = [e for e in events if f"{e['date']} {e['start_time']}" >= now]
            if not upcoming:
                return f"No more events {day_label}."
            ev = upcoming[0]
            return f"Your next event is {ev['title']} {when(ev)}."

        # "full" — read the whole schedule
        if n == 1:
            ev = events[0]
            return (
                f"You have one event {day_label}: "
                f"{ev['title']} {when(ev)}."
            )

        parts = [
            f"{ev['title']} {when(ev)}"
            for ev in events
        ]
        # Oxford-style list
        if len(parts) == 2:
            schedule = f"{parts[0]} and {parts[1]}"
        else:
            schedule = ", ".join(parts[:-1]) + f", and {parts[-1]}"
        return f"You have {n} events {day_label}: {schedule}."


def _fmt_time(time_str: str) -> str:
    """Convert '14:30' → '2:30 PM'."""
    try:
        h, m = map(int, time_str.split(":"))
        period = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {period}" if m else f"{h12} {period}"
    except Exception:
        return time_str


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

_STOP_WORDS = {
    "a", "an", "the", "my", "i", "of", "to", "in", "on", "at", "for",
    "it", "is", "be", "was", "and", "or", "that", "this",
}

# Words that are generic/contextual and shouldn't drive title matching.
# When all needle words after stop-word filtering fall into this set, the title
# carries no useful identity signal — fall back to date/time lookup instead.
_GENERIC_TITLE_WORDS = frozenset({
    # Generic calendar object nouns
    "meeting", "event", "appointment", "sync", "call", "session",
    "standup", "stand", "up", "interview", "class", "lecture", "conference",
    "seminar", "webinar", "calendar", "agenda", "schedule", "activity",
    # Day/time words the LLM sometimes leaks into match_title
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "today", "tomorrow", "yesterday", "morning", "afternoon", "evening", "night",
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
    "week", "weekend", "noon", "midnight",
})

#: These could be any event; the other kinds could not: "tomorrow's standup" moved the
#: one thing that was on tomorrow, a packing hour (2026-12-26).
_ANY_KIND = frozenset({"event", "appointment", "meeting", "activity", "calendar", "agenda", "schedule", "session"})
_KIND_WORDS = frozenset({"meeting", "appointment", "session", "sync", "call", "standup", "interview", "class", "lecture", "conference", "seminar", "webinar"})


#: past the end of any series
_FOR_GOOD = "9999-12-31"


def _its_series(db, event: dict) -> dict:
    """The one of that name that repeats, when the nearest one stands alone."""
    if event.get("series_id"):
        return event
    name, today = event["title"].strip().lower(), _clock.today().isoformat()
    return next((e for e in db.events_nearest(today) if e.get("series_id") and e["date"] >= today
                 and e["title"].strip().lower() == name), event)


def _named_in(db, intent) -> str:
    """"Cancel yoga this week" says no day, so nothing is changed: the ones in those days
    are named and the day is asked for (DEVQA Q22). It deleted next week's (2026-12-26)."""
    first, last = (_dt_module.date.fromisoformat(d) for d in intent.within)
    days = [(first + _dt_module.timedelta(days=n)).isoformat() for n in range((last - first).days + 1)]
    found = [e for d in days if (e := _find_event(db, intent.match_title, d, intent.match_start_time)) and e["date"] == d]
    found = [e for e in found if e["title"] == found[0]["title"]]
    if not found:
        return f"I found no '{intent.match_title}' between {_fmt_date(days[0])} and {_fmt_date(days[-1])}, so I changed nothing."
    dates = " and ".join(filter(None, (", ".join(f"{_fmt_date(e['date'])}" for e in found[:-1]), _fmt_date(found[-1]["date"]))))
    return f"'{found[0]['title']}' is on {dates}. Say which day and I'll do it."


def _how_many(n: int) -> str:
    return "the only one from today on" if n == 1 else f"all {n} from today on"


def _another_one(db, event: dict, intent) -> str:
    """Said when a second event has the same name and no day or hour was said to
    tell them apart: the nearest one was taken (Gil, 2026-12-25). A series is one."""
    if intent.match_date or intent.match_start_time or context_memory.meant or (intent.match_title or "").lower() in _ANAPHORS:
        return ""
    today = _clock.today().isoformat()
    other = [e for e in db.events_nearest(today)
             if e["title"].strip().lower() == event["title"].strip().lower() and e["id"] != event["id"]
             and e["date"] >= today and not (event.get("series_id") and e.get("series_id") == event["series_id"])]
    if not other:
        return ""
    return (f" It was the one on {_fmt_date(event['date'])}; there is another on {_fmt_date(other[0]['date'])}"
            f" at {_fmt_time(other[0]['start_time'])}, left as it is.")


#: "my first meeting on monday", "my next event": found by where it comes, not by a name
_BY_ITS_PLACE = _re.compile(r"^(?:the\s+|my\s+)?(?P<which>first|earliest|last|latest|next)\s+(?:(?:scheduled|calendar|calender|upcoming)\s+)?(?P<what>event|meeting|appointment|thing|entry)\b(?:\s+(?:on|from|in)\s+(?:my|the)\s+\w+)?$", _re.I)


def _by_its_place(db, which: str, day: str | None) -> dict | None:
    """First and last need a day: "move my last event tomorrow" moved the one touched
    before it (2026-12-26). With none, "the last event" is that one."""
    today, now = _clock.today().isoformat(), _clock.now().strftime("%Y-%m-%d %H:%M")
    if which == "next":
        ahead = [e for e in db.events_nearest(today) if f"{e['date']} {e['start_time']}" > now and (not day or e["date"] == day)]
        return min(ahead, key=lambda e: (e["date"], e["start_time"]), default=None)
    if not day:
        known = context_memory.last_event_id if which in ("last", "latest") else None
        return db.get_event(known) if known is not None else None
    there = sorted((e for e in db.find_events_at(day) if (e["start_time"], e["end_time"]) != ("00:00", "23:59")), key=lambda e: e["start_time"])
    return there[0 if which in ("first", "earliest") else -1] if there else None


def _find_event(db, match_title: str, match_date: str | None, match_start_time: str | None = None) -> dict | None:
    """
    Find the best-matching event by title and optional date.
    Implements token-based fuzzy matching with stop-word filtering.
    Resolves anaphoric pronouns via context memory.
    """
    import re

    if m := _BY_ITS_PLACE.match(match_title or ""):
        return _by_its_place(db, m["which"].lower(), match_date)

    # Empty title: only the day and the clock say which. With no day it is
    # today's or the next one coming, never an old one, and two different
    # events at that hour are not an answer (2026-12-25: "delete the parent
    # evening", read as 16:00, deleted the piano lesson).
    def _by_when() -> dict | None:
        rows = db.find_events_at(match_date or "", match_start_time or "")
        if match_date:          # two different ones that day are not an answer either
            return rows[0] if len({r["title"] for r in rows}) == 1 else None
        rows = sorted((r for r in rows if r["date"] >= _clock.today().isoformat()),
                      key=lambda r: r["date"])
        on_the_day = [r for r in rows if r["date"] == rows[0]["date"]]
        return rows[0] if len({r["title"] for r in on_the_day}) == 1 else None

    if not match_title:
        return _by_when()

    # Anaphor resolution
    if match_title.lower() in _ANAPHORS:
        # If a date/time is given alongside an anaphor ("the event on Thursday at 6"),
        # prefer searching by explicit filters over memory.
        if match_date or match_start_time:
            found = _by_when()
            if found:
                return found
            # Filter given but nothing matches — fall through to global search below
        elif context_memory.last_event_id is not None:
            return db.get_event(context_memory.last_event_id)
        else:
            return None

    if row := context_memory.meant_row("event", match_title, db.get_event):
        return row

    today = _clock.today().isoformat()

    # THE WHOLE NAME FIRST (2026-09-24, the cross-store board). "move team
    # meeting to next friday" moved 'team standup' and "cancel conference call
    # in five days" DELETED 'team standup' while 'team meeting' / 'conference
    # call' sat in the calendar: the generic-word filter below dropped
    # "meeting", "conference", "call", and what was left tied with — or fell
    # back to — another event. An event whose title IS the named words wins
    # outright (on the named day when one was given, else the nearest).
    def _norm(t: str) -> str:
        return " ".join(re.findall(r"\w+", (t or "").lower()))
    whole = _norm(match_title)
    if whole:
        exact = [r for r in db.events_nearest(match_date or today)
                 if _norm(r["title"]) == whole]
        if match_date:
            # A named day is part of the name: the gym on SUNDAY is not the
            # gym on Monday ("naming something that is not on that day finds
            # nothing", test_edit_targeting_by_name).
            exact = [r for r in exact if r["date"] == match_date]
        if match_start_time:
            at = [r for r in exact if r.get("start_time") == match_start_time]
            exact = at or exact
        if exact:
            return exact[0]

    # Strip stop words from the needle so common calendar words don't pollute scores.
    # Keep at least the full needle if stripping leaves nothing.
    raw_needle_words = set(re.findall(r'\w+', match_title.lower()))
    needle_words = raw_needle_words - _STOP_WORDS
    if not needle_words:
        needle_words = raw_needle_words

    # If all remaining words are generic calendar/date terms (no real event name),
    # skip fuzzy title matching and use direct date+time lookup instead.
    # This handles both rule-parser cases ("the event at 6pm") and LLM cases
    # where match_title leaks date/day words ("the event on Sunday").
    # A clock time inside the title ("my 1pm meeting") describes *when*, not what
    # the event is called, so it cannot stand in as a distinguishing name.
    meaningful_words = {
        w for w in needle_words - _GENERIC_TITLE_WORDS
        if not re.fullmatch(r"\d{1,4}(?::\d{2})?(?:am|pm)?", w)
    }
    if not meaningful_words and (match_date or match_start_time):
        kinds = needle_words & _KIND_WORDS
        if match_date and kinds:
            of_it = [r for r in db.find_events_at(match_date) if kinds & set(re.findall(r"\w+", r["title"].lower()))]
            # an hour said (or made up by the model: "the standup on monday" as 9:00) picks among them
            of_it = [r for r in of_it if r.get("start_time") == match_start_time] or of_it
            there = _by_when() if match_start_time and not kinds - _ANY_KIND else None
            if there is None and (of_it or kinds - _ANY_KIND):
                return of_it[0] if len({_norm(r["title"]) for r in of_it}) == 1 else None
        return _by_when()

    # Score on the *distinctive* words only: "meeting" alone must not pick some
    # random meeting — that is how "fix the event I just made" ended up editing
    # the wrong event. Generic words still count when they are all we have.
    score_words = meaningful_words or needle_words

    def _score(row_dict: dict) -> int:
        if for_another(match_title, row_dict["title"]):
            return 0
        title_words = set(re.findall(r'\w+', row_dict["title"].lower()))
        overlap = len(score_words.intersection(title_words))
        # Generic words name something only together: "the evening class" is not
        # 'Parent evening' (2026-12-25).
        if not meaningful_words and overlap < len(score_words):
            return 0

        # Substring boost: normalise dashes/underscores before comparing
        clean_needle = re.sub(r'[-_]', '', match_title.lower())
        clean_title  = re.sub(r'[-_]', '', row_dict["title"].lower())
        if says(clean_title, clean_needle) or says(clean_needle, clean_title):
            overlap += 10

        # Start time match boost: it settles WHICH of the named ones, and never
        # stands in for the name.
        if overlap and match_start_time and row_dict.get("start_time") == match_start_time:
            overlap += 30

        return overlap

    # On the named day; if the model gave a wrong date, or none, every event
    # ordered by nearness to today, so upcoming events win ties over distant ones.
    rows = db.find_events_at(match_date) if match_date else []
    if not rows:
        rows = db.events_nearest(today)

    best_match = None
    best_score = 0
    tied_titles: set = set()
    for row_dict in rows:
        s = _score(row_dict)
        if s > best_score:
            best_score = s
            best_match = row_dict
            tied_titles = {_norm(row_dict["title"])}
        elif s == best_score and s > 0:
            tied_titles.add(_norm(row_dict["title"]))

    # A TIE BETWEEN DIFFERENT EVENTS IS NOT AN ANSWER. Instances of one series
    # share a title and are not a tie; two different events scoring the same
    # are, and picking the first is how a change landed on the wrong one.
    # "I couldn't find" is the honest reply — the project's rule for anything
    # that edits or deletes (CLAUDE.md: guessing is not an answer).
    if best_match is not None and len(tied_titles) > 1 and not match_start_time:
        return None

    # One shared word is not the name: "delete ear test" took off the eye test and
    # "lunch with maya" a present for Maya (2026-12-26).
    if best_match is not None and best_score < 10 and not mostly_named(score_words | needle_words & {"call", "interview"}, best_match["title"]):
        return None

    # When the title search finds nothing but a date was given, fall back to the
    # first event on that date — but ONLY if nothing distinctive was named.
    # "move the gym on Sunday" used to take this path when there was no gym on
    # Sunday and silently moved whatever else was there. Naming something we
    # cannot find has to mean "not found", not "near enough".
    if best_match is None and match_date and not meaningful_words:
        rows = db.find_events_at(match_date)
        if rows:
            return rows[0]

    return best_match if best_score > 0 else None
