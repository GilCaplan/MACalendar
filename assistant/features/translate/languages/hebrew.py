from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.hebrew_years import to_digits
from assistant.features.translate.languages.scripts import HEBREW

LANGUAGE = Language(
    code="he", name="Hebrew", script=HEBREW, tag="he-IL",
    fonts=("david", "frank", "heebo", "arial", "times"),
    encodings=("cp1255",),                 # the code page older Israeli files use
    prepare=to_digits,                     # התשמ"ג -> 5743: arithmetic, never the model's
    length=0.8)
