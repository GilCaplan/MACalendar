"""The alphabets. Several languages share one."""
from assistant.features.translate.languages.base import Script

LATIN = Script(
    id="latin", letters=r"A-Za-zÀ-ɏḀ-ỿ", lower="a-z",
    alphabet="abcdefghijklmnopqrstuvwxyz", items="abcdefghij", not_items="i",
    probe="x", plain="xzvwsuneacrom", height=0.459)                      # Times's x

HEBREW = Script(
    id="hebrew", letters=r"֐-׿יִ-ﭏ", lower="א-ת", rtl=True, slot="cs", office="Hebr",
    alphabet="אבגדהוזחטיכלמנסעפצקרשת", items="אבגדהוזחטי",
    probe="ה", plain="הדרחםבכתסמ", height=0.528,                          # David's
    # ך ם ן ף ץ stand only at a word's end; inside one the model made the word
    # up ("ונדלףם"). An apostrophe or gershayim ends nothing.
    broken="[א-ת][ךםןףץ][א-ת]")

ARABIC = Script(
    id="arabic", letters=r"؀-ٟٮ-ۯۺ-ۿݐ-ݿﭐ-﷿ﹰ-ﻼ",
    lower="ء-ي", rtl=True, slot="cs", office="Arab",
    alphabet="ابتثجحخدذرزسشصضطظعغفقكلمنهوي", items="أبجدهوزحطي",
    probe="د", plain="درسصد", height=0.45)

CYRILLIC = Script(
    id="cyrillic", letters=r"Ѐ-ԯ", lower="а-яё", alphabet="абвгдежзиклмнопрстуфхцчшщыэюя",
    items="абвгдежзик", probe="х", plain="хнкмавсеопти", height=0.459)
