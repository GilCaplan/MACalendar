from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain, roman
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(                       # as written in Brazil
    code="pt", name="Portuguese", script=LATIN, tag="pt-BR",
    offered="2026-12-25", ocr="por", scan=("fast", "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb"),
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("o os as do da dos das em um uma no na nos nas ao que de e é com para por não mais ou foi são "
                     "como seu sua você ele pelo pela também quando isso".split()),
    marks="ãõçêôâáíóú",
    short=frozenset("de em um do da os se no as na ou ao há às já só lá si ir me eu tu te vi é".split()),
    encodings=("cp1252",), length=1.1,
    months=("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro",
            "dezembro"),
    date=lambda d, m, y: " de ".join(x for x in ("1º" if d == "1" else d, m, y) if x), ordinal="º",
    dates=("{d} de {m}(?: de {y})?", "{m} de {y}"),
    thousands=".",
    units=(("mph|miles per hour", "milhas por hora"), ("miles?|mi", "milhas"), ("feet|foot", "pés"), ("inch(?:es)?", "polegadas"),
           ("yards?", "jardas"), ("BCE?", "a.C.")),
    numbers=partial(plain, dotted=True, scale=(("mil milhões|bilh(?:ão|ões)", 10**9), ("milh(?:ão|ões)", 10**6), ("mil", 10**3)), also=(
        (r"(?<!\d)(\d{1,2})\s?h(?:\s?(\d\d)(?:min)?)?(?!\w)", lambda m: f"{m[1]}:{m[2] or '00'}"),      # 14h30, 14h30min
        (r"(?<=século )([IVX]+)\b", roman))),
    signing=("assinatura", "assinado", "atenciosamente"))
