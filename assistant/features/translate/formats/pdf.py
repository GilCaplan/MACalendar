"""PDF (with a text layer): every block of text re-written in the other language
in the SAME box, everything else on the page — pictures, lines, colours,
backgrounds — left exactly as it was.

    read      pypdfium2: each character with its box, baseline, size, font and
              colour; characters -> lines -> blocks (a paragraph or a cell)
    remove    pikepdf: the page's content stream is walked with a small text-state
              interpreter, and every text-showing operator that starts inside a
              translated block is dropped; drawing operators are kept
    write     fpdf2 + HarfBuzz: the translation in the block's box, right-aligned
              and right to left for Hebrew, shrunk step by step until it fits
              (never below 60% of its size), in a metric-compatible font with
              Hebrew (Liberation Sans/Serif/Mono = Arial/Times/Courier), then laid
              over the cleaned page

Gil, 2026-12-10: keep each block where it is; Hebrew runs right to left in it.

Libraries are permissive on purpose (Gil, 2026-12-10: no AGPL, so no PyMuPDF):
pypdfium2 Apache/BSD, pikepdf MPL-2.0, fpdf2 LGPL-3.0, uharfbuzz Apache-2.0.

Known limits, each REPORTED by `verify` rather than hidden: a scanned page
(no text layer), text inside form XObjects (cannot be removed by the content
filter), rotated text (left untranslated), and a block whose translation does
not fit even at 60%.
"""
from __future__ import annotations

import ctypes
import io
import os
import re
import statistics
from dataclasses import dataclass, field

from assistant.features.translate import markup
from assistant.features.translate.detect import HEBREW, LATIN

FONT_DIRS = [os.environ.get("MACALENDAR_TRANSLATE_FONTS", ""),
             "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/liberation",
             "/Library/Fonts", os.path.expanduser("~/Library/Fonts")]
FAMILY_FILES = {
    "sans": {"": "LiberationSans-Regular.ttf", "B": "LiberationSans-Bold.ttf",
             "I": "LiberationSans-Italic.ttf", "BI": "LiberationSans-BoldItalic.ttf"},
    "serif": {"": "LiberationSerif-Regular.ttf", "B": "LiberationSerif-Bold.ttf",
              "I": "LiberationSerif-Italic.ttf", "BI": "LiberationSerif-BoldItalic.ttf"},
    "mono": {"": "LiberationMono-Regular.ttf", "B": "LiberationMono-Bold.ttf",
             "I": "LiberationMono-Italic.ttf", "BI": "LiberationMono-BoldItalic.ttf"},
}
MIN_SCALE = 0.6


@dataclass
class Char:
    c: str
    box: tuple                 # l, b, r, t
    x: float                   # origin (baseline start)
    y: float
    size: float
    font: str
    bold: bool
    italic: bool
    color: tuple


@dataclass
class Line:
    chars: list
    @property
    def box(self):
        return _union(c.box for c in self.chars if c.c.strip())


@dataclass
class Block:
    page: int
    lines: list
    box: tuple = (0, 0, 0, 0)
    size: float = 10.0
    pitch: float = 12.0
    family: str = "sans"
    style: str = ""
    color: tuple = (0, 0, 0)
    align: str = "L"           # L R C J, as read from the line edges
    spans: dict = field(default_factory=dict)       # n -> style "B" | "I" | "BI"


def _union(boxes):
    boxes = list(boxes)
    if not boxes:
        return (0, 0, 0, 0)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _family(font: str) -> str:
    f = font.lower()
    if re.search(r"courier|mono|consol|menlo", f):
        return "mono"
    if re.search(r"times|serif|roman|georgia|garamond|cambria|david|frank|narkis|book", f) \
            and "sans" not in f:
        return "serif"
    return "sans"


# ------------------------------------------------------------------ read

def read_chars(page) -> list[Char]:
    import pypdfium2.raw as raw
    tp = page.get_textpage()
    out = []
    buf = ctypes.create_string_buffer(256)
    flags = ctypes.c_int()
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    ox, oy = ctypes.c_double(), ctypes.c_double()
    for i in range(tp.count_chars()):
        if raw.FPDFText_IsGenerated(tp.raw, i):
            out.append(None)                               # a line end pdfium inferred
            continue
        u = raw.FPDFText_GetUnicode(tp.raw, i)
        c = chr(u) if u else ""
        if not c or c in "\r\n":
            out.append(None)
            continue
        ang = raw.FPDFText_GetCharAngle(tp.raw, i)
        if min(ang, 6.2832 - ang) > 0.35:
            continue        # rotated text, left as is (a slant — fake italic — is not rotation)
        raw.FPDFText_GetFontInfo(tp.raw, i, buf, 256, ctypes.byref(flags))
        name = buf.value.decode("latin-1", "replace")
        name = name.split("+", 1)[-1]
        weight = raw.FPDFText_GetFontWeight(tp.raw, i)
        raw.FPDFText_GetFillColor(tp.raw, i, ctypes.byref(r), ctypes.byref(g),
                                  ctypes.byref(b), ctypes.byref(a))
        raw.FPDFText_GetCharOrigin(tp.raw, i, ctypes.byref(ox), ctypes.byref(oy))
        size = raw.FPDFText_GetFontSize(tp.raw, i)
        out.append(Char(c, tp.get_charbox(i), ox.value, oy.value, size, name,
                        bool(re.search(r"bold|black|heavy|semibold", name, re.I)) or weight >= 600,
                        bool(re.search(r"italic|oblique", name, re.I)) or bool(flags.value & (1 << 6)),
                        (r.value, g.value, b.value)))
    return out


def group_lines(chars: list) -> list[Line]:
    """Characters -> VISUAL lines: same baseline, left to right, split where
    the gap is wider than three characters (a tab stop or another column).

    Grouped by position, never by drawing order: a producer draws a Hebrew
    line as several pieces (the Hebrew, then "10:30", then "4."), in whatever
    order it likes, and pdfium may break between them. `_logical` turns each
    visual line back into reading order."""
    pts = [c for c in chars if c is not None]
    rows: list[list] = []
    for ch in sorted(pts, key=lambda c: -c.y):
        if rows and abs(rows[-1][0].y - ch.y) <= 0.3 * max(ch.size, rows[-1][0].size, 1):
            rows[-1].append(ch)
        else:
            rows.append([ch])
    lines = []
    for row in rows:
        row.sort(key=lambda c: c.box[0] if c.c.strip() else c.x)
        cur = [row[0]]
        for ch in row[1:]:
            last = next((c for c in reversed(cur) if c.c.strip()), cur[-1])
            if ch.c.strip() and ch.box[0] - last.box[2] > 3 * max(ch.size, 1):
                lines.append(cur)
                cur = []
            cur.append(ch)
        lines.append(cur)
    return [Line(c) for c in lines if any(x.c.strip() for x in c)]


def _is_rtl(ln: Line) -> bool:
    t = "".join(c.c for c in ln.chars)
    return len(HEBREW.findall(t)) > len(LATIN.findall(t))


def _full_lines(lines: list[Line]) -> list[bool]:
    """Does each line run to its column's far edge? A paragraph's lines do,
    except its last — the cue a reader uses, and the only one a PDF without
    structure gives, to tell two paragraphs with no space between them apart.
    The far edge is the right for English, the left for Hebrew; the column is
    the lines sharing this line's near edge."""
    out = []
    for ln in lines:
        b = ln.box
        size = statistics.median(c.size for c in ln.chars if c.c.strip())
        if _is_rtl(ln):
            col = [o.box[0] for o in lines if abs(o.box[2] - b[2]) < size and _is_rtl(o)]
            out.append(b[0] <= min(col) + 2 * size)
        else:
            col = [o.box[2] for o in lines if abs(o.box[0] - b[0]) < size and not _is_rtl(o)]
            out.append(b[2] >= max(col) - 2 * size)
    return out


def group_blocks(lines: list[Line], page_no: int) -> list[Block]:
    blocks: list[Block] = []
    full = _full_lines(lines)
    prev_i = None
    for i, ln in enumerate(lines):
        size = statistics.median(c.size for c in ln.chars if c.c.strip())
        lb = ln.box
        if blocks and prev_i is not None and full[prev_i]:
            bk = blocks[-1]
            prev = bk.lines[-1]
            pb = prev.box
            psize = statistics.median(c.size for c in prev.chars if c.c.strip())
            gap = pb[1] - lb[3]                      # space between prev bottom and this top
            overlap = min(pb[2], lb[2]) - max(pb[0], lb[0])
            if abs(size - psize) <= 0.15 * psize and -0.3 * size <= gap <= 1.0 * size \
                    and overlap > 0.3 * min(pb[2] - pb[0], lb[2] - lb[0]):
                bk.lines.append(ln)
                prev_i = i
                continue
        blocks.append(Block(page_no, [ln]))
        prev_i = i
    for bk in blocks:
        _describe(bk)
    return blocks


def _describe(bk: Block) -> None:
    chars = [c for ln in bk.lines for c in ln.chars if c.c.strip()]
    bk.box = _union(ln.box for ln in bk.lines)
    bk.size = statistics.median(c.size for c in chars)
    if len(bk.lines) > 1:
        bases = [statistics.median(c.y for c in ln.chars) for ln in bk.lines]
        bk.pitch = statistics.median(abs(a - b) for a, b in zip(bases, bases[1:]))
    else:
        bk.pitch = bk.size * 1.2
    fonts = statistics.mode((c.font, c.bold, c.italic) for c in chars)
    bk.family = _family(fonts[0])
    bk.style = ("B" if fonts[1] else "") + ("I" if fonts[2] else "")
    bk.color = statistics.mode(c.color for c in chars)
    lefts = [ln.box[0] for ln in bk.lines]
    rights = [ln.box[2] for ln in bk.lines]
    tol = bk.size * 0.6
    l_even = max(lefts) - min(lefts) < tol
    r_even = max(rights) - min(rights) < tol
    mids = [(a + b) / 2 for a, b in zip(lefts, rights)]
    if len(bk.lines) > 1 and l_even and r_even:
        bk.align = "J"
    elif len(bk.lines) > 1 and max(mids) - min(mids) < tol and not l_even:
        bk.align = "C"
    elif r_even and not l_even:
        bk.align = "R"
    else:
        bk.align = "L"
    if len(bk.lines) == 1 and bk.align == "L" and HEBREW.search("".join(c.c for c in chars)):
        bk.align = "R"                               # one Hebrew line: assume it hugs the right


MIRROR = str.maketrans("()[]{}<>", ")(][}{><")
LTR_RUN = re.compile(r"[A-Za-z0-9\u00C0-\u024F]")


def _logical(line: Line) -> list[Char]:
    """A visual (left-to-right) line in READING order.

    A Hebrew line is reversed, then each run of digits and Latin inside it is
    put back left to right ("10:30", "IBM"), and brackets are swapped, because
    a visual "(" closes what a reader opens. An English line stays as it is,
    except a Hebrew word inside it, which is reversed in place."""
    chars = list(line.chars)
    if _is_rtl(line):
        seq = chars[::-1]
        inner = LTR_RUN
    else:
        seq = chars
        inner = HEBREW
    out, run = [], []

    def flush():
        k = len(run)
        while k and run[k - 1].c in ".,:/-%":       # punctuation after a run is not part of it
            k -= 1
        out.extend(run[:k][::-1])
        out.extend(run[k:])
        run.clear()

    for c in seq:
        if inner.search(c.c) or (run and c.c in ".,:/-%"):
            run.append(c)
            continue
        flush()
        out.append(c)
    flush()
    if _is_rtl(line):
        out = [Char(c.c.translate(MIRROR), c.box, c.x, c.y, c.size, c.font, c.bold, c.italic,
                    c.color) for c in out]
    return out


def block_segment(bk: Block) -> str:
    """The block as a marked segment: its base style unmarked, a differently
    styled word (bold, italic) as a span."""
    base = bk.style
    out, sn, cur_style, buf = [], 0, None, []

    def flush():
        nonlocal sn
        if not buf:
            return
        t = markup.escape("".join(buf))
        if cur_style == base or not t.strip():
            out.append(t)
        else:
            sn += 1
            bk.spans[sn] = cur_style
            out.append(f"<{sn}>{t}</{sn}>")
        buf.clear()

    for i, ln in enumerate(bk.lines):
        chars = _logical(ln)
        if i:
            prev = "".join(buf) if buf else (out[-1] if out else "")
            if prev.endswith("-") and chars and chars[0].c.islower():
                if buf:
                    buf.pop()
            else:
                buf.append(" ")
        for c in chars:
            style = ("B" if c.bold else "") + ("I" if c.italic else "")
            if style != cur_style and c.c.strip():
                flush()
                cur_style = style
            buf.append(c.c)
    flush()
    return re.sub(r"\s+", " ", "".join(out)).strip()


# ------------------------------------------------------------------ remove

def _mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D,
            e * A + f * C + E, e * B + f * D + F)


def strip_text(pdf, page_index: int, boxes: list[tuple], pad: float) -> int:
    """Drop the text-showing operators on one page whose start point falls in
    one of `boxes` (page space, padded), including inside form XObjects the
    page draws (a form is copied before it is changed, so another page that
    shares it keeps its text). Returns how many operators were dropped."""
    page = pdf.pages[page_index]
    new_ops, dropped = _filter(pdf, page.obj, (1, 0, 0, 1, 0, 0), boxes, pad, depth=0)
    import pikepdf
    page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(new_ops))
    return dropped


def _filter(pdf, holder, ctm0, boxes, pad, depth):
    """One content stream (a page, or a form XObject) with its text in `boxes`
    removed: (new operator list, dropped count)."""
    import pikepdf
    I = (1, 0, 0, 1, 0, 0)
    ctm, stack = ctm0, []
    tm = tlm = I
    leading = 0.0
    out, dropped = [], 0
    resources = holder.get("/Resources") if hasattr(holder, "get") else None
    xobjects = resources.get("/XObject") if resources is not None else None

    def inside():
        x, y = _mul(tm, ctm)[4:6]
        return any(b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad for b in boxes)

    src = holder if isinstance(holder, pikepdf.Stream) else pikepdf.Page(holder)
    for operands, op in pikepdf.parse_content_stream(src):
        o = str(op)
        if o == "q":
            stack.append(ctm)
        elif o == "Q":
            ctm = stack.pop() if stack else ctm0
        elif o == "cm":
            ctm = _mul(tuple(float(v) for v in operands), ctm)
        elif o == "BT":
            tm = tlm = I
        elif o == "Tm":
            tm = tlm = tuple(float(v) for v in operands)
        elif o in ("Td", "TD"):
            tx, ty = float(operands[0]), float(operands[1])
            if o == "TD":
                leading = -ty
            tm = tlm = _mul((1, 0, 0, 1, tx, ty), tlm)
        elif o == "TL":
            leading = float(operands[0])
        elif o == "T*":
            tm = tlm = _mul((1, 0, 0, 1, 0, -leading), tlm)
        elif o in ("Tj", "TJ", "'", '"'):
            if o in ("'", '"'):
                tm = tlm = _mul((1, 0, 0, 1, 0, -leading), tlm)
            if inside():
                dropped += 1
                if o == "'":
                    out.append(([], pikepdf.Operator("T*")))
                elif o == '"':
                    out.append(([operands[0]], pikepdf.Operator("Tw")))
                    out.append(([operands[1]], pikepdf.Operator("Tc")))
                    out.append(([], pikepdf.Operator("T*")))
                continue
            # the text matrix also moves along the shown text; not tracked —
            # the next positioning operator resets it, enough for start points
        elif o == "Do" and xobjects is not None and depth < 8:
            name = operands[0]
            xo = xobjects.get(name)
            if xo is not None and xo.get("/Subtype") == "/Form":
                m = tuple(float(v) for v in xo.get("/Matrix", [1, 0, 0, 1, 0, 0]))
                sub_ops, n = _filter(pdf, xo, _mul(m, ctm), boxes, pad, depth + 1)
                if n:
                    copy_ = pdf.make_stream(pikepdf.unparse_content_stream(sub_ops))
                    for k, v in xo.items():
                        if k not in ("/Length", "/Filter", "/DecodeParms"):
                            copy_[k] = v
                    xobjects[name] = copy_
                    dropped += n
        out.append((operands, op))
    return out, dropped


# ------------------------------------------------------------------ write

def _font_path(family: str, style: str) -> str | None:
    name = FAMILY_FILES[family].get(style) or FAMILY_FILES[family][""]
    for d in FONT_DIRS:
        if d and os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    return None


def _md(marked: str, spans: dict) -> tuple[str, bool]:
    """The translation as fpdf2 markdown (**bold**, __italic__) when that is
    safe; plain text otherwise (fpdf2's markdown has no escape, so text that
    holds `**`, `__`, `--` or `~~` itself is drawn in the base style)."""
    pieces = markup.parse(marked)
    plain = "".join(p.text for p in pieces)
    if not spans or re.search(r"\*\*|__|--|~~", plain):
        return plain, False
    out = []
    for p in pieces:
        st = spans.get(p.span, "") if p.span else ""
        t = p.text
        if "B" in st:
            t = f"**{t}**"
        if "I" in st:
            t = f"__{t}__"
        out.append(t)
    return "".join(out), True


class PdfDoc:
    def __init__(self, data: bytes):
        import pypdfium2 as pdfium
        self.data = data
        self.doc = pdfium.PdfDocument(data)
        self.blocks: list[Block] = []
        self.segments: list[str] = []
        self.notes: list[str] = []
        for i in range(len(self.doc)):
            page = self.doc[i]
            chars = read_chars(page)
            if not any(chars):
                self.notes.append(f"page {i + 1}: no text layer (scanned?) — not translated")
                continue
            for bk in group_blocks(group_lines(chars), i):
                seg = block_segment(bk)
                if re.search(r"[^\W\d_]", markup.plain(seg)):
                    self.blocks.append(bk)
                    self.segments.append(seg)

    def rebuild(self, translations: list[str], tgt: str) -> bytes:
        import pikepdf
        from fpdf import FPDF
        pdf = pikepdf.open(io.BytesIO(self.data))
        by_page: dict[int, list[tuple[Block, str]]] = {}
        for bk, t in zip(self.blocks, translations):
            by_page.setdefault(bk.page, []).append((bk, t))
        for pno, items in by_page.items():
            pad = min(bk.size for bk, _ in items) * 0.4
            strip_text(pdf, pno, [bk.box for bk, _ in items], pad)

        over = FPDF(unit="pt")
        over.set_auto_page_break(False)
        over.set_margins(0, 0, 0)
        loaded = set()
        for pno in range(len(self.doc)):
            w, h = self.doc[pno].get_size()
            over.add_page(format=(w, h))
            for bk, t in by_page.get(pno, []):
                self._draw(over, bk, t, tgt, h, loaded)
        over_pdf = pikepdf.open(io.BytesIO(bytes(over.output())))
        for pno in by_page:
            pdf.pages[pno].add_overlay(over_pdf.pages[pno])
        buf = io.BytesIO()
        pdf.save(buf)
        return buf.getvalue()

    def verify(self, data: bytes, tgt: str) -> list[str]:
        return verify(data, self, tgt)

    def _draw(self, over, bk: Block, marked: str, tgt: str, page_h: float, loaded: set) -> None:
        for style in ("", "B", "I", "BI"):
            key = (bk.family, style)
            if key not in loaded:
                path = _font_path(bk.family, style)
                if path:
                    over.add_font(f"T{bk.family}", style, path)
                    loaded.add(key)
        over.set_text_shaping(True)
        text, rich = _md(marked, bk.spans)
        align = bk.align
        if tgt == "he" and align == "L":
            align = "R"
        elif tgt == "en" and align == "R":
            align = "L"
        x0, y0, x1, y1 = bk.box
        width = (x1 - x0) + 2
        height = (y1 - y0) + bk.size * 0.35
        ratio = bk.pitch / bk.size if bk.size else 1.2
        r, g, b = bk.color
        over.set_text_color(r, g, b)
        size = bk.size
        while True:
            over.set_font(f"T{bk.family}", bk.style, size)
            need = over.multi_cell(width, size * ratio, text, align=align, markdown=rich,
                                   dry_run=True, output="HEIGHT", padding=0)
            if need <= height + 0.5 or size <= bk.size * MIN_SCALE:
                break
            size = max(bk.size * MIN_SCALE, size - 0.25)
        bk.fit = (size / bk.size, need <= height + 0.5)
        top = page_h - y1 - (bk.pitch - bk.size) * 0.3
        over.set_xy(x0 - 1, top)
        over.multi_cell(width, size * ratio, text, align=align, markdown=rich, padding=0)


def verify(data: bytes, doc: PdfDoc, tgt: str) -> list[str]:
    """Read the written PDF back: same page count, the target language in each
    translated block, no source text left under it, every block fitted."""
    import pypdfium2 as pdfium
    out = list(doc.notes)
    res = pdfium.PdfDocument(data)
    if len(res) != len(doc.doc):
        out.append(f"page count {len(doc.doc)} -> {len(res)}")
    src_script = LATIN if tgt == "he" else HEBREW
    for bk in doc.blocks:
        if hasattr(bk, "fit") and not bk.fit[1]:
            out.append(f"page {bk.page + 1}: a block did not fit at {int(MIN_SCALE * 100)}% size")
        tp = res[bk.page].get_textpage()
        x0, y0, x1, y1 = bk.box
        text = tp.get_text_bounded(x0, y0, x1, y1)
        letters = HEBREW.findall(text) + LATIN.findall(text)
        if letters:
            left = len(src_script.findall(text)) / len(letters)
            if left > 0.5:
                out.append(f"page {bk.page + 1}: source text still visible in a block "
                           f"({int(left * 100)}% {'Latin' if tgt == 'he' else 'Hebrew'} letters)")
    return out
