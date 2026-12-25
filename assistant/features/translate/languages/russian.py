from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain, roman
from assistant.features.translate.languages.scripts import CYRILLIC

LANGUAGE = Language(
    code="ru", name="Russian", script=CYRILLIC, tag="ru-RU",
    offered="2026-12-22", ocr="rus", scan=("fast", "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225"),
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("и в не на что с по как это к из у за от для о а но его все или при до".split()),
    encodings=("cp1251",), length=1.1,
    numbers=partial(plain, spaced=True, scale=((r"тыс\w*\.?", 10**3), (r"млн|миллион\w*", 10**6), (r"млрд|миллиард\w*", 10**9)),
                    also=((r"\b([IVX]+)(?=[^.]{0,12} в(?:\.|ек))", roman),)),
    signing=("подпис", "с уважением"))
