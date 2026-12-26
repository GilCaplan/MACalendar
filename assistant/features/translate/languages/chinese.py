"""What Mandarin and Cantonese share: how Chinese writes numbers, times and dates (GB/T 15835-2011; the Chinese
University of Hong Kong's style guide says the same of dates), and the full-width signs between its words."""
from __future__ import annotations

import re

from assistant.features.translate.languages.scripts import HAN

MONTHS = tuple(f"{n}月" for n in range(1, 13))
DATES = ("(?:{y}年)?{m}{d}[日号號]", "{y}年{m}")
#: a half-width sign after a Chinese one, with Chinese or a number to follow, is never right
SIGNS = tuple((rf"(?<=[{HAN.letters}]){re.escape(a)} ?(?=[\d{HAN.letters}])", b) for a, b in zip(",;:?!", "，；：？！"))


def date(d: str, m: str, y: str) -> str:
    return (f"{y}年" if y else "") + m + (f"{d}日" if d else "")


_DIGITS = {c: n for n, group in enumerate(("〇零", "一壹", "二两兩贰貳", "三叁參", "四肆", "五伍", "六陆陸", "七柒", "八捌", "九玖"))
           for c in group}
_TENS = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
_BIG = {"万": 10**4, "萬": 10**4, "亿": 10**8, "億": 10**8}
_ALL = "".join((*_DIGITS, *_TENS, *_BIG))
_PLAIN = r"\d[\d,]*(?:\.\d+)?"
_NUMBER = rf"(?:{_PLAIN}|[{''.join(_DIGITS)}十拾])(?:{_PLAIN}|[{_ALL}])+"        # two signs or more: 一 alone is "a"
_SPACE = re.compile(rf"(?<=[{HAN.letters}]) (?=[\d{HAN.letters}])|(?<=\d) (?=[{HAN.letters}])")
_EARLY, _LATE = "凌晨|清晨|早上|上午", "中午|下午|傍晚|晚上?"
_TIME = re.compile(rf"({_EARLY})?({_LATE})?(?<!\d)(\d{{1,2}})(?:[:：] ?(\d\d)|([时時点點])(?:(\d{{1,2}})分|(半)|(整|钟|鐘|(?=左右|刚|剛)))?)(?!\d)")


def _value(m: re.Match) -> str:
    """一百二十 -> 120, 二〇二四 -> 2024, 2.3亿 -> 230000000, 10亿零817万5288 -> 1008175288."""
    if not re.search(f"[{_ALL}]", m[0]):
        return m[0]
    parts = re.findall(rf"{_PLAIN}|.", m[0])
    if all(p in _DIGITS for p in parts):
        return "".join(str(_DIGITS[p]) for p in parts)
    total = section = 0.0
    last: float | None = None
    for p in parts:
        if p in _TENS:
            section, last = section + (1 if last is None else last) * _TENS[p], None
        elif p in _BIG:
            section, last = section + (last or 0), None
            total, section = (total + section) * _BIG[p] if _BIG[p] == 10**8 else total + section * _BIG[p], 0.0
        else:
            last = _DIGITS[p] if p in _DIGITS else float(p.replace(",", ""))
    return f"{round(total + section + (last or 0), 6):.15g}"


def _time(m: re.Match) -> str:
    early, late, hour, minutes, sign, more, half, exact = m.groups()
    if not (early or late or minutes or more or half or exact is not None) and sign in "点點":
        return m[0]                                          # "3点" may be three points
    h = int(hour)
    if late and h < 12 and not (late == "中午" and h == 11):
        h += 12
    elif early and h == 12 or late in ("晚", "晚上") and h == 12:
        h = 0
    return f" {h}:{minutes or (more or '').zfill(2) if not half else '30'} "


def numbers(text: str) -> str:
    """The text with its numbers in plain digits. A month loses its own: "June" has none."""
    text = re.sub(r"\d", lambda m: str(int(m[0])), _SPACE.sub("", text)).replace("％", "%")
    text = re.sub(rf"百分之({_NUMBER}|{_PLAIN}|[{''.join(_DIGITS)}十])", r"\1%", text)
    text = re.sub(rf"(?<![\d{_ALL}])([{''.join(_DIGITS)}十])(?=[%月日号號]|年[^代]|(?<!一)[时時点點])",
                  lambda m: str(_DIGITS.get(m[1], 10)), text)
    text = re.sub(r"(?<!\d)(\d{1,2})世[纪紀](\d0)年代", lambda m: f"{int(m[1]) - 1}{m[2]}年代", text)     # 20世纪60年代: the 1960s
    text = re.sub(rf"([\d{_ALL}])[多余餘]([{''.join(_BIG)}])", r"\1\2", text)                          # 400多万: over 4 million
    text = re.sub(_NUMBER, _value, text)
    return re.sub(r"(?<!\d)\d{1,2}月", "月", _TIME.sub(_time, text))
