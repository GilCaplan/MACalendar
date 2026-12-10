"""PDF through the Translate chain, without a model: the page stays the page,
the text is replaced in its own box, Hebrew sits on the right and reads right
to left. Fixtures are drawn here with fpdf2 from invented text."""
from __future__ import annotations

import pytest

pdfium = pytest.importorskip("pypdfium2")
pytest.importorskip("pikepdf")
fpdf = pytest.importorskip("fpdf")

from assistant.features.translate.chain import translate_document  # noqa: E402
from assistant.features.translate.detect import HEBREW, LATIN, detect_format  # noqa: E402
from assistant.features.translate.formats.pdf import _font_path  # noqa: E402
from assistant.features.translate.translators import Pseudo  # noqa: E402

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
    # the paragraph's Hebrew hugs the right edge of its box and stays inside it
    # (the block is where the source text actually was: its longest line's end,
    # not the width the source program wrapped at)
    src_para = [b for c, b in chars(src) if c.strip() and H - b[3] > PARA[1] - 5]
    src_right = max(b[2] for b in src_para)
    para = [b for c, b in chars(out) if c.strip() and H - b[3] > PARA[1] - 5]
    right, left = max(b[2] for b in para), min(b[0] for b in para)
    assert abs(right - src_right) < 4, (left, right, src_right)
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
