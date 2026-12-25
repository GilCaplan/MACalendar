"""PowerPoint and Excel through the Translate chain, without a model.

The fixtures are built here with python-pptx / openpyxl from invented text."""
from __future__ import annotations

import io
import re
import shutil
import subprocess

import pytest

pptx = pytest.importorskip("pptx")
openpyxl = pytest.importorskip("openpyxl")

from pptx.util import Emu, Inches, Pt  # noqa: E402

from assistant.features.translate.chain import translate_document  # noqa: E402
from assistant.features.translate.detect import detect_format  # noqa: E402
from assistant.features.translate.languages import identify  # noqa: E402
from assistant.features.translate.translators import Identity, Pseudo  # noqa: E402

BOX = (Inches(1), Inches(2), Inches(4), Inches(1.5))


def make_pptx() -> bytes:
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])          # title only
    s.shapes.title.text = "Quarterly plan"
    tb = s.shapes.add_textbox(*BOX)
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r1 = p.add_run()
    r1.text = "Ship the "
    r2 = p.add_run()
    r2.text = "new tab"
    r2.font.bold = True
    r3 = p.add_run()
    r3.text = " by March 3"
    p2 = tf.add_paragraph()
    r4 = p2.add_run()
    r4.text = "See the report"
    r4.hyperlink.address = "https://example.org/report"
    p2.add_line_break()
    r5 = p2.add_run()
    r5.text = "second line"
    rows = s.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
    rows.cell(0, 0).text = "Owner"
    rows.cell(0, 1).text = "Due"
    rows.cell(1, 0).text = "Dana"
    rows.cell(1, 1).text = "2026"
    s.notes_slide.notes_text_frame.text = "Say hello first"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def texts(data: bytes) -> list[list[str]]:
    prs = pptx.Presentation(io.BytesIO(data))
    out = []
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                out.append([p.text for p in sh.text_frame.paragraphs])
            if sh.has_table:
                out.append([c.text for row in sh.table.rows for c in row.cells])
        out.append([slide.notes_slide.notes_text_frame.text])
    return out


def test_pptx_identity_round_trip():
    src = make_pptx()
    assert detect_format(src) == "pptx"
    res = translate_document(src, Identity(), src="en", tgt="en")
    assert res.flagged == []
    assert texts(res.data) == texts(src)
    prs = pptx.Presentation(io.BytesIO(res.data))
    box = [sh for sh in prs.slides[0].shapes if sh.has_text_frame and "Ship" in sh.text_frame.text][0]
    runs = box.text_frame.paragraphs[0].runs
    assert [(r.text, r.font.bold) for r in runs] == [("Ship the ", None), ("new tab", True), (" by March 3", None)]
    link = box.text_frame.paragraphs[1].runs[0]
    assert link.hyperlink.address == "https://example.org/report"


def test_pptx_to_hebrew_mirrors_alignment_and_keeps_boxes():
    src = make_pptx()
    res = translate_document(src, Pseudo(), src="en", tgt="he")
    assert res.flagged == [] and res.segments == 7     # title, 2 box lines, 3 cells, notes
    prs_in = pptx.Presentation(io.BytesIO(src))
    prs = pptx.Presentation(io.BytesIO(res.data))
    for a, b in zip(prs_in.slides[0].shapes, prs.slides[0].shapes):
        assert (a.left, a.top, a.width, a.height) == (b.left, b.top, b.width, b.height)
    box = [sh for sh in prs.slides[0].shapes if sh.has_text_frame and sh.left == BOX[0]][0]
    for p in box.text_frame.paragraphs:
        ppr = p._p.pPr
        assert ppr.get("rtl") == "1" and ppr.get("algn") == "r"
    assert "<a:br" in box.text_frame._txBody.xml                    # the line break survived
    assert "3" in box.text_frame.paragraphs[0].text
    assert box.text_frame.paragraphs[1].runs[0].hyperlink.address == "https://example.org/report"
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    grows = box.text_frame._txBody.bodyPr                       # grew itself: growing down overlaps
    assert grows.find(a + "spAutoFit") is None                  # the box below, so it shrinks instead
    assert 50000 <= int(grows.find(a + "normAutofit").get("fontScale")) < 100000
    title = prs.slides[0].shapes.title.text_frame._txBody.bodyPr                # a fixed box: asked to shrink
    fit = title.find(a + "normAutofit")
    assert fit is not None and 50000 <= int(fit.get("fontScale")) < 100000
    assert identify(prs.slides[0].notes_slide.notes_text_frame.text) == "he"
    assert texts(res.data)[2][3] == "2026"                          # a number cell untouched


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_rendered_hebrew_slide_text_sits_on_the_right_of_its_box(tmp_path):
    pdfium = pytest.importorskip("pypdfium2")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])                  # blank
    tb = s.shapes.add_textbox(*BOX)
    tb.text_frame.text = "Short line"
    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    buf = io.BytesIO()
    prs.save(buf)
    he = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").data
    (tmp_path / "he.pptx").write_bytes(he)
    subprocess.run(["soffice", "--headless", f"-env:UserInstallation=file://{tmp_path}/lo",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "he.pptx")],
                   check=True, capture_output=True, timeout=120)
    page = pdfium.PdfDocument(str(tmp_path / "he.pdf"))[0]
    scale = page.get_width() / Emu(prs.slide_width).pt
    tp = page.get_textpage()
    boxes = [tp.get_charbox(i) for i in range(tp.count_chars()) if tp.get_text_range(i, 1).strip()]
    box_left = Emu(BOX[0]).pt * scale
    box_right = Emu(BOX[0] + BOX[2]).pt * scale
    inset = 0.1 * 72 * scale                                        # default text inset 0.1"
    right = max(b[2] for b in boxes)
    left = min(b[0] for b in boxes)
    assert abs((box_right - inset) - right) < 6, (left, right, box_left, box_right)
    assert left > box_left + inset + 20


def make_xlsx() -> bytes:
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws["A1"] = "Item"
    ws["B1"] = "Cost"
    ws["A2"] = "Office chairs"
    ws["B2"] = 1200
    ws["A3"] = "Total"
    ws["B3"] = "=SUM(B2:B2)"
    ws["A4"] = CellRichText(["Note: ", TextBlock(InlineFont(b=True), "approved"), " today"])
    ws["A5"] = "Item"                                               # repeated string
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_translates_text_cells_only():
    src = make_xlsx()
    assert detect_format(src) == "xlsx"
    same = openpyxl.load_workbook(io.BytesIO(translate_document(src, Identity(), src="en", tgt="en").data),
                                  rich_text=True)["Budget"]
    assert str(same["A4"].value) == "Note: approved today"
    res = translate_document(src, Pseudo(), src="en", tgt="he")
    assert res.flagged == []
    ws = openpyxl.load_workbook(io.BytesIO(res.data), rich_text=True)["Budget"]
    assert ws["B2"].value == 1200 and ws["B3"].value == "=SUM(B2:B2)"
    for ref in ("A1", "A2", "A3", "A5"):
        assert identify(str(ws[ref].value)) == "he"
    assert ws["A1"].value == ws["A5"].value
    rich = ws["A4"].value
    assert any(getattr(b, "font", None) is not None and b.font.b for b in rich)   # bold kept



def test_an_inherited_centre_stays_centred_and_footers_on_layouts_translate():
    """QA C11: a title inheriting 'ctr' from its layout came out right-aligned
    (a missing algn was read as left and mirrored). QA C12: text that is not a
    placeholder on a layout (a footer on every slide) stayed English."""
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])          # title slide: centred title
    s.shapes.title.text = "Annual review"
    layout = prs.slide_layouts[0]
    scratch = prs.slides.add_slide(prs.slide_layouts[6])     # build the box, then move it
    tb = scratch.shapes.add_textbox(Inches(0.5), Inches(7), Inches(4), Inches(0.4))
    tb.text_frame.text = "Shared footer line"
    layout.shapes._spTree.append(tb._element)
    buf = io.BytesIO()
    prs.save(buf)
    res = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he")
    out = pptx.Presentation(io.BytesIO(res.data))
    title_p = out.slides[0].shapes.title.text_frame.paragraphs[0]._p
    assert title_p.pPr.get("algn") in (None, "ctr")
    foot = [sh for sh in out.slide_layouts[0].shapes if sh.has_text_frame and not sh.is_placeholder]
    assert foot and identify(foot[0].text_frame.text) == "he"
    # the layout's own placeholder prompts are left alone
    ph = [sh for sh in out.slide_layouts[0].placeholders]
    assert all(identify(sh.text_frame.text) != "he" for sh in ph if sh.has_text_frame)


def test_a_translated_table_header_renames_its_column_and_formulas_follow():
    """QA C13: the header cell was translated but the table's column name was
    not, so Excel would drop the table and structured references broke."""
    from openpyxl.worksheet.table import Table
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Year", "Amount"])
    ws.append([2025, 10])
    ws.append([2026, 20])
    ws.add_table(Table(displayName="Sales", ref="A1:B3"))
    ws["D1"] = "=SUM(Sales[Amount])"
    buf = io.BytesIO()
    wb.save(buf)
    res = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he")
    out = openpyxl.load_workbook(io.BytesIO(res.data))
    ws2 = out.active
    table = ws2.tables["Sales"]
    names = [c.name for c in table.tableColumns]
    assert names == [ws2["A1"].value, ws2["B1"].value] and identify(names[1]) == "he"
    assert ws2["D1"].value == f"=SUM(Sales[{names[1]}])"


def _office(data: bytes, part: str) -> str:
    import zipfile
    return zipfile.ZipFile(io.BytesIO(data)).read(part).decode()


def test_word_gets_the_fonts_and_hebrew_takes_the_size_that_was_seen():
    """Word sizes Hebrew by szCs alone: a heading style with only `sz` drew its
    Hebrew at 10 pt, not bold."""
    import zipfile

    from assistant.features.translate.style import Style
    from tests.unit.test_translate_core import NS, make_docx, r
    styles = (f'<w:styles {NS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:asciiTheme="minorHAnsi" '
              'w:hAnsiTheme="minorHAnsi" w:cstheme="minorBidi"/><w:sz w:val="22"/><w:szCs w:val="20"/></w:rPr>'
              '</w:rPrDefault></w:docDefaults><w:style w:type="paragraph" w:styleId="Heading1"><w:rPr><w:b/>'
              '<w:sz w:val="32"/></w:rPr></w:style></w:styles>')
    buf = io.BytesIO(make_docx("<w:p>" + r("A heading") + r("\uf0b7", '<w:rFonts w:ascii="Symbol"/>') + "</w:p>"))
    with zipfile.ZipFile(buf, "a") as z:
        z.writestr("word/styles.xml", styles)
    res = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he", style=Style.chosen())
    out = _office(res.data, "word/styles.xml")
    assert 'w:cs="David"' in out and 'w:ascii="Times New Roman"' in out and "Theme" not in out
    assert '<w:szCs w:val="22"/>' in out and '<w:szCs w:val="32"/>' in out and "<w:bCs" in out
    assert 'w:ascii="Symbol"' in _office(res.data, "word/document.xml")          # a bullet's font stays
    big = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he", style=Style.chosen(size=1.5))
    assert '<w:szCs w:val="48"/>' in _office(big.data, "word/styles.xml")


def test_powerpoint_and_excel_get_the_fonts():
    from assistant.features.translate.style import Style
    deck = translate_document(make_pptx(), Pseudo(), src="en", tgt="he", style=Style.chosen({"he": "arial"}))
    theme = _office(deck.data, "ppt/theme/theme1.xml")
    assert '<a:latin typeface="Times New Roman"' in theme and '<a:cs typeface="Arial"' in theme
    pptx.Presentation(io.BytesIO(deck.data))
    sheet = translate_document(make_xlsx(), Pseudo(), src="en", tgt="he", style=Style.chosen(size=1.5))
    wb = openpyxl.load_workbook(io.BytesIO(sheet.data))
    assert wb.active["A1"].font.name == "David" and wb.active["A1"].font.sz == 16.5


def test_a_word_translation_that_grows_a_page_is_set_smaller_until_it_fits():
    """he→en ran a one-page worksheet onto two: the pages are COUNTED (here a
    stand-in; LibreOffice in the app) and it is rebuilt a step smaller until
    it has the original's pages, never below 80%."""
    from assistant.features.translate.chain import _keep_pages
    tried = []

    def again(k):
        tried.append(k)
        return f"k={k}".encode()
    count = {b"src": 1, b"out": 2, b"k=0.95": 2, b"k=0.9": 1}
    out, note = _keep_pages(b"src", b"out", "docx", lambda b, ext: count[b], again)
    assert (out, tried) == (b"k=0.9", [0.95, 0.9]) and "10% smaller" in note and "1 page" in note
    # already fits: nothing rebuilt; can't be counted: left as it was, no note
    assert _keep_pages(b"src", b"src", "docx", lambda b, ext: 1, again) == (b"src", "")
    assert _keep_pages(b"src", b"out", "docx", lambda b, ext: 1 / 0, again) == (b"out", "")
    # still too long at 80%: the smallest is kept and the note says so
    out, note = _keep_pages(b"src", b"out", "docx", lambda b, ext: 1 if b == b"src" else 3, again)
    assert out == b"k=0.8" and "still 3 pages" in note


def test_a_size_the_user_chose_is_never_changed_to_keep_pages():
    from assistant.features.translate.style import Style
    from tests.unit.test_translate_core import SAMPLE, make_docx
    seen = []
    pages = lambda b, ext: seen.append(ext) or 1                      # noqa: E731
    translate_document(make_docx(SAMPLE), Pseudo(), src="en", tgt="he",
                       style=Style.chosen(size=1.25), pages=pages)
    assert seen == []
    res = translate_document(make_docx(SAMPLE), Pseudo(), src="en", tgt="he",
                             style=Style.chosen(), pages=pages)
    assert seen == ["docx", "docx"] and res.data[:2] == b"PK"


def test_a_box_hanging_off_the_slide_is_never_aligned_to_the_side_cut_off():
    """A banner drawn half past the slide's left edge showed its right-aligned
    Hebrew; mirrored, the English started off the slide and was cut."""
    from pptx.enum.text import PP_ALIGN
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    off = slide.shapes.add_textbox(prs.slide_width - Inches(1), Inches(1), Inches(3), Inches(1))
    on = slide.shapes.add_textbox(Inches(1), Inches(3), Inches(3), Inches(1))
    for box in (off, on):
        box.text_frame.text = "The office opens at nine every morning."
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    buf = io.BytesIO()
    prs.save(buf)
    res = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he")
    got = pptx.Presentation(io.BytesIO(res.data)).slides[0].shapes
    algn = [sh.text_frame.paragraphs[0]._p.pPr.get("algn") for sh in got]
    assert algn == ["l", "r"]                     # runs off the right: stays left; the other mirrors


def _chart_deck() -> bytes:
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Visits by season"
    data = CategoryChartData()
    data.categories = ["Spring", "Summer", "Winter"]
    data.add_series("Morning visits", (5, 7, 3))
    chart = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *BOX, data).chart
    chart.has_title = True
    chart.chart_title.text_frame.text = "Visits in hundreds"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _chart_words(data: bytes, part: str) -> set[str]:
    import zipfile
    xml = zipfile.ZipFile(io.BytesIO(data)).read(part).decode()
    return set(re.findall(r"<(?:a:t|c:v)>([^<]*)</", xml))


def test_a_box_in_a_group_off_the_side_and_a_box_past_the_bottom_stay_on_the_slide():
    """A box in a group was not known to run off the slide, and text shrunk to a box that
    hangs below the slide still ran off the bottom."""
    from pptx.enum.text import PP_ALIGN

    from assistant.features.translate.formats.pptx import PptxDoc
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1)).text_frame.text = "The code of the second class"
    group.shapes.add_textbox(Inches(3), Inches(1), Inches(2), Inches(1)).text_frame.text = "The code of the third class"
    group.left, group.width = prs.slide_width - Inches(5), Inches(8)      # drawn twice as wide: the second runs off
    for top in (Inches(5), Inches(1)):
        slide.shapes.add_textbox(Inches(1), top, Inches(4), Inches(4)).text_frame.text = "Yes"
    buf = io.BytesIO()
    prs.save(buf)
    doc = PptxDoc(buf.getvalue())
    out = pptx.Presentation(io.BytesIO(doc.rebuild([t if t != "Yes" else "כן, בהחלט, תמיד" for t in doc.segments], "he")))
    shapes = out.slides[0].shapes
    inside, outside = (s.text_frame.paragraphs[0].alignment for s in shapes[0].shapes)
    assert inside == PP_ALIGN.RIGHT and outside != PP_ALIGN.RIGHT
    assert shapes[1].top + shapes[1].height == prs.slide_height and shapes[2].height == Inches(4)


def test_a_charts_category_labels_and_series_names_are_translated():
    """The title was translated and "Spring", "Summer", "Morning visits" stayed
    English under it: they are cached values, not paragraphs."""
    src = _chart_deck()
    out = translate_document(src, Pseudo(), src="en", tgt="he").data
    words = _chart_words(out, "ppt/charts/chart1.xml")
    assert not any(re.search("[A-Za-z]", w) for w in words), words
    assert {"5", "7", "3"} <= words                      # the numbers stay as they are
    back = translate_document(src, Identity(), src="en", tgt="he").data
    assert {"Spring", "Morning visits", "Visits in hundreds"} <= _chart_words(back, "ppt/charts/chart1.xml")


def test_a_chart_in_a_word_file_is_translated_too():
    """Word's reader knew only its own paragraphs: a chart's title and labels
    were left as they were."""
    import zipfile

    from tests.unit.test_translate_core import make_docx, r
    deck = zipfile.ZipFile(io.BytesIO(_chart_deck()))
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(make_docx("<w:p>" + r("The chart below shows the visits.") + "</w:p>"))) as z, \
            zipfile.ZipFile(buf, "w") as out:
        for info in z.infolist():
            out.writestr(info, z.read(info))
        out.writestr("word/charts/chart1.xml", deck.read("ppt/charts/chart1.xml"))
    res = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").data
    words = _chart_words(res, "word/charts/chart1.xml")
    assert words and not any(re.search("[A-Za-z]", w) for w in words), words
    assert 'lang="he-IL"' in zipfile.ZipFile(io.BytesIO(res)).read("word/charts/chart1.xml").decode()


def test_an_excel_charts_title_is_translated():
    """Its labels come from the cells, which were translated; its title is
    the chart's own and stayed English."""
    from openpyxl.chart import BarChart, Reference
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["Season", "Morning visits"], ["Spring", 5], ["Summer", 7]):
        ws.append(row)
    chart = BarChart()
    chart.title = "Visits in hundreds"
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(chart, "D2")
    buf = io.BytesIO()
    wb.save(buf)
    out = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").data
    words = _chart_words(out, "xl/charts/chart1.xml")
    assert words and not any(re.search("[A-Za-z]", w) for w in words), words


def test_what_a_sheet_shows_outside_its_cells_is_translated():
    from openpyxl.comments import Comment
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "Status", "open"
    ws["A1"].comment = Comment("Ask the manager", "x")
    ws.oddHeader.center.text, ws.oddFooter.right.text = "Monthly report", "Page &P of &N"
    dv = DataValidation(type="list", formula1='"open,closed"', promptTitle="Choose", prompt="Pick one of these")
    dv.add("A2")
    ws.add_data_validation(dv)
    buf = io.BytesIO()
    wb.save(buf)
    res = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he")
    out = openpyxl.load_workbook(io.BytesIO(res.data)).active
    dv = out.data_validations.dataValidation[0]
    for text in (out["A1"].comment.text, out.oddHeader.center.text, dv.prompt, dv.promptTitle, dv.formula1):
        assert identify(text) == "he" and not re.search("[a-z]", text), text
    assert out["A2"].value in dv.formula1.strip('"').split(",")           # still one of its choices
    assert re.search("&P.+&N", out.oddFooter.right.text)


def test_a_longer_text_in_a_cell_is_not_cut_off():
    from openpyxl.styles import Alignment
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["B1"] = "Total cost", 5                    # the next cell is filled: the column widens
    ws["A3"] = "A title that runs on over the empty cells"  # nothing beside it: it goes on running on
    ws["C5"], ws["C5"].alignment = "Some words that take two lines", Alignment(wrap_text=True)
    ws.row_dimensions[5].height = 30
    ws.column_dimensions["A"].width, ws.column_dimensions["C"].width = 10, 18
    buf = io.BytesIO()
    wb.save(buf)
    out = openpyxl.load_workbook(io.BytesIO(translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").data)).active
    assert 10 < out.column_dimensions["A"].width <= 20
    assert out["A3"].alignment.horizontal == "left" and out["A1"].alignment.horizontal is None
    assert out["B1"].value == 5 and out.row_dimensions[5].height >= 30


def test_a_cell_that_just_fitted_is_given_room_and_a_wrapped_one_its_lines():
    """The original was measured in the translation's font, so a heading that filled its cell counted
    as cut off already; and lines were counted by length, as if words could be broken."""
    from openpyxl.styles import Alignment, Font

    from assistant.features.translate.formats import xlsx
    from assistant.features.translate.style import Style
    wb = openpyxl.Workbook()
    ws = wb.active
    said, font = "Illicit bill files", Font(name="Times New Roman", sz=11)
    ws["A1"], ws["A1"].font, ws["B1"] = said, font, 5
    ws["C5"], ws["C5"].font, ws["C5"].alignment = "Short", font, Alignment(wrap_text=True)
    ws.row_dimensions[5].height = 15
    ws.column_dimensions["A"].width = xlsx._long(said, "times", 11, False) - 1.2
    ws.column_dimensions["C"].width = 19
    buf = io.BytesIO()
    wb.save(buf)
    doc = xlsx.XlsxDoc(buf.getvalue())
    new = {said: "תנאים והגבלות של השירות הזה", "Short": " ".join(["המקצועית"] * 4)}
    out = openpyxl.load_workbook(io.BytesIO(doc.rebuild([new[t] for t in doc.segments], "he", Style.chosen(), "en"))).active
    assert out.column_dimensions["A"].width > ws.column_dimensions["A"].width + 1
    assert out.row_dimensions[5].height > 50                 # four words, none of which fits beside another


def test_word_reads_a_contents_list_a_tab_and_a_link_field():
    """Each was passed over whole: a run with a tab in it, and a field's result."""
    from tests.unit.test_translate_core import make_docx, r
    code = lambda kind: f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'
    body = ("<w:p>" + code("begin") + '<w:r><w:instrText>TOC \\o "1-3"</w:instrText></w:r>' + code("separate")
            + "<w:r><w:t>First chapter</w:t><w:tab/><w:t>4</w:t></w:r>" + code("end") + "</w:p>"
            "<w:p>" + r("See ") + code("begin") + '<w:r><w:instrText>HYPERLINK "http://a.example"</w:instrText></w:r>'
            + code("separate") + r("the plan") + code("end") + r(" today") + "</w:p>")
    out = _office(translate_document(make_docx(body), Pseudo(), src="en", tgt="he").data, "word/document.xml")
    said = "".join(re.findall(r"<w:t[ >][^<]*", out))
    assert not re.search("chapter|plan|today|See", said) and "4" in said
    assert out.count("<w:tab/>") == 1 and out.count("fldCharType") == 6 and "HYPERLINK" in out and "TOC" in out


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("fc-match"), reason="LibreOffice not installed")
def test_a_preview_is_drawn_in_the_fonts_that_ship_here():
    """David and Frank Ruehl are on few computers: the preview fell back to another font."""
    from assistant.features.translate.convert import convert
    from tests.unit.test_translate_core import make_docx, r
    body = "".join("<w:p>" + r("שלום לכולם", f'<w:rFonts w:cs="{f}"/><w:rtl/>') + "</w:p>"
                   for f in ("David", "FrankRuehl", "Heebo"))
    names = set(re.findall(rb"/FontName/[A-Z]{6}\+([A-Za-z]+)", convert(make_docx(body), "docx", "pdf")))
    for want, real in ((b"David", b"David"), (b"FrankRuehl", b"Frank"), (b"Heebo", b"Heebo")):
        assert any(n.startswith(real) for n in names), (want, names)


def test_words_left_in_the_source_language_are_said(monkeypatch):
    """The finished file is read again from the outside: what a reader never
    opened is named to the person. A name the translation kept is not."""
    from openpyxl.comments import Comment

    from assistant.features.translate import leftovers
    from assistant.features.translate.formats import xlsx
    wb = openpyxl.Workbook()
    wb.active["A1"] = "Total cost"
    wb.active["A1"].comment = Comment("ask the manager", "x")
    buf = io.BytesIO()
    wb.save(buf)
    assert not [n for n in translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").notes if "still in" in n]
    monkeypatch.setattr(xlsx, "TEXT_PARTS", re.compile(r"xl/(sharedStrings|worksheets/sheet\d+)\.xml$"))
    notes = translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").notes
    assert notes == ["some words are still in English (a note): “ask”, “the”, “manager”"]
    assert leftovers.find(buf.getvalue(), "xlsx", "en", "he", ["שאל the manager ask cost"]) == []

    def broken(*_):
        raise ValueError("a part that is not XML")
    monkeypatch.setattr(leftovers, "find", broken)                    # and the finished file is not lost to it
    assert translate_document(buf.getvalue(), Pseudo(), src="en", tgt="he").data
