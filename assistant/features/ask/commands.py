"""What starts with a slash in Ask's box: `/action`, `/help` and look-ups that
need no model.

Ask still changes nothing itself. `/action` hands the words back to the screen
that sent them (`run` in the view), which passes them to the engine as typed
text, the way "Do it" does, and writes down what the engine answered (`ran`).
`/help` and a command that does not exist are only shown: they never go to the
model. An action goes as one line, so "move it to five" has something to mean."""
from __future__ import annotations

import datetime as _dt
import re

from assistant.features.ask import cards as _cards
from assistant.features.ask import question as _words
from assistant.features.ask import tools as _tools

#: how a turn is kept out of the model's view: shown only, or told in one line
SHOWN, ACTED = "shown", "acted"
#: a look-up run by hand that the model is given (lookups.py); switched off it is SHOWN
LOOKED = "looked"

#: name -> (what comes after it, what it does). The order they are shown in.
COMMANDS = {
    "action": ("what to do", "Do something, like a spoken command: add, move, delete, repeat"),
    "event": ("what and when", "Add an event"),
    "task": ("what, and by when", "Add a to-do"),
    "today": ("", "What's on today"),
    "tomorrow": ("", "What's on tomorrow"),
    "week": ("", "What's on this week"),
    "free": ("a day or a week", "Free time; this week if you don't say"),
    "todos": ("", "Your open to-dos"),
    "find": ("a name", "When it's next, and when it last was"),
    "clashes": ("a day or a week", "Events at the same time; this week if you don't say"),
    "mcp": ("a look-up", "Run one of the model's look-ups yourself, from a form: no model"),
    "compact": ("", "Shorten this conversation: older messages become short notes the model keeps"),
    "clear": ("", "Start fresh here: the model forgets what was said, and you still see it"),
    "new": ("", "Start a new conversation"),
    "rename": ("a name", "Name this conversation"),
    "help": ("", "Show this list"),
}
#: how the engine is told: its own words for each
_SAID = {"action": "{}", "event": "schedule {}", "task": "add a task to {}"}
_NEEDS = {"action", "event", "task", "find", "rename"}
_EXAMPLE = {"action": "move the dentist to Friday at 10", "event": "dentist Friday at 10", "task": "buy milk tomorrow",
            "find": "dentist", "rename": "Planning the week"}
_SLASH = re.compile(r"/([A-Za-z]+)(?:\s+(.*))?$", re.S)
MAX_COMMAND = 200


CLEARED = ("Done. I no longer read anything above this line, so tell me again what matters. It stays here for you to read; "
           "to get it back, branch from a message above.")


def options() -> list[dict]:
    """The commands as a screen offers them while one is typed."""
    return [{"name": n, "takes": takes, "about": about} for n, (takes, about) in COMMANDS.items()]


def read(text: str) -> tuple[str, str] | None:
    """(name, the rest) of a slash command, or None for a question."""
    m = _SLASH.match(text.strip())
    return (m[1].lower(), " ".join((m[2] or "").split())) if m else None


def help_text() -> str:
    return "\n".join(["Start with a slash to do or look something up. Anything else is a question.", "",
                      *(f"/{n}{f' [{takes}]' if takes else ''}: {about}" for n, (takes, about) in COMMANDS.items()), "",
                      f"For example: /action {_EXAMPLE['action']}"])


def refused(name: str, rest: str) -> str:
    """Why this one cannot run, in words, or ""."""
    if name not in COMMANDS:
        return f"There is no /{name[:20]}. Type /help to see what there is."
    if name in _NEEDS and not rest:
        return f"Say what after it. For example: /{name} {_EXAMPLE[name]}"
    if name in _SAID and len(rest) > MAX_COMMAND - 20:
        return f"That is too long for one command. Keep it under {MAX_COMMAND - 20} characters."
    return ""


def for_engine(name: str, rest: str) -> str:
    """The words the engine is given, or "" for a command that is not its."""
    return _SAID[name].format(rest) if name in _SAID else ""


def look(db, tabs: dict, name: str, rest: str, today: _dt.date) -> tuple[str, dict | None]:
    """(the answer, its list) of a look-up, read by code."""
    week = (today, today + _dt.timedelta(days=(5 - today.weekday()) % 7))          # to Saturday, as "this week" is
    needs = "tasks" if name == "todos" else "calendar"
    if not tabs.get(needs, _tools.DEFAULT_TABS.get(needs)):
        return f"MAChatbot may not read {'your to-dos' if needs == 'tasks' else 'the calendar'}: it is switched off in MAChatbot's settings.", None
    if name == "find":
        got = _tools.run(db, "find", {"query": rest}, tabs, today)
        card = _cards.build(db, tabs, None, [("find", {"query": rest}, got)], today)
        if got.get("the_next_one"):
            said = f"Next: {got['the_next_one']}."
        elif got.get("rows"):
            last = got["rows"][0]
            said = f"Nothing coming. The last one was {last['date']}."
        else:
            said = f"Nothing called \u201c{rest[:60]}\u201d in the year behind or the year ahead."
        return _cards.days_in_words(said, today), card
    if name == "todos":
        asked = {"kind": "todos", "from": "", "to": ""}
        card = _cards.build(db, tabs, asked, [], today)
        return _cards.said(asked, card), card
    days = {"today": (today, today), "tomorrow": (today + _dt.timedelta(days=1),) * 2, "week": week}.get(name) or (
        _words.days_in(rest, today) if rest else week)
    if not days:
        return f"I don't know which days \u201c{rest[:60]}\u201d is. Try a weekday, \u201ctomorrow\u201d or \u201cnext week\u201d.", None
    a, b = days[0].isoformat(), days[1].isoformat()
    found = []
    if name == "clashes":
        got = _tools.run(db, "clashes", {"from": a, "to": b}, tabs, today)
        if not got.get("rows"):
            return f"Nothing clashes, {_tools.days_said(*days)}.", None
        found = [("clashes", {"from": a, "to": b}, got)]
        said = "; ".join(f"{r['first']} and {r['second']} on {r['day']}" for r in got["rows"][:3])
        said += f"; and {len(got['rows']) - 3} more." if len(got["rows"]) > 3 else "."
    asked = {"kind": "free" if name == "free" else "events", "from": a, "to": b}
    card = _cards.build(db, tabs, asked, found, today)
    return said if name == "clashes" else _cards.said(asked, card), card
