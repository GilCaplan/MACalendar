"""Which words are magic, for a computer that cannot run the Swift helper.

The Mac and the phone decide in `EggRules.swift`; this is the same reading for
the PC, over the same list (`words.json`, made from `EggCatalog.swift` by
`scripts/gen_magic_words.py`). `test_magic_here.py` runs it over the phone's own
test sentences, so the two cannot drift apart quietly.
"""
from __future__ import annotations

import functools
import json
import pathlib
import re

#: a plural ("dogs") brings this many, and a crowd is never more (EggSettings)
PLURAL, MOST = 3, 8
#: said on Saturday night, once Shabbat is out (EggFestivals.newWeek)
NEW_WEEK = "Shavua Tov!"


@functools.lru_cache(maxsize=1)
def catalog() -> dict:
    return json.loads((pathlib.Path(__file__).parent / "words.json").read_text(encoding="utf-8"))


def thing(name: str) -> dict:
    return next(t for t in catalog()["things"] if t["id"] == name)


def tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[^\W_]['\u2019\w]*|['\u2019][^\W_]['\u2019\w]*", text.lower()):
        w = w.replace("\u2019", "'").strip("'")
        out.append(w[:-2] if w.endswith("'s") else w)
    return [w for w in out if w]


def things() -> list[dict]:
    """What can play here: the Jewish ones only while Settings ▸ "Jewish features" is on."""
    from assistant.features.settings import jewish_on
    return [t for t in catalog()["things"] if not t.get("jewish") or jewish_on()]


def _same(word: str, keyword: str) -> bool:
    return word in (keyword, keyword + "s", keyword + "es") or (keyword.endswith("y") and word == keyword[:-1] + "ies")


def _said_before(i: int, words: list[str]) -> int | None:
    """A count just before word `i`: "three", "a couple of", "three big"."""
    j = i - 1
    if j >= 0 and words[j] == "of":
        j -= 1
    for _ in range(2):
        if j < 0:
            return None
        n = catalog()["numbers"].get(words[j]) or (int(words[j]) if words[j].isdigit() else 0)
        if n:
            return n
        j -= 1
    return None


def summoned(text: str, plural: int = PLURAL) -> tuple[list[str], bool]:
    """(what the words bring, in the order said; whether there is nothing else in them)."""
    words, ids, covered, i = tokens(text), [], set(), 0
    table = sorted(((t["id"], tokens(w)) for t in things() for w in t["words"]), key=lambda x: -len(x[1]))
    while i < len(words):
        for name, phrase in table:
            n = len(phrase)
            said = words[i:i + n]
            if len(said) == n and said[:-1] == phrase[:-1] and _same(said[-1], phrase[-1]):
                many = said[-1] != phrase[-1] or phrase[-1].endswith(("ves", "ies"))
                ids += [name] * min(MOST, _said_before(i, words) or (plural if many else 1))
                covered.update(range(i, i + n))
                i += n
                break
        else:
            i += 1
    plain = {*catalog()["filler"], *catalog()["group_words"]}
    return ids[:MOST], bool(ids) and all(i in covered or w in plain for i, w in enumerate(words))
