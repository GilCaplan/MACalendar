"""Is a title the one that was named?"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

#: these say what kind of thing it is, not which one ("the wash the car task")
_KINDS = {"task", "tasks", "todo", "event", "appointment", "reminder", "entry"}


def mostly_named(words: set[str], title: str) -> bool:
    """More of the words said are in the title than are not, a slip of the ear or a
    shortened name ("tom" for Tomas) counting as there."""
    words = words - _KINDS or words
    held = re.findall(r"\w+", title.lower())

    def there(w: str) -> bool:
        return any(w == t or (min(len(w), len(t)) >= 3 and (t.startswith(w) or w.startswith(t)))
                   or (min(len(w), len(t)) >= 5 and SequenceMatcher(None, w, t).ratio() >= 0.8) for t in held)
    n = sum(map(there, words))
    return n > len(words) - n
