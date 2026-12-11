from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.scripts import ARABIC

LANGUAGE = Language(
    code="ar", name="Arabic", ocr="ara", script=ARABIC, tag="ar-SA",
    fonts=("arial", "times"),
    common=frozenset("في من على إلى أن هذا هذه التي الذي عن مع كان ما لا أو".split()),
    encodings=("cp1256",), length=0.9,
    signing=("توقيع", "التوقيع"))
