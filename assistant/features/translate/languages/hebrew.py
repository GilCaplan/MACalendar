import re

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.hebrew_years import to_digits
from assistant.features.translate.languages.scripts import HEBREW

# one form for every way of typing gershayim and for the letters that end a word
_FOLD = str.maketrans("ךםןףץ״”“׳’", 'כמנפצ"""\'\'')

LANGUAGE = Language(
    code="he", name="Hebrew", script=HEBREW, tag="he-IL",
    # the larger reading file: on simulated scans 0.96 of the words against 0.90
    offered="2026-12-10", ocr="heb", scan=("best", "dbaa827aea6bc21215638447f17783a1004987c2d0bf5573d111fee397abdae5"),
    fonts=("david", "frank", "heebo", "arial", "times"),
    encodings=("cp1255",),                 # the code page older Israeli files use
    # the two strokes of a year's gershayim are read as two yods: תשעייט is תשע"ט
    # and a final tsade as a backslash: קי\ is קיץ
    misread=((r"(?<=[א-ת])\\(?=\W|$)", "ץ"), (r"\b([הבל]?תש[א-ת]?)יי([א-ט])(?![א-ת])", r'\1"\2'),),
    prepare=to_digits,                     # התשמ"ג -> 5743: arithmetic, never the model's
    months=("ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר",
            "דצמבר"),
    date=lambda d, m, y: " ".join(x for x in (d, f"ב{m}" if d else m, y) if x),
    money=(("NIS", 'ש"ח'), ("ILS", 'ש"ח')),
    units=(("km²|sq km", 'קמ"ר'), ("km/h", 'קמ"ש'), ("mph|miles per hour", "מייל לשעה"), ("km", 'ק"מ'), ("mm", 'מ"מ'), ("cm", 'ס"מ'), ("m", "מ'"),
           ("kg", 'ק"ג'), ("miles?|mi", "מייל"), ("feet|foot", "רגל"), ("inch(?:es)?", "אינץ'"), ("yards?", "יארד"),
           ("BCE?", 'לפנה"ס')),
    length=0.8,
    # a final letter ends a word, so whole words on both sides of one lost the space between
    # them ("אחרוןשיטת"). A shorter side, or an ending ("חוףיות"), is
    # a misspelling, and the check still says so.
    signs=((r"(?<![א-ת])([א-ת]{2,}[ךםןףץ])(?!י|נית(?![א-ת]))(?=[א-ת]{3})", r"\1 "),),
    abbreviation=r"(?<![א-ת\"״”])[א-ת]{1,8}[\"״”][א-ת](?![א-ת\"״”])", glued="ושהבכלמ",
    everyday=frozenset('הנ"ל נ"ל כנ"ל צה"ל בע"מ מצ"ב המצ"ב רצ"ב עפ"י ע"פ ע"ש ע"י ע"ג הח"מ האו"ם או"ם הקב"ה '
                       'לפנה"ס ת"א ק"ג ש"ח ד"ר עו"ד ארה"ב'.split()),
    fold=lambda t: re.sub("[\u0591-\u05C7]", "", t).translate(_FOLD),
    signing=("חתימ", "חתום", "בכבוד", "בברכה"))
