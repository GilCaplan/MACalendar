"""A question about ONE thing on the calendar, or one hour of a day: "when does
piano end", "do I have yoga this week", "am I free tomorrow at 3". Each was
answered with the whole day read out (2026-12-26). The reader only says what is
asked; `actions/calendar/questions.py` answers it."""
from __future__ import annotations

import re

_IS = r"(?:\s+(?:is|are)|\s*['\u2019]s)\s+"
_MY = r"(?:(?:the|my|our|an?|any)\s+)?"
_NAME = _MY + r"(?P<name>[^?]+?)"
_END = r"(?:\s+(?:again|happening|scheduled|booked))?\s*[.?!]*$"
_WHEN = r"^(?:and\s+)?(?:when|(?:at\s+)?what\s+(?:time|day|date))"

#: "is the gym on tuesday at 6 or 7" was booked as "Gym or 7"
_THIS_OR_THAT = r"\d{1,2}(?::\d\d)?\s*(?:[ap]\.?m\.?)?\s+or\s+(?:at\s+)?\d"

#: (the question, what is asked about the thing); the first that fits
_SHAPES = tuple((re.compile(p, re.I), about) for p, about in (
    (rf"{_WHEN}{_IS}{_MY}next\s+{_NAME}{_END}", "when"),
    (rf"^when\s+(?:was|were)\s+{_MY}(?:last\s+)?{_NAME}{_END}", "last"),
    (rf"^when\s+did\s+i\s+last\s+(?:have|go\s+to|do)\s+{_NAME}{_END}", "last"),
    (rf"{_WHEN}\s+(?:does|do|will|did)\s+{_NAME}\s+(?:start|begin){_END}", "when"),
    (rf"{_WHEN}\s+(?:does|do|will|did)\s+{_NAME}\s+(?:end|finish|stop|be\s+(?:over|done)){_END}", "end"),
    (rf"{_WHEN}{_IS}{_NAME}\s+(?:over|done|finished){_END}", "end"),
    (rf"{_WHEN}{_IS}(?!(?:(?:the|my|our)\s+)?(?:next|first|last|earliest|it|that|this)\b){_NAME}{_END}", "when"),
    (rf"^where{_IS}(?!it\b|that\b|this\b){_NAME}{_END}", "where"),
    (rf"^how\s+long(?:{_IS}|\s+(?:does|will)\s+){_NAME}(?:\s+(?:last|take|be))?{_END}", "length"),
    (rf"^who(?:{_IS}|\s+)(?:coming\s+to|going\s+to|invited\s+to|joining|attending|at|in)\s+{_NAME}{_END}", "who"),
    (rf"^how\s+many\s+times\s+(?:do\s+i\s+have|am\s+i\s+(?:doing|at|going\s+to))\s+{_NAME}{_END}", "count"),
    (rf"^how\s+(?:long|many\s+(?:days|hours|weeks))\s+(?:is\s+(?:it\s+)?|are\s+(?:there\s+)?|do\s+i\s+have\s+)?(?:left\s+)?(?:un)?till?\s+{_NAME}{_END}", "when"),
    (rf"^when\s+(?:am|are|will|do)\s+(?:i|we)\s+(?:seeing|meeting|see|meet)(?:\s+with)?\s+(?:next\s+)?{_NAME}(?:\s+next)?{_END}", "when"),
    (rf"^when\s+did\s+(?:i|we)\s+last\s+(?:see|meet)(?:\s+with)?\s+{_NAME}{_END}", "last"),
    (rf"^(?:do\s+(?:i|we)\s+have|have\s+i\s+got|is\s+there|are\s+there)\s+(?:anything|something|any\s+plans|plans|any\s+meetings?|any\s+events?)\s+with\s+{_NAME}{_END}", "any"),
    (rf"^what(?:{_IS}|\s+(?:do\s+(?:i|we)\s+have|am\s+i\s+doing)\s+)(?:right\s+|straight\s+)?after\s+{_NAME}{_END}", "after"),
    (rf"^what(?:{_IS}|\s+(?:do\s+(?:i|we)\s+have|am\s+i\s+doing)\s+)(?:right\s+|just\s+)?before\s+{_NAME}{_END}", "before"),
    (rf"^who\s+(?:am|are)\s+(?:i|we)\s+(?:having\s+|doing\s+)?{_NAME}\s+with(?:\s+(?:on\s+)?(?:today|tonight|tomorrow|(?:sun|mon|tues|wednes|thurs|fri|satur)day))?{_END}", "who"),
    (rf"^did\s+(?:i|we)\s+(?:already\s+)?(?:add|book|schedule|put\s+in|save)\s+{_NAME}(?:\s+(?:already|yet))?{_END}", "any"),
    (rf"^is\s+(?:the|my|our)\s+(?P<name>[^?]+?)\s+at\s+{_THIS_OR_THAT}", "when"),
    (rf"^do\s+(?:i|we)\s+(?:still\s+)?have\s+(?!to\b){_NAME}{_END}", "any")))

_FREE = re.compile(r"^\s*(?:am\s+i|are\s+we)\s+(free|available|busy|booked)\b", re.I)
_GAPS = re.compile(r"^\s*(?:when|what\s+time)\s+(?:am\s+i|are\s+we)\s+(?:free|available)\b", re.I)
_LONG = r"(?:half\s+an\s+hour|(?:an?|one|two|three|four|\d+)(?:\s+and\s+a\s+half)?[\s-]+(?:hours?|minutes?|mins?))"
_A_GAP = rf"(?:(?:an?|any|some|enough|my\s+(?:first|next))\s+)?(?:free\s+|open\s+|spare\s+)?(?:time|slots?|hour|moment|gaps?)\b|{_LONG}"
#: asked for free time in other words: "do I have time for a run tomorrow", "find me an hour on monday"
_TIME_FOR = re.compile(
    rf"^(?:(?:when|where)\s+(?:do|will)\s+i\s+have\s+(?:{_A_GAP})|(?:when|where)\s+(?:can|could|should)\s+i\s+(?:fit|squeeze)\b"
    rf"|(?:do\s+i\s+have|have\s+i\s+got|is\s+there|are\s+there|find(?:\s+me)?)\s+(?:{_A_GAP})(?:\s+(?:free|open|for|to|on|this|next|today|tomorrow|in|between)\b|\s*[?.!]*$)"
    rf"|(?:what(?:'s|\s+is)|when(?:'s|\s+is))\s+my\s+(?:first|next)\s+(?:free|open)\s)", re.I)
#: "what can you do?" read today out, and "what is the weather tomorrow" tomorrow's events
OUT_OF_REACH = re.compile(r"^\s*(?:(?:so|hey|ok|okay)[,\s]+)*(?:(?P<help>(?:what\s+(?:can|could|do)\s+you\s+do|what\s+can\s+i\s+(?:say|ask)(?:\s+(?:to\s+)?you)?|help(?:\s+me)?|how\s+do\s+you\s+work)\s*[?.!]*$)"
                          r"|(?:what(?:'s|\s+is|\s+will)|how(?:'s|\s+is)|will|is|do\s+i\s+need)\s+(?:it\s+(?:going\s+to\s+(?:be\s+)?)?|the\s+|an?\s+)?(?:weather|temperature|forecast|rain(?:ing)?|snow(?:ing)?|umbrella)\b)", re.I)
#: answered by the clock and the Hebrew calendar, not by the events
CLOCK_AND_FEASTS = re.compile(r"^\s*(?:(?:so|hey|ok|okay)[,\s]+)*(?:(?P<time>what(?:'s|\s+is)?\s+(?:the\s+)?time(?:\s+is\s+it)?(?:\s+(?:now|right\s+now))?\s*[?.!]*$)"
                              r"|(?P<holiday>(?:what|when)(?:'s|\s+is)\s+the\s+next\s+(?:jewish\s+)?(?:(?P<fast>fast)|holiday|chag|yom\s+tov)\b)"
                              r"|(?P<shabbat>(?:when|what\s+time)(?:'s|\s+is|\s+does|\s+do)?\s+(?:candle[\s-]lighting|havdalah?|shabb(?:at|os|es)\s+(?:start|begin|come|end|finish|go|out|in|over|this)\w*)\b))", re.I)
_DATE_OF = re.compile(r"^what(?:'s|\s+is)?\s+(?:the\s+)?(?:date|day(?:\s+of\s+the\s+week)?)\s+(?:is\s+|will\s+it\s+be\s+|is\s+it\s+)?(?:on\s+)?(?:(?:this|next|the)\s+)?(?:today|tomorrow|\w+day|\d{1,2}(?:st|nd|rd|th)?(?:\s+(?:of\s+)?\w+)?|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?)\s*[?.!]*$", re.I)
_ON_DAY = r"(?=\s+(?:on|today|tomorrow|this|next)\b|[\s?.!]*$)"
_DAY_EDGE = re.compile(rf"^(?:when|what\s+time)\s+(?:(?:do|will|does)\s+(?:i|we|(?:my|the)\s+day)|am\s+i|are\s+we)\s+(start|begin|finish|end|done|finished|starting|finishing){_ON_DAY}", re.I)
_A_THING = r"(?:thing|event|meeting|appointment|plan)"
#: "what's my first thing on monday" was asked about 8 AM; "my last meeting" got the whole day
_FIRST_LAST = re.compile(rf"^(?:what|when)(?:'s|\s+is|\s+time\s+is)?\s+(?:my\s+|the\s+)?(first|last)\s+{_A_THING}(?:\s+(?:i\s+have|on\s+my\s+calendar))?{_ON_DAY}", re.I)
#: a question that opens like a sentence to be booked
WHO_OR_WHETHER = re.compile(rf"^\s*(?:is\s+(?:the|my|our)\s+[^?]+?\s+at\s+{_THIS_OR_THAT}|who\s+(?:am|are)\s+(?:i|we)\s+[^?]+?\s+with\b|did\s+(?:i|we)\s+(?:already\s+)?(?:add|book|schedule|put\s+in|save)\s)", re.I)
_SIDE = re.compile(r"\b(after|before)\s+(?:about\s+)?(\d{1,2}(?::\d\d)?\s*(?:[ap]\.?m\b\.?)?|noon|midday|lunch(?:time)?)(?!\s*(?:st|nd|rd|th|/|january|february|march|april|may|june|july|august|september|october|november|december)\b)", re.I)
_REST = re.compile(r"\b(?:left|remaining|the\s+rest\s+of|still\s+to\s+come)\b.*\b(?:today|tonight|day)\b", re.I)
#: a word that names no one thing on a calendar
_ANY = frozenset("""anything something nothing everything plans plan stuff things thing time free much many a an any lot
 going on the my our to of in at for and or it that this one else other work today tomorrow tonight first last next earliest
 morning afternoon evening night week weekend month day busy available task tasks todo todos reminder reminders list lists
 s set upcoming pending undone date dates saved ready scheduled new more due other current""".split())


_ON_A_LIST = re.compile(r"\s+(?:to|on|in)\s+(?:my|the|our)\s+(?:\w+\s+)?list\b")
_MEALS = frozenset({"breakfast", "brunch", "lunch", "dinner", "coffee", "drinks"})
#: "anything booked", "time for a coffee", "it take to boil an egg", "a lunch and if not book gym"
_NO_NAME = re.compile(r"^(?:any\w*|some\w*|every\w*|time|it|that|this|to)\b|\b(?:if|but|have|notifications?)\b")
#: what follows the name in a question: "where is my meeting located", "when is the match going to start"
_TAIL = re.compile(r"(?:\s+(?:being|held|located|scheduled|booked|planned|marked|starting|happening|taking\s+place|going\s+to\s+(?:start|be|end)|be|on|at|in|for))+$")


def asked(text: str, generic: frozenset | set = frozenset()) -> dict:
    """The schedule question's own fields: `about`, and the `title` it names. {} for a day read out whole."""
    low = re.sub(r"^\s*(?:hey|ok|okay|so|please|can\s+you\s+tell\s+me|tell\s+me)[\s,]+", "", (text or "").lower()).strip()
    if m := OUT_OF_REACH.search(low):
        return {"about": "help" if m["help"] else "weather"}
    if m := CLOCK_AND_FEASTS.search(low):
        return {"about": "fast" if m["fast"] else m.lastgroup}
    if m := _FREE.search(low):
        return {"about": "busy" if m[1] in ("busy", "booked") else "free"}
    if _GAPS.search(low) or _TIME_FOR.search(low):
        from assistant.intent.amounts import minutes
        long = re.search(_LONG, low)
        return {"about": "gaps", "minutes": minutes(long[0].replace("-", " ")) if long else None}
    if re.search(r"^(?:what|which)(?:'s|\s+is|\s+day\s+is|\s+are)?\s+(?:my\s+|the\s+)?(?:busiest\s+day|(?:day\s+)?(?:my\s+)?busiest)\b", low):
        return {"about": "busiest"}
    if m := _DAY_EDGE.search(low) or _FIRST_LAST.search(low):
        return {"about": "starts" if m[1].lower() in ("start", "begin", "starting", "first") else "ends", "at": None, "until": None}
    if _DATE_OF.search(low):
        return {"about": "date"}
    if _REST.search(low):
        return {"about": "rest"}
    for shape, about in _SHAPES:
        if m := shape.search(low):
            name = _without_its_day(_SIDE.sub(" ", _ON_A_LIST.sub("", m["name"])))
            if about in ("after", "before") and name in _MEALS:     # an hour of the day: `side`
                return {}
            if _NO_NAME.search(name) or set(re.findall(r"[a-z]+", name)) <= _ANY | (set(generic) - (_MEALS if about == "who" else set())):
                return {}
            return {"about": about, "title": name}
    return {}


def _without_its_day(name: str) -> str:
    from assistant.engine.segmentation.fastseg.fastseg import find_time_refs
    for ref in reversed(find_time_refs(name)):
        name = name[:ref.start] + name[ref.end:]
    name = re.sub(r"\b(?:this|next)\s+(?:week|weekend|month|year)\b", " ", name)
    return _TAIL.sub("", re.sub(r"\s+", " ", name).strip(" ,.")).removeprefix("'s ")


def side(text: str) -> dict:
    """"anything after 5 today", "what do I have before noon": the hours on that side."""
    if not (m := _SIDE.search(text or "")):
        return {}
    from assistant.engine.decompose_validate.resolve import resolve_clock
    at = "12:00" if m[2][0] in "nNmM" else "13:00" if m[2][0] in "lL" else resolve_clock(f"at {m[2]}")
    return {} if not at else {"about": None, **({"at": at, "until": "23:59"} if m[1].lower() == "after" else {"at": "00:00", "until": at})}
