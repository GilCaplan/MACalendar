import json
from typing import Any

from pydantic import field_validator, model_validator

from assistant import clock as _clock  # the moment the command was SAID
from assistant.actions.base import BaseIntent

#: A meal names its own hour (Gil, 2026-09-20). Word-boundary matched on the
#: TITLE only, so "dinner reservations", "team lunch" and "breakfast with Sam"
#: all land, while "lunchbox" and "brunching" do not. Brunch sits with lunch:
#: it is the late-morning meal and 13:00 is the nearer of the two anchors —
#: filed for Gil if it should be 11:00.
_MEAL_HOURS = (
    ("breakfast", "09:00"),
    ("brunch", "13:00"),
    ("lunch", "13:00"),
    ("dinner", "19:00"),
    ("supper", "19:00"),
)


def meal_hour(title: "str | None") -> "str | None":
    """The hour a meal is eaten at, or None when the title names no meal."""
    import re as _re
    t = (title or "").lower()
    for word, hour in _MEAL_HOURS:
        if _re.search(rf"\b{word}\b", t):
            return hour
    return None


class CalendarIntent(BaseIntent):
    title: str
    date: str | None = None            # ISO 8601 date, e.g. "2026-04-01"
    start_time: str | None = None      # 24-hour "HH:MM"
    end_time: str | None = None        # 24-hour "HH:MM"
    #: File a to-do linked to this event as well (DEVQA Q51: a to-do chained
    #: into a sequence is both). Set by decompose_validate, never by a model.
    linked_todo: bool = False
    #: The series' end is the DEFAULT for its cadence, not something the
    #: speaker said (DEVQA Q57) — the reply says so. Set by decompose_validate.
    series_end_defaulted: bool = False
    #: One thing over several days (a trip), kept as an all-day event on each
    #: of them, Shabbat too: it does not stop there.
    several_days: bool = False
    attendees: list[str] = []             # names or email addresses
    location: str | None = None
    description: str | None = None
    recurrence: str | None = None      # 'daily' | 'weekly' | 'monthly' | 'yearly'
    # WEEKLY ONLY: the weekdays a series lands on, lowercase, when the speaker
    # named more than one ("every tuesday and thursday"). Empty means the same
    # weekday as the first instance, which is how every series behaved before
    # 2026-09-08. The cadence stays daily|weekly|monthly -- this says WHICH
    # days a weekly one uses, it does not add a fourth cadence.
    recur_days: list[str] = []
    recur_every: int = 1               # every N of them: "every 3 days" is daily, 3
    recur_until: str | None = None     # ISO 8601 date, e.g. "2026-12-31"
    # Spoken lead time ("…and give me a heads-up half an hour before"):
    # minutes before start_time; None = inherit category/global default.
    reminder_minutes: int | None = None

    @field_validator("title", mode="before")
    @classmethod
    def title_required(cls, v: Any) -> str:
        if not v or not str(v).strip():
            raise ValueError("Event title cannot be empty")
        return str(v).strip()

    @field_validator("recur_until", "recurrence", "date", "start_time", "end_time",
                     "location", "description", mode="before")
    @classmethod
    def coerce_null_strings(cls, v: Any) -> Any:
        """Treat the literal string 'null' or 'none' as a missing value."""
        if isinstance(v, str) and v.strip().lower() in ("null", "none", ""):
            return None
        return v

    @field_validator("recurrence", mode="after")
    @classmethod
    def recurrence_known(cls, v: Any) -> Any:
        """Only daily/weekly/monthly/yearly; LLM noise ('unknown', 'none', 'once',
        'every monday') → None/weekly."""
        if v is None:
            return None
        sv = str(v).strip().lower()
        if sv in ("daily", "weekly", "monthly", "yearly"):
            return sv
        # YEARLY before the substring heuristics below, which would otherwise
        # fall through to None: "yearly" contains no "day", "week" or "month".
        if "year" in sv or sv in ("annual", "annually"):
            return "yearly"
        if "day" in sv and "week" not in sv and "mon" not in sv:
            return "daily"
        if "week" in sv or any(d in sv for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")):
            return "weekly"
        if "month" in sv:
            return "monthly"
        return None

    @field_validator("date", "recur_until", mode="after")
    @classmethod
    def date_must_be_iso(cls, v: Any) -> Any:
        """Only ISO dates survive. Junk the LLM sometimes emits ('unknown', 'tbd',
        'this Friday', a placeholder) becomes None — the server's sanity pass then
        resolves relative dates from the transcript — rather than failing the command."""
        if v is None:
            return None
        import re as _re
        sv = str(v).strip()
        if _re.fullmatch(r"\d{4}-\d{2}-\d{2}", sv):
            return sv
        m = _re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?", sv)   # 2026-8-5, 2026-08-05T10:00
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        return None

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def coerce_all_day_speak(cls, v: Any, info) -> Any:
        """The model answers a dated-no-clock ask with the WORDS, not a time —
        'all day' / 'whole day' / 'any time' — and the HH:MM rule then threw
        the whole event away (era-2 cycle 2; "party in NY city for this
        saturday" died on start_time='all day'). An explicit all-day is a
        00:00–23:59 block, which fill_defaults completes; vaguer non-times
        ('any time', 'tbd') fall back to missing, same as 'null'."""
        if isinstance(v, str):
            s = v.strip().lower()
            if s in ("all day", "all-day", "allday", "whole day", "the whole day",
                     "entire day", "full day"):
                return "23:59" if info.field_name == "end_time" else "00:00"
            if s in ("any time", "anytime", "tbd", "unknown", "unspecified",
                     "no time", "not specified"):
                return None
        return v

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def time_must_be_hhmm(cls, v: Any) -> Any:
        """Normalise '9 AM', '12:00 PM', '9.30pm', '0915', '230pm' → 'HH:MM'.

        The compact-with-meridiem form is what speech recognition actually
        hands back: "today at 2:30PM" is transcribed "at 230PM", and both
        '230pm' and '1130am' used to raise here. The colon is the only thing
        the older patterns had to find the minutes by, so '230pm' backtracked
        to nothing and the whole parse was thrown away.

        A meridiem is required for that third form on purpose. Bare '230' is
        genuinely ambiguous — 2:30, or 02:30 written badly — and the existing
        four-digit rule already reads '0230'. Guessing between them is how you
        get an event at the wrong time of day.
        """
        if v is None:
            return None
        import re as _re
        t = str(v).strip().lower().replace(".", ":")
        # "now" is a time the speaker gave, not a missing one — resolve it
        # rather than rejecting the whole item. Real usage, 2026-09-08: "an
        # event to go out for a run NOW" produced a correct create_event from
        # the model, which was thrown away here because `now` is not HH:MM.
        # The engine then blamed segmentation, re-ran it three times to the
        # same answer, and apologised after 30 seconds — for a command it had
        # actually understood.
        if t in ("now", "right now", "immediately", "asap",
                 "straight away", "right away", "at once"):
            return _clock.now().strftime("%H:%M")
        m = (_re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a:m|p:m)?", t)
             or _re.fullmatch(r"(\d{2})(\d{2})()", t)
             or _re.fullmatch(r"(\d{1,2})(\d{2})\s*(am|pm|a:m|p:m)", t))
        if not m:
            raise ValueError(f"time must be HH:MM, got {v!r}")
        h, mm, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(":", "")
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        if h > 23 or mm > 59:
            raise ValueError(f"time out of range: {v!r}")
        return f"{h:02d}:{mm:02d}"

    @model_validator(mode="after")
    def fill_defaults(self) -> "CalendarIntent":
        """Fill in missing date and time fields with sensible defaults."""
        # 1. Date defaults to today
        if not self.date:
            self.date = _clock.today().isoformat()

        # 2. Start time: a MEAL has an hour of its own, everything else
        #    falls back to the current hour.
        #
        #    Gil, 2026-09-20: *"have default for breakfast/lunch/dinner as
        #    0900/1300/1900 if not given for an event."* A meal is the one
        #    untimed event whose hour everybody already agrees on, and the
        #    clock-of-now default put "book dinner reservations on the 26th"
        #    at whatever time the speaker happened to be talking — the single
        #    most common wrong row on the dev-100 board. Here rather than in a
        #    stage, because BOTH tracks build these objects and a rule in one
        #    of them is a rule the other disagrees with.
        if not self.start_time:
            # A meal's own hour, else 09:00 — NOT the current hour (Gil,
            # 2026-09-20, DEVQA Q32 and Q36). The clock-of-now put "book
            # dinner reservations on the 26th" at whatever time the speaker
            # happened to be talking, and the judge then flagged the object
            # for a value it had invented itself.
            self.start_time = meal_hour(self.title) or "09:00"

        # 3. End time defaults to start_time + the default LENGTH — the
        #    title's category's own length if it has one, else the global
        #    setting, else an hour (DEVQA Q51; `assistant/event_defaults.py`).
        #    An end EQUAL to the start counts as missing: a zero-length event
        #    is not something a speaker asks for, and it is what "go for a run
        #    NOW" produces once both ends resolve to the same clock reading.
        if not self.end_time or self.end_time == self.start_time:
            try:
                from assistant import event_defaults
                length = event_defaults.length_minutes(event_defaults.category_of(self.title))
                from assistant.common.timeutil import to_minutes
                end_min = to_minutes(self.start_time) + length
                # Cap at end of day
                if end_min >= 24 * 60:
                    self.end_time = "23:59"
                else:
                    from assistant.common.timeutil import to_hhmm
                    self.end_time = to_hhmm(end_min)
            except Exception:
                # If start_time was mangled, just mirror it
                self.end_time = self.start_time
        return self

    @field_validator("attendees", mode="before")
    @classmethod
    def parse_attendees(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                pass
            return [str(x).strip() for x in v.split(",") if x.strip()]
        return v


class UpdateEventIntent(BaseIntent):
    """Intent for updating an existing event — match by title and/or date/time, then patch fields."""
    match_title: str | None = None    # event name; may be omitted when time uniquely identifies it
    match_date: str | None = None     # narrow by date if provided
    match_start_time: str | None = None  # narrow by time if provided
    new_title: str | None = None
    new_date: str | None = None
    new_start_time: str | None = None
    new_end_time: str | None = None
    new_location: str | None = None
    new_description: str | None = None
    # by an amount, worked out from the event's own times (`intent.amounts`)
    shift_minutes: int | None = None      # an hour later: 60, earlier: -60
    stretch_minutes: int | None = None    # 30 minutes longer, or -30 shorter
    length_minutes: int | None = None     # an hour long
    whole_series: bool = False            # "move ALL yoga": every one from today on (Q98)
    within: tuple[str, str] | None = None  # "move yoga THIS WEEK to 8pm": its days, first and last
    either_half: bool = False             # "move it to 8": morning or evening not said, the event's own hour decides

    @model_validator(mode="after")
    def require_title_or_time(self) -> "UpdateEventIntent":
        if not self.match_title and not self.match_start_time:
            raise ValueError("Either match_title or match_start_time must be provided")
        return self


class DeleteEventIntent(BaseIntent):
    """Intent for deleting an existing event — match by title and/or date/time."""
    match_title: str | None = None    # event name; may be omitted when time uniquely identifies it
    match_date: str | None = None     # narrow by date if provided
    match_start_time: str | None = None  # narrow by time if provided
    whole_series: bool = False        # "cancel ALL yoga classes": every one from today on (Q98)
    within: tuple[str, str] | None = None  # "cancel yoga NEXT WEEK": its days, first and last

    @model_validator(mode="after")
    def require_title_or_time(self) -> "DeleteEventIntent":
        if not self.match_title and not self.match_start_time:
            raise ValueError("Either match_title or match_start_time must be provided")
        return self


class QueryScheduleIntent(BaseIntent):
    """Intent for querying and reading out the user's schedule."""
    scope: str = "today"        # "today" | "tomorrow" | "week" | "next week" | "this month" | "next month"
    query_type: str = "full"    # "full" | "first" | "next" | "count"
    # A specific day, when one was named. scope could only say today, tomorrow
    # or week, so "what do I have on friday" had nowhere to put "friday" and
    # fell back to the default — answering confidently about the wrong day.
    # When this is set it wins over scope.
    date: str | None = None  # YYYY-MM-DD
    last: str | None = None  # the last day asked about, when `date` is the first of several
    part: str | None = None  # "morning", "afternoon", "evening" or "night" of that day
    title: str | None = None  # "when is my eye test": the event asked about by name, whatever its day
    about: str | None = None  # what is asked (intent/one_thing.py): "when", "end", "where", "free", "gaps", "rest" …
    at: str | None = None     # "am I free tomorrow at 3": the hour asked about
    until: str | None = None  # and the end of it, for "from 3 to 5"
    minutes: int | None = None  # "when do I have two hours free": how long the free time must be
