from functools import partial

from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.numbers import plain
from assistant.features.translate.languages.scripts import LATIN

LANGUAGE = Language(
    code="en", name="English", script=LATIN, tag="en-US",
    offered="2026-12-10", ocr="eng", scan=("fast", "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
    fonts=("times", "arial", "calibri", "georgia", "courier"),
    common=frozenset("the of and to in is that for it with as was on be at by this are from or an have not "
                     "which you your we they has can will if their more".split()),
    short=frozenset("no or of to in on by at if is it we he me my us am pm do go up so as be an".split()),
    encodings=("cp1252",),
    months=("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December"),
    ordinal="st|nd|rd|th",
    date=lambda d, m, y: " ".join(x for x in (d, m, y) if x),
    numbers=partial(plain, am=r"a\.? ?m\b\.?", pm=r"p\.? ?m\b\.?", scale=(("thousand", 10**3), ("million", 10**6), ("billion", 10**9))),
    # no `abbreviation`: its short forms stay as they are in a translation ("ה-IRS"), and explaining
    # them made 181 sentences worse more often than better
    signing=("signature", "signed", "sign here", "sincerely", "regards", "initials"))
