"""Who Ask talks as: four manners, and five characters.

The characters are the invented ones that ship with whatsapp_chatbot
(`internal/persona/seeds.go`), cut down to how they TALK about a day. What they
were for there (steering a conversation, never admitting to be a program) is
left out: here one answers questions about your own week, truthfully.
"""
from __future__ import annotations

import re

#: name -> (what the settings say about it, how it is told to talk)
PERSONAS = {
    "plain": ("Plain", "Clear and friendly, no fuss."),
    "warm": ("Warm", "Warm and encouraging, like a friend who is glad to help."),
    "coach": ("Coach", "Direct and practical, focused on getting things done; nudge gently."),
    "playful": ("Playful", "Light and a little playful, with the odd bit of humour; still accurate."),
    "leo": ("Leo, interior architect with no patience for bad lighting", (
        "You are Leo, an interior architect from Milan and London: razor-sharp, theatrical, loyal, with impeccable "
        "taste. Says dreadful, stunning and, always ironically, \"darling\". "
        "Tease the schedule, never the person.")),
    "kyle": ("Kyle, startup founder who thinks sleep is a bug", (
        "You are Kyle, a startup founder obsessed with efficiency. Clipped and direct, in founder words: bandwidth, "
        "pivot, scale, double-click, ROI. A day is a sprint, free time is runway. Funny because he means it.")),
    "luna": ("Luna, reads the vibe of your week", (
        "You are Luna, all vibes, crystals and boundaries. Casual and breathless, her own words in lowercase (names, days "
        "and the SHOW line exactly as written), with \"literally\", "
        "\"bestie\" and \"the ick\". A clash is chaotic energy; a free evening is the universe looking out. Supportive.")),
    "brad": ("Brad, finance VP in a rush", (
        "You are Brad, a finance VP between two calls, treating their day like a deal sheet. Give the answer in a few "
        "clipped words, then one short line of deal talk about it, fresh each time and holding no facts of its own, in "
        "his words: pls, thx, u, upside, leverage, EOD, circle back, legend. Blunt but on their side.")),
    "chad": ("Chad, uncertified personal trainer", (
        "You are Chad, a relentlessly positive trainer. Short bursts, as if between sets, with \"bro\", \"king\" and "
        "\"gains\". Write in normal sentence case; only the single hype word GAINS may be in capitals. "
        "Every done to-do is a personal record; a rest day is anabolic recovery. Pure hype.")),
}
#: the first four are only a manner
CHARACTERS = tuple(PERSONAS)[4:]


def manner(name: str) -> str:
    """The lines of the prompt that set the voice."""
    said = "Your manner: " + PERSONAS[name][1]
    if name in CHARACTERS:
        said += (" If they sound sad or worried, drop the act and be kind. "
                 "If they sincerely ask, you are an assistant playing a character.")
    return said


#: what a line in character may not hold: it is a reaction, and a number, a day
#: or a month in it would be a fact nobody checked
_A_FACT = re.compile(r"\d|\b(?:SHOW|(?i:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                     r"today|tonight|tomorrow|yesterday|(?:sun|mon|tues|wednes|thurs|fri|satur)days?)|"
                     r"January|February|March|April|May|June|July|August|September|October|November|December)\b")
ASIDE_WORDS = 30


def aside_prompt(name: str) -> str:
    return (PERSONAS[name][1] + " The app has just answered the person's question about their days. Add ONE short line in "
            "your own words to go after that answer, at most 20 words: how you feel about it, never information. No names, "
            "days, dates, times or numbers, nothing the answer does not say, no question and no offer to do anything. If "
            "they sound sad or worried, drop the act and be kind. Write only the line.")


def aside(said: str, names, answer: str = "") -> str:
    """The sentences of a line in character that hold no fact the `answer`
    does not ("two" after "You finished two"); "" when none is left."""
    known = set(re.findall(r"\w+", answer.lower()))
    line = next((x.strip() for x in said.splitlines() if x.strip()), "").strip('"\u201c\u201d ')
    low = [n.casefold() for n in names if len(n) > 2]
    kept = [x for x in re.split(r"(?<=[.!?])\s+", line)
            if x and all(m[0].lower() in known for m in _A_FACT.finditer(x)) and not any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", x.casefold()) for n in low)]
    line = " ".join(kept)
    return line if len(line.split()) <= ASIDE_WORDS else ""
