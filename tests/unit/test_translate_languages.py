"""The translator is not about Hebrew and English: every registered language,
in every pair, goes through every format. A new file in `languages/` joins
these tests by being there."""
import ast
import io
import itertools
import pathlib
import re
from types import SimpleNamespace

import pytest

from assistant.features.translate import checks, languages
from assistant.features.translate.chain import translate_document
from assistant.features.translate.detect import decode_text
from assistant.features.translate.languages.base import Language
from assistant.features.translate.lists import split_letter
from assistant.features.translate.style import FONTS, Style
from assistant.features.translate.translators import Pseudo

SAID = {
    "en": "The committee meets on Sunday and this is the first item of the plan.",
    "he": "הוועדה תתכנס ביום ראשון וזהו הסעיף הראשון של התוכנית.",
    "fr": "Le comité se réunit dimanche et c'est le premier point du plan pour les élèves.",
    "ru": "Комитет собирается в воскресенье, и это первый пункт плана на этот год.",
    "pt": "A comissão se reúne no domingo e este é o primeiro ponto do plano para as crianças.",
    "es": "La comisión se reúne el domingo y este es el primer punto del plan para los niños.",
    "tr": "Komite pazar günü toplanıyor ve bu, yıllık planın ilk maddesi olarak görüşülecek.",
    "zh": "委员会将在星期日开会，这是今年计划的第一项。",
    "yue": "委員會將在星期日開會，這是今年計劃的第一項。",
    "ar": "تجتمع اللجنة يوم الأحد وهذا هو البند الأول من الخطة على جدول الأعمال.",
}
ALL = tuple(languages.registry())
PAIRS = list(itertools.permutations(ALL, 2))


def settings(*codes, fonts=None, size=1.0):
    return SimpleNamespace(translate=SimpleNamespace(languages=list(codes), fonts=fonts or {}, size=size,
                                                     signatures="keep"))


def said(code):
    """A sentence in the language; one made of its own alphabet when none is written above."""
    lang = languages.get(code)
    a = lang.script.alphabet
    return SAID.get(code) or " ".join([a[:5], a[5:9], a[2:8], *sorted(lang.common)[:4]]) + "."


# ------------------------------------------------------------ the definitions

@pytest.mark.parametrize("code", ALL)
def test_a_definition_is_complete(code):
    lang = languages.get(code)
    assert isinstance(lang, Language) and lang.name and "-" in lang.tag
    assert lang.fonts and all(f in FONTS for f in lang.fonts)
    s = lang.script
    assert s.has(s.probe) and all(s.has(c) for c in s.alphabet + s.plain)
    assert all(s.has(c) or c.isascii() for c in s.items)            # Chinese keeps "(a)"
    assert s.slot in ("latin", "cs", "ea")
    assert all(b"".join([said(code).encode(e, "ignore")]) for e in lang.encodings)


def test_nothing_outside_the_package_names_a_language():
    """The point of the package. A literal "he" in the chain is how two lists drift."""
    root = pathlib.Path(languages.__file__).parent.parent
    view = root.parents[1] / "calendar_ui" / "translate_view.py"
    for f in [*root.glob("*.py"), *(root / "formats").glob("*.py"), view]:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                # ("pt" is also a point: a chart's, and the unit)
                assert node.value == "pt" or node.value not in languages.registry(), f"{f.name}:{node.lineno} names {node.value!r}"


# ------------------------------------------------------------ telling them apart

@pytest.mark.parametrize("code", ALL)
def test_each_language_is_recognised_among_all_of_them(code):
    assert languages.identify(said(code), ALL) == code
    assert languages.get(code).rtl == languages.reads_rtl(said(code))


def test_a_shared_alphabet_is_only_sure_with_enough_words():
    assert languages.surely(SAID["fr"], "fr", ("en", "fr"))
    assert not languages.surely("Paris 2024", "fr", ("en", "fr"))
    assert languages.surely("שלום", "he", ("en", "he"))


@pytest.mark.parametrize("code", [c for c in ALL if languages.get(c).encodings])
def test_an_old_text_file_is_read_in_its_code_page(code):
    for enc in languages.get(code).encodings:
        if not said(code).isascii():
            assert decode_text(said(code).encode(enc)) == said(code)


# ------------------------------------------------------------ every pair

@pytest.mark.parametrize("src, tgt", PAIRS)
def test_every_pair_translates_text(src, tgt):
    res = translate_document(said(src).encode(), Pseudo(), src=src, tgt=tgt, among=ALL)
    out = res.data.decode()
    assert languages.get(tgt).script.has(out) and out != said(src)


@pytest.mark.parametrize("src, tgt", PAIRS)
def test_every_pair_runs_the_right_way_in_word(src, tgt):
    from lxml import etree

    from tests.unit.test_translate_core import make_docx, parts, r
    body = "<w:p>" + r(said(src), '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:b/>') + "</w:p>"
    out = parts(translate_document(make_docx(body), Pseudo(), src=src, tgt=tgt, style=Style.chosen(), among=ALL).data)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    doc, lang = etree.fromstring(out["word/document.xml"]), languages.get(tgt)
    bidi = doc.find(f".//{ns}pPr/{ns}bidi")
    assert (bidi is not None and bidi.get(f"{ns}val") is None) == lang.rtl
    rpr = doc.find(f".//{ns}r/{ns}rPr")
    cs = lang.script.slot == "cs"
    assert rpr.find(f"{ns}{'bCs' if cs else 'b'}") is not None                          # still bold
    attr = {"latin": "ascii", "cs": "cs", "ea": "eastAsia"}[lang.script.slot]
    assert rpr.find(f"{ns}rFonts").get(f"{ns}{attr}") == FONTS[lang.fonts[0]][1]


@pytest.mark.parametrize("src, tgt", PAIRS)
def test_every_pair_runs_the_right_way_in_powerpoint(src, tgt):
    pptx = pytest.importorskip("pptx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = said(src)
    buf = io.BytesIO()
    prs.save(buf)
    out = pptx.Presentation(io.BytesIO(translate_document(
        buf.getvalue(), Pseudo(), src=src, tgt=tgt, style=Style.chosen(), among=ALL).data))
    p = out.slides[0].shapes.title.text_frame.paragraphs[0]
    assert (p._p.pPr.get("rtl") == "1") == languages.get(tgt).rtl
    assert p.runs[0]._r.rPr.get("lang") == languages.get(tgt).tag


@pytest.mark.parametrize("tgt", ALL)
def test_every_language_is_drawn_in_a_pdf(tgt):
    fpdf = pytest.importorskip("fpdf")
    pdfium = pytest.importorskip("pypdfium2")
    from assistant.features.translate.formats.pdf import PdfDoc
    from assistant.features.translate.style import _font_path
    lang = languages.get(tgt)
    if not _font_path(lang.fonts[0], "", lang.script.probe):
        pytest.skip(f"no font with {lang.name} letters here")
    src = languages.partner(tgt)
    pdf = fpdf.FPDF(unit="pt", format=(420, 300))
    pdf.add_page()
    pdf.add_font("S", "", _font_path("sans", "", languages.get(src).script.probe))
    pdf.set_font("S", "", 11)
    pdf.set_text_shaping(True)
    pdf.text(30, 60, "A short line of text" if src == "en" else said(src))
    data = bytes(pdf.output())
    out = translate_document(data, Pseudo(), src=src, tgt=tgt, style=Style.chosen(), among=ALL).data
    text = pdfium.PdfDocument(out)[0].get_textpage().get_text_range()
    assert lang.script.has(text)
    box = PdfDoc(out).blocks[0].box
    flips = languages.get(src).rtl != lang.rtl
    assert (box[2] > 100) if flips else (box[0] < 40), box          # a line that changes direction changes sides


# ------------------------------------------------------------ lists, checks, choices

def test_list_letters_go_between_any_two_alphabets():
    assert split_letter("(b) the rest", "he") == ("(ב) ", "the rest")
    assert split_letter("(b) the rest", "ru") == ("(б) ", "the rest")
    assert split_letter("(ג) השאר", "ar")[0] == "(ج) "
    assert split_letter("(b) the rest", "fr") == ("", "(b) the rest")        # one alphabet: nothing to map
    assert split_letter("(i) the rest", "ru") == ("", "(i) the rest")        # a roman one


def test_an_answer_left_in_the_source_is_caught_even_in_one_alphabet():
    assert "script" in checks.problems(SAID["en"], SAID["en"], "fr", "en")
    assert checks.problems(SAID["en"], SAID["fr"], "fr", "en") == []
    assert "script" in checks.problems(SAID["ru"], SAID["ru"], "en", "ru")


def test_what_is_offered_follows_the_settings():
    two = languages.options(settings("en", "he", fonts={"he": "frank"}))
    assert [d["label"] for d in two["directions"]] == ["English \u21c4 Hebrew, either way", "English → Hebrew", "Hebrew → English"]
    assert two["defaults"]["fonts"] == {"en": "times", "he": "frank"}
    more = languages.options(settings("he", "en", "ru"))
    assert [(d["label"], d["tgt"]) for d in more["directions"]] == [
        ("Into Hebrew", "he"), ("Into English", "en"), ("Into Russian", "ru")]
    with pytest.raises(ValueError, match="Unknown language"):
        languages.active(settings("en", "xx"))


def test_a_language_is_added_by_its_definition_alone(monkeypatch):
    """Spanish, from nothing but a Language: no other code is told."""
    from assistant.features.translate.languages.scripts import LATIN
    es = Language(code="es", name="Spanish", script=LATIN, tag="es-ES", fonts=("times",), offered="2027-01-01",
                  common=frozenset("el la los las de que y en un una es por con para".split()), marks="ñ¿¡")
    known = {**languages.registry(), "es": es}
    monkeypatch.setattr(languages, "registry", lambda: known)
    text = "El comité se reúne el domingo y es el primer punto de la reunión."
    assert languages.identify(text, ("en", "fr", "es")) == "es"
    res = translate_document(text.encode(), Pseudo(), tgt="he", among=("en", "he", "es"))
    assert (res.src, res.tgt) == ("es", "he") and re.search("[א-ת]", res.data.decode())
    got = languages.options(settings("en", "he"), chosen=("en", "es"))
    assert got["directions"][1]["label"] == "English → Spanish" and got["offered"][-1] == {"code": "es", "name": "Spanish"}


def test_a_scan_is_read_with_the_languages_whose_file_is_here(tmp_path, monkeypatch):
    """French ticked and its reading file never installed, a Hebrew scan was
    refused whole: "the reading file for fra is not installed" (Gil's phone,
    2026-12-22). It reads with what is here; with nothing here it still says
    which file is missing. And every offered language has a pinned file."""
    from assistant.features.translate import languages, ocr
    from assistant.features.translate.formats import scan
    monkeypatch.setenv("MACALENDAR_OCR_DATA", str(tmp_path))
    assert scan.codes(("he", "en", "fr")) == ("heb", "eng", "fra")             # none here: all, to be named
    for c in ("heb", "eng"):
        (tmp_path / f"{c}.traineddata").write_bytes(b"x")
    assert scan.codes(("he", "en", "fr")) == ("heb", "eng")
    assert {languages.get(c).ocr for c in languages.offered()} <= set(ocr.FILES)
    assert all(edition in ("fast", "best") and len(sha) == 64 for edition, sha in (languages.get(c).scan for c in languages.offered()))


def test_a_picture_keeps_its_own_look_not_the_usual_document_fonts():
    """A phone's screenshot came back in David and Times, the usual fonts for
    documents (Gil, 2026-12-22): a picture is drawn in its own plain face."""
    from assistant.features.translate import jobs
    from assistant.features.translate.style import ORIGINAL_FONT, Style
    usual = Style.chosen({"he": "david", "en": "times"})
    pic = jobs._as_pictured(usual, {"fmt": "png", "name": "shot.png"})
    assert pic.font("he") == pic.font("en") == pic.font("fr") == ORIGINAL_FONT
    doc = jobs._as_pictured(usual, {"fmt": "pdf", "name": "a.pdf"})
    assert doc.font("he") == "david"


def test_a_screenshots_icons_are_not_read_as_words_and_a_list_number_is():
    """A phone's screenshot (Gil, 2026-12-22): its back arrow read as "4", a ring
    as "O", a logo as "2." and "₪", a chevron as "A"; they were translated and
    made lines read as bold. Measured from that picture: an icon stands more
    than a line's height away and is not letter-sized, or is no letter at all."""
    from assistant.features.translate.formats import scan
    from assistant.features.translate.ocr import Word

    def w(text, x0, x1, y0=100, y1=140, letters=()):
        return Word(text, (x0, y0, x1, y1), 95, 0, y1, list(letters))

    def texts(ws):
        return [x.text for x in scan._without_icons(ws)]
    # the back arrow (tall, far), a ring before "Checks", a chevron after "failed" (short, far)
    assert texts([w("4", 90, 120, 85, 152), w("A", 220, 245), w("quiet", 262, 340)]) == ["A", "quiet"]
    assert texts([w("O", 100, 150, 92, 148), w("Checks", 210, 330), w("failed", 350, 440),
                  w("Vv", 1060, 1100, 120, 140)]) == ["Checks", "failed"]
    # a logo read as "2." (three times the letters' height), and as a sign
    assert texts([w("2.", 140, 180, 60, 170), w("Successful", 247, 420)]) == ["Successful"]
    assert texts([w("\u20aa", 170, 200, 95, 146), w("Tests", 245, 330)]) == ["Tests"]
    # a list's number stands close and as tall as its text; a lone word stays
    assert texts([w("2.", 100, 125), w("Introduction", 140, 330)]) == ["2.", "Introduction"]
    assert texts([w("Status", 50, 200)]) == ["Status"]
    # the last letter of "Tests" reached across "/ phone": cut to its fellows' width
    word = w("Tests", 362, 716, letters=[(c, (a, 100, b, 140)) for c, a, b in
                                         (("T", 362, 394), ("e", 393, 420), ("s", 426, 450), ("t", 454, 471), ("s", 475, 716))])
    scan._narrow(word)
    assert word.box[2] < 520 and word.letters[-1][1][2] < 520


def test_the_scan_bench_draws_its_pages_with_their_truth():
    """The icon rule is measured on many drawn pages, not one screenshot; the
    bench must still draw each kind with every word and icon it put there."""
    from assistant.features.translate.experiments import scan_bench
    kinds = set()
    for seed in range(5):
        page, im = scan_bench.make(seed)
        kinds.add(page.kind)
        assert page.words and im.width > 1000
        assert all(b[2] > b[0] and b[3] > b[1] for _, b in page.words)
    assert kinds == {"phone", "tabs", "document"}


def test_a_price_keeps_its_sign_and_a_page_its_number():
    """Scan bench (600 drawn pages): documents kept 77% of their numbers and
    money signs. A "₪" or "€" has no letter, so it was cut off a line's end as a
    speck; a page number alone on its line, read at 83, went with the specks."""
    from assistant.features.translate.formats import scan
    from assistant.features.translate.ocr import Word

    def w(text, x0, x1, y0=100, y1=140, sure=95, line=0):
        return Word(text, (x0, y0, x1, y1), sure, line, y1, [])

    body = [w("Transfer", 100, 300, line=1), w("today", 320, 420, line=1),
            w("Balance", 100, 280, 200, 240, line=2), w("212", 300, 370, 200, 240, line=2), w("$", 380, 400, 200, 240, line=2)]
    kept = [x.text for x in scan._believed(body + [w("€", 900, 925, 100, 140, sure=93, line=1)], 1.0)[0]]
    assert "€" in kept and "$" in kept
    # the page's number at its foot stays; a tick read as "9." between two lines does not
    foot = w("-26-", 500, 540, 900, 915, sure=83, line=9)           # small type, as page numbers are
    assert "-26-" in [x.text for x in scan._believed(body + [foot], 1.0)[0]]
    tick = w("9.", 40, 70, 160, 190, sure=83, line=5)
    assert "9." not in [x.text for x in scan._believed(body + [tick], 1.0)[0]]


# ------------------------------------------------------------ its own way with numbers

@pytest.mark.parametrize("src, tgt, said, right, wrong", [
    ("en", "fr", "It has 19,500 seats at 9:05 p.m.", "Il y a 19 500 places à 21 h 05", "Il y a 19 600 places à 21 h 05"),
    ("fr", "en", "Fermé à 22 h 08, il y a 1 400 ans", "Closed at 10:08 p.m., 1,400 years ago", "Closed at 10:08 a.m., 1,400 years ago"),
    ("en", "ru", "Built in the 16th century for 6,000 people", "Построен в XVI веке для 6 000 человек",
     "Построен в XVII веке для 6 000 человек"),
    ("ru", "en", "Около 400 тыс. случаев", "About 400,000 cases", "About 40,000 cases"),
    ("ar", "en", "في عام ٢٠٠٥ الساعة ١٠:٠٨ مساءً", "In 2005 at 10:08 PM", "In 2006 at 10:08 PM"),
    ("en", "ar", "During the 1960s, 10,000 people", "خلال الستينيات، 10 آلاف شخص", "خلال السبعينيات، 10 آلاف شخص"),
    ("en", "pt", "It cost 17,500.75 at 2:30 p.m.", "Custou 17.500,75 às 14h30.", "Custou 17.600,75 às 14h30."),
    ("en", "es", "10 billion people in the 19th century", "10 mil millones de personas en el siglo XIX", "10 millones de personas en el siglo XIX"),
    ("en", "zh", "17,500 people on June 3, 2024 at 4:30 p.m.", "2024年6月3日下午4点30分，1.75万人", "2024年6月3日下午4点30分，1.85万人"),
    ("en", "zh", "35% of 1,008,175,288 people", "10亿零817万5288人的百分之三十五", "10亿零817万5288人的百分之五"),
    ("zh", "en", "二〇二四年，120万人", "In 2024, 1,200,000 people", "In 2023, 1,200,000 people"),
    ("zh", "en", "周一晚 10：08，20 世纪 60 年代的 400 多万人", "At 10:08 PM on Monday, over 4 million people of the 1960s",
     "At 10:08 PM on Monday, over 4 million people of the 1970s"),
    ("yue", "en", "20世紀70年代末有30多萬人", "In the late 1970s there were over 300,000 people", "In the late 1970s there were over 30,000 people"),
    ("en", "yue", "At 10:08 p.m. he paid 25,000,000 dollars", "他在晚上10時08分付了二千五百萬元", "他在上午10時08分付了二千五百萬元"),
    ("en", "tr", "9,000 people at 2:30 p.m.", "Saat 14.30'da 9.000 kişi", "Saat 14.30'da 9.500 kişi"),
])
def test_a_number_written_the_other_languages_way_is_not_lost(src, tgt, said, right, wrong):
    assert "numbers" not in checks.problems(said, right, tgt, src)
    assert "numbers" in checks.problems(said, wrong, tgt, src)


@pytest.mark.parametrize("tgt, left, right", [
    ("fr", "Signé le 1 June 2024", "Signé le 1er juin 2024"),
    ("fr", "entre 2,500 et 130,000.75 euros", "entre 2\u00a0500 et 130\u00a0000,75 euros"),
    ("fr", "soit 1 101,740 milliers", "soit 1 101,740 milliers"),
    ("fr", "« Declaration dated 4th July 1776 »", "« Declaration dated 4th July 1776 »"),      # a title kept whole
    ("he", "המילים Declaration dated 4th July 1776", "המילים Declaration dated 4th July 1776"),
    ("pt", "Assinado em June 1, 2024, a 20 miles", "Assinado em 1º de junho de 2024, a 20 milhas"),
    ("pt", "cerca de 17,500.75 euros", "cerca de 17.500,75 euros"),
    ("es", "en June 2024, unos 17,500 a 20 feet", "en junio de 2024, unos 17\u00a0500 a 20 pies"),
    ("tr", "Tarih: 3 June 2024, 17,500 kişi, 65 mph", "Tarih: 3 Haziran 2024, 17.500 kişi, 65 mil/sa"),
    ("zh", "签于June 3, 2024,费用500 NIS,距离20 miles.", "签于2024年6月3日，费用500新谢克尔，距离20英里."),
    ("zh", "你好, 世界: 17,500人, 20 km", "你好，世界：17,500人，20 km"),
    ("yue", "簽於3 June 2024，稱為“計劃”,全長20 feet", "簽於2024年6月3日，稱為「計劃」,全長20英尺"),
    ("ru", "Дата: June 3, 2024", "Дата: 3 июня 2024"),
    ("ru", "отчёт, June 2024", "отчёт, июнь 2024"),
    ("ru", "около 17,500 miles и 20 km (0.5 NIS)", "около 17\u00a0500 миль и 20 км (0.5 шек.)"),
    ("ar", "على ارتفاع 20 feet في 3 June 2024", "على ارتفاع 20 قدم في 3 يونيو 2024"),
    ("he", "כ-65 km דרומית, 100 km/h", 'כ-65 ק"מ דרומית, 100 קמ"ש'),
    ("he", "דגם 20mAh, 5 m/s, m1+0m", "דגם 20mAh, 5 m/s, m1+0m"),
])
def test_what_is_left_in_english_beside_a_number_is_written_by_code(tgt, left, right):
    from assistant.features.translate.languages.dates import settle
    assert settle(left, languages.get("en"), languages.get(tgt)) == right


# ------------------------------------------------------------ a script without spaces

def test_words_are_told_apart_without_spaces():
    assert languages.apart("请填写form表格，然后（签名）。") == "请 填 写 form 表 格， 然 后 （签 名）。"
    assert languages.together("所有成员 必须， 填写 form") == "所有成员必须，填写 form"
    for text in ("An “ordinary” (x) line.", "שורה רגילה (x)."):
        assert languages.apart(text) == languages.together(text) == text
    long = "The annual report covers the budget, the spending and the plan."
    assert "repeats" in checks.problems(long, "报告" * 20, "zh", "en")
    assert "foreign" in checks.problems("Please fill in the form today.", "请今天填写form表格。", "zh", "en")
    assert checks.problems("See the Grants.gov site for the Pell Grant.", "请访问Grants.gov网站了解Pell Grant。", "zh", "en") == []
    assert languages.identify("请访问 www.Grants.gov 网站", ("en", "zh")) == "zh"


def test_a_date_is_read_and_written_the_languages_own_way():
    from assistant.features.translate.languages.dates import settle
    en, he, zh = (languages.get(c) for c in ("en", "he", "zh"))
    assert settle("会议于3 June 2024举行，费用500 NIS。", en, zh) == "会议于2024年6月3日举行，费用500新谢克尔。"
    assert settle("on 2024年12月3日, and in 2024年6月", zh, en) == "on 3 December 2024, and in June 2024"
    assert settle("ביום 3 de junio de 2024", languages.get("es"), he) == "ביום 3 ביוני 2024"
    assert settle("on 1º de junho de 2024, or julho de 2025", languages.get("pt"), en) == "on 1 June 2024, or July 2025"


def test_chinese_is_drawn_in_a_pdf_at_the_size_of_the_original():
    """No font but the one shipped here holds it, and a paragraph with no spaces was one long
    word: 14 pt came out at 10. The file must also be searchable: no break signs left in it."""
    fpdf, pdfium = pytest.importorskip("fpdf"), pytest.importorskip("pypdfium2")
    from assistant.features.translate.formats.pdf import PdfDoc
    from assistant.features.translate.style import _font_path
    from assistant.features.translate.translators import Translator

    class Says(Translator):
        name = "says"

        def __init__(self, text):
            self.text = text

        def translate(self, batch, src, tgt, notes=None):
            return [self.text] * len(batch)

    def page(font, letter, *lines):
        pdf = fpdf.FPDF(unit="pt", format=(420, 300))
        pdf.add_page()
        pdf.add_font("S", "", _font_path(font, "", letter))
        pdf.set_font("S", "", 14)
        for n, line in enumerate(lines):
            pdf.text(30, 60 + 19 * n, line)
        return bytes(pdf.output())
    said = "委员会将在星期日举行会议，这是计划的第一项（见附件），所有成员必须在会议之前填写申请表格。"
    english = page("times", "x", "The committee meets on Sunday and this is the first", "item of the plan, and all members fill in the form.")
    out = translate_document(english, Says(said), src="en", tgt="zh", style=Style.chosen(), among=("en", "zh")).data
    text = pdfium.PdfDocument(out)[0].get_textpage().get_text_range()
    assert text.replace("\r\n", "") == said and all(ln[0] not in "，。）" for ln in text.split("\r\n"))
    assert PdfDoc(out).blocks[0].size > 13
    # read: lines joined with no space; and a name kept as it was is drawn in the English
    chinese = page("yahei", "中", said[:20], said[20:])
    assert PdfDoc(chinese).segments == [said]
    out = translate_document(chinese, Says("Send the form to 王小明 before the meeting."), src="zh", tgt="en",
                             style=Style.chosen(), among=("en", "zh")).data
    assert "王小明" in pdfium.PdfDocument(out)[0].get_textpage().get_text_range()


def test_a_wrapped_text_file_is_wrapped_in_chinese_too():
    from assistant.features.translate.formats.text import TextDoc
    wrapped = "\n".join(["The committee meets on Sunday, and this is the first item"] * 4) + "\n"
    out = TextDoc(wrapped.encode()).rebuild(["委员会将在星期日举行会议" * 12], "zh", src="en").decode()
    assert max(map(len, out.splitlines())) <= 60


def test_the_chinese_font_holds_the_signs_of_names():
    """It is cut down to the common signs; the first cut lost these, which people are called by."""
    from fontTools.ttLib import TTFont

    from assistant.features.translate.style import HERE
    signs = TTFont(f"{HERE}/NotoSansSC-Regular.ttf", lazy=True).getBestCmap()
    lost = [c for c in "鄺鄔闞峯瑋煒燁瀅頴韡暐嫺媺" + "玥珺堃喆" + "镕赟祎" + "嘅咗啲嚟喺冇咁嗰哋佢" + "裏説綫敍爲鈎羣牀" if ord(c) not in signs]
    assert not lost


def test_a_decimal_comma_from_a_language_that_has_one_is_not_thousands():
    """"3,500 kg" is three and a half in French: into Russian it became "3 500", a thousand times more."""
    from assistant.features.translate.languages.dates import settle
    assert settle("весит 3,500 кг", languages.get("fr"), languages.get("ru")) == "весит 3,500 кг"


def test_a_language_nobody_measured_is_known_but_not_offered():
    from assistant.features.translate import ocr
    for code in ("zh", "yue"):                          # nor is their scan reader's file fetched: no hash yet
        assert languages.get(code).ocr and languages.get(code).ocr not in ocr.FILES and code not in languages.offered()


def test_mandarin_and_cantonese_are_told_apart():
    zh, yue = SAID["zh"], SAID["yue"]
    assert languages.surely(zh, "zh", ("zh", "yue")) and languages.surely(yue, "yue", ("zh", "yue"))
    assert "script" in checks.problems(SAID["en"], zh, "yue", "en") and "script" in checks.problems(SAID["en"], yue, "zh", "en")
    assert not checks.problems(SAID["en"], zh, "zh", "en") and not checks.problems(SAID["en"], yue, "yue", "en")
    assert "script" in checks.problems(zh, zh, "yue", "zh")            # left as it was


def test_an_old_file_is_not_taken_for_chinese():
    """A Hebrew, Russian or Turkish file of the 1990s is also valid Chinese bytes; the words decide."""
    for code, enc in (("he", "cp1255"), ("ru", "cp1251"), ("tr", "cp1254"), ("zh", "gb18030"), ("yue", "big5hkscs")):
        text = SAID[code] + "\n" + SAID[code]
        assert decode_text(text.encode(enc)) == text


def test_a_space_the_model_lost_between_two_hebrew_words_is_put_back():
    from assistant.features.translate import checks, languages
    from assistant.features.translate.languages import dates
    he, en = languages.get("he"), languages.get("en")
    got = dates.settle("עדכון אחרוןשיטת תשלום", en, he)
    assert got == "עדכון אחרון שיטת תשלום" and "spelling" not in checks.problems("Last update Payment method", got, "he", "en")
    for wrong in ("מםשלה", "חוףיות", "החוףנית"):                # misspellings: still flagged
        assert dates.settle(wrong, en, he) == wrong
    assert "spelling" in checks.problems("Government", "מםשלה", "he", "en")
