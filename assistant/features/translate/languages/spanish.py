from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain, roman
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(
    code="es", name="Spanish", script=LATIN, tag="es-ES",
    offered="2026-12-25", ocr="spa", scan=("fast", "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464"),
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("el la los las del en y que un una se de con por es para su al lo no más como son fue esta este "
                     "pero sus cuando también desde hasta entre".split()),
    marks="ñ¿¡áíóú",
    short=frozenset("de la en el se un es su no al lo si sí ya ha le mi mí me te tu tú yo él va ir he da di ni".split()),
    encodings=("cp1252",), length=1.15,
    months=("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
            "diciembre"),
    date=lambda d, m, y: " de ".join(x for x in (d, m, y) if x), ordinal="º",
    dates=("{d} de {m}(?: de {y})?", "{m} de {y}"),
    thousands="\u00a0",
    units=(("mph|miles per hour", "millas por hora"), ("miles?|mi", "millas"), ("feet|foot", "pies"), ("inch(?:es)?", "pulgadas"),
           ("yards?", "yardas"), ("BCE?", "a. C.")),
    numbers=partial(plain, spaced=True, dotted=True, am=r"a\.\s?m\.", pm=r"p\.\s?m\.",
                    scale=(("mil millones", 10**9), ("mill(?:ón|ones)", 10**6), ("mil", 10**3)),
                    also=((r"(?<=siglo )([IVX]+)\b", roman),)),
    signing=("firma", "atentamente"))
