"""List letters, by table: (א) <-> (a). Never the model's to decide — on the
first real document it wrote (a) for (א) and left (ב) as it was. And a form
line's dot leader, which is not the model's to see at all."""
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


#: a dot leader out to a line's number or amount: ". . . . . 2a $", "......4"
LEADER = re.compile(r"\s*(?:[.…_]\s?){4,}(?P<after>.*)$", re.S)


def split_leader(text: str) -> tuple[str, str]:
    """(text, "") or (the words, " . . . . <1>2a</1> $"): a form's dot leader
    and the short line label after it. A tax form's item carried thirty dots,
    the model repeated them until the server aborted, and the whole document
    failed; the leader goes back on, as it was, after the words are translated."""
    from assistant.features.translate import markup
    m = LEADER.search(text)
    after = markup.plain(m.group("after")) if m else ""
    # what follows is a line's label or amount ("2a", "4(c)", "$"), never words:
    # "area: ____ מ"ר" would have kept its unit untranslated
    if not m or not m.start() or len(after.strip()) > 12 \
            or re.search(r"[^\W\d_]", re.sub(r"\d+[^\W\d_]?|\([^\W\d_]\)", "", after)):
        return text, ""
    head = text[:m.start()]
    opened = re.findall(r"<(\d+)>", head)
    if sorted(opened) != sorted(re.findall(r"</(\d+)>", head)) or not re.search(r"[^\W\d_]", markup.plain(head)):
        return text, ""                                 # a mark runs into the leader, or nothing to translate
    return head, text[m.start():]
