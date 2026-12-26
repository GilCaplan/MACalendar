"""Rules for EDITS and DELETES — which existing record the speaker meant.

Targeting, not value resolution: anaphora ("the one I just made"), filling a
move's missing time, and refusing to create when the sentence asked to remove.
`relative_dates` survives here for ONE reason — the anaphora guard needs to
know whether the command names a date at all. It is no longer used to decide
any event's date; that was the index-pinning bug behind `a987aba`.

RETIRED FROM `validate.py` (Gil, 2026-09-08). That module was the ported v1
implementation of this stage; `resolve.py` + `checks.py` replaced everything it
did with VALUES, and what remained were rules that were never value resolution.
Leaving them in a file called `validate.py` made the file's name a lie, so they
live where they belong. The original is in `retired/decompose-validate-v1/`.
"""
from __future__ import annotations

import datetime as _dt
import re

from assistant import clock as _clock  # the moment the command was SAID
from assistant.common.wordlists import WEEKDAY_ABBR_INDEX as _WEEKDAY_WORDS  # noqa: E402
from assistant.engine.decompose_validate.text_helpers import spoken_times

_REMOVE_SHAPE = re.compile(
    r"^(remove|delete|clear|take)\s+['\"]?(.+?)['\"]?\s+(?:from|off)\s+", re.I)
# The from-less forms: "get rid of this list", "erase/earse the next birthday
# event", "throw away X". Group 2 is the target.


# The from-less forms: "get rid of this list", "erase/earse the next birthday
# event", "throw away X". Group 2 is the target.
_REMOVE_LOOSE = re.compile(
    r"^(?:please\s+)?(get rid of|erase|earse|era[sz]e|trash|throw away|discard|"
    r"remove|delete|clear|cancel)\s+['\"]?(.+?)['\"]?\s*$", re.I)


_CREATE_VERB = re.compile(r"\b(add|create|make|set|book|schedule|new|start|open)\b", re.I)

#: The speaker's own CREATE FRAME at the head of an item's words: "remind me
#: to …", "set a reminder to …", "note to self …", "add … to my list". When
#: it is there, a remove verb after it is the TITLE'S — "remind me to cancel
#: the subscription" is a to-do called "cancel the subscription" — never an
#: instruction to delete (cycle 45, 2026-09-22).
_CREATE_FRAME = re.compile(
    r"^\s*(?:(?:hey|um|uh|so|ok|okay|please|yeah)\b[,\s]*)*"
    r"(?:remind\s+me\s+(?:to|about)|set\s+(?:a|an|me\s+a)\s+(?:reminder|remindar|alert)\s+to|"
    r"note\s+to\s+self|add|put|write\s+down|jot\s+down)\b", re.I)


def relative_dates(transcript: str) -> list:
    """Deterministic reading of relative-date phrases, in order of appearance.

    'thursday' = coming Thursday (today if today is Thursday); 'next thursday'
    = that weekday in NEXT calendar week; 'tomorrow', 'today/tonight',
    'the 19th' handled too. Returns ISO dates.
    """
    today = _clock.today()
    out = []
    t = transcript.lower()
    pat = re.compile(
        r"\b(day after tomorrow|tomorrow|today|tonight|this evening|this morning|"
        r"(?:next|this|coming)\s+(?:week\s+(?:on\s+)?)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?|"
        r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?|"
        r"(?:on\s+)?the\s+(\d{1,2})(?:st|nd|rd|th)\b)")
    # "the 12th of August" names a month — the bare-ordinal branch must not
    # claim it and resolve to the next 12th of *any* month.
    _MONTHS = ("january|february|march|april|may|june|july|august|september|"
               "october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")
    for m in pat.finditer(t):
        full = m.group(1)
        if full == "day after tomorrow":
            out.append((today + _dt.timedelta(days=2)).isoformat())
        elif full == "tomorrow":
            out.append((today + _dt.timedelta(days=1)).isoformat())
        elif full in ("today", "tonight", "this evening", "this morning"):
            out.append(today.isoformat())
        elif m.group(2):                                   # next/this <weekday>
            wd = _WEEKDAY_WORDS[m.group(2)]
            days = (wd - today.weekday()) % 7
            if full.startswith("next"):
                days = (7 - today.weekday()) + wd          # NEXT calendar week
            out.append((today + _dt.timedelta(days=days)).isoformat())
        elif m.group(3):                                   # bare weekday
            wd = _WEEKDAY_WORDS[m.group(3)]
            days = (wd - today.weekday()) % 7
            out.append((today + _dt.timedelta(days=days)).isoformat())
        elif m.group(4):                                   # the 19th
            around = t[max(0, m.start() - 18):m.end() + 18]
            if re.search(rf"\b(?:{_MONTHS})\b", around):
                continue                                   # month named — leave it
            n = int(m.group(4))
            d0 = today
            for _ in range(3):
                try:
                    cand = d0.replace(day=n)
                except ValueError:
                    cand = None
                if cand and cand >= today:
                    out.append(cand.isoformat())
                    break
                d0 = (d0.replace(day=1) + _dt.timedelta(days=32)).replace(day=1)
    return out


_TO_A_DAY = re.compile(r"\b(?:(?<!\d )to\s+(?:noon|\d{1,2}(?::\d\d)?(?:\s?[ap]m)?)\s+(?:on\s+)?(?=[a-z])|(?:to|until|till)\s+)(?:(?:the|this|next|coming)\s+)*(?:(?:day after )?tomorrow|today|tonight|"
                       rf"(?:{'|'.join(_WEEKDAY_WORDS)})s?|\d{{1,2}}(?:st|nd|rd|th))\b")


def _rule_anaphor_guard(state, intent, tl, rel, action) -> None:
    """Row 10/47: "the one I just made" is an anaphor, never a title guess;
    a day named in the sentence pins the search to that day."""
    if re.search(r"\b(just (made|created|added|set|scheduled)|last (event|one)|the one i just|you just)\b", tl) \
            and not getattr(intent, "match_date", None) and not getattr(intent, "match_start_time", None):
        if (getattr(intent, "match_title", "") or "").lower() != "it":
            state.add_fix("validate", "anaphor_guard", intent.match_title, "it",
                          note="refers to the last event")
            intent.match_title = "it"
    elif action == "update_event" and (to := _TO_A_DAY.search(tl)):
        # "move the car service to sunday": sunday is where it goes. Looked for
        # on that day, it was never found (2026-12-25). "Move tuesday's yoga to
        # thursday" names both, and was moved to the tuesday it is on.
        there, here = relative_dates(to.group(0)), relative_dates(tl[:to.start()])
        if there and getattr(intent, "new_date", None) in (None, "", *here):
            intent.new_date = there[0]
        if here and not getattr(intent, "match_date", None):
            intent.match_date = here[0]
    elif rel and not getattr(intent, "match_date", None):
        state.add_fix("validate", "anaphor_guard", "", rel[0], note="day said in the sentence")
        intent.match_date = rel[0]
        if action == "update_event" and len(rel) > 1 and not getattr(intent, "new_date", None):
            intent.new_date = rel[1]


def _rule_move_time_fill(state, intent, transcript) -> None:
    """"moved from 9:30 to 9" once became new_start_time=09:30 — the origin
    filed as the destination — and "move my 1pm meeting to 3pm" updated
    nothing. The words "from X" and "to Y" are deterministic: X is which
    event is meant, Y is where it goes, and an explicit reading beats
    whatever the model filed (same doctrine as relative_date_pin)."""
    if any(getattr(intent, f, None) for f in ("shift_minutes", "stretch_minutes", "length_minutes")):
        return                              # "to 45 minutes" is a length, not a clock
    from assistant.engine.decompose_validate import resolve as _R
    tl = transcript.lower().replace(".", ":")
    _T = r"(\d{1,2}(?::\d{2})?)\s*(am|pm|a:m|p:m)?"

    def _resolve(num: str, ap: str, prefer_pm: bool | None) -> str:
        h, mm = (num.split(":") + ["00"])[:2]
        h = int(h)
        ap = (ap or "").replace(":", "")
        if ap == "pm" and h < 12:
            h += 12
        elif ap == "am" and h == 12:
            h = 0
        elif not ap and 1 <= h <= 11 and prefer_pm:
            h += 12
        return f"{h:02d}:{mm}"

    m = re.search(rf"\bfrom\s+{_T}\s+to\s+{_T}\b", tl)
    if m:
        if re.search(rf"\b(?:to|on|for)\s+(?:next\s+|this\s+)?(?:{'|'.join(_R.WEEKDAYS)}|tomorrow|today)\b", tl[:m.start()]) \
                and (hours := _R.resolve_range(m.group(0), tl)):
            # "move the dentist to monday from 2 to 4": the day it goes to is
            # said, so these are its new hours, not where it was
            intent.new_start_time, intent.new_end_time = hours
            return
        said_pm = (m.group(2) or "").startswith("p") or None
        # a bare hour by the convention every reader has: "from 2 to 4" was
        # looked for at 02:00 and moved to 04:00 (2026-12-26)
        by_habit = _R.resolve_clock("at " + m.group(1), tl) if not m.group(2) else None
        src = by_habit or _resolve(m.group(1), m.group(2), None)
        dst = _resolve(m.group(3), m.group(4), prefer_pm=int(src[:2]) >= 12 if said_pm is None else said_pm)
        if getattr(intent, "new_end_time", None):
            intent.new_end_time = None              # it keeps its length
        changed = []
        if getattr(intent, "match_start_time", None) != src:
            intent.match_start_time = src
            changed.append(f"match {src}")
        if getattr(intent, "new_start_time", None) != dst:
            intent.new_start_time = dst
            changed.append(f"new {dst}")
        if changed:
            state.add_fix("validate", "move_time_fill", "", " ".join(changed),
                          note="“from X to Y” says which event and where it goes")
        return

    m = re.search(rf"\bto\s+{_T}\b", tl)
    if not m:
        return
    # A destination without a "from": the OTHER spoken time (if exactly one)
    # is which event is meant.
    dst_raw = _resolve(m.group(1), m.group(2), None)
    ms = getattr(intent, "match_start_time", None)
    prefer_pm = int(str(ms)[:2]) >= 12 if ms else None
    others = {t for t in spoken_times(transcript)
              if (int(t[:2]) % 12, t[3:5]) != (int(dst_raw[:2]) % 12, dst_raw[3:5])}
    other_keys = {(int(t[:2]) % 12, t[3:5]) for t in others}
    if not ms and len(other_keys) == 1:
        k = other_keys.pop()
        cands = sorted(t for t in others if (int(t[:2]) % 12, t[3:5]) == k)
        intent.match_start_time = cands[-1] if len(cands) > 1 else cands[0]
        ms = intent.match_start_time
        prefer_pm = int(ms[:2]) >= 12
    dst = _resolve(m.group(1), m.group(2), prefer_pm)
    if ms is None and not m.group(2):       # "move the dentist to 4" is 16:00, as everywhere (it was 04:00)
        dst = _R.resolve_clock("at " + m.group(1), tl) or dst
    from assistant.intent.rule_parser import _extend_verbs
    if set(tl.split()) & _extend_verbs():
        # "extend the class to 5pm" is where it ENDS; it moved the start (2026-12-25)
        if not getattr(intent, "new_end_time", None):
            intent.new_end_time = dst
            state.add_fix("validate", "move_time_fill", "", dst, note="“to X” is where it ends")
        if getattr(intent, "new_start_time", None) in (dst, intent.new_end_time):
            intent.new_start_time = None
        return
    if getattr(intent, "new_start_time", None) != dst:
        old = getattr(intent, "new_start_time", None)
        intent.new_start_time = dst
        state.add_fix("validate", "move_time_fill", str(old or ""), dst,
                      note="“to X” is where it moves")


def _rule_create_from_remove_guard(state, item, intent) -> None:
    """Dataset triage: "remove 'table' from furniture" CREATED a task named
    "remove table from furniture". A create whose own title is a remove
    instruction is the parser echoing the words back — it becomes the delete
    it says, never a new row."""
    title = (getattr(intent, "title", None)
             or (getattr(intent, "titles", None) or [""])[0] or "")
    m = _REMOVE_SHAPE.match(title.strip()) or _REMOVE_LOOSE.match(title.strip())
    if not m:
        return
    # NOT when the speaker framed it as a create (cycle 45, 2026-09-22). The
    # seeded Board D found "remind me to cancel the subscription", "hey remind
    # me to cancel the subscription in two days" and "add cancel the
    # subscription to my list" all committed as `delete_todo "the
    # subscription"` — a wrong DELETE, the harm class weighted 4 — while the
    # front door had read every one as the to-do it is. The echo this guard
    # exists for ("remove 'table' from furniture") has no frame in front.
    # The front door's item is its title alone, so the frame is looked for in the
    # sentence too: "remind me to cancel yoga" deleted yoga (2026-12-26).
    if _CREATE_FRAME.match(getattr(item, "text", "") or "") or re.search(
            rf"\b(?:remind\s+me|reminder|note\s+to\s+self|remember)\b[^.;?!]*?\b(?:to|about)\s+{re.escape(title.strip())}",
            state.text or "", re.I):
        return
    from assistant.actions.todo.intent import DeleteTodoIntent
    target = m.group(2).strip()
    try:
        item.action = "delete_todo"
        item.intent = DeleteTodoIntent(match_title=target)
    except Exception:
        item.intent = None      # cannot build the delete: drop the echo-create
    state.add_fix("validate", "create_from_remove_guard", title, target,
                  note="a remove instruction is a delete, not a new row")

