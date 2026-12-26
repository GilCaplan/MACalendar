"""Is a title the one that was named?"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

#: these say what kind of thing it is, not which one ("the wash the car task")
_KINDS = {"task", "tasks", "todo", "event", "appointment", "reminder", "entry", "thing", "things", "stuff",
          # and these join a name: "lunch with dana" is not "Lunch with Priya" (it was cancelled, 2026-12-26)
          "with", "and", "about", "from", "the", "for", "to", "at", "of", "in", "on", "my", "a"}


def mostly_named(words: set[str], title: str) -> bool:
    """More of the words said are in the title than are not, a slip of the ear or a
    shortened name ("tom" for Tomas) counting as there."""
    words = words - _KINDS or words
    held = re.findall(r"\w+", title.lower())

    def there(w: str) -> bool:
        return any(w == t or (min(len(w), len(t)) >= 3 and (t.startswith(w) or w.startswith(t)))
                   or (min(len(w), len(t)) >= 4 and SequenceMatcher(None, w, t).ratio() >= 0.8) for t in held)
    n = sum(map(there, words))
    return n > len(words) - n


def says(part: str, whole: str) -> bool:
    """`part` stands in `whole` as words, not as letters: "out" is not in "about" (a
    to-do "about the heater" was deleted by "trash out", 2026-12-26). A plural counts."""
    part = part.strip()
    return bool(part) and re.search(rf"(?<!\w){re.escape(part)}(?:e?s|'s|ing)?(?!\w)", whole) is not None


_WHICH = re.compile(r"\s*(?:the\s+|my\s+)?(second|third|fourth|fifth|last|other)\s+\w", re.I)
_WHOM = re.compile(r"\b(?:with|for|to|from)\s+(?:(?:the|my|our|an?)\s+)*(\w{2,})")


def for_another(said: str, title: str) -> bool:
    """Both say who or where it is for, and they differ: "buy a gift for dana" is not
    "Buy a birthday gift for Maya", however much of the rest is the same."""
    if (nth := _WHICH.match(said)) and not says(nth[1].lower(), title.lower()):
        return True                 # "cancel the second yoga" took off the first
    mine, its = _WHOM.findall(said.lower()), _WHOM.findall(title.lower())
    return bool(mine and its) and not any(mostly_named({w}, title) for w in mine)


#: what an intent holds that is shown as it was written
_SHOWN = ("title", "titles", "new_title", "subtask_title", "location", "new_location", "attendees")


def _capitals(value: str, said: str) -> str:
    if value != value.lower():                              # it came with its own
        return value
    words = re.findall(r"\w+", value)
    at = re.search(r"\W+".join(map(re.escape, words)), said, re.I) if words else None
    given = {}
    for m in re.finditer(r"\w+", at[0] if at else said):
        first = not re.search(r"\w[^.!?]*$", said[:m.start() + (at.start() if at else 0)])
        if m[0] != m[0].lower() and not first:              # a sentence's first word has one whatever it is
            given.setdefault(m[0].lower(), m[0])
    return re.sub(r"\w+", lambda m: given.get(m[0], m[0]), value)


def keep_capitals(intent, said: str) -> None:
    """Names as the speaker's words had them: "Dinner with Ada at Cafe Birch" was written
    down as "dinner with ada", since the rules read in small letters."""
    if said.isupper():
        return
    for field in _SHOWN:
        value = getattr(intent, field, None)
        if value and isinstance(value, str):
            setattr(intent, field, _capitals(value, said))
        elif value and isinstance(value, list):
            setattr(intent, field, [_capitals(v, said) if isinstance(v, str) else v for v in value])


def did_you_mean(said: str, titles) -> str:
    """" Did you mean 'Dentist'?" for "dentst", or nothing: what is offered when no name matched."""
    want, best = re.findall(r"\w+", (said or "").lower()), (0.75, "")
    for title in titles:
        have = re.findall(r"\w+", title.lower())
        for i in range(max(len(have) - len(want), 0) + 1):          # "dentst" beside "dentist with noa"
            near = SequenceMatcher(None, " ".join(want), " ".join(have[i:i + len(want)])).ratio()
            best = max(best, (near, title), key=lambda b: b[0])
    return f" Did you mean '{best[1]}'?" if best[1] and want else ""
