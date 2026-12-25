from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain, roman
from assistant.features.translate.languages.scripts import CYRILLIC

LANGUAGE = Language(
    code="ru", name="Russian", ocr="rus", script=CYRILLIC, tag="ru-RU",
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("и в не на что с по как это к из у за от для о а но его все или при до".split()),
    encodings=("cp1251",), length=1.1,
    numbers=partial(plain, spaced=True, scale=((r"тыс\w*\.?", 10**3), (r"млн|миллион\w*", 10**6), (r"млрд|миллиард\w*", 10**9)),
                    also=((r"\b([IVX]+)(?=[^.]{0,12} в(?:\.|ек))", roman),)),
    signing=("подпис", "с уважением"))
