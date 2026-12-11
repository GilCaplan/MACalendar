from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.scripts import CYRILLIC

LANGUAGE = Language(
    code="ru", name="Russian", ocr="rus", script=CYRILLIC, tag="ru-RU",
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("и в не на что с по как это к из у за от для о а но его все или при до".split()),
    encodings=("cp1251",), length=1.1,
    signing=("подпис", "с уважением"))
