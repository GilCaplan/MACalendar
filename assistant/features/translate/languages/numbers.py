"""How a language writes its numbers, read back as plain digits, so that the check for a
lost number does not report one that is only written another way ("22 h 08", "٢٠٠٥", "XIX век").
Each language says its own ways in its file, through `Language.numbers`."""
from __future__ import annotations

import re

_ROMAN = {"I": 1, "V": 5, "X": 10}


def roman(m: re.Match) -> str:
    n = [_ROMAN[c] for c in m[1]]
    return str(sum(-a if a < b else a for a, b in zip(n, [*n[1:], 0])))


def plain(text: str, *, spaced: bool = False, dotted: bool = False, am: str = "", pm: str = "", scale: tuple[tuple[str, int], ...] = (),
          also: tuple = ()) -> str:
    """`spaced`: thousands stand apart (1 400); `dotted`: a dot does (1.400). `am`, `pm`: what follows an hour of twelve.
    `scale`: words that multiply ("тыс."). `also`: its other ways, (regex, what it is)."""
    text = re.sub(r"\d", lambda m: str(int(m[0])), text).replace("٬", ",").replace("٫", ".")
    if spaced:
        text = re.sub(r"(?<!\d)\d{1,3}(?:\s\d{3})+(?!\d)", lambda m: re.sub(r"\D", "", m[0]), text)
    if dotted:
        text = re.sub(r"(?<![\d.,])[1-9]\d{0,2}(?:\.\d{3})+(?!\d|\.\d)", lambda m: m[0].replace(".", ""), text)
    for way, what in also:
        text = re.sub(way, what, text)
    if pm:
        text = re.sub(rf"(?<![\d:.])(0?\d|1[0-2])(?:[:.](\d\d))?\s?(?:({pm})|{am})(?!\w)",
                      lambda m: f"{int(m[1]) % 12 + 12 * bool(m[3])}:{m[2] or '00'}", text, flags=re.I)
    for word, k in scale:
        text = re.sub(rf"(\d+(?:[.,]\d+)?)\s?(?:{word})(?!\w)",
                      lambda m, k=k: f"{float(m[1].replace(',', '.')) * k:.0f}", text)
    return re.sub(r"(?<!\d)0(?=\d:)", "", text)              # 07:19 is 7:19
