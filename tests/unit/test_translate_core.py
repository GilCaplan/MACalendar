"""The Translate chain without a model: markup, detection, checks, the Word
handler's round trip, right-to-left, and the repair path.

Every document here is built in the test from invented text; no real file."""
from __future__ import annotations

import copy
import io
import shutil
import subprocess
import zipfile

import pytest
from lxml import etree

from assistant.features.translate import checks, markup
from assistant.features.translate.chain import translate_document
from assistant.features.translate.detect import detect_format
from assistant.features.translate.formats.docx import TEXT_PARTS, W, w
from assistant.features.translate.formats.runs import look_key
from assistant.features.translate.languages import identify
from assistant.features.translate.translators import Cached, Identity, Pseudo, Translator

NS = f'xmlns:w="{W}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def char_looks(data: bytes) -> list[list[tuple[str, bytes]]]:
    """Per paragraph with text: each character with its look (rPr, minus the
    direction marks this module adds). The identity test's invariant: a
    round trip must give every character back the look it had."""
    z = zipfile.ZipFile(io.BytesIO(data))
    out = []
    for name in sorted(n for n in z.namelist() if TEXT_PARTS.match(n)):
        root = etree.fromstring(z.read(name))
        for p in root.iter(w("p")):
            row = []
            for r in p.iter(w("r")):
                rpr = r.find(w("rPr"))
                rpr = copy.deepcopy(rpr) if rpr is not None else None
                if rpr is not None:
                    for n in ("rtl", "bCs", "iCs", "szCs", "lang"):
                        el = rpr.find(w(n))
                        if el is not None:
                            rpr.remove(el)
                    f = rpr.find(w("rFonts"))
                    if f is not None:
                        f.attrib.pop(w("cs"), None)
                    if not len(rpr) and not rpr.attrib:
                        rpr = None
                k = look_key(rpr)
                for t in r.findall(w("t")):
                    row.extend((c, k) for c in (t.text or ""))
            if row:
                out.append(row)
    return out


def make_docx(body: str, header: str | None = None) -> bytes:
    """A minimal valid .docx around `body` (w:body children)."""
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          + ('<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>' if header else "")
          + '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rIdLink" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.org/" TargetMode="External"/>'
             + ('<Relationship Id="rIdH" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>' if header else "")
             + '</Relationships>')
    sect = ('<w:sectPr>' + ('<w:headerReference w:type="default" r:id="rIdH"/>' if header else "")
            + '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{body}{sect}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/_rels/document.xml.rels", drels)
        z.writestr("word/document.xml", doc)
        if header:
            z.writestr("word/header1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {NS}>{header}</w:hdr>')
    return buf.getvalue()


def r(text, rpr=""):
    return f'<w:r>{f"<w:rPr>{rpr}</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{text}</w:t></w:r>'


SAMPLE = (
    "<w:p>" + r("The meeting is on ") + r("Tuesday", "<w:b/>") + r(" at 10:30 in room 4.") + "</w:p>"
    "<w:p>" + r("Read the ") + '<w:hyperlink r:id="rIdLink">' + r("full report", '<w:u w:val="single"/>')
    + "</w:hyperlink>" + r(" before") + '<w:proofErr w:type="spellStart"/>' + r(" then.") + "</w:p>"
    "<w:p>" + r("Name:") + "<w:r><w:tab/></w:r>" + r("Dana", "<w:i/>") + "</w:p>"
    "<w:p>" + r("Page ")
    + '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
    + '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + r("1") + '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    + r(" of the draft") + "</w:p>"
    "<w:p>" + r("2026") + "</w:p>"
    "<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w='4000'/></w:tblGrid><w:tr><w:tc><w:tcPr><w:tcW w:w='4000' w:type='dxa'/></w:tcPr>"
    "<w:p>" + r("Budget for 3 &lt;teams&gt; &amp; more") + "</w:p></w:tc></w:tr></w:tbl>"
)


def parts(data: bytes) -> dict[str, bytes]:
    z = zipfile.ZipFile(io.BytesIO(data))
    return {n: z.read(n) for n in z.namelist()}


def paras(data: bytes, part="word/document.xml"):
    return list(etree.fromstring(parts(data)[part]).iter(f"{{{W}}}p"))


# ------------------------------------------------------------------ markup

def test_markup_parse_and_marks():
    s = "Hi <1>bold</1> and <x2/> &lt;tag&gt;"
    ps = markup.parse(s)
    assert [(p.text, p.span, p.atom) for p in ps] == [
        ("Hi ", None, None), ("bold", 1, None), (" and ", None, None),
        ("", None, 2), (" <tag>", None, None)]
    assert markup.plain(s) == "Hi bold and  <tag>"
    assert markup.marks_intact(s, "<x2/> שלום <1>מודגש</1>")
    assert not markup.marks_intact(s, "<1>מודגש</1>")                  # atom lost
    assert not markup.marks_intact(s, "<1>a</1><1>b</1><x2/>")           # span doubled
    assert not markup.marks_intact("<1>a<2>b</2></1>", "<1>a<2>b</1></2>")   # crossed
    assert markup.strip_to_atoms("<1>a</1> <x3/> b") == "a <x3/> b"


def test_detect_format_and_language():
    assert detect_format(make_docx(SAMPLE)) == "docx"
    assert detect_format(b"%PDF-1.7 ...") == "pdf"
    assert detect_format("שלום\nעולם".encode()) == "txt"
    assert identify("ד\"ר כהן הגיע ב-10:00 ל-IBM") == "he"
    assert identify("Meet Dr. Cohen at 10") == "en"
    assert identify("12:30") is None


def test_checks_name_the_problem():
    assert checks.problems("Room <1>4</1> at 10:30", "חדר <1>4</1> ב-10:30", "he") == []
    assert "numbers" in checks.problems("Room 4 at 10:30", "חדר ארבע", "he")
    assert "marks" in checks.problems("a <1>b</1>", "א ב", "he")
    assert "script" in checks.problems("good morning to you all", "good morning to you all", "he")
    assert checks.problems("x y", "", "he") == ["empty"]
    assert checks.problems("1,000 people", "1000 אנשים", "he") == []


# ------------------------------------------------------------------ docx

def test_docx_segments_carry_spans_and_atoms():
    from assistant.features.translate.formats.docx import DocxDoc
    doc = DocxDoc(make_docx(SAMPLE))
    assert doc.segments == [
        "The meeting is on <1>Tuesday</1> at 10:30 in room 4.",
        "Read the <1>full report</1> before then.",
        "Name:<x1/><1>Dana</1>",
        "Page <x1/> of the draft",
        "Budget for 3 &lt;teams&gt; &amp; more",
    ]   # "2026" alone has no words and is left untouched


def test_docx_identity_round_trip_keeps_every_character_and_look():
    src = make_docx(SAMPLE, header="<w:p>" + r("Quarterly ") + r("draft", "<w:b/>") + "</w:p>")
    res = translate_document(src, Identity(), src="en", tgt="en")
    assert res.flagged == []
    assert char_looks(res.data) == char_looks(src)
    a, b = parts(src), parts(res.data)
    assert a.keys() == b.keys()
    assert a["word/_rels/document.xml.rels"] == b["word/_rels/document.xml.rels"]   # untouched part, same bytes
    body = b["word/document.xml"].decode()
    assert "<w:tab/>" in body and "PAGE" in body and 'r:id="rIdLink"' in body
    assert "proofErr" not in body


def test_docx_to_hebrew_is_right_to_left_with_complex_script_look():
    res = translate_document(make_docx(SAMPLE), Pseudo(), src="en", tgt="he")
    assert res.tgt == "he" and res.flagged == []
    ps = paras(res.data)
    texts = ["".join(t.text or "" for t in p.iter(f"{{{W}}}t")) for p in ps]
    for p, text in zip(ps, texts):
        if any("֐" <= c <= "׿" for c in text):
            assert p.find(f"{{{W}}}pPr/{{{W}}}bidi") is not None
            for run in p.iter(f"{{{W}}}r"):
                rt = "".join(t.text or "" for t in run.iter(f"{{{W}}}t"))
                if any(c.isalpha() for c in rt):        # a field's "1" is an atom, left as is
                    assert run.find(f"{{{W}}}rPr/{{{W}}}rtl") is not None
    bold = [run for run in ps[0].iter(f"{{{W}}}r") if run.find(f"{{{W}}}rPr/{{{W}}}b") is not None]
    assert bold and bold[0].find(f"{{{W}}}rPr/{{{W}}}bCs") is not None   # Word draws Hebrew bold from bCs
    assert texts[4] == "2026"                                            # untouched
    assert "10:30" in texts[0] and "4" in texts[0]
    # schema order kept: bidi after pStyle-ish items, rtl after sz-ish items
    rpr = bold[0].find(f"{{{W}}}rPr")
    names = [etree.QName(c).localname for c in rpr]
    assert names.index("b") < names.index("bCs") < names.index("rtl") < names.index("lang")


def test_docx_back_to_english_removes_direction():
    he = translate_document(make_docx(SAMPLE), Pseudo(), src="en", tgt="he").data
    en = translate_document(he, Pseudo(), src="he", tgt="en").data
    body = parts(en)["word/document.xml"].decode()
    # switched OFF explicitly, so a style's w:bidi cannot turn it back on (QA C10)
    assert "<w:bidi/>" not in body and "<w:rtl/>" not in body
    assert '<w:bidi w:val="0"/>' in body


class DropsMarks(Translator):
    """Translates, but loses every span and the first atom."""
    name = "drops-marks"

    def translate(self, batch, src, tgt, notes=None):
        return [Pseudo._one(markup.strip_to_atoms(s).replace("<x1/>", ""), src, tgt) for s in batch]


def test_lost_marks_are_repaired_reported_and_atoms_never_dropped():
    res = translate_document(make_docx(SAMPLE), DropsMarks(), src="en", tgt="he")
    assert res.flagged, "a translation that lost its marks must be reported"
    assert all(f["fix"] == "formatting dropped" for f in res.flagged)
    body = parts(res.data)["word/document.xml"].decode()
    assert "<w:tab/>" in body and "PAGE" in body       # the atoms came back anyway


def test_cache_makes_a_rerun_free_and_identical(tmp_path):
    calls = []

    class Counting(Pseudo):
        name = "counting"

        def translate(self, batch, src, tgt, notes=None):
            calls.append(len(batch))
            return super().translate(batch, src, tgt, notes)

    t = Cached(Counting(), tmp_path / "cache.db")
    doc = make_docx(SAMPLE)          # made once: two zips made a second apart differ in their dates
    first = translate_document(doc, t, src="en", tgt="he").data
    n = len(calls)
    second = translate_document(doc, t, src="en", tgt="he").data
    assert len(calls) == n and first == second


def test_text_file_keeps_lines_and_blank_lines():
    src = "﻿Title line\n\n  indented line\r\n12:00\n".encode()
    res = translate_document(src, Pseudo(), src="en", tgt="he")
    out = res.data.decode("utf-8")
    assert out.startswith("﻿")
    lines = out[1:].split("\n")
    assert lines[1] == "" and lines[2].startswith("  ") and lines[2].endswith("\r")
    assert lines[3] == "12:00"
    assert identify(lines[0]) == "he"


# ------------------------------------------------------------------ rendered

@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_rendered_hebrew_paragraph_sits_on_the_right(tmp_path):
    """Render the Hebrew .docx with LibreOffice and read where the text landed:
    a right-to-left paragraph must start at the RIGHT margin, not the left."""
    pdfium = pytest.importorskip("pypdfium2")
    body = "<w:p>" + r("A short line about the weekly plan") + "</w:p>"
    he = translate_document(make_docx(body), Pseudo(), src="en", tgt="he").data
    (tmp_path / "he.docx").write_bytes(he)
    subprocess.run(["soffice", "--headless", f"-env:UserInstallation=file://{tmp_path}/lo",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "he.docx")],
                   check=True, capture_output=True, timeout=120)
    pdf = pdfium.PdfDocument(str(tmp_path / "he.pdf"))
    page = pdf[0]
    width = page.get_width()
    tp = page.get_textpage()
    boxes = [tp.get_charbox(i) for i in range(tp.count_chars()) if tp.get_text_range(i, 1).strip()]
    right = max(b[2] for b in boxes)
    left = min(b[0] for b in boxes)
    margin = 1440 / 20          # twips -> points
    assert abs((width - margin) - right) < 6, (left, right, width)
    assert left > margin + 20                   # short line: it does NOT start on the left


# ---------------------------------------------------------------- QA phase 1 regressions

def test_numbers_keep_their_points_and_colons():
    """QA C23: 3.5 -> 35, 10:30 -> 10.30 and 12/05 -> 1205 all passed the check."""
    assert "numbers" in checks.problems("It costs 3.5 dollars", "זה עולה 35 דולר", "he")
    assert "numbers" in checks.problems("At 10:30 sharp", "ב-10.30 בדיוק", "he")
    assert checks.problems("1,000 people", "1000 אנשים", "he") == []
    assert checks.problems("3,5 kg", "3.5 ק\"ג", "he") == []


def test_the_cache_never_keeps_an_answer_the_checks_rejected(tmp_path):
    """QA C16: the retry the chain threw away was cached, so a rerun gave it."""
    class Flaky(Translator):
        name = "flaky"

        def translate(self, batch, src, tgt, notes=None):
            # the first answer lost its marks; the retry (with notes) is worse:
            # still English. The chain keeps a repaired first answer, and the
            # cache must give THAT back on a rerun, not the rejected retry.
            return ["hello world" if notes else "שלום עולם" for _ in batch]
    t = Cached(Flaky(), tmp_path / "c.db")
    doc = make_docx("<w:p>" + r("Hello ") + r("world", "<w:b/>") + "</w:p>")
    a = translate_document(doc, t, src="en", tgt="he").data
    b = translate_document(doc, t, src="en", tgt="he").data
    assert a == b


def test_legacy_and_macro_office_files_are_recognised():
    """QA C18: every OLE file was called "doc" (so .xls and .ppt failed), and
    .docm/.xlsm/.dotx were refused."""
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
    assert detect_format(ole + "Workbook".encode("utf-16-le")) == "xls"
    assert detect_format(ole + "PowerPoint Document".encode("utf-16-le")) == "ppt"
    assert detect_format(ole + "WordDocument".encode("utf-16-le")) == "doc"
    macro = make_docx(SAMPLE).replace(
        b"wordprocessingml.document.main", b"ms-word.document.macroEnabled.main")
    assert detect_format(macro) == "docx"


def test_hebrew_text_in_the_old_windows_code_page_is_read():
    """QA C19: cp1255 under 4 KB was refused; over 4 KB it crashed."""
    small = "שלום עולם\nשורה שנייה\n".encode("cp1255")
    big = ("שורה בעברית " * 50 + "\n").encode("cp1255") * 10
    for data in (small, big, "שלום\n".encode("utf-16")):
        assert detect_format(data) == "txt"
        res = translate_document(data, Pseudo(), src="he", tgt="en")
        assert identify(res.data.decode("utf-8")) == "en"



def test_english_paragraphs_are_left_to_right_even_when_the_style_says_rtl():
    """QA C10: a Hebrew file's Normal style carried w:bidi; English paragraphs
    inherited it and their full stops landed at the wrong end."""
    body = "<w:p>" + r("שלום לכולם, זו פסקה בעברית.") + "</w:p>"
    en = translate_document(make_docx(body), Pseudo(), src="he", tgt="en").data
    p = paras(en)[0]
    assert p.find(f"{{{W}}}pPr/{{{W}}}bidi").get(f"{{{W}}}val") == "0"


def test_tracked_insertions_smart_tags_and_content_controls_are_translated():
    """QA C14: their text stayed English (it was carried as an atom)."""
    body = ("<w:p>" + r("Start of the sentence ")
            + '<w:ins w:id="1" w:author="A" w:date="2026-01-01T00:00:00Z">' + r("inserted words") + "</w:ins>"
            + r(" then ")
            + '<w:smartTag w:uri="u" w:element="place">' + r("Springfield") + "</w:smartTag>"
            + r(" and ")
            + "<w:sdt><w:sdtPr><w:alias w:val='Name'/></w:sdtPr><w:sdtContent>" + r("a control")
            + "</w:sdtContent></w:sdt></w:p>")
    he = translate_document(make_docx(body), Pseudo(), src="en", tgt="he").data
    xml = parts(he)["word/document.xml"].decode()
    assert "inserted" not in xml and "Springfield" not in xml and "control" not in xml
    assert "<w:ins " in xml and "<w:smartTag " in xml and "<w:sdtPr>" in xml   # wrappers kept


def test_spell_check_and_language_marks_make_no_spans():
    """QA C22: 65% of spans differed from the base only by lang/noProof/dirty;
    each was a tag the model had to carry."""
    from assistant.features.translate.formats.docx import DocxDoc
    body = ("<w:p>" + r("Plain words ") + r("more words", '<w:lang w:val="en-GB"/><w:noProof/>')
            + r(" and the end") + "</w:p>")
    assert DocxDoc(make_docx(body)).segments == ["Plain words more words and the end"]



def test_lines_already_in_the_target_language_are_not_sent():
    """QA S6: a bilingual form's English half went to the model to be
    'translated' into English."""
    seen = []

    class Rec(Pseudo):
        name = "rec"

        def translate(self, batch, src, tgt, notes=None):
            seen.extend(batch)
            return super().translate(batch, src, tgt, notes)
    data = "שורה ראשונה בעברית\nAlready English line\nשורה שנייה\n".encode()
    res = translate_document(data, Rec(), src="he", tgt="en")
    assert "Already English line" not in seen
    assert "Already English line" in res.data.decode()


def test_each_segment_is_its_own_model_call_with_neighbours_as_context(monkeypatch):
    """The first real document came back shifted: with 12 numbered segments a
    call, block 14 got block 15's translation and one block vanished, and
    every check passed. One segment per call cannot land on the wrong one."""
    from assistant.features.translate.translators import Ollama
    seen = []

    def fake(self, item, before, after, src, tgt, note):
        seen.append((before, item, after))
        return f"T({item})"
    monkeypatch.setattr(Ollama, "_ask_one", fake)
    out = Ollama("m").translate(["a one", "b two", "c three"], "en", "he")
    assert out == ["T(a one)", "T(b two)", "T(c three)"]
    assert seen[1] == ("a one", "b two", "c three") and seen[0][0] == "" and seen[2][2] == ""


def test_a_closing_mark_the_model_left_unfinished_is_finished():
    """"South Africa.</2 The hospital": the "</2" stood in the finished Word file and the bold was lost."""
    from assistant.features.translate import markup
    source = "<1>אב</1> ג <2>דה.</2> בית"
    got = markup.tidy(source, "<1>A</1> b <2>South.</2 The house")
    assert got == "<1>A</1> b <2>South.</2> The house" and markup.marks_intact(source, got)
    assert markup.tidy("אב", "a </3 b") == "a b"
    assert markup.tidy("אב", "under <2 hours") == "under <2 hours"          # the text's own
    assert markup.tidy("א <x12/> ב", "a <x12 b") == "a <x12/> b"
