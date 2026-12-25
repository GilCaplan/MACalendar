from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain, roman
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(
    code="fr", name="French", script=LATIN, tag="fr-FR",
    offered="2026-12-22", ocr="fra", scan=("fast", "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"),
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("le la les de des du et en est un une que qui dans pour par sur au aux avec ce cette il elle "
                     "nous vous ne pas plus sont ou son sa ses être été leur".split()),
    marks="çèêëîïôœùû",
    short=frozenset("le la de du et en un au ce il ne ou on sa se si tu je ma me où à".split()),
    encodings=("cp1252",), length=1.15,
    months=("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
            "décembre"),
    date=lambda d, m, y: " ".join(x for x in ("1er" if d == "1" else d, m, y) if x), ordinal="er",
    thousands="\u00a0",
    numbers=partial(plain, spaced=True, scale=(("mille", 10**3), ("millions?", 10**6), ("milliards?", 10**9)), also=(
        (r"(?<!\d)(\d{1,2})\s?h(?:\s?(\d\d))?(?!\w)", lambda m: f"{m[1]}:{m[2] or '00'}"),      # 22 h 08
        (r"\b([IVX]+)\s?(?:er|e|ème)\b(?=[^.]{0,20}siècle)", roman))),
    signing=("signature", "signé"))
