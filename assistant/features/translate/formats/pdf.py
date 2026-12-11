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
from dataclasses import dataclass, field, replace

from assistant.features.translate import markup
from assistant.features.translate.detect import HEBREW, LATIN
from assistant.features.translate.errors import TranslateError
from assistant.features.translate.lists import split_letter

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
    under: bool = False

    @property
    def style(self) -> str:
        return ("B" if self.bold else "") + ("I" if self.italic else "") + ("U" if self.under else "")


@dataclass
class Line:
    chars: list
    rtl: bool | None = None    # set for a line with no letters: it reads as its page does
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
    marker: object = None                           # the Line of its bullet or list letter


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


def read_rules(page) -> list[tuple]:
    """Boxes of the page's drawn paths (cell borders, bars, rules): text may
    grow into free space, never across one of these."""
    import pypdfium2.raw as raw
    out = []
    for obj in page.get_objects(filter=(raw.FPDF_PAGEOBJ_PATH,), max_depth=1):
        l, b, r, t = (ctypes.c_float() for _ in range(4))
        if raw.FPDFPageObj_GetBounds(obj.raw, *(ctypes.byref(v) for v in (l, b, r, t))) \
                and max(r.value - l.value, t.value - b.value) > 6:
            out.append((l.value, b.value, r.value, t.value))
    return out[:4000]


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


def top_colour(page, bk) -> tuple:
    """A pale block's real colour. A heading with a shadow is drawn twice and
    pdfium's text keeps only the first copy, the grey shadow; the last text
    object drawn over the same spot is the one a reader sees."""
    import pypdfium2.raw as raw
    ch = next(c for c in bk.lines[0].chars if c.c.strip())
    x, y = (ch.box[0] + ch.box[2]) / 2, (ch.box[1] + ch.box[3]) / 2
    best = bk.color
    for obj in page.get_objects(filter=(raw.FPDF_PAGEOBJ_TEXT,), max_depth=1):
        l, b, r, t = (ctypes.c_float() for _ in range(4))
        if not raw.FPDFPageObj_GetBounds(obj.raw, *(ctypes.byref(v) for v in (l, b, r, t))):
            continue
        if l.value <= x <= r.value and b.value <= y <= t.value:
            c = [ctypes.c_uint() for _ in range(4)]
            if raw.FPDFPageObj_GetFillColor(obj.raw, *(ctypes.byref(v) for v in c)):
                best = tuple(v.value for v in c[:3])
    return best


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
    if ln.rtl is not None:
        return ln.rtl
    t = "".join(c.c for c in ln.chars)
    return len(HEBREW.findall(t)) > len(LATIN.findall(t))


def _size(ln: Line) -> float:
    return statistics.median(c.size for c in ln.chars if c.c.strip())


def _text(ln: Line) -> str:
    return "".join(c.c for c in _logical(ln)).strip()


def _slack(lines: list[Line]) -> list[float]:
    """How far each line stops short of its column's far edge: the right for
    English, the left for Hebrew. The column is the lines sharing this line's
    near edge, give or take an indent, within a few lines of it: an indented
    list is its own column, not the page's."""
    out = []
    for ln in lines:
        b, size, r = ln.box, _size(ln), _is_rtl(ln)
        if r:
            col = [o.box[0] for o in lines if _is_rtl(o) and abs(o.box[2] - b[2]) < 4 * size
                   and abs(o.box[1] - b[1]) < 8 * size]
            out.append(b[0] - min(col))
        else:
            col = [o.box[2] for o in lines if not _is_rtl(o) and abs(o.box[0] - b[0]) < 4 * size
                   and abs(o.box[1] - b[1]) < 8 * size]
            out.append(max(col) - b[2])
    return out


def _wraps(prev: Line, slack: float, nxt: Line) -> bool:
    """Was the break between these two lines a wrap, not a paragraph's end? A
    line ends early only when the next word did not fit: the one cue a PDF
    without structure gives to tell paragraphs with no space between them
    apart. A line ending in a hyphen always goes on."""
    if _text(prev).endswith("-") or slack <= 2 * _size(prev):
        return True
    word = []
    for c in _logical(nxt):
        if c.c.strip():
            word.append(c.box)
        elif word:
            break
    w = _union(word)
    return slack < (w[2] - w[0]) + 0.3 * _size(prev)


PUA = re.compile(r"[\ue000-\uf8ff]")
SYMBOL = re.compile(r"[\ue000-\uf8ff□■❏❑❒☐☑☒]")
# Wingdings boxes, empty and ticked; any other symbol-font glyph is a bullet
BOXES = {**dict.fromkeys("\uf06f\uf070\uf071\uf072\uf0a8□❏❑❒☐", "□"),
         **dict.fromkeys("\uf0fe\uf0fd\uf06e■☑☒", "■")}


SHORT = set("no or of to in on by at if is it we he me my us am pm do go up so as be an".split())


def _short_word(letters: str) -> bool:
    """Two letters that are a word ("כן", "no"), not a formula's "xy"."""
    return len(letters) == 2 and (bool(HEBREW.match(letters)) or letters.lower() in SHORT)


def _glyph(text: str) -> str:
    """A symbol-font character as one the output font can draw."""
    return "".join(BOXES.get(c) or ("•" if PUA.match(c) else c) for c in text)


LIST_MARK = re.compile(r"^\s*(\d{1,3}[.)]\s|\(?[a-zא-ת][.)]\s|[•●▪◦\-–]\s)")
NUMBERED = re.compile(r"^\s*\d+(\.\d+)+[.)]?\s")
MARKER = re.compile(r"^(\(?[א-תa-z\d]{1,2}[.)]|[•●▪◦■□➢➤\uf000-\uf0ff])$")


def _starts_item(ln: Line, prev: Line) -> bool:
    """A numbered or bulleted line opens a new block: "1.1 …" then "1.2 …"
    merged into one paragraph otherwise (QA C8). A bare "35.252 …" only does so
    after a finished sentence: a law's text wraps onto such a number too."""
    t = _text(ln)
    return bool(LIST_MARK.match(t + " ")
                or (NUMBERED.match(t + " ") and re.search(r"[.;:!?]$", _text(prev))))


def read_direction(lines: list[Line]) -> bool:
    """Is this page right to left? A line with no letters ("1969;", "35.252")
    is told so too: read as English on a Hebrew page it came out ";1969"."""
    lettered = [ln for ln in lines if re.search(r"[^\W\d_]", "".join(c.c for c in ln.chars))]
    rtl = sum(map(_is_rtl, lettered)) * 2 > len(lettered)
    for ln in lines:
        if ln not in lettered:
            ln.rtl = rtl
    return rtl


def underline(lines: list[Line], rules: list[tuple]) -> list[tuple]:
    """Mark the characters an underline runs under, and return those rules. A
    PDF's underline is a thin line of its own: left in place it stood under
    whatever words the translation put there."""
    used = []
    for q in rules:
        if q[3] - q[1] > 1.6 or q[2] - q[0] < 4:
            continue
        for ln in lines:
            size = _size(ln)
            base = statistics.median(c.y for c in ln.chars if c.c.strip())
            hit = [c for c in ln.chars if q[0] - 1 <= (c.box[0] + c.box[2]) / 2 <= q[2] + 1]
            ink = [c for c in hit if c.c.strip() and c.c != "_"]
            if -0.02 * size <= base - q[3] <= 0.28 * size and ink \
                    and q[0] >= ln.box[0] - 0.3 * size and q[2] <= ln.box[2] + 0.3 * size:
                for c in hit:
                    c.under = True
                used.append(q)
                break
    return used


def split_lines(lines: list[Line], rules: list[tuple]) -> list[Line]:
    """Cut a line where a ruled border runs through it (two table cells closer
    than a tab stop read as one sentence) and before each symbol inside it
    ("[] yes [] no": every checkbox opens an item of its own)."""
    out = []
    for ln in lines:
        b, size, r = ln.box, _size(ln), _is_rtl(ln)
        mid = (b[1] + b[3]) / 2
        xs = sorted({x for q in rules if q[1] <= mid <= q[3] and q[3] - q[1] > 0.8 * size
                     for x in (q[0], q[2]) if b[0] < x < b[2]})
        cur, last = [], None
        for c in ln.chars:                             # left to right, as drawn
            ink = bool(c.c.strip())
            cut = bool(last and ink and any(last.box[2] - 1 <= x <= c.box[0] + 1 for x in xs))
            if last and ink and not cut:               # a symbol starts its item on the reading side
                cut = bool(SYMBOL.match(last.c if r else c.c))
            if cut:
                out.append(Line(cur))
                cur = []
            cur.append(c)
            last = c if ink else last
        out.append(Line(cur))
    return [ln for ln in out if any(c.c.strip() for c in ln.chars)]


def peel(ln: Line) -> tuple[Line | None, Line]:
    """(marker, rest) of a line whose own text opens with a bullet or a list
    letter. The hanging indent made its first line a different column from the
    lines under it, and a symbol-font bullet went to the model, which lost it."""
    chars = _logical(ln)
    n = next((i for i, c in enumerate(chars) if c.c.strip()), 0)
    k = n + 1 if n < len(chars) and (PUA.match(chars[n].c) or chars[n].c in "•●▪◦■□➢➤❏❑❒☐☑☒") else 0
    if not k:
        m = re.match(r"\s*(\([א-תa-z\d]{1,2}\)|[א-תa-z\d]{1,2}[.)](?!\d))", "".join(c.c for c in chars))
        k = m.end() if m else 0
        if k and k < len(chars) and chars[k].c.strip():        # no typed space: a gap will do
            a, b = chars[k - 1].box, chars[k].box
            if max(a[0] - b[2], b[0] - a[2]) < 0.12 * _size(ln):
                k = 0
    head, tail = chars[:k], chars[k:]
    if not k or not re.search(r"[^\W\d_]", "".join(c.c for c in tail)):
        return None, ln
    def back(part):
        if _is_rtl(ln):                    # `_logical` swapped the brackets; a Line holds them as drawn
            part = [replace(c, c=c.c.translate(MIRROR)) for c in part]
        return Line(sorted(part, key=lambda c: c.box[0] if c.c.strip() else c.x), ln.rtl)
    return back(head), back(tail)


def _walled(rules: list[tuple], a: tuple, b: tuple) -> bool:
    """Is there a ruled line between two boxes? Then they are two cells."""
    over_y = min(a[3], b[3]) - max(a[1], b[1]) > 0
    for q in rules:
        if over_y:                                    # side by side: a border running down
            mid = (max(a[1], b[1]) + min(a[3], b[3])) / 2
            lo, hi = min(a[2], b[2]) - 1, max(a[0], b[0]) + 1
            if q[1] <= mid <= q[3] and any(lo <= x <= hi for x in (q[0], q[2])):
                return True
        else:                                         # one above the other: a border running across
            x = (max(a[0], b[0]) + min(a[2], b[2])) / 2
            lo, hi = min(a[3], b[3]) - 1, max(a[1], b[1]) + 1
            if q[0] <= x <= q[2] and q[2] - q[0] > 0.8 * min(a[2] - a[0], b[2] - b[0]) \
                    and any(lo <= y <= hi for y in (q[1], q[3])):
                return True
    return False


def take_markers(lines: list[Line], rules: list[tuple] = ()) -> tuple[list[Line], dict[int, Line]]:
    """Bullets and list letters standing apart from their text, on its line:
    (the other lines, id(text line) -> its marker). Left as lines of their own
    they broke each paragraph after its first line, and stayed behind on the
    old side when the text changed sides."""
    marks, used, peeled = {}, set(), []
    for ln in lines:
        m, rest = peel(ln)
        peeled.append(rest)
        if m:
            marks[id(rest)] = m
    lines = peeled
    for m in lines:
        if not MARKER.match("".join(c.c for c in m.chars).strip()) and not MARKER.match(_text(m)):
            continue
        mb, size = m.box, _size(m)
        best = None
        for ln in lines:
            if ln is m or id(ln) in marks or not re.search(r"[^\W\d_]", _text(ln)):
                continue
            b = ln.box
            if min(b[3], mb[3]) - max(b[1], mb[1]) < 0.3 * min(b[3] - b[1], max(mb[3] - mb[1], 1)):
                continue
            gap = mb[0] - b[2] if _is_rtl(ln) else b[0] - mb[2]      # the side its reader starts on
            if -1 <= gap <= 6 * max(size, _size(ln)) and (best is None or gap < best[0]) \
                    and not _walled(rules, mb, b):
                best = (gap, ln)
        if best:
            marks[id(best[1])] = m
            used.add(id(m))
    out = [ln for ln in lines if id(ln) not in used]
    return out, marks


def group_blocks(lines: list[Line], page_no: int, marks: dict[int, Line] | None = None,
                 rules: list[tuple] = ()) -> list[Block]:
    """Lines -> paragraphs. A line joins the block whose LAST line is right
    above it, wherever that block is in the list: something beside a line (a
    bullet, the next cell) used to end its paragraph."""
    blocks: list[Block] = []
    marks = marks or {}
    slack = {id(ln): f for ln, f in zip(lines, _slack(lines))}
    for ln in lines:
        size, lb = _size(ln), ln.box
        home = None
        for bk in reversed(blocks[-40:]):
            prev = bk.lines[-1]
            pb, psize = prev.box, _size(prev)
            gap = pb[1] - lb[3]                      # space between prev bottom and this top
            overlap = min(pb[2], lb[2]) - max(pb[0], lb[0])
            if abs(size - psize) <= 0.15 * psize and -0.3 * size <= gap <= 1.0 * size \
                    and overlap > 0.3 * min(pb[2] - pb[0], lb[2] - lb[0]) and not _walled(rules, pb, lb):
                home = bk
                break
        if home is not None and id(ln) not in marks \
                and _wraps(home.lines[-1], slack[id(home.lines[-1])], ln) \
                and not _starts_item(ln, home.lines[-1]):
            home.lines.append(ln)
            continue
        blocks.append(Block(page_no, [ln], marker=marks.get(id(ln))))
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
    fonts = statistics.mode((c.font, c.style) for c in chars)
    bk.family = _family(fonts[0])
    bk.style = fonts[1]
    bk.color = statistics.mode(c.color for c in chars)
    lefts = [ln.box[0] for ln in bk.lines]
    rights = [ln.box[2] for ln in bk.lines]
    tol = bk.size * 0.6
    l_even = max(lefts) - min(lefts) < tol
    r_even = max(rights) - min(rights) < tol
    mids = [(a + b) / 2 for a, b in zip(lefts, rights)]
    if len(bk.lines) > 1 and l_even and r_even:
        bk.align = "J"
    elif len(bk.lines) > 1 and max(mids) - min(mids) < tol and not l_even and not r_even:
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
            if not run and c.c.isdigit() and out and out[-1].c in "%":
                run.append(out.pop())                # visual "40%" is 40%, not %40
            run.append(c)
            continue
        flush()
        out.append(c)
    flush()
    if _is_rtl(line):
        out = [replace(c, c=c.c.translate(MIRROR)) for c in out]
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
            core = t.strip()                         # spaces stay outside the mark
            a = t.index(core)
            out.append(f"{t[:a]}<{sn}>{core}</{sn}>{t[a + len(core):]}")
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
            style = c.style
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


def strip_text(pdf, page_index: int, boxes: list[tuple], pad: float | list[float],
               unders: list[tuple] = ()) -> int:
    """Drop the text-showing operators on one page whose start point falls in
    one of `boxes` (page space, padded), including inside form XObjects the
    page draws (a form is copied before it is changed, so another page that
    shares it keeps its text). Returns how many operators were dropped."""
    page = pdf.pages[page_index]
    pads = pad if isinstance(pad, list) else [pad] * len(boxes)
    new_ops, dropped = _filter(pdf, page.obj, (1, 0, 0, 1, 0, 0), list(zip(boxes, pads)), unders, depth=0)
    import pikepdf
    page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(new_ops))
    return dropped


def _filter(pdf, holder, ctm0, boxes, unders, depth):
    """One content stream (a page, or a form XObject) with its text in `boxes`
    and the underlines in `unders` removed: (new operator list, dropped count)."""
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
    def is_under(*pts):
        pts = [_mul((1, 0, 0, 1, x, y), ctm)[4:6] for x, y in pts]
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        return y1 - y0 < 1.6 and any(abs(x0 - q[0]) < 1.5 and abs(x1 - q[2]) < 1.5
                                     and q[1] - 1 <= (y0 + y1) / 2 <= q[3] + 1 for q in unders)

    stream = list(pikepdf.parse_content_stream(src))
    skip = 0
    for k, (operands, op) in enumerate(stream):
        o = str(op)
        if skip:
            skip -= 1
            continue
        if unders and o == "re":
            x, y, rw, rh = (float(v) for v in operands)
            if is_under((x, y), (x + rw, y + rh)):
                dropped += 1
                continue
        if unders and o == "m" and k + 2 < len(stream) and str(stream[k + 1][1]) == "l" \
                and str(stream[k + 2][1]) not in ("l", "c", "v", "y", "h"):
            if is_under(tuple(float(v) for v in operands), tuple(float(v) for v in stream[k + 1][0])):
                dropped += 1
                skip = 1
                continue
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
                sub_ops, n = _filter(pdf, xo, _mul(m, ctm), boxes, unders, depth + 1)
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


def _md(marked: str, spans: dict, base: str = "") -> tuple[str, bool]:
    """The translation as fpdf2 markdown when that is safe; plain text
    otherwise (fpdf2's markdown has no escape, so text that holds `**`, `__`,
    `--` or `~~` itself is drawn in the base style). Each mark TOGGLES, so a
    span marks only where it differs from the block."""
    pieces = markup.parse(marked)
    plain = "".join(p.text for p in pieces)
    if not spans or re.search(r"\*\*|__|--|~~", plain):
        return plain, False
    out = []
    for p in pieces:
        st = spans.get(p.span, base) if p.span else base
        core = p.text.strip()
        t = core
        for flag, mark in (("U", "--"), ("I", "__"), ("B", "**")):
            if core and (flag in st) != (flag in base):
                t = f"{mark}{t}{mark}"
        out.append(p.text.replace(core, t, 1) if core else p.text)
    return "".join(out), True


class PdfDoc:
    def __init__(self, data: bytes):
        import pypdfium2 as pdfium
        self.data = data
        self.blocks: list[Block] = []
        self.segments: list[str] = []
        self.notes: list[str] = []
        self.follow: list[Block] = []                  # untranslated, but moved with the text
        self.kept: dict[int, list[Line]] = {}          # lines left as they are, per page
        self.boxes: dict[int, list[tuple]] = {}        # every line's box, per page (room to grow)
        self.rules: dict[int, list[tuple]] = {}        # ruled lines, cells and bars, per page
        self.unders: dict[int, list[tuple]] = {}       # underlines: part of the text, not the page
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
                self.rules[i] = read_rules(page)
                lines = group_lines(chars)
                self.unders[i] = underline(lines, self.rules[i])
                gone = set(self.unders[i])
                self.rules[i] = [q for q in self.rules[i] if q not in gone]
                lines = split_lines(lines, self.rules[i])
                self.boxes[i] = [ln.box for ln in lines]
                rtl = read_direction(lines)
                lines, marks = take_markers(lines, self.rules[i])
                for bk in group_blocks(lines, i, marks, self.rules[i]):
                    seg = block_segment(bk)
                    if sum(bk.color) > 300:
                        bk.color = top_colour(page, bk)
                    letters = re.findall(r"[^\W\d_]", markup.plain(seg))
                    tiny = len(letters) <= 2 and not _short_word("".join(letters))
                    if letters and not tiny:
                        self.blocks.append(bk)
                        self.segments.append(seg)
                    elif self._lone(bk, i, rtl):   # "35.252" on a line of its own
                        self.follow.append(bk)
                    else:                          # numbers, bullets, a lone math letter
                        self.kept.setdefault(i, []).extend(
                            bk.lines + ([bk.marker] if bk.marker else []))
            doc.close()

    def _lone(self, bk: Block, pno: int, rtl: bool) -> bool:
        """A number alone on its line at the edge the page is read from: a
        section number. When the text changes sides it goes along; left where
        it was, it stood across the page from the section it numbers."""
        boxes = self.boxes[pno]
        b = bk.box
        if len(bk.lines) != 1 or not re.search(r"\d", _text(bk.lines[0])):
            return False
        if any(o != bk.lines[0].box and o[1] < b[3] - 1 and o[3] > b[1] + 1 for o in boxes):
            return False
        edge = max(o[2] for o in boxes) if rtl else min(o[0] for o in boxes)
        bk.align = "R" if rtl else "L"
        return abs((b[2] if rtl else b[0]) - edge) < 2 * bk.size

    # ------------------------------------------------------------ rebuild
    def rebuild(self, translations: list[str], tgt: str) -> bytes:
        import pikepdf
        from fpdf import FPDF
        pdf = pikepdf.open(io.BytesIO(self.data))
        by_page: dict[int, list[tuple[Block, str]]] = {}
        for bk, t in zip(self.blocks, translations):
            by_page.setdefault(bk.page, []).append((bk, t))
        for bk in self.follow:
            by_page.setdefault(bk.page, []).append((bk, markup.escape(_text(bk.lines[0]))))

        # 1. remove the old text; each block padded by its OWN size (one page-wide
        #    pad, set by the smallest footer, left justified lines behind: QA C6)
        for pno, items in by_page.items():
            mk = [bk.marker for bk, _ in items if bk.marker]
            strip_text(pdf, pno, [bk.box for bk, _ in items] + [m.box for m in mk],
                       [bk.size * 0.8 for bk, _ in items] + [_size(m) * 0.5 for m in mk],
                       self.unders.get(pno, []))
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
            plans = [self._plan(over, bk, t, tgt, loaded) for bk, t in by_page.get(pno, [])]
            self._even(plans)
            for plan in plans:
                self._put(over, plan, mb)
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
        """Where a block is drawn, left to right. Its box is only as wide as its
        source words, so a longer translation was squeezed to 60% (QA C8); and
        when the alignment flips with the language, text that hugged the right
        edge in Hebrew started mid-page in English. So it may widen to the
        nearest text beside it, the cell border or bar it sits in, or the
        page's text edge — on ONE side only, so that two cells side by side
        never grow into each other: kept alignment grows away from its anchor;
        a flipped one moves its anchor to the free edge."""
        x0, y0, x1, y1 = bk.box
        if bk.marker:
            x0, x1 = min(x0, bk.marker.box[0]), max(x1, bk.marker.box[2])
        boxes = self.boxes.get(bk.page, [])
        if not boxes:
            return x0, x1
        page_l, page_r = min(b[0] for b in boxes), max(b[2] for b in boxes)
        own = {ln.box for ln in bk.lines} | ({bk.marker.box} if bk.marker else set())
        band = [b for b in boxes if b[1] < y1 - 1 and b[3] > y0 + 1 and b not in own]
        lefts = [b[2] + bk.size for b in band if b[2] <= x0 + 1]
        rights = [b[0] - bk.size for b in band if b[0] >= x1 - 1]
        mid, inset = (y0 + y1) / 2, 0.3 * bk.size
        for r in self.rules.get(bk.page, []):
            if r[1] <= mid <= r[3] and r[3] - r[1] > 0.8 * bk.size:
                lefts += [x + inset for x in (r[0], r[2]) if x <= x0 + 1]
                rights += [x - inset for x in (r[0], r[2]) if x >= x1 - 1]
        lo, hi = min(max(lefts + [page_l]), x0), max(min(rights + [page_r]), x1)
        flipped = bk.align != "C" and align != bk.align
        if align in ("R", "J"):
            return (x0, hi) if flipped else (lo, x1)
        if align == "L":
            return (lo, x1) if flipped else (x0, hi)
        grow = max(0.0, min(x0 - lo, hi - x1))
        return x0 - grow, x1 + grow

    def _below(self, bk: Block, x0: float, x1: float) -> float:
        """Free height under a block: down to the next text or ruled line, at
        most two of its own lines. A translation a line longer than its source
        then keeps its size instead of shrinking."""
        y0 = bk.box[1]
        own = {ln.box for ln in bk.lines}
        stops = [b[3] for b in self.boxes.get(bk.page, [])
                 if b not in own and b[3] <= y0 + 1 and b[0] < x1 and b[2] > x0]
        for r in self.rules.get(bk.page, []):
            if r[0] < x1 and r[2] > x0 and r[2] - r[0] > 2 * bk.size:
                stops += [y for y in (r[1], r[3]) if y <= y0 + 1]
        free = y0 - max(stops, default=y0) - 0.35 * bk.size
        return max(0.0, min(free, 2 * bk.pitch))

    def _plan(self, over, bk: Block, marked: str, tgt: str, loaded: set) -> dict:
        """The block's text, place and the largest size that fits it."""
        self._fonts(over, bk.family, loaded)
        over.set_text_shaping(True)
        if bk.marker:
            m = _text(bk.marker)
            m = split_letter(m, tgt)[0].strip() or _glyph(m or "•")
            marked = f"{m} {marked}"
        text, rich = _md(marked, bk.spans, bk.style)
        align = {("he", "L"): "R", ("en", "R"): "L"}.get((tgt, bk.align), bk.align)
        x0, x1 = self._room(bk, align)
        # The paragraph's direction is the LANGUAGE's, not its first letter's:
        # "A: הגדלת מענק" otherwise ran left to right, its A on the wrong side.
        own = HEBREW if tgt == "he" else LATIN
        plan = {"dir": ("rtl" if tgt == "he" else "ltr") if own.search(text) else None,
                "bk": bk, "plain": markup.plain(marked), "text": text, "rich": rich, "align": align,
                "x0": x0, "width": x1 - x0 + 2,
                "height": bk.box[3] - bk.box[1] + bk.size * 0.35 + self._below(bk, x0, x1)}
        size = bk.size
        while size > bk.size * MIN_SCALE and not self._fits(over, plan, size):
            size = max(bk.size * MIN_SCALE, size - 0.25)
        plan["size"] = size
        bk.fit = (size / bk.size, bool(self._fits(over, plan, size)))
        return plan

    def _fits(self, over, plan: dict, size: float) -> bool:
        from fpdf.errors import FPDFException
        bk = plan["bk"]
        over.set_text_shaping(True, direction=plan["dir"])
        over.set_font(f"T{bk.family}", bk.style, size)
        try:
            need = over.multi_cell(plan["width"], size * bk.pitch / bk.size, plan["text"],
                                   align=plan["align"], markdown=plan["rich"],
                                   dry_run=True, output="HEIGHT", padding=0)
        except FPDFException:
            return False                                  # narrower than one letter
        return need <= plan["height"] + 0.5

    @staticmethod
    def _even(plans: list[dict]) -> None:
        """Paragraphs that looked alike go on looking alike: on a page, blocks of
        one size and style come down to their group's middle size, where each
        had shrunk by its own amount and the page came out in five sizes."""
        groups: dict[tuple, list[dict]] = {}
        for p in plans:
            bk = p["bk"]
            groups.setdefault((round(bk.size * 2), bk.family, bk.style), []).append(p)
        for same in groups.values():
            mid = statistics.median(p["size"] for p in same)
            for p in same:
                p["size"] = min(p["size"], mid)

    def _put(self, over, plan: dict, mb: list) -> None:
        from fpdf.errors import FPDFException
        bk, size = plan["bk"], plan["size"]
        over.set_text_shaping(True, direction=plan["dir"])
        over.set_text_color(*bk.color)
        left = plan["x0"] - 1 - mb[0]
        top = mb[3] - bk.box[3] - (bk.pitch - bk.size) * 0.3
        over.set_font(f"T{bk.family}", bk.style, size)
        over.set_xy(left, top)
        try:
            over.multi_cell(plan["width"], size * bk.pitch / bk.size, plan["text"],
                            align=plan["align"], markdown=plan["rich"], padding=0)
        except FPDFException:
            # a box narrower than one letter cannot wrap at all: one line,
            # never a crash (QA C3 — one such block failed 9 of 16 PDFs)
            w = over.get_string_width(plan["plain"]) + 1
            over.set_xy(left if plan["align"] != "R" else left + plan["width"] - w, top)
            over.cell(w, bk.size, plan["plain"])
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
            glyph = _glyph(c.c)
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
