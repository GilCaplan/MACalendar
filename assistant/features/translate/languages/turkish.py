from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(
    code="tr", name="Turkish", script=LATIN, tag="tr-TR",
    offered="2026-12-25", ocr="tur", scan=("fast", "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7"),
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("bir ve için bu da daha olarak veya çok olan ile gibi her sonra kadar hem en ya ancak tarafından var "
                     "değil olduğu göre".split()),
    marks="ğışçöü",
    short=frozenset("ve bu da de en ya az su ne ay on ki üç ek ta ev ya te el iş iç şu ön mi mı mu mü il iz at et al ol".split()),
    encodings=("cp1254",),
    months=("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"),
    date=lambda d, m, y: " ".join(x for x in (d, m, y) if x),
    thousands=".",
    units=(("km²|sq km", "km²"), ("km/h", "km/sa"), ("mph|miles per hour", "mil/sa"), ("miles?|mi", "mil"), ("feet|foot", "fit"),
           ("inch(?:es)?", "inç"), ("yards?", "yarda")),
    numbers=partial(plain, dotted=True, scale=(("bin", 10**3), ("milyon", 10**6), ("milyar", 10**9)),
                    also=((r"(?<![\d.,])([01]?\d|2[0-3])\.([0-5]\d)(?![\d.])", r"\1:\2"),)),      # 14.30, a time
    signing=("imza", "saygılarımla"))
