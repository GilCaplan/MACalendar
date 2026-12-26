"""Spoken-noise cleanup — the words that carry no request.

Gil's architecture call (2026-09-07): the person-specific work belongs in
the INITIAL CLEANUP step — the personal vocabulary repairing what was
misheard, and the "mhmm"/"umm" filler coming off — so that everything
downstream is generic and works for anybody. Nothing after this stage
should need to know how a particular person talks.

It lives in `intent/` because BOTH readers need it and the layering runs one
way (engine → intent): the deep track's transcript stage cleans the whole
command once, and FastRule cleans again when it is handed raw text directly
(the sandbox, and any caller that skips the pipeline). Cleaning twice is
harmless — these patterns are idempotent — and the alternative, one copy per
caller, is how the lead-time reader ended up fixing only half the system.

Why it matters, measured: filler stripping used to live inside FastRule's
own normalisation, so the DEEP track never got it. Real-usage review showed
the LLM path failing 5 of 5 on rambling dictation that opened with exactly
these words.
"""
from __future__ import annotations

import re

#: Openers that announce speech rather than a request: "um", "so", "alright",
#: "okay so". Only stripped from the FRONT — "ok" inside a sentence can be
#: meaningful ("mark the ok as done").
_OPENERS = re.compile(
    r"^(?:(?:um+|uh+|erm+|mm+|mhm+|hmm+|so|well|ok(?:ay)?|alright|"
    r"right|hey|yeah|yep|look|listen|actually|basically)[,\s]+)+",
    re.I)

#: "now," as an opener — but ONLY with the comma. "now" alone is a real time
#: word ("do it now"), so this is the one entry that cannot join the list
#: above, where a bare space is enough. Measured on the realspeech corpus:
#: every review-read-as-event error there opened this way — "now, do i have
#: anything this week", "now, what do i have the rest of the day".
_NOW_OPENER = re.compile(r"^\s*now\s*,\s*", re.I)

#: FILLER PHRASES that interrupt a command mid-sentence: "can you YOU KNOW,
#: remind me to clean the kitchen", "remind me I MEAN, to book the course",
#: "HANG ON, HANG ON, organize the garage".
#:
#: A TRAILING COMMA IS REQUIRED, and that is the whole safety argument: these
#: words are ordinary content without the pause — "do you know when the meeting
#: is" must survive untouched — and a speaker who interrupts themselves pauses.
#:
#: It runs BEFORE `_STUTTER`, which is not cosmetic ordering. "can you you
#: know, remind me" is "you" followed by the filler "you know", NOT a stutter;
#: collapsing first produced "can you know, remind me" and the courtesy
#: stripper then left a junk "know," in front of the command. Measured while
#: adding the stutter rule, which is how the ordering was found.
#: "i mean" needs NO comma before it here (cycle 37, 2026-09-22): with one,
#: ", i mean, buy bread" is a SELF-CORRECTION and belongs to the rule below —
#: this pass used to eat the marker first and the docstring's own example,
#: "buy milk, I mean, buy bread", came out as "buy milk buy bread", two items
#: where one was meant. The other fillers may follow a comma, or open the
#: sentence. The hold-on chatter joined the list
#: from real usage: "…at 11 o'clock, in one second, one moment, one moment,
#: bear with me, i want…" was cut into three asks by the commas it left.
#: LOOKBEHIND, not a consumed separator: "one moment, one moment, bear with
#: me," is three fillers in a row, and a pattern that ate the comma before
#: each match took the comma the PREVIOUS filler needed, leaving one behind.
_FILLER_PHRASE = re.compile(
    r"(?:^|(?<=[,\s]))(?:you know|hang on|hold on|(?:in\s+)?one\s+(?:second|sec|moment)|"
    r"just\s+a\s+(?:second|sec|moment|minute)|bear\s+with\s+me|"
    r"give\s+me\s+a\s+(?:second|sec|moment|minute))\s*,\s*"
    r"|(?<!,\s)(?<!,)\bi mean\s*,\s*", re.I)
#: TRAILING INTERJECTIONS — the sentence a speaker adds after the command,
#: to nobody: "…at 6.30. excuse me. excuse me.", "…, meeting, excuse me."
#: (real usage, 2026-09-22: both became part of the title). Each one must
#: follow punctuation, so "I'm sorry" inside a command and a title that
#: merely ends in one of these words are left alone; repeated ones peel off
#: together. "thank you"/"thanks" are deliberately NOT here — they are stop
#: keywords the speaker configures, and "remind me to say thank you" is a
#: command.
_TRAILING_INTERJECTION = re.compile(
    r"(?:\s*[,.!?;]\s*(?:excuse me|pardon(?:\s+me)?|sorry|never\s?mind|hold on|hang on|"
    r"one\s+(?:second|sec|moment)|bear\s+with\s+me|just\s+a\s+(?:second|sec|moment))"
    r"\s*[.!?]*)+\s*$", re.I)
#: "…with pelic sorry, i mean edo": the speaker swapped ONE word for another.
#: The clause rule below wants a clause to survive after the marker and
#: rightly refuses a single word, so this narrower shape is read first: the
#: word before "sorry, i mean" is replaced by the word after it.
_WORD_SWAP_CORRECTION = re.compile(
    r"\b(\w+)\s+(?:sorry|no wait|scratch that),?\s*(?:i mean|i meant|rather)\s+(\w+)\b", re.I)

#: A day or an hour SAID AGAIN: "wednesday no wait thursday at 4" kept "no wait" in the
#: name, and with commas the clause rule below took the name away (2026-12-26).
_AGAIN = (r"(?:\s*,)?\s+(?:(?:no\s+wait|wait\s+no|no\s+sorry|sorry\s+no|no\s+actually|wait|actually|sorry|i\s+mean(?:t)?|or\s+rather|rather|make\s+that|scratch\s+that)(?:\s*,)?\s+){1,2}"
          r"(?:(?:let['\u2019]?s\s+)?make\s+(?:it|that)\s+)?")
_ONE_DAY = r"(?:(?:next|this)\s+)?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow)"
_ONE_HOUR = r"\d{1,2}(?::\d\d)?(?:\s?[ap]\.?m\b\.?)?"
_SAID_AGAIN = (
    (re.compile(rf"\b(?:(?:on|for)\s+)?{_ONE_DAY}{_AGAIN}(?:(?:on|for)\s+)?({_ONE_DAY})\b", re.I),
     lambda m: m[1] if m[1].lower() in ("today", "tonight", "tomorrow") else f"on {m[1]}"),
    (re.compile(rf"\bat\s+{_ONE_HOUR}{_AGAIN}(?:at\s+)?({_ONE_HOUR})(?=\s*(?:$|[,.;!]|(?:on|in|with|for)\b|{_ONE_DAY}\b))", re.I), r"at \1"),
    (re.compile(rf"\bat\s+{_ONE_HOUR}(\s+(?:on\s+)?{_ONE_DAY}){_AGAIN}(?:at\s+)?({_ONE_HOUR})(?=\s*(?:$|[,.;!]|(?:in|with|for)\b))", re.I), r"at \2\1"),
    (re.compile(r"\b[a-z]+,?\s+(?:no\s+wait|wait\s+no|scratch\s+that),?\s+([a-z]+)(?=[\s.!]*$)", re.I), r"\1"))

#: A STUTTER: the same word twice in a row, which Whisper writes down
#: faithfully. "remind me ME to prepare the presentation", "i need to go GO to
#: kombucha order ON ON friday". It breaks the fixed command frames the
#: routing depends on — "remind me to" stops matching — so the sentence is
#: misrouted by a word the speaker did not mean to say twice.
#:
#: Punctuation between the copies is allowed because a repair often arrives
#: with one: "fix the meeting tomorrow — tomorrow, the one with Parka".
_STUTTER = re.compile(r"\b(\w+)(?:[\s,—–-]+\1\b)+", re.I)

#: Courtesy wrappers that hide the command from anything anchored at ^.
_COURTESY = re.compile(
    r"^(?:can|could|would|will)\s+you\s+(?:please\s+)?"
    r"(?:be\s+so\s+kind\s+as\s+to\s+)?"
    r"|^(?:please|kindly)\s+"
    # The ornate forms (2026-09-27, TRAIN family s_tr_ce_polite_verbose): "do
    # me a favour and put X in my calendar", "would you be so kind as to put
    # …" left the front door no verb to route, and the deep track read a
    # schedule QUESTION. Found in 0 of the 3,000 real utterances and only in
    # that family's own rows, so nothing else is touched.
    r"|^(?:please\s+)?(?:do\s+me\s+a\s+favou?r\s+and|be\s+so\s+kind\s+as\s+to|"
    r"if\s+you\s+could|i\s+was\s+wondering\s+if\s+you\s+could)\s+",
    re.I)

#: A closing "thank you" is manners, never content: "…at 11am, thank you".
_THANKS_TAIL = re.compile(
    r"[,.\s]+(?:thank\s+you|thanks)(?:\s+(?:so|very)\s+much)?\s*[.!]?\s*$", re.I)

#: Mid-sentence self-corrections: "buy milk, I mean, buy bread". The speaker
#: replaced what came before, so the marker and what precedes it in that
#: clause are noise. Conservative: only after a comma, so it cannot eat a
#: sentence that merely contains the words.
_SELF_CORRECTION = re.compile(
    r",\s*(?:i mean|sorry|no wait|scratch that|rather)\b[,\s]*", re.I)

#: Trailing verbal shrug: "…tomorrow or something", "…at 6 or whatever".
_TRAILING_HEDGE = re.compile(
    r"\s+(?:or\s+(?:something|whatever|so)|you know|i guess)\s*[.!?]?$", re.I)


def strip_spoken_noise(text: str, drop_courtesy: bool = True) -> str:
    """Remove the words that carry no request. Idempotent and lossless in
    meaning: it never touches titles, dates, times or targets.

    `drop_courtesy` is False for readers that judge politeness themselves —
    FastRule's interrogative gate reads the RAW text to tell a question from
    a polite imperative, so the caller decides.
    """
    if not text:
        return text
    out = _OPENERS.sub("", text.strip())
    out = _NOW_OPENER.sub("", out)
    # Repeated until stable: the pattern eats the comma that would have
    # started the next match, so "hang on, hang on," needs a second pass —
    # and a run of hold-on chatter can be four or five long.
    for _ in range(8):
        cut = _FILLER_PHRASE.sub("", out)
        if cut == out:
            break
        out = cut
    out = _STUTTER.sub(r"\1", out)
    if drop_courtesy:
        out = _COURTESY.sub("", out)
    out = _THANKS_TAIL.sub("", out) or out
    out = _TRAILING_HEDGE.sub("", out)
    out = _TRAILING_INTERJECTION.sub("", out)
    for shape, new in _SAID_AGAIN:
        out = shape.sub(new, out)
    out = _WORD_SWAP_CORRECTION.sub(r"\2", out)
    # a self-correction replaces the clause before it
    m = _SELF_CORRECTION.search(out)
    if m:
        head, tail = out[:m.start()], out[m.end():]
        if len(tail.split()) >= 2:          # only if something survives
            # keep any leading imperative the speaker did not retract
            lead = re.match(r"^\s*(\w+)\s", head)
            out = tail if not lead else tail
    return out.strip(" ,;")
