"""Hebrew years and month days written in letters, by arithmetic. Never the
model's to work out: over 13 real documents it wrote 21 of 128 such years wrong
(5742 for תשמ"ג, 5739 for תשי"ט), most of them in the name of a law. They go to
the model as digits, so the number check holds them like any other number."""
from __future__ import annotations

import re

VALUE = dict(zip("אבגדהוזחטיכלמנסעפצקרשת",
                 [*range(1, 10), *range(10, 100, 10), 100, 200, 300, 400]))
VALUE.update(zip("ךםןףץ", (20, 40, 50, 80, 90)))
MARK = "[\"״”“]|''|׳׳"
MONTHS = ("תשרי|מרחשוון|מרחשון|חשוון|חשון|כסלו|כסליו|טבת|שבט|אדר|ניסן|נייסן|אייר|איר|סיוון|סיון|"
          "תמוז|אב|מנחם[- ]אב|אלול")
# Only 5600 and up (תר, תש): below that the same letters are more often an
# abbreviation, as in תמ"א or תנ"ך. ת"ש on its own is one too, so it is left.
YEAR = re.compile(rf"(?<![א-ת\"״'׳])([ושמכלב]{{0,2}})(?:ה['׳]?)?(ת[רש][א-ת]?)(?:{MARK})([א-ת])(?![א-ת\"״])")
DAY = re.compile(rf"(?<![א-ת\"״'׳])(?:([א-ל])(?:{MARK})([א-ת])|([א-ל])['׳])(?=\s+ב?(?:{MONTHS})(?![א-ת]))")
HOLIDAY = re.compile(r"(?:ט['׳]\s+ב?אב|ט(?:[\"״”“]|''|׳׳)ו\s+ב?שבט)(?![א-ת])")   # Tisha B'Av, Tu BiShvat


def _letters(n: int) -> str:
    """How `n` is written, without marks or final forms: the spelling a real
    number has, and an abbreviation made of the same kind of letters has not."""
    out = ""
    for c in "תשרק":
        while n >= VALUE[c]:
            out, n = out + c, n - VALUE[c]
    if n in (15, 16):
        return out + ("טו" if n == 15 else "טז")
    for c in "צפעסנמלכיטחזוהדגבא":
        if n >= VALUE[c]:
            out, n = out + c, n - VALUE[c]
    return out


def _value(word: str) -> int | None:
    plain = word.translate(str.maketrans("ךםןףץ", "כמנפצ"))
    n = sum(VALUE[c] for c in plain)
    # תרח"צ and תשד"מ are written out of order on purpose; a year may be.
    return n if sorted(_letters(n)) == sorted(plain) else None


def to_digits(text: str) -> str:
    """התשנ"ח-1988 -> 5758-1988; כ"ג באדר -> 23 באדר."""
    def year(m: re.Match) -> str:
        n = _value(m[2] + m[3])
        return m[0] if n is None else (m[1] + "-" if m[1] else "") + str(5000 + n)

    def day(m: re.Match) -> str:
        if HOLIDAY.match(text, m.start()):
            return m[0]
        n = _value((m[1] or "") + (m[2] or "") + (m[3] or ""))
        return m[0] if n is None or n > 30 else str(n)

    text = DAY.sub(day, text)
    return YEAR.sub(year, text)
