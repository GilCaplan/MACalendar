"""List letters, by table: (א) <-> (a). Never the model's to decide — on the
first real document it wrote (a) for (א) and left (ב) as it was."""
from __future__ import annotations

import re

from assistant.features.translate import languages

LETTER = re.compile(r"^(\(?)([^\W\d_])([.)])(?=\s|$)\s*")


def split_letter(text: str, tgt: str) -> tuple[str, str]:
    """("(b) ", rest) for a text opening with a list letter of another
    alphabet; ("", text) otherwise. A letter that is as often something else
    ("i", a roman one) is left out."""
    m = LETTER.match(text)
    own = languages.get(tgt).script
    if not m or own.has(m.group(2)):
        return "", text
    c = m.group(2).lower()
    items = next((s.items for s in languages.alphabets() if c in s.stands_alone), "")
    if not items or items.index(c) >= len(own.items):
        return "", text
    rest = text[m.end():]
    return f"{m.group(1)}{own.items[items.index(c)]}{m.group(3)}" + (" " if rest else ""), rest
