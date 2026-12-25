"""A date or a sum the model left in the other language ("3 June 2024", "NIS 500"
inside a Hebrew sentence), rewritten by code. Asked again, the model fixed half of them and
spoiled the rest of the sentence doing it."""
from __future__ import annotations

import re

from assistant.features.translate.languages.base import Language


def settle(text: str, src: Language, tgt: Language) -> str:
    """Only a month beside a day or a year is a date: "May" alone may be a name."""
    if src is tgt or not (src.months and tgt.months and tgt.date):
        return text
    month = "(?P<m>" + "|".join(map(re.escape, src.months)) + ")"
    day = rf"(?P<d>\d{{1,2}})(?:{src.ordinal})?"
    year = r"(?P<y>\d{4})"
    edge, end = r"(?<![^\W\d_])(?<!\d)", r"(?!\w|[-–—]\d)"
    for form in (rf"{edge}{day} {month}(?:,? {year})?{end}", rf"{edge}{month} {day}(?:,? {year})?{end}",
                 rf"{edge}(?P<d>){month},? {year}{end}"):
        text = re.sub(form, lambda m: tgt.date(m["d"], tgt.months[src.months.index(m["m"])], m["y"] or ""), text)
    for theirs, ours in tgt.money:
        text = re.sub(rf"(?<!\w){theirs} ?(\d[\d,.]*\d|\d)(?!\w)", rf"\1 {ours}", text)
        text = re.sub(rf"(\d) ?{theirs}(?!\w)", rf"\1 {ours}", text)
    return text
