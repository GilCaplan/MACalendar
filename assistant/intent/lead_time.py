"""Spoken lead-times — "remind me 30 minutes before", "with a 15 minute
reminder" — pulled out of a command into a number of minutes.

Lives in `intent/` because BOTH readers need it and the layering runs one
way (engine → intent): the deep track's decompose stage strips it per item,
and FastRule strips it during normalization. It used to live only in
decompose, which is why FastRule failed 100% of the lead-time rows in the
7,200 dataset's train half — the clause ate the title and the command
routed as a bare "remind me" todo with nothing in it.

Stripping it early also protects a later rule: validate's until/through
logic would read the bare surviving "before" as a recurrence-end marker.
"""
from __future__ import annotations

import re

#: "…and give me a heads-up half an hour before" / "with a 15 minute
#: reminder" / "remind me 2 hours before/ahead" / "remind me 5 minutes
#: before about X" (the `about` form is what FastRule sees most).
CLAUSE = re.compile(
    r"[,;]?\s*(?:and\s+)?(?:(?:please\s+)?(?:give me|send me|i want|i'd like)\s+"
    # "give me a shout / a nudge / a bell" — the UK asks (2026-09-25)
    r"(?:a\s+)?(?:heads[- ]?up|reminder|alert|shout|nudge|buzz|bell)\s+|"
    # "notify me / ping me 5 minutes before" and "set a reminder 15 minutes
    # before for X" (2026-09-25): 34 of the 49 lead times the TRAIN half's
    # reader missed were these two wordings.
    r"(?:set|add|create|put)\s+(?:up\s+)?(?:a\s+|an\s+)?(?:reminder|alert|notification)\s+|"
    r"(?:remind|alert|notify|ping|buzz|nudge|warn)\s+me\s+|"
    r"with\s+(?:an?\s+)?(?:reminder|alert)\s+(?=(?:an?|one|two|half|\d+)\b)|with\s+(?:a\s+)?)"
    r"(?:of it\s+|about it\s+)?"
    r"(?P<n>\d+|a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|half an?|quarter of an?)?\s*"
    r"(?P<u>minutes?|mins?|hours?|hrs?|days?|weeks?)\s*"
    r"(?:(?:reminder|heads[- ]?up|alert)"
    r"(?:\s+(?:before(?:hand)?|ahead(?:\s+of\s+(?:time|it))?|earlier|in advance))?"
    r"|(?:before(?:hand)?|ahead(?:\s+of\s+(?:time|it))?|earlier|in advance))\b\.?",
    re.I)

#: "remind me to refill the prescription 30 minutes before": the lead time at
#: the END, with the task between it and the frame (15 of the 49 TRAIN misses).
#: Only when the command is framed as a reminder, so "leave 30 minutes before"
#: in an ordinary sentence is left alone.
TRAIL = re.compile(
    r"[,;]?\s+(?P<n>\d+|a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|half an?|quarter of an?)\s*"
    r"(?P<u>minutes?|mins?|hours?|hrs?|days?|weeks?)\s+"
    r"(?:before(?:hand)?|ahead(?:\s+of\s+(?:time|it))?|earlier|in advance)\s*\.?\s*$", re.I)
#: "two hours before conference call at 8:30pm, ping me": the lead time FRONTED
#: and the ask it belongs to at the END. Neither half alone is a lead time —
#: "30 minutes before the talk" can be when a thing happens — so both must be
#: there. The FastRule 7,200 TRAIN half left 'before conference call ping me'
#: as the title and set no reminder (2026-09-25).
FRONTED = re.compile(
    r"^\s*(?P<n>\d+|a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|half an?|quarter of an?)\s*"
    r"(?P<u>minutes?|mins?|hours?|hrs?|days?|weeks?)\s+"
    r"(?:before(?:hand)?|ahead(?:\s+of)?|in\s+advance(?:\s+of)?)\s+", re.I)
_FRONTED_ASK = re.compile(
    r"[,;]?\s*(?:and\s+)?(?:(?:ping|remind|notify|alert|buzz|nudge|warn)\s+me|"
    r"(?:give|send)\s+me\s+an?\s+(?:shout|nudge|buzz|bell|heads[- ]?up|reminder|alert))"
    r"\s*[.!]?\s*$", re.I)
#: Any ASK for a nudge, not only "remind me": "alert me about the dentist …
#: 30 minutes before", "give me a shout about standup … 15 mins before" kept
#: their lead time in the title and set no reminder (2026-09-25).
_REMINDER_FRAME = re.compile(
    r"\b(?:remind|alert|notify|ping|buzz|nudge|warn)\s+me\b|\breminder\b|"
    r"\b(?:give|send)\s+me\s+an?\s+(?:shout|nudge|buzz|bell|heads[- ]?up|alert)\b", re.I)

_NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
              "fifteen": 15, "twenty": 20, "thirty": 30,
              "half a": 30, "half an": 30, "quarter of a": 15, "quarter of an": 15}

#: what's left after the clause is cut, when the speaker said "…before ABOUT x"
_LEADING_ABOUT = re.compile(r"^\s*(?:about|of|for)\s+", re.I)
_COURTESY = re.compile(r"^(?:please|kindly|can you|could you|hey)\s+", re.I)
#: does the remainder still open with something the router can key on?
_HAS_LEADING_VERB = re.compile(
    r"^\s*(?:add|book|schedule|create|put|set|plan|make|remind|buy|get|pick|"
    r"call|email|remove|delete|cancel|drop|clear|move|reschedule|update|"
    r"rename|change|mark|complete|finish|check|what|when|show|list)\b", re.I)


#: "remind me an hour before the eye test": counted from an event already there, with no
#: day or hour of its own. Read as something new, it booked a second eye test (2026-12-26).
COUNTS_BACK = re.compile(
    r"^\s*(?:(?:hey|ok|okay|please|can\s+you|could\s+you)[,\s]+)*(?:remind\s+me|(?:set|add|create|make|give\s+me|put)\s+(?:me\s+)?(?:an?\s+)?(?:reminder|alert|heads[- ]?up))\s+"
    r"(?:(?:the|an?|one|two|three|four|five|ten|fifteen|twenty|thirty|half\s+an|\d+)\s+)?(?:minutes?|mins?|hours?|hrs?|days?|nights?|evening|morning|weeks?)\s+before\s+"
    r"(?!(?:i|we|it|that|this|about|for|to|noon|midnight|sunset|bed(?:time)?)\b)"
    r"(?!.*(?:\d|\b(?:today|tonight|tomorrow|noon|midnight|(?!birthday|holiday)\w+day|week|month|every|and|then|january|february|march|april|may|june|july|august|september|october|november|december)\b))"
    r"(?P<name>\S+(?:\s+\S+){0,8}?)\s*[.!]?\s*$", re.I)


def split(text: str, restore_verb: bool = False,
          trailing: bool = False) -> tuple[str, int | None]:
    """(text without the lead-time clause, minutes) — or (text, None).

    Returns the ORIGINAL text unchanged when the clause IS the whole command
    ("remind me in 5 minutes" is a request, not a lead time on something
    else), so a caller can always use the returned text safely.

    `restore_verb` is FastRule's need, not decompose's: FastRule routes on a
    verb, so a remainder like "product demo tonight" has nothing to key on
    and gets the pinned convention's verb restored. Decompose wants the
    item's own words untouched — its kind was already decided upstream —
    so it leaves this off.
    """
    m = CLAUSE.search(text)
    # TRAIL only where the caller holds the WHOLE command (the front door).
    # Decompose calls this on an item's words JOINED to its time — "book
    # physical therapy and remind me THE 30TH AT 9:15 10 minutes before" — and
    # there the trailing form matched, the time words stayed in the item, and
    # the title became '30th' (12 rows on Board D, 2026-09-25).
    if not m and trailing and _REMINDER_FRAME.search(text or ""):
        m = TRAIL.search(text)
    cut = (m.start(), m.end()) if m else None
    if not m:
        m, ask = FRONTED.match(text or ""), _FRONTED_ASK.search(text or "")
        if not (m and ask and ask.start() > m.end()):
            return text, None
        cut = None
    if not m:
        return text, None
    raw = (m.group("n") or "one").lower().strip()
    unit = (m.group("u") or "").lower()
    # DAYS and WEEKS too (2026-09-25): "remind me a week before" was not a
    # lead time at all, so the clause stayed in the command and FastRule
    # built a second to-do titled 'before'.
    per_unit = (1440 if unit.startswith("day") else 10080 if unit.startswith("week")
                else 60 if unit.startswith(("hour", "hr")) else 1)
    if raw in _NUM_WORDS:
        n = _NUM_WORDS[raw]
        if raw.startswith(("half", "quarter")) and unit.startswith(("hour", "hr")):
            pass                                  # already minutes
        else:
            n *= per_unit
    else:
        try:
            n = int(raw)
        except ValueError:
            return text, None
        n *= per_unit
    rest = ((text[:cut[0]] + " " + text[cut[1]:]) if cut
            else text[m.end():ask.start()]).strip(" ,;")
    rest = _LEADING_ABOUT.sub("", rest).strip()
    rest = _COURTESY.sub("", rest).strip()
    if len(rest.split()) < 2:
        return text, None                          # the clause WAS the command
    # "remind me 15 minutes before about X" leaves a bare noun phrase with no
    # verb to route on. The pinned project convention is that a reminder
    # ABOUT an occasion is a CALENDAR entry, so say so explicitly rather than
    # leaving the router nothing to work with.
    if restore_verb and not _HAS_LEADING_VERB.match(rest):
        rest = "book " + rest
    # Capped at four weeks, not one day: the deep path's resolver has read
    # "a week before" as 10080 all along, and a day cap made the two tracks
    # disagree about the same sentence.
    return rest, max(1, min(40320, n))
