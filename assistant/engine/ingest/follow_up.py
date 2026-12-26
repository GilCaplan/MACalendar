"""A follow-up says "it": the last thing touched, by name (2026-12-26).

After "add an eye test on tuesday at 3", "make it 5" was a to-do called "make it
5", "make it urgent" one called "it urgent", and "delete it" found nothing, while
the same words with the name in them all worked. So the name goes in, and which
row it is goes to the actions (`context.meant`): another "eye test" is never the
one changed. Only the one-clause changes below, and only within `FRESH_S`.
"""
from __future__ import annotations

import re

from assistant.intent.context import ContextMemory

FRESH_S = 600

_LAST = r"(?:(?:the\s+)?(?:last|latest)\s+(?:thing|one|event|task|to-?\s?do)(?:\s+(?:that\s+)?(?:i|you)(?:\s+just)?\s+(?:added|made|created|booked|put\s+in))?|(?:the\s+one|what|the\s+(?:event|task|to-?\s?do))\s+(?:that\s+)?(?:i|you)\s+just\s+(?:added|made|created|booked|put\s+in))"
_IT = rf"(?:it|{_LAST}|(?:that|this)(?:\s+(?:one|event|appointment|meeting|task|to-?\s?do))?(?=\s*[.!]*$|\s+(?:(?:to|by|for|on|at|as|an?|due|done|off|urgent|high|low)\b|\d)))"
_OPENER = r"^\s*(?:(?:that'?s\s+(?:wrong|not\s+right)|not\s+that|no|nope|actually|sorry|wait|oh|ok(?:ay)?|and|then|also|now|please|can\s+you|could\s+you)[\s,]+)*"
_CLOCK = r"(?:\d{1,2}(?::\d\d)?(?:\s?[ap]\.?m\.?)?|noon|midnight)"
_CHANGE = re.compile(rf"{_OPENER}(?P<verb>make|move|push|shift|bump|change|set|switch|rename|extend|shorten|postpone|delay|reschedule|delete|cancel|remove|scratch|mark|tick\s+off|check\s+off|cross\s+off|tick|cross)\s+(?P<it>{_IT})(?P<rest>(?:\s.*)?)$", re.I)
_DUE = re.compile(rf"{_OPENER}(?:it'?s|it\s+is|that'?s)\s+due\s+(?P<when>\S.*)$", re.I)
_PLACE = re.compile(rf"{_OPENER}(?:set|change|make)\s+(?:the\s+|its\s+)(?:location|place|address)\s+(?:to\s+|is\s+)?(?!of\b)(?P<where>\S.*)$", re.I)
_DAY = r"(?:today|tomorrow|(?:(?:next|this)\s+)?(?:sun|mon|tues|wednes|thurs|fri|satur)day)"
#: "sorry, I meant 4", "not tuesday, wednesday": the change, with no verb in it
_MEANT = re.compile(rf"{_OPENER}(?:i\s+meant\s+(?:to\s+say\s+)?|not\s+(?:on\s+|at\s+)?(?:{_DAY}|{_CLOCK})[\s,]+(?:but\s+)?)(?:on\s+|at\s+)?(?P<to>{_DAY}|{_CLOCK})[\s.!]*$", re.I)
_IS_AT = re.compile(rf"{_OPENER}(?:it'?s|it\s+is)\s+(?:at|in)\s+(?P<where>\S.*)$", re.I)
#: what a change can be about; "make it blue" is none of them
_KNOWN = re.compile(rf"\d|\b(?:{_DAY}|an?|half|hours?|minutes?|noon|midnight|morning|evening|week|month|priority|due|done|end|start|to|by)\b", re.I)
_REPEATS = re.compile(r"\b(?:every|each|repeat\w*|recurring|daily|weekly|monthly|yearly|all[- ]day)\b", re.I)
#: a name the words around it would be read into: it stays "it"
_AWKWARD = re.compile(r"[,;:?\d]|\b(?:and|then|to|at|on|by|from|before|after|every|today|tomorrow|tonight|(?:sun|mon|tues|wednes|thurs|fri|satur)day)\b", re.I)


def name_it(text: str) -> str:
    """`text` with the last thing's name for "it", and that row noted as the one meant."""
    ctx = ContextMemory()
    ctx.meant = None
    last = ctx.latest(FRESH_S)
    if not last:
        return text
    kind, row_id, title = last
    named = _reworded(text, kind, title)
    if named is None or _AWKWARD.search(title):
        return text
    ctx.meant = (kind, row_id)
    return named


def _reworded(text: str, kind: str, title: str) -> str | None:
    if m := _DUE.match(text):
        return f"make {title} due {m['when']}" if kind == "todo" else None
    if m := _PLACE.match(text):
        return f"set the location of {title} to {m['where']}" if kind == "event" else None
    if m := _MEANT.match(text):
        if kind == "event":
            return f"move {title} to {m['to']}"
        return f"make {title} due {m['to']}" if re.fullmatch(_DAY, m["to"], re.I) else None
    if m := _IS_AT.match(text):
        if kind != "event":
            return None
        return f"move {title} to {m['where']}" if re.fullmatch(_CLOCK, m["where"].strip(" .!"), re.I) else f"set the location of {title} to {m['where']}"
    if not (m := _CHANGE.match(text)):
        return None
    verb, rest = re.sub(r"\s+", " ", m["verb"].lower()), m["rest"].rstrip(" .!")
    if re.search(r",|\band\b(?!\s+a\s+(?:half|quarter))", rest, re.I):
        return None                                         # more than one ask, or "…, the one from today"
    if verb in ("tick", "cross", "tick off", "check off", "cross off"):
        return f"mark {title} as done" if not rest or re.match(r"\s+off\b", rest, re.I) else None
    if verb in ("delete", "cancel", "remove", "scratch"):
        # "delete this" may be the one on the screen
        return f"delete {title}" if not rest and not m["it"].lower().startswith("this") else None
    if clock := re.match(rf"\s+(?:to\s+|at\s+)?(?P<at>{_CLOCK})(?P<day>\s+on\s+\S.*)?$", rest, re.I):
        # "make it 3" of a to-do is how many, not when
        return f"move {title} to {clock['at']}{clock['day'] or ''}" if kind == "event" else None
    if later := re.match(r"\s+(?:to\s+)?(?:the\s+(?P<a>week|day)\s+after|an?\s+(?P<b>week|day)\s+later)$", rest, re.I):
        return f"postpone {title} by a {later['a'] or later['b']}"
    if verb == "make" and re.match(r"\s+(?:up\s+)?to\s+(?!\d)[a-z]", rest, re.I) and not re.match(rf"\s+to\s+{_DAY}", rest, re.I):
        return None                                         # "make it to the gym by 7"
    if verb in ("make", "mark", "set") and re.match(r"\s+(?:as\s+)?(?:urgent|important)$", rest, re.I):
        return f"make {title} high priority"
    return f"{verb} {title}{rest}" if _KNOWN.search(rest) and not _REPEATS.search(rest) or verb == "rename" and rest else None
