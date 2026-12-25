from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain
from assistant.features.translate.languages.scripts import ARABIC

_TENS = {f"{word}ي?ات": str(n * 10) for n, word in enumerate(       # الستينيات: the sixties
    "العشرين الثلاثين الأربعين الخمسين الستين السبعين الثمانين التسعين".split(), 2)}
_CENTURIES = {f"القرن {word}": str(n) for n, word in enumerate(
    ("الحادي عشر", "الثاني عشر", "الثالث عشر", "الرابع عشر", "الخامس عشر", "السادس عشر", "السابع عشر", "الثامن عشر",
     "التاسع عشر", "العشرين", "الحادي والعشرين"), 11)}

LANGUAGE = Language(
    code="ar", name="Arabic", script=ARABIC, tag="ar-SA",
    offered="2026-12-22", ocr="ara", scan=("fast", "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729"),
    fonts=("arial", "times"),
    common=frozenset("في من على إلى أن هذا هذه التي الذي عن مع كان ما لا أو".split()),
    encodings=("cp1256",), length=0.9,
    months=("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
            "ديسمبر"),
    date=lambda d, m, y: " ".join(x for x in (d, m, y) if x),
    money=(("NIS", "شيكل"), ("ILS", "شيكل")),
    units=(("km²|sq km", "كم²"), ("km/h", "كم/س"), ("mph|miles per hour", "ميل/س"), ("km", "كم"), ("mm", "ملم"), ("cm", "سم"), ("m", "م"),
           ("kg", "كغ"), ("miles?|mi", "ميل"), ("feet|foot", "قدم"), ("inch(?:es)?", "بوصة"), ("yards?", "ياردة"),
           ("BCE?", "ق.م"), ("million", "مليون")),
    numbers=partial(plain, am=r"صباح\w*|(?<=:\d\d )ص", pm=r"مساء\w*|(?<=:\d\d )م",
                    scale=(("ألف|آلاف", 10**3), ("مليون|ملايين", 10**6), ("مليار|مليارات", 10**9)),
                    also=(*_TENS.items(), *_CENTURIES.items(), ("القرن العاشر", "10"))),
    signing=("توقيع", "التوقيع"))
