from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.hebrew_years import to_digits
from assistant.features.translate.languages.scripts import HEBREW

LANGUAGE = Language(
    code="he", name="Hebrew", ocr="heb", script=HEBREW, tag="he-IL",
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
    length=0.8,
    signing=("חתימ", "חתום", "בכבוד", "בברכה"))
