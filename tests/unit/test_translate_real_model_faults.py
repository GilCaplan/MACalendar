"""Faults only a REAL model on real documents showed (2026-12-11: a Hebrew
government form into English, a US form into Hebrew). The pseudo translator
keeps every mark and letter, so none of these could fail with it."""
from __future__ import annotations

import io

import pytest

from assistant.features.translate import checks, markup
from assistant.features.translate.chain import translate_document
from assistant.features.translate.lists import split_leader, split_letter
from assistant.features.translate.translators import Cached, Ollama, Pseudo, Translator

fpdf = pytest.importorskip("fpdf")
pdfium = pytest.importorskip("pypdfium2")

from assistant.features.translate.formats.pdf import PdfDoc, _font_path  # noqa: E402

needs_fonts = pytest.mark.skipif(not _font_path("sans", ""), reason="no font with Hebrew")


def test_marks_the_model_invents_are_removed():
    assert markup.tidy("Fill one copy.", "<1/>Fill one copy.") == "Fill one copy."
    assert markup.tidy("From the rules", "From the <x1/>rules<x1/>") == "From the rules"
    assert markup.tidy("a <x1/> b", "א <x1/> ב <x1/>") == "א <x1/> ב"          # an atom comes back once
    assert markup.tidy("<1>35.221 </1>one", "<1>35.221</1>A") == "<1>35.221</1> A"   # its space too
    assert markup.tidy("a <1>b</1> c", "א <1>ב</1> ג") == "א <1>ב</1> ג"


def test_list_letters_are_mapped_by_table_not_by_the_model():
    assert split_letter("(ב) רופא שירות המדינה", "en") == ("(b) ", "רופא שירות המדינה")
    assert split_letter("c) third point", "he") == ("ג) ", "third point")
    assert split_letter("(i) roman one", "he") == ("", "(i) roman one")


def test_a_dot_leader_is_not_the_models_to_see():
    """A tax form's item ran thirty dots out to its line number; the model
    repeated them until the server gave up, and the document failed."""
    assert split_leader("enter that value on line 2a . . . . . . . . <2>2a</2> $") == (
        "enter that value on line 2a", " . . . . . . . . <2>2a</2> $")
    assert split_leader("Total..........4") == ("Total", "..........4")
    assert split_leader("Enter it here . . . . . . 4(c) $")[1] == " . . . . . . 4(c) $"
    assert split_leader("Area: __________ sq m") == ("Area: __________ sq m", "")      # a unit: words
    assert split_leader("He paused. . . and went on") == ("He paused. . . and went on", "")  # an ellipsis
    assert split_leader("<1>Enter . . . . . 1</1>")[1] == ""          # a mark runs into the leader
    assert split_leader(". . . . . . 3")[1] == ""                       # nothing before it to translate
    assert split_leader("Name ______ and the rest of a long sentence")[1] == ""   # words after: a blank


def test_the_leader_goes_back_on_as_it_was():
    seen = []

    class Rec(Pseudo):
        def translate(self, batch, src, tgt, notes=None):
            seen.extend(batch)
            return super().translate(batch, src, tgt, notes)
    out = translate_document(b"Enter the amount on line 3 . . . . . . . . . . 3\n", Rec(), src="en", tgt="he")
    assert seen == ["Enter the amount on line 3"]
    assert out.data.decode().rstrip().endswith(" . . . . . . . . . . 3")
    sent = []

    class Rec(Pseudo):
        def translate(self, batch, src, tgt, notes=None):
            sent.extend(batch)
            return super().translate(batch, src, tgt, notes)
    res = translate_document("(ב) רופא שירות המדינה\n".encode(), Rec(), src="he", tgt="en")
    assert sent == ["רופא שירות המדינה"] and res.data.decode().startswith("(b) ")


def test_tags_are_explained_only_to_a_text_that_has_some(monkeypatch):
    from assistant import model_protocol
    prompts = []

    class R:
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": "ok"}}
    monkeypatch.setattr(model_protocol, "route_post",
                        lambda path, payload, *a, **k: prompts.append(payload["messages"]) or R())
    Ollama("m").translate(["plain words", "a <1>bold</1> word"], "en", "he")
    assert "tags" not in prompts[0][0]["content"] and "tags" in prompts[1][0]["content"]


def test_neighbours_come_from_the_document_and_a_retry_has_none(monkeypatch, tmp_path):
    """Taken from the batch they were wrong for a retry, and for the misses of a
    partly cached run; and at temperature 0 the same question repeats itself."""
    seen = {}
    monkeypatch.setattr(Ollama, "_ask_one", lambda self, x, before, after, s, t, note:
                        seen.update({(x, bool(note)): (before, after)}) or "תשובה")
    t = Cached(Ollama("m"), tmp_path / "c.db")
    t.put("two", "en", "he", "שתיים")
    t.use_document(["one", "two", "three"])
    t.translate(["one", "two", "three"], "en", "he")
    assert seen[("one", False)] == ("", "two") and seen[("three", False)] == ("two", "")
    t.translate(["three"], "en", "he", ["script"])
    assert seen[("three", True)] == ("", "")


def test_names_kept_from_the_source_do_not_fail_the_alphabet_check():
    assert checks.problems("Grants.gov Form Instructions", "הוראות טופס Grants.gov", "he") == []
    assert checks.problems("OMB Number: 4040-0004", "מספר OMB: 4040-0004", "he") == []
    assert "script" in checks.problems("BC: Decrease Award, Increase Duration",
                                       "BC: Decrease Award, Increase Duration", "he")


# ---------------------------------------------------------------- pages

def _pdf(draw, w=420, h=300) -> bytes:
    pdf = fpdf.FPDF(unit="pt", format=(w, h))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.add_font("S", "", _font_path("sans", ""))
    pdf.set_font("S", "", 11)
    pdf.set_text_shaping(True)
    draw(pdf)
    return bytes(pdf.output())


def _text(data: bytes) -> str:
    with io.BytesIO(data) as f:
        return pdfium.PdfDocument(f)[0].get_textpage().get_text_range()


@needs_fonts
def test_a_bullet_or_letter_beside_a_paragraph_does_not_break_it():
    def draw(p):
        p.text(30, 50, "•")
        p.text(45, 50, "The first line of this paragraph runs to the far edge of it")
        p.text(45, 64, "and the second line goes on until the sentence is finished.")
        p.text(30, 90, "(a)")
        p.text(45, 90, "Another item that also runs all the way to the far edge, ok")
        p.text(45, 104, "and also wraps once.")
    doc = PdfDoc(_pdf(draw))
    assert len(doc.segments) == 2, doc.segments
    assert all(b.marker for b in doc.blocks) and "•" not in doc.segments[0]


@needs_fonts
def test_text_in_neighbouring_cells_is_never_joined():
    def draw(p):
        for x in (30, 110, 190):
            p.line(x, 30, x, 90)
        for y in (30, 60, 90):
            p.line(30, y, 190, y)
        p.text(34, 50, "House number")
        p.text(114, 50, "Entrance")
        p.text(34, 72, "Required")
    assert sorted(PdfDoc(_pdf(draw)).segments) == ["Entrance", "House number", "Required"]


@needs_fonts
def test_each_checkbox_keeps_its_own_label():
    def draw(p):
        p.text(30, 50, "□ Yes   □ No")
    doc = PdfDoc(_pdf(draw))
    assert sorted(doc.segments) == ["No", "Yes"] and all(b.marker for b in doc.blocks)


@needs_fonts
def test_a_hebrew_line_opening_with_a_latin_letter_still_runs_right_to_left():
    """"A: …" took the line's direction from its first letter, so the A stood at
    the wrong end."""
    class He(Translator):
        name = "he"

        def translate(self, batch, src, tgt, notes=None):
            return ["A: הגדלת מענק" for _ in batch]
    out = translate_document(_pdf(lambda p: p.text(30, 50, "A: Increase the award")), He(),
                             src="en", tgt="he").data
    tp = pdfium.PdfDocument(out)[0].get_textpage()
    at = {tp.get_text_range(i, 1): tp.get_charbox(i)[0] for i in range(tp.count_chars())}
    assert at["A"] > max(x for c, x in at.items() if "א" <= c <= "ת")


@needs_fonts
def test_digits_on_a_hebrew_page_are_read_its_way():
    """";1969" and "%40" for "1969;" and "40%"."""
    def draw(p):
        p.set_text_shaping(True, direction="rtl")
        p.set_xy(30, 40)
        p.multi_cell(360, 14, "נכות של 40% לפחות לפי תקנות הנכים (מבחנים לקביעת דרגות נכות) משנת 1956 או\n"
                     "1969; וכן הלאה", align="R")
    seg = " ".join(PdfDoc(_pdf(draw)).segments)
    assert "40%" in seg and "1969;" in seg, seg


@needs_fonts
def test_a_flipped_paragraph_keeps_the_margin_it_kept_on_the_other_side():
    """A Hebrew page inside a drawn frame, with a footer's stamp below the
    frame at the far left: the page's leftmost text. Turned to English, every
    paragraph moved to that stamp's edge and ran into the frame; it keeps the
    original's right margin on the left instead."""
    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf import read_chars

    class English(Translator):
        name = "english"

        def translate(self, batch, src, tgt, notes=None):
            return ["To whom it may concern, this line is long enough to wrap once more."] * len(batch)

    def draw(p):
        p.rect(20, 20, 380, 240)                         # the frame: a shape, not a rule
        p.set_text_shaping(True, direction="rtl")
        p.set_xy(120, 60)
        p.multi_cell(260, 14, "הודעה לכל המשתתפים: הפגישה הבאה תתקיים ביום שלישי בבוקר באולם הגדול.", align="R")
        p.set_text_shaping(True, direction="ltr")
        p.text(4, 290, "09:15 2025")                    # the stamp, outside the frame
    out = translate_document(_pdf(draw), English(), src="he", tgt="en").data
    xs = [c.box[0] for c in read_chars(pdfium.PdfDocument(out)[0]) if c and c.c.isalpha() and c.box[1] > 100]
    assert min(xs) >= 420 - 380 - 2, min(xs)             # the mirror of its 40pt right margin


@needs_fonts
def test_a_word_longer_than_its_label_is_set_smaller_not_cut_in_two():
    """A signature's title, two short Hebrew words in a box hemmed in by the
    signature, came out "Superviso" over "r in Chief"."""
    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf import read_chars

    class Title(Translator):
        name = "title"

        def translate(self, batch, src, tgt, notes=None):
            return ["Supervisor in Chief" if "בכיר" in s else "Desk" for s in batch]

    def draw(p):
        p.set_text_shaping(True, direction="rtl")
        p.set_xy(300, 90)
        p.cell(40, 14, "רכז בכיר", align="R")
        p.rect(250, 80, 45, 40, style="F")                 # the signature, right beside it
        p.set_xy(100, 300)
        p.cell(300, 14, "חתימה וחותמת של הקצין האחראי על המסמך הזה", align="R")
    out = translate_document(_pdf(draw), Title(), src="he", tgt="en").data
    rows: dict[int, list] = {}
    for c in read_chars(pdfium.PdfDocument(out)[0]):
        if c and c.c.strip() and c.box[0] > 290 and c.box[1] > 150:
            rows.setdefault(round(c.y), []).append(c)
    lines = ["".join(c.c for c in sorted(r, key=lambda c: c.box[0])) for _, r in sorted(rows.items(), reverse=True)]
    assert lines[0] == "Supervisor", lines


@needs_fonts
def test_a_shadowed_heading_is_read_once_in_its_dark_colour():
    def draw(p):
        p.set_text_color(190, 190, 190)
        p.text(31, 51, "Application form")
        p.set_text_color(0, 0, 0)
        p.text(30, 50, "Application form")
    doc = PdfDoc(_pdf(draw))
    assert doc.segments == ["Application form"] and doc.blocks[0].color == (0, 0, 0)


@needs_fonts
def test_an_underline_follows_its_word():
    """It is a line of its own in a PDF, and stayed where the old word was."""
    def draw(p):
        p.text(30, 50, "You must not sign here")
        x = 30 + p.get_string_width("You must ")
        p.line(x, 52, x + p.get_string_width("not"), 52)
        p.line(30, 120, 390, 120)                       # a rule of the page: stays

    class He(Translator):
        name = "he"

        def translate(self, batch, src, tgt, notes=None):
            assert batch == ["You must <1>not</1> sign here"]
            return ["<1>אין</1> לחתום כאן"]
    src = _pdf(draw)
    out = translate_document(src, He(), src="en", tgt="he").data
    from assistant.features.translate.formats.pdf import read_rules
    thin = [r for r in read_rules(pdfium.PdfDocument(out)[0]) if r[3] - r[1] < 1.6]
    assert len(thin) == 1 and thin[0][2] - thin[0][0] > 300    # old underline gone, page rule kept
    doc = PdfDoc(out)
    assert "<1>אין</1>" in doc.segments[0] or doc.blocks, doc.segments


def test_a_hand_wrapped_text_is_translated_by_paragraph_and_wrapped_again():
    import textwrap

    from assistant.features.translate.formats.text import TextDoc
    para = ("Four score and seven years ago our fathers brought forth on this continent a new "
            "nation, conceived in liberty, and dedicated to the proposition that all men are equal.")
    src = "\n".join(["SPEECH", "", *textwrap.wrap(para, 64), "", *textwrap.wrap(para[5:], 64), "", "- one", "- two"])
    doc = TextDoc(src.encode())
    assert doc.segments == ["SPEECH", para, para[5:], "- one", "- two"]
    out = doc.rebuild(doc.segments, "en").decode()
    assert out == src                                         # wrapped again at the same width
    assert TextDoc(b"Milk\nEggs\nBread for Sunday\nTea").segments == ["Milk", "Eggs", "Bread for Sunday", "Tea"]


def test_a_paragraph_wrapped_narrower_than_the_file_is_still_one_passage():
    """A public text quoted a speech wrapped at ~65 columns inside a licence
    wrapped at ~76: against the file's column the speech's lines ended early,
    so a paragraph was cut into pieces starting mid-sentence, and the model
    handed one of them back untranslated."""
    import textwrap

    from assistant.features.translate.formats.text import TextDoc
    wide = ("Anyone may copy this text, give it away or re-use it under the terms of the licence "
            "included with it. Check the laws of your own country before you use it. ") * 3
    speech = ("But in a larger sense we cannot dedicate this ground. The brave men, living and dead, "
              "who struggled here have consecrated it. The world will little note what we say here.")
    letter = "Title: A Speech\nAuthor: Someone Famous\nRelease date: November 1, 1973\nLanguage: English"
    src = "\n".join([letter, "", *textwrap.wrap(wide, 76), "", *textwrap.wrap(speech, 52), "",
                     *textwrap.wrap(wide, 76)])
    doc = TextDoc(src.encode())
    assert doc.segments == [*letter.split("\n"), wide.strip(), speech, wide.strip()]
    assert TextDoc("\n".join(["Before the war", "the town was small", "and the roads were dirt"]).encode()
                   ).segments == ["Before the war", "the town was small", "and the roads were dirt"]
    # nor does a table's row that opens in lower case
    rows = "\n".join(["", "Program        Directory", "Google Test    lib/test", "pyyaml tests   lib/yaml"])
    assert TextDoc((src + rows).encode()).segments[-2:] == ["Google Test    lib/test", "pyyaml tests   lib/yaml"]
    # in a wrapped file, an address, a name list and a centred heading stay lines
    rest = "\n".join(["", "Jane Doe, jane@example.org", "zlib/libz version 1.2", "", "    Ann Lee", "    Bo Ray",
                      "    Cy Dunn", "", "          Open Licence", "     http://example.org/licence/"])
    assert TextDoc((src + rest).encode()).segments[-7:] == ["Jane Doe, jane@example.org", "zlib/libz version 1.2",
                                                           "Ann Lee", "Bo Ray", "Cy Dunn", "Open Licence",
                                                           "http://example.org/licence/"]


def test_made_up_hebrew_and_stray_foreign_words_are_caught():
    """From the blind review: final letters inside a word (9 of 9 hits in 1,012
    sentences were real mistakes), words left untranslated or from a third
    language."""
    assert "spelling" in checks.problems("The flags were torn.", "הדגלים ונדלףם אתמול.", "he")
    assert checks.problems("Peace to all, he said.", "שלום לכולם, אמר הוא.", "he") == []
    assert "foreign" in checks.problems("It is two inches wide.", "רוחבו שני inches בלבד.", "he")
    assert checks.problems("Write to info@site.org or see www.site.org", "כתבו אל info@site.org או ראו www.site.org",
                           "he") == []


def test_a_file_already_in_the_target_language_is_refused_not_returned_as_done():
    from assistant.features.translate.errors import TranslateError
    with pytest.raises(TranslateError, match="already in English"):
        translate_document(b"All of this is English.\nEvery line.\n", Pseudo(), src="he", tgt="en")


@needs_fonts
def test_a_letterhead_is_two_lines_and_a_wrapped_title_is_one():
    def draw(p):
        p.text(30, 40, "National Institute")
        p.text(30, 54, "Human Resources Dept")
        p.text(30, 250, "A full line of text at the foot of the page to show how wide its text can run")
        for y, s in ((120, "A title that goes on"), (134, "to a second")):
            p.text(210 - p.get_string_width(s) / 2, y, s)
    assert PdfDoc(_pdf(draw)).segments[:3] == ["National Institute", "Human Resources Dept",
                                               "A title that goes on to a second"]


@needs_fonts
def test_a_justified_paragraph_beside_an_answer_column_is_one_passage():
    """A form's paragraph, justified, with a longer line below it running out
    to the answer column: against that line every one of its lines looked
    like it ended early, so each was translated alone, starting mid-sentence,
    and one came back in English."""
    para = ("Find the amount from the table on page five using the annual wages from the highest "
            "paying job in the first row and the annual wages for your next highest paying job in "
            "the second column, then enter the value where the two meet on the line below.")

    def draw(p):
        p.set_xy(30, 40)
        p.multi_cell(330, 14, para, align="J")
        p.text(30, 120, "Enter the result here, and on the second page of the form as well . . . . . . . . . . . . . 1")
    segs = PdfDoc(_pdf(draw, w=560)).segments
    assert segs[0] == para, segs


# ---------------------------------------------------------------- how it looks

class _Long(Translator):
    """Every paragraph comes back half as long again."""
    name = "long"

    def translate(self, batch, src, tgt, notes=None):
        return [markup.escape((markup.plain(s) + " ") * 2)[: int(len(s) * 1.5)].strip() for s in batch]


def _sizes(data: bytes) -> list[float]:
    from assistant.features.translate.formats.pdf import read_chars
    return [c.size for c in read_chars(pdfium.PdfDocument(data)[0]) if c and c.c.strip()]


@needs_fonts
def test_longer_paragraphs_push_down_and_keep_one_size():
    """Each block used to shrink alone into its old box: five sizes on a page."""
    from assistant.features.translate.style import Style
    words = "A paragraph of ordinary words that fills its line and wraps on to the next one, "

    def draw(p):
        p.set_xy(30, 30)
        for n in (3, 1, 2):
            p.set_x(30)
            p.multi_cell(360, 14, words * n)
            p.ln(8)
    out = translate_document(_pdf(draw, h=500), _Long(), src="en", tgt="en", style=Style.chosen()).data
    sizes = _sizes(out)
    assert max(sizes) - min(sizes) < 0.2 and min(sizes) > 10.5, (min(sizes), max(sizes))


@needs_fonts
def test_the_size_is_matched_by_eye_and_the_fonts_are_the_chosen_ones():
    """Arial's letters are 14% taller than David's: the same number looks small."""
    from assistant.features.translate.formats.pdf import read_chars
    from assistant.features.translate.style import Style
    src = _pdf(lambda p: p.text(30, 50, "Some ordinary words seen on a line"))     # Liberation Sans = Arial
    res = translate_document(src, Pseudo(), src="en", tgt="he", style=Style.chosen())
    cs = [c for c in read_chars(pdfium.PdfDocument(res.data)[0]) if c and "א" <= c.c <= "ת"]
    assert all("David" in c.font for c in cs) and 12 < cs[0].size < 13.3
    res = translate_document(src, Pseudo(), src="en", tgt="he", style=Style.chosen({"he": "arial"}, 1.5))
    cs = [c for c in read_chars(pdfium.PdfDocument(res.data)[0]) if c and "א" <= c.c <= "ת"]
    assert all("Liberation" in c.font for c in cs) and cs[0].size > 13.8


@needs_fonts
@pytest.mark.parametrize("font", ["david", "frank", "heebo", "arial", "times"])
def test_every_hebrew_font_can_be_embedded(font):
    from assistant.features.translate.style import Style
    res = translate_document(_pdf(lambda p: p.text(30, 50, "A short line")), Pseudo(), src="en", tgt="he",
                             style=Style.chosen({"he": font}))
    assert any("א" <= c <= "ת" for c in _text(res.data))


@needs_fonts
def test_a_pdf_whose_stored_digits_lie_is_read_from_the_page():
    """A government PDF showed "Section 24" and stored "Section 21"."""
    from dataclasses import replace

    from assistant.features.translate.formats.pdf import lying_digits, read_chars, read_digits
    page = pdfium.PdfDocument(_pdf(lambda p: p.text(30, 50, "Sections 24 and 13 of 1411")))[0]
    cs = read_chars(page)
    assert lying_digits([cs]) == set()
    one = next(c for c in cs if c and c.c == "1")
    thin = replace(one, box=(one.box[0], one.box[1], one.box[0] + 0.26 * one.size, one.box[3]))
    assert lying_digits([[thin, thin, one]]) == {(one.font, "1")}        # one digit, two shapes
    for c in cs:
        if c and c.c in "34":
            c.c = "1"                                  # what the broken file says
    assert read_digits(page, cs, {(one.font, "1")}) == 3
    assert "".join(c.c for c in cs if c).replace(" ", "") == "Sections24and13of1411"


def test_a_decade_in_two_digits_or_four_is_the_same_number():
    assert checks.problems("בשנות ה־20 נבנתה העיר", "The city was built in the 1920s", "en") == []
    assert checks.problems("Through the 1950s it grew", "היא גדלה בשנות ה-50", "he") == []
    assert "numbers" in checks.problems("It has 20 rooms here", "The house has 25 rooms here", "en")


@needs_fonts
def test_words_parted_by_a_gap_alone_are_not_glued():
    def draw(p):
        x = 30
        for w in ("a", "resident", "alien", "of", "Israel"):
            p.text(x, 50, w)
            x += p.get_string_width(w) + 3
    assert PdfDoc(_pdf(draw)).segments == ["a resident alien of Israel"]


def _table(title: str, cell: list[str], side: list[str], step: int = 14) -> bytes:
    def draw(p):
        p.rect(30, 30, 340, 20)                         # a title row the whole table wide
        p.rect(30, 50, 100, 80)
        p.rect(130, 50, 240, 80)
        p.text(34, 44, title)
        for i, (a, b) in enumerate(zip(cell, side)):
            p.text(34, 64 + step * i, a)
            p.text(136, 64 + step * i, b)
    return _pdf(draw)


@needs_fonts
def test_a_narrow_cell_under_a_wide_title_is_one_paragraph():
    """Measured against the title's far edge every line of the cell looked cut
    short, and each became a paragraph printed over the next."""
    doc = PdfDoc(_table("Ministry of Social Services and of Welfare for all", ["Manager of the", "programme for",
                        "children at risk"], ["1 May", "2 May", "3 May"]))
    assert "Manager of the programme for children at risk" in doc.segments


@needs_fonts
def test_text_that_grows_stops_at_what_stands_under_it_and_beside_it():
    """Labels in a row kept their place but not their height: two lines of one
    were printed over the next (198 such places in 16 real PDFs, 32 after)."""
    from assistant.features.translate.style import Style
    src = _table("Plan", ["Port", "Harbour", "Airport"], ["1 May", "2 May", "3 May"], step=24)
    placed = []
    put = PdfDoc._put

    def watch(self, over, plan, mb):
        placed.append((plan["x0"], plan["top"], plan["x0"] + plan["width"],
                       plan["top"] - self._tall(over, plan, plan["size"], plan["tight"])))
        put(self, over, plan, mb)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(PdfDoc, "_put", watch)
        doc = PdfDoc(src)
        doc.rebuild([s + " and all of the land around it on every side" if s.isalpha() and s != "Plan" else s for s in doc.segments],
                    "en", Style.chosen(), "en")
    assert len(placed) >= 6
    for i, a in enumerate(placed):
        for b in placed[:i]:
            across = min(a[2], b[2]) - max(a[0], b[0])
            down = min(a[1], b[1]) - max(a[3], b[3])
            assert across <= 3 or down <= 4, (a, b)


def test_ordinary_words_left_in_english_are_caught_and_names_are_not():
    """A loan contract came back with "Loan Date" and "Credit Act" inside its
    Hebrew: capitalised, so the lower-case check passed them as names."""
    if not checks._ordinary():
        pytest.skip("no system word list (CI installs wamerican)")
    caught = ['1.8. "Loan Date" פירושו התאריך שבו סכום ההלוואה מועבר.',
              "הלווה לא יהיה זכאי לפי Credit Act החל.",
              "ראו Standard Deduction בטופס."]
    for t in caught:
        assert checks.left_untranslated(t, "he"), t
        assert "untranslated" in checks.problems("x " * 20, t, "he", "en")
    kept = ["דירה 12 בבניין Velmont Tower 3.", "מתוך Project Gutenberg.", "הערת אזהרה (caveat) נרשמה.",
            "לווה: dana.orvik@example.org", "שם: Tamsin Orvik", "המודל Transformer-XL", "ראו www.example.org/Loan"]
    for t in kept:
        assert not checks.left_untranslated(t, "he"), t
    assert checks.left_untranslated("The Loan Date is set.", "en") == []          # English into English
    assert "untranslated" in checks.SOFT


def test_a_soft_problem_earns_one_retry_and_is_never_reported():
    from assistant.features.translate.chain import translate_document
    if not checks._ordinary():
        pytest.skip("no system word list (CI installs wamerican)")

    class Stubborn(Translator):
        name = "stubborn"

        def __init__(self, fixes):
            self.fixes, self.asked = fixes, []

        def translate(self, batch, src, tgt, notes=None):
            self.asked.append(list(notes or [None] * len(batch)))
            again = notes and any(notes)
            return ["התשלום לפי חוק האשראי." if again and self.fixes else "התשלום לפי Credit Act."
                    for _ in batch]
    for fixes in (True, False):
        t = Stubborn(fixes)
        res = translate_document(b"The payment follows the Credit Act.", t, src="en", tgt="he", fmt="txt")
        assert any(n == ["untranslated"] for n in t.asked)              # told, once
        assert res.flagged == []                                       # never a mark for you to read
        assert ("Credit Act" in res.ordered[0]) is not fixes


def test_the_model_is_told_what_stays_and_the_names_choice_keys_the_cache(tmp_path):
    from assistant.features.translate.translators import Cached, Pseudo, name_rule
    keep, target = name_rule("keep", "Hebrew"), name_rule("target", "Hebrew")
    assert "defined term in quotes" in keep and "title of a law" in keep and "names of people" in keep
    assert "in Hebrew letters" in target and "in Hebrew letters" not in keep
    c = Cached(Pseudo(), tmp_path / "c.db")
    k = c.key("The Credit Act", "en", "he")
    c.use_names("target")
    assert c.key("The Credit Act", "en", "he") != k
    c.use_names("keep")
    assert c.key("The Credit Act", "en", "he") == k                 # the default adds nothing to the key


class _Letter(Translator):
    """English for the letter below: the title, short lines, one long paragraph."""
    name = "letter"

    def translate(self, batch, src, tgt, notes=None):
        return ["Notice to residents" if "לתושבים" in s
                else "The water will be turned off on Tuesday morning between eight and noon, "
                     "and the entrance will be closed while the pipes are replaced." if "המים" in s
                else "Building committee" for s in batch]


def _letter(p):
    """A letter read from the right: its lines end at x=380, a title centred on
    the PAGE, a footer reaching further left than any line (so the text's own
    middle is not the page's), and a paragraph of two ragged lines."""
    p.set_text_shaping(True, direction="rtl")
    p.set_xy(0, 60)
    p.cell(420, 14, "הודעה לתושבים", align="C")
    p.set_xy(140, 110)
    p.cell(240, 14, "ועד הבית", align="R")
    p.set_xy(160, 140)
    p.multi_cell(220, 14, "המים ינותקו ביום שלישי בבוקר בין שמונה לצהריים, והכניסה תהיה סגורה בזמן החלפת הצינורות.",
                 align="R")
    p.set_xy(140, 200)
    p.cell(240, 14, "ועד הבית", align="R")
    p.set_text_shaping(True, direction="ltr")
    p.text(60, 280, "Main Street 1, Town 12345, 03-0000000")


def _drawn_lines(out: bytes) -> list[tuple[float, float, float, str]]:
    """(left, right, baseline, text) of each drawn line, top first."""
    from assistant.features.translate.formats.pdf import read_chars
    rows: dict[int, list] = {}
    for c in read_chars(pdfium.PdfDocument(out)[0]):
        if c and c.c.strip():
            rows.setdefault(round(c.y), []).append(c)
    return [(min(c.box[0] for c in cs), max(c.box[2] for c in cs), y, "".join(c.c for c in cs))
            for y, cs in sorted(rows.items(), reverse=True)]


@needs_fonts
def test_a_title_centred_on_the_page_stays_centred_and_a_paragraph_keeps_the_margin():
    """Turned to English, a letter's centred title went to the left edge, taken
    for right-aligned because the text's own middle (pulled left by the footer)
    was not the page's; and a two-line paragraph started mid-page, held by the
    footer's left edge, while the one-line blocks around it reached the margin."""
    out = translate_document(_pdf(_letter, h=300), _Letter(), src="he", tgt="en").data
    lines = [ln for ln in _drawn_lines(out) if "Main" not in ln[3]]
    title = next(ln for ln in lines if "Notice" in ln[3])
    assert abs((title[0] + title[1]) / 2 - 210) < 5, title
    lefts = [ln[0] for ln in lines if ln is not title]
    assert max(lefts) - min(lefts) < 1.5, lines                # one margin: the mirror of 40pt
    assert abs(min(lefts) - 40) < 3, lefts


@needs_fonts
def test_a_sentence_moved_by_the_user_stands_where_it_was_put():
    from assistant.features.translate.formats.pdf import PdfDoc
    data = _pdf(_letter, h=300)
    segs = PdfDoc(data).segments
    title = next(s for s in segs if "לתושבים" in s)
    para = next(s for s in segs if "המים" in s)
    out = translate_document(data, _Letter(), src="he", tgt="en", places={title: "R", para: "C"}).data
    lines = [ln for ln in _drawn_lines(out) if "Main" not in ln[3]]
    t = next(ln for ln in lines if "Notice" in ln[3])
    assert abs(t[1] - 380) < 3, t                              # against the text's right margin
    para_lines = [ln for ln in lines if "Building" not in ln[3] and ln is not t]
    assert all(abs((a + b) / 2 - 210) < 4 for a, b, _, _ in para_lines), para_lines
