"""A date, a sum or a unit the model left in the other language ("3 June 2024", "NIS 500",
"20 feet" inside a Hebrew sentence, "17,500" in a Russian one), rewritten by code. Asked again,
the model fixed half of them and spoiled the rest of the sentence doing it."""
from __future__ import annotations

import re

from assistant.features.translate.languages.base import Language


def settle(text: str, src: Language, tgt: Language) -> str:
    """Only a month beside a day or a year is a date: "May" alone may be a name. One that
    goes on from a word of its own language is in a title kept whole ("dated 4th July 1776")."""
    if src is tgt or not (src.months and tgt.months and tgt.date):
        return text
    named = {"d": rf"(?P<d>\d{{1,2}})(?:{src.ordinal})?", "y": r"(?P<y>\d{4})",
             "m": "(?P<m>" + "|".join(map(re.escape, src.months)) + ")"}
    # where no spaces are, a date stands against the words around it
    own = r"\w" if src.script.spaced and tgt.script.spaced else r"\d" + src.script.letters * src.script.spaced
    gap = " " if tgt.script.spaced else ""
    before, after = rf"(?<![{own}])", rf"(?![{own}])"

    def ours(m: re.Match) -> str:
        word = re.search(rf"([{src.script.letters}]+)\s$", m.string[:m.start()])
        if word and word[1].lower() not in tgt.common:
            return m[0]
        said = m.groupdict("")
        return tgt.date(said.get("d", ""), tgt.months[src.months.index(said["m"])], said.get("y", ""))
    for form in src.dates:
        text = re.sub(rf"{before}{form.format(**named)}{after}(?![-–—]\d)", ours, text)
    for theirs, name in tgt.money:
        text = re.sub(rf"{before}(?:{theirs}) ?(\d[\d,.]*\d|\d){after}", rf"\1{gap}{name}", text)
        text = re.sub(rf"(\d) ?(?:{theirs}){after}", rf"\1{gap}{name}", text)
    for theirs, name in tgt.units:
        text = re.sub(rf"(?<![A-Za-z\d.,+=/])(\d[\d.,]*)\s?(?:{theirs}){after}(?!/)", rf"\1{gap}{name}", text)
    if src.thousands == "," != tgt.thousands:                # "17,500" is seventeen and a half to its reader; "1 101,740" is a decimal already
        text = re.sub(r"(?<![\d.,])(?<!\d\s)([1-9]\d{0,2}(?:,\d{3})+)(?:\.(\d+))?(?![\d,]*\d)",
                      lambda m: m[1].replace(",", tgt.thousands) + (f",{m[2]}" if m[2] else ""), text)
    for wrong, right in tgt.signs:
        text = re.sub(wrong, right, text)
    return text
