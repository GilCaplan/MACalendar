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
