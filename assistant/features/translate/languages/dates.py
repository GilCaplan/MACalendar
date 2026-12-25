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

    def write(m: re.Match) -> str:
        before = re.search(rf"([{src.script.letters}]+)\s$", m.string[:m.start()])
        if before and before[1].lower() not in tgt.common:
            return m[0]
        return tgt.date(m["d"], tgt.months[src.months.index(m["m"])], m["y"] or "")
    month = "(?P<m>" + "|".join(map(re.escape, src.months)) + ")"
    day = rf"(?P<d>\d{{1,2}})(?:{src.ordinal})?"
    year = r"(?P<y>\d{4})"
    edge, end = r"(?<![^\W\d_])(?<!\d)", r"(?!\w|[-–—]\d)"
    for form in (rf"{edge}{day} {month}(?:,? {year})?{end}", rf"{edge}{month} {day}(?:,? {year})?{end}",
                 rf"{edge}(?P<d>){month},? {year}{end}"):
        text = re.sub(form, write, text)
    for theirs, ours in tgt.money:
        text = re.sub(rf"(?<!\w){theirs} ?(\d[\d,.]*\d|\d)(?!\w)", rf"\1 {ours}", text)
        text = re.sub(rf"(\d) ?{theirs}(?!\w)", rf"\1 {ours}", text)
    for theirs, ours in tgt.units:
        text = re.sub(rf"(?<![A-Za-z\d.,+=/])(\d[\d.,]*)\s?(?:{theirs})(?![\w/])", rf"\1 {ours}", text)
    if tgt.thousands != ",":                # "17,500" is seventeen and a half to its reader; "1 101,740" is a decimal already
        text = re.sub(r"(?<![\d.,])(?<!\d\s)([1-9]\d{0,2}(?:,\d{3})+)(?:\.(\d+))?(?![\d,]*\d)",
                      lambda m: m[1].replace(",", tgt.thousands) + (f",{m[2]}" if m[2] else ""), text)
    return text
