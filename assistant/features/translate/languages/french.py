from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(
    code="fr", name="French", ocr="fra", script=LATIN, tag="fr-FR",
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("le la les de des du et en est un une que qui dans pour par sur au aux avec ce cette il elle "
                     "nous vous ne pas plus sont ou son sa ses être été leur".split()),
    marks="çèêëîïôœùû",
    short=frozenset("le la de du et en un au ce il ne ou on sa se si tu je ma me où à".split()),
    encodings=("cp1252",), length=1.15,
    signing=("signature", "signé"))
