from dataclasses import replace

from assistant.features.translate.languages import chinese
from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.scripts import HAN

LANGUAGE = Language(                       # as written in Hong Kong, in traditional signs
    code="yue", name="Cantonese (traditional)", tag="zh-HK",
    script=replace(HAN, office="Hant", alphabet="國是一個們這來會時對說學發過後開關長", plain="中大來上到說們"),
    ocr="chi_tra", scan=("fast", ""),              # its reading file has no hash yet, so it is not fetched
    fonts=("jhenghei",),
    common=frozenset("的 了 是 在 和 有 不 我 他 也 就 都 而 及 與 嘅 咗 係 唔 喺 佢 哋 啲 冇".split()),
    marks="這個們國時來說對會為發過後現經開關長間問還進種樣點實業產動學應給沒讓從氣當兩東車書見門頭無報電話線級認"
          "變結決條總馬戰術區醫華錢買賣樂親請誰嗎裏嘅咗喺佢哋啲冇嚟嗰",
    encodings=("big5hkscs",), length=0.32,
    months=chinese.MONTHS, date=chinese.date, dates=chinese.DATES, numbers=chinese.numbers,
    signs=(*chinese.SIGNS, ("“([^“”]*)”", r"「\1」")),
    money=(("NIS|ILS", "新謝克爾"),),
    units=(("mph|miles per hour", "英里/小時"), ("miles?|mi", "英里"), ("feet|foot", "英尺"), ("inch(?:es)?", "英寸"), ("yards?", "碼")),
    signing=("簽名", "簽字", "簽署", "蓋章"))
