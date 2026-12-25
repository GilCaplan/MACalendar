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
    (rf"^do\s+(?:i|we)\s+(?:still\s+)?have\s+(?!to\b){_NAME}{_END}", "any")))

_FREE = re.compile(r"^\s*(?:am\s+i|are\s+we)\s+(free|available|busy|booked)\b", re.I)
_GAPS = re.compile(r"^\s*(?:when|what\s+time)\s+(?:am\s+i|are\s+we)\s+(?:free|available)\b", re.I)
_REST = re.compile(r"\b(?:left|remaining|the\s+rest\s+of|still\s+to\s+come)\b.*\b(?:today|tonight|day)\b", re.I)
#: a word that names no one thing on a calendar
_ANY = frozenset("""anything something nothing everything plans plan stuff things thing time free much many a an any lot
 going on the my our to of in at for and or it that this one else other work today tomorrow tonight first last next earliest
 morning afternoon evening night week weekend month day busy available task tasks todo todos reminder reminders list lists
 s set upcoming pending undone date dates saved ready scheduled new more due other current""".split())


#: "anything booked", "time for a coffee", "it take to boil an egg", "a lunch and if not book gym"
_NO_NAME = re.compile(r"^(?:any\w*|some\w*|every\w*|time|it|that|this|to)\b|\b(?:if|but|have|notifications?)\b")
#: what follows the name in a question: "where is my meeting located", "when is the match going to start"
_TAIL = re.compile(r"(?:\s+(?:being|held|located|scheduled|booked|planned|marked|starting|happening|taking\s+place|going\s+to\s+(?:start|be|end)|be|on|at|in|for))+$")


def asked(text: str, generic: frozenset | set = frozenset()) -> dict:
    """The schedule question's own fields: `about`, and the `title` it names. {} for a day read out whole."""
    low = re.sub(r"^\s*(?:hey|ok|okay|so|please|can\s+you\s+tell\s+me|tell\s+me)[\s,]+", "", (text or "").lower()).strip()
    if m := _FREE.search(low):
        return {"about": "busy" if m[1] in ("busy", "booked") else "free"}
    if _GAPS.search(low):
        return {"about": "gaps"}
    if _REST.search(low):
        return {"about": "rest"}
    for shape, about in _SHAPES:
        if m := shape.search(low):
            name = _without_its_day(m["name"])
            if _NO_NAME.search(name) or set(re.findall(r"[a-z]+", name)) <= _ANY | set(generic):
                return {}
            return {"about": about, "title": name}
    return {}


def _without_its_day(name: str) -> str:
    from assistant.engine.segmentation.fastseg.fastseg import find_time_refs
    for ref in reversed(find_time_refs(name)):
        name = name[:ref.start] + name[ref.end:]
    name = re.sub(r"\b(?:this|next)\s+(?:week|weekend|month|year)\b", " ", name)
    return _TAIL.sub("", re.sub(r"\s+", " ", name).strip(" ,.")).removeprefix("'s ")
