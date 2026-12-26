"""What is checked in an answer before it is kept: a change said but not offered, a time
that is in none of the data, its own instructions read out, a look-up written as text."""
from __future__ import annotations

import json
import re


def recites(text: str, prompt: str) -> bool:
    """Does an answer read this app's own instructions out? Twelve words in a
    row that are in them, which no answer about a day has by chance."""
    rules = " ".join(re.findall(r"\w+", prompt.split("\nTheir data as it is", 1)[0].split("\nThe data they picked", 1)[0].lower()))
    words = re.findall(r"\w+", text.lower())
    return any(" ".join(words[i:i + 12]) in rules for i in range(len(words) - 11))


ANY_HOUR = "An hour that is not in a list of events is free, also before 08:00 and after 22:00."


# ---------------------------------------------------------------- one answer
#: "I've proposed moving...": a claim that needs an offer behind it. Seen live
#: (2026-12-21): the model copied its own earlier wording and never called
#: propose, so there was no button to press.
CLAIM = re.compile(r"\bI(?:'ve|\u2019ve| have)?\s+(?:just\s+|already\s+)?(?:proposed|offered|moved|added|booked|"
                    r"scheduled|rescheduled|created|deleted|cancell?ed|removed|changed|updated)\b", re.I)
CLAIMED = ("You said a change was offered, but you did not call propose, so there is nothing to confirm. "
            "If they asked for a change, call propose now. If they did not, answer again without saying so.")
#: "Reply to Noa by Monday": "I'll let you know by Monday", which it will not
PROMISE = re.compile(r"\bI(?:'ll|\u2019ll| will) (?:let you know|remind you|get back to you)\b[^.!\n]*[.!]?", re.I)
#: no claim after "I'm allergic to nuts", but one after "we're not doing the planning"
NOTED = re.compile(r"\bI(?:'ve|\u2019ve| have|'ll|\u2019ll| will)?\s+(?:just\s+)?(?:noted?|made a note|taken note|make a note|mark(?:ed)?)\b", re.I)
OFF = ("(They are calling something off. If it is in their data, call propose with \"cancel\" and its name, and \"series\" after it if they said series. "
       "If it is not there, say you find nothing by that name.)")
ANOTHER = ("Not offered: that is not the thing they named. If nothing in the data has the name they said, tell them you can't "
           "find it, naming it as they did, and call propose for nothing else.")
#: it looked and found nothing to move: no button to move it is put under that
NOT_THERE = re.compile(r"\b(?:(?:can't|can\u2019t|cannot|couldn't|couldn\u2019t|could not|don't|don\u2019t|do not|didn't|didn\u2019t|did not) (?:find|see)|"
                       r"(?:there (?:is|are)|there's) no|nothing (?:called|by that name))\b", re.I)
#: an event's fields copied behind its name: "delete Piano lesson (at Room 4; category Personal)"
FIELDS = re.compile(r"\s*\((?:at|with|category|reminder|to-do|notes:) [^()]*\)$")
#: a question asked in the same breath is no part of the command: "add bread to my list and tell me what's on"
ASKED_TOO = re.compile(r"\s*,?\s+(?:and|then|and then|also)\s+(?:also\s+)?(?:(?:tell|show|let) (?:me|us)|what|when|where|who|how|is|are|do|does)\b.*$"
                       r"|\s*,\s*(?:does|do|is|will|would|did) (?:that|it|this|anything|i|we)\b.*$", re.I | re.S)
PLACE = re.compile(r"\b(?:place|location|venue|address)\b", re.I)
UNNAMED = ("Not offered: the command says \"it\". Call propose again with the whole command: the name of the thing, and its day and "
           "time as they are after the change. If it was only offered so far, write that same offer with the change in it.")
HOUR = "Not offered: they said another hour than {}. Call propose again with the hour they said, even if it clashes, and say so if it does."
SWAP = ("Not offered: a swap is not one command. Call propose twice, a move each: its name and the hour the other one has now.")
_OFFERS = {"moved": "move", "added": "add", "booked": "book", "scheduled": "schedule", "rescheduled": "reschedule", "created": "create",
           "deleted": "delete", "cancelled": "cancel", "canceled": "cancel", "removed": "remove", "changed": "change", "updated": "update"}
_DID = re.compile(rf"\bI(?:'ve|\u2019ve| have)?\s+(?:just\s+|already\s+)?({'|'.join(_OFFERS)})\b", re.I)
BY_ITS_NAME = "What you offered is not called what they said: say its own name, and ask whether that is the one."
TIMES = re.compile(r"\b(\d{1,2}):(\d\d)\b(?:\s*([ap])\.?m\b)?|\b(\d{1,2})\s*([ap])\.?m\b", re.I)
UNREAD = ("Your answer says {}, which is in none of the data and not in what they said. Look again at the data "
           "and write the whole answer again with the right times. If you worked it out from what is there, keep it.")


def command(said, asked: str = "") -> str:
    """An offered command as the engine is to get it."""
    text = ASKED_TOO.sub("", FIELDS.sub("", " ".join(str(said or "").split())))[:200]
    if PLACE.search(asked) and not PLACE.search(text) and (m := re.match(r"(?:change|move|update|set) (?:the )?(.+?) to ([^\d]+)$", text, re.I)):
        return f"change the location of {m[1]} to {m[2]}"      # "change Dinner to Cafe Birch" renamed the dinner (2026-12-26)
    for h in re.findall(r"\b(?:at|to) (\d{1,2})\b(?! ?(?:[:.]\d|[ap]\.?m|o'clock))", asked):      # "dinner to 8" as 8:00 is the morning's
        text = re.sub(rf"\b0?{h}:00\b(?!\s*[ap]\.?m)", h, text, count=1)
    return text


def other_hour(said: str, asked: str) -> str:
    """The hour of an offered command when they said another: "move the kickoff to 5" was
    offered as 16:30, the end of what it clashed with (2026-12-26)."""
    hours = {int(n) % 12 for n in re.findall(r"\b(?:at|to|from|by|make it) (\d{1,2})\b(?!(?:st|nd|rd|th)\b| (?:min|day|week|hour|people))", asked, re.I)}
    got = next(iter(times(said).items()), None)
    return got[1] if hours and got and int(got[0][:2]) % 12 not in hours else ""


def offered_in(text: str) -> str:
    """The command an answer says it has offered, when it never called for it."""
    m = re.search(r"\bI(?:'ve|\u2019ve| have) offered to ((?:book|add|schedule|move|cancel|delete|rename|change|set|make|reschedule|remove) [^.\n]{3,150})", text)
    return m[1].strip() if m and not re.match(r"\w+ (?:it|that|this|them)\b", m[1]) else ""


def only_offered(text: str) -> str:
    """"I've added bread" over a button that has yet to be pressed: said as the offer it is."""
    return _DID.sub(lambda m: f"I've offered to {_OFFERS[m[1].lower()]}", text)


def times(text: str) -> dict[str, str]:
    """{"16:00": "4 pm"}: the clock times in a text, as they were written."""
    out = {}
    for m in TIMES.finditer(text):
        h, half = int(m[1] or m[4]), (m[3] or m[5] or "").lower()
        h = h % 12 + 12 * (half == "p") if half else h
        out[f"{h:02d}:{m[2] or '00'}"] = m[0]
    return out


def unread(text: str, messages: list[dict]) -> list[str]:
    """Times an answer gives that are in nothing the model was given: not the
    data, not their words. What the model said itself, the complaint about it and
    the app's own hours are not that (a wrong time said twice passed, 2026-12-25)."""
    given = " ".join(str(m.get("content") or "").replace(ANY_HOUR, "") for m in messages
                     if m["role"] != "assistant" and not str(m.get("content") or "").startswith(UNREAD[:16]))
    known = times(given)
    # "could I meet at 4?" and an answer of 16:00 agree
    bare = {int(n) for m in messages if m["role"] == "user" for n in re.findall(r"\b(\d{1,2})\b", m["content"])}
    return [said for t, said in times(text).items() if t not in known and int(t[:2]) % 12 not in {b % 12 for b in bare if b <= 24}]


NOT_OFFERED = "(No change was offered or made. Ask again, saying what to change and how.)"


#: the line that picks the list under an answer, with no answer
ONLY_SHOW = re.compile(r"^\W*SHOW\b[^\n]*$", re.I)


def written_call(text: str) -> dict | None:
    """A tool call a small model wrote out as its answer
    ({"name": "events", "parameters": {...}}), as the call it meant."""
    if not text.startswith('{"name"'):
        return None
    try:
        got = json.loads(text)
        args = got.get("parameters") or got.get("arguments") or {}
        return {"function": {"name": str(got["name"]), "arguments": args if isinstance(args, dict) else {}}}
    except (ValueError, KeyError, AttributeError):
        return {"function": {"name": "", "arguments": {}}}
