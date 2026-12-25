from assistant.features.translate.languages import chinese
from assistant.features.translate.languages.base import Language
from assistant.features.translate.languages.scripts import HAN

LANGUAGE = Language(
    code="zh", name="Mandarin (simplified)", script=HAN, tag="zh-CN",
    ocr="chi_sim", scan=("fast", ""),              # its reading file has no hash yet, so it is not fetched
    fonts=("yahei",),
    common=frozenset("的 了 是 在 和 有 不 我 他 也 就 都 而 及 与".split()),
    marks="这个们国时来说对会为发过们后现经开关长间问还进种样点实业产动学应给没让从气当两东车书见门头无报电话线级认"
          "变结决条总马战术区医华钱买卖乐亲请谁吗",
    encodings=("gb18030",), length=0.34,
    months=chinese.MONTHS, date=chinese.date, dates=chinese.DATES, numbers=chinese.numbers, signs=chinese.SIGNS,
    money=(("NIS|ILS", "新谢克尔"),),
    # metric signs (km, kg) are written as they are
    units=(("mph|miles per hour", "英里/小时"), ("miles?|mi", "英里"), ("feet|foot", "英尺"), ("inch(?:es)?", "英寸"), ("yards?", "码")),
    signing=("签名", "签字", "签署", "盖章"))
