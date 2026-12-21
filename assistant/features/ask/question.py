"""What a question says in plain words: its days, and what it names.

Only to READ with: to have those days ready, to keep a small model's lookup on
the days it was asked about, and to show the right ones. A command's dates are
the engine's.
"""
from __future__ import annotations

import datetime as _dt
import re

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")


#: Hebrew day words as the English ones below, the longer first
_HEBREW_DAYS = tuple((words, f" {english} ") for words, english in (
    (r"\u05de\u05d7\u05e8\u05ea\u05d9\u05d9\u05dd", "day after tomorrow"), (r"\u05de\u05d7\u05e8", "tomorrow"),
    (r"\u05d0\u05ea\u05de\u05d5\u05dc", "yesterday"), (r"\u05d4\u05d9\u05d5\u05dd", "today"),
    (r"(?:\u05d1|\u05dc)?\u05e9\u05d1\u05d5\u05e2 \u05d4\u05d1\u05d0", "next week"), (r"\u05d4\u05e9\u05d1\u05d5\u05e2", "this week"),
    (r"\u05d9\u05d5\u05dd \u05e8\u05d0\u05e9\u05d5\u05df", "sunday"), (r"\u05d9\u05d5\u05dd \u05e9\u05e0\u05d9", "monday"),
    (r"\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9", "tuesday"), (r"\u05d9\u05d5\u05dd \u05e8\u05d1\u05d9\u05e2\u05d9", "wednesday"),
    (r"\u05d9\u05d5\u05dd \u05d7\u05de\u05d9\u05e9\u05d9", "thursday"), (r"\u05d9\u05d5\u05dd \u05e9\u05d9\u05e9\u05d9", "friday"),
    (r"(?:\u05d9\u05d5\u05dd |\u05d1)\u05e9\u05d1\u05ea", "saturday")))


def days_in(question: str, today: _dt.date) -> tuple[_dt.date, _dt.date] | None:
    """The days a question names, when it does so in plain words. Only to READ
    them early and to show the right ones: a command's dates are the engine's."""
    q, one = question.lower(), _dt.timedelta(days=1)
    for words, english in _HEBREW_DAYS:
        q = re.sub(words, english, q)
    at = lambda n, m=0: (today + n * one, today + (n + m) * one)                      # noqa: E731
    if re.search(r"(?<!day )\b(?:after|since|until|till|before|from) (?:this |next |last )?(?:week|month|today|tomorrow|yesterday|"
                 + "|".join(_WEEKDAYS) + r")\b", q):
        return None                                      # the days on one side of it, not it
    if m := re.search(r"\b(\d{4}-\d\d-\d\d)\b", q):
        try:
            return (_dt.date.fromisoformat(m[1]),) * 2
        except ValueError:
            return None
    if m := re.search(r"\b(?:next|coming) (\d{1,2}) (day|week)s?\b", q):
        return at(0, min(int(m[1]) * (7 if m[2] == "week" else 1), 366) - 1)
    if m := re.search(r"\b(?:last|past) (\d{1,2}) (day|week)s?\b", q):
        return at(-min(int(m[1]) * (7 if m[2] == "week" else 1), 366), min(int(m[1]) * (7 if m[2] == "week" else 1), 366))
    sunday = (today.weekday() + 1) % 7                                                # the week here starts on Sunday
    for words, got in (("day after tomorrow", at(2)), ("tomorrow", at(1)), ("yesterday", at(-1)),
                       ("tonight", at(0)), ("today", at(0)), ("this week", (today, today + (6 - sunday) * one)),
                       ("next week", at(7 - sunday, 6)), ("last week", at(-7 - sunday, 6))):
        if re.search(rf"\b{words}\b", q):
            return got if got[0] != got[1] or "week" not in words else at(0, 6)
    if re.search(r"\bweekend\b", q):
        friday = today + ((4 - today.weekday()) % 7) * one
        return (friday if today.weekday() != 5 else today, friday + one if today.weekday() != 5 else today)
    if m := re.search(r"\b(this|next|last) month\b", q):
        first = today.replace(day=1)
        for _ in range({"this": 0, "next": 1, "last": 1}[m[1]]):
            first = (first + 32 * one).replace(day=1) if m[1] == "next" else (first - one).replace(day=1)
        return first, (first + 32 * one).replace(day=1) - one
    named = [i for i, w in enumerate(_WEEKDAYS) if re.search(rf"\b{w}s?\b", q)]
    if len(named) == 1:
        ahead = (named[0] - today.weekday()) % 7
        if re.search(rf"\blast {_WEEKDAYS[named[0]]}\b", q):
            return at(ahead - 7 if ahead else -7)
        return at(ahead)
    named = [i for i, w in enumerate(_MONTHS) if re.search(rf"\b(?:in|for|of|during) {w}\b", q)]
    if len(named) == 1:
        first = _dt.date(today.year + (named[0] + 1 < today.month), named[0] + 1, 1)
        return first, (first + 32 * one).replace(day=1) - one
    return None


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
    if named and "from" in takes:
        args.update({"from": named[0].isoformat(), "to": named[1].isoformat()})
    return name, args
