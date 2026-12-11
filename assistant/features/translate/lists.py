"""List letters, by table: (א) <-> (a). Never the model's to decide — on the
first real document it wrote (a) for (א) and left (ב) as it was."""
from __future__ import annotations

import re

HE, EN = "אבגדהוזחטי", "abcdefghij"
LETTER = re.compile(r"^(\(?)([א-יa-hjA-HJ])([.)])(?=\s|$)\s*")


def split_letter(text: str, tgt: str) -> tuple[str, str]:
    """("(b) ", rest) for a text opening with a list letter of the other
    language; ("", text) otherwise. "i" is left out: it is as often a roman one."""
    m = LETTER.match(text)
    if not m:
        return "", text
    c = m.group(2)
    if tgt == "en" and c in HE:
        new = EN[HE.index(c)]
    elif tgt == "he" and c.lower() in EN:
        new = HE[EN.index(c.lower())]
    else:
        return "", text
    rest = text[m.end():]
    return f"{m.group(1)}{new}{m.group(3)}" + (" " if rest else ""), rest
