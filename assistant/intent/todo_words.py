"""What people say about a to-do that is already there, and about when to-dos are
due: "make water the plants due on sunday", "what's due this week". Each was a new
to-do of those words, or the calendar read out (2026-12-26)."""
from __future__ import annotations

import datetime as dt
import re

_PLEASE = r"^\s*(?:please\s+)?"
_X = r"(?P<what>(?!(?:it|that|this|an?|new)\b)\S.*?)"
DUE = re.compile(_PLEASE + rf"(?:make|set|mark)\s+{_X}\s+(?:to\s+be\s+|as\s+)?due\s+(?=\S)", re.I)
TO_GENERAL = re.compile(_PLEASE + rf"move\s+{_X}\s+(?:back\s+)?(?:to|onto|into)\s+(?:my\s+|the\s+)?general(?:\s+(?:list|tasks?|to-?dos?))?[\s.!]*$", re.I)
NOTE = re.compile(_PLEASE + rf"add\s+(?:a\s+|another\s+)?note\s+(?:to|on)\s+(?:the\s+|my\s+)?{_X}\s*(?:,\s*)?(?:\s(?:saying|that\s+says|to\s+say)\s+(?:that\s+)?|:\s*)(?P<note>\S.*?)\s*$", re.I)
CHANGES = (DUE, TO_GENERAL, NOTE)
#: read once the words are known to be about a to-do: "move piano to friday" is an event's
TO_A_DAY = re.compile(_PLEASE + rf"(?:move|push|postpone|reschedule|shift|bump)\s+{_X}\s+(?:to|until|till)\s+(?=\S)", re.I)
#: said about the to-do, not its name: "finish the slides high priority due monday"
_ON_THE_END = re.compile(r"(?:\s*,)?\s+(?:(?:with\s+|as\s+)?(?:an?\s+)?(?:high|medium|low|top)[\s-]+priority|(?:it['\u2019]?s\s+)?(?:very\s+|really\s+)?urgent(?:ly)?|due(?:\s+(?:on|by))?)\s*$", re.I)
_AT_THE_START = re.compile(r"^\s*(?:(?:urgent(?:ly)?|important)\s*[:,]\s*|(?:urgent(?:ly)?|(?:high|medium|low|top)[\s-]+priority)\s*[:,]?\s+(?=(?P<verb>[a-z]+)\s+\S))", re.I)

WHAT_IS_DUE = re.compile(r"^\s*(?:(?:what|which|anything|is\s+anything|do\s+i\s+have\s+anything)\b(?:(?!\bdue\s+date\b).)*\bdue\b(?!\s+date))", re.I)
TO_BUY = re.compile(r"^\s*what\s+(?:else\s+)?(?:do|should|must)\s+(?:i|we)\s+(?:still\s+)?(?:(?:need|have)\s+to\s+)?(?:buy|get\s+(?:from|at)\s+the\s+(?:shops?|store|supermarket|grocery\s+store))\b[^?]{0,20}[?.!]*$", re.I)
#: "do i have anything urgent" and "what did i finish today" read the calendar out (2026-12-26)
URGENT = re.compile(r"^\s*(?:(?:what|which|show\s+me|give\s+me|list)\b[^?]{0,30}?|(?:do\s+i\s+have\s+|is\s+there\s+|have\s+i\s+got\s+)?(?:anything|something|any\s+(?:tasks?|to-?\s?dos?|things?)))\s+"
                    r"(?:(?:is|are|that(?:'s|\s+is|\s+are))\s+)?(?:really\s+|very\s+|most\s+)?(?:urgent|important|high[\s-]+priority)(?:\s+(?:tasks?|to-?\s?dos?|things?))?(?:\s+(?:today|now|on\s+my\s+lists?|right\s+now))?\s*[?.!]*$", re.I)
FINISHED = re.compile(r"^\s*(?:what|which\s+(?:tasks?|to-?\s?dos?))\s+(?:(?:tasks?|to-?\s?dos?)\s+)?(?:did|have)\s+i\s+(?:already\s+)?(?:finish(?:ed)?|complete[d]?|tick(?:ed)?\s+off|check(?:ed)?\s+off|get\s+done|got(?:ten)?\s+done)\b[^?]{0,30}[?.!]*$", re.I)
ASKS = (WHAT_IS_DUE, TO_BUY, URGENT, FINISHED)


def change(text: str, day: str | None) -> dict:
    """The update's own fields; {} when the words change nothing here."""
    if m := NOTE.match(text or ""):
        return {"match_title": m["what"], "new_notes": m["note"]}
    if m := TO_GENERAL.match(text or ""):
        return {"match_title": m["what"], "new_list": "general"}
    if (m := DUE.match(text or "")) and day:
        return {"match_title": m["what"], "new_due_date": day}
    if (m := TO_A_DAY.match(text or "")) and day:
        return {"match_title": m["what"], "new_due_date": day}
    return {}


def bare_title(title: str) -> str:
    from assistant.intent.list_split import ACTION_VERBS
    title = re.sub(r"^\s*(?:an?\s+)?(?:new\s+)?to[- ]?do\s+to\s+(?=\S)", "", title, flags=re.I)
    if (m := _AT_THE_START.match(title)) and title[m.end():].strip() and (not m["verb"] or m["verb"].lower() in ACTION_VERBS):
        title = title[m.end():]
    while (cut := _ON_THE_END.sub("", title)) != title and cut.strip():
        title = cut
    return title


def onto_a_tag(text: str, titles: list[str]) -> tuple[list[str], str] | None:
    """"add eggs to groceries": (the titles without it, the tag), when they have such a tag."""
    m = re.match(_PLEASE + r"(?:add|put)\s+\S.*\s(?:to|on|onto)\s+(?:my\s+|the\s+)?(?P<tag>[\w-]+)[\s.!]*$", text or "", re.I)
    if not m or not titles:
        return None
    from assistant.actions.todo.tagging import resolve_tags
    if not resolve_tags([m["tag"]]):
        return None
    cut = re.sub(rf"\s+(?:to|on|onto)\s+(?:my\s+|the\s+)?{re.escape(m['tag'])}\s*$", "", titles[-1], flags=re.I)
    return ([*titles[:-1], cut], m["tag"]) if cut.strip() and cut != titles[-1] else None


def asked(text: str, day: str | None, today: dt.date) -> dict:
    """The question's own fields."""
    if TO_BUY.match(text or ""):
        return {"tag": "groceries", "list_name": "all"}
    if URGENT.match(text or ""):
        return {"urgent": True, "list_name": "all"}
    done = bool(FINISHED.match(text or ""))
    if not done and not WHAT_IS_DUE.match(text or ""):
        return {}
    from assistant.intent.day_range import asked as days
    got = days(text, today)
    first, last = got.get("date"), got.get("last")
    if not first and "week" in got.get("scope", ""):
        from assistant.actions.calendar.action import _week_start
        from assistant.config import load_config
        start = _week_start(today, load_config()) + dt.timedelta(days=7 * got["scope"].startswith("next"))
        first, last = max(start, today).isoformat(), (start + dt.timedelta(days=6)).isoformat()
    elif not first and "month" in got.get("scope", ""):
        start = today.replace(day=1)
        start = (start + dt.timedelta(days=32)).replace(day=1) if got["scope"].startswith("next") else start
        first, last = max(start, today).isoformat(), ((start + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)).isoformat()
    if done:                                            # with no day said, this week so far
        sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
        if re.search(r"\blast\s+week\b", text, re.I):
            return {"finished": ((sunday - dt.timedelta(days=7)).isoformat(), (sunday - dt.timedelta(days=1)).isoformat()), "list_name": "all"}
        one = today.isoformat() if re.search(r"\btoday\b", text, re.I) else day if not re.search(r"\bweek\b", text, re.I) else None
        return {"finished": (one or sunday.isoformat(), one or today.isoformat()), "list_name": "all"}
    first = first or day or (today.isoformat() if re.search(r"\b(?:today|now|tonight)\b", text, re.I) else None)
    return {"due": (first or today.isoformat(), last or first or "9999-12-31"), "list_name": "all"}
