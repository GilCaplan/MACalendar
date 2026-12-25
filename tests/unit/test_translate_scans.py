"""Scanned pages, signatures, and text that needs no translation.

The reader itself (Tesseract) is not needed here: the page is drawn from
invented text, turned into a picture, and a stand-in reader answers with the
words that were drawn. How well the real one reads is measured, not tested."""
from __future__ import annotations

import io
import re
import zipfile

import pytest

pdfium = pytest.importorskip("pypdfium2")
pytest.importorskip("pikepdf")
pytest.importorskip("cv2")
fpdf = pytest.importorskip("fpdf")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from assistant.features.translate import languages, ocr, signatures  # noqa: E402
from assistant.features.translate.chain import translate_document  # noqa: E402
from assistant.features.translate.formats import pdf_read, scan  # noqa: E402
from assistant.features.translate.formats.pdf import PdfDoc  # noqa: E402
from assistant.features.translate.style import (
    Style,  # noqa: E402
    _font_path,  # noqa: E402
)
from assistant.features.translate.translators import Pseudo  # noqa: E402

if not _font_path("sans", ""):
    pytest.skip("no Liberation fonts on this machine", allow_module_level=True)

W, H = 400, 300
LATIN = re.compile("[A-Za-z]")


def _page(draw) -> bytes:
    d = fpdf.FPDF(unit="pt", format=(W, H))
    d.set_auto_page_break(False)
    d.add_page()
    d.add_font("S", fname=_font_path("sans", ""))
    d.add_font("S", "B", fname=_font_path("sans", "B"))
    d.set_font("S", size=12)
    draw(d)
    return bytes(d.output())


def _letter(d):
    d.text(40, 60, "The office is open every morning.")
    d.text(40, 120, "Please bring the signed form with you.")
    d.set_fill_color(200, 30, 30)
    d.ellipse(330, 20, 40, 40, style="F")


def _scribble(im: Image.Image) -> Image.Image:
    g = ImageDraw.Draw(im)
    pts = [(10 + 4 * i, 40 + 28 * np.sin(i * 0.9) * np.cos(i * 0.13)) for i in range(50)]
    g.line([(x, float(y)) for x, y in pts], fill=(10, 20, 120), width=3)
    return im


def _as_picture(data: bytes, dpi: int = 200, hidden: bool = False) -> bytes:
    pil = pdfium.PdfDocument(data)[0].render(scale=dpi / 72).to_pil().convert("RGB")
    d = fpdf.FPDF(unit="pt", format=(W, H))
    d.add_page()
    d.image(pil, 0, 0, w=W, h=H)
    if hidden:                                # what a scanner's own reading adds
        d.set_font("helvetica", size=12)
        with d.local_context(text_mode=3):
            d.text(40, 60, "The offlce is open every moming.")
    return bytes(d.output())


@pytest.fixture
def reader(monkeypatch):
    """Answers with the words of the page it is told was scanned."""
    page = {}

    def read(image, codes, dpi=300, one_line=False, only=""):
        if one_line:
            return []
        doc = pdfium.PdfDocument(page["data"])
        k, out = image.width / W, []
        chars = [c for c in pdf_read.read_chars(doc[0]) if c]
        for n, ln in enumerate(pdf_read.group_lines(chars)):
            for text, box in zip(pdf_read._text(ln).split(), pdf_read._word_boxes(ln)[::-1 if pdf_read._is_rtl(ln) else 1]):
                px = (box[0] * k, (H - box[3]) * k, box[2] * k, (H - box[1]) * k)
                step = (px[2] - px[0]) / len(text)
                out.append(ocr.Word(text, px, page.get("sure", 95), n, (H - ln.chars[0].y) * k,
                                    [(c, (px[0] + i * step, px[1], px[0] + (i + 1) * step, px[3]))
                                     for i, c in enumerate(text)]))
        return out
    monkeypatch.setattr(ocr, "read", read)
    monkeypatch.setattr(ocr, "missing", lambda codes: page.get("missing", ""))
    scan._look.cache_clear()
    monkeypatch.setattr(scan, "DISK", None)      # a job worker started by another test turns it on
    return page


def _text(data: bytes) -> str:
    return pdfium.PdfDocument(data)[0].get_textpage().get_text_range()


def _ink(data: bytes, box) -> float:
    a = np.array(pdfium.PdfDocument(data)[0].render(scale=2).to_pil().convert("L"))
    x0, y0, x1, y1 = (int(v * 2) for v in box)           # from the top
    return float((a[y0:y1, x0:x1] < 120).mean())


def _under(data: bytes, box) -> float:
    """The ink of the page's picture, under the translation."""
    import pikepdf
    with pikepdf.open(io.BytesIO(data)) as p:
        a = np.array(Image.open(io.BytesIO(scan.page_picture(p.pages[0]))).convert("L"))
    x0, y0, x1, y1 = (int(v * a.shape[1] / W) for v in box)
    return float((a[y0:y1, x0:x1] < 120).mean())


def test_a_scan_is_read_and_its_words_replaced_on_the_page(reader):
    reader["data"] = _page(_letter)
    res = translate_document(_as_picture(reader["data"]), Pseudo(), src="en", tgt="he")
    assert res.segments == 2 and not res.notes, res.notes
    assert not LATIN.search(_text(res.data)) and languages.RTL.search(_text(res.data))
    assert _ink(_as_picture(reader["data"]), (40, 45, 120, 65)) > 0.05
    assert _under(res.data, (40, 45, 120, 65)) < 0.002               # the old words are off the picture,
    assert _ink(res.data, (335, 25, 365, 55)) > 0.9                  # what is no text is still on it


def test_a_scanners_hidden_text_does_not_count_as_text(reader):
    """The picture is what is seen: with only the hidden layer translated, the
    original's ink stayed in full view under the translation."""
    reader["data"] = _page(_letter)
    data = _as_picture(reader["data"], hidden=True)
    assert "offlce" in _text(data)
    res = translate_document(data, Pseudo(), src="en", tgt="he")
    assert "offlce" not in _text(res.data) and _under(res.data, (40, 45, 120, 65)) < 0.002


def test_what_is_read_with_doubt_is_left_as_it_is_and_said(reader):
    reader["data"], reader["sure"] = _page(_letter), 40
    doc = PdfDoc(_as_picture(reader["data"]))
    assert doc.segments == [] and "too unclear to read" in doc.notes[0]


def test_without_the_reader_the_reason_is_given(reader):
    reader["data"], reader["missing"] = _page(_letter), "the reading file for heb is not installed"
    res = translate_document(_as_picture(reader["data"]), Pseudo(), src="en", tgt="he")
    assert res.segments == 0 and "heb is not installed" in res.notes[0]


def test_a_tilted_scan_is_set_straight():
    words = [ocr.Word("word", (x, 100, x + 60, 120), 95, n, 120 + 100 * n + x * 0.0175)
             for n in range(4) for x in range(100, 1500, 100)]
    assert scan.tilt(words) == pytest.approx(1.0, abs=0.05)


def test_lines_boxes_and_bars_are_told_from_letters():
    im = Image.new("L", (1200, 800), 245)
    g = ImageDraw.Draw(im)
    g.line((100, 200, 900, 200), fill=0, width=4)
    g.rectangle((100, 300, 140, 340), outline=0, width=4)
    g.rectangle((100, 400, 400, 450), fill=0)
    g.text((130, 415), "White on black", fill=255)
    lines, ticks, bars = scan._rules(np.array(im), 300 / 72)
    assert [round(v, -1) for v in lines[0]] == [100, 200, 900, 200] and len(lines) == 1
    assert len(ticks) == 1 and len(bars) == 1
    assert scan._lit(np.array(im), bars)[445, 120] == 255


def test_a_line_keeps_its_doubtful_middle_and_loses_its_odd_ends():
    """Left out, a word in the middle stood in English inside the Hebrew; a
    speck of a logo at the line's end is no word."""
    def w(text, x, sure):
        return ocr.Word(text, (x, 100, x + 20 * len(text), 130), sure, 0, 130,
                        [(c, (x + 20 * i, 105, x + 20 * i + 18, 130)) for i, c in enumerate(text)])
    kept, _ = scan._believed([w("xq", 20, 20), w("See", 100, 95), w("www.example.org", 200, 36),
                              w("for", 600, 95), w("instructions", 700, 95), w("~", 1000, 10)], 300 / 72)
    assert [k.text for k in kept] == ["See", "www.example.org", "for", "instructions"]


@pytest.mark.parametrize("word, seen", [("שלום", "םולש"), ("ה-100", "100-ה"), ("2.18.0003", "2.18.0003"),
                                        ("word", "word")])
def test_a_words_letters_as_they_stand_on_the_page(word, seen):
    assert scan._as_seen(word) == seen


def test_a_year_whose_gershayim_were_read_as_letters():
    def read(text):
        for wrong, right in languages.get("he").misread:
            text = re.sub(wrong, right, text)
        return text
    assert read("תשעייט") == 'תשע"ט' and read("התשמייא") == 'התשמ"א' and read("קי\\") == "קיץ"
    assert read("תשומת") == "תשומת" and read("עניים") == "עניים"


# ---------------------------------------------------------- already translated

def test_text_already_in_the_target_language_is_not_touched():
    """A form in two languages: its Hebrew half went through as it was but was
    set again, in another font, a little off its place."""
    hebrew = "המשרד פתוח בכל בוקר"

    def draw(d):
        d.text(40, 60, "The office is open every morning.")
        d.set_font("S", size=13)
        d.set_text_shaping(True, direction="rtl")
        d.text(220, 160, hebrew)
    data = _page(draw)
    res = translate_document(data, Pseudo(), src="en", tgt="he")

    def spots(b):
        return [(c.c, round(c.x), round(c.y), c.font) for c in pdf_read.read_chars(pdfium.PdfDocument(b)[0])
                if c and abs(c.y - (H - 160)) < 2 and c.c.strip()]
    assert spots(data) and spots(res.data) == spots(data)


# ---------------------------------------------------------------- signatures

def _signed(d):
    _letter(d)
    d.text(40, 180, "Signature:")
    d.image(_scribble(Image.new("RGB", (220, 80), "white")), 40, 190, w=110)


BOX = (45, 192, 140, 228)


class Eye(Pseudo):
    def __init__(self, yes: bool = True):
        super().__init__()
        self.seen, self.yes = [], yes
        self.eye = lambda pil: self.seen.append(pil.size) or self.yes


@pytest.mark.parametrize("scanned", [False, True])
def test_a_signature_is_kept_unless_asked(reader, scanned):
    reader["data"] = data = _page(_signed)
    data = _as_picture(data) if scanned else data
    kept = translate_document(data, Eye(), src="en", tgt="he", style=Style.chosen())
    assert _ink(kept.data, BOX) > 0.02
    gone = translate_document(data, Eye(), src="en", tgt="he", style=Style.chosen(signatures="remove"))
    assert _ink(gone.data, BOX) < 0.002 and "1 signature was removed" in gone.notes
    assert _ink(gone.data, (335, 25, 365, 55)) > 0.9


def test_what_is_no_signature_stays(reader):
    res = translate_document(_page(_signed), eye := Eye(False), src="en", tgt="he",
                             style=Style.chosen(signatures="remove"))
    assert eye.seen and _ink(res.data, BOX) > 0.02 and "no signature was found to remove" in res.notes


def test_without_a_model_the_word_beside_it_decides(reader):
    res = translate_document(_page(_signed), Pseudo(), src="en", tgt="he", style=Style.chosen(signatures="remove"))
    assert _ink(res.data, BOX) < 0.002


def test_a_signature_in_a_word_file_leaves_an_empty_picture_of_its_size():
    pic, out = io.BytesIO(), io.BytesIO()
    _scribble(Image.new("RGB", (220, 80), "white")).save(pic, "PNG")
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", "<w/>")
        z.writestr("word/media/image1.png", pic.getvalue())
    data, n = signatures.clean_office(out.getvalue(), lambda pil: True)
    im = Image.open(io.BytesIO(zipfile.ZipFile(io.BytesIO(data)).read("word/media/image1.png")))
    assert n == 1 and im.size == (220, 80) and im.convert("RGBA").getchannel("A").getextrema() == (0, 0)
    assert signatures.clean_office(out.getvalue(), lambda pil: False) == (out.getvalue(), 0)


def test_the_choice_is_one_of_two():
    with pytest.raises(ValueError, match="keep or remove"):
        Style.chosen(signatures="blur")
    assert Style.load(Style.chosen(signatures="remove").dump()).signatures == "remove"


def test_a_picture_behind_a_word_does_not_cut_it_in_two():
    """The edge of a signature's picture ran through "Director": "Direct", "or"."""
    def draw(d):
        d.image(_scribble(Image.new("RGB", (220, 80), "white")), 40, 190, w=74)
        d.text(40, 205, "Dana Example, Director")
    assert PdfDoc(_page(draw)).segments == ["Dana Example, Director"]


def test_a_reading_file_that_is_not_the_pinned_one_is_not_kept(tmp_path, monkeypatch):
    import urllib.request
    monkeypatch.setenv("MACALENDAR_OCR_DATA", str(tmp_path))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"something else"))
    said = []
    assert ocr.fetch(said.append) is False
    assert not list(tmp_path.iterdir()) and "pinned hash" in said[0]


def _wide(text: str) -> float:
    return sum(0.39 if c == "." else 0.66 if c == "1" else 0.78 for c in text) - 0.1


def test_a_pages_numbering_is_settled_as_a_whole():
    """"1.1." was read as "1." and a first "1." as "3": line by line, that one
    mistake made the whole page 3.1, 3.2, 3.3."""
    read = [({(3,): 0.83, (1,): 0.4}, "1."), ({(1,): 0.9}, "1.1."), ({(2,): 0.9}, "1.2."), ({(1, 3): 0.6}, "1.3."),
            ({(1, 4): 0.8}, "1.4."), ({(1, 4, 1): 0.7}, "1.4.1."), ({(5,): 0.8}, "1.5."), ({(2,): 0.9}, "2.")]
    got = scan._in_order([(seen, _wide(true)) for seen, true in read])
    assert got == [(1,), (1, 1), (1, 2), (1, 3), (1, 4), (1, 4, 1), (1, 5), (2,)]


def test_a_clear_number_is_not_overruled_by_the_order():
    """A form's second list starts at 1 again, and lists skip numbers."""
    read = [((n,), f"{n}.") for n in (1, 2, 4, 5, 1, 2)]
    assert scan._in_order([({n: 0.92}, _wide(t)) for n, t in read]) == [n for n, _ in read]


def _line(text: str, x0: float, y: float, size: float = 10, width: float | None = None) -> pdf_read.Line:
    """A line of type at (x0, y), Hebrew given as it is read."""
    rtl = languages.RTL.search(text)
    seen = scan._as_seen(text, bool(rtl)) if rtl else text
    step = (width or 0.5 * size * len(text)) / len(seen)
    return pdf_read.Line([pdf_read.Char(c, (x0 + i * step, y - 0.2 * size, x0 + (i + 1) * step, y + 0.6 * size), x0 + i * step, y,
                              size, "f", False, False, (0, 0, 0)) for i, c in enumerate(seen)])


def test_a_numbered_item_over_a_shorter_line_is_not_a_centred_title():
    item = [_line("3.7. Papers that show the change of the details", 50, 200, width=300),
            _line("such as a birth certificate and a passport", 90, 186, width=220)]
    title = [_line("The papers that show the change of the details", 50, 200, width=300),
             _line("such as a birth certificate and a passport", 90, 186, width=220)]
    for lines, want in ((item, "L"), (title, "C")):
        bk = pdf_read.Block(0, lines)
        pdf_read._describe(bk)
        assert bk.align == want


def test_the_last_choice_of_a_row_does_not_run_into_the_sentence_under_it():
    row = [_line("Company", 50, 200), _line("Society", 150, 200), _line("Partnership", 250, 200, width=60)]
    under = _line("Enter the kind of company here in full words", 50, 188, width=230)
    assert len(pdf_read.group_blocks([*row, under], 0)) == 4


def test_a_word_or_two_takes_the_size_of_the_page_and_a_heading_keeps_its_own():
    sizes = {1: 12.5, 2: 12.4, 3: 12.6, 4: 15.5, 5: 15.5, 6: 18.0}
    assert scan._even(sizes, {4}) == {1: 12.5, 2: 12.5, 3: 12.5, 4: 12.5, 5: 15.5, 6: 18.0}


def test_the_stop_of_a_number_stands_on_its_left_in_a_line_read_from_the_right():
    assert scan._as_seen("1.2.", True) == ".1.2"
    assert scan._as_seen("1.2.", False) == "1.2."


def test_a_name_under_a_signature_line_stays_under_it_and_a_title_in_the_middle():
    def draw(d):
        d.set_font("S", "B", 14)
        d.text(136, 40, "House Agreement")
        d.set_font("S", size=12)
        d.text(40, 80, "This is what the two sides agreed on, and they sign it here.")
        for x, who in ((40, "The owner"), (240, "The other side")):
            d.line(x, 200, x + 120, 200)
            d.text(x, 214, who)
    out = translate_document(_page(draw), Pseudo(), src="en", tgt="he").data
    page = pdfium.PdfDocument(out)[0]
    tp = page.get_textpage()
    boxes = [tp.get_rect(i) for i in range(tp.count_rects())]
    names = [b for b in boxes if b[3] < H - 198]
    assert names and all(38 <= b[0] and b[2] <= 162 or 238 <= b[0] and b[2] <= 362 for b in names)
    title = [b for b in boxes if b[1] > H - 48]
    assert abs(min(b[0] for b in title) + max(b[2] for b in title) - 391) < 10      # the middle of the text


def _word(text, x0, x1, sure, line=0):
    return ocr.Word(text, (x0, 100, x1, 120), sure, line, 118)


def _reads(monkeypatch, got):
    """The reader, asked again about one crop, says `got` (at the crop's own place)."""
    seen = []
    def read(crop, langs, dpi, one_line=False):
        seen.append(crop.size)
        return [ocr.Word(t, (x0, 4, x1, 24), sure, 0, 22) for t, x0, x1, sure in got]
    monkeypatch.setattr(ocr, "read", read)
    return seen


def test_a_doubtful_word_on_a_good_line_is_read_again_and_its_number_beside_it_kept(monkeypatch):
    """A paragraph's first word came out ")79" at 56%, a list number that broke
    the paragraph in two; read alone it was a word. The real number beside it
    ("3.5.1.") came back from the second look cut short, and keeps its first reading."""
    words = [_word("3.5.1.", 10, 60, 70), _word(")79", 70, 140, 56),
             *(_word(t, 150 + 60 * i, 200 + 60 * i, 95) for i, t in enumerate(("when", "consent", "was", "given")))]
    _reads(monkeypatch, [("1.", 4, 30, 80), ("When", 66, 134, 92)])
    scan._weak_words(Image.new("L", (500, 200), 255), words, ("eng",), 200)
    texts = [w.text for w in sorted(words, key=lambda w: w.box[0])]
    assert texts == ["3.5.1.", "When", "when", "consent", "was", "given"]


def test_a_doubtful_word_stays_when_the_second_look_is_no_surer(monkeypatch):
    words = [_word("qx", 10, 80, 40), *(_word(t, 100 + 60 * i, 150 + 60 * i, 95) for i, t in enumerate(("one", "two", "three")))]
    _reads(monkeypatch, [("ab", 4, 70, 45)])
    scan._weak_words(Image.new("L", (400, 200), 255), words, ("eng",), 200)
    assert sorted(w.text for w in words) == sorted(["qx", "one", "two", "three"])


def _scan_line(text, y, size=12.5, x0=72, width=367, font="scan"):
    ln = _line(text, x0, y, size, width)
    for c in ln.chars:
        c.font = font
    return ln


def test_two_full_lines_of_a_scanned_paragraph_stay_one_paragraph():
    """A scan's word boxes stop at the x-height, so two lines of one Hebrew
    paragraph at an ordinary pitch looked a line apart and were split."""
    first = "the first full line of a paragraph that runs to the edge"
    second = "and the second one goes on with it to the same far edge"
    assert len(pdf_read.group_blocks([_scan_line(first, 600), _scan_line(second, 576.5)], 0)) == 1
    # the same gap in a typed file, or under a short heading, is a real gap
    assert len(pdf_read.group_blocks([_scan_line(first, 600, font="f"), _scan_line(second, 576.5, font="f")], 0)) == 2
    assert len(pdf_read.group_blocks([_scan_line("A heading", 600, width=80), _scan_line(second, 576.5)], 0)) == 2


# ---------------------------------------------------------------- a picture sent on its own

def _png(data: bytes, dpi: int = 200, fmt: str = "PNG", **kw) -> bytes:
    pil = pdfium.PdfDocument(data)[0].render(scale=dpi / 72).to_pil().convert("RGB")
    buf = io.BytesIO()
    pil.save(buf, fmt, **kw)
    return buf.getvalue()


@pytest.mark.parametrize("fmt, name", [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp"), ("TIFF", "tiff"),
                                       ("BMP", "bmp"), ("GIF", "gif")])
def test_a_picture_is_known_by_its_bytes(fmt, name):
    from assistant.features.translate.detect import detect_format
    buf = io.BytesIO()
    Image.new("RGB", (20, 10), "white").save(buf, fmt)
    assert detect_format(buf.getvalue()) == name


def test_a_photo_from_a_phone_is_known_and_opened():
    pillow_heif = pytest.importorskip("pillow_heif")
    from assistant.features.translate.detect import detect_format
    from assistant.features.translate.formats import image
    buf = io.BytesIO()
    pillow_heif.from_pillow(Image.new("RGB", (64, 32), "white")).save(buf, quality=90)
    assert detect_format(buf.getvalue()) == "heic"
    assert [f.size for f in image.frames(buf.getvalue())] == [(64, 32)]


def test_a_picture_becomes_one_page_its_shape_and_upright():
    from assistant.features.translate.formats import image
    im = Image.new("RGBA", (300, 600), (0, 0, 0, 0))              # see-through: on white paper
    exif = Image.Exif()
    exif[0x0112] = 6                                               # shot turned: stands 600 wide
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", exif=exif)
    doc = pdfium.PdfDocument(image.to_pdf(buf.getvalue()))
    w, h = doc[0].get_size()
    assert len(doc) == 1 and w > h and abs(w / h - 2) < 0.01
    see = io.BytesIO()
    im.save(see, "PNG")
    page = pdfium.PdfDocument(image.to_pdf(see.getvalue()))[0].render(scale=0.5).to_pil().convert("L")
    assert np.array(page).min() > 250                              # white, not black


def test_a_small_picture_is_laid_bigger_for_the_reader_and_a_big_one_keeps_its_pixels():
    from assistant.features.translate.formats import image
    assert image.dpi((800, 600)) == image.LEAST_DPI                # read at three times its size
    assert image.dpi((4032, 3024)) == image.MOST_DPI               # a phone photo as it is
    assert image.LEAST_DPI < image.dpi((2200, 1700)) < image.MOST_DPI


def test_a_tiff_of_several_pages_is_several_pages_and_comes_back_so():
    from assistant.features.translate.formats import image
    buf = io.BytesIO()
    a, b = Image.new("RGB", (200, 100), "white"), Image.new("RGB", (200, 100), "black")
    a.save(buf, "TIFF", save_all=True, append_images=[b])
    pages = image.to_pdf(buf.getvalue())
    assert len(pdfium.PdfDocument(pages)) == 2
    back = Image.open(io.BytesIO(image.from_pdf(pages, "tiff", like=buf.getvalue())))
    assert back.n_frames == 2 and back.size == (200, 100)


def test_pages_come_back_as_one_picture_one_under_the_other():
    from assistant.features.translate.formats import image
    two = io.BytesIO()
    d = fpdf.FPDF(unit="pt", format=(W, H))
    d.add_page()
    d.add_page()
    two.write(bytes(d.output()))
    sheet = Image.open(io.BytesIO(image.from_pdf(two.getvalue(), "jpg")))
    k = image.OUT_DPI / 72
    assert sheet.format == "JPEG" and abs(sheet.width - W * k) <= 1 and abs(sheet.height - 2 * H * k) <= 2


def test_a_broken_picture_says_so():
    from assistant.features.translate.errors import JobError
    from assistant.features.translate.formats import image
    with pytest.raises(JobError, match="cannot be opened"):
        image.to_pdf(b"\x89PNG\r\n\x1a\n" + b"\0" * 40)


def test_what_each_kind_can_come_back_as():
    from assistant.features.translate.convert import allowed_outputs
    assert set(allowed_outputs("png")) == {"same", "pdf", "txt", "png", "jpg"}
    assert "docx" not in allowed_outputs("heic")                   # a page is not a Word file
    for kind in ("pdf", "docx", "pptx", "xlsx", "txt", "doc"):
        assert {"png", "jpg"} <= set(allowed_outputs(kind))


class _Cfg:
    class translate:
        soffice = "soffice"
        batch = 4
        pause_file = ""
        languages = ["en", "he"]


@pytest.mark.parametrize("out, fmt", [("same", "PNG"), ("jpg", "JPEG"), ("pdf", None), ("txt", None)])
def test_a_picture_is_translated_and_comes_back_the_size_it_was_sent(reader, tmp_path, out, fmt):
    from assistant.features.translate import jobs
    reader["data"] = _page(_letter)
    sent = _png(reader["data"])
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("photo.png", sent, "png", out, "en", "he")
    jobs.run_job(store, jid, Pseudo(), _Cfg)
    j = store.get(jid)
    assert j["status"] == "done", j["error"]
    got = store.result_path(jid).read_bytes()
    if fmt:
        back = Image.open(io.BytesIO(got))
        assert back.format == fmt and back.size == Image.open(io.BytesIO(sent)).size
        before = np.array(Image.open(io.BytesIO(sent)).convert("L"))
        assert (np.abs(np.array(back.convert("L")).astype(int) - before) > 60).mean() > 0.002   # it changed
    elif out == "pdf":
        assert got.startswith(b"%PDF") and LATIN.search(_text(got)) is None
    else:
        assert got.decode().strip() and LATIN.search(got.decode()) is None


def test_a_photo_that_cannot_be_saved_as_itself_comes_back_as_png(reader, tmp_path):
    from assistant.features.translate import jobs
    reader["data"] = _page(_letter)
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("photo.gif", _png(reader["data"], fmt="GIF"), "gif", "same", "en", "he")
    jobs.run_job(store, jid, Pseudo(), _Cfg)
    j = store.get(jid)
    assert j["status"] == "done" and j["result_ext"] == "png", j["error"]


def test_a_dark_screen_is_read_as_a_light_one():
    im = np.full((40, 40, 3), 20, np.uint8)
    im[10:14, 10:30] = 240
    assert scan._light(im)[0, 0] > 200 and scan._light(im)[12, 20] < 40
    assert (scan._light(255 - im) == scan._light(im)).all()


def test_a_forms_labels_are_one_size():
    sizes = {1: 10.0, 2: 12.0, 3: 12.0, 4: 11.0, 5: 18.0}
    ends = {k: (70, 100 + 9 * k) for k in sizes}
    got = scan._even(sizes, {1, 2, 3, 4, 5}, ends)
    assert len({got[k] for k in (1, 2, 3, 4)}) == 1 and got[5] == 18.0


def test_a_line_read_with_doubt_is_tried_smaller_and_lands_in_its_place(monkeypatch):
    """A button's two words read at 60% as they stand and at 92% a little smaller."""
    def read(image, codes, dpi=300, one_line=False, only=""):
        small = image.width < 100
        k = image.width / 120
        return [ocr.Word("משרד", (10 * k, 8 * k, 110 * k, 28 * k), 92 if small else 60, 0, 28 * k,
                         [(c, (10 * k, 8 * k, 110 * k, 28 * k)) for c in "משרד"])]
    monkeypatch.setattr(ocr, "read", read)
    got = scan._alone(Image.new("L", (400, 300), 255), (200, 100, 300, 120), ("heb", "eng"), 300, 7)
    assert [w.sure for w in got] == [92] and got[0].line == 7
    assert [round(v) for v in got[0].box] == [200, 100, 300, 120] and round(got[0].base) == 120


def test_a_letter_half_out_of_its_box_is_erased_whole_and_what_stands_apart_stays():
    im = np.full((200, 400, 3), 255, np.uint8)
    for x in (100, 125, 160):                                        # three letters, the last to 180
        im[80:84, x:x + 20] = im[80:110, x:x + 3] = 0
    im[80:110, 200:206] = 0                                          # a mark beside it
    page = scan.Scan(scan._jpeg(im), 1.0, 400, 200, [], [], 0, ("eng",))
    out = np.array(Image.open(io.BytesIO(scan.erase(page, [(100, 90, 168, 120)]))).convert("L"))
    assert out[78:112, 98:184].min() > 200 and out[85:105, 201:205].max() < 90


@pytest.mark.parametrize("above, below, said", [(4, 4, "$60,000"), (0, 0, "560,000"), (4, 0, "560,000"), (12, 12, "560,000")])
def test_a_dollar_sign_read_as_a_five_is_put_right_by_its_bar(above, below, said):
    """"$60,000" came out "560,000". Only a stroke a little above AND below the digits is the sign's own bar."""
    import numpy as np
    grey = np.full((80, 200), 250, dtype="uint8")
    letters = [(c, (20 + 12 * i, 20, 30 + 12 * i, 50)) for i, c in enumerate("560,000")]
    grey[20:50, 20:30] = 30
    grey[20 - above:50 + below, 24:26] = 30
    word = ocr.Word("560,000", (20, 20, 104, 50), 90, 0, 50, letters)
    scan._dollars(grey, [word])
    assert word.text == said
