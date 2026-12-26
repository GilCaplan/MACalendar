"""Post-generation rules that are not value resolution.

Each needs `item.intent` to exist, which is why they run after generate
rather than in the text pass. Grouped by what they are FOR:

  boundaries   junk_event_drop, question_creates_nothing,
               interrogative_create_asks_first  -- PLAN.md argues these
               belong to segmentation; recorded, not yet moved
  text         morning_title_guard
  reply        cadence_round_and_announce
  residual     past_date_bump, now_means_now -- the only two date rules that
               survived the swap, because neither reads the transcript as a
               list: one rolls a past date forward, the other reads "now".

RETIRED FROM `validate.py` (Gil, 2026-09-08). That module was the ported v1
implementation of this stage; `resolve.py` + `checks.py` replaced everything it
did with VALUES, and what remained were rules that were never value resolution.
Leaving them in a file called `validate.py` made the file's name a lie, so they
live where they belong. The original is in `retired/decompose-validate-v1/`.
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import replace

from assistant.engine.decompose_validate.resolve import week_on_if_gone
from assistant.engine.decompose_validate.targeting import _CREATE_VERB
from assistant.engine.decompose_validate.text_helpers import unsupported_cadence

#: "now" said as a time — one definition with its vetoes ("for now", "two
#: weeks from now", "now that" …), shared with the tagger and FastRule.
from assistant.intent.lead_time import COUNTS_BACK  # noqa: E402
from assistant.intent.now_word import says_now as _says_now  # noqa: E402
from assistant.intent.recurrence import every_n

_JUNK_TITLES = {"task", "tasks", "todo", "event", "events", "reminder",
                "list", "item", "items"}


_QUESTION_START = re.compile(
    r"^(does|do|did|is|are|was|were|will|can|could|would|what|when|where|who|how)\b", re.I)


_QUERY_OPENER = re.compile(
    r"^(?:please\s+)?(give me|show me|show|list|read( me)?|tell me|check)\b", re.I)


def _rule_past_date_bump(state, intent, today) -> None:
    """Row 29: roll a past date forward without discarding what was said.
    Within a week back it's a weekday that just went → same weekday next week;
    further back the speaker named a calendar day → same day next year."""
    d = getattr(intent, "date", None)
    if not d:
        return
    try:
        dd = _dt.date.fromisoformat(d)
    except ValueError:
        return
    if dd >= today:
        return
    if (today - dd).days <= 7:
        bump = dd
        while bump < today:
            bump += _dt.timedelta(days=7)
    else:
        try:
            bump = dd.replace(year=dd.year + 1)
        except ValueError:                       # 29 Feb → 28 Feb
            bump = dd.replace(year=dd.year + 1, day=28)
    state.add_fix("validate", "past_date_bump", d, bump.isoformat(), note="was in the past")
    intent.date = bump.isoformat()


_DAY_WORD_RE = re.compile(
    r"\b(?:today|tomorrow|tonight|yesterday|mon|tue|wed|thu|fri|sat|sun)\w*\b"
    r"|\b(?:next|this|coming|every|each|daily|weekly|monthly|weekend|week|month|year)\b"
    r"|\b\d{1,2}(?:st|nd|rd|th)\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d"
    r"|\bin\s+(?:a|an|one|two|three|\d+)\s+(?:day|week|month)", re.I)


_CLOCK_OK = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$")


def _rule_impossible_clock(state, intent) -> None:
    """A start or end that is not a time on the clock is dropped (Gil,
    2026-09-22: "invalid clock should be handled by validate_decompose").

    `start_time = '30:00'` reached the database on two live rows on
    2026-09-09: the resolver wrote its value straight onto the intent, past the
    validator that would have refused it on construction. This stage owns the
    values it writes, so it is the stage that refuses them. The clock is
    dropped, not repaired — the wrong half of "30:00" is unknowable — and the
    item then takes the untimed floor, which the reply already says out loud.
    """
    for field in ("start_time", "end_time"):
        value = getattr(intent, field, None)
        if value and not _CLOCK_OK.match(str(value)):
            state.add_fix("validate", "impossible_clock", str(value), "",
                          note=f"{field} is not a time on the clock")
            setattr(intent, field, None)


def _rule_passed_clock_means_tomorrow(state, item, intent, now) -> None:
    """Q42 (Gil, 2026-09-22): *"at 5pm today if no date or day given, default
    is today/tomorrow whichever is closer to 5pm like if 5pm passed then we
    are referring to tomorrow"*. The date floor stays today; when the words
    named a clock and no day at all, and that clock has already gone by at the
    moment of speaking, the floor rolls to tomorrow. The fast path applies the
    same rule at its own floor (`rule_parser`, the SPEC floor), so the two
    tracks agree. Of the named days only today's own weekday moves, by a week."""
    d, st = getattr(intent, "date", None), getattr(intent, "start_time", None)
    if not d or not st or d != now.date().isoformat():
        return
    if getattr(intent, "recurrence", None):
        # A SERIES starts on its own anchor (the weekday it names), which the
        # series rules set; a day's bump would move "standup every sunday at
        # 9am", said on a Sunday after 9, onto a Monday. Found when an item
        # built without its spoken words reached here (a test, 2026-09-27 at
        # 10:39 on a Sunday) — the words would have stopped it in production.
        _series_from_the_next_one(state, item, intent, now)
        return
    # THE SPOKEN WORDS, not the item's time field (2026-09-24). Segmentation's
    # contract writes a DATE FLOOR into every item with a clock and no day —
    # "at 8am" arrives here as "today at 8am" — so reading `item.time` found
    # "today" on every such item and this rule never fired on the deep path:
    # "dentist at 8am", said at 08:49, was booked for 08:00 that morning
    # (found verifying the tutorial). The item's verbatim source piece is what
    # was said. An item with no source piece (built by hand, or by a path that
    # never set one) falls back to its own time and text, as before.
    spoken = ((getattr(item, "source", "") or "").strip()
              or f"{item.time or ''} {item.text or ''}")
    if gone := week_on_if_gone(spoken, d, st, now):
        state.add_fix("validate", "passed_clock_next_week", d, gone,
                      note=f"{st[:5]} had already passed at {now:%H:%M}")
        intent.date = gone
        return
    if _DAY_WORD_RE.search(spoken):
        return
    if _says_now(spoken):
        return                       # "now" is never tomorrow (2026-09-30)
    if st[:5] < now.strftime("%H:%M"):
        bump = (now.date() + _dt.timedelta(days=1)).isoformat()
        state.add_fix("validate", "passed_clock_tomorrow", d, bump,
                      note=f"{st[:5]} had already passed at {now:%H:%M}")
        intent.date = bump


def _series_from_the_next_one(state, item, intent, now) -> None:
    """"Pills at 8 every morning", said at 19:00, began at 8 that morning (2026-12-26). With
    its hour said and gone by, a daily or weekly series starts on the next day it names."""
    from assistant.common.wordlists import WEEKDAYS
    said = (getattr(item, "source", "") or "").strip() or f"{item.time or ''} {item.text or ''}"
    if (intent.start_time[:5] >= f"{now:%H:%M}" or not re.search(r"\bat\s+\d|\d\s*[ap]\.?m|\d:\d|\b(?:noon|half|quarter|o'?clock)\b", said, re.I)
            or re.search(r"\b(?:today|tonight|now|start(?:s|ing)?|from)\b", said, re.I)):
        return
    names = {str(d).lower() for d in getattr(intent, "recur_days", None) or []} or {w for w in WEEKDAYS if re.search(rf"\b{w}s?\b", said, re.I)}
    ahead = {"daily": 1, "weekly": next((n for n in range(1, 8) if WEEKDAYS[(now.weekday() + n) % 7] in names), 0)}.get(intent.recurrence)
    if ahead:
        from assistant import observance
        first = now.date() + _dt.timedelta(days=ahead)
        while intent.recurrence == "daily" and observance.is_enabled() and observance.kept_off(first):
            first += _dt.timedelta(days=1)                 # begun on a Shabbat it would keep every one of them
        day = first.isoformat()
        if (getattr(intent, "recur_until", None) or "9") < day:
            return                                         # "every day this week", said at its end
        state.add_fix("validate", "series_from_the_next_one", intent.date, day, note=f"{intent.start_time[:5]} had already passed")
        intent.date = day


def _rule_now_means_now(state, intent, transcript) -> None:
    """"now" is a time the speaker gave — book it at the clock, not midnight.

    Real usage, 2026-09-08: "create an event NOW to go out for a run" was
    booked 12 AM–1 AM. The word carries no digits, so the temporal reader
    found nothing, the event fell to the 00:00 default, and both the fast
    parse and the model that inherited it kept it.

    It lives here rather than in the reader because BOTH paths have to be
    caught — FastRule's partial parse and the model's own answer — and this
    stage is the one that sees the produced object either way. Guarded three
    ways: the speaker must actually have said "now", must NOT have said
    midnight, and the object must be sitting on exactly the 00:00 default.
    """
    # Every word that names a time, not only "now" (2026-10-01): "at sunset"
    # left at the 00:00 default is the same defect. One table: `time_words`.
    from assistant.intent import time_words as _time_words
    found = _time_words.find(transcript or "")
    if found is None or found.word.value == "midnight":
        return
    if re.search(r"\bmidnight\b", (transcript or ""), re.I):
        return
    start = getattr(intent, "start_time", None)
    if start != "00:00":
        return                       # a real time was read; leave it alone
    import datetime as _dt
    try:
        on = _dt.date.fromisoformat(getattr(intent, "date", None) or "")
    except ValueError:
        on = None
    fresh = _time_words.resolve(found.word, on)
    if not fresh:
        return                       # no place configured for a sun time: invent nothing
    intent.start_time = fresh
    end = getattr(intent, "end_time", None)
    if end in ("01:00", "23:59", None, ""):
        h, m = int(fresh[:2]), int(fresh[3:])
        intent.end_time = f"{(h + 1) % 24:02d}:{m:02d}"
    state.add_fix("validate", "now_means_now", start, fresh,
                  note=f"\"{found.word.name}\" is {fresh}, not midnight")


#: An END the speaker stated: "until 5pm", "till noon", "to 2:30".
_STATED_END = re.compile(
    r"\b(?:until|till|til|through|thru|to)\s+(?:about\s+|around\s+)?"
    r"(?:\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?|noon|midnight)\b", re.I)


def _states_its_end(spoken: str) -> bool:
    """Did the speaker's own words give the end — a range, an end clock or a
    length? (DEVQA Q54: the cap is only for ends the ENGINE made.)"""
    if not spoken:
        return False
    from assistant.engine.decompose_validate.resolve import resolve_duration
    from assistant.engine.segmentation.fastseg.fastseg import find_time_refs
    return (any(r.kind == "range" for r in find_time_refs(spoken))
            or bool(_STATED_END.search(spoken)) or bool(resolve_duration(spoken)))


def _rule_days_joined(state, item, intent, today) -> None:
    """One thing over several days, whoever built it: "Lena is visiting from
    January 18 to 21" went to the model, which has no field for a last day, and
    was booked on the 18th alone (2026-12-25). The rules' own reading fills the
    same fields (`rule_parser._fill_slots`)."""
    if getattr(intent, "several_days", False) or getattr(intent, "recurrence", None):
        return
    from assistant.engine.decompose_validate import resolve as _resolve
    from assistant.intent import day_range as _day_range
    words = item.spoken() or state.text or ""
    days = _day_range.ahead(words, today)
    if not days:
        return
    rest = f"{words[:days.start]} {words[days.end:]}"
    clock = _resolve.resolve(rest, today, rest).get("start_time")
    was = str(intent.date)
    intent.date, intent.recur_until, intent.recurrence = days.first.isoformat(), days.last.isoformat(), "daily"
    if not clock:
        intent.start_time, intent.end_time, intent.several_days = "00:00", "23:59", True
    if item.slots is not None:       # the words' own values, which the judge compares with
        item.slots.update({f: getattr(intent, f) for f in ("date", "start_time", "end_time", "recurrence", "recur_until")})
    state.add_fix("validate", "days_joined", was, f"{intent.date} to {intent.recur_until}",
                  note="every day the words name")


def _rule_each_day_listed(state, item, intent, today, now) -> None:
    """"Gym on monday and wednesday at 7am" is two of them; one was booked, on the
    last day named, and nothing said about the other (2026-12-26). Only for a
    command that asks for one thing: with more, which one the days are for is
    segmentation's to say."""
    from assistant.intent import day_range as _day_range
    field = "date" if hasattr(intent, "date") else "due_date"
    if len(state.items) != 1 or getattr(intent, "recurrence", None):
        return
    from assistant.engine.decompose_validate.resolve import resolve_date
    start = getattr(intent, "start_time", None)
    days = sorted({week_on_if_gone(d, day, start, now) or day for d in _day_range.listed(state.text or "")
                   if (day := resolve_date(d, today))})
    if len(days) < 2:
        return
    state.add_fix("validate", "each_day_listed", str(getattr(intent, field)), ", ".join(days), note="every day the words list")
    setattr(intent, field, days[0])
    if title := getattr(intent, "title", None):
        intent.title = _day_range.without_last_day(title) or title
    elif titles := getattr(intent, "titles", None):         # "pay rent and the 15th"
        intent.titles = [_day_range.without_last_day(t) or t for t in titles]
    for n, day in enumerate(days[1:], 2):
        state.items.append(replace(item, id=f"{item.id}-{n}", slots=dict(item.slots or {}), labels=dict(item.labels),
                                   intent=intent.model_copy(update={field: day})))


_SAYS_AN_END = re.compile(r"\b(?:until|till|til|through|thru|to|for|end(?:s|ing)?|by|next|up)\b|\d\s*(?:times|weeks|days|months)", re.I)


#: "move yoga tomorrow to 9pm", "push the call on monday by an hour": what comes before the "to"
_BEFORE_THE_TO = re.compile(r"\b(?:move|push|shift|change|reschedule|bring|postpone|switch)\s+(?P<what>.+?)\s+(?:(?:to|by|for)\b|(?=(?:an?|one|two|three|half|\d+)\s+(?:an?\s+)?(?:hour|minute|min)))(?P<to>.*)$", re.I)


def _the_day_it_is_on(state, item, intent, now) -> bool:
    """A day said right after the name is the day the event is ON, not where it goes:
    "move my last event tomorrow to 9pm" moved another event to tomorrow (2026-12-26)."""
    from assistant.engine.decompose_validate.resolve import resolve_date
    from assistant.engine.segmentation.fastseg.fastseg import find_time_refs
    m = _BEFORE_THE_TO.search((state.text if len(state.items) == 1 else item.text) or "")
    refs = find_time_refs(m["what"]) if m and intent.new_date and not intent.match_date else []
    if not refs or refs[-1].end < len(m["what"].rstrip()) or not refs[-1].start:
        return False
    day = resolve_date(m["what"][refs[-1].start:], now.date())
    if not day or day != intent.new_date:
        return False
    said = m["what"][refs[-1].start:].lower().strip()
    intent.match_title = re.sub(rf"\s+(?:on\s+)?{re.escape(said)}$", "", intent.match_title or "", flags=re.I)
    intent.match_date, intent.new_date = day, resolve_date(m["to"], now.date())
    state.add_fix("validate", "moved_to_the_coming_one", "", day, note="the day says which one")
    return True


def _rule_moved_to_the_coming_one(state, item, intent, now) -> None:
    """"Move piano to friday", said on a Friday, is the next one: it went to today,
    at an hour already gone (2026-12-26). An hour still to come keeps today."""
    from assistant.engine.decompose_validate.resolve import week_on_if_gone
    if hasattr(intent, "new_date") and _the_day_it_is_on(state, item, intent, now):
        return
    field = "new_date" if hasattr(intent, "new_date") else "new_due_date"
    m = re.search(r"\bto\s+(?!this\b).*", (state.text if len(state.items) == 1 else item.text) or "", re.I)
    was = getattr(intent, field, None)
    if m and (day := week_on_if_gone(m[0], was, getattr(intent, "new_start_time", None) or "00:00", now)):
        setattr(intent, field, day)
        state.add_fix("validate", "moved_to_the_coming_one", str(was), day, note="the day named is today's, a week on")


def _rule_every_n(state, intent, said: str) -> None:
    """"Every 3 days", "every second tuesday": how far apart, whichever reader built the event."""
    if apart := every_n(said):
        intent.recur_every, cadence, _ = apart
        if intent.recurrence != cadence:
            state.add_fix("validate", "cadence", str(intent.recurrence or ""), cadence, note="as said")
            intent.recurrence = cadence


def _rule_series_default_end(state, intent, item=None) -> None:
    """A SERIES WITH NO END GETS A DEFAULT ONE (DEVQA Q57, Gil 2026-09-26:
    *"there should be an end limit, a default"* — daily 2 weeks, weekly 8
    weeks, monthly 12 months, yearly 10 years, each a setting). A stated end
    ("until …", "through …") always wins; this fills only an empty one, on
    what the ENGINE builds — a series made by hand in the app is untouched."""
    cadence = getattr(intent, "recurrence", None)
    slots = getattr(item, "slots", None) or {}
    if (cadence and getattr(intent, "recur_until", None) and slots.get("built_by") == "model"
            and not slots.get("recur_until") and not _SAYS_AN_END.search(item.spoken())):
        # "gym every other tuesday at 6pm": the model put its end five days on (2026-12-25)
        state.add_fix("validate", "invented_end", intent.recur_until, "", note="no end was said")
        intent.recur_until = None
    if not cadence or getattr(intent, "recur_until", None) or not getattr(intent, "date", None):
        return
    from assistant.event_defaults import series_count, series_default_until
    until = series_default_until(cadence, intent.date)
    if not until:
        return
    intent.recur_until = until
    intent.series_end_defaulted = True
    state.add_fix("validate", "series_default_end", "", until,
                  note=f"no end said — a {cadence} series runs {series_count(cadence)} times by default")


def _rule_max_duration_cap(state, intent, cfg, spoken: str = "") -> None:
    """A ceiling on what the ENGINE ITSELF builds. `engine.max_event_hours`
    (default 4) — a `create_event` this stage produced longer than that is
    clipped from the END, keeping the start the speaker gave. Never touches a
    manual GUI edit, which never reaches this stage at all.

    Scoped to the clear case only: `end_after_start` (checks.py) already ran
    and either fixed a same-day span or left a flag on an unresolved one
    (`end <= start`, e.g. an unread wraparound) — that flagged case is not
    this rule's to fix, so it is left alone rather than guessed at.
    """
    start = getattr(intent, "start_time", None)
    end = getattr(intent, "end_time", None)
    if not start or not end:
        return
    # AN END THE SPEAKER STATED IS NOT CLIPPED (DEVQA Q54, Gil 2026-09-26:
    # *"the engine does up to four hours unless the user purposefully states
    # more than that"* — and the cap's own request, 7fea6a78: *"this is only on
    # what the ai engine produces"*). "put physical therapy on my calendar
    # tomorrow from 9 to 2:30" was booked 09:00-13:00.
    if _states_its_end(spoken):
        return
    # AN ALL-DAY EVENT IS NOT A LONG ONE. The whole-day block is written
    # 00:00-23:59 (`CalendarIntent`), and this rule read it as a 24-hour span
    # and clipped it to 00:00-04:00 — every "block out friday, all day" and
    # "keep today clear for X, the whole day" booked on the fast path
    # (Board D run as production, 2026-09-26).
    if start[:5] == "00:00" and end[:5] == "23:59":
        return
    try:
        sh, sm = map(int, start.split(":"))
        eh, em = map(int, end.split(":"))
    except ValueError:
        return
    start_min = sh * 60 + sm
    end_min = eh * 60 + em
    if end_min <= start_min:
        return
    max_hours = getattr(getattr(cfg, "engine", None), "max_event_hours", 4.0)
    max_min = int(max_hours * 60)
    if end_min - start_min <= max_min:
        return
    capped_min = min(start_min + max_min, 24 * 60 - 1)
    capped = f"{capped_min // 60:02d}:{capped_min % 60:02d}"
    state.add_fix("validate", "max_duration_cap", end, capped,
                  note=f"clipped to the {max_hours:g}-hour cap")
    intent.end_time = capped


def _rule_quiet_hours_flag(state, item, intent, cfg) -> None:
    """A window the engine will not place a start or end time in without
    saying so (`engine.quiet_hours_start`/`_end`, default 23:00-06:00).

    A FLAG, NOT A BLOCK — same shape as the observance gate just below: ANY
    engine-built `create_event`, whether the time came from the speaker's own
    words or a default, gets a note the speaker can act on rather than a
    silent change. Runs after `_rule_max_duration_cap` so it flags the FINAL
    end_time, not one a clip is about to replace.
    """
    if (getattr(intent, "start_time", None), getattr(intent, "end_time", None)) == ("00:00", "23:59"):
        return                        # all day: neither is an hour anybody chose
    eng = getattr(cfg, "engine", None)
    win_start = getattr(eng, "quiet_hours_start", None) or "23:00"
    win_end = getattr(eng, "quiet_hours_end", None) or "06:00"
    try:
        wsh, wsm = map(int, win_start.split(":"))
        weh, wem = map(int, win_end.split(":"))
    except (ValueError, AttributeError):
        return
    win_start_min = wsh * 60 + wsm
    win_end_min = weh * 60 + wem
    if win_start_min == win_end_min:
        return                        # a zero-width window flags nothing

    def _in_window(hhmm) -> bool:
        try:
            h, m = map(int, hhmm.split(":"))
        except (ValueError, AttributeError, TypeError):
            return False
        t = h * 60 + m
        if win_start_min < win_end_min:
            return win_start_min <= t < win_end_min
        return t >= win_start_min or t < win_end_min          # spans midnight

    which = [label for label, val in (("start", getattr(intent, "start_time", None)),
                                       ("end", getattr(intent, "end_time", None)))
             if val and _in_window(val)]
    if not which:
        return
    reason = (f"{' and '.join(which)} time is inside quiet hours "
              f"({win_start}–{win_end})")
    state.add_fix("validate", "flag:quiet_hours",
                  getattr(intent, "title", ""), "", note=reason)
    item.slots.setdefault("flags", []).append(f"quiet_hours: {reason}")


def _rule_morning_title_guard(state, intent, transcript) -> None:
    """A morning word in the event's OWN title means morning — "Shacharit at
    6:30" was booked at 18:30. Scoped to the title so one "Shacharit" cannot
    drag every event in the sentence back twelve hours."""
    title_l = (getattr(intent, "title", "") or "").lower()
    morning = re.search(r"\b(?:shacharit|breakfast|sunrise)\b", title_l)
    st = getattr(intent, "start_time", None) or ""
    if not (morning and re.fullmatch(r"1[2-9]:\d{2}|2[0-3]:\d{2}", st)):
        return
    hh, mm = map(int, st.split(":"))
    am = f"{hh - 12:02d}:{mm:02d}"
    if f"{hh - 12}:{mm:02d}" in transcript or str(hh - 12) in transcript:
        intent.start_time = am
        end = getattr(intent, "end_time", None)
        if end:
            try:
                eh, em = map(int, end.split(":"))
                intent.end_time = f"{max(0, eh - 12):02d}:{em:02d}"
            except ValueError:
                pass
        state.add_fix("validate", "morning_title_guard", st, am, note="a morning event")


def _rule_junk_event_drop(state, item, intent, n_events, pairs) -> None:
    """Hybrid junk: an extra create_event with a generic title alongside real
    todos is parser noise, not a booking."""
    t = (getattr(intent, "title", "") or "").strip().lower()
    if n_events > 0 and t in _JUNK_TITLES and any(a == "create_todo" for _, a, _i in pairs):
        state.add_fix("validate", "junk_event_drop", t, "", note="dropped junk event")
        item.intent = None


def _rule_question_creates_nothing(state, cfg, pairs) -> None:
    """Dataset triage: "…does my daughter have a recital?" INVENTED a task
    from the question's subordinate clause. An item whose own words are a
    question feeds the query — it never creates. Scoped to the item's text,
    so "book gym and what's on friday?" keeps its booking."""
    for item, action, intent in pairs:
        if item.intent is None or not action or not action.startswith("create_"):
            continue
        if _rule_interrogative_create_asks_first(state, cfg, item, pairs):
            continue
        _rule_a_new_list_goes_to_general(state, cfg, item, pairs)
        if _rule_bare_hour_asks_first(state, cfg, item, pairs):
            continue
        text = (item.text or "").strip()
        # "remind me at 5 to CHECK the oven" asks for a reminder, not to see one:
        # the frame is gone from the item's own words by here (2026-12-25)
        reminder = re.search(rf"\bremind me\b[^.?!;]*\bto {re.escape(text)}", state.text or "", re.I)
        imperative_query = (bool(_QUERY_OPENER.match(text)) and not _CREATE_VERB.search(text)
                            and not reminder)
        if not text.endswith("?") and not _QUESTION_START.match(text) \
                and not imperative_query:
            continue
        if imperative_query:
            title = (getattr(intent, "title", None)
                     or (getattr(intent, "titles", None) or [""])[0] or item.text[:30])
            state.add_fix("validate", "question_creates_nothing", str(title), "",
                          note="an ask-to-see request creates nothing")
            item.intent = None
            continue
        base = item.id.split("-")[0]
        sibling_query = any(
            other.id.split("-")[0] == base and other.action
            and other.action.startswith("query")
            for other, _a, _i in pairs if other is not item)
        whole_question = text.endswith("?") and bool(_QUESTION_START.match(text))
        if sibling_query or whole_question:
            title = (getattr(intent, "title", None)
                     or (getattr(intent, "titles", None) or [""])[0] or item.text[:30])
            state.add_fix("validate", "question_creates_nothing", str(title), "",
                          note="a question asks; it does not create")
            item.intent = None


#: The verbs that make a sentence an INSTRUCTION to change something. A
#: question containing one is still an instruction ("can you move my dentist
#: appointment to 3?"); a question containing none is just a question.
#: Deliberately the same shape as `_CREATE_VERB` and read beside it, rather
#: than a fifth opinion about what an imperative looks like — audit P2 is that
#: this codebase already answers "is this a question?" in four places.
#: The verbs that make a question-shaped sentence an INSTRUCTION. This is a
#: SAFETY NET's escape hatch, so every verb the router treats as a mutation has
#: to be here — a verb the router knows and this pattern does not is a real
#: command silently vetoed.
#:
#: It drifted, and Gil caught it from his phone (2026-09-18): "Can you shorten
#: the event at 2pm walk Jada to be 15 minutes" parsed as `update_event` at
#: confidence 1.00 and then `question_mutates_nothing` emptied it, because the
#: whole extend/shorten family was missing. Nothing happened and the card said
#: the rules had answered.
#:
#: `test_engine_checks` now asserts this covers `rule_parser._EXTEND_VERBS` and
#: every update/delete verb in `_VERB_ACTION`, so the two cannot drift again.
#: WORDS, not a pattern. The pattern is built from them below, so there is ONE
#: representation instead of two — and so this list can be shown and extended in
#: Settings like every other (`assistant/intent/lexicon.py`). It was a hand-typed
#: regex until 2026-09-18, which is exactly why "shorten" could be missing from
#: it while `rule_parser` had known the word for weeks.
_MUTATE_VERBS = frozenset({
    "move", "change", "reschedule", "shift", "push", "postpone", "delay",
    "rename", "retitle", "update", "edit", "cancel", "delete", "remove",
    "drop", "clear", "complete", "finish", "tick", "check off", "mark",
    # the duration family — `rule_parser._EXTEND_VERBS`
    "extend", "lengthen", "shorten", "stretch", "prolong", "trim",
})


#: a command that OPENS by taking away or moving something already booked. "Move",
#: "change" and the like only with where to: "move furniture at 5pm" is an event.
_ABOUT_A_BOOKED_ONE = re.compile(
    r"^\s*(?:(?:please|ok(?:ay)?|hey|(?:can|could|would|will)\s+you|i\s+(?:want|need)\s+to)[,\s]+)*"
    r"(?:(?:delete|cancel|remove|erase|skip|reschedule|postpone|rename|retitle|shorten|extend|lengthen)\b"
    r"|(?:move|change|push|shift|delay|bring)\s+\S.*\s(?:to|by|back|earlier|later|forward)\b)", re.I)


#: those of them that are no errand: "cancel the gym membership" is, "delete the parent evening" is not
_NO_ERRAND = re.compile(r"\W*(?:\w+\W+){0,3}?(?:delete|erase|skip|reschedule|postpone|rename|retitle)\b", re.I)


def books_instead(text: str, action: str) -> bool:
    """Would this reading MAKE something for words that change or remove it?
    "Delete the parnt evening" matched nothing, and the model's second reading
    put an event, or a to-do, of that name in (2026-12-25). "I couldn't find
    it" is the answer then."""
    if not _ABOUT_A_BOOKED_ONE.match(text or ""):
        return False
    from assistant.intent.list_split import ACTION_VERBS
    # "remove buy milk" takes a to-do away; "remove the wallpaper" is one
    names_a_todo = re.match(r"\W*(?:please\s+)?(?:remove|cancel|drop)\s+(\w+)\s+\w", text, re.I)
    return action == "create_event" or (action == "create_todo" and bool(
        _NO_ERRAND.match(text) or names_a_todo and names_a_todo[1].lower() in ACTION_VERBS))


def _verb_pattern(words) -> re.Pattern:
    r"""A word-boundary alternation over `words`. A space in a phrase becomes
    ``\s+``, so "check off" still matches "check  off"."""
    parts = [re.escape(w).replace(r"\ ", r"\s+").replace(" ", r"\s+")
             for w in sorted(words, key=len, reverse=True)]
    return re.compile(r"\b(" + "|".join(parts) + r")\b", re.I)


_MUTATE_VERB = _verb_pattern(_MUTATE_VERBS)

#: Rebuilt only when the effective word set changes, so the common path is a
#: dict lookup and one regex rather than one regex per word.
_mutate_cache: dict = {}


def _mutates(text: str) -> bool:
    """Does `text` contain a mutation verb — including any Gil added in Settings?"""
    try:
        from assistant.intent.lexicon import effective
        words = effective("mutate_verbs") or _MUTATE_VERBS
    except Exception:            # a broken store must never stop a parse
        words = _MUTATE_VERBS
    key = frozenset(words)
    pattern = _mutate_cache.get(key)
    if pattern is None:
        pattern = _verb_pattern(key)
        _mutate_cache.clear()    # one entry: the set changes rarely
        _mutate_cache[key] = pattern
    return bool(pattern.search(text))


_CHANGED = (r"(?:cancel|delet|remov|eras|clear|drop|mov|chang|reschedul|postpon|shift|push|renam"
            r"|finish|complet|mark|tick)[a-z]*\b")
#: The verb is there and nobody told us to do it: denied, weighed, or asked about.
_NOT_TOLD = re.compile(
    r"(?<!why )\b(?:don['’]?t|do\s+not|didn['’]?t|did\s+not|won['’]?t|shouldn['’]?t|haven['’]?t|never|not\s+going\s+to)\s+"
    rf"(?:(?:i|we|you|want|wanna|need|have|think|should|actually|please|really|ever|even|yet|to)\s+)*{_CHANGED}"
    rf"|\b(?:should|shall)\s+(?:i|we)\s+(?:just\s+)?{_CHANGED}"
    rf"|\b(?:i|we)\s+(?:might|may)\s+(?:have\s+to\s+|need\s+to\s+)?{_CHANGED}"
    rf"|\b(?:thinking\s+(?:of|about)|if\s+(?:i|we))\s+{_CHANGED}"
    r"|^\s*(?:(?:so|hey|ok|okay|wait)[,\s]+)*(?:(?:did|has|was|were)\s+[^\s,.;]+|who|why(?!\s+don)|have\s+(?:i|you|we|they)|when\s+(?:did|was|were|has))\b"
    rf"(?:\s+[^\s,.;]+){{0,6}}?\s+{_CHANGED}"
    r"|^\s*(?:is|are)\s+(?:[^\s,.;]+\s+){1,6}?(?:cancell?|delet|remov|mov|postpon|reschedul)ed\b", re.I)


#: what taking something off the calendar or a list is said with. "Take the car off the
#: road" is none of it: that took "Car service" away (2026-12-26). In all 459 TRAIN deletes.
_TAKES_AWAY = re.compile(
    r"\b(?:cancel|call(?:ed|ing)?\s+off|delet|remov|era[sz]|earse|clear|drop|scrap|scratch|nix|trash|ditch|wipe|rid\s+of|throw|toss|skip|cross|strike|discard|kill|undo|lose|no\s+longer|anymore"
    r"|not\s+(?:happening|going|doing)|forget|never\s*mind|don['\u2019]?t\s+need|(?:won|can)['\u2019]?t|called\s+off|is\s+off)"
    r"|\b(?:tak(?:e|ing)|get)\b.*\b(?:off|out)\b(?!\s+(?:of\s+)?(?:the|my)\s+(?!(?:\w+[\s-]+){0,3}?(?:calendar|calender|calander|diary|agenda|schedule|list|to-?\s?dos?|tasks?|plans?|week|day)\b))", re.I)


_NOT_A_NAME = (r"(?:(?:my|the|our|today|tomorrow)(?:['\u2019]s)?\s+)?(?:[\w-]+\s+){0,2}?(?:list|cal[ae]nd[ae]r|callend[ae]r|diary|agenda|schedule|to-?\s?dos?|tasks?)\b"
               r"|(?:the|my|our)\s+(?:week|month|day|morning|afternoon|evening|weekend|rest|moment|time|next|last|first|\d)"
               r"|(?:today|tonight|tomorrow|yesterday|this|next|last|now|good|ever|me|us|you|it|that|them|an?|half|noon|midnight|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
               r"|then|early|earlier|later?|real|sure|free|every|each|all|(?:sun|mon|tues|wednes|thurs|fri|satur)days?|january|february|march|april|may|june|july|august|september|october|november|december)\b|\d")
_NAME_GOES_ON = re.compile(rf"\s+(?P<join>to|for|with|from|about)\s+(?!{_NOT_A_NAME})(?:(?:my|the|our)\s+)?[a-z][\w'\u2019-]*", re.I)
_NAME_BEGAN = re.compile(r"^\s*(?:please\s+)?(?:delete|cancel|remove|erase|drop|scrap|skip|mark|tick\s+off|check\s+off|move|push|reschedule|postpone|shift)\s+(?:the\s+|my\s+|our\s+)?"
                         r"(?P<first>[a-z]+)\s+(?:(?:the|my|with|to|an?)\s+)*$", re.I)


def _name_in_full(text: str, title: str, action: str) -> str:
    """The name to look for, with the part that was cut off it: "cancel the flight to
    paris" looked for "flight" and took off the one to Lisbon, "delete the gift for dana"
    the one for Maya, "mark call maya as done" ticked a gift (2026-12-26)."""
    from assistant.intent.list_split import ACTION_VERBS
    m = re.search(rf"(?<!\w){re.escape(title)}(?!\w)", text, re.I) if title and title.lower() not in ("it", "that", "this") else None
    if not m:
        return title
    after, before = _NAME_GOES_ON.match(text, m.end()), _NAME_BEGAN.match(text[:m.start()])
    end = after.end() if after and not (after["join"].lower() in ("to", "from") and action.startswith("update_")) else m.end()
    start = before.start("first") if before and before["first"].lower() in ACTION_VERBS | {"call", "interview"} else m.start()
    return text[start:end] if (start, end) != m.span() else title


def _rule_only_when_told(state, item, action: str, only: bool) -> bool:
    """A change needs to be TOLD. "Don't cancel yoga", "did I cancel yoga" and
    "I might cancel yoga" each deleted it: the verb was read and the words
    around it were not (2026-12-26). A second clause that does say what to do
    ("don't cancel yoga, move it to 5") is still done."""
    text = (state.text if only else item.text) or ""
    m = _NOT_TOLD.search(text)
    if not m:
        if not action.startswith("delete_") or text.rstrip().endswith("?") or _QUESTION_START.match(text) \
                or _TAKES_AWAY.search(f"{state.raw_text} {state.text} {item.text}"):
            return False
        state.add_fix("validate", "only_when_told", action, "", note="nothing in the words takes anything away")
        item.intent, item.blocked = None, "nothing in it says to delete anything"
        return True
    rest = re.split(r"[,.;?!]|\b(?:but|just|instead|and|so)\b", text[m.end():], maxsplit=1)
    if len(rest) > 1 and _mutates(rest[1]):
        return False
    state.add_fix("validate", "only_when_told", action, "", note="the words do not ask for the change")
    item.intent, item.blocked = None, "you didn't ask me to change it"
    return True


_ALL = r"(?:all|every|each)\s+(?!day\b|hands\b|week\b|month\b)"
#: The words ask for every one of a series. Any day, week or limit in them means a part
#: of it, which is left to the one that was named: deleting is not guessed at.
_WHOLE_SERIES = re.compile(
    r"^\s*(?:(?:hey|ok|okay|please|can\s+you|could\s+you)[,\s]+)*(?:cancel|delete|remove|erase|drop|move|change|shift|push|bring|rename|reschedule|make|start|end)\s+"
    rf"(?:{_ALL}\S|(?:(?:the|my)\s+)?(?:whole|entire)\s+\S|(?:(?:the|my)\s+)?\S.*?\s+series\b)|^\s*from\s+now\s+on\b|\bfrom\s+now\s+on\s*[.!]?\s*$", re.I)
_PART_OF_IT = re.compile(
    r"\b(?:today|tonight|tomorrow|(?:sun|mon|tues|wednes|thurs|fri|satur)days?|weekends?|weekdays?|weeks?|months?|years?|until|till|through|before|after|since|between|except|but"
    r"|january|february|march|april|may|june|july|august|september|october|november|december|\d+(?:st|nd|rd|th))\b", re.I)


#: anything that could say an hour, or how far to move one
_AN_HOUR_SAID = re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|quarter|noon|midday|midnight|morning|afternoon|evening|night|tonight|now"
                           r"|hours?|minutes?|mins?|earlier|later|before|after|same\s+time|breakfast|brunch|lunch|dinner|supper|shabbat|sunset|sunrise|when|until|till)\b", re.I)


def _to_seven_or_eight(text: str) -> bool:
    from assistant.engine.decompose_validate.resolve import _EVENING, _MORNING
    return bool(re.search(r"\b(?:to|at)\s+(?:0?[78](?::\d\d)?|seven|eight)\b(?!\s*[ap]\.?m\b|\s*(?:minutes|hours|people)|[:/]\d)", text, re.I)
                and not _EVENING.search(re.sub(r"\b(?:dinner|supper|drinks)\b", "", text, flags=re.I)) and not _MORNING.search(text))


def _rule_the_whole_series(state, item, action: str, intent, only: bool) -> None:
    """"Cancel all yoga classes" took one off the calendar and left the rest (2026-12-26, Q98)."""
    text = (state.text if only else item.text) or ""
    if action not in ("update_event", "delete_event"):
        return
    from assistant import clock
    from assistant.intent.day_range import part
    if intent.match_title and (days := part(text, clock.today(), action == "update_event")):
        first, last, words = days
        name = re.sub(r"^(?:all|every)\s+(?:(?:of|the|my)\s+)*", "", re.sub(re.escape(words), "", intent.match_title, flags=re.I).strip(), flags=re.I)
        intent.within, intent.match_date = (first.isoformat(), last.isoformat()), None
        intent.match_title = re.sub(r"\s+(?:this|next)\s+(?:week|weekend|month)$", "", name, flags=re.I) or intent.match_title
        if getattr(intent, "new_date", None) and not re.search(r"\bto\s+(?:the\s+)?\S*(?:day|\d(?:st|nd|rd|th))\b", text, re.I):
            intent.new_date = None                      # the day read out of "next week"
        state.add_fix("validate", "the_whole_series", "", str(intent.match_title), note=f"looked for in {words}")
        return
    if _WHOLE_SERIES.search(text) \
            and not intent.match_date and (getattr(intent, "new_date", None) or not _PART_OF_IT.search(text)):
        intent.whole_series = True
        state.add_fix("validate", "the_whole_series", "", str(intent.match_title or ""), note="every one from today on")


_PLEASE = r"^\s*(?:(?:hey|ok|okay|please|can\s+you|could\s+you)[,\s]+)*"
#: Asked for plainly, and more than one change to one record can do. Each was tried
#: on whatever fitted best: "swap piano and yoga" renamed the piano lesson (2026-12-26).
_CANNOT = tuple((re.compile(_PLEASE + p, re.I), why) for p, why in (
    (r"(?:swap|switch)\s+(?:around\s+)?\S.*?\s(?:and|with)\s+\S", "I can't swap two events. Say when each one should be"),
    (r"(?:undo|revert|take)\s+(?:that|it|this|the\s+last\b.*)(?:\s+back)?\s*[.!?]*$", "I can't undo by voice. Use Revert on that command"),
    (r"(?:move|push|shift|reschedule|postpone|bump)\s+(?:everything|(?:all|both)\s+(?:(?:of|the|my)\s+)*(?:events?|meetings?|appointments?))\b(?!.*\b(?:tasks?|to-?dos?|lists?|reminders?)\b)",
     "I move one event at a time. Say which one"),
    (r"(?:move|push|shift|reschedule|postpone|bump)\s+all\s+(?:(?:of|the|my|today['\u2019]?s|tomorrow['\u2019]?s)\s+)*(?:tasks?|to-?\s?dos?)\b", "I move one to-do at a time. Say which one"),
    (r"if\s+(?!possible|you\s+can|you\s+could|that)\S.*?\b(?:cancel|delete|remove|move|push|reschedule|add|book|schedule|create)\s+\S|(?:cancel|delete|remove|move|push|reschedule|postpone)\s+\S.*\s(?:if|unless)\s+(?!possible|you\s+can|you\s+could|that)\S", "I can't wait for an \"if\". Say it when you know"),
    (r"stop\s+repeating\s+\S", "Say \"delete the … series\" and I'll take off every one from today on"),
    (r"(?:delete|cancel|clear|remove|erase|wipe)\s+(?:everything\b|all\s+(?:(?:of|the|my)\s+)*(?:events?|meetings?|appointments?|plans)\b(?!\s+(?:with|about|for|called)\b)|my\s+(?:(?:whole|entire)\s+)?(?:schedule|calendar|day|week|morning|afternoon|evening)\b(?!\s+(?:event|entry|item|meeting|appointment|call|class)\b))"
     r"(?!.*\b(?:tasks?|to-?dos?|lists?|reminders?)\b)", "I delete one event at a time. Say which one")))


#: the same for something new: a to-do called "timer", or one due the day before today
_CANNOT_ADD = tuple((re.compile(_PLEASE + p, re.I) if p else COUNTS_BACK, why) for p, why in (
    (r"(?:i|we)\s+(?:can['\u2019]?t|cannot|won['\u2019]?t\s+be\s+able\s+to|can\s+not)\s+(?:make\s+it\s+to|make|come\s+to|go\s+to|attend)\s+\S(?!.*\b(?:take|cancel|delete|remove|move|reschedule|push)\b)",
     "it stays on your calendar. Say \"cancel\" and its name to take it off"),
    (r"(?!(?:i|we|you)\b)[a-z]+\s+(?:can['\u2019]?t|cannot|won['\u2019]?t\s+be\s+able\s+to)\s+(?:make|come\s+to)\s+(?!.*\b(?:take|cancel|delete|remove|move|reschedule|push)\b)\S",
     "it stays on your calendar. Say \"cancel\" or \"move\" and its name to change it"),
    (r"(?:set|start)\s+(?:a|an|the)\s+(?:\S+\s+){0,3}?timer\b(?:\s+(?:for|of)\s+[^,.;]*)?[.!]?\s*$", "I can't start a timer by voice. Use MACTimer"),
    (r"remind\s+me\s+(?:(?:the|a|an|one|two|three|four|\d+)\s+)?(?:hours?|days?|nights?|evening|morning|weeks?)\s+before\s+(?:the|my|our)\s+\S.*?\s+to\s+\S",
     "I can't count back from an event yet. Say the day to remind you"),
    (r"remind\s+me\s+(?:an?|one|two|three|five|ten|fifteen|twenty|thirty|half\s+an|\d+)\s+(?:minutes?|mins?|hours?|days?)\s+before\s+\S+(?:\s+\S+){0,3}\s*[.!]?\s*$",
     "I can't count back from an event yet. Say the day and hour to remind you"),
    (r"if\s+(?!possible|you\s+can|you\s+could|that)\S.*?\b(?:add|book|schedule|create)\s+\S", "I can't wait for an \"if\". Say it when you know"),
    (r"(?:add|put|bring|book)\s+(?:it|that|them|this)\s+back(?:\s+(?:in|on|again)\b.*)?\s*[.!]?\s*$", "I can't undo by voice. Use Revert on that command"),
    (None, "I can't count back from an event yet. Say the day and hour to remind you"),
    (r"remind\s+me\s+(?:about|of)\s+(?:the|my|our)\s+(?!.*(?:\bat\s+\d|day\b|tomorrow|tonight))\S+(?:\s+\S+){0,3}?\s+(?:an?|one|two|three|five|ten|fifteen|twenty|thirty|half\s+an|\d+)\s+(?:minutes?|mins?|hours?|days?)\s+before\s*[.!]?\s*$",
     "I can't count back from an event yet. Say the day and hour to remind you"),
    (r"(?:add|set|put|make)\s+(?:me\s+)?(?:an?|the)\s+(?:reminder|alert)\s+(?:for\s+)?(?:an?|one|two|three|five|ten|fifteen|twenty|thirty|half\s+an|\d+)\s+(?:minutes?|mins?|hours?|days?)\s+before(?:hand)?\s*[.!]?\s*$", "I can't set an event's reminder by voice. Open the event to set it"),
    (r"(?:set|change|make|move|put)\s+(?:the|my)\s+\S.*?\s+(?:reminder|alert)\s+(?:to|for|at)\s+(?:an?|one|two|three|half\s+an|\d+)\s+(?:minutes?|mins?|hours?|days?)\s+before\b", "I can't set an event's reminder by voice. Open the event to set it"),
    (r"(?:add|attach|put)\s+(?:an?|the|this)\s+(?:link|attachment|file|photo|picture|document|location|address)\s+(?:to|on)\s+(?:the|my)\s+(?!.*\b(?:list|to-?\s?dos?|tasks?)\b)\S", "I can't add that by voice. Open the event to add it"),
    (r"set\s+(?:me\s+)?(?:an?|the|my)\s+alarm\s+(?:for|at)\s+(?:\d|noon|midnight|half|quarter)", "I can't set an alarm. Say \"remind me at\", the hour and what for"),
    (r"(?!remind\b)\S.*\s(?:today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\s+or\s+(?:on\s+)?(?:today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\s*[.!]?\s*$", "I need one day. Say which"),
    (r"(?!remind\b)\S.*\beither\s+(?:on\s+)?(?:today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\s+or\s+(?:on\s+)?(?:today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", "I need one day. Say which"),
    (r"(?!remind\b)\S.*\s(?:a|the|one|two|three|four|five|\d+)\s+(?:days?|weeks?|nights?)\s+before\s+(?:the|my|our|\w+['\u2019]s)\s+(?!.*(?:\d|day\b(?<!birthday)|\b(?:week|month|end)\b))\S+(?:\s+\S+){0,3}\s*[.!]?\s*$",
     "I can't count back from an event yet. Say the day"),
    # each was booked, or filed as a to-do called by the whole sentence (2026-12-26)
    (r"invite\s+\S+(?:\s+(?:and\s+)?\S+){0,3}?\s+to\s+(?:the|my|our)\s+(?!.*(?:\d|day\b|tonight|tomorrow|\b(?:next|this)\b))\S", "I can't invite someone to an event by voice. Open it to add them"),
    (r"split\s+(?:the|my|our)\s+\S.*?\s+(?:into|in)\s+(?:two|three|half|\d)\b(?!.*\b(?:tasks?|to-?dos?|lists?)\b)", "I can't split an event. Add the second one and say when it is"),
    (r"make\s+(?:the|my|our)?\s*\S+(?:\s+\S+){0,3}?\s+(?:a\s+(?:bit|little)\s+)?(?:earlier|later)\s*[.!]?\s*$", "I need the new time. Say \"move\", its name and the hour"),
    (r"(?:(?:i['\u2019]?m|i\s+am|we['\u2019]?re|we\s+are)\s+)?running\s+(?:a\s+(?:bit|little)\s+)?late\b(?!.*\b(?:tell|text|call|email|message|let)\b)", "I changed nothing. Say \"move\", its name and the new hour"),
    # what `ingest/follow_up` could not turn into a change: each was a to-do or an
    # event called "it blue", "make it 5", "invite noa to it" (2026-12-26)
    (r"(?:make|set|have)\s+(?:it|that)\s+(?:to\s+)?(?:repeat|recur|daily|weekly|monthly|yearly|every|each)\b", "I can't make it repeat by voice. Open it and set Repeat"),
    (r"(?:invite|add)\s+\S+(?:\s+(?:and\s+)?\S+){0,3}?\s+to\s+(?:it|that)\s*[.!]?\s*$", "I can't add to an event by voice. Open it to do that"),
    (r"(?:add|write|put|leave)\s+(?:a\s+)?notes?\s+(?:to|on|for)\s+(?:it|that)\b", "I can't write a note by voice. Open it to add one"),
    (r"(?:(?:no|actually|sorry|that['\u2019]?s\s+wrong)[\s,]+)*(?:(?:make|change|set|turn|swap|switch)\s+it|make\s+that)\b(?!\s+(?:up\b|to\s+(?!\d)[a-z]))", "I couldn't tell what to change. Say its name and what it should be")))


#: "add Dan to the kickoff", "add a note to piano: bring the book"
_ADDS_TO = re.compile(_PLEASE + r"(?:add|put|write|attach)\s+(?P<what>[^,;:.!?]+?)\s+(?:to|on)\s+(?:(?:the|my|our)\s+)?(?P<to>[^,;:.!?\d]+?)\s*(?::.*|[.!]?\s*)$", re.I | re.S)


def _adds_to_an_event(text: str) -> str | None:
    """Someone, or a note, added to an event that is there: it was booked as "Dan to the kickoff" (2026-12-26)."""
    m = _ADDS_TO.match(text)
    if not m or re.search(r"\b(?:lists?|to-?\s?dos?|tasks?|calendar|schedule|cart|basket|today|tomorrow|tonight|\w+day)\b", m["to"], re.I):
        return None
    from assistant import clock
    from assistant.common.naming import says
    from assistant.db import get_db
    if not any(says(m["to"].lower(), t.lower()) for t in get_db().upcoming_event_titles(clock.today().isoformat())):
        return None
    return "I can't write a note by voice. Open it to add one" if re.search(r"\bnotes?\b", m["what"], re.I) else "I can't add to an event by voice. Open it to do that"


def _rule_more_than_one_change(state, item, action: str, only: bool) -> bool:
    text = (state.text if only else item.text) or ""
    why = next((w for p, w in (_CANNOT_ADD if action.startswith("create_") else _CANNOT) if p.search(text)), None)
    why = why or (_adds_to_an_event(text) if action.startswith("create_") else None)
    if why is None:
        return False
    state.add_fix("validate", "more_than_one_change", action, "", note=why)
    item.intent, item.blocked = None, why
    return True


def _rule_question_mutates_nothing(state, cfg, pairs) -> None:
    """A question must never MOVE or DELETE anything.

    HYPOTHESES.md, open bug found 2026-09-06 by the query-no-mutation check:
    "Is my appointment to the dentist still on for tomorrow morning?" produced
    `update_event(match_title="dentist")` — a question that reschedules a real
    appointment. 14 hits on the full-3000 sweep, present in every archived run.

    `_rule_question_creates_nothing` above has guarded CREATE since the
    dataset triage; this is the same rule for the other half, and the half
    that can destroy something the speaker already has. Asking about a thing
    is the most common way to mention it, so the blast radius is larger here
    than for create, not smaller.

    The exception is an imperative wearing a question mark — "can you move my
    dentist appointment to 3?" is an instruction, and `_MUTATE_VERB` is what
    tells the two apart. Emptying the intent (rather than rewriting it to a
    query) is deliberate: the engine's honest answer to "I read this as a
    question" is to answer the question, and an empty slot surfaces as
    "I couldn't find…", which CLAUDE.md prefers to a guess.
    """
    for item, action, intent in pairs:
        if item.intent is None or not action:
            continue
        if _rule_more_than_one_change(state, item, action, len(pairs) == 1):
            continue
        if not action.startswith(("update_", "delete_", "complete_")):
            continue
        if _rule_only_when_told(state, item, action, len(pairs) == 1):
            continue
        whole = _name_in_full((state.text if len(pairs) == 1 else item.text) or "", getattr(intent, "match_title", None) or "", action)
        if whole != (getattr(intent, "match_title", None) or ""):
            state.add_fix("validate", "name_in_full", intent.match_title, whole, note="the rest of the name was said too")
            intent.match_title = whole
        _rule_the_whole_series(state, item, action, intent, len(pairs) == 1)
        if action == "update_event" and getattr(intent, "new_start_time", None) and not _AN_HOUR_SAID.search(f"{state.raw_text} {item.text}"):
            # "move the standup from monday to tuesday" went to 10:00 as well (2026-12-26)
            state.add_fix("validate", "hour_kept", intent.new_start_time, "", note="no hour was said")
            intent.new_start_time = intent.new_end_time = None
        if action == "update_event" and _to_seven_or_eight((state.text if len(pairs) == 1 else item.text) or ""):
            intent.either_half = True                    # Q28: its own hour settles which
            item.slots.pop("assumed_pm", None)
        # the front door's item is its title alone: "mark DO the laundry as done" is no question
        text = ((state.text if len(pairs) == 1 else item.text) or "").strip()
        asks = bool(text.endswith("?")) or bool(_QUESTION_START.match(text))
        if not asks or _mutates(text) or _CREATE_VERB.search(text):
            continue
        title = (getattr(intent, "match_title", None)
                 or getattr(intent, "title", None) or text[:30])
        state.add_fix("validate", "question_mutates_nothing", str(title), "",
                      note=f"{action} from a question with no instruction in it")
        item.intent = None


# --- interrogative creates (the confirm-create gate) -----------------------
#
# A public reader, in the ENGINE.md sense: shared vocabulary other stages may
# call, never a channel to mutate state through. It lived in the retired
# `old_seg` segmenter until 2026-09-20 and moved here, to its one caller,
# when that module was retired; `_QUESTION_START` above is the same regex.
#
# Gil's ruling (2026-09-07, DEVQA Q9): "should i add yoga to my calendar
# tomorrow?" must neither auto-create nor be silently dropped. Both halves
# happened: "should i …" sailed past `_rule_question_creates_nothing` (its
# `_QUESTION_START` has no "should") and booked yoga, while "what if i booked
# town hall for the 3rd?" matched it and vanished without a word.

#: The speaker WEIGHING an action of their own — "should I", "what if we",
#: "do you think", "how about I". First person on purpose: "can you add yoga?"
#: is a request and must still execute, "can I add yoga?" is a musing.
_PROPOSAL_RE = re.compile(
    r"\b(?:should|shall|could|can|would|might|ought(?:\s+to)?)\s+(?:i|we)\b"
    r"|\b(?:what|how)\s+(?:if|about)\s+(?:i|we)\b"
    r"|\bdo\s+you\s+(?:think|reckon)\b"
    r"|\b(?:is|would)\s+it\s+(?:be\s+)?(?:worth|better|a\s+good\s+idea)\b"
    r"|\bdo\s+i\s+need\s+to\b",
    re.I)

#: An opener that is a question even when the transcript lost its "?" —
#: speech recognition drops the mark often enough to matter.
_PROPOSAL_OPENER_RE = re.compile(
    r"^(?:so\s+|ok(?:ay)?\s+|hey\s+|hmm\s+)?"
    r"(?:should|shall|what\s+if|how\s+about|what\s+about|do\s+you\s+think)\b", re.I)

#: The verbs that put something on the calendar or the list, in whatever tense
#: the hypothetical takes it — "what if I BOOKED", "should I be ADDING".
_CREATE_VERBISH_RE = re.compile(
    r"\b(?:add(?:ed|ing)?|book(?:ed|ing)?|schedul(?:e|ed|ing)|creat(?:e|ed|ing)|"
    r"mak(?:e|ing)|made|put(?:ting)?|set(?:ting)?|pencil(?:led|ed|ling|ing)?|"
    r"slot(?:ted|ting)?|block(?:ed|ing)?\s+(?:out|off)|plan(?:ned|ning)?)\b", re.I)


def is_interrogative_create(text: str) -> bool:
    """Is this the speaker ASKING whether to create something, rather than
    telling the assistant to?

    All three have to hold, which is what keeps it off ordinary commands:
      • it reads as a question (a "?" or a question opener),
      • the speaker is weighing their OWN action ("should I", "what if we"),
      • and there is a create verb in the same words.

    "add yoga tomorrow" (no question), "can you add yoga?" (not first person)
    and "what's on friday?" (no create verb) all return False.
    """
    t = (text or "").strip()
    if not t:
        return False
    if not (t.endswith("?") or _PROPOSAL_OPENER_RE.match(t)):
        return False
    return bool(_PROPOSAL_RE.search(t) and _CREATE_VERBISH_RE.search(t))


def _rule_a_new_list_goes_to_general(state, cfg, item, pairs) -> bool:
    """A NEW LIST is a to-do in GENERAL (Gil, 2026-09-20, DEVQA Q33).

    The fast path reads this off its own frame; the deep path gets the list
    name from the model, which answers "today" by default — so the ruling
    held on one track and not the other, and "Make a new list of dog breeds"
    landed on Today whenever the command was compound enough to go deep.
    A list of dog breeds is not something to do today.
    """
    from assistant.intent.rule_parser import _NEW_LIST_RE

    intent = item.intent
    if intent is None or (item.action or "") != "create_todo":
        return False
    if not _NEW_LIST_RE.match((item.text or "").strip()):
        return False
    if getattr(intent, "list_name", None) == "general":
        return False
    intent.list_name = "general"
    state.add_fix("validate", "new_list_goes_to_general", "today", "general",
                  note="a new list is not something to do today")
    return False          # a field fix, not a reason to stop reading the item


def _rule_todo_list_by_day(state, item, intent, today) -> None:
    """A to-do goes on TODAY only when its words say today or it is due today;
    everything else is GENERAL (Gil, 2026-10-25, DEVQA Q95).

    Both tracks pass here once the due day is settled, so the model's habit
    of answering "today" (its schema used to say so) cannot put "renew the
    passport" on the day's list. A NEW LIST is Q33's, below.

    THE FLOOR IS NOT A DUE DAY. Segmentation writes "today" into an item's
    time as a placeholder and the resolver dates an undated item today, so
    "add milk to my list" came out due today — and therefore on Today — on
    both tracks. A due date of today that no word said is dropped."""
    from assistant.engine.decompose_validate import resolve as _resolve
    from assistant.intent.rule_parser import (
        _NEW_LIST_RE,
        _SAYS_TODAY_RE,
        named_other_list,
        strip_list_words,
        todo_list_for,
    )

    if _NEW_LIST_RE.match((item.text or "").strip()):
        return
    due = getattr(intent, "due_date", None)
    source = getattr(item, "source", "") or ""
    was = getattr(intent, "list_name", None)
    # A list NAMED in the words (Gil, 2026-12-06: "add pottery to my ideas"):
    # that list, whichever it is, and its words come off the title.
    named = named_other_list(" ".join(p for p in (source, item.text or "") if p))
    if named is None and state.parse_path == "fast" and not source and was not in (None, "", "today", "general"):
        return            # the rule parser read a named list off the full span: its list is the evidence
    if named is not None:
        titles = list(getattr(intent, "titles", None) or [])
        cleaned = [strip_list_words(t, named[1]) for t in titles]
        if cleaned != titles:
            intent.titles = cleaned
            state.add_fix("validate", "todo_list_named", titles[0], cleaned[0],
                          note="the words that named the list are not the task")
        if was != named[0]:
            intent.list_name = named[0]
            state.add_fix("validate", "todo_list_by_day", was or "", named[0],
                          note="the list was named")
        return
    if state.parse_path == "fast" and not source:
        # One of several fast items: its text is only its title, so the words
        # it was said with are not here — the rule parser read them off the
        # full span, with `todo_list_for`, and its list is the evidence.
        said_today = was == "today"
        spoke_day = said_today
        words = ""
    else:
        words = " ".join(p for p in (source, item.text or "") if p)
        said_today = bool(_SAYS_TODAY_RE.search(words))
        spoke_day = said_today or _resolve.resolve_date(words, today) is not None
    if due and str(due)[:10] == today.isoformat() and not spoke_day:
        intent.due_date = None
        state.add_fix("validate", "todo_list_by_day", str(due), "",
                      note="no day was said: not due today")
        due = None
    if words:
        want = todo_list_for(words, due, today)
    elif due:
        want = "general" if was == "general" else todo_list_for("", due, today)
    else:
        want = "today" if said_today else "general"
    if was == want:
        return
    intent.list_name = want
    state.add_fix("validate", "todo_list_by_day", was or "", want,
                  note="today only when said or due today")


def _rule_todo_query_reads_the_list_named(state, item, intent) -> None:
    """A question about a list NAMED in the words reads THAT list (Gil,
    2026-12-06, DEVQA Q101). FastRule builds a to-do question with no list,
    so "what's on my ideas list" answered with every list ("all"); the create
    side already reads the name (`_rule_todo_list_by_day`). Any list, Today
    and General included: naming one is the evidence."""
    from assistant.intent.rule_parser import named_list

    words = " ".join(p for p in (getattr(item, "source", "") or "", item.text or "") if p)
    named = named_list(words)
    if named is None or getattr(intent, "list_name", None) == named[0]:
        return
    was = getattr(intent, "list_name", "") or ""
    intent.list_name = named[0]
    state.add_fix("validate", "todo_query_list_named", was, named[0],
                  note="the list was named")


def _rule_bare_hour_asks_first(state, cfg, item, pairs) -> bool:
    """A bare 7 or 8 with nothing to say which half of the day: ASK (Gil,
    2026-09-20, DEVQA Q28).

    The same shape and the same guards as the interrogative rule below — the
    client must say it can render a prompt, and only when the command is ONE
    item, because a confirmation holds everything. When the client cannot ask,
    `resolve._bare_hour` answers PM (the fast path's long-standing reading, so
    the two tracks agree either way) and `_commit` says so in the reply.
    """
    from assistant.engine.decompose_validate.resolve import bare_hour_is_ambiguous

    if item.intent is None or (item.action or "") != "create_event":
        return False
    if not getattr(getattr(cfg, "engine", None), "confirm_create", True):
        return False
    hour = bare_hour_is_ambiguous(item.spoken() or "")
    if hour is None:
        return False
    if len(state.items) != 1:         # one still waiting for the model counts: "delete piano and yoga and add gym at 7" asked about the gym and dropped the rest
        return False
    if not state.supports_confirm:
        item.slots["assumed_pm"] = hour       # said in the reply instead
        return False
    item.slots["confirm_create"] = True
    state.add_fix("validate", "bare_hour_asks_first", f"at {hour}", "",
                  note=f"{hour} with no am or pm — asking which half of the day")
    return True


def _rule_interrogative_create_asks_first(state, cfg, item, pairs) -> bool:
    """Gil's ruling (2026-09-07, DEVQA Q9): an interrogative create —
    "should i add yoga to my calendar tomorrow?" — must neither auto-create
    nor be silently dropped. It gets a confirmation prompt instead.

    Returns True when this item is held for confirmation: the intent SURVIVES
    (fully validated, ready to POST) and `slots["confirm_create"]` tells the
    orchestrator to ask rather than commit — the same shape as the transcript
    gate's `needs_edit`, and gated the same way on the client saying it can
    render the prompt.

    Only when the question is the whole command. A confirmation holds
    everything, so "book gym at 7 and should i add yoga?" would strand the
    booking behind a dialog about the yoga; there the question half keeps
    today's behaviour and the booking runs.
    """
    if not state.supports_confirm:
        return False
    if not getattr(getattr(cfg, "engine", None), "confirm_create", True):
        return False
    if not is_interrogative_create(item.text or ""):
        return False
    if len(state.items) != 1:
        return False
    item.slots["confirm_create"] = True
    title = (getattr(item.intent, "title", None)
             or (getattr(item.intent, "titles", None) or [""])[0] or item.text[:30])
    state.add_fix("validate", "interrogative_create_asks_first", str(title), "",
                  note="a question that would create something — asking first")
    return True


def _rule_cadence_round_and_announce(state, tl) -> None:
    """A cadence the model cannot represent is approximated — and the
    approximation is SAID, not done quietly ("every other tuesday" once
    became a single event with no mention)."""
    cadence = unsupported_cadence(tl)
    if not cadence:
        return
    made = next((it.intent for it in state.items
                 if it.action == "create_event" and it.intent is not None), None)
    if made is None:
        return
    # "two days a week" is `unsupported_cadence`'s label for "every tuesday
    # and thursday"-style text — TRUE for the fast/rule path, which has no
    # way to carry more than one weekday, but not for whatever resolved this
    # object if `recur_days` actually has more than one entry: `resolve.py`
    # (the deep track) reads every named weekday into it, so nothing was
    # lost and announcing a rounding that didn't happen is the false alarm.
    if cadence == "two days a week" and len(getattr(made, "recur_days", None) or []) > 1:
        return
    as_what = getattr(made, "recurrence", None) or "one-off"
    state.messages.append(
        f"Note: I can only repeat daily, weekly, monthly or yearly, so "
        f"“{cadence}” became {as_what} — adjust it if that is wrong.")
    state.add_fix("validate", "cadence_round_and_announce", cadence, str(as_what),
                  note="the model has no way to express the first")

