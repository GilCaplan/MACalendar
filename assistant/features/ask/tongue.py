"""Ask in Hebrew: the question is given in English too, and the answer is put
into Hebrew around what must not change.

Left to write Hebrew itself, or to translate a whole answer, a local model
moved Friday to Thursday, mixed in other alphabets and missed a clash it finds
when asked in English (2026-12-21). So names, days and times are taken out by
code, each leaves a mark, only the words between them are translated, and the
marks must come back whole and in the same order. Anything else is not shown:
the English answer is. Other languages are answered well directly."""
from __future__ import annotations

import re

HEBREW = re.compile(r"[\u0590-\u05ff]")
_DAYS = {"monday": "\u05e9\u05e0\u05d9", "tuesday": "\u05e9\u05dc\u05d9\u05e9\u05d9", "wednesday": "\u05e8\u05d1\u05d9\u05e2\u05d9",
         "thursday": "\u05d7\u05de\u05d9\u05e9\u05d9", "friday": "\u05e9\u05d9\u05e9\u05d9", "saturday": "\u05e9\u05d1\u05ea",
         "sunday": "\u05e8\u05d0\u05e9\u05d5\u05df"}
_MONTHS = dict(zip(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
                    "december"),
                   "\u05d9\u05e0\u05d5\u05d0\u05e8 \u05e4\u05d1\u05e8\u05d5\u05d0\u05e8 \u05de\u05e8\u05e5 \u05d0\u05e4\u05e8\u05d9\u05dc "
                   "\u05de\u05d0\u05d9 \u05d9\u05d5\u05e0\u05d9 \u05d9\u05d5\u05dc\u05d9 \u05d0\u05d5\u05d2\u05d5\u05e1\u05d8 "
                   "\u05e1\u05e4\u05d8\u05de\u05d1\u05e8 \u05d0\u05d5\u05e7\u05d8\u05d5\u05d1\u05e8 \u05e0\u05d5\u05d1\u05de\u05d1\u05e8 "
                   "\u05d3\u05e6\u05de\u05d1\u05e8".split()))
_D, _M = "|".join(_DAYS), "|".join(_MONTHS)
_DAY = re.compile(rf"\b(?:(?P<d>{_D}),?\s+)?(?:(?P<n>\d{{1,2}})\s+(?P<m>{_M})|(?P<m2>{_M})\s+(?P<n2>\d{{1,2}}))(?:,?\s+(?P<y>20\d\d))?\b"
                  rf"|\b(?P<only>{_D})\b", re.I)
_T = r"\d{1,2}:\d\d"
_SPAN = re.compile(rf"\b(?:from\s+)?({_T})\s*(?:to|until|till|-|\u2013)\s*({_T})|\bbetween\s+({_T})\s+and\s+({_T})|({_T})", re.I)
_MARK = re.compile(r"\[#(\d+)\]")
#: letters that are neither Hebrew nor a mark: a word left in another alphabet
_FOREIGN = re.compile(r"[^\W\d_\u0590-\u05ff]")

ASK_ENGLISH = ("Translate this question about a person's own calendar and to-dos from Hebrew to English. Keep it a question, "
               "add nothing, answer nothing. Write only the English question.")
ASK_HEBREW = ("Translate to everyday Hebrew, as a friend would write it to one person. Marks like [#1] stand for a name, a day or "
              "a time: copy every mark exactly, once each, in the same order, and never explain them. Every other word must be in "
              "Hebrew letters. Write only the translation.")


def _day(m) -> str:
    if m["only"]:
        name = _DAYS[m["only"].lower()]
        return name if name == _DAYS["saturday"] else "\u05d9\u05d5\u05dd " + name
    day = _DAYS.get((m["d"] or "").lower(), "")
    out = (("" if day == _DAYS["saturday"] else "\u05d9\u05d5\u05dd ") + day + ", ") if day else ""
    return out + f"{int(m['n'] or m['n2'])} \u05d1{_MONTHS[(m['m'] or m['m2']).lower()]}" + (f" {m['y']}" if m["y"] else "")


def _time(m) -> str:
    a, b = (m[1], m[2]) if m[1] else (m[3], m[4])
    return f"{a}\u2013{b}" if a else m[5]


def lock(text: str, names) -> tuple[str, list[str]]:
    """The text with a mark for every name, day and time, and what each stands
    for, already as Hebrew writes it."""
    kept: list[str] = []

    def mark(said: str) -> str:
        kept.append(said)
        return f"[#{len(kept)}]"
    names = [re.escape(n) for n in sorted({str(n) for n in names if len(str(n).strip()) > 1}, key=len, reverse=True)]
    parts = [rf"(?P<name>(?<!\w)(?:{'|'.join(names)})(?!\w))"] if names else []
    every = re.compile("|".join([*parts, rf"(?P<day>{re.sub(r'[?]P<[^>]+>', '?:', _DAY.pattern)})",
                                 rf"(?P<time>{re.sub(r'(?<!.)[(](?![?])', '(?:', _SPAN.pattern)})"]), re.I)

    def one(m) -> str:
        got = m[0]
        if names and m["name"]:
            return mark(f"\u2068{got}\u2069")
        if m["day"]:
            return mark(_day(_DAY.fullmatch(got)))
        return mark("\u2068" + _time(_SPAN.fullmatch(got)) + "\u2069")
    text = re.sub("[\u200e\u200f\u2066-\u2069]", "", text)
    return every.sub(one, text), kept


def unlock(said: str, marked: str, kept: list[str]) -> tuple[str, str]:
    """(the Hebrew answer, "") or ("", what is wrong with it)."""
    said = said.strip()
    if _MARK.findall(said) != _MARK.findall(marked):
        return "", "a name, day or time was not in its place"
    bare = _MARK.sub(" ", said)
    if sorted(re.findall(r"\d+", bare)) != sorted(re.findall(r"\d+", _MARK.sub(" ", marked))):
        return "", "a number changed"
    if _FOREIGN.search(bare) or not HEBREW.search(bare):
        return "", "a word was left in another language"
    if len(bare) > 3 * len(_MARK.sub(" ", marked)) + 40:
        return "", "it said more than the answer"
    return "\u200f" + _MARK.sub(lambda m: kept[int(m[1]) - 1], said).replace("\n", "\n\u200f"), ""
