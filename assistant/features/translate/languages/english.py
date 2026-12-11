from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(
    code="en", name="English", script=LATIN, tag="en-US",
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("the of and to in is that for it with as was on be at by this are from or an have not "
                     "which you your we they has can will if their more".split()),
    short=frozenset("no or of to in on by at if is it we he me my us am pm do go up so as be an".split()),
    encodings=("cp1252",))
