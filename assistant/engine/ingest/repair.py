"""Step 1 — transcript repair.

Contract (see DOCUMENTATION/ENGINE.md):
  reads   state.raw_text, state.source, state.supports_edit
  writes  state.text, state.corrections, state.needs_edit, state.ignored,
          trace steps (VOCAB)

The stage owns everything between "what Whisper wrote" and "words worth
parsing": trailing stop keywords go, false starts are declared trivial (and
never remembered — recording one teaches the model junk is normal), the
personal vocabulary repairs what it is confident about, and what it is *not*
confident about is surfaced — as `needs_edit` when the client can show an
editor and the setting asks for one, as advisory `uncertain_words` otherwise.
"""

from __future__ import annotations

import logging
import re

from assistant.engine.ingest.follow_up import is_follow_up, name_it
from assistant.engine.state import EngineState

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Stop keywords ("execute", "done" …) end a recording; they are not content.
# These lived in pipeline.py while the GUI parsed for itself; the engine owns
# them now and the GUI imports from here.
# ---------------------------------------------------------------------------

# Longest first so "set events" beats "set event".
_BUILTIN_STOP_PATTERNS = [
    r"\bset\s+events?\b",
    r"\bexecute\b",
    r"\bxq\b",        # STT mishearing of "execute"
    # "done" ends a recording — unless it is the COMPLETION the command is
    # about: "mark pay rent as done", "the report is done", "it's done".
    # Peeled, those lost the one word that made them a completion and were
    # misread or refused (found 2026-09-24). Across every corpus in the repo
    # 53 transcripts end in "done", all after one of these four words and
    # every one of them a completion; real speech ends in "done" 0 times in
    # 4,199, because it is peeled at recording time as well.
    r"(?<!\bas\s)(?<!\bnot\s)(?<!\bis\s)(?<!\bare\s)(?<!\ball\s)(?<!\bit's\s)(?<!\bthat's\s)\bdone\b",
    r"\bstop\b",
    r"\bsubmit\b",
    r"\bconfirm\b",
    r"\bthat'?s?\s+it\b",
    r"\bok\s+go\b",
]


def build_stop_re(extra_phrases: list[str] | None = None) -> re.Pattern[str]:
    """Stop-keyword regex from built-ins plus user-configured phrases."""
    patterns = list(_BUILTIN_STOP_PATTERNS)
    for phrase in (extra_phrases or []):
        phrase = phrase.strip()
        if not phrase:
            continue
        escaped = r"\s+".join(re.escape(w) for w in phrase.split())
        patterns.append(r"\b" + escaped + r"\b")
    combined = r"[\s,.!?]*(?:" + "|".join(patterns) + r")[\s,.!?]*$"
    return re.compile(combined, re.IGNORECASE)


_STOP_RE = build_stop_re()


#: COMMAND FRAMES, and the mishearings of them that real speech produces.
#:
#: This is ingest's FIRST job — deterministic repair of bad transcription —
#: and it is separate from the second, the speaker's own vocabulary. "remind
#: me to" is not personal: every speaker says it, and the routing depends on
#: it (`_ROUTE_OVERRIDES` matches `remind me\s+`), so a mangled frame is
#: misrouted for everyone. A per-user alias was the wrong shelf for it.
#:
#: Measured in `dataset/realspeech/realspeech_1200.jsonl`: 174 clean
#: occurrences of the frame, and 20 damaged ones in exactly two shapes —
#: "remind MITT to" (10) and "REWIND me to" (10).
#:
#: THE GUARD IS THE WHOLE THREE-TOKEN SHAPE, plus a look-ahead. "rewind" is an
#: ordinary word and the frame is the only thing that makes it a mishearing:
#:
#:     "rewind the video to the start"   untouched — no "me"
#:     "rewind me to the start"          untouched — "to THE", not "to <verb>"
#:     "rewind me to call the plumber"   repaired  — the frame, and a verb
#:
#: That second exclusion is why the look-ahead exists: without it the repair
#: eats a real sentence, which is the failure this file is most careful about.
_A_DAY = r"(?:(?:next|this)\s+)?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow)"
_DIGIT_HOUR = r"(?:\d{1,2}(?::\d\d)?(?:\s?[ap]\.?m\b\.?)?|noon|midnight)"
#: how a question or a command opens: these are not somebody telling us news
_ASKS = (r"(?:is|was|has|are|if|why|when|what|who|which|did|does|do|can|could|will|i|we|it|he|she|they|you|"
         r"add|remind|note|tell|say|write|book|schedule|create|make|set|put|change|update|mark|show|check|move|cancel|delete)\b")
_AN_HOUR = r"(?:(?:a\s+)?quarter|ten|five|twenty|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half)"
from assistant.intent.amounts import AMOUNT as _AMOUNT


def _two_days() -> str:
    from datetime import timedelta

    from assistant import clock
    return " and ".join(f"{clock.today() + timedelta(days=n):%A}".lower() for n in (1, 2))


def _both_ends(name: str, start: str, end: str, day: str = "") -> str:
    """A bare end is after its start: 9 to 11 in the morning, 4 to 6 in the afternoon."""
    if end.isdigit() and int(end) < 13:
        end += "am" if re.fullmatch(r"\d+(?::\d\d)?(?:\s?am)?", start, re.I) and 8 <= int(re.match(r"\d+", start)[0]) < int(end) < 12 else "pm"
    return f"move {name} to {day}{start} and extend {name} until {end}"


def _in_digits(part: str | None, side: str | None, hour: str) -> str:
    """"quarter", "to", "nine" is 8:45."""
    words = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
    hour = str(words.index(hour.lower()) + 1) if hour.lower() in words else hour
    if not part or ":" in hour:
        return hour
    minutes = 30 if part.lower() == "half" else 15
    return f"{hour}:{minutes}" if side.lower() == "past" else f"{(int(hour) - 2) % 12 + 1}:{60 - minutes}"


_FRAME_REPAIRS = [
    (re.compile(r"^\s*((?:please\s+)?)bump\s+(?!into\b|up\b|.*\bpriority\b)(?=\S.*\s(?:to|by|until|till)\s)", re.I), r"\1move "),
    # "put the dentist at 10 on monday not 9" booked a "dentist not 9" (2026-12-26)
    (re.compile(rf"^\s*(?:please\s+)?(?:put|have|make)\s+((?:the|my)\s+\S+(?:\s+\S+){{0,3}}?)\s+(?:at\s+)?(\d[\d:]*(?:\s?[ap]m)?)(\s+(?:on\s+)?{_A_DAY})?,?\s+(?:and\s+)?(?:not|instead\s+of|rather\s+than)\s+(?:at\s+)?\d[\d:]*(?:\s?[ap]m)?[\s.!]*$", re.I),
     lambda m: f"move {m[1]}{m[3] or ''} to {m[2]}"),
    (re.compile(r"^\s*(?:please\s+)?(?:extend|stretch)\s+((?:the\s+|my\s+)?\S+(?:\s+\S+){0,3}?)\s+(?:until|till|to)\s+(\d[\d:]*(?:\s?[ap]m)?|noon)[\s.!]*$", re.I), r"make \1 end at \2"),
    (re.compile(r"^\s*remind\s+me\s+((?:on\s+(?:my|the)\s+way\s+(?:home|to\s+work|back)|when\s+i(?:'m|\s+am|\s+get)\s+(?:home|to\s+work|back|at\s+work)))\s*,?\s+to\s+(\S.*?)[\s.!]*$", re.I), r"remind me to \2 \1"),
    # "delete physio and delete yoga": one verb for both, as "delete physio and yoga" is read
    (re.compile(r"^(\s*(?:please\s+)?(delete|cancel|remove)\s+(?!.*\b(?:day|today|tonight|tomorrow|week|\w+day|list|from|at|on)\b)\S+(?:\s+\S+){0,3}?)\s*,?\s+and\s+(?:then\s+)?\2\s+(?=\S+(?:\s+\S+){0,3}[\s.!]*$)", re.I), r"\1 and "),
    # work still to do, with what comes after it: "finish the slides and send them to tomas" ticked another to-do
    (re.compile(r"^\s*(?:please\s+)?(finish|complete)\s+((?:the|my)\s+\S.*?\s+(?:and|then)\s+(?:then\s+)?[a-z]+\s+(?:it|them)\b)", re.I), r"remind me to \1 \2"),
    (re.compile(rf"^\s*is\s+((?:on\s+)?{_A_DAY}(?:\s+(?:morning|afternoon|evening|night))?)\s+free[\s?.!]*$", re.I),
     lambda m: "am i free " + (m[1] if re.match(r"on\b|to", m[1], re.I) else f"on {m[1]}")),
    (re.compile(r"\b(this\s+week|today|tomorrow)\s+only(?=[\s.!]*$)", re.I), r"\1"),
    # "remind me on friday that rent is due" was a to-do called "rent is"
    (re.compile(r"^(\s*(?:please\s+)?remind\s+me\s+(?:[^,;]*?\s)?)that\s+((?:(?:the|my|our)\s+)?[^,;]*?)\s+(?:is|are)\s+due[\s.!]*$", re.I), r"\1about \2"),
    # "... and remind me the day before" was an event of its own
    (re.compile(r"\b(remind\s+me)\s+the\s+(?:day|night)\s+before(?=[\s.!]*$)", re.I), r"\1 a day before"),
    # five ways of saying it is off: each was filed as a to-do, or booked
    (re.compile(r"^\s*(?:please\s+)?(?:take|get)\s+((?:the|my)\s+\S.*?)\s+(?:out\s+of|off(?:\s+of)?)\s+(?=(?:my|the)\s+(?:calendar|diary|agenda|schedule)\b)", re.I), r"remove \1 from "),
    (re.compile(r"^\s*(?:i|we)\s+(?:don['\u2019]?t|do\s+not)\s+need\s+(?!to\b)((?:the|my|our)\s+[^,;?]+?)\s+any\s?more[\s.!]*$", re.I), r"cancel \1"),
    (re.compile(r"^\s*(?:we|i)(?:['\u2019]re|['\u2019]m|\s+are|\s+am)\s+not\s+doing\s+((?:the|my|our)\s+[^,;?]+?)(?:\s+any\s?more)?[\s.!]*$", re.I), r"cancel \1"),
    (re.compile(r"^\s*(?:please\s+)?forget\s+(?:about\s+)?((?:the|my|our)\s+[^,;?]+?)[\s.!]*$", re.I), r"cancel \1"),
    (re.compile(r"^\s*(?:there(?:['\u2019]s|\s+is)\s+)?no\s+need\s+to\s+([a-z]+\s+[^,;?]+?)(?:\s+any\s?more)?[\s.!]*$", re.I), r"remove \1 from my list"),
    # "at 8:45 and 9 in the morning": the first was in the evening
    (re.compile(r"\bat\s+(?:(half|quarter)\s+(past|to)\s+)?(\d{1,2}(?::\d\d)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+and\s+(?:at\s+)?(\d{1,2}(?::\d\d)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+in\s+the\s+(morning|afternoon|evening)\b", re.I),
     lambda m: f"at {_in_digits(m[1], m[2], m[3])} in the {m[5]} and at {_in_digits(None, None, m[4])} in the {m[5]}"),
    # "longer by 15 minutes" made it 15 minutes long
    (re.compile(rf"^(\s*(?:please\s+)?make\s+\S.*?)\s+(longer|shorter)\s+by\s+({_AMOUNT})", re.I), r"\1 \3 \2"),
    # "a weekly call with tomas on wednesdays" was a series called "tomas"
    (re.compile(r"\b(an?)\s+weekly\s+(\S+(?:\s+(?!on\b)\S+){0,5}?)\s+on\s+((?:sun|mon|tues|wednes|thurs|fri|satur)day)s?\b(?!\s*(?:,|and\b|or\b|&))", re.I), r"\1 \2 every \3"),
    # "january 15 lands at 11pm" was read as from 15:00 to 23:00, on the 1st
    (re.compile(r"\b((?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}(?:st|nd|rd|th)?),?\s+(?:and\s+)?(?:landing|arriving|lands|arrives)\s+at\s+(?=\d)", re.I), r"\1 at "),
    # "tuesday 19:30 90 minutes" lasted an hour
    (re.compile(r"\b(\d{1,2}:\d\d(?:\s?[ap]m)?|\d{1,2}\s?[ap]m)\s+((?:\d{1,3}|an|one|two|three|half\s+an)\s+(?:minutes|mins|hours?|hrs?))(?=\s*(?:$|[,.;]|with\b|at\b|on\b|in\b(?!\s+advance)))", re.I), r"\1 for \2"),
    # the journey is not known, the hour it starts is; this listed the whole day
    (re.compile(r"^\s*(?:what\s+time|when)\s+(?:do|should|must)\s+(?:i|we)\s+(?:(?:need|have)\s+to\s+)?(?:leave|set\s+off|head\s+out)\s+for\s+(?=(?:the|my|our)\s+\S)", re.I), "when is "),
    # two printed hours are a timetable's: "train at 8:10 arriving 9:35" left at 20:10 (Gil, 2026-12-26)
    (re.compile(r"\b(?:at\s+|from\s+)?0?([1-9]:\d\d),?\s+(?:and\s+)?(?:landing|arriving|lands|arrives|getting\s+(?:in|there))\s+(?:at\s+)?(\d{1,2}:\d\d)(?!\s?[ap]\.?m\b)", re.I),
     lambda m: f"from {m[1]} to {m[2]}" if re.search(r"\b(?:afternoon|evening|night|tonight)\b", m.string, re.I) else f"from {m[1]} am to {int(m[2].split(':')[0]):02d}:{m[2].split(':')[1]}" + (" am" if int(m[2].split(':')[0]) < 12 else "")),
    # the arrival is the end: "flight at 6:40am landing 11:05" ended after an hour (2026-12-26)
    (re.compile(r"\b(?:at\s+|from\s+)?(\d{1,2}(?::\d\d)?(?:\s?[ap]\.?m\b\.?)?),?\s+(?:and\s+)?(?:landing|arriving|lands|arrives|getting\s+(?:in|there))\s+(?:at\s+)?(\d{1,2}(?::\d\d)?(?:\s?[ap]\.?m\b\.?)?)(?!\s*(?:st|nd|rd|th|/|january|february|march|april|may|june|july|august|september|october|november|december)\b)", re.I), r"from \1 to \2"),
    (re.compile(r"^\s*(train|bus|ferry|flight)\s+to\s+(?=\S.*\bfrom\s+\d\S*(?:\s[ap]m)?\s+to\s+\d)", re.I), r"add \1 to "),
    # "i'm away january 24 until the 28th"
    (re.compile(rf"^\s*(?:i\s*['\u2019]?m|i\s+am|we\s*['\u2019]?re|we\s+are)\s+(?:going\s+to\s+be\s+)?(?:on\s+)?(away|abroad|vacation|holiday|out\s+of\s+(?:the\s+)?office)\s+(?=\S.*(?:\d|{_A_DAY}))", re.I), r"add \1 "),
    # "reading" and "walk" begin a question or a command, and were no name for anything
    (re.compile(rf"^\s*reading\s+(?=(?:on\s+|at\s+\d|for\s+{_AMOUNT}|{_A_DAY}))", re.I), "add reading "),
    (re.compile(rf"^\s*(?!{_ASKS})([a-z]+)\s+in\s+({_AMOUNT})[\s.!]*$", re.I), r"add \1 in \2"),
    # said another way (2026-12-26): "down for yoga", "for the report" were names, and the rent was paid once
    (re.compile(r"^\s*(?:please\s+)?put\s+me\s+down\s+for\s+(?!\d)(?=\S)", re.I), "add "),
    (re.compile(rf"\bto\s+the\s+same\s+time\s+(?:on\s+)?(?={_A_DAY})", re.I), "to "),
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,4}}?)\s+(?:will|is\s+going\s+to|needs\s+to)\s+be\s+({_AMOUNT})\s+(longer|shorter)[\s.!]*$", re.I), r"make \1 \2 \3"),
    (re.compile(rf"^\s*(?:i|we)\s+need\s+({_AMOUNT})\s+for\s+(\S.*?\s(?:on\s+)?{_A_DAY}\b.*)$", re.I), r"block \1 for \2"),
    (re.compile(rf"^\s*(?:i|we)\s+need\s+({_AMOUNT})\s+with\s+(\S.*?)\s+((?:on\s+)?{_A_DAY}\b.*)$", re.I), r"add meeting with \2 for \1 \3"),
    (re.compile(r"\b(?:rewind|remine|rewined|reminde)\s+(?:me|mee|mi|mitt|meet)\s+to\b"
                r"(?!\s+(?:the|a|an|my|that|this|it|here|there)\b)", re.I),
     "remind me to"),
    (re.compile(r"\bremind\s+(?:mitt|meet|mee|mi)\s+to\b", re.I), "remind me to"),
    # "note to self, book a flight" IS "remind me to book a flight". Said as a
    # lead-in with a comma, segmentation cut it into its own unreadable item
    # ("I couldn't read 'note to self'") and the ask lost its frame (2026-09-24).
    # Only at the start, and only before an ask.
    (re.compile(r"^\s*(?:(?:ok|okay|so|um|uh)[,\s]+)?note\s+to\s+self\s*[,:;-]?\s+(?:to\s+)?", re.I),
     "remind me to "),
    # "Add event now for walking my dog" heard as "The event now for …" (Gil,
    # 2026-09-30, real speech — it filed a to-do). Narrow on purpose: an
    # UPDATE also opens "the event" ("the event tomorrow is now at 6", "the
    # meeting with … has been changed"), so only at the start, only before a
    # time word AND "for", which an update never says there. Measured on
    # 13,000 commands before adding: fires on none of them.
    (re.compile(r"^\s*the\s+event\s+(now|right\s+now|today|tonight|tomorrow)\s+for\b", re.I),
     r"add an event \1 for"),
    # "work monday 8 to 4", "meeting tomorrow 9-5": a range every reader knows by
    # its "from". Without it the 4 became the start and the day was lost
    # (2026-12-26). Only right after a day, and only when nothing counted follows.
    (re.compile(r"(?<!from )\b((?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow)\s+"
                r"(\d{1,2}(?::\d\d)?)\s*(?:to|till|until|-|\u2013)\s*(\d{1,2}(?::\d\d)?)(\s*[ap]\.?m\b\.?)?"
                r"(?=\s*(?:$|[,.;?!]|(?:at|in|with|for|and|then|on|every)\b))", re.I), r"\1 from \2 to \3\4"),
    # A change told as news. "yoga moved to 7" looked for an event called "moved
    # to 7", "yoga is cancelled" said nothing back, and "the meeting is at 11 not
    # 10" booked an event called "not 10" (2026-12-26). A question keeps its words.
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,4}}?)\s+(?:is|was|has\s+been|got)\s+cancell?ed"
                rf"(\s+(?:on\s+)?{_A_DAY})?\s*[.!]?\s*$", re.I), r"cancel \1\2"),
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,4}}?)\s+(?:(?:is|was|has\s+been|got)\s+)?moved\s+to\s+"
                rf"(?=(?:{_A_DAY}|noon|\d))([^?]+)$", re.I), r"move \1 to \2"),
    # ...and asking about one is not asking for it: "is yoga cancelled" deleted yoga.
    (re.compile(r"^\s*(?:is|was|has|did|are)\s+(?!i\b|you\b|it\b|there\b)(\S+(?:\s+\S+){0,4}?)\s+"
                r"(?:(?:been|get|still|not)\s+)*cancell?ed\s*\??\s*$", re.I), r"when is \1"),
    (re.compile(r"^\s*(?:did|have)\s+(?:i|you|we)\s+(?:already\s+)?(?:cancel|delet|remov)[a-z]*\s+(?!it\b|that\b)"
                r"(\S+(?:\s+\S+){0,4}?)\s*\??\s*$", re.I), r"when is \1"),
    (re.compile(r"\bis\s+(?:now\s+)?at\s+(\d[\d:]*(?:\s?[ap]m)?),?\s+(?:and\s+)?(?:not|instead\s+of|rather\s+than)\s+(?:at\s+)?"
                r"\d[\d:]*(?:\s?[ap]m)?\s*[.!]?\s*$", re.I), r"is now at \1"),
    # A chore whose verb also deletes: "drop off the car on monday" looked for an
    # event called "car" to delete (2026-12-26). "Drop milk off my list" does mean delete.
    (re.compile(r"^\s*(?:please\s+)?(?:(drop|clear|clean)\s+(off|out)\s+(?!of\b|(?:my|the)\s+(?:calendar|schedule|diary|list|day|week)\b|everything\b)"
                r"|(drop)\s+(?=(?:(?!to\b|from\b|and\b)\S+\s+){1,4}?off\s+(?:at|to|with|on|tomorrow|today|this|next)\b))(?=\S)", re.I),
     lambda m: f"remind me to {(m[1] or m[3]).lower()} " + (f"{m[2].lower()} " if m[2] else "")),
    (re.compile(r"^\s*(please\s+)?call\s+off\s+(?=\S)", re.I), r"\1cancel "),
    (re.compile(rf"^\s*(?:i'?m|i\s+am|we'?re|we\s+are)\s+(seeing|visiting)\s+(?=\S.*\b{_A_DAY}\b)", re.I), r"add \1 "),
    (re.compile(rf"^\s*(?:i'?m|i\s+am|we'?re|we\s+are)\s+meeting\s+(?:with\s+)?(?!to\b|at\b)(?=\S.*\b{_A_DAY}\b)", re.I), "add meeting with "),
    (re.compile(r"^\s*how\s+busy\s+(?:am\s+i|are\s+we|is|does)\s+(?=(?:on\s+)?(?:the\s+)?(?:this|next|to|mon|tue|wed|thu|fri|sat|sun)[a-z]*)", re.I), "what do i have "),
    (re.compile(r"^\s*how\s+long\s+(?:is\s+it\s+)?(?:un)?till?\s+(?=\S)", re.I), "how many days until "),
    # One thing with commas in it: "lunch on sunday, 1pm, with Dana, at Cafe Noir" was
    # booked twice, the second called "with Dana" (2026-12-26).
    (re.compile(rf"(?<=\S),\s+(?=(?:with\s+(?!the\s+following\b)|at\s+(?!\d|noon\b|mid|night\b|least\b|the\s+(?:end|same|moment|latest)\b|{_AN_HOUR}\b))[^,.;?!]+(?:$|[,.;?!]))", re.I), " "),
    (re.compile(rf"\b({_A_DAY}),\s+(?=\d{{1,2}}(?::\d\d)?\s*[ap]\.?m\b\.?\s*(?:,\s+)?(?:with|at)\b)", re.I), r"\1 at "),
    # "a meeting at 10, another one at 12": another what
    (re.compile(r"\b(an?)\s+((?!lot\b|few\b|bit\b)[a-z]+(?:\s+[a-z]+)?)(\s+(?:at|from)\s+[^,.;?!]{1,24}?)(\s*,?\s+(?:and\s+)?(?:then\s+)?)another(?:\s+one)?(?=\s+(?:at|from|on)\s)", re.I), r"\1 \2\3\4\1 \2"),
    (re.compile(r"\b(and|then)\s+drop\s+(them|it|him|her)\s+(?:off\s+)?at\s+(?!\d)(?=\S)", re.I), r"\1 take \2 to "),
    # "piano is going to be at 5 instead of 4 on sunday" renamed the lunch: a change told
    # as news again, with the day after it (2026-12-26).
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,4}}?)(\s+on\s+\S+day)?\s+(?:is|are|will\s+be)\s+(?:now\s+|going\s+to\s+be\s+|now\s+going\s+to\s+be\s+)?(?:at\s+)?"
                rf"(\d[\d:]*(?:\s?[ap]m)?),?\s+(?:instead\s+of|rather\s+than|not)\s+(?:at\s+)?\d[\d:]*(?:\s?[ap]m)?(\s+(?:on\s+)?{_A_DAY})\s*[.!]?\s*$", re.I),
     lambda m: f"move {m[1]}{m[2] or m[4]} to {m[3]}"),
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,3}}?)\s+(?:is|are|will\s+be|is\s+going\s+to\s+be)\s+(at\s+\d[\d:]*(?:\s?[ap]m)?\s+(?:on\s+)?{_A_DAY})\s*[.!]?\s*$", re.I), r"add \1 \2"),
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,4}}?)\s+(?:is|are)\s+(?:now|going\s+to\s+be)\s+((?:an?|one|two|three|half|\d+)\s+(?:an?\s+)?(?:hours?|minutes?|mins?)(?:\s+and\s+a\s+half)?)\s+long\s*[.!]?\s*$", re.I), r"make \1 \2 long"),
    # "submit the report by thursday at 5pm" was booked today at 5 (2026-12-26). Midnight is the end of that day.
    (re.compile(rf"\b(by|before)\s+(?:midnight\s+(?:on\s+)?({_A_DAY})|({_A_DAY})\s+at\s+midnight)(?=\s*[.!]*$)", re.I), lambda m: f"{m[1]} {m[2] or m[3]}"),
    (re.compile(r"\bby\s+midnight(?=\s*[.!]*$)", re.I), "by tonight"),
    (re.compile(rf"\bby\s+({_A_DAY})\s+at\s+(\d[\d:]*(?:\s?[ap]\.?m\b\.?)?|noon)(?=\s*[.!]*$)", re.I), r"by \2 \1"),
    # one way to ask for a reminder: "set a reminder to call mom at 5" waited for the model
    (re.compile(r"^\s*(?:(?:can|could)\s+you\s+|please\s+)?(?:set|add|create|make|put)\s+(?:me\s+)?(?:up\s+)?an?\s+reminder\s+(?:(?P<to>(?:for\s+me\s+)?to)|for|about)\s+(?P<what>(?!(?:me|my|it|this|that|next|every|each|an?|the\s+(?:\d+\w*|first|second|third|\w+(?:enth|ieth)|fourth|fifth|sixth|eighth|ninth|twelfth)|\d\S*|half|(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
                r"|today|tonight|tomorrow|noon|midnight|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b)\S.*)$", re.I),
     lambda m: f"remind me {'to' if m['to'] else 'about'} {m['what']}"),
    # how long, said before the day: "block 2 hours on tuesday morning for the essay" took the whole morning
    (re.compile(rf"^(\s*(?:please\s+)?block(?:\s+(?:off|out))?\s+)({_AMOUNT})\s+((?:on\s+)?{_A_DAY}(?:\s+(?:morning|afternoon|evening|night))?)\s+(for\s+\S.*?)[\s.!]*$", re.I), r"\1\2 \4 \3"),
    (re.compile(rf"^\s*(?:please\s+)?(?:(?:add|book|schedule|put(?:\s+in)?|plan|block(?:\s+(?:off|out))?)\s+)?({_AMOUNT})\s+of\s+(?!the\b)([a-z][\w' -]*?)\s+(?:(?:on|in|into|to)\s+my\s+(?:calendar|schedule)\s+)?((?:on\s+)?{_A_DAY}\b[^,;]*)$", re.I), r"add \2 for \1 \3"),
    # "free up tuesday morning" booked "free up"
    (re.compile(rf"^\s*(?:please\s+)?(?:free\s+up|clear)\s+(?:my\s+)?((?:on\s+)?{_A_DAY}(?:\s+(?:morning|afternoon|evening|night))?)[\s.!]*$", re.I), r"clear my calendar \1"),
    # "dinner on tuesday around 7" was at 7, and called "dinner around 7" (2026-12-26)
    (re.compile(rf"(?<!\w)(?<!^remind me )(?:at\s+)?(?:(?:a)?round|roughly|approximately|about)\s+(?P<at>\d{{1,2}}(?::\d\d)?(?:\s?[ap]\.?m\b\.?)?|noon|midnight)(?=\s*(?:$|[,.;!]|(?:on\s+)?{_A_DAY}\b|(?:in|with|for)\s))", re.I),
     lambda m: f"at {m['at']}" if re.match(r"\s*(?:what\s+(?:do\s+i\s+have|am\s+i\s+doing)|what(?:'s|\s+is)\s+on|do\s+i\s+have|am\s+i\s+(?:free|busy))\b", m.string, re.I) or not re.match(r"\s*(?:what|when|who|where|which|how|am|is|are|do|does|did|will)\b", m.string, re.I) else m[0]),
    # "can you put something in for tuesday evening, dinner with noa": the something is what comes after
    (re.compile(rf"^\s*(?:(?:can|could)\s+you\s+|please\s+)?(?:put|add|book)\s+(?:something|an?\s+(?:event|appointment))\s+(?:in\s+)?(?:for|on)\s+(?P<when>(?:on\s+)?{_A_DAY}(?:\s+(?:morning|afternoon|evening|night))?(?:\s+at\s+[\w:]+(?:\s?[ap]m)?)?)\s*[,:]\s*(?P<what>[^\d,:][^,:]*?)(?:\s*,\s*(?P<at>at\s+[^,]+))?[\s.!?]*$", re.I),
     lambda m: f"add {m['what']} on {re.sub('^on ', '', m['when'], flags=re.I)}{' ' + m['at'] if m['at'] else ''}".replace("on tomorrow", "tomorrow").replace("on today", "today").replace("on tonight", "tonight")),
    # "i won't make it to lunch on sunday, can you move it to monday" booked "i won't make it to lunch"
    (re.compile(r"^\s*(?:sorry[\s,]+)?i\s+(?:won['\u2019]?t|will\s+not|can(?:['\u2019]?t|not)|am\s+not\s+going\s+to|['\u2019]m\s+not\s+going\s+to)\s+(?:be\s+able\s+to\s+)?make\s+(?:it\s+to\s+)?(?P<what>[^,;.?!]+?)(?:\s*[,;.]\s*|\s+)(?:so\s+|and\s+)?(?:(?:can|could)\s+you\s+|please\s+)*(?P<verb>move|push|reschedule|postpone)\s+(?:it|that)\s+(?P<to>\S.*?)[\s.!?]*$", re.I),
     r"\g<verb> \g<what> \g<to>"),
    (re.compile(r"^(\s*(?:sorry[\s,]+)?i\s+)(?:won['\u2019]?t|will\s+not)\s+(?:be\s+able\s+to\s+)?make\s+(?:it\s+to\s+)(?=\S)", re.I), r"\1can't make "),
    # "add three things to my list: milk, bread and eggs" was one to-do of that name
    (re.compile(r"^\s*(add|put)\s+(?:(?:some|a\s+few|these|the\s+following|two|three|four|five|six|\d)\s+)?(?:things|items|tasks|to-?\s?dos)\s+(to|on|in)\s+((?:my|the)\s+(?:[\w-]+\s+){0,2}list)\s*[:,]\s*(\S.*?)[\s.]*$", re.I), r"\1 \4 \2 \3"),
    # each was answered with today, whatever day was named (2026-12-26)
    (re.compile(rf"^\s*(?:(?:how(?:'s|\s+is|\s+does|\s+will)|what(?:'s|\s+is|\s+does|\s+will))\s+my\s+day\s+(?:be\s+)?(?:look(?:ing)?(?:\s+like)?|like)|tell\s+me\s+about(?:\s+my)?|where\s+(?:do|will)\s+i\s+(?:need|have)\s+to\s+be)\s+((?:on\s+)?{_A_DAY}(?:\s+(?:morning|afternoon|evening|night))?)[\s?.!]*$", re.I),
     lambda m: "what do I have " + (m[1] if re.match(r"on\b|today|tonight|tomorrow", m[1], re.I) else f"on {m[1]}")),
    (re.compile(r"^\s*(?:on\s+)?which\s+(?:day|date)\s+is\s+(?=(?:the|my|our)\s+\S)", re.I), "when is "),
    (re.compile(r"^\s*is\s+((?:the\s+|my\s+|our\s+)?(?!(?:it|that|this|there)\b)\S+(?:\s+\S+){0,3}?)\s+still\s+(?:on|happening|going\s+ahead)[\s?.!]*$", re.I), r"when is \1"),
    # "what's left to do today" told the events only, and there were to-dos due (2026-12-26)
    (re.compile(r"^\s*what(?:'s|\s+is|\s+do\s+i\s+have)?\s+(?:still\s+)?(?:left\s+(?:for\s+me\s+)?to\s+do|(?:needs?|has|have)\s+(?:to\s+be\s+done|doing))\s+(today|tomorrow|this\s+week)[\s?.!]*$", re.I), r"what do I have to do \1"),
    # "an event called team sync on monday at 4" was called "event called team sync", said either way round (2026-12-26)
    (re.compile(rf"^\s*(?:please\s+)?(?:(?:can|could)\s+you\s+)?(?:add|create|make|schedule|book|set(?:\s+up)?|put(?:\s+in)?)\s+(?:me\s+)?(?:an?|the|my)\s+(?:new\s+)?(?:calendar\s+)?(?:event|meeting|appointment|call|session)"
                rf"(?P<w1>(?:\s+(?:(?:on|at|for|from|to|until|this|next|every)\s+)*(?:{_DIGIT_HOUR}|{_A_DAY}|morning|afternoon|evening|night|in\s+the\s+(?:morning|afternoon|evening)))*),?\s+(?:called|named|titled|entitled)\s+"
                rf"(?P<name>[^,;:?!]+?)(?P<w2>(?:\s+(?:on|at|for|from|every|next|this)\s+(?:\d|the\s+\d|noon|half|quarter|{_A_DAY}|week|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b)|\s+{_A_DAY}\b).*)?[\s.!]*$", re.I),
     lambda m: f"add {m['name']} to my calendar" if not m["w1"] and not m["w2"] else f"add {m['name']}{re.sub(r'(?i)^ for (?=[0-9])', ' at ', m['w1'] or '')}{m['w2'] or ''}"),
    (re.compile(r"^\s*(?:please\s+)?(?:add|create|make|set)\s+an?\s+(?P<p>high|medium|low|urgent)(?:[-\s]+priority)?\s+(?:task|to-?\s?do|item)\s+(?:to|for|called)\s+(?P<what>\S.*?)[\s.!]*$", re.I),
     lambda m: f"add a task to {m['what']} with {'high' if m['p'].lower() == 'urgent' else m['p']} priority"),
    (re.compile(r"^\s*(?:please\s+)?(?:add|create|make|set(?:\s+up)?)\s+(?:me\s+)?(?:an?|the)\s+(?:new\s+)?(?:task|to-?\s?do|reminder)\s+(?:called|named|titled|entitled)\s+(?=\S)", re.I), "add a task to "),
    (re.compile(r"^\s*(add|put)\s+(\S.*?)\s+(to|on)\s+(today|tomorrow)(?:'?s)\s+(?:to-?\s?do\s+|task\s+)?list[\s.!]*$", re.I), r"\1 \2 \3 my list for \4"),
    (re.compile(r"^\s*how\s+many\s+(tasks|to-?\s?dos)\s+(?:do\s+i\s+have|are\s+there)(?:\s+(?:left|open|in\s+total|on\s+my\s+lists?))?[\s?.!]*$", re.I), r"show me all my \1"),
    # "add 3 eggs and 2 loaves of bread" lost the bread: food in containers goes on the shopping list
    (re.compile(r"^(\s*(?:please\s+)?add\s+(?:(?:an?|some|one|two|three|four|five|six|\d+)\s+)?(?:[a-z]+(?:,\s*|\s+and\s+)(?:(?:an?|some|one|two|three|four|five|six|\d+)\s+)?)*"
                r"(?:loa(?:f|ves)|bottles?|cans?|cartons?|jars?|bunch(?:es)?|kilos?|lit(?:er|re)s?)\s+of\s+[a-z]+(?:(?:,\s*|,?\s+and\s+)(?:(?:an?|some|one|two|three|four|five|six|\d+)\s+)?[a-z]+)*)[\s.!]*$", re.I), r"\1 to my shopping list"),
    # "pay the bill before the 5th" was called "pay the bill before"
    (re.compile(r"\bbefore\s+(?=the\s+\d{1,2}(?:st|nd|rd|th)[\s.!]*$)", re.I), "by "),
    # two things to buy, the first in a container: "loaves of bread and a dozen eggs ×2" (2026-12-26)
    (re.compile(r"^(\s*(?:please\s+)?(buy|get|pick\s+up)\s+(?:an?|one|two|three|four|five|six|\d+)\s+(?:loa(?:f|ves)|bottles?|cans?|bags?|box(?:es)?|pack(?:et)?s?|cartons?|jars?|bunch(?:es)?|rolls?|tubes?|kilos?|pounds?|lit(?:er|re)s?)\s+of\s+"
                r"(?!(?:mac|salt|fish|cookies|peanut|bread)\s+and\s+(?:cheese|vinegar|pepper|chips|cream|butter|jelly)\b)[a-z]+(?:\s+[a-z]+)?)\s+and\s+(?!(?:then|to|also|buy|get|pick|call|go|send|make|take|bring|put|clean|remind|add)\b|(?!(?:an?|the|some|one|two|three|four|five|six|\d+)\b)\w+\s+(?:the|my|our|an?|some|it)\b)(\S[^,]*)$", re.I), r"\1 and \2 \3"),
    # "change yoga to wednesdays" named it "wednesdays"
    (re.compile(rf"^\s*(?:please\s+)?(?:change|move|switch|shift)\s+(?!(?:every|all|each|it|this|that|them)\b)(?:(?:the|my)\s+)?([^,;:.?!]+?)\s+to\s+(?:every\s+)?({_A_DAY})s((?:\s+at\s+{_DIGIT_HOUR})?)[\s.!]*$", re.I), r"move every \1 to \2\3"),
    (re.compile(rf"^\s*(?!{_ASKS})(?:(?:the|my)\s+)?([^,;:.?!]+?)\s+is\s+(?:now\s+)?every\s+({_A_DAY})((?:\s+at\s+{_DIGIT_HOUR})?)\s+(?:from\s+now\s+on|now)[\s.!]*$", re.I), r"move every \1 to \2\3"),
    (re.compile(r"^\s*(?:please\s+)?(?:stop|end)\s+(?:the\s+|my\s+)?([^,;:.?!]+?)\s+series[\s.!]*$", re.I), r"delete the \1 series"),
    (re.compile(rf"^\s*(?!{_ASKS})([^,;:.?!]+?)\s+is\s+due\s+((?:on\s+)?(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)\s+of\s+(?:every|each|the)\s+month|every\s+\w+)[\s.!]*$", re.I), r"add a task \1 \2"),
    (re.compile(r"^\s*(?:please\s+)?undo[\s.!]*$", re.I), "undo that"),
    # "make the kickoff from 4 to 6" added a second kickoff (2026-12-26)
    (re.compile(rf"^\s*(?:please\s+)?make\s+((?:the|my)\s+[^,;:.?!]+?)\s+(?:go\s+|run\s+|be\s+)?from\s+({_DIGIT_HOUR})\s*(?:to|until|till|-)\s*({_DIGIT_HOUR})[\s.!]*$", re.I), lambda m: _both_ends(*m.groups())),
    # "cancel whatever I have on tuesday at 2" looked for an event called "whatever"; an hour is needed
    (re.compile(rf"^(\s*(?:please\s+)?(?:cancel|delete|remove|move|reschedule)\s+)(?:whatever|what|the\s+thing)\s+(?:i\s+have|i've\s+got|is|there\s+is)\s+(?=(?:on\s+)?{_A_DAY}\s+at\s+\d|at\s+\d)", re.I), r"\1the event "),
    # both ends said: only the first was kept, and "start at 4 and end at 6" booked an event called "end"
    (re.compile(rf"^\s*(?:please\s+)?(?:make|have|let)\s+((?:the|my)\s+[^,;:.?!]+?)\s+(?:start|begin)\s+at\s+({_DIGIT_HOUR})\s+and\s+(?:end|finish)\s+at\s+({_DIGIT_HOUR})[\s.!]*$", re.I), lambda m: _both_ends(*m.groups())),
    (re.compile(rf"^\s*(?:please\s+)?(?:move|change|shift|reschedule)\s+(?!(?:it|this|that|them)\b)([^,;:.?!]+?)\s+to\s+(?:from\s+)?({_DIGIT_HOUR})\s*(?:to|until|till|-)\s*({_DIGIT_HOUR})[\s.!]*$", re.I), lambda m: _both_ends(*m.groups())),
    (re.compile(rf"^\s*(?:please\s+)?(?:move|change|shift|reschedule)\s+(?!(?:it|this|that|them)\b)([^,;:.?!]+?)\s+to\s+((?:on\s+)?{_A_DAY}(?:\s+\d{{4}}-\d\d-\d\d)?\s+at)\s+({_DIGIT_HOUR})\s+(?:and\s+(?:end|finish)\s+at|to|until|till)\s+({_DIGIT_HOUR})[\s.!]*$", re.I),
     lambda m: _both_ends(m[1], m[3], m[4], f"{m[2]} ")),
    (re.compile(rf"^\s*(?!{_ASKS})([^,;:.?!]+?)\s+should\s+(?:be|last|take)\s+({_AMOUNT})(?:\s+long)?[\s.!]*$", re.I), r"make \1 \2 long"),
    (re.compile(r"\btomorrow\s+and\s+(?:the\s+day\s+after(?:\s+tomorrow)?|the\s+(?:next|following)\s+day)\b", re.I), lambda m: _two_days()),
    # "physio is at 4 now" booked "physio is" (2026-12-26)
    (re.compile(rf"^\s*(?!{_ASKS})([^,;:.?!]+?)\s+(?:is|will\s+be)\s+at\s+({_DIGIT_HOUR})\s+(?:now|instead)[\s.!]*$", re.I), r"move \1 to \2"),
    (re.compile(rf"^\s*(?!{_ASKS})([^,;:.?!]+?)\s+(?:is|will\s+be)\s+({_AMOUNT})(?:\s+long)?\s+((?:on\s+)?{_A_DAY})[\s.!]*$", re.I), r"make \1 \3 \2 long"),
    (re.compile(rf"^\s*(?:change|move|shift)\s+(?!(?:every|all|each)\b)(?:(?:the|my)\s+)?([^,;:.?!]+?)\s+to\s+({_DIGIT_HOUR})\s+(?:every|each)\s+(?:week|time|day)[\s.!]*$", re.I), r"move every \1 to \2"),
    # asked about somebody, it told the whole week; "when do I land" told today
    (re.compile(r"^\s*is\s+there\s+(?=(?:a|an|any)\s+(?:meeting|event|call|lunch|dinner|appointment)s?\s+with\s)", re.I), "do I have "),
    (re.compile(r"^\s*am\s+i\s+(?:seeing|meeting)\s+(?!(?:any|some|every|no)(?:one|body)\b)(?=\w)", re.I), "do I have a meeting with "),
    (re.compile(r"^\s*when\s+do(?:es)?\s+(?:i|we|my\s+(?:flight|plane))\s+land(?:\s+(?:in|at)\s+([\w ]+?))?[\s?.!]*$", re.I), lambda m: f"when does my flight{f' to {m[1]}' if m[1] else ''} end"),
    # one day after two timed things is the day of both: the first was put on another (2026-12-26)
    (re.compile(rf"^\s*((?:(?:add|book|schedule|put)\s+)?(?!{_ASKS})(?:(?!\b(?:and|{_A_DAY}|every|by|to|until|till|from)\b)[^,;:.?!])+?\s+at\s+{_DIGIT_HOUR})\s+and\s+((?:(?!\b(?:and|{_A_DAY}|every|by|to|until|till|from)\b)[^,;:.?!])+?\s+at\s+{_DIGIT_HOUR})\s+((?:on\s+)?{_A_DAY})[\s.!]*$", re.I), r"\1 \3 and \2 \3"),
    # "change the dinner place to Cafe Birch" looked for an event called "dinner place" (2026-12-26)
    (re.compile(r"^\s*(?:please\s+)?(?:change|set|update)\s+(?:(?:the|my)\s+)?(?!(?:the|my|its|location|place|address|venue)\b)([\w' ]+?)(?:'s)?\s+(?:place|location|address|venue)\s+to\s+(?=\S)", re.I), r"change the location of \1 to "),
    (re.compile(rf"^\s*((?:am\s+i|are\s+we)\s+(?:free|available))\s+for\s+(lunch|dinner)\s+(?=(?:on\s+)?{_A_DAY}[\s?.!]*$)", re.I), lambda m: f"{m[1]} at {'1pm' if m[2].lower() == 'lunch' else '7pm'} "),
    (re.compile(r"^\s*start\s+((?:(?:the|my|our)\s+)?\S+(?:\s+\S+){0,3}?)\s+at\s+(\d[\d:]*(?:\s?[ap]m)?)\s+instead[\s.!]*$", re.I), r"move \1 to \2"),
    (re.compile(r"^\s*(?:please\s+)?(?:make\s+(?:me\s+)?(?:a\s+)?|start\s+a\s+)?(?:new\s+)?list\s+(?=(?:called|named)\s+\S)", re.I), "create a new list "),
    # "instead" was kept in the name, and a delay changed nothing
    (re.compile(r"^(\s*(?:please\s+)?(?:cancel|delete|remove|drop|skip)\b.*?\band\s+(?:then\s+)?(?:book|set\s+up|add|schedule|plan|make)\b.*?)\s+instead[\s.!]*$", re.I), r"\1"),
    (re.compile(r"^\s*(?:can|could|shall)\s+we\s+(?:do|have|make)\s+((?:the\s+|my\s+)?\S+(?:\s+\S+){0,3}?)\s+(?:at|on)\s+(\d[\d:]*(?:\s?[ap]m)?|(?:next\s+)?\w+day|tomorrow)\s+instead[\s?.!]*$", re.I), r"move \1 to \2"),
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,3}}?)\s+(?:is|has\s+been|got|was)\s+(?:delayed|pushed\s+back|put\s+back)\s+(?:by\s+)?({_AMOUNT})[\s.!]*$", re.I), r"push \1 back by \2"),
    (re.compile(rf"^\s*(?!{_ASKS})(\S+(?:\s+\S+){{0,3}}?)\s+(?:starts|begins|leaves|departs)\s+at\s+(\d[\d:]*(?:\s?[ap]m)?)\s+now[\s.!]*$", re.I), r"move \1 to \2"),
    (re.compile(r"^\s*(?:please\s+)?write\s+down\s+that\s+(?!i\b|we\b)(?=[^,;]*$)", re.I), "add a task: "),
    # "how does my week look" was answered with today's to-dos (2026-12-26)
    (re.compile(r"^\s*(?:(?:so|and|ok(?:ay)?)[\s,]+)?(?:how(?:'s|\s+is|\s+does|\s+do)|what\s+does)\s+(?:my\s+|the\s+)?(?P<d>week|month|weekend|(?:next|this)\s+(?:week|month|weekend)|(?:sun|mon|tues|wednes|thurs|fri|satur)day|tomorrow)\s+(?:look(?:ing)?|shaping\s+up)(?:\s+like)?[\s?.!]*$", re.I),
     lambda m: "what do I have " + (f"this {m['d']}" if m["d"].lower() in ("week", "month", "weekend") else f"on {m['d']}" if m["d"].lower().endswith("day") else m["d"])),
    # "every morning for the next month" began next month, with no end (2026-12-26)
    (re.compile(r"\b((?:every|each|daily)\b[^,.;?!]*?\bfor\s+)the\s+next\s+(week|month|year)\b", re.I), r"\1a \2"),
    (re.compile(r"\b((?:every|each)\b[^,.;?!]*?\b(?:starting|beginning|from))\s+(?:in\s+|on\s+)?(january|february|march|april|may|june|july|august|september|october|november|december)\b(?!\s+(?:the\s+)?\d)", re.I), r"\1 \2 1st"),
    # News of somebody coming, or of something due, is asking to have it down.
    (re.compile(rf"^\s*(?!{_ASKS})((?:the\s+|my\s+|our\s+)?\S+(?:\s+\S+){{0,3}}?)\s+(?:is|are)\s+(coming|visiting|arriving)\s+(?:over\s+|round\s+)?(?=.*\b{_A_DAY}\b)", re.I), r"add \1 \2 "),
    (re.compile(rf"^\s*(?!{_ASKS})((?:the\s+|my\s+|our\s+)?\S+(?:\s+\S+){{0,4}}?)\s+(?:is|are)\s+due\s+((?:on\s+|by\s+)?(?:{_A_DAY}|(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)(?:\s+of\s+[a-z]+)?|[a-z]{{3,9}}\s+\d{{1,2}}(?:st|nd|rd|th)?))\s*[.!]?\s*$", re.I), r"add \1 to my to-do list due \2"),
    # "homework for algorithms due thursday" was an event called "homework for algorithms due" (2026-12-26)
    (re.compile(rf"^\s*(?:add\s+)?(?!{_ASKS})(?!(?:is|are|remind|update|change|move|set|make|mark|delete|cancel|put|show|list|find|read|tell|give|get|new|create|when|anything)\b)((?:the\s+|my\s+|our\s+|an?\s+)?[a-z][\w'\u2019-]*(?:\s+(?!(?:is|are|was|date|not|to|on|at|and|past)\b)[\w'\u2019-]+){{0,4}})\s+due\s+((?:on\s+|by\s+)?{_A_DAY})\s*[.!]?\s*$", re.I), r"add \1 to my to-do list due \2"),
    # "trash out every sunday" was read as an order to throw something away
    (re.compile(r"^\s*(?:the\s+)?(trash|garbage|rubbish|recycling|bins)\s+out\b(?=\s*(?:$|every|each|on|tonight|today|tomorrow|this|next|at|by|before))", re.I), r"remind me to take the \1 out"),
    # "to the week after" went back to an earlier week
    (re.compile(r"^(\s*(?:please\s+)?(?:move|push|shift|reschedule|postpone)\s+\S.*?)\s+to\s+the\s+(?:week\s+after|following\s+week)[\s.!]*$", re.I), r"\1 a week later"),
    (re.compile(r"\b(every|each)\s+(?=shabb(?:at|os|es)\s+dinner\b)", re.I), r"\1 friday "),
    # the day itself: every shabbat is every saturday
    (re.compile(r"\b(every|each)\s+(?:shabbat|shabbos|shabbes)\b(?!\s+(?:morning\s+)?(?:dinner|lunch|meal))", re.I), r"\1 saturday"),
    # Asking not to forget is asking to be reminded: the asking stayed in the
    # name, "don't let me forget to pay the rent" (2026-12-26).
    (re.compile(r"^\s*(?:please\s+)?(?:(?:don['\u2019]?t|do\s+not)\s+(?:let\s+me\s+)?forget|(?:i|we)\s+(?:must\s*n['\u2019]?t|must\s+not|can['\u2019]?t|cannot|shouldn['\u2019]?t|better\s+not)\s+forget)\s+to\s+(?=\S)", re.I), "remind me to "),
    (re.compile(r"^\s*(?:please\s+)?make\s+sure\s+(?:that\s+)?(?:i|we)\s+(?!am\b|have\b|don|do\s+not\b|never\b|can\b|was\b|will\b|get\s+to\b)(?=[a-z]+\s+\S)", re.I), "remind me to "),
    (re.compile(r"^\s*(?:please\s+)?(?:don['\u2019]?t|do\s+not)\s+(?:let\s+me\s+)?forget\s+(?:about\s+)?(?=\S)", re.I), "remind me about "),
    # Two ways of saying "through". The "and" was read as a second ask, and
    # "yoga every sunday up to and including february 1" booked a series called
    # "including" that STARTED on february 1 (2026-12-24).
    (re.compile(r"\b(?:up\s+to|until|till?)\s*,?\s+and\s+including\b", re.I), "through"),
    (re.compile(r"\b(?:up\s+to|until|till?)\b([^,.;?]{2,30}?),?(?<!\ball)\s+inclusive(?:ly)?\b", re.I), r"through\1"),
]


#: MISSPELLED COMMAND WORDS (2026-09-24). Every entry is a NON-WORD — none is
#: in /usr/share/dict/words — so repairing it can never rewrite a real word,
#: which is the failure this file guards hardest. Measured before adding: 2 of
#: 3,003 real HWU-64 commands ("shedule"), 0 of Gil's 76, 56 of the FastRule
#: train half (its misspelled families: "updat X on my list" was CREATING a
#: task called 'updat X' instead of changing X — found by the cross-store
#: board). Command words only; a misspelled NAME is the vocabulary's job.
_WORD_REPAIRS = {
    "updat": "update", "upadte": "update", "udpate": "update",
    "remindar": "reminder", "remindor": "reminder",
    "shedule": "schedule", "schedual": "schedule", "scedule": "schedule",
    "reschedual": "reschedule", "delet": "delete", "deleet": "delete",
    "cancle": "cancel", "apointment": "appointment", "appointmnet": "appointment",
    # 90 of the 528 mentions of the calendar in the verification pool's real
    # speech are misspelled: calender (72), calander (13), calandar (5), and
    # the "my calendar" readers missed them (2026-09-27: "please add party at
    # chucky cheese to calander" filed a to-do). Only "calandar" is repaired
    # here: the other two are dictionary words, and this list never rewrites
    # one (test_ingest_frames) — the calendar readers accept them instead.
    "calandar": "calendar",
}
#: The nouns most events are named by, a letter out: "dentst" and "meetng" became the name
#: (Gil, 2026-12-26). Only a word no dictionary and no saved name knows is touched.
_COMMON_NOUNS = ("appointment", "birthday", "breakfast", "dentist", "doctor", "groceries", "haircut", "interview",
                 "meeting", "passport", "pharmacy", "physio", "practice", "prescription", "presentation", "rehearsal",
                 "restaurant", "supermarket", "workout")
_WORD_REPAIR_RE = re.compile(r"\b(" + "|".join(_WORD_REPAIRS) + r")\b", re.I)


_DAY_WORDS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "tomorrow", "january",
              "february", "august", "september", "october", "november", "december")
#: two letters out, and common
_DAYS_FAR_OUT = {"wensday": "wednesday", "wendsday": "wednesday", "wenesday": "wednesday", "wendesday": "wednesday",
                 "thirsday": "thursday", "thursay": "thursday", "teusday": "tuesday", "tusday": "tuesday",
                 "tommorrow": "tomorrow", "tommorow": "tomorrow", "tomorow": "tomorrow", "tmrw": "tomorrow",
                 "tomoro": "tomorrow", "febuary": "february"}
_ORDINALS = {"first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th", "fifth": "5th", "tenth": "10th",
             "fifteenth": "15th", "twentieth": "20th"}
_BEFORE_A_DAY = frozenset("on next this every by until till from last coming before after in of".split())


_PAST = {"bought": "buy", "took": "take", "sent": "send", "paid": "pay", "wrote": "write", "fed": "feed", "swept": "sweep",
         "did": "do", "brought": "bring", "found": "find", "washed": "wash", "tidied": "tidy", "emptied": "empty", "mailed": "mail"}
#: telling a fact about a day, or planning, is not ticking something off
_NOT_A_TICK = frozenset("book schedule go meet start make get cancel move add ask tell remind take-off visit".split())
_I_DID = re.compile(r"^\s*(?:i|we)(?:\s*['\u2019]ve|\s+have)?\s+(?:(?:just|already|finally)\s+)?(?P<did>[a-z]+)\s+(?P<what>[^,.;?!]+?)\s*(?:already|today|now)?[\s.!]*$", re.I)
_IS_DONE = re.compile(rf"^\s*(?!{_ASKS})(?!(?:that|this|there|everything|all|when|once|dinner|lunch)\b)(?P<what>\S+(?:\s+\S+){{0,6}}?)\s+(?:is|are)\s+(?:already\s+|all\s+|now\s+)?(?:done|finished|completed?)[\s.!]*$", re.I)


#: "block off friday afternoon": hours held for nothing in particular
_BLOCKED = re.compile(r"^\s*(?:please\s+)?(?:block|keep)\s+(?:(?:off|out)\s+)?(?:all\s+(?:of\s+)?)?(?P<day>(?:(?:this|next)\s+)?(?:sun|mon|tues|wednes|thurs|fri|satur)day|today|tomorrow)"
                      r"(?:\s+(?P<part>morning|afternoon|evening))?(?:\s+(?:off|out|free|clear|for\s+me))?[\s.!]*$", re.I)


def _told_done(text: str) -> str:
    """"I watered the plants", "the report is done": the to-do of that name is ticked.
    Each added one called that (2026-12-26)."""
    both = re.split(r"\s+and\s+(?:(?:i|we)\s+)?", text.strip())
    if len(both) == 2 and re.match(r"(?:i|we)\b", both[0], re.I):       # "I bought the milk and watered the plants"
        done = [_told_done(both[0]), _told_done(f"I {both[1]}")]
        if done[0] != both[0] and done[1] != f"I {both[1]}":
            return " and ".join(done)
    if m := _IS_DONE.match(text):
        return "mark " + re.sub(r"^(?:the|my)\s+", "", m["what"], flags=re.I) + " as done"
    if not (m := _I_DID.match(text)) or re.search(r"\b(?:and|but|because|so|to|yesterday|[a-z]+day|tomorrow|tonight|next|at\s+\d)\b", m["what"], re.I):
        return text
    from assistant.intent.list_split import ACTION_VERBS
    did, first = m["did"].lower(), m["what"].split()[0].lower()
    if did in ("finished", "completed") or (did == "did" and first in ACTION_VERBS | {"do", "walk", "wash", "chase", "top", "back"}):
        return f"mark {re.sub(r'^(?:the|my) ', '', m['what'])} as done"
    stem = did[:-2] if did.endswith("ed") else ""
    verb = _PAST.get(did) or next((v for v in (stem, did[:-1], stem[:-1] if stem[-1:] == stem[-2:-1] else "", stem[:-1] + "y" if stem[-1:] == "i" else "")
                                   if stem and v in ACTION_VERBS), None)
    return f"mark {verb} {m['what']} as done" if verb and verb not in _NOT_A_TICK else text


def _one_letter_out(word: str, right: str) -> bool:
    """One letter missing, added, changed, or swapped with its neighbour."""
    if abs(len(word) - len(right)) > 1 or word[0] != right[0]:
        return False
    i = next((k for k, (a, b) in enumerate(zip(word, right)) if a != b), min(len(word), len(right)))
    a, b = word[i:], right[i:]
    return a[1:] == b or a == b[1:] or a[1:] == b[1:] or (a[:2] == b[:2][::-1] and a[2:] == b[2:])


_SHORT_DAYS = {d[:n]: d for d in ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday") for n in (3, 4, 5)
               if d[:n] not in ("wedn", "wedne", "satu", "satur", "frid", "mond", "sund", "tuesd")}
_DAY_NAME = "|".join(sorted({*_SHORT_DAYS, *_SHORT_DAYS.values()}, key=len, reverse=True))
#: two or more in a row: a single "sun" or "sat" is a word of its own
_DAYS_IN_A_ROW = re.compile(rf"\b(?:{_DAY_NAME})(?:(?:\s*[,/&]\s*|\s+)(?:and\s+)?(?:{_DAY_NAME}))+\b(?!\s*,?\s*or\b)", re.I)


_HOURS = re.compile(r"(?<![\d:/$€£₪.-])\b(?P<a>\d{1,2})(?P<am>:\d\d)?\s*(?P<ax>[ap]\.?m\b\.?)?\s*(?P<to>to|until|till|-|–)\s*"
                    r"(?P<b>\d{1,2})(?P<bm>:\d\d)?\s*(?P<bx>[ap]\.?m\b\.?)?(?![\d:/%-])", re.I)
_BEFORE_HOURS = re.compile(r"\b(?:from|between|to|until|till|by|after|before|or|and|page|pages|chapter|chapters)\s+$", re.I)
_MOVES = re.compile(r"\b(?:move|change|reschedule|push|shift|switch|bump|update|extend|shorten)\b", re.I)


def _say_from(text: str) -> str:
    """"meeting 9 to 10:30 on tuesday" is "from 9 to 10:30": without the word, the
    second hour was read as the start (10:30 to 22:30, 2026-12-26). One pair of hours
    in a command that moves nothing: "move my 3pm to 5pm" says where to, and
    "10 to 5pm" is ten minutes before five."""
    found = [] if _MOVES.search(text) else list(_HOURS.finditer(text))
    if len(found) == 2 and re.search(rf"\b{_A_DAY}\b", text, re.I) and re.match(r"\s*(?:,\s*(?:and\s+)?|and\s+|then\s+)(?:then\s+)?[a-z]", text[found[0].end():], re.I) \
            and all(0 < int(m["a"]) < 24 and 0 < int(m["b"]) < 24 for m in found) and not _BEFORE_HOURS.search(text[:found[1].start()]):
        # "algorithms sunday 10 to 12 and physics 1 to 3" was one event of both names (2026-12-26)
        for m in reversed([m for m in found if not _BEFORE_HOURS.search(text[:m.start()])]):
            head = re.sub(r"\b(?:at|for)\s+$", "", text[:m.start()], flags=re.I)
            text = f"{head}from {text[m.start():m.start('to')].strip()} to {text[m.start('b'):]}"
        return text
    if len(found) != 1:
        return text
    m = found[0]
    a, b = int(m["a"]), int(m["b"])
    # with no am, pm or minutes, a day right after says these are hours: "3 to 4 on monday" was friday 4 to 5
    if not (m["am"] or m["bm"] or m["ax"] or m["bx"] or re.match(rf",?\s*(?:on\s+)?{_A_DAY}\b", text[m.end():], re.I)) or not (0 < a < 24 and 0 < b < 24) or _BEFORE_HOURS.search(text[:m.start()]):
        return text
    if a in (5, 10, 20) and m["to"] == "to" and not (m["am"] or m["ax"] or m["bm"]) and b < a:
        return text
    head = re.sub(r"\b(?:at|for)\s+$", "", text[:m.start()], flags=re.I)
    return f"{head}from {text[m.start():m.start('to')].strip()} to {text[m.start('b'):]}"


def _spell_days_out(text: str) -> str:
    """"gym mon wed fri" and "monday wednesday and friday": the list every reader knows."""
    def fix(m) -> str:
        said = re.findall(_DAY_NAME, m[0], re.I)
        if len(said) == 2 and not {d.lower() for d in said} & set(_SHORT_DAYS):     # "taco tuesday thursday at 7"
            return m[0]
        days = [_SHORT_DAYS.get(d.lower(), d) for d in said]
        return ", ".join(days[:-1]) + " and " + days[-1]
    return _DAYS_IN_A_ROW.sub(fix, text)


_WEEK = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
_BUT_DAYS = re.compile(r"\s*,?\s*\b(?:except|but\s+not|apart\s+from|other\s+than|excluding|besides)\s+(?:for\s+)?(?:on\s+)?(?P<days>(?:(?:on\s+)?"
                       r"(?:sun|mon|tues|wednes|thurs|fri|satur)days?(?:\s*,?\s*(?:and|or)\s+|\s*,\s*)?)+)", re.I)


def _days_but(text: str) -> str:
    """"yoga every day except friday" is weekly on the other six: it was a daily
    series called "yoga except", friday included (2026-12-26)."""
    if _BUT_DAYS.search(text):                      # "every morning at 6 except saturday"
        text = re.sub(r"\b(?:every|each)\s+(morning|evening|night)\s+at\s+(\d{1,2}(?::\d\d)?)(?!\s*[ap]\.?m|:|\d)",
                      lambda e: f"every day at {e[2]}{'am' if e[1].lower() == 'morning' else 'pm'}", text, flags=re.I)
    m, every = _BUT_DAYS.search(text), re.search(r"\b(?:every\s*day|each\s+day|daily)\b", text, re.I)
    if not (m and every):
        return text
    from assistant.observance import is_enabled
    # "every day" skips shabbat where that is kept; named, saturday would not be skipped
    kept = [d for d in _WEEK if d not in m["days"].lower() and not (d == "saturday" and is_enabled())]
    if len(kept) < 2:
        return text
    named = "every " + ", ".join(kept[:-1]) + " and " + kept[-1]
    rest = text[m.end():]
    out = text[:m.start()] + (" " if rest[:1].isalnum() else "") + rest
    return re.sub(r"\b(?:every\s*day|each\s+day|daily)\b", named, out, count=1, flags=re.I)


def repair_day_words(text: str) -> str:
    """"dentist on THRSDAY" was booked today, with the word in its name
    (2026-12-25). Never a dictionary word, never a plural, and one that does not
    end in "day" (a name: "lunch with Sundar") only right after "on", "next", …"""
    from assistant.stt.vocab import _english
    known, last = _english(), [""]

    def fix(m) -> str:
        said, word, before = m[0], m[0].lower(), last[0]
        last[0] = word
        right = _DAYS_FAR_OUT.get(word)
        if not right and len(word) > 4 and known and word not in known and word not in _COMMON_NOUNS and said == word:
            near = [n for n in _COMMON_NOUNS if _one_letter_out(word, n)]
            right = near[0] if len(near) == 1 and not word.endswith("s") else None
        if not right and len(word) > 4 and known and word not in known and word not in _DAY_WORDS and word.rstrip("s") not in _DAY_WORDS:
            near = [d for d in _DAY_WORDS if _one_letter_out(word, d)]
            if len(near) == 1 and (word.endswith("day") or before in _BEFORE_A_DAY):
                right = near[0]
        return said if not right else right.capitalize() if said[0].isupper() else right
    return re.sub(r"[A-Za-z]+(?!['\u2019\w])", fix, text)


_ONE_DAY = r"(?P<{0}>(?:(?:next|this)\s+)?(?:today|tomorrow|(?:sun|mon|tues|wednes|thurs|fri|satur)day))"
#: "a week from monday", "a fortnight today", "monday week". "Twice a week on friday" is a repeat
_WEEKS_ON = re.compile(
    r"(?P<on>\b(?:on|for|to|by|until|before|from|of|till)\s+)?(?:(?<!every )(?<!each )(?<!next )(?<!last )(?<!once )(?<!twice )(?<!times )(?<!days )(?<!day )(?<!hours )"
    r"\b(?P<n>a|one|two|three|four)\s+(?P<unit>week|fortnight)s?\s+(?:(?:from|on|after)\s+(?!today\b)(?=\S)|(?=to(?:day|morrow)\b))"
    + _ONE_DAY.format("a") + r"\b(?!\s+at\s+work)"
    r"|(?<!every )(?<!each )\b" + _ONE_DAY.format("b") + r"\s+week\b(?=\s*(?:$|[,.;!?]|(?:at|from|for|with|then|and|instead|half|quarter|please|\d)\b|\d)))", re.I)


def _weeks_on(text: str) -> str:
    """The day itself, which every reader knows: "a week from monday" was booked
    today, and "monday week" on the monday before it (2026-12-26)."""
    if not _WEEKS_ON.search(text := re.sub(r"\bin\s+a\s+fortnight\b", "in two weeks", text, flags=re.I)):
        return text
    import datetime as dt

    from assistant import clock
    from assistant.engine.decompose_validate.resolve import resolve_date

    def day(m) -> str:
        first = resolve_date(m["a"] or m["b"], clock.today())
        weeks = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4}[(m["n"] or "a").lower()] * (2 if (m["unit"] or "").lower() == "fortnight" else 1)
        if not first:
            return m[0]
        on = dt.date.fromisoformat(first) + dt.timedelta(weeks=weeks)
        return f"{m['on'] or 'on '}{on:%B} {on.day}"
    return _WEEKS_ON.sub(day, text)


_TWO_CHANGES = re.compile(r"^\s*(?:please\s+)?(?P<verb>move|reschedule|push|shift|bump|rename|change|make)\s+(?P<what>(?:the\s+|my\s+)?(?!(?:it|this|that|them)\b)\S+(?:\s+\S+){0,3}?)"
                          r"(?=\s+(?:to|by|from|on|at)\b)(?P<rest>[^,;?]*?),?\s+and\s+(?P<next>(?:move|push|shift|rename|make|change|set|extend|shorten|reschedule)\s+)it\b", re.I)


def _the_same_one(text: str) -> str:
    """"Rename piano to violin and move it to 5": it is the piano. It was the event
    of the command before, which moved too (2026-12-26). The new name comes last, so
    both are found by the name it has."""
    if not (m := _TWO_CHANGES.match(text)):
        return text
    second = m["next"] + m["what"] + text[m.end():]
    if m["verb"].lower() != "rename":
        return text[:m.start("next")] + second
    return f"{second.rstrip(' .!')} and rename {m['what']}{m['rest']}"


_WHEN_ON = r"(?:to|on)\s+(?:(?:next|this|the)\s+)?[\w:.]+(?:\s+[\w:.]+){0,3}?"
_ONE_VERB = re.compile(rf"^\s*(?:please\s+)?(?P<verb>move|push|shift|reschedule|rename|cancel|delete|remove)\s+(?P<a>(?:(?!\b(?:to|on|and)\b)[^,;?])+?\s+{_WHEN_ON}),?\s+and\s+(?P<b>(?!(?:then|also|move|push|shift|re\w+|cancel|delete|add|book|make|change|set|put|mark|it|that|call|buy|get|i|also)\b)(?:(?!\b(?:to|on|and)\b)[^,;?])+?\s+(?P<how>to|on)\s+\S[^,;?]*?)[\s.!]*$", re.I)


_ASKED_ROUND = re.compile(r"^\s*(?:please\s+)?(?:(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:tell|remind)\s+me|do\s+you\s+(?:know|remember)|i\s+(?:forgot|don'?t\s+(?:know|remember))|any\s+idea)\s+"
                          r"(?P<ask>when|what\s+time|where|how\s+long)\s+(?P<what>(?!(?:i|we|to|it'?s|there)\b)[^,;?]+?)\s+(?P<be>is|are|starts?|ends?)(?P<day>\s+(?:on\s+)?(?:today|tomorrow|\w+day))?[\s?.!]*$", re.I)


def _asked_straight(text: str) -> str:
    """"Can you tell me when piano is" is "when is piano"; it was told today's events."""
    if not (m := _ASKED_ROUND.match(text)):
        return text
    be = m["be"].lower()
    return (f"{m['ask']} {be} {m['what']}" if be in ("is", "are") else f"{m['ask']} does {m['what']} {be.rstrip('s')}") + (m["day"] or "")


_DAY_SAID = r"(?:(?:this|next)\s+)?(?:today|tomorrow|tonight|(?:sun|mon|tues|wednes|thurs|fri|satur)day)(?:\s+(?:morning|afternoon|evening))?"
_AND_IS_FREE = re.compile(rf"(?P<and>^|\band\s+)is\s+(?P<day>{_DAY_SAID})\s+(?:free|open|empty|clear)\b", re.I)
_IS_IT_ON = re.compile(rf"^\s*is\s+(?P<what>(?!(?:any|some|every|it\b|that\b|this\b|there\b|{_DAY_SAID}))[^,;?]+?)\s+(?:still\s+)?(?:on|at)\s+(?P<when>{_DAY_SAID}|(?:\d{{1,2}}(?::\d\d)?(?:\s*[ap]\.?m)?))[\s?.!]*$", re.I)


_AND_INVITE = re.compile(r"^(?P<all>\s*(?:please\s+)?(?:add|book|schedule|create|set\s+up|plan|put)\s+(?!.*\bwith\b)[^,;?]+?),?\s+and\s+(?:also\s+)?invite\s+(?P<who>(?!(?:him|her|them|everyone|people)\b)(?:(?!\b(?:to|for|on|at|if|when|then)\b)[^,;?]){2,40}?)[\s.!]*$", re.I)


_A_QUESTION = re.compile(r"^\s*(?:when|what|where|how|is|are|am|do|does|which)\s+\S+\s+\S", re.I)


def _asked_of_one(text: str) -> str:
    """"Is physio on monday" is about the physio: it was told today's events. After
    "and", "is monday free" was booked as an event called "Free" (2026-12-26)."""
    if m := _AND_INVITE.match(text):        # it booked "invite noa" at 9 beside the dinner
        return f"{m['all']} with {m['who']}"
    asked = re.split(r",?\s+and\s+(?=(?:when|what\s+time|where|how\s+long)\s+(?:is|are|does)\b)", text, flags=re.I)
    if len(asked) > 1 and all(_A_QUESTION.match(a) for a in asked):
        return "and".join(f'("{_asked_of_one(a)}")' for a in asked)          # "when is physio and when is piano": the first only
    if " and " in text.lower():
        return _AND_IS_FREE.sub(lambda m: f"{m['and']}am I free on {m['day']}", text)
    m = _IS_IT_ON.match(text)
    return f"when is {m['what']}" if m and not re.search(r"\b(?:com|be|go|do|work|hav|leav|arriv|meet|see)ing$|\b(?:if|at|on|good|ok|okay|fine)\b", m["what"], re.I) else text


def _verb_again(text: str) -> str:
    """"Move physio to wednesday and yoga to thursday": the verb is said once. The
    second was read as something to add (2026-12-26). "... and ask noa to bring a
    cake" has a verb of its own."""
    from assistant.intent.list_split import ACTION_VERBS
    if not (m := _ONE_VERB.match(text)) or not re.search(rf"\s{m['how']}\s", m["a"], re.I) or m["b"].split()[0].lower() in ACTION_VERBS:
        return text
    return f"{m['verb']} {m['a']} and {m['verb']} {m['b']}"


#: "delete yesterday's dentist", "move tomorrow's gym to 5": the day is when, not the name
_DAYS_OWN = re.compile(r"(?:(?<=\band\s)|(?<=\bthen\s)|^)(?P<ask>\s*(?:please\s+|(?:can|could)\s+you\s+)?(?:delete|cancel|remove|drop|scrap|skip|move|push|shift|reschedule|postpone|bump|change|make|extend|shorten|rename"
                       r"|(?:when|what\s+time|where)(?:\s+is|'s)))\s+(?:my\s+)?(?P<day>(?:(?:this|next)\s+)?(?:today|tomorrow|yesterday|tonight|(?:sun|mon|tues|wednes|thurs|fri|satur)day))['\u2019]s\s+"
                       r"(?P<what>\S.*?)(?=\s+(?:to|by|from|until|till|at|for|and|an?|one|two|three|half|\d\S*|longer|shorter|earlier|later|forward|back)\b|\s*[,.;?!]|\s*$)", re.I)


def _whose_day(text: str) -> str:
    def put(m):
        day = m["day"]
        return f"{m['ask']} the {m['what']} {'on ' if re.search('(?:sun|mon|tues|wednes|thurs|fri|satur)day$', day, re.I) else ''}{day}"
    return _DAYS_OWN.sub(put, text)


_BACK_THEN = re.compile(r"^(\s*(?:what|who|where|when|how|did)\b.*?\b(?:did|was|were)\b.*?\s)(?:on|last|this\s+past)\s+((?:sun|mon|tues|wednes|thurs|fri|satur)day)\s*(\?*)\s*$", re.I)


def _back_then(text: str) -> str:
    """"What did I do on thursday" is the thursday behind, not the one ahead; "last monday"
    on a friday is four days ago, not eleven (2026-12-26)."""
    if not (m := _BACK_THEN.match(text)):
        return text
    import datetime as dt

    from assistant import clock
    names = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    today = clock.today()
    day = today - dt.timedelta(days=(today.weekday() - names.index(m[2].lower())) % 7 or 7)
    return f"{m[1]}on {day:%B} {day.day}, {day.year}{m[3]}"


def _that_day(text: str) -> str:
    """"Book the dentist sunday at 9 and tell me what else I have that day": sunday,
    the one day said before it. It was read as today (2026-12-26)."""
    m = re.search(r"\b(?:on\s+)?(?:that|the\s+same)\s+day\b", text, re.I)
    named = re.findall(rf"\b{_A_DAY}\b", text[:m.start()], re.I) if m else []
    if len({d.lower() for d in named}) != 1:
        return text
    day = named[0].lower()
    return text[:m.start()] + ("on " if day.endswith("day") and day != "today" else "") + named[0] + text[m.end():]


_SHOPPING = re.compile(r"^(?P<verb>\s*(?:please\s+)?(?:add|buy|get|i\s+need|we\s+need|put)\s+(?:some\s+)?)(?P<what>[a-z][a-z' -]*?)(?P<where>\s+(?:to|on)\s+(?:my|the)\s+(?:[\w-]+\s+){0,2}list)?[\s.!]*$", re.I)
#: the second word of one thing: "tuna salad", "coffee cake", "garlic bread"
_OF_THE_ONE_BEFORE = frozenset("salad cake juice sauce cookies crackers rolls buns muffins pastry chocolate soda snacks beans noodles seltzer herbs spices".split())


def _said_without_commas(text: str) -> str:
    """"Add bread milk eggs and cheese" was one to-do (2026-12-26). Commas only between
    things every one of which is a known grocery, and three of them at least."""
    from assistant.actions.todo.tagging import KEYWORDS
    if not (m := _SHOPPING.match(text)):
        return text
    known, words, items, joined = set(KEYWORDS["Groceries"]), m["what"].lower().split(), [], True
    while words:
        if words[0] == "and" and items:
            words, joined = words[1:], True
            continue
        n = next((n for n in (3, 2, 1) if len(words) >= n and " ".join(words[:n]) in known), 0)
        if not n or not joined and (words[0] in _OF_THE_ONE_BEFORE or words[0] in ("milk", "bread") and items[-1] in ("chocolate", "coffee", "garlic", "pita", "corn", "cheese")):
            return text
        items, words, joined = [*items, " ".join(words[:n])], words[n:], False
    if len(items) < 3:
        return text
    return f"{m['verb']}{', '.join(items[:-1])} and {items[-1]}{m['where'] or ''}"


_MONTH_NAME = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_MONTHS_END = re.compile(rf"\b(by|before|at|on|due|for)\s+(?:the\s+)?end\s+of\s+({_MONTH_NAME})\b(?!\s+\d)", re.I)
_DAYS_LONG = re.compile(rf"\b(?P<n>two|three|four|five|six|seven|[2-7])[\s-]days?(?:[\s-]long)?\s+(?P<what>(?!(?:a|per|in|of|before|after|from|ago|and|or)\b)[a-z]+(?:\s+[a-z]+){{0,3}}?)\s+(?:(?:starting|beginning)\s+(?:on\s+|from\s+)?|from\s+)"
                        rf"(?P<day>{_MONTH_NAME}\s+\d{{1,2}}(?:st|nd|rd|th)?|(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)(?:\s+of\s+{_MONTH_NAME})?|{_A_DAY})[\s.!]*$", re.I)


def _whole_days(text: str) -> str:
    """The days themselves: "before the end of january" was due on the 16th, and "a two
    day conference starting january 18" was one hour (2026-12-26)."""
    import datetime as dt

    from assistant import clock
    from assistant.engine.decompose_validate.resolve import resolve_date

    def last(m) -> str:
        day = resolve_date(f"end of {m[2]}", clock.today())
        return f"{'on' if m[1].lower() in ('at', 'for') else m[1]} {m[2]} {int(day[8:10])}" if day else m[0]
    text = _MONTHS_END.sub(last, text)
    m = _DAYS_LONG.search(text)
    if m and (first := resolve_date(m["day"], clock.today())):
        n = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}.get(m["n"].lower()) or int(m["n"])
        a = dt.date.fromisoformat(first)
        b = a + dt.timedelta(days=n - 1)
        text = f"{text[:m.start()]}{m['what']} from {a:%B} {a.day} to {b:%B} {b.day}"
    return text


_NTH = r"(?:first|second|third|fourth|fifth|tenth|fifteenth|twentieth|\d{1,2}(?:st|nd|rd|th))"
_NTH_OF_EACH = re.compile(rf"\b(?:on\s+)?(?:(?:every|each)\s+(?P<a>{_NTH})\s+(?:day\s+)?of\s+(?:the|each|every)\s+month|(?:every|each)\s+month\s+on\s+the\s+(?P<b>{_NTH})(?!\s+(?:sun|mon|tue|wed|thu|fri|sat|week|day)))\b", re.I)


def repair_command_frames(text: str) -> str:
    """Put a misheard command frame back. Generic, deterministic, no vocabulary."""
    out = text or ""
    for pattern, replacement in _FRAME_REPAIRS:
        out = pattern.sub(replacement, out)
    out = _WORD_REPAIR_RE.sub(lambda m: _WORD_REPAIRS[m.group(1).lower()], out)
    # "the FIRST of every month" as the number every date reader knows
    out = re.sub(r"\b(first|second|third|fourth|fifth|tenth|fifteenth|twentieth)(?=\s+(?:day\s+)?of\s+(?:every|each|the|next)\s+month\b)",
                 lambda m: _ORDINALS[m[1].lower()], out, flags=re.I)
    # "every 1st of the month pay the rent", "every month on the 1st": the shape the date readers know
    out = _NTH_OF_EACH.sub(lambda m: f"on the {_ORDINALS.get((m['a'] or m['b']).lower(), m['a'] or m['b'])} of every month", out)
    out = re.sub(r"^\s*(on the \d+(?:st|nd|rd|th) of every month),?\s+(?!at\b|from\b|until\b)(\S[^,;?]*?)[\s.!]*$", r"\2 \1", out, flags=re.I)
    out = re.sub(r"^\s*from\s+now\s+on,?\s+(\S.*?)\s+(?:is|starts|will\s+be)\s+at\s+(\S+(?:\s*[ap]\.?m\.?)?)[.!]?\s*$",
                 r"move \1 to \2 from now on", out, flags=re.I)
    if m := _BLOCKED.match(out):
        hours = {"morning": "from 9am to 12pm", "afternoon": "from 12pm to 6pm", "evening": "from 6pm to 10pm", "": "all day"}[(m["part"] or "").lower()]
        out = f"add blocked time {m['day']} {hours}"
    # "pop the dentist in the diary": an adding verb no reader knew, kept in the name
    out = re.sub(r"^\s*((?:can|could)\s+you\s+|please\s+)?(?:pop|stick|bung|slot|chuck)\s+(?=\S.*?\s(?:in|on)(?:to)?\s+(?:my|the)\s+(?:diary|calendar)\b)",
                 lambda m: f"{m[1] or ''}put ", out, flags=re.I)
    return _said_without_commas(_told_done(_whose_day(_asked_of_one(_asked_straight(_verb_again(_the_same_one(_back_then(_that_day(_say_from(_spell_days_out(_days_but(_weeks_on(_whole_days(repair_day_words(out)))))))))))))))


def _peel_stop_keywords(transcript: str, extra_phrases: list[str] | None = None) -> str:
    """Every trailing stop keyword off, not just the last one.

    The regex is anchored at the end, so one pass removes one keyword: "add
    milk, done, execute" came out as "add milk, done" and the parser was left
    to make sense of a title ending in "done". Peeling until nothing more
    matches is also what makes the stop-word-only case visible — "that's it"
    and "set events" reduce to nothing at all, which is the signal the engine's
    front door reads (`is_ignorable`).
    """
    stop_re = build_stop_re(extra_phrases) if extra_phrases else _STOP_RE
    cur = (transcript or "").strip()
    prev = None
    while cur != prev:
        prev = cur
        cur = stop_re.sub("", cur).strip()
    return cur


def strip_stop_keyword(transcript: str, extra_phrases: list[str] | None = None) -> str:
    """Remove trailing stop keywords from the transcript.

    Falls back to the original when that leaves nothing: the words were ALL
    stop words, and an empty string downstream is less informative than what
    was actually said. `is_ignorable` is the check that catches that case.
    """
    cleaned = _peel_stop_keywords(transcript, extra_phrases)
    return cleaned if cleaned else transcript


def is_ignorable(raw_text: str, extra_phrases: list[str] | None = None) -> bool:
    """Nothing to act on — the cheapest read there is, and the first one taken.

    Three shapes of non-command reach the brain: silence that transcribed to
    nothing, a recording that is only the word that ended it ("execute"), and
    a false start. All three used to be found by `run()` — i.e. AFTER the
    engine had queued behind whatever command was already running and loaded
    the config. The engine's front door calls this first instead, so an empty
    transcript costs microseconds and never waits on the run lock.

    `run()` keeps its own check: this one is deliberately built-in-stop-words
    only (it is called before any config is read), so a user's custom stop
    phrase is caught one step later rather than not at all.
    """
    if not (raw_text or "").strip():
        return True
    text = _peel_stop_keywords(raw_text, extra_phrases)
    if _HELLO.match(text) or _THANKS.match(text):
        return True
    return is_trivial_transcript(text) and not is_follow_up(text)


# ---------------------------------------------------------------------------
# False starts. Four of these were once parsed, executed and remembered as
# real commands ("Execute.", "No.", "I need a b-"), teaching the model that
# junk is normal. Trivial means: not parsed, not executed, not remembered.
# ---------------------------------------------------------------------------

_FILLER = frozenset({
    "a", "an", "the", "um", "uh", "er", "hmm", "ok", "okay", "yes", "yeah",
    "no", "nope", "yep", "so", "and", "but", "well", "just", "please",
})


#: Said for a command with no English in it (Gil, 2026-12-25); an English
#: command with a Hebrew name in it is read as always.
ENGLISH_ONLY = "I only understand commands in English for now."


def another_language(text: str) -> bool:
    """Two words or more in other letters, and none in ours."""
    return not re.search(r"[A-Za-z]", text or "") and len(re.findall(r"[^\W\d_]{2,}", text or "")) > 1


_HELLO = re.compile(r"^\W*(?:hello|hi|hey|good\s+(?:morning|afternoon|evening))(?:\s+there)?\W*$", re.I)
_THANKS = re.compile(r"^\W*(?:ok(?:ay)?\W+)?(?:thanks|thank\s+you|cheers)(?:\s+(?:a\s+lot|so\s+much|very\s+much))?\W*$", re.I)


def small_talk(typed: str) -> str:
    """What to say to something typed that asks for nothing (Gil, 2026-12-26: "hello" got an
    empty reply). Only typed: a silent recording often comes back as "Thank you."."""
    if _THANKS.match(typed):
        return "You're welcome."
    from assistant.actions.calendar.questions import SAID
    return ("Hello. " if _HELLO.match(typed) else "") + SAID["help"] if re.search(r"\w", typed) else ""


def is_trivial_transcript(text: str) -> bool:
    """True when there is nothing here to act on."""
    words = [w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if w]
    if not words:
        return True
    if words[-1] == "undo":
        return False            # answered, that it cannot
    meaningful = [w for w in words if w not in _FILLER and len(w) > 1]
    # One meaningful word is an instruction only if it names something to do,
    # and by this point the stop words are already gone — so it does not.
    return len(meaningful) < 2


def run(state: EngineState, cfg) -> EngineState:
    from assistant.stt.vocab import apply_vocab, get_vocab
    from assistant.trace import DONE, VOCAB

    # Peeled, not merely stripped — and the peeled value is what decides
    # whether this is a command at all. "that's it" and "set events" are stop
    # keywords that happen to be two words each, so the old
    # strip-then-fall-back-to-the-original left two "meaningful" words on the
    # state and the whole chain ran on a transcript that said nothing.
    bare = _peel_stop_keywords(state.raw_text, cfg.audio.stop_phrases)
    text = bare or state.raw_text
    # Spoken noise comes off HERE, once, so everything downstream is generic
    # (Gil's architecture call): the "mhmm"/"umm" openers, the courtesy
    # wrapper, a trailing "or something", a mid-sentence self-correction.
    # This used to live inside FastRule's own normalisation, so the DEEP
    # track never got it — and real-usage review showed the LLM path failing
    # 5 of 5 on rambling dictation that opened with exactly these words.
    # Courtesy is left ON here: FastRule's interrogative gate reads the raw
    # words to tell a question from a polite imperative.
    from assistant.intent.cleanup import strip_spoken_noise
    heard, text = text, strip_spoken_noise(text, drop_courtesy=False)
    if is_follow_up(heard) and not is_follow_up(text):
        text = heard            # "actually tuesday": the opener is what makes it a correction
    # ...and the command FRAME itself, which the noise passes cannot reach:
    # the damage is INSIDE a fixed phrase the routing depends on, not around
    # it. Runs after the stutter collapse so "remind me me to" is already one
    # "me" by the time the frame is matched.
    text = name_it(repair_command_frames(text))

    if not bare or is_trivial_transcript(text):
        state.ignored = True
        state.text = text
        state.parse_path = "ignored"
        if state.trace:
            state.trace.step(DONE, "Nothing to do",
                             "Heard a stop word or a false start, nothing to act on.")
        return state

    text, vocab_fixes = apply_vocab(text, source=state.source)
    state.text = text
    state.corrections = [c.to_dict() for c in vocab_fixes]

    # Words the vocabulary is *not* sure about. With a capable client and the
    # setting on, these gate execution behind a "please edit the transcription"
    # round-trip; otherwise they ride along as advisory `uncertain_words`, the
    # existing tap-a-word affordance.
    doubtful: list = []
    try:
        doubtful = get_vocab().suggestions(text)
    except Exception:
        doubtful = []
    confirm = bool(getattr(getattr(cfg, "engine", None), "confirm_transcript", False))
    if doubtful and confirm and state.supports_edit:
        state.needs_edit = list(doubtful)

    if state.trace:
        state.trace.step(
            VOCAB, "Vocabulary",
            ("Fixed " + ", ".join(f"{c.original}→{c.replacement}" for c in vocab_fixes))
            if vocab_fixes else "No corrections needed",
            transcript=text, corrections=state.corrections or None,
        )
    return state


def uncertain_words(text: str) -> list:
    """Advisory low-confidence words for the client's tap-a-word UI."""
    try:
        from assistant.stt.vocab import get_vocab
        return get_vocab().suggestions(text)
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Learning from the needs_edit round-trip — so the gate fires LESS over time.
# The endpoint calls these before re-running the corrected transcript; they
# are stage-1 public API (like validate's readers), not part of run().
# ---------------------------------------------------------------------------

def _confirms_path() -> str:
    """Confirmation counters live BESIDE the vocabulary, never inside it —
    vocab.json is hand-curated and junk written there degrades the assistant."""
    import os

    from assistant.stt.vocab import VOCAB_PATH
    return os.path.join(os.path.dirname(VOCAB_PATH), "transcript_confirms.json")


CONFIRMS_TO_WHITELIST = 2


def learn_from_edit(original: str, edited: str, source: str = "test") -> list:
    """The user's saved edit is a correction they already typed out: each word
    they replaced becomes a vocab alias (misheard → meant), so the same
    mishearing auto-corrects next time and the gate stays quiet. Returns the
    (wrong, right) pairs learned."""
    import difflib

    from assistant.stt.vocab import get_vocab

    o_words = original.split()
    e_words = edited.split()
    pairs: list = []

    def teach(wrong: str, right: str) -> None:
        try:
            # add_alias creates `right` as a vocab word when it is new.
            get_vocab().add_alias(wrong, right)
            pairs.append((wrong, right))
        except Exception:
            logger.warning("Could not learn the alias %r -> %r", wrong, right,
                           exc_info=True)

    sm = difflib.SequenceMatcher(None, [w.lower() for w in o_words],
                                 [w.lower() for w in e_words])
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace":
            continue
        # A PHRASE, when either side is more than one word. This is the shape
        # boundary damage actually takes — Whisper does not keep a term's word
        # boundaries when it mishears it, so "poker night" comes back as
        # "pokernight" (1 word for 2) or "poe konaight" (2 for 2, but neither
        # word is right). Both were being thrown away or, worse, learned as
        # separate word aliases: "konaight" -> "night" hangs a nonsense alias
        # on a common English word, where it can fire on anything.
        #
        # Learned as ONE term with ONE alias, so the next occurrence is an
        # exact hit rather than another guess — and it is learned from the
        # only source that can know it, the speaker correcting it. Deriving
        # phrases from past transcripts was tried and measured first: it
        # cannot reach a term that is ALWAYS misheard, because such a term
        # never appears correctly in the history to be derived from
        # (DEVQA.md, 2026-09-19).
        span_o = (i2 - i1) > 1 or (j2 - j1) > 1
        if span_o:
            wrong = " ".join(o_words[i1:i2]).strip(".,!?;:")
            right = " ".join(e_words[j1:j2]).strip(".,!?;:")
            # A whole clause is not a term. Four words either side is already
            # generous for a name, a place or a piece of shorthand.
            if (wrong and right and wrong.lower() != right.lower()
                    and (i2 - i1) <= 4 and (j2 - j1) <= 4):
                teach(wrong, right)
            continue
        if (i2 - i1) != (j2 - j1):
            continue                      # only clean word-for-word swaps teach
        for k, (wrong, right) in enumerate(zip(o_words[i1:i2], e_words[j1:j2])):
            wrong = wrong.strip(".,!?;:")
            right = right.strip(".,!?;:")
            if not wrong or not right or wrong.lower() == right.lower():
                continue
            # A REAL ENGLISH WORD NEVER BECOMES A BARE ALIAS. An alias is exact
            # and unguarded — `if window in alias_keys: reason, score =
            # "alias", 1.0` — so it fires wherever the word appears, forever.
            # Correcting "REWIND me to pick up the parcel" to "REMIND me to..."
            # taught `rewind -> remind`, and then:
            #
            #     "rewind the video to the start" -> "remind the video to ..."
            #     "please rewind that podcast"    -> "please remind that ..."
            #
            # So when the misheard word is itself ordinary English, the alias
            # is widened to include the next word — which the edit left
            # unchanged, so it is context the speaker confirmed. "rewind me"
            # -> "remind me" fires on the frame and leaves the video alone.
            try:
                from assistant.stt.vocab import _english
                ordinary = wrong.lower() in _english()
            except Exception:
                ordinary = False
            if ordinary:
                nxt_o = o_words[i1 + k + 1].strip(".,!?;:") if i1 + k + 1 < len(o_words) else ""
                nxt_e = e_words[j1 + k + 1].strip(".,!?;:") if j1 + k + 1 < len(e_words) else ""
                if not nxt_o or nxt_o.lower() != nxt_e.lower():
                    continue          # no confirmed context — teach nothing
                wrong, right = f"{wrong} {nxt_o}", f"{right} {nxt_e}"
            teach(wrong, right)
    return pairs


def confirm_unchanged(text: str) -> list:
    """The user looked and sent the words back untouched: each doubted word
    earns a confirmation, and at CONFIRMS_TO_WHITELIST it joins the vocabulary
    as itself — the gate never asks about it again. Returns words whitelisted
    this time."""
    import json
    import os

    from assistant.stt.vocab import get_vocab

    try:
        doubted = [s.get("heard") for s in get_vocab().suggestions(text) if s.get("heard")]
    except Exception:
        return []
    if not doubted:
        return []
    path = _confirms_path()
    try:
        with open(path, encoding="utf-8") as f:
            counts = json.load(f)
    except Exception:
        counts = {}
    promoted = []
    for word in doubted:
        key = word.lower()
        counts[key] = int(counts.get(key, 0)) + 1
        if counts[key] >= CONFIRMS_TO_WHITELIST:
            try:
                get_vocab().add_word(word)
                promoted.append(word)
            except Exception:
                logger.warning("Could not add %r to the vocabulary", word, exc_info=True)
                continue
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(counts, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception:
        logger.warning("Could not save the word confirm counts to %s", path, exc_info=True)
    return promoted
