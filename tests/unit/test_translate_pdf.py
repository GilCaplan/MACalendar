"""PDF through the Translate chain, without a model: the page stays the page,
the text is replaced in its own box, Hebrew sits on the right and reads right
to left. Fixtures are drawn here with fpdf2 from invented text."""
from __future__ import annotations

import re

import pytest

pdfium = pytest.importorskip("pypdfium2")
pytest.importorskip("pikepdf")
fpdf = pytest.importorskip("fpdf")

from assistant.features.translate.chain import translate_document  # noqa: E402
from assistant.features.translate.detect import detect_format  # noqa: E402
from assistant.features.translate.formats.pdf import _font_path  # noqa: E402
from assistant.features.translate.languages import RTL as HEBREW  # noqa: E402
from assistant.features.translate.translators import Pseudo  # noqa: E402

LATIN = re.compile("[A-Za-z]")

if not _font_path("sans", ""):
    pytest.skip("no Liberation fonts on this machine", allow_module_level=True)

W, H = 400, 300
PARA = (40, 120, 220)       # x, top, width of the paragraph block


def make_pdf() -> bytes:
    pdf = fpdf.FPDF(unit="pt", format=(W, H))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.add_font("S", "", _font_path("sans", ""))
    pdf.add_font("S", "B", _font_path("sans", "B"))
    pdf.set_fill_color(255, 230, 150)                     # a coloured band behind the title
    pdf.rect(30, 30, 340, 50, style="F")
    pdf.set_font("S", "B", 20)
    pdf.set_xy(40, 40)
    pdf.cell(300, 24, "Weekly plan")
    pdf.set_font("S", "", 11)
    pdf.set_xy(PARA[0], PARA[1])
    pdf.multi_cell(PARA[2], 14, "The team meets on Tuesday at 10:30 in room 4 to review "
                   "the budget and agree on the next steps for the launch.", align="L")
    pdf.set_draw_color(0, 0, 255)
    pdf.line(40, 260, 360, 260)                            # a rule near the bottom
    return bytes(pdf.output())


def chars(data: bytes, page=0):
    tp = pdfium.PdfDocument(data)[page].get_textpage()
    return [(tp.get_text_range(i, 1), tp.get_charbox(i)) for i in range(tp.count_chars())]


def pixel(data: bytes, x: float, y_top: float):
    img = pdfium.PdfDocument(data)[0].render(scale=1).to_pil().convert("RGB")
    return img.getpixel((int(x), int(y_top)))


def test_pdf_to_hebrew_keeps_the_page_and_moves_text_right():
    src = make_pdf()
    assert detect_format(src) == "pdf"
    res = translate_document(src, Pseudo(), src="en", tgt="he")
    assert res.flagged == [] and res.notes == [], (res.flagged, res.notes)
    assert res.segments == 2
    out = res.data
    assert len(pdfium.PdfDocument(out)) == 1
    text = "".join(c for c, _ in chars(out))
    assert len(HEBREW.findall(text)) > 50
    assert not LATIN.search(text)                         # no English left anywhere
    assert "10:30" in text.replace("\r\n", "") or "10" in text
    # drawings untouched: the band is still yellow, the rule still blue
    assert pixel(out, 360, 75) == pixel(src, 360, 75) == (255, 230, 150)
    assert pixel(out, 200, 260)[2] > 200
    # the paragraph's Hebrew keeps the margin the English kept, on the other
    # side: it ends where the heading ends, not where its English lines happened
    # to (that drew it as a narrow column standing mid-page under the heading)
    src_para = [b for c, b in chars(src) if c.strip() and H - b[3] > PARA[1] - 5]
    para = [b for c, b in chars(out) if c.strip() and H - b[3] > PARA[1] - 5]
    head = [b for c, b in chars(out) if c.strip() and H - b[3] < PARA[1] - 5 and H - b[3] > 20]
    right, left = max(b[2] for b in para), min(b[0] for b in para)
    assert abs(right - max(b[2] for b in head)) < 4, (left, right)
    assert abs(right - (W - min(b[0] for b in src_para))) < 4         # the mirror of its left margin
    assert left >= PARA[0] - 3
    assert min(H - b[3] for b in para) >= PARA[1] - 4     # did not climb above its box


def test_pdf_back_to_english_reads_a_hebrew_pdf():
    he = translate_document(make_pdf(), Pseudo(), src="en", tgt="he").data
    res = translate_document(he, Pseudo(), src="he", tgt="en")
    text = "".join(c for c, _ in chars(res.data))
    assert len(LATIN.findall(text)) > 50 and not HEBREW.search(text)
    assert res.notes == []


def test_pdf_without_text_layer_is_reported_not_guessed():
    pdf = fpdf.FPDF(unit="pt", format=(W, H))
    pdf.add_page()
    pdf.rect(10, 10, 50, 50, style="F")
    res = translate_document(bytes(pdf.output()), Pseudo(), src="en", tgt="he")
    assert res.segments == 0
    assert any("no text layer" in n for n in res.notes)


@pytest.mark.skipif(not __import__("shutil").which("soffice"), reason="LibreOffice not installed")
@pytest.mark.parametrize("direction", ["en-he", "he-en"])
def test_pdf_made_by_libreoffice_round_trips(tmp_path, direction):
    """A PDF from a real producer (LibreOffice, from a Word file) — English, or
    Hebrew right to left — comes out in the other language with nothing left over."""
    import subprocess

    from tests.unit.test_translate_core import SAMPLE, make_docx
    doc = make_docx(SAMPLE)
    if direction == "he-en":
        doc = translate_document(doc, Pseudo(), src="en", tgt="he").data
    (tmp_path / "in.docx").write_bytes(doc)
    subprocess.run(["soffice", "--headless", f"-env:UserInstallation=file://{tmp_path}/lo",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "in.docx")],
                   check=True, capture_output=True, timeout=120)
    src, tgt = direction.split("-")
    res = translate_document((tmp_path / "in.pdf").read_bytes(), Pseudo(), src=src, tgt=tgt)
    assert res.segments >= 4 and res.notes == [], res.notes
    text = "".join(c for c, _ in chars(res.data))
    wrong = LATIN if tgt == "he" else HEBREW
    assert len(wrong.findall(text)) <= 2, text      # nothing of the source left


# ---------------------------------------------------------------- QA phase 1 regressions

def _raw_pdf(content: bytes, mediabox=(0, 0, 400, 300), rotate=0, cropbox=None) -> bytes:
    """A one-page PDF with a hand-written content stream (Helvetica)."""
    import io

    import pikepdf
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                              BaseFont=pikepdf.Name.Helvetica)
    page = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=list(mediabox),
                              Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                              Contents=pdf.make_stream(content))
    if rotate:
        page.Rotate = rotate
    if cropbox:
        page.CropBox = list(cropbox)
    pdf.pages.append(pikepdf.Page(page))
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def test_an_indented_line_leaves_nothing_behind():
    """A plain-text page is drawn line by line, the indent's spaces included:
    the command starts far left of the first letter, and "Most recently
    updated" stayed under its own translation."""
    pdf = _raw_pdf(b"BT /F1 10 Tf 40 250 Td (Release date: today) Tj "
                   b"0 -60 Td (                     Most recently updated) Tj "
                   b"0 -60 Td (          \225 You pay a fee) Tj ET")
    from assistant.features.translate.formats import open_document
    doc = open_document("pdf", pdf)
    out = doc.rebuild(["בדיקה"] * len(doc.segments), "he")
    assert not doc.notes
    text = pdfium.PdfDocument(out)[0].get_textpage().get_text_range()
    assert not re.search("[A-Za-z]", text), text


def test_a_block_narrower_than_a_letter_never_fails_the_document():
    """QA C3: one block too narrow to wrap ('Not enough horizontal space')
    failed 9 of 16 real PDFs. A lone letter is left as it is; nothing crashes."""
    content = (b"BT /F1 11 Tf 40 250 Td (A sentence that is long enough to translate here.) Tj ET "
               b"BT /F1 11 Tf 380 200 Td (x) Tj ET "
               b"BT /F1 11 Tf 40 150 Td (Another full sentence of words.) Tj ET")
    res = translate_document(_raw_pdf(content), Pseudo(), src="en", tgt="he")
    assert res.segments == 2
    text = "".join(c for c, _ in chars(res.data))
    assert "x" in text                                   # the lone letter is still there


def test_text_drawn_at_1_tf_with_a_scaled_matrix_keeps_its_size():
    """QA C4: '1 Tf' plus a 12x text matrix read as 1 pt, so every word was its
    own block and the translation was drawn at 1 pt."""
    content = (b"BT /F1 1 Tf 12 0 0 12 40 250 Tm (The quick brown fox jumps over the dog.) Tj "
               b"0 -1.2 Td (It keeps running across the wide field.) Tj ET")
    from assistant.features.translate.formats.pdf import PdfDoc
    doc = PdfDoc(_raw_pdf(content))
    assert len(doc.segments) == 1 and 10 < doc.blocks[0].size < 14


def test_a_number_drawn_with_its_label_survives():
    """QA C5: 'Total amount due      1,234.56' as ONE text operator lost the
    number with the label."""
    content = b"BT /F1 11 Tf 40 250 Td (Total amount due                                  1,234.56) Tj ET"
    res = translate_document(_raw_pdf(content), Pseudo(), src="en", tgt="he")
    text = "".join(c for c, _ in chars(res.data))
    assert "1,234.56" in text.replace("\r\n", "")


@pytest.mark.parametrize("kind", ["rotate", "crop"])
def test_rotated_and_cropped_pages_get_the_translation_in_place(kind):
    """QA C7: /Rotate and a CropBox offset put the overlay in the wrong place."""
    content = b"BT /F1 14 Tf 120 220 Td (Weekly planning meeting notes) Tj ET"
    kw = {"rotate": 90} if kind == "rotate" else {"mediabox": (0, 0, 400, 300), "cropbox": (50, 50, 400, 300)}
    src = _raw_pdf(content, **kw)
    res = translate_document(src, Pseudo(), src="en", tgt="he")
    a = [b for c, b in chars(src) if c.strip()]
    b = [b for c, b in chars(res.data) if c.strip()]
    assert b, "nothing drawn"
    # same band of the page, in pdfium's own page coordinates
    assert abs(max(x[3] for x in a) - max(x[3] for x in b)) < 6       # its top; it may wrap below
    assert abs(max(x[2] for x in a) - max(x[2] for x in b)) < 25


def test_two_pages_rendering_at_once_do_not_crash(tmp_path):
    """QA C2: two pdfium calls at once (source and result page together)
    corrupted the heap and killed the API."""
    import threading

    from assistant.features.translate.convert import render_page
    p = tmp_path / "x.pdf"
    p.write_bytes(make_pdf())
    errors = []

    def work():
        try:
            for _ in range(15):
                render_page(p, 0, 300)
        except Exception as e:                       # noqa: BLE001
            errors.append(e)
    ts = [threading.Thread(target=work) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errors == []


def test_a_mac_without_liberation_fonts_still_writes(monkeypatch, tmp_path):
    """QA C9: only Liberation was looked for, so every PDF job failed on a Mac."""
    import shutil

    from assistant.features.translate.formats import pdf as pdfmod
    dejavu = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if not __import__("os").path.exists(dejavu):
        pytest.skip("no DejaVu to stand in")
    only = tmp_path / "fonts"
    only.mkdir()
    shutil.copy(dejavu, only / "DejaVuSans.ttf")
    monkeypatch.setattr(pdfmod, "FONT_DIRS", [str(only)])
    assert pdfmod._font_path("serif", "B") == str(only / "DejaVuSans.ttf")
    res = translate_document(make_pdf(), Pseudo(), src="en", tgt="he")
    assert len(HEBREW.findall("".join(c for c, _ in chars(res.data)))) > 30


def test_section_numbers_hang_and_keep_their_depth_when_text_changes_sides():
    """A procedure's "1.4.1." went into the sentence, flush with the margin,
    and its levels all looked alike. Now the number stands in a column of its
    own, as far in from the reading edge as it was (mirrored), and the text
    hangs beside it."""
    pdf = fpdf.FPDF(unit="pt", format=(W, H))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.add_font("S", "", _font_path("sans", ""))
    pdf.set_font("S", "", 11)
    rows = [(40, 70, "1.1.", "The office opens at nine on every working day."),
            (62, 98, "1.1.1.", "Bring the old card and a recent photograph."),
            (40, 70, "1.2.", "Pay the fee at the front desk before noon.")]
    for i, (xn, xt, n, text) in enumerate(rows):
        pdf.set_xy(xn, 60 + 20 * i)
        pdf.cell(24, 14, n)
        pdf.set_xy(xt, 60 + 20 * i)
        pdf.cell(280, 14, text)
    out = translate_document(bytes(pdf.output()), Pseudo(), src="en", tgt="he").data
    lines: dict[float, list] = {}
    for c, box in chars(out):
        if c.strip():
            mid = (box[1] + box[3]) / 2
            lines.setdefault(next((k for k in lines if abs(k - mid) < 4), mid), []).append((c, box))
    got = []
    for ln in sorted(lines.values(), key=lambda cs: -cs[0][1][1]):
        digits = [b for c, b in ln if c.isdigit()]
        words = [b for c, b in ln if HEBREW.match(c)]
        if digits and words:
            got.append((max(b[2] for b in digits), min(b[0] for b in digits), max(b[2] for b in words)))
    assert len(got) == 3, got
    (r1, l1, t1), (r2, l2, t2), (r3, l3, t3) = got
    assert abs(r1 - r3) < 1.5                          # one level, one column
    assert 12 < r1 - r2 < 32                           # the sub-item stays ~22pt deeper
    for r, left, t in got:                             # the words hang beside the number
        assert t < left - 2


def _drawn(draw) -> bytes:
    pdf = fpdf.FPDF(unit="pt", format=(W, H))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.add_font("S", "", _font_path("sans", ""))
    pdf.set_font("S", "", 11)
    draw(pdf)
    return bytes(translate_document(bytes(pdf.output()), Pseudo(), src="en", tgt="he").data)


def test_a_coloured_word_keeps_its_colour():
    def page(pdf):
        pdf.text(40, 60, "The meeting is")
        pdf.set_text_color(200, 0, 0)
        pdf.text(116, 60, "tomorrow morning")
        pdf.set_text_color(0)
        pdf.text(206, 60, "in the large room")
    img = pdfium.PdfDocument(_drawn(page))[0].render(scale=2).to_pil().convert("RGB")
    seen = [img.getpixel((x, y)) for x in range(img.width) for y in range(img.height)]
    red, black = (sum(1 for p in seen if test(p)) for test in (lambda p: p[0] > 150 and p[1] < 60, lambda p: max(p) < 60))
    assert red > 30 and black > red


def test_a_flag_emoji_is_not_read_as_a_colour():
    """A flag is spelled with the same invisible signs that carry a word's colour."""
    from assistant.features.translate.formats.pdf import PdfDoc
    doc = PdfDoc(make_pdf())
    flag = "\U0001F3F4\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F"
    assert doc.rebuild([f"שלום {flag}"] * len(doc.segments), "he", src="en").startswith(b"%PDF")


def test_a_label_before_a_line_to_fill_in_stays_off_the_line():
    def page(pdf):
        pdf.text(40, 60, "Full name")
        pdf.line(100, 62, 360, 62)
    ink = [b for c, b in chars(_drawn(page)) if HEBREW.match(c)]
    assert ink and max(b[2] for b in ink) < 104


def test_a_line_that_stays_one_line_pushes_nothing_down():
    """A list's last rows drifted out of their cards, a point or two a row."""
    def page(pdf):
        for i in range(9):
            pdf.text(40, 40 + 24 * i, "Second quarter")
    tops = sorted({round(b[3]) for c, b in chars(_drawn(page)) if HEBREW.match(c)}, reverse=True)
    assert abs((tops[0] - tops[-1]) - 8 * 24) < 5


def test_a_column_goes_on_below_a_break():
    """Four lines side by side, far under the rest, were read across as one paragraph."""
    from assistant.features.translate.formats import pdf as reader

    def page(pdf):
        for i in list(range(6)) + list(range(15, 19)):
            pdf.text(40, 30 + 12 * i, "the left column goes on here")
            pdf.text(205, 30 + 12 * i, "and the right one beside it")
        for i in range(6, 15):
            pdf.text(40, 36 + 12 * i, "the left column alone")
    pdf = fpdf.FPDF(unit="pt", format=(W, H))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.add_font("S", "", _font_path("sans", ""))
    pdf.set_font("S", "", 11)
    page(pdf)
    got = reader.group_lines([c for c in reader.read_chars(pdfium.PdfDocument(bytes(pdf.output()))[0]) if c])
    assert not [ln for ln in got if ln.box[0] < 100 and ln.box[2] > 220]


def test_a_columns_cells_come_out_in_like_sizes():
    """Each cell was made to fit alone: one at two thirds the size of the one above it."""
    from types import SimpleNamespace as Fake

    from assistant.features.translate.formats.pdf import PdfDoc

    def cell(x0, size, lines=1):
        return {"bk": Fake(box=(x0, 0, 90, 10), lines=[0] * lines, style="", size=11.0), "size": size, "want": 11.0}
    column, other, long = [cell(20, z) for z in (11.0, 8.2, 11.0, 9.5)], cell(300, 11.0), cell(20, 11.0, lines=3)
    other["bk"].box = (300, 0, 400, 10)
    PdfDoc._alike([*column, other, long])
    got = [p["size"] for p in column]
    assert max(got) <= 1.11 * min(got) and min(got) == 8.2
    assert other["size"] == long["size"] == 11.0
