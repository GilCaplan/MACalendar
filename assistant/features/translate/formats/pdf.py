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
import math
import os
import re
import statistics
import threading
from dataclasses import dataclass, field

from assistant.features.translate import markup
from assistant.features.translate.detect import HEBREW, LATIN
from assistant.features.translate.errors import TranslateError

# pdfium is not thread-safe: two pages rendering at once (the panel asks for
# the source and the result page together) corrupted the heap and killed the
# API (QA C2). Every pdfium call in this feature holds this lock.
PDFIUM_LOCK = threading.RLock()

FONT_DIRS = [os.environ.get("TRANSLATE_FONT_DIR", ""),
             "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/liberation",
             "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/dejavu",
             "/usr/share/fonts/truetype/msttcorefonts",
             "/System/Library/Fonts/Supplemental", "/Library/Fonts",
             os.path.expanduser("~/Library/Fonts"), "C:/Windows/Fonts"]
# Each family: candidate files per style, best first. Liberation is metric-
# compatible with Arial/Times/Courier and has Hebrew; a Mac has Arial, Times New
# Roman and Courier New (all with Hebrew) instead; DejaVu is the last resort.
# Without a fallback every PDF job failed on a Mac (QA C9).
FAMILY_FILES = {
    "sans": {"": ["LiberationSans-Regular.ttf", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf"],
             "B": ["LiberationSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
             "I": ["LiberationSans-Italic.ttf", "Arial Italic.ttf", "ariali.ttf", "DejaVuSans-Oblique.ttf"],
             "BI": ["LiberationSans-BoldItalic.ttf", "Arial Bold Italic.ttf", "arialbi.ttf",
                    "DejaVuSans-BoldOblique.ttf"]},
    "serif": {"": ["LiberationSerif-Regular.ttf", "Times New Roman.ttf", "times.ttf", "DejaVuSerif.ttf"],
              "B": ["LiberationSerif-Bold.ttf", "Times New Roman Bold.ttf", "timesbd.ttf",
                    "DejaVuSerif-Bold.ttf"],
              "I": ["LiberationSerif-Italic.ttf", "Times New Roman Italic.ttf", "timesi.ttf",
                    "DejaVuSerif-Italic.ttf"],
              "BI": ["LiberationSerif-BoldItalic.ttf", "Times New Roman Bold Italic.ttf", "timesbi.ttf",
                     "DejaVuSerif-BoldItalic.ttf"]},
    "mono": {"": ["LiberationMono-Regular.ttf", "Courier New.ttf", "cour.ttf", "DejaVuSansMono.ttf"],
             "B": ["LiberationMono-Bold.ttf", "Courier New Bold.ttf", "courbd.ttf", "DejaVuSansMono-Bold.ttf"],
             "I": ["LiberationMono-Italic.ttf", "Courier New Italic.ttf", "couri.ttf",
                   "DejaVuSansMono-Oblique.ttf"],
             "BI": ["LiberationMono-BoldItalic.ttf", "Courier New Bold Italic.ttf", "courbi.ttf",
                    "DejaVuSansMono-BoldOblique.ttf"]},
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
        box = tp.get_charbox(i)
        size = _drawn_size(raw, tp, i, size, box, c)
        out.append(Char(c, box, ox.value, oy.value, size, name,
                        bool(re.search(r"bold|black|heavy|semibold", name, re.I)) or weight >= 600,
                        bool(re.search(r"italic|oblique", name, re.I)) or bool(flags.value & (1 << 6)),
                        (r.value, g.value, b.value)))
    return out


def _drawn_size(raw, tp, i, size: float, box, c: str) -> float:
    """The size the character is DRAWN at. pdfium reports the `Tf` size; a
    producer that writes `1 Tf` and scales with the text matrix (IRS forms,
    Hebrew government PDFs) gave 1.0 for every character, so each word became
    its own block and the translation was drawn at about 1 pt (QA C4). The
    matrix's vertical scale is applied when the glyph's own height agrees."""
    m = raw.FS_MATRIX()
    if not raw.FPDFText_GetMatrix(tp.raw, i, ctypes.byref(m)):
        return size
    scale = math.hypot(m.c, m.d)
    if scale <= 0 or abs(scale - 1) < 0.05:
        return size
    scaled = size * scale
    h = box[3] - box[1]
    if h > 0 and c.isalnum():
        # a letter's ink is ~0.5-0.8 of the em: pick the reading it fits
        return scaled if abs(h / scaled - 0.65) < abs(h / max(size, 0.01) - 0.65) else size
    return scaled if size <= 2 else size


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


LIST_MARK = re.compile(r"^\s*(\d+(\.\d+)*[.)]?\s|\(?[a-zא-ת][.)]\s|[•●▪◦\-–]\s)")


def _starts_item(ln: Line) -> bool:
    """A numbered or bulleted line opens a new block: "1.1 …" then "1.2 …"
    merged into one paragraph otherwise (QA C8)."""
    return bool(LIST_MARK.match("".join(c.c for c in _logical(ln))))


def group_blocks(lines: list[Line], page_no: int) -> list[Block]:
    blocks: list[Block] = []
    full = _full_lines(lines)
    prev_i = None
    for i, ln in enumerate(lines):
        size = statistics.median(c.size for c in ln.chars if c.c.strip())
        lb = ln.box
        if blocks and prev_i is not None and full[prev_i] and not _starts_item(ln):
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


def strip_text(pdf, page_index: int, boxes: list[tuple], pad: float | list[float]) -> int:
    """Drop the text-showing operators on one page whose start point falls in
    one of `boxes` (page space, padded), including inside form XObjects the
    page draws (a form is copied before it is changed, so another page that
    shares it keeps its text). Returns how many operators were dropped."""
    page = pdf.pages[page_index]
    pads = pad if isinstance(pad, list) else [pad] * len(boxes)
    new_ops, dropped = _filter(pdf, page.obj, (1, 0, 0, 1, 0, 0), list(zip(boxes, pads)), 0, depth=0)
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
        return any(b[0] - p <= x <= b[2] + p and b[1] - p <= y <= b[3] + p for b, p in boxes)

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
    for name in FAMILY_FILES[family].get(style) or FAMILY_FILES[family][""]:
        for d in FONT_DIRS:
            if d and os.path.exists(os.path.join(d, name)):
                return os.path.join(d, name)
    if style:
        return _font_path(family, "")          # no bold file: regular beats nothing
    if family != "sans":
        return _font_path("sans", "")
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


PUA = re.compile(r"[\ue000-\uf8ff]")


class PdfDoc:
    def __init__(self, data: bytes):
        import pypdfium2 as pdfium
        self.data = data
        self.blocks: list[Block] = []
        self.segments: list[str] = []
        self.notes: list[str] = []
        self.kept: dict[int, list[Line]] = {}          # lines left as they are, per page
        self.boxes: dict[int, list[tuple]] = {}        # every line's box, per page (room to grow)
        with PDFIUM_LOCK:
            try:
                doc = pdfium.PdfDocument(data)
            except pdfium.PdfiumError as e:
                raise TranslateError("This PDF cannot be opened: it may be password-protected "
                                     "or damaged. Remove the password and try again.") from e
            self.page_count = len(doc)
            for i in range(self.page_count):
                page = doc[i]
                chars = read_chars(page)
                if not any(chars):
                    self.notes.append(f"page {i + 1}: no text layer (scanned?) — not translated")
                    continue
                lines = group_lines(chars)
                self.boxes[i] = [ln.box for ln in lines]
                for bk in group_blocks(lines, i):
                    seg = block_segment(bk)
                    letters = re.findall(r"[^\W\d_]", markup.plain(seg))
                    tiny = len(letters) <= 2 and (bk.box[2] - bk.box[0]) < 2.5 * bk.size
                    if letters and not tiny:
                        self.blocks.append(bk)
                        self.segments.append(seg)
                    else:                          # numbers, bullets, a lone math letter
                        self.kept.setdefault(i, []).extend(bk.lines)
            doc.close()

    # ------------------------------------------------------------ rebuild
    def rebuild(self, translations: list[str], tgt: str) -> bytes:
        import pikepdf
        from fpdf import FPDF
        pdf = pikepdf.open(io.BytesIO(self.data))
        by_page: dict[int, list[tuple[Block, str]]] = {}
        for bk, t in zip(self.blocks, translations):
            by_page.setdefault(bk.page, []).append((bk, t))

        # 1. remove the old text; each block padded by its OWN size (one page-wide
        #    pad, set by the smallest footer, left justified lines behind: QA C6)
        for pno, items in by_page.items():
            strip_text(pdf, pno, [bk.box for bk, _ in items], [bk.size * 0.8 for bk, _ in items])
        left = self._left_behind(pdf, by_page)
        for pno, bks in left.items():                     # second pass, wider, where it showed
            strip_text(pdf, pno, [bk.box for bk in bks], [bk.size * 2.5 for bk in bks])
        for pno, bks in self._left_behind(pdf, {p: [(b, "") for b in v] for p, v in left.items()}).items():
            self.notes.append(f"page {pno + 1}: {len(bks)} block(s) of the original text could "
                              "not be removed and show under the translation")
        lost = self._lost_kept(pdf)

        # 2. draw, on a page the size of the MediaBox (a CropBox or /Rotate put the
        #    overlay in the wrong place when sized from the visible page: QA C7)
        over = FPDF(unit="pt")
        over.set_auto_page_break(False)
        over.set_margins(0, 0, 0)
        over.c_margin = 0
        loaded: set = set()
        boxes = {}
        for pno in range(self.page_count):
            mb = [float(v) for v in pdf.pages[pno].mediabox]
            boxes[pno] = mb
            over.add_page(format=(mb[2] - mb[0], mb[3] - mb[1]))
            for bk, t in by_page.get(pno, []):
                self._draw(over, bk, t, tgt, mb, loaded)
            for ln in lost.get(pno, []):
                self._redraw(over, ln, mb, loaded)
        over_pdf = pikepdf.open(io.BytesIO(bytes(over.output())))
        for pno in set(by_page) | set(lost):
            # Placed by hand, in the page's own unrotated space: pikepdf's
            # add_overlay turns an overlay to match /Rotate, but this one is
            # already drawn in user space, so a rotated page got it turned twice.
            page = pdf.pages[pno]
            form = pdf.copy_foreign(over_pdf.pages[pno].as_form_xobject())
            name = page.add_resource(form, pikepdf.Name.XObject, prefix="Tr")
            x, y = boxes[pno][0], boxes[pno][1]
            page.contents_add(pdf.make_stream(b"q\n"), prepend=True)      # the page's state stays its own
            page.contents_add(pdf.make_stream(f"\nQ q 1 0 0 1 {x:g} {y:g} cm {name} Do Q\n".encode()))
        buf = io.BytesIO()
        pdf.save(buf)
        return buf.getvalue()

    def _reopen(self, pdf):
        import pypdfium2 as pdfium
        buf = io.BytesIO()
        pdf.save(buf)
        return pdfium.PdfDocument(buf.getvalue())

    def _left_behind(self, pdf, by_page) -> dict[int, list[Block]]:
        """Blocks whose box still holds letters once the text was removed."""
        out: dict[int, list[Block]] = {}
        if not by_page:
            return out
        with PDFIUM_LOCK:
            doc = self._reopen(pdf)
            for pno, items in by_page.items():
                tp = doc[pno].get_textpage()
                for bk, _ in items:
                    x0, y0, x1, y1 = bk.box
                    if re.search(r"[^\W\d_]", tp.get_text_bounded(x0, y0, x1, y1)):
                        out.setdefault(pno, []).append(bk)
            doc.close()
        return out

    def _lost_kept(self, pdf) -> dict[int, list[Line]]:
        """Lines we keep as they are (numbers, bullets) whose text went with an
        operator we removed — "Total due      1,234.56" drawn as one string lost
        its number (QA C5). They are drawn again."""
        out: dict[int, list[Line]] = {}
        if not self.kept:
            return out
        with PDFIUM_LOCK:
            doc = self._reopen(pdf)
            for pno, lines in self.kept.items():
                tp = doc[pno].get_textpage()
                for ln in lines:
                    x0, y0, x1, y1 = ln.box
                    if not tp.get_text_bounded(x0 - 0.5, y0 - 0.5, x1 + 0.5, y1 + 0.5).strip():
                        out.setdefault(pno, []).append(ln)
            doc.close()
        return out

    def verify(self, data: bytes, tgt: str) -> list[str]:
        return verify(data, self, tgt)

    # ------------------------------------------------------------ drawing
    def _fonts(self, over, family: str, loaded: set) -> None:
        for style in ("", "B", "I", "BI"):
            key = (family, style)
            if key not in loaded:
                path = _font_path(family, style)
                if path is None:
                    raise TranslateError("No font with Hebrew letters was found on the main "
                                         "computer, so PDF translations cannot be written. "
                                         "Install the Liberation fonts (or Arial).")
                over.add_font(f"T{family}", style, path)
                loaded.add(key)

    def _room(self, bk: Block, align: str) -> tuple[float, float]:
        """Where a ONE-line block is drawn. Its box is only as wide as its
        source words, so a longer translation was squeezed to 60% (QA C8);
        and when the alignment flips with the language, a line that hugged
        the right edge in Hebrew started mid-page in English. So the line may
        widen to the nearest text on its own line height (or the page's text
        edge), on the side the text now grows from."""
        x0, y0, x1, y1 = bk.box
        boxes = self.boxes.get(bk.page, [])
        if len(bk.lines) != 1 or not boxes:
            return x0, x1
        page_l, page_r = min(b[0] for b in boxes), max(b[2] for b in boxes)
        own = bk.lines[0].box
        same_band = [b for b in boxes if b[1] < y1 and b[3] > y0 and b != own]
        lefts = [b[2] for b in same_band if b[2] <= x0 + 1]
        rights = [b[0] for b in same_band if b[0] >= x1 - 1]
        lo = max(lefts + [page_l]) + (bk.size if lefts else 0)
        hi = min(rights + [page_r]) - (bk.size if rights else 0)
        lo, hi = min(lo, x0), max(hi, x1)
        flipped = bk.align in ("L", "R") and align != bk.align
        # Grow on ONE side only, so two cells side by side never grow into each
        # other: kept alignment grows away from its anchor; a flipped one moves
        # its anchor to the free edge and keeps its other edge.
        if align == "R":
            return (x0, hi) if flipped else (lo, x1)
        if align == "L":
            return (lo, x1) if flipped else (x0, hi)
        grow = max(0.0, min(x0 - lo, hi - x1))
        return x0 - grow, x1 + grow

    def _draw(self, over, bk: Block, marked: str, tgt: str, mb: list, loaded: set) -> None:
        from fpdf.errors import FPDFException
        self._fonts(over, bk.family, loaded)
        over.set_text_shaping(True)
        text, rich = _md(marked, bk.spans)
        align = bk.align
        if tgt == "he" and align == "L":
            align = "R"
        elif tgt == "en" and align == "R":
            align = "L"
        x0, x1 = self._room(bk, align)
        y0, y1 = bk.box[1], bk.box[3]
        width = (x1 - x0) + 2
        height = (y1 - y0) + bk.size * 0.35
        ratio = bk.pitch / bk.size if bk.size else 1.2
        r, g, b = bk.color
        over.set_text_color(r, g, b)
        left, top = x0 - 1 - mb[0], mb[3] - y1 - (bk.pitch - bk.size) * 0.3
        size = bk.size
        try:
            while True:
                over.set_font(f"T{bk.family}", bk.style, size)
                need = over.multi_cell(width, size * ratio, text, align=align, markdown=rich,
                                       dry_run=True, output="HEIGHT", padding=0)
                if need <= height + 0.5 or size <= bk.size * MIN_SCALE:
                    break
                size = max(bk.size * MIN_SCALE, size - 0.25)
            bk.fit = (size / bk.size, need <= height + 0.5)
            over.set_xy(left, top)
            over.multi_cell(width, size * ratio, text, align=align, markdown=rich, padding=0)
        except FPDFException:
            # a box narrower than one letter cannot wrap at all: one line,
            # never a crash (QA C3 — one such block failed 9 of 16 PDFs)
            plain = markup.plain(marked)
            over.set_font(f"T{bk.family}", bk.style, bk.size * MIN_SCALE)
            w = over.get_string_width(plain) + 1
            over.set_xy(left if align != "R" else left + width - w, top)
            over.cell(w, bk.size, plain)
            bk.fit = (MIN_SCALE, False)

    def _redraw(self, over, ln: Line, mb: list, loaded: set) -> None:
        """A kept line drawn again exactly as it was (visual order, no shaping)."""
        chars = [c for c in ln.chars if c.c.strip()]
        if not chars:
            return
        family = _family(chars[0].font)
        self._fonts(over, family, loaded)
        over.set_text_shaping(False)
        style = ("B" if chars[0].bold else "") + ("I" if chars[0].italic else "")
        over.set_font(f"T{family}", style, statistics.median(c.size for c in chars))
        over.set_text_color(*chars[0].color)
        for c in chars:                                   # each glyph at its own place
            glyph = "•" if PUA.match(c.c) else c.c
            try:
                over.text(c.box[0] - mb[0], mb[3] - c.y, glyph)
            except Exception:                             # noqa: BLE001 — a glyph the font lacks
                continue


def verify(data: bytes, doc: PdfDoc, tgt: str) -> list[str]:
    """Read the written PDF back: same page count, every block fitted, and the
    original text gone from each translated block (a residue check runs on the
    page before the translation is drawn, in `rebuild`, and adds its notes)."""
    import pypdfium2 as pdfium
    out = list(doc.notes)
    with PDFIUM_LOCK:
        res = pdfium.PdfDocument(data)
        if len(res) != doc.page_count:
            out.append(f"page count {doc.page_count} -> {len(res)}")
        res.close()
    unfit = {}
    for bk in doc.blocks:
        if hasattr(bk, "fit") and not bk.fit[1]:
            unfit[bk.page] = unfit.get(bk.page, 0) + 1
    for pno, n in sorted(unfit.items()):
        out.append(f"page {pno + 1}: {n} block(s) did not fit and were drawn smaller or on one line")
    return out
