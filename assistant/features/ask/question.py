"""What a question says in plain words: its days, and what it names.

Only to READ with: to have those days ready, to keep a small model's lookup on
the days it was asked about, and to show the right ones. A command's dates are
the engine's.
"""
from __future__ import annotations

import datetime as _dt
import re

from assistant.common import naming
from assistant.common.wordlists import MONTHS as _MONTHS
from assistant.common.wordlists import WEEKDAYS as _WEEKDAYS
from assistant.intent import day_range

#: Hebrew day words as the English ones below, the longer first
_HEBREW_DAYS = tuple((words, f" {english} ") for words, english in (
    (r"\u05de\u05d7\u05e8\u05ea\u05d9\u05d9\u05dd", "day after tomorrow"), (r"\u05de\u05d7\u05e8", "tomorrow"),
    (r"\u05d0\u05ea\u05de\u05d5\u05dc", "yesterday"), (r"\u05d4\u05d9\u05d5\u05dd", "today"),
    (r"(?:\u05d1|\u05dc)?\u05e9\u05d1\u05d5\u05e2 \u05d4\u05d1\u05d0", "next week"), (r"\u05d4\u05e9\u05d1\u05d5\u05e2", "this week"),
    (r"\u05d9\u05d5\u05dd \u05e8\u05d0\u05e9\u05d5\u05df", "sunday"), (r"\u05d9\u05d5\u05dd \u05e9\u05e0\u05d9", "monday"),
    (r"\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9", "tuesday"), (r"\u05d9\u05d5\u05dd \u05e8\u05d1\u05d9\u05e2\u05d9", "wednesday"),
    (r"\u05d9\u05d5\u05dd \u05d7\u05de\u05d9\u05e9\u05d9", "thursday"), (r"\u05d9\u05d5\u05dd \u05e9\u05d9\u05e9\u05d9", "friday"),
    (r"(?:\u05d9\u05d5\u05dd |\u05d1)\u05e9\u05d1\u05ea", "saturday")))
#: Hebrew month names as the English ones, "ב" (in) taken off: "30 בדצמבר" is "30 december"
HEBREW_MONTHS = dict(zip(_MONTHS, (
    "\u05d9\u05e0\u05d5\u05d0\u05e8", "\u05e4\u05d1\u05e8\u05d5\u05d0\u05e8", "\u05de\u05e8\u05e5", "\u05d0\u05e4\u05e8\u05d9\u05dc",
    "\u05de\u05d0\u05d9", "\u05d9\u05d5\u05e0\u05d9", "\u05d9\u05d5\u05dc\u05d9", "\u05d0\u05d5\u05d2\u05d5\u05e1\u05d8",
    "\u05e1\u05e4\u05d8\u05de\u05d1\u05e8", "\u05d0\u05d5\u05e7\u05d8\u05d5\u05d1\u05e8", "\u05e0\u05d5\u05d1\u05de\u05d1\u05e8",
    "\u05d3\u05e6\u05de\u05d1\u05e8")))
_HEBREW_MONTHS = tuple((rf"(?<![\u05d0-\u05ea])\u05d1?{word}(?![\u05d0-\u05ea])", f" {english} ") for english, word in HEBREW_MONTHS.items())
_MONTH = "|".join(_MONTHS)
_TH = r"(?:st|nd|rd|th)"
#: a date said in words: "30 december", "the 30th of december", "december 30th", "the 30th"
_DATED = (re.compile(rf"\b(?:the\s+)?(\d{{1,2}}){_TH}?\s+(?:of\s+)?({_MONTH})\b"),
          re.compile(rf"\b({_MONTH})\s+(?:the\s+)?(\d{{1,2}}){_TH}?\b(?!:\d)"),
          re.compile(rf"\bthe\s+(\d{{1,2}}){_TH}\b"))
_ISO = re.compile(r"\b\d{4}-\d\d-\d\d\b")
#: a date after one of these is one end of the days asked about, not the day itself
_ONE_SIDE = re.compile(r"\b(?:after|since|until|till|before|from|to|through)\s+(?:the\s+)?$")


def _nearest(today: _dt.date, day: int, months: list[tuple[int, int]]) -> _dt.date | None:
    """Of the (year, month) given, the real date on `day` nearest today."""
    out = []
    for y, m in months:
        try:
            out.append(_dt.date(y, m, day))
        except ValueError:
            pass
    return min(out, key=lambda d: abs((d - today).days), default=None)


def _joined(q: str, today: _dt.date):
    """The days from one date to another, both said; False when "and" joins two
    that are not next to each other, or either cannot be; None when none are joined."""
    for j in day_range.joined(q):
        if not (a := _dated(j.first, today)) or not (b := _dated(j.second, a[0])):       # the second is the one nearest the first
            return False
        a, b = a[0], b[0]
        if b < a and (j.word != "and" or j.between):         # and after it: "the 1st to the 28th", "1 January to 1 December"
            try:
                b = b.replace(year=b.year + 1) if j.month else (b.replace(day=1) + _dt.timedelta(days=32)).replace(day=b.day)
            except ValueError:                           # no such day in that month
                return False
        near = (b - a).days == 1
        return (a, b) if b >= a and (j.word != "and" or j.between or near) else False
    return None


def _dated(q: str, today: _dt.date):
    """The date, or the days from one to another, a question says in words (it wins
    over a weekday said with it: "wednesday 30 december" was read as the coming
    wednesday); False when it says one that cannot be, one end of a span, or
    several apart; None when it says none."""
    if (both := _joined(q, today)) is not None:
        return both
    for i, pat in enumerate(_DATED):
        if not (m := pat.search(q)):
            continue
        if _ONE_SIDE.search(q[:m.start()]) or any(p.search(q, m.end()) for p in _DATED):
            return False
        if i == 2:                                      # "the 30th": this month, the last or the next
            months = [((today.year * 12 + today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1) for k in (-1, 0, 1)]
            day = _nearest(today, int(m[1]), months)
            return (day, day) if day else False
        day, month = (m[1], m[2]) if i == 0 else (m[2], m[1])
        day = _nearest(today, int(day), [(today.year + k, _MONTHS.index(month) + 1) for k in (-1, 0, 1)])
        return (day, day) if day else False
    return None


#: a day told by the one beside it
_BESIDE = re.compile(r"\bday (before|after) (?!last\b|that\b)(.+)")
#: asked about what is behind: "this week" is then the part of it that is over
_DONE = re.compile(r"\b(?:did(?! (?:i|we) (?:book|add|plan|schedule|put))|finished|completed|ticked|crossed|trained|have (?:i|we) (?:done|been|had|worked))\b")
#: a question that goes on from the last one, and says no day because that one did
_GOES_ON = re.compile(r"^\W*(?:and|what about|how about|or|so)\b", re.I)
_DAY_BESIDE = re.compile(r"\b(day|week) (before|after)(?: that)?\W*$", re.I)
_WEEK_OF = re.compile(r"\bweek (of|starting|beginning)(?: on)? (?!that\b|this\b)(.+)")


def spans_in(question: str, today: _dt.date) -> list[tuple[str, _dt.date, _dt.date]]:
    """Each week, weekend or month of a question that names two or more ("this week, and
    last week?"), whole: (its words, first day, last day). Read as one of them, the
    answer gave next week as this one and this one as the last (2026-12-26)."""
    names = list(dict.fromkeys(re.findall(r"\b(?:this|next|last) (?:week|weekend|month)\b", question.lower())))
    if len(names) < 2:
        return []
    first = today - _dt.timedelta(days=(today.weekday() + 1) % 7)      # alone, "this week" said on a Saturday is the days ahead
    return [(w, first, first + _dt.timedelta(days=6)) if w == "this week" else (w, *days_in(w, today)) for w in names]


def going_on(question: str, before: list[str], today: _dt.date) -> str:
    """A follow-up with the days it leaves out written after it: "and before
    9:30?" is about the day just asked about, "the day after?" about the one
    beside it. Any other question comes back as it is."""
    beside = _DAY_BESIDE.search(question)
    timed = re.search(r"\d(?::\d\d|\s*[ap]\.?m\b)|\b(?:before|after|by|at) \d|\b(?:free|busy|earlier|later)\b", question, re.I)
    if not beside and not (_GOES_ON.match(question) and (timed or part_of_day(question))) or days_in(question, today):
        return question
    span = next((x for q in reversed(before) if (x := days_in(q, today))), None)
    if not span:
        return question
    if beside:
        n, after = 7 if beside[1].lower() == "week" else 1, beside[2].lower() == "after"
        edge = span[1] + _dt.timedelta(days=1) if after else span[0] - _dt.timedelta(days=n)
        span = (edge, edge + _dt.timedelta(days=n - 1))
    return f"{question} ({span[0]})" if span[0] == span[1] else f"{question} ({span[0]} to {span[1]})"


def days_in(question: str, today: _dt.date) -> tuple[_dt.date, _dt.date] | None:
    """The days a question names, when it does so in plain words. Only to READ
    them early and to show the right ones: a command's dates are the engine's."""
    q, one = question.lower(), _dt.timedelta(days=1)
    for words, english in _HEBREW_DAYS + _HEBREW_MONTHS:
        q = re.sub(words, english, q)
    at = lambda n, m=0: (today + n * one, today + (n + m) * one)                      # noqa: E731
    if (later := _ahead(q, today)) is not None:            # first: "a week from today" is no "from today" and no "today"
        return later, later
    if several := spans_in(q, today):                      # "this week and last week": from the first to the last of them
        return min(a for _w, a, _b in several), max(b for _w, _a, b in several)
    if (m := _WEEK_OF.search(q)) and (day := days_in(m[2], today)) and day[0] == day[1]:    # "the week of January 10" was that one day
        first = day[0] - one * ((day[0].weekday() + 1) % 7 if m[1] == "of" else 0)
        return first, first + 6 * one
    if both := _joined(q, today):                          # before "until sunday" is read as one side of it
        return both
    if m := _BESIDE.search(q):                             # "the day before the 12th", "the day before yesterday"
        off = days_in(m[2], today)
        n = one if m[1] == "after" else -one
        return ((off[1] + n,) * 2 if m[1] == "after" else (off[0] + n,) * 2) if off else None
    if m := re.search(r"\b(?:in|over|within|during) the (next|last|past) (week|month)\b", q):
        n = 7 if m[2] == "week" else 30                    # from today on: not the calendar's next month
        return at(0, n - 1) if m[1] == "next" else at(-n, n)
    if re.search(r"(?<!day )\b(?:after|since|until|till|before|from) (?:this |next |last )?(?:week|month|today|tomorrow|yesterday|"
                 + "|".join(_WEEKDAYS) + r")\b", q):
        return None                                      # the days on one side of it, not it
    if isos := _ISO.findall(q):
        try:
            a, b = _dt.date.fromisoformat(isos[0]), _dt.date.fromisoformat(isos[-1])
        except ValueError:
            return None
        return (a, b) if a <= b and len(isos) < 3 and (a == b or re.search(rf"{b}|{a} (?:to|until|through) ", q)) else None
    if (said := _dated(q, today)) is not None:
        return said or None
    if m := re.search(r"\b(?:next|coming) (\d{1,2}) (day|week)s?\b", q):
        return at(0, min(int(m[1]) * (7 if m[2] == "week" else 1), 366) - 1)
    if m := re.search(r"\b(?:last|past) (\d{1,2}) (day|week)s?\b", q):
        return at(-min(int(m[1]) * (7 if m[2] == "week" else 1), 366), min(int(m[1]) * (7 if m[2] == "week" else 1), 366))
    sunday = (today.weekday() + 1) % 7                                                # the week here starts on Sunday
    for words, got in (("tomorrow", at(1)), ("yesterday", at(-1)),
                       ("tonight", at(0)), ("today", at(0)), ("this week", at(-sunday, sunday) if _DONE.search(q) else (today, today + (6 - sunday) * one)),
                       ("next week", at(7 - sunday, 6)), ("last week", at(-7 - sunday, 6)),
                       ("week after next", at(14 - sunday, 6)), ("week before last", at(-14 - sunday, 6))):
        if re.search(rf"\b{words}\b", q):
            return got if got[0] != got[1] or "week" not in words else at(0, 6)
    if "weekend after next" in q:
        return None                                      # which one is not agreed on: the model's days are kept
    if day_range._WHICH_WEEK.search(q):                 # "the first week of january" was the whole month
        return day_range._in_a_month(q, today)
    if m := re.search(r"\b(?:(next|last|past) )?weekend\b", q):         # "next weekend" was this one (2026-12-26)
        friday = today + (4 - today.weekday() if today.weekday() < 6 else 5) * one
        return (friday + 7 * one, friday + 8 * one) if m[1] == "next" and today.weekday() < 6 else \
            (friday, friday + one) if m[1] == "next" else (friday - 7 * one, friday - 6 * one) if m[1] else day_range.weekend(today)
    if m := re.search(r"\b(this|next|last) month\b", q):
        first = today.replace(day=1)
        for _ in range({"this": 0, "next": 1, "last": 1}[m[1]]):
            first = (first + 32 * one).replace(day=1) if m[1] == "next" else (first - one).replace(day=1)
        return first, (first + 32 * one).replace(day=1) - one
    named = [i for i, w in enumerate(_WEEKDAYS) if re.search(rf"\b{w}s?\b", q)]
    if len(named) == 1:
        ahead = (named[0] - today.weekday()) % 7
        if re.search(rf"\blast {_WEEKDAYS[named[0]]}\b", q) or ahead and (_DONE.search(q) or re.search(r"\b(?:was|were)\b", q)):       # "what did I do on Tuesday" is the one behind
            return at(ahead - 7 if ahead else -7)
        return at(ahead)
    named = [i for i, w in enumerate(_MONTHS) if re.search(rf"\b(?:in|for|of|during) {w}\b", q)]
    if len(named) == 1:
        first = _dt.date(today.year + (named[0] + 1 < today.month), named[0] + 1, 1)
        return first, (first + 32 * one).replace(day=1) - one
    return None


#: "in two weeks", "3 days from now", "a week from today": one day so far on
_OFFSET = re.compile(r"\bin\s+\w+\s+(?:day|week)s?\b|\b\w+\s+(?:day|week)s?\s+from\s+(?:now|today)\b")
#: words that make the same phrase a span or one side of one ("within two weeks", "for 3 days", "a week ago")
_SPAN = re.compile(r"\b(?:next|last|past|within|over|for|during|ago|until|till|since|after|before|between|every|straight|whole)\b")


def _ahead(q: str, today: _dt.date) -> _dt.date | None:
    """The day an offset names, counted by the engine's own date reader
    (`decompose_validate.resolve.resolve_date`); which words are an offset at
    all is read here, since that reader makes ONE day of anything an item says:
    given whole questions it named a wrong day for 511 of 1,291 that name no
    single day ("what did I do 3 days ago?", "what's on until tuesday?",
    "from 7 April to 11 April"), and the right one for 14 (2026-12-24)."""
    m = _OFFSET.search(q)
    if not m or _SPAN.search(q):
        return None
    from assistant.engine.decompose_validate.resolve import resolve_date
    said = resolve_date(m[0], today)
    return _dt.date.fromisoformat(said) if said else None


#: words of a question that name nothing in a calendar
_PLAIN = frozenset("""a about after all also always am an and any anything are around ask at available be because been before
    best between book booked busy but by calendar can check clash day days did do does doing done due during each early else
    evening event events ever every few find first fit for free friday from get give go going good got had has have help her
    here him his hour hours how i if in into is it its january february march april may june july august september october
    november december just know last late later least left let like list long longest look lot make many maybe me meet
    meeting meetings minutes monday month months more morning most move much my need never next night no not now of off often
    ok on one open or our out over own plan plans please put really right saturday schedule see should show since so some
    something soon spend spent start still sunday take tell than that the their them then there these they thing things
    think this those thursday time times to today todo todos to-do to-dos tomorrow tonight too total tuesday two until up
    us use usually very want was we wednesday week weekend weeks well were what whats when where which while who why will
    with work would yes yesterday you your year""".split())


#: words that say when or how, not what: a search for nothing but these is no search
_WHEN = re.compile(r"""\b(?:the|on|in|at|of|for|my|is|are|there|any|anything|what|what's|whats|do|i|have|this|next|last|coming|past|week|weeks
    |weekend|day|days|month|today|tomorrow|yesterday|tonight|morning|afternoon|evening|night|late|early|before|after|due|overdue
    |soon|open|everything|all|events?|todos?|to-dos?|tasks?|deadlines?|calendar|schedule|free|busy|\d{1,2}|"""
                   + "|".join(_WEEKDAYS + _MONTHS) + r""")\b""", re.I | re.X)
#: nothing to look up, and a model given tools uses one anyway ("thanks!" was looked for in the calendar)
_SMALL = re.compile(r"(?:(?:ok(?:ay)?|great|cool|nice|perfect|thanks?(?: you)?(?: so much| a lot)?|thx|cheers|hi|hello|hey|bye|"
                    r"good (?:morning|evening|night)|got it|never ?mind)[\s,.!]*)+", re.I)


#: a clause that asks for something to be made or moved; deleting is left to the model and the engine,
#: never offered from words alone (a guess at what to delete is the one guess not allowed)
_CHANGE = re.compile(r"^(?:(?:please|pls|also|and|then|can you|could you|would you|will you)[\s,]+)*"
                     r"((?:add|put|book|schedule|create|set up|plan(?! (?:my|the|our) (?:\w+day|day|week|weekend|month|morning|afternoon|evening)\b)|remind me(?! (?:what|when|where|who|how|which|why|if|whether)\b)|move|reschedule|push|buy)\b(?! (?:something|anything|one of|some of)\b).+"
                     r"|(?:reply to|email|call|text|pay|submit|send|hand in|return|finish)\b.+\bby (?:(?:next )?\w+day|tomorrow|tonight|the \d+).*)$", re.I)
_SPLIT = re.compile(r"([?!;\n]+|\.(?:\s+|$)|,?\s+\b(?:also|and also|and then)\b\s+)", re.I)
_REQUEST = re.compile(r"(?:(?:also|and|then)[\s,]+)*(?:please|pls|can|could|would|will)\b", re.I)
#: these ask for a change whatever follows; "plan", "put", "book" and "schedule" have other uses
_PLAINLY = re.compile(r"(?:add|buy|remind me|reschedule|move(?! on\b)|(?:reply to|email|call|text|pay|submit|send|hand in|return|finish)\b.+\bby)\b", re.I)
_HOUR = re.compile(r"\bat \d|\d:\d\d|\b\d{1,2}\s*[ap]\.?m\b|\b(?:noon|midnight|morning|afternoon|evening|night)\b", re.I)
_THAT_DAY = re.compile(r"\b(?:that day|on that day|the same day)\b", re.I)


#: "make it 2": which one, only the conversation knows, and the engine would take the last thing touched
UNNAMED = re.compile(r"(?:(?:actually|no|sorry|ok(?:ay)?|and|then|so|now|please|can you|could you)[\s,]+)*(?:make|move|change|set|push|cancel|delete|reschedule|remove|call) (?:it|that|this|them|those)\b", re.I)


def change_asked(question: str, today: _dt.date) -> str:
    """The part of a question that asks for an event or to-do to be made or
    moved, in the speaker's own words, "that day" said as the day the question
    names; "" when it asks for none. A model answered "what's on Friday? also
    put gym at 16:00 that day" with "I've noted your request" and no button
    (T35 lab, 7 of 24): this is offered instead, and nothing changes until
    it is pressed. "Plan my week?" and "Put simply, am I busy tomorrow?" had a
    button, so a verb with another use needs a day or an hour of its own or in
    the question before it, and is no question itself."""
    parts = _SPLIT.split(question)
    span = days_in(question, today)
    for n, (part, end) in enumerate(zip(parts[::2], [*parts[1::2], ""])):
        m = _CHANGE.match(part.strip(" ,"))
        if not m:
            continue
        if not _PLAINLY.match(m[1]):
            named = days_in(m[1], today) or (n and span)
            if "?" in end and not n and not _REQUEST.match(part.strip(" ,")):
                continue
            if not (named and named[0] == named[1] or _HOUR.search(m[1]) or _THAT_DAY.search(m[1])):
                continue
        if UNNAMED.match(m[1]):
            continue
        said = " ".join(m[1].split())
        if span and span[0] == span[1]:
            day = f"{_WEEKDAYS[span[0].weekday()].title()} {span[0].day} {_MONTHS[span[0].month - 1].title()}"
            if _THAT_DAY.search(said):
                said = _THAT_DAY.sub(f"on {day}", said)
            elif days_in(said, today) is None and span[0] != today:
                said += f" on {day}"
        return said[:200]
    return ""


#: asks for something of theirs to go, or to be moved: the rest is its name, and when it is
_GONE = re.compile(r"^\W*(?:(?:please|pls|can you|could you|would you|will you|hey)[\s,]+)*(?:delete|cancel|remove|move|reschedule|postpone|"
                   r"get rid of|call off|take off|"
                   r"(?:(?:we're|i'm|we are|i am) not (?:doing|having|going to)|i (?:don't|do not) need|forget(?: about)?)(?= (?:the|my|our)\b))\s+"
                   r"(.+?)(?:\s+(?:to|until|till|by|from|off|because|since|anymore|any more|and|so)\b.*|[,;.!?].*)?$", re.I | re.S)
_CALLED_OFF = re.compile(r"^\W*(?:we're|i'm|we are|i am|i don't|i do not|forget)\b", re.I)
_NO_NAME = {"it", "that", "this", "them", "those", "these", "one", "ones", "first", "second", "third", "both", "all", "please", "meeting", "meetings", "done", "finished"}


def named_to_go(question: str) -> set[str]:
    """The words that say WHICH thing is to be deleted or moved; empty when it asks for
    neither, or says only "it" or "the one on Friday"."""
    m = _GONE.match(question.replace("\u2019", "'").strip())
    return set(re.findall(r"\b[^\W\d]\w+", _WHEN.sub(" ", m[1].lower().replace("'s", "")))) - _NO_NAME if m else set()


_ENDS_A_SERIES = re.compile(r"^\W*(?:please )?(?:stop|end) (?:the |my )?\S.* series\W*$", re.I)


def called_off(question: str) -> bool:
    """"We're not doing the planning": a change asked for with no word of command in it."""
    q = question.replace("\u2019", "'")
    return bool(_CALLED_OFF.match(q) and named_to_go(q) or _ENDS_A_SERIES.match(q))


def another(command: str, question: str, read: list[str]) -> str:
    """Does an offer to delete or move take something other than what was named? "wrong" when it
    shares a word with the name and lacks the rest, or lacks who it is with: "delete my call with
    Maya" offered "delete Call the landlord" (2026-12-26). "other" when it shares none ("cancel my
    workout", Gym): it may be meant, so long as its own name is said. Who it is with may stand
    beside its title in what was `read`."""
    words, its = named_to_go(question), _GONE.match(command)
    if not words or not its:
        return ""
    title = its[1].lower().strip()
    if set(re.findall(r"\w{3,}", title)) & set(re.findall(r"\w{3,}", question.lower())) - words:
        return ""                                          # "cancel yoga and move piano to 5": the other thing asked for
    beside = [x for text in read for x in re.split(r"[\n{};]", text.lower()) if title in x]
    if any(naming.mostly_named(words, x) for x in (title, *beside)):
        return ""
    some = any(naming.says(w, title) for w in words - {"with", "for"})
    return "wrong" if some or {"with", "for"} & words else "other"


#: "what do I have on Monday", in either language, with no word of a to-do in it
_WHATS_ON = re.compile(r"^\W*(?:what(?:'s|\u2019s| is) on|what do i have|what am i doing|\u05de\u05d4 \u05d9\u05e9|\u05de\u05d4 \u05d0\u05e0\u05d9 \u05e2\u05d5\u05e9\u05d4)", re.I)
_OF_TO_DOS = re.compile(r"\b(?:tasks?|to-?dos?|due|lists?|finish\w*|to do)\b|\u05de\u05e9\u05d9\u05de|\u05de\u05d8\u05dc|\u05e8\u05e9\u05d9\u05de|\u05dc\u05e2\u05e9\u05d5\u05ea", re.I)


def whats_on(question: str) -> bool:
    return bool(_WHATS_ON.match(question) and not _OF_TO_DOS.search(question))


def small_talk(question: str) -> bool:
    return bool(_SMALL.fullmatch(question.strip()))


#: "what does ... mean?", "who was ...": a question about the world
_WORLD = re.compile(r"(?:what(?:'s|\u2019s| is| are| was| were| does| do)|who(?:'s| is| was| wrote)|why (?:is|are|do|does|did)|"
                    r"how (?:do|does|did|to)|explain|define|translate)\b", re.I)
_MINE = re.compile(r"\b(?:i|i'm|i've|me|my|mine|we|our|us|you|your|on|due|overdue|free|busy|next|left|open|until|booked|calendar|"
                   r"schedule|plans?|events?|meetings?|tasks?|to-?dos?|lists?|clash\w*|shabbat|holidays?|fast)\b", re.I)


def about_the_world(question: str, today: _dt.date) -> bool:
    """Plainly not about their data: a small model told to answer only from the
    data said it had none about the capital of France."""
    return bool(_WORLD.match(question.strip()) and not _MINE.search(question) and not days_in(question, today))


#: part of a day -> its hours, as asked about
PARTS = {"morning": ("06:00", "12:00"), "afternoon": ("12:00", "18:00"), "evening": ("18:00", "23:00")}


def part_of_day(question: str) -> str:
    said = [p for p in PARTS if re.search(rf"\b{p}s?\b", question.lower())]
    return said[0] if len(said) == 1 else ""


def as_asked(name: str, args: dict, takes, question: str, today: _dt.date) -> tuple[str, dict]:
    """A model's lookup held to the question: the days it names, whatever days
    the model worked out ("next week" came back as Tuesday to Monday, and
    "wednesday evening" as a search for those words on a Monday), and no search
    made only of words like "overdue" or "next week"."""
    args = dict(args)
    named = days_in(question, today)
    if args.get("query") and not re.search(r"\w", _WHEN.sub(" ", str(args["query"]))):
        said = str(args.pop("query")).lower()
        if name == "todos" and "due" in takes and re.search(r"\boverdue|\blate\b", said):
            args.setdefault("due", "overdue")
        if name == "find" and named:
            name, takes = "events", ("from", "to")
    if name == "todos" and "due" in takes and _SOON.search(question) and args.get("due") in (None, "", "today", "week"):
        args["due"] = "soon"                       # asked what was due soon, it looked at today only (2026-12-22)
    if named and "from" in takes:
        args.update({"from": named[0].isoformat(), "to": named[1].isoformat()})
    return name, args


_SOON = re.compile(r"\b(?:soon|coming up|upcoming|next few days|deadlines?)\b", re.I)
