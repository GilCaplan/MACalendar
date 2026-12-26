"""A follow-up says "it": the last thing touched, by name (2026-12-26).

After "add an eye test on tuesday at 3", "make it 5" was a to-do called "make it
5", "make it urgent" one called "it urgent", and "delete it" found nothing, while
the same words with the name in them all worked. So the name goes in, and which
row it is goes to the actions (`context.meant`): another "eye test" is never the
one changed. Only the one-clause changes below, and only within `FRESH_S`.
"""
from __future__ import annotations

import re

from assistant.intent.amounts import AMOUNT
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
_MEANT = re.compile(rf"{_OPENER}(?:i\s+meant\s+(?:to\s+say\s+)?|not\s+(?:on\s+|at\s+)?(?:{_DAY}|{_CLOCK})[\s,]+(?:but\s+)?|(?<=no\s)|(?<=no,\s)|(?<=actually\s)|(?<=actually,\s)|(?=at\s))(?:on\s+|at\s+)?(?P<to>{_DAY}|{_CLOCK})[\s.!]*$", re.I)
_IS_AT = re.compile(rf"{_OPENER}(?:it'?s|it\s+is)\s+(?:at|in)\s+(?P<where>\S.*)$", re.I)
#: "at Cafe Birch", said on its own after a booking
_AT = re.compile(rf"^\s*(?:(?:and|oh|sorry)[\s,]+)*(?:at|in)\s+(?P<where>(?!{_CLOCK}\b|(?:the|an?|about)\s+(?:morning|afternoon|evening|end|hour|minute|week|month|day)|half|quarter)[a-z][\w'&.-]*(?:\s+[\w'&.-]+){{0,4}}?)[\s.!]*$", re.I)
#: "cancel the monday one", of several just added
_DAY_ONE = re.compile(rf"{_OPENER}(?P<verb>delete|cancel|remove|move|push|reschedule)\s+the\s+(?P<day>{_DAY})(?:'s)?\s+one(?P<rest>\s+to\s+\S[^,;]*)?[\s.!]*$", re.I)
#: what a change can be about; "make it blue" is none of them
_KNOWN = re.compile(rf"\d|\b(?:{_DAY}|an?|half|hours?|minutes?|noon|midnight|morning|evening|week|month|priority|due|done|end|start|to|by)\b", re.I)
_REPEATS = re.compile(r"\b(?:every|each|repeat\w*|recurring|daily|weekly|monthly|yearly|all[- ]day)\b", re.I)
#: a name the words around it would be read into: it stays "it"
_AWKWARD = re.compile(r"[,;:?\d]|\b(?:and|then|to|at|on|by|from|before|after|every|today|tomorrow|tonight|(?:sun|mon|tues|wednes|thurs|fri|satur)day)\b", re.I)


_ASKS = re.compile(rf"{_OPENER}(?P<head>when|where|how\s+long|who(?:\s+is|'s)\s+(?:coming\s+to|at|in))(?P<be>\s+(?:is|was)|'s)?\s+(?:it|that)\s*[?.!]*$", re.I)
_CALL = re.compile(rf"{_OPENER}call\s+(?:it|that)\s+(?!off\b|a\s+day)(?P<new>\S.*)$", re.I)
_ALL = re.compile(rf"{_OPENER}(?P<verb>[a-z]+(?:\s+off)?)\s+(?:them|those|both|(?:both|all|the\s+two)\s+of\s+(?:them|those)|them\s+(?:both|all))\b(?P<rest>.*)$", re.I)
_AGAIN = re.compile(r"^\s*(?:(?:and|also|then|ok(?:ay)?)[\s,]+)*(?:(?:add|book|put|schedule|do|make)\s+)?(?:(?:it(?=\s+again)|(?:the\s+)?same(?!\s+time\b)(?:\s+(?:thing|event|one))?|another(?:\s+one)?|one\s+more)(?:\s+again)?|again|(?:at\s+)?(?:the\s+)?same\s+time|(?<=and\s))"
                    rf"\s*(?:on\s+|for\s+)?(?P<day>{_DAY}|next\s+week)(?:\s+at\s+(?P<at>{_CLOCK}))?[\s.!]*$", re.I)
_WITH_THEM = re.compile(r"^\s*(?:(?:and|oh|also)[\s,]+)*with\s+(?P<who>(?!(?:it|that|them|the|a|an)\b)[a-z][\w'-]*(?:\s+and\s+[a-z][\w'-]*)?)(?:\s+(?:too|as\s+well|also))?[\s.!]*$", re.I)
_FOR_LONG = re.compile(rf"^\s*(?:(?:and|oh|actually)[\s,]+)*for\s+(?P<long>{AMOUNT})[\s.!]*$", re.I)
_AND_DAY = re.compile(rf"^\s*(?:and|and\s+what\s+about|how\s+about)\s+(?:on\s+|for\s+)?(?P<day>{_DAY}|next\s+week)[\s?.!]*$", re.I)
_QUESTION = re.compile(r"^\s*(?:what|when|where|who|how|which|am\s+i|do\s+i|is|are|show|list)\b", re.I)
_ADDS = re.compile(r"^\s*(?:add|buy|get|put)\b", re.I)
_MORE = re.compile(r"^\s*(?:oh\s+)?(?:and|also|plus)[\s,]+(?:also\s+)?(?P<what>(?!(?:that|this|then|so|thanks?|thank|done|ok|okay|no|yes|please|now|you|i|we|it|the|what|when|where|how|who|move|delete|cancel|remove|remind|mark|make|change|set|add)\b)[a-z]+(?:\s+[a-z]+){0,2})[\s.!]*$", re.I)


def is_follow_up(text: str) -> bool:
    """"And bread" is two words of nothing, unless milk was just added."""
    return _read(ContextMemory(), text) is not None


def name_it(text: str) -> str:
    """`text` with the names of the last things touched for "it", "them" and "the
    same", and those rows noted as the ones meant; else as it was."""
    ctx = ContextMemory()
    got = _read(ctx, text)
    said, ctx.meant = got or (_renamed(_two_of_them(_called_off(text))), ())
    ctx.starts(said, asked=bool(_QUESTION.match(said)))
    return said


def _read(ctx, text: str) -> tuple[str, tuple] | None:
    if (day := _AND_DAY.match(text)) and ctx.asked:
        return f"what about {day['day']}", ()
    last = ctx.latest(FRESH_S)
    if not last:
        return None
    if m := _ALL.match(text):
        rows = ctx.group
        verb, rest = m["verb"], m["rest"].rstrip(" .!")
        if not 2 <= len(rows) <= 5 or any(_AWKWARD.search(r[2]) for r in rows) or verb.lower() in ("add", "invite", "remind"):
            return None
        each = [_reworded(f"{verb} it{rest}", kind, title) for kind, _, title in rows]
        return (" and ".join(each), tuple(r[:2] for r in rows)) if all(each) else None
    kind, row_id, title = last
    if _AWKWARD.search(title):
        return None
    if kind == "todo" and _ADDS.match(ctx.said) and (m := _MORE.match(text)) and not _AWKWARD.search(m["what"]):
        where = re.search(r"\s+to\s+(?:my|the)\s+[\w\s-]*list$", ctx.said, re.I)
        return f"add {m['what']}{where[0] if where else ' to my list'}", ()
    if kind == "event" and (m := _DAY_ONE.match(text)):
        return f"{m['verb']} {title} on {m['day']}{m['rest'] or ''}", ()       # another of that name: not the one last touched
    if kind == "event" and (m := re.match(r"^\s*(?:and\s+)?what\s+time\s+(?!is\s+it[\s?.!]*$)(?P<be>does|is)\s+(?:it|that)(?P<what>\s+(?:start|end|finish|begin|over))?[\s?.!]*$", text, re.I)):
        return f"what time {m['be']} {title}{m['what'] or ''}", ((kind, row_id),)
    if kind == "event" and (m := _WITH_THEM.match(text)):       # refused, with why; "with ruth too" made a to-do "Meeting with Ruth"
        return f"add {m['who']} to {title}", ((kind, row_id),)
    if kind == "event" and (m := _FOR_LONG.match(text)):
        return f"make {title} {m['long']} long", ((kind, row_id),)
    if kind == "event" and (m := _AGAIN.match(text)):
        said = _once_more(row_id, title, m["day"], m["at"])
        return (said, ()) if said else None
    parts = re.split(r"\s*,?\s+and\s+(?=(?:then\s+)?[a-z]+\s+(?:it|that)\b)", text, flags=re.I)
    each = [_reworded(p, kind, title) for p in parts]
    return (" and ".join(each), ((kind, row_id),)) if all(each) else None


def _once_more(row_id: int, title: str, day: str, at: str | None) -> str | None:
    """"Same time on thursday": the event again, on that day."""
    from assistant.db import get_db
    row = get_db().get_event(row_id)
    if not row or row.get("recurrence") or not row.get("start_time"):
        return None
    if day.lower() == "next week":
        import datetime as dt
        on = dt.date.fromisoformat(row["date"]) + dt.timedelta(days=7)
        day = f"{on:%B} {on.day}, {on.year}"
    when = f"at {at}" if at else f"from {row['start_time']} to {row['end_time']}" if row.get("end_time") else f"at {row['start_time']}"
    return f"add {title} on {day} {when}"


_TWO = re.compile(rf"^(?P<lead>\s*(?:please\s+)?(?:delete|cancel|remove|mark|move|push|reschedule|postpone|tick\s+off|check\s+off)\s+)(?P<names>[^,;?]+?(?:,\s*[^,;?]+?)*,?\s+and\s+[^,;?]+?)(?P<tail>\s+(?:as\s+(?:done|complete[d]?)|(?:off|from)\s+(?:my|the)\s+[\w\s-]*(?:list|calendar)|(?:on\s+)?{_DAY}(?:\s+\d{{4}}-\d\d-\d\d)?|(?:to|by|until)\s+\S.*))?[\s.!]*$", re.I)


_THEN_NEW = re.compile(r"^(?P<first>\s*(?:please\s+)?(?:delete|cancel|remove)\s+[^;?]+?)(?P<then>,?\s+(?:and|then)\s+(?:then\s+)?(?:add|book|schedule|create)\s.*)$", re.I)


def _two_of_them(text: str) -> str:
    """"Delete eye test and yoga" took off the first and never said so of the second
    (2026-12-26). When both are names on the calendar or a list, it is two requests;
    one thing called "milk and eggs" stays one."""
    if more := _THEN_NEW.match(text):               # "delete piano and yoga and add gym at 7"
        return _two_of_them(more["first"]) + more["then"]
    if not (m := _TWO.match(text)):
        return text
    names = [re.sub(r"^(?:the|my)\s+", "", n.strip(), flags=re.I) for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m["names"]) if n.strip()]
    from assistant import clock
    from assistant.db import get_db
    db = get_db()
    events = {_plain(t) for t in db.upcoming_event_titles(clock.today().isoformat())}
    todos = {_plain(t["title"]) for t in db.get_todos(include_completed=False)}
    from assistant.common.naming import says

    def named(n: str) -> set:
        """The titles it names: itself, or the one it is part of ("piano" for Piano lesson)."""
        whole = {t for t in events | todos if t == _plain(n)}
        return whole or {t for t in events | todos if len(n) > 2 and says(_plain(n), t)}
    lead, tail = m["lead"].strip(), m["tail"] or ""
    known = [len(named(n)) == 1 for n in names]
    # one of them on the calendar and the other nowhere: both asked for, so the other is said not to be found
    some = any(known) and re.search(r"(?:delete|cancel|remove)$", lead, re.I) and all(k or len(n.split()) == 1 and not named(n) for k, n in zip(known, names))
    if len(names) < 2 or named(m["names"]) or not (all(known) or some):
        return text
    drops = re.search(r"(?:delete|cancel|remove)$", lead, re.I) and not tail
    # said the way each list's own reader finds a name best
    return " and ".join(f"{lead} the {n}{tail}" if named(n) <= events else f"{lead} {n}{' from my list' if drops else tail}" for n in names)


_OFF = re.compile(rf"^\s*(?:(?:the|my|our)\s+)?(?P<what>[^,;:.?!]+?)(?:'s|\s+is|\s+are)\s+(?:off|not\s+happening|called\s+off)(?P<day>\s+(?:on\s+)?{_DAY})?[\s.!]*$", re.I)


def _called_off(text: str) -> str:
    """"Dinner with Tomas is off": to be cancelled, when one coming event has every word of it."""
    if not (m := _OFF.match(text)):
        return text
    from assistant import clock
    from assistant.common.naming import says
    from assistant.db import get_db
    titles = {_plain(t) for t in get_db().upcoming_event_titles(clock.today().isoformat())}
    fits = [t for t in titles if all(says(w, t) for w in _plain(m["what"]).split())]
    return f"cancel {m['what']}{m['day'] or ''}" if len(fits) == 1 else text


_INTO = re.compile(r"^\s*(?:please\s+)?(?:change|turn)\s+(?P<old>[^,;?]+?)\s+(?:in)?to\s+(?P<new>[a-z][^,;?]*?)[\s.!]*$", re.I)


_A_TIME = re.compile(rf"\d|\b(?:{_DAY}|hours?|minutes?|noon|midnight|morning|afternoon|evening|night|week|month|due|done|end|start)\b", re.I)


def _renamed(text: str) -> str:
    """"Change the haircut to beard trim": another name, when that is one of theirs and
    the new one says no time, place in a list, or anything else to set."""
    if not (m := _INTO.match(text)) or _A_TIME.search(m["new"]) or _REPEATS.search(m["new"]) or re.search(r"\b(?:priority|urgent|list|calendar|and\s+(?:move|add|delete))\b", m["new"], re.I):
        return text
    from assistant import clock
    from assistant.db import get_db
    db = get_db()
    ours = [*db.upcoming_event_titles(clock.today().isoformat()), *(t["title"] for t in db.get_todos(include_completed=False))]
    return f"rename {m['old']} to {re.sub(r'^an? ', '', m['new'], flags=re.I)}" if _plain(m["old"]) in map(_plain, ours) else text


def _plain(title: str) -> str:
    return " ".join(re.findall(r"\w+", re.sub(r"^(?:the|my|an?)\s+", "", title.strip().lower())))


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
    if kind == "event" and (m := _AT.match(text)):
        return f"set the location of {title} to {m['where']}"
    if m := _ASKS.match(text):
        return f"{m['head']}{m['be'] or ''} {title}" if kind == "event" else None
    if m := _CALL.match(text):
        return f"rename {title} to {m['new']}"
    if not (m := _CHANGE.match(text)):
        return None
    verb, rest = re.sub(r"\s+", " ", m["verb"].lower()), m["rest"].rstrip(" .!")
    if re.search(r",|\band\b(?!\s+a\s+(?:half|quarter))", rest, re.I):
        return None                                         # more than one ask, or "…, the one from today"
    if verb in ("tick", "cross", "tick off", "check off", "cross off"):
        return f"mark {title} as done" if not rest or re.match(r"\s+off\b", rest, re.I) else None
    if verb in ("delete", "cancel", "remove", "scratch"):
        # "delete this" may be the one on the screen
        return f"delete {title}{' from my list' if kind == 'todo' else ''}" if not rest and not m["it"].lower().startswith("this") else None
    if clock := re.match(rf"\s+(?:to\s+|at\s+)?(?P<at>{_CLOCK})(?P<day>\s+on\s+\S.*)?$", rest, re.I):
        # "make it 3" of a to-do is how many, not when
        return f"move {title} to {clock['at']}{clock['day'] or ''}" if kind == "event" else None
    if verb in ("make", "set", "change", "switch") and (on := re.match(rf"\s+(?:to\s+|on\s+|for\s+)?(?P<day>{_DAY})(?P<at>\s+(?:at|from)\s+\S.*)?$", rest, re.I)):
        # "actually make it tuesday" made a second one, on tuesday (2026-12-26)
        return f"move {title} to {on['day']}{on['at'] or ''}" if kind == "event" else f"make {title} due {on['day']}"
    if later := re.match(r"\s+(?:to\s+)?(?:the\s+(?P<a>week|day)\s+after|an?\s+(?P<b>week|day)\s+later)$", rest, re.I):
        return f"postpone {title} by a {later['a'] or later['b']}"
    if verb == "make" and re.match(r"\s+(?:up\s+)?to\s+(?!\d)[a-z]", rest, re.I) and not re.match(rf"\s+to\s+{_DAY}", rest, re.I):
        return None                                         # "make it to the gym by 7"
    if verb in ("make", "mark", "set") and re.match(r"\s+(?:as\s+)?(?:urgent|important)$", rest, re.I):
        return f"make {title} high priority"
    return f"{verb} {title}{rest}" if _KNOWN.search(rest) and not _REPEATS.search(rest) or verb == "rename" and rest else None
