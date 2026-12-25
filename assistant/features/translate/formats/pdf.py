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
import functools
import io
import math
import os
import re
import statistics
import threading
from dataclasses import dataclass, field, replace

from assistant.features.translate import languages, markup, signatures
from assistant.features.translate.errors import TranslateError
from assistant.features.translate.formats import Document
from assistant.features.translate.formats import scan as scans
from assistant.features.translate.formats.scan import MIRROR
from assistant.features.translate.languages import RTL, item_letters, reads_rtl
from assistant.features.translate.lists import split_letter
from assistant.features.translate.style import FONTS, HERE, ORIGINAL, ORIGINAL_FONT, Style

# pdfium is not thread-safe: two pages rendering at once (the panel asks for
# the source and the result page together) corrupted the heap and killed the
# API (QA C2). Every pdfium call in this feature holds this lock.
PDFIUM_LOCK = threading.RLock()

FONT_DIRS = [os.environ.get("TRANSLATE_FONT_DIR", ""), HERE,
             "/usr/share/fonts/truetype/crosextra",
             "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/liberation",
             "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/dejavu",
             "/usr/share/fonts/truetype/msttcorefonts",
             "/System/Library/Fonts/Supplemental", "/Library/Fonts",
             os.path.expanduser("~/Library/Fonts"), "C:/Windows/Fonts"]
# An original's own kind of font, when the user asks to keep it.
FAMILY_FONT = {"sans": "arial", "serif": "times", "mono": "courier"}
MIN_SCALE = 0.6


def _edge(xs: list[float], outward: int) -> tuple[float, int]:
    """The outermost edge at least MARGIN_LINES lines share, and how many do;
    else the outermost one, shared by none."""
    xs = sorted(xs, key=lambda x: -outward * x)
    for x in xs:
        if (n := sum(abs(x - o) < 1.0 for o in xs)) >= MARGIN_LINES:
            return x, n
    return xs[0], 0


def _margins(boxes: list[tuple]) -> tuple[float, float]:
    """The page's text margins: the outermost edges at least MARGIN_LINES lines
    start or end at. A footer's stamp outside a drawn frame, or a sideways
    label down the edge, is one line, and mirroring it sent flipped text into
    the frame or off to the edge."""
    return _edge([b[0] for b in boxes], -1)[0], _edge([b[2] for b in boxes], 1)[0]


MARGIN_LINES = 3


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
    seen: bool = False         # a space read from a gap, not stored in the file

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
    font: str = ""             # the original's own font name
    style: str = ""
    color: tuple = (0, 0, 0)
    align: str = "L"           # L R C J, as read from the line edges
    spans: dict = field(default_factory=dict)       # n -> (style "B" | "I" | "BI", colour or None for the block's)
    marker: object = None                           # the Line of its bullet or list letter
    anchor: tuple | None = None                     # (left, right) of the line it is the caption of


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
    gap = False
    for i in range(tp.count_chars()):
        if raw.FPDFText_IsGenerated(tp.raw, i):
            # a line end pdfium inferred, or a space it read from a GAP: some
            # files draw no spaces at all, and their words came out glued
            gap = raw.FPDFText_GetUnicode(tp.raw, i) == 0x20
            out.append(None)
            continue
        u = raw.FPDFText_GetUnicode(tp.raw, i)
        c = chr(u) if u else ""
        c = "-" if c == "\x02" else c         # pdfium's mark for a hyphen that breaks a word over two lines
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
        last = out[-2] if gap and len(out) > 1 else None
        if last and last.c.strip() and c.strip() and abs(last.y - oy.value) < 0.3 * size:
            at = (last.box[2] + box[0]) / 2 if box[0] >= last.box[2] else (last.box[0] + box[2]) / 2
            out[-1] = replace(last, c=" ", x=at, box=(at, last.y, at, last.y), seen=True)
        gap = False
        out.append(Char(c, box, ox.value, oy.value, size, name,
                        bool(re.search(r"bold|black|heavy|semibold", name, re.I)) or weight >= 600,
                        bool(re.search(r"italic|oblique", name, re.I)) or bool(flags.value & (1 << 6)),
                        (r.value, g.value, b.value)))
    return out


def visible(page) -> tuple[float, float, float, float]:
    """The page's visible box (left, bottom, right, top) before rotation. A size
    kept on the page tree's parent node reads as US Letter from the box calls;
    the page's own size does not."""
    x0, y0, x1, y1 = page.get_cropbox()
    w, h = page.get_size()
    if page.get_rotation() % 180:
        w, h = h, w
    if abs(x1 - x0 - w) > 1 or abs(y1 - y0 - h) > 1:
        return 0.0, 0.0, w, h
    return x0, y0, x1, y1


def read_pictures(page) -> list[tuple]:
    """The pictures on a page, but not one that fills it (a background)."""
    import pypdfium2.raw as raw
    x0, y0, x1, y1 = visible(page)
    out = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
        b = obj.get_bounds()
        if 4 < b[2] - b[0] < 0.7 * (x1 - x0) and 4 < b[3] - b[1] < 0.7 * (y1 - y0):
            out.append(tuple(b))
    return out


def _over(a: tuple, b: tuple) -> float:
    """How much of box `b` lies in box `a`."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h) / max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))


def read_rules(page) -> list[tuple]:
    """Boxes of the page's pictures and drawn paths (cell borders, bars,
    rules): text may grow into free space, never across one of these."""
    import pypdfium2.raw as raw
    out = []
    for obj in page.get_objects(filter=(raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_IMAGE), max_depth=1):
        l, b, r, t = (ctypes.c_float() for _ in range(4))
        if raw.FPDFPageObj_GetBounds(obj.raw, *(ctypes.byref(v) for v in (l, b, r, t))) \
                and max(r.value - l.value, t.value - b.value) > 6:
            out.append((l.value, b.value, r.value, t.value))
    return out[:4000]


def leading_spaces(chars: list) -> dict[tuple, float]:
    """Where a run of spaces that comes before a letter starts, by the letter's
    own place. An indented line of a plain-text page is drawn as one command
    that begins with its spaces, well left of its first letter: the command
    was not found from the letters' box, and the line stayed on the page."""
    out, start = {}, None
    for c in chars:
        if c is None:
            start = None
        elif not c.c.strip():
            if not c.seen and (start is None or abs(start.y - c.y) > 1):
                start = c
        else:
            if start is not None and abs(start.y - c.y) <= 1:
                out[_spot(c)] = start.x
            start = None
    return out


def _spot(c) -> tuple:
    return round(c.x, 1), round(c.y, 1)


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


#: the least gap, as a share of the size, that reads as a space between words.
#: Letters inside a Hebrew word stand up to ~0.15 apart; a stored space of no
#: width in a 0.15 gap ("מ כונה" for "מכונה") was taken as standing in a gap.
SPACE_GAP = 0.22


def _respace(row: list) -> list:
    """Spaces where the eye sees them. Some Hebrew producers write a space with
    no width on the wrong side of a letter, so every other word came out with
    its neighbour's first letter. Where a stored space stands in no gap, that
    line's spaces are read from the gaps instead."""
    ink = [c for c in row if c.c.strip()]
    if not ink:
        return row
    size = statistics.median(c.size for c in ink)
    edge = [(-1e9, ink[0].box[0])] + [(a.box[2], b.box[0]) for a, b in zip(ink, ink[1:])] + [(ink[-1].box[2], 1e9)]
    wide = [0.0] + [b - a for a, b in edge[1:-1]] + [0.0]
    for j, (a, b) in enumerate(zip(ink, ink[1:]), 1):
        if a.c.isdigit() and b.c.isdigit():            # "11": thin digits stand wide apart
            wide[j] -= 0.25 * size
    held = [0] * len(edge)                             # stored or seen spaces, per gap
    where = {}
    for c in row:
        if not c.c.strip():
            k = sum(o.box[0] <= c.box[0] for o in ink)
            where[id(c)] = k
            held[k] += 1
    wrong = set()
    for c in row:
        if c.c.strip() or c.seen or c.box[2] - c.box[0] > 0.05 * size or wide[where[id(c)]] >= SPACE_GAP * size:
            continue
        k = where[id(c)]
        near = [j for j in (k - 1, k + 1) if 0 < j < len(edge) - 1 and wide[j] > max(0.2 * size, wide[k] + 0.1 * size)]
        if near:
            j = max(near, key=lambda j: wide[j])
            held[k], held[j] = held[k] - 1, held[j] + 1
            wrong.add(id(c))
    if not wrong:
        return row
    # the line is one of those: its other spaces in no gap go too
    wrong |= {id(c) for c in row if id(c) in where and not c.seen and c.box[2] - c.box[0] <= 0.05 * size
              and wide[where[id(c)]] < 0.15 * size}
    out = [c for c in row if id(c) not in wrong]
    old = {where[id(c)] for c in out if id(c) in where}
    for j in range(1, len(edge) - 1):
        if j not in old and (held[j] or wide[j] > SPACE_GAP * size):
            x = sum(edge[j]) / 2
            out.append(replace(ink[j - 1], c=" ", x=x, box=(x, ink[j - 1].y, x, ink[j - 1].y), seen=True))
    return sorted(out, key=lambda c: c.box[0] if c.c.strip() else c.x)


def _gutters(rows: list[list]) -> list[set]:
    """For each row, where a gutter between two columns cuts it. A paper's
    gutter is two characters wide, less than the gap that splits a line, and
    its two columns were read across as one sentence. What tells it from a
    wide space is the rows above and below: five in a row open at one place,
    with words on both sides (a clause's number is not a column), or five lines
    of each column that stop short of it, where the two seldom share a height."""
    ink = [[c for c in row if c.c.strip()] for row in rows]
    gaps = [[(a.box[2], b.box[0]) for a, b in zip(r, r[1:]) if b.box[0] - a.box[2] > 0.9 * max(a.size, b.size)]
            for r in ink]
    cuts: list[set] = [set() for _ in rows]
    tried: list[float] = []
    for l, r in (g for gs in gaps for g in gs):
        x = (l + r) / 2
        if any(abs(x - t) < 1 for t in tried):
            continue
        tried.append(x)
        run: list[int] = []
        both: list[int] = []                           # every row open here with words on both sides
        alone = [0, 0]                                 # lines of the left column only, and of the right one
        for i in range(len(rows) + 1):
            open_here = i < len(rows) and any(a <= x <= b for a, b in gaps[i])
            if open_here and (not run or ink[run[-1]][0].y - ink[i][0].y < 8 * ink[i][0].size):
                run.append(i)
                continue
            if i < len(rows) and not any(c.box[0] < x < c.box[2] for c in ink[i]) \
                    and (not ink[i] or ink[i][0].box[0] > x or ink[i][-1].box[2] < x):
                alone[bool(ink[i]) and ink[i][0].box[0] > x] += sum(c.c.isalpha() for c in ink[i]) >= 8
                continue                               # only one of the columns has a line here
            words = [k for k in run if min(sum(c.c.isalpha() for c in ink[k] if c.x < x),
                                           sum(c.c.isalpha() for c in ink[k] if c.x >= x)) >= 8]
            both += words
            if len(words) >= 5 and len(words) >= len(run) / 2 or min(alone) >= 5:
                for k in run:
                    cuts[k].add(x)
            run, alone = [i] if open_here else [], [0, 0]
        if any(x in c for c in cuts):                  # a column goes on below a break: four lines are enough there
            for k in both:
                cuts[k].add(x)
    return cuts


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
    for i, row in enumerate(rows):
        row.sort(key=lambda c: c.box[0] if c.c.strip() else c.x)
        rows[i] = _respace(row)
    cuts = _gutters(rows)
    lines = []
    for row, xs in zip(rows, cuts):
        cur = [row[0]]
        for ch in row[1:]:
            last = next((c for c in reversed(cur) if c.c.strip()), cur[-1])
            if ch.c.strip() and (ch.box[0] - last.box[2] > 3 * max(ch.size, 1)
                                 or any(last.box[2] <= x <= ch.box[0] for x in xs)):
                lines.append(cur)
                cur = []
            cur.append(ch)
        lines.append(cur)
    return [Line(c) for c in lines if any(x.c.strip() for x in c)]


def turn_brackets(pages: list[list[Line]]) -> None:
    """Most Hebrew PDFs hold each bracket as it LOOKS, and `_logical` swaps it.
    Some hold it as it is read, and came out as ")Government decision(". A file
    does one or the other, so its Hebrew lines vote; in the second kind the
    brackets are turned to what is on the page, as every later step expects."""
    lines = [ln for page in pages for ln in page if _is_rtl(ln)]
    votes = 0
    for ln in lines:
        t = re.sub(r"[^()]", "", "".join(c.c for c in _logical(ln)))
        if t:
            votes += (t[0] == "(" and t[-1] == ")") - (t[0] == ")" and t[-1] == "(")
    if votes < -2:
        for ln in lines:
            ln.chars = [replace(c, c=c.c.translate(MIRROR)) for c in ln.chars]


def _is_rtl(ln: Line) -> bool:
    if ln.rtl is not None:
        return ln.rtl
    t = "".join(c.c for c in ln.chars)
    return reads_rtl(t)


def _size(ln: Line) -> float:
    return statistics.median(c.size for c in ln.chars if c.c.strip())


def _text(ln: Line) -> str:
    return "".join(c.c for c in _logical(ln)).strip()


def _slack(lines: list[Line], rules: list[tuple] = ()) -> list[float]:
    """How far each line stops short of its column's far edge: the right for
    English, the left for Hebrew. The column is the lines sharing this line's
    near edge, give or take an indent, within a few lines of it: an indented
    list is its own column, not the page's, and so is each cell of a table (a
    wide title row over a narrow cell made every line of the cell look cut
    short, a paragraph of its own). One or two lines make no column:
    there the edge is the free space itself, up to the next text, border or
    the page's text edge (a letterhead's two lines read as one sentence, "The
    Institute manages human resources")."""
    out = []
    page_l = min((ln.box[0] for ln in lines), default=0)
    page_r = max((ln.box[2] for ln in lines), default=0)
    for ln in lines:
        b, size, r = ln.box, _size(ln), _is_rtl(ln)
        near, far = (2, 0) if r else (0, 2)
        mid = (b[1] + b[3]) / 2
        sides = [x for q in rules if q[1] <= mid <= q[3] and q[3] - q[1] > 0.8 * size for x in (q[0], q[2])]
        cell = any(x <= b[0] + 1 for x in sides) and any(x >= b[2] - 1 for x in sides)
        col = [o.box[far] for o in lines if _is_rtl(o) == r and abs(o.box[near] - b[near]) < 4 * size
               and abs(o.box[1] - b[1]) < 8 * size and not (cell and _walled(rules, o.box, b))]
        if len(col) > 2:
            out.append(b[0] - min(col) if r else max(col) - b[2])
            continue
        stops = [o.box[near] for o in lines if o is not ln and o.box[1] < mid < o.box[3]] + sides
        if r:
            out.append(b[0] - max([x for x in stops if x <= b[0] + 1] + [page_l]))
        else:
            out.append(min([x for x in stops if x >= b[2] - 1] + [page_r]) - b[2])
    return out


def _full(line: Line, others: list[Line]) -> bool:
    """Does this left-to-right line end on the same edge as a wide line next to
    it in its paragraph: a full line of justified text?"""
    b, size = line.box, _size(line)
    return not _is_rtl(line) and b[2] - b[0] > 25 * size and any(
        abs(o.box[2] - b[2]) < 0.5 and o.box[2] - o.box[0] > 25 * size for o in others)


#: a sentence ends here, and what follows may be a new paragraph
SENTENCE_END = re.compile(r"[.!?:][)\]\"”’]?$")


def _wraps(prev: Line, slack: float, nxt: Line) -> bool:
    """Was the break between these two lines a wrap, not a paragraph's end? A
    line ends early only when the next word did not fit: the one cue a PDF
    without structure gives to tell paragraphs with no space between them
    apart. A line ending in a hyphen always goes on."""
    a, b, size = prev.box, nxt.box, _size(prev)
    if _text(prev).endswith("-") or slack <= 2 * size:
        return True
    if abs(a[0] + a[2] - b[0] - b[2]) < size and abs(a[0] - b[0]) > size and abs(a[2] - b[2]) > size:
        return True                          # centred under one another: a title on two lines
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




def _short_word(letters: str) -> bool:
    """Two letters that are a word ("כן", "no"), not a formula's "xy"."""
    return languages.is_short_word(letters)


def _glyph(text: str) -> str:
    """A symbol-font character as one the output font can draw."""
    return "".join(BOXES.get(c) or ("•" if PUA.match(c) else c) for c in text)


LIST_MARK = re.compile(rf"^\s*(\d{{1,3}}[.)]\s|\(?[{item_letters()}][.)]\s|[•●▪◦\-–]\s)")
NUMBERED = re.compile(r"^\s*\d+(\.\d+)+[.)]?\s")
# A section number, "1.4." or "1.4.1": a dot at its end, or two inside it, so
# a measure ("3.5 kg") and a date ("23.06.2020") are not taken for one.
SECTION = r"\d{1,2}(?:\.\d{1,2})+\.(?!\d)|\d{1,2}(?:\.\d{1,2}){2,}(?![.\d])"
MARKER = re.compile(rf"^(\(?[{item_letters()}\d]{{1,2}}[.)]|{SECTION}|[•●▪◦■□➢➤\uf000-\uf0ff])$")
OPENS = re.compile(rf"\s*(\([{item_letters()}\d]{{1,2}}\)|{SECTION}|[{item_letters()}\d]{{1,2}}[.)](?!\d))")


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


def lying_digits(pages: list[list]) -> set[tuple]:
    """(font, digit) pairs whose shapes disagree: the PDF says "1" for glyphs
    of plainly different widths. A government PDF whose page reads "Section 24"
    said "Section 21" in its text (118 of 206 of its ones); none of the other
    15 public PDFs tested, 12,000 digits, has a single such pair."""
    wide: dict[tuple, list[float]] = {}
    for chars in pages:
        for c in chars:
            if c and c.c in "0123456789" and c.size > 5:
                wide.setdefault((c.font, c.c), []).append((c.box[2] - c.box[0]) / c.size)
    out = set()
    for key, v in wide.items():
        v.sort()
        if v[-1] - v[0] > 0.08 and max(b - a for a, b in zip(v, v[1:])) > 0.06:
            out.add(key)
    return out


def _ink(img):
    """A greyscale picture cut to its ink, as (20x28 array, width/height)."""
    import numpy as np
    from PIL import Image
    a = 255 - np.asarray(img.convert("L"), dtype=float)
    ys, xs = np.where(a > 90)
    if not len(xs):
        return None
    cut = img.convert("L").crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    b = 255 - np.asarray(cut.resize((20, 28), Image.Resampling.BILINEAR), dtype=float)
    b -= b.mean()
    return b / (np.linalg.norm(b) or 1), cut.width / cut.height


def read_digits(page, chars: list, liars: set[tuple]) -> int:
    """Read the digits in `liars` from their shape on the page, against the same
    digits drawn in a like font, and correct them. Returns how many changed."""
    from PIL import Image, ImageDraw, ImageFont
    todo = [c for c in chars if c and (c.font, c.c) in liars]
    if not todo or page.get_rotation():
        return 0
    k = 6.0
    img = page.render(scale=k).to_pil().convert("L")
    left, _, _, top = visible(page)
    models: dict[tuple, dict] = {}
    changed = 0
    for c in todo:
        kind = (_family(c.font), "B" if c.bold else "")
        if kind not in models:
            font = ImageFont.truetype(_font_path(*kind), 120)
            models[kind] = {}
            for d in "0123456789":
                g = Image.new("L", (160, 180), 255)
                ImageDraw.Draw(g).text((30, 20), d, font=font, fill=0)
                models[kind][d] = _ink(g)
        b = c.box
        got = _ink(img.crop((int((b[0] - left) * k), int((top - b[3]) * k),
                             int((b[2] - left) * k) + 1, int((top - b[1]) * k) + 1)))
        if got is None:
            continue
        score = sorted(((float((got[0] * m[0]).sum()) - 0.8 * abs(got[1] - m[1]), d)
                        for d, m in models[kind].items()), reverse=True)
        if score[0][0] > 0.6 and score[0][0] - score[1][0] > 0.04 and score[0][1] != c.c:
            c.c = score[0][1]
            changed += 1
    return changed


def underline(lines: list[Line], rules: list[tuple]) -> list[tuple]:
    """Mark the characters an underline runs under, and return those rules. A
    PDF's underline is a thin line of its own: left in place it stood under
    whatever words the translation put there."""
    used = []
    for q in rules:
        if q[3] - q[1] > 1.6 or q[2] - q[0] < 4:
            continue
        if any(o is not q and o[1] - 1 <= q[3] and o[3] + 1 >= q[1]
               and (abs(o[2] - q[0]) < 1.5 or abs(o[0] - q[2]) < 1.5) for o in rules):
            continue                                # it runs on: a table's border, drawn cell by cell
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


#: the least gap, as a share of the font size, that a picture's or a shape's
#: edge may cut a line at; a thin drawn line (a real border) cuts at THIN_GAP
WORD_GAP = 0.25
THIN_GAP = 0.1
#: a rule this narrow, in points, is a drawn border rather than an edge
THIN = 2.0


def split_lines(lines: list[Line], rules: list[tuple]) -> list[Line]:
    """Cut a line where a ruled border runs through it (two table cells closer
    than a tab stop read as one sentence) and before each symbol inside it
    ("[] yes [] no": every checkbox opens an item of its own)."""
    out = []
    for ln in lines:
        b, size, r = ln.box, _size(ln), _is_rtl(ln)
        mid = (b[1] + b[3]) / 2
        xs: dict[float, float] = {}                    # where a border stands -> the gap it cuts at
        for q in rules:
            if q[1] <= mid <= q[3] and q[3] - q[1] > 0.8 * size:
                gap = THIN_GAP if q[2] - q[0] <= THIN else WORD_GAP
                for x in (q[0], q[2]):
                    if b[0] < x < b[2]:
                        xs[x] = min(gap, xs.get(x, gap))
        cur, last = [], None
        for c in ln.chars:                             # left to right, as drawn
            ink = bool(c.c.strip())
            # a picture's edge behind a word does not cut it. A word space is ~0.3
            # of the size; letters inside a Hebrew word stand up to 0.15 apart, so
            # 0.1 let a watermark's edge cut "בנתונים" into "בנתונ" and "ים", and the
            # model invented a meaning for the fragment. A thin drawn border is a
            # cell wall, and two cells may sit closer than a word space
            cut = bool(last and ink and any(last.box[2] - 1 <= x <= c.box[0] + 1
                                            and c.box[0] - last.box[2] > g * size for x, g in xs.items()))
            if last and ink and not cut:               # a symbol starts its item on the reading side
                cut = bool(SYMBOL.match(last.c if r else c.c)) or _other_ground(last, c)
            if cut:
                out.append(Line(cur))
                cur = []
            cur.append(c)
            last = c if ink else last
        out.append(Line(cur))
    return [ln for ln in out if any(c.c.strip() for c in ln.chars)]


def _other_ground(a: Char, b: Char) -> bool:
    """White letters beside black ones: a label on a dark bar, then its heading
    on the paper. As one piece it was drawn in one colour, half of it unseen."""
    light = [min(c.color) > 200 for c in (a, b)]
    return light[0] != light[1] and abs(sum(a.color) - sum(b.color)) > 450


def peel(ln: Line) -> tuple[Line | None, Line]:
    """(marker, rest) of a line whose own text opens with a bullet or a list
    letter. The hanging indent made its first line a different column from the
    lines under it, and a symbol-font bullet went to the model, which lost it."""
    chars = _logical(ln)
    n = next((i for i, c in enumerate(chars) if c.c.strip()), 0)
    k = n + 1 if n < len(chars) and (PUA.match(chars[n].c) or chars[n].c in "•●▪◦■□➢➤❏❑❒☐☑☒") else 0
    if not k:
        m = OPENS.match("".join(c.c for c in chars))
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
        return Line(sorted(part, key=lambda c: c.box[0] if c.c.strip() else c.x),
                    _is_rtl(ln))             # "1." alone has no letters to tell its direction by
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


def _before(a: tuple, b: tuple, rtl: bool) -> bool:
    """Does `a` stand earlier on the same line as `b`? A line that also runs
    under `a` goes on from neither: a form's row of choices, then a sentence."""
    return min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * (b[3] - b[1]) and (a[0] >= b[2] if rtl else a[2] <= b[0])


def group_blocks(lines: list[Line], page_no: int, marks: dict[int, Line] | None = None,
                 rules: list[tuple] = ()) -> list[Block]:
    """Lines -> paragraphs. A line joins the block whose LAST line is right
    above it, wherever that block is in the list: something beside a line (a
    bullet, the next cell) used to end its paragraph."""
    blocks: list[Block] = []
    marks = marks or {}
    slack = {id(ln): f for ln, f in zip(lines, _slack(lines, rules))}
    for ln in lines:
        size, lb = _size(ln), ln.box
        home = None
        row = [(o.box, _is_rtl(o)) for o in lines if 0 < o.box[1] - lb[1] < 3 * size and re.search(r"[^\W\d_]{2}", _text(o))]
        for bk in reversed(blocks[-40:]):
            prev = bk.lines[-1]
            pb, psize = prev.box, _size(prev)
            gap = pb[1] - lb[3]                      # space between prev bottom and this top
            overlap = min(pb[2], lb[2]) - max(pb[0], lb[0])
            if gap > 1.0 * size and ln.chars and prev.chars and ln.chars[0].font == prev.chars[0].font == "scan" \
                    and abs(pb[0] - lb[0]) < 0.6 * size and abs(pb[2] - lb[2]) < 0.6 * size \
                    and lb[2] - lb[0] > 20 * size:
                # two full lines of one justified paragraph: a scan's word boxes stop
                # at the x-height (Hebrew has few ascenders), so measure baseline to baseline
                gap = min(gap, statistics.median(c.y for c in prev.chars)
                          - statistics.median(c.y for c in ln.chars) - size)
            if abs(size - psize) <= 0.15 * psize and -0.3 * size <= gap <= 1.0 * size \
                    and overlap > 0.3 * min(pb[2] - pb[0], lb[2] - lb[0]) and not _walled(rules, pb, lb) \
                    and not any(_before(b, pb, r) and min(b[2], lb[2]) - max(b[0], lb[0]) > size for b, r in row):
                home = bk
                break
        # justified: a full line, ending on one edge with its neighbour, goes on
        # unless a sentence ends there and a capital opens the next. A form's
        # answer column to the right made the free space look like an early end,
        # so each line of a paragraph was translated alone, and one came back
        # in English. (Left to right only: a Latin item letter, "b", stands at
        # a right-to-left line's far edge.)
        full = home is not None and _full(home.lines[-1], home.lines[-2:-1] + [ln]) and not (
            SENTENCE_END.search(_text(home.lines[-1])) and not _text(ln)[:1].islower())
        if home is not None and id(ln) not in marks \
                and (full or _wraps(home.lines[-1], slack[id(home.lines[-1])], ln)) \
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
    bk.family, bk.font = _family(fonts[0]), fonts[0]
    bk.style = fonts[1]
    bk.color = statistics.mode(c.color for c in chars)
    lefts = [ln.box[0] for ln in bk.lines]
    rights = [ln.box[2] for ln in bk.lines]
    tol = bk.size * 0.6
    l_even = max(lefts) - min(lefts) < tol
    r_even = max(rights) - min(rights) < tol
    mids = [(a + b) / 2 for a, b in zip(lefts, rights)]
    if len(bk.lines) > 2 and l_even and r_even:
        bk.align = "J"
    elif len(bk.lines) > 1 and max(mids) - min(mids) < tol and not l_even and not r_even \
            and not (NUMBERED.match(first := _text(bk.lines[0])) or LIST_MARK.match(first)):
        bk.align = "C"                               # (an item under its hanging number only looks centred)
    elif r_even and not l_even:
        bk.align = "R"
    else:
        bk.align = "L"
    if len(bk.lines) == 1 and bk.align == "L" and RTL.search("".join(c.c for c in chars)):
        bk.align = "R"                               # one such line: assume it hugs the right


LTR_RUN = re.compile(rf"(?!{RTL.pattern})[^\W_]")          # digits and the letters of a left-to-right word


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
        inner = RTL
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
    styled word (bold, italic, another colour) as a span."""
    base = bk.style, None
    out, sn, cur_style, buf = [], 0, None, []

    def look(c):
        far = sum(abs(a - b) for a, b in zip(c.color, bk.color)) > 90 and c.font != "scan"
        return c.style, c.color if far else None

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
            if prev.rstrip().endswith("-") and chars and chars[0].c.islower():
                while buf and not buf[-1].strip():
                    buf.pop()
                word = re.split(r"\s", prev.rstrip())[-1]
                if buf and "-" not in word[:-1]:      # "left-to-" / "right" keeps its own hyphen
                    buf.pop()
            else:
                buf.append(" ")
        for c in chars:
            style = look(c)
            if style != cur_style and c.c.strip():
                flush()
                cur_style = style
            buf.append(c.c)
    flush()
    return languages.together(re.sub(r"\s+", " ", "".join(out)).strip())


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


_PATH = {"m", "l", "c", "v", "y", "h", "re"}
_PAINT = {"S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n"}


def has_drawings(pdf, pno: int) -> bool:
    """Anything on the page that is not text: pictures, strokes, notes, fields."""
    import pikepdf
    page = pdf.pages[pno]
    if page.obj.get("/Annots"):
        return True
    res = page.obj.get("/Resources") or page.resources
    if res.get("/XObject"):
        return True
    return any(str(op) in ("c", "v", "y", "BI", "INLINE IMAGE") for _, op in pikepdf.parse_content_stream(page))


def drop_drawn(pdf, pno: int, boxes: list[tuple]) -> int:
    """Drop the pictures, pen strokes and notes standing in `boxes` (page
    space), and every signature field; how many places were cleared."""
    import pikepdf
    page = pdf.pages[pno]

    def within(b) -> int | None:
        for i, q in enumerate(boxes):
            w, h = min(b[2], q[2] + 4) - max(b[0], q[0] - 4), min(b[3], q[3] + 4) - max(b[1], q[1] - 4)
            if w >= 0 and h >= 0 and w * h >= 0.6 * max(1e-6, (b[2] - b[0]) * (b[3] - b[1])) \
                    and w >= 0.6 * (b[2] - b[0]) and h >= 0.6 * (b[3] - b[1]):
                return i
        return None

    done: set = set()
    annots = page.obj.get("/Annots")
    if annots is not None:
        keep = []
        for a in annots:
            r = [float(v) for v in a.get("/Rect", [0, 0, 0, 0])]
            box = (min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3]))
            at = within(box)
            if a.get("/FT") == "/Sig" or at is not None and a.get("/Subtype") != "/Link":
                done.add(at if at is not None else f"field{len(done)}")
            else:
                keep.append(a)
        if len(keep) < len(annots):
            page.obj["/Annots"] = pikepdf.Array(keep)
    if not boxes:
        return len(done)
    xobjects = (page.obj.get("/Resources") or page.resources).get("/XObject") or {}
    ctm, stack, out, path, pts = (1, 0, 0, 1, 0, 0), [], [], [], []
    for operands, op in pikepdf.parse_content_stream(page):
        o, at = str(op), None
        if o == "q":
            stack.append(ctm)
        elif o == "Q":
            ctm = stack.pop() if stack else (1, 0, 0, 1, 0, 0)
        elif o == "cm":
            ctm = _mul(tuple(float(v) for v in operands), ctm)
        elif o in _PATH:
            v = [float(x) for x in operands]
            if o == "re":
                v = [v[0], v[1], v[0] + v[2], v[1] + v[3]]
            pts += [_mul((1, 0, 0, 1, v[i], v[i + 1]), ctm)[4:6] for i in range(0, len(v), 2)]
            path.append((operands, op))
            continue
        elif o in ("W", "W*"):
            path.append((operands, op))
            continue
        elif o in _PAINT:
            if pts and o != "n" and not any(str(p[1]) in ("W", "W*") for p in path):
                at = within(_union([(x, y, x, y) for x, y in pts]))
            if at is None:
                out += path
            path, pts = [], []
        elif o == "Do" or o == "INLINE IMAGE":
            unit, m = [(0, 0), (1, 0), (0, 1), (1, 1)], ctm
            xo = xobjects.get(operands[0]) if o == "Do" else None
            if xo is not None and xo.get("/Subtype") == "/Form":
                b = [float(v) for v in xo.get("/BBox", [0, 0, 1, 1])]
                unit = [(x, y) for x in (b[0], b[2]) for y in (b[1], b[3])]
                m = _mul(tuple(float(v) for v in xo.get("/Matrix", [1, 0, 0, 1, 0, 0])), ctm)
            at = within(_union([(*_mul((1, 0, 0, 1, x, y), m)[4:6],) * 2 for x, y in unit]))
        if at is not None:
            done.add(at)
            continue
        out.append((operands, op))
    page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out + path))
    return len(done)


# ------------------------------------------------------------------ write

@functools.lru_cache(maxsize=256)
def _holds(path: str, letter: str) -> bool:
    from fontTools.ttLib import TTFont
    return ord(letter) in TTFont(path, lazy=True).getBestCmap()


def _font_path(font: str, style: str, letter: str = "") -> str | None:
    """The file for a font id (or an original's family) in one style: the first
    one here that holds `letter`, so a script a font lacks is not drawn empty."""
    files = FONTS[FAMILY_FONT.get(font, font)][2]
    for name in files.get(style) or files[""]:
        for d in FONT_DIRS:
            path = os.path.join(d, name) if d else ""
            if d and os.path.exists(path) and (not letter or _holds(path, letter)):
                return path
    if style:
        return _font_path(font, "", letter)    # no bold file: regular beats nothing
    last = next((s.fallback for s in languages.alphabets() if letter and s.has(letter)), "arial")
    if font not in ("sans", last):
        return _font_path(last, "", letter)
    return None


# Signs that take no width and no part in the reading order, before and after words in another colour.
TINT, PLAIN = 0xE0020, chr(0xE007F)
BREAK = "\u200b"          # where a line may end, in a script that has no spaces
TINTED = re.compile("([\U000E0020-\U000E007F])")


def _sheet():
    """An fpdf2 document that also reads the colour signs `_md` writes: its
    markdown knows bold, italic and underlined, and every coloured word came out black."""
    from fpdf import FPDF

    class Sheet(FPDF):
        def _parse_chars(self, text, markdown, *, _initial_emphasis=None):
            for part in TINTED.split(text):
                if not TINTED.match(part or " "):
                    yield from super()._parse_chars(part, markdown, _initial_emphasis=_initial_emphasis)
                    _initial_emphasis = getattr(self, "_markdown_emphasis", _initial_emphasis) if markdown else _initial_emphasis
                elif part == PLAIN:
                    self.text_color = self.usual
                else:
                    self.usual = self.text_color
                    self.set_text_color(*next(c for c, k in self.inks.items() if k == ord(part) - TINT))

        def _render_styled_text_line(self, text_line, *args, **kw):
            for f in text_line.fragments:            # the line is broken: a file with these in it could not be searched
                f.characters = [c for c in f.characters if c != BREAK]
            return super()._render_styled_text_line(text_line, *args, **kw)
    sheet = Sheet(unit="pt")
    sheet.inks = {}                            # colour -> its sign's number, on this document
    return sheet


_HEIGHTS: dict[tuple, float] = {}


def _letter_height(path: str, script) -> float:
    """How tall a font file draws this alphabet's `probe` letter, in ems."""
    if (path, script.id) not in _HEIGHTS:
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.ttLib import TTFont
        f = TTFont(path, lazy=True)
        glyph = f.getBestCmap().get(ord(script.probe))
        pen = BoundsPen(f.getGlyphSet())
        if glyph:
            f.getGlyphSet()[glyph].draw(pen)
        _HEIGHTS[path, script.id] = (pen.bounds[3] / f["head"].unitsPerEm) if pen.bounds else script.height
    return _HEIGHTS[path, script.id]


@functools.lru_cache(maxsize=1)
def _usual_heights() -> dict[str, float]:
    return {c: s.height for s in languages.alphabets() for c in s.plain}


def _seen_height(chars: list) -> dict[str, float]:
    """The original's letter height in ems per font, measured on the page
    against the usual one for its alphabet: 1.14 for Arial, 1.0 for Times."""
    got: dict[str, list[float]] = {}
    usual = _usual_heights()
    for c in chars:
        if c and c.size > 3 and c.c in usual:
            got.setdefault(c.font, []).append((c.box[3] - c.y) / c.size / usual[c.c])
    return {f: statistics.median(v) for f, v in got.items() if len(v) >= 8}


def _md(marked: str, spans: dict, base: str = "", inks: dict | None = None) -> tuple[str, bool]:
    """The translation as fpdf2 markdown when that is safe; plain text
    otherwise (fpdf2's markdown has no escape, so text that holds `**`, `__`,
    `--` or `~~` itself is drawn in the base style). Each mark TOGGLES, so a
    span marks only where it differs from the block. A colour is a zero-width
    sign (`_Sheet`)."""
    pieces = markup.parse(marked)
    plain = "".join(p.text for p in pieces)
    if not spans or re.search(r"\*\*|__|--|~~", plain):
        return plain, False
    out = []
    for p in pieces:
        st, colour = spans.get(p.span, (base, None)) if p.span else (base, None)
        core = p.text.strip()
        t = core
        for flag, mark in (("U", "--"), ("I", "__"), ("B", "**")):
            if core and (flag in st) != (flag in base):
                t = f"{mark}{t}{mark}"
        if core and colour and inks is not None:
            t = chr(TINT + inks.setdefault(colour, len(inks) % 95)) + t + PLAIN
        out.append(p.text.replace(core, t, 1) if core else p.text)
    return "".join(out), True


def _word_boxes(ln: Line) -> list[tuple]:
    out, cur = [], []
    for c in [*ln.chars, None]:
        if c is not None and c.c.strip():
            cur.append(c.box)
        elif cur:
            out.append(_union(cur))
            cur = []
    return out


def _opened(data: bytes):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise TranslateError("This PDF cannot be opened: it may be password-protected "
                             "or damaged. Remove the password and try again.") from e


class PdfDoc(Document):
    def __init__(self, data: bytes, among: tuple[str, ...] = (), reading=None):
        self.notes: list[str] = []
        self.scans: dict[int, scans.Scan] = {}         # pages that are a picture of text
        self.data = self._read_scans(data, among or languages.DEFAULT, reading)
        self.blocks: list[Block] = []
        self.segments: list[str] = []
        self.heights: dict[str, list[float]] = {}      # font -> how tall its letters look, per page
        self.edges: dict[int, tuple] = {}              # the visible page's left and right
        self.follow: list[Block] = []                  # untranslated, but moved with the text
        self.kept: dict[int, list[Line]] = {}          # lines left as they are, per page
        self.leads: dict[int, dict[tuple, float]] = {}    # where the spaces before a letter start
        self.boxes: dict[int, list[tuple]] = {}        # every line's box, per page (room to grow)
        self.taken: dict[int, dict[int, tuple]] = {}   # where each block stands while a page is laid out
        self.depths: dict[int, list[float]] = {}       # list numbers' depths per page, and their hangs (`_hang`)
        self.hangs: dict[tuple, list[float]] = {}
        self.rules: dict[int, list[tuple]] = {}        # ruled lines, cells and bars, per page
        self.unders: dict[int, list[tuple]] = {}       # underlines: part of the text, not the page
        self.solid: dict[int, list[tuple]] = {}        # logos, stamps, signatures: nothing is set over them
        self.marks: dict[int, list[tuple]] = {}        # a scan's small marks too: a widened line stops at them
        with PDFIUM_LOCK:
            doc = _opened(self.data)
            self.page_count = len(doc)
            read = [scans.chars(self.scans[i], Char) if i in self.scans else read_chars(doc[i])
                    for i in range(self.page_count)]
            stored = [[] if i in self.scans else r for i, r in enumerate(read)]
            liars = lying_digits(stored)
            fixed = sum(read_digits(doc[i], r, liars) for i, r in enumerate(stored))
            drawn = [group_lines(chars) if any(chars) else [] for chars in read]
            turn_brackets(drawn)
            for i in range(self.page_count):
                page = doc[i]
                chars = read[i]
                if not any(chars):
                    if i in self.scans:
                        self.notes.append(f"page {i + 1}: no text could be read on this scan")
                    elif not any(n.startswith(f"page {i + 1}:") for n in self.notes):
                        self.notes.append(f"page {i + 1}: no text layer, left as it is")
                    continue
                self.rules[i] = self.scans[i].rules if i in self.scans else read_rules(page)
                x0, _, x1, _ = visible(page)
                self.edges[i] = (x0, x1)
                self.leads[i] = leading_spaces(chars)
                # (a scan's letters each carry their word's box, and its size was read from their height)
                for font, h in _seen_height(chars if i not in self.scans else []).items():
                    self.heights.setdefault(font, []).append(h)
                lines = drawn[i]
                self.unders[i] = underline(lines, self.rules[i])
                gone = set(self.unders[i])
                self.rules[i] = [q for q in self.rules[i] if q not in gone]
                lines = split_lines(lines, self.rules[i])
                rtl = read_direction(lines)
                lines, marks = take_markers(lines, self.rules[i])
                self.boxes[i] = [ln.box for ln in [*lines, *marks.values()]]
                self.solid[i] = [b for b in (scans.pictures(self.scans[i]) if i in self.scans else read_pictures(page))
                                 if not any(_over(b, o) > 0.5 for o in self.boxes[i])]
                if i in self.scans:
                    self.marks[i] = [b for b in scans.marks(self.scans[i])
                                     if not any(_over(b, o) > 0.5 for o in self.boxes[i])]
                for bk in group_blocks(lines, i, marks, self.rules[i]):
                    self._placed(bk)
                    seg = block_segment(bk)
                    if sum(bk.color) > 300 and i not in self.scans:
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
        if liars:
            self.notes.append(f"the numbers stored in this PDF differ from the ones it shows; {fixed} digit(s) "
                              "were read from the page instead, so check its numbers")

    def _read_scans(self, data: bytes, among: tuple[str, ...], reading) -> bytes:
        """The document with each scanned page set straight, and its words read
        into `self.scans`. The lock is let go between pages: reading takes
        seconds, and a page shown on screen must not wait for all of them."""
        import pikepdf
        with PDFIUM_LOCK:
            doc = _opened(data)
            todo = [i for i in range(len(doc)) if scans.is_scan(doc[i])]
        langs = scans.codes(among)
        why = scans.ocr.missing(langs) if todo else ""
        if why:
            self.notes += [f"page {i + 1}: a scan, not translated ({why})" for i in todo]
        todo = [] if why else todo
        for k, i in enumerate(todo):
            if reading:
                reading(k + 1, len(todo))
            with PDFIUM_LOCK:
                shot = scans.shoot(doc[i])
            self.scans[i] = scans.look(*shot, langs)
            langs = self.scans[i].langs             # the next page is most likely in it too
            if self.scans[i].unread:
                self.notes.append(f"page {i + 1}: {self.scans[i].unread} line(s) of the scan were too unclear "
                                  "to read and were left as they are")
        with PDFIUM_LOCK:
            doc.close()
        if not self.scans:
            return data
        pdf = pikepdf.open(io.BytesIO(data))
        for i, sc in self.scans.items():
            pdf.pages[i] = scans.image_page(pdf, sc)
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()

    def _placed(self, bk: Block) -> None:
        """A line that belongs to a PLACE on the page, not to the side it is
        read from: the name under a signature line, a title in the middle."""
        if len(bk.lines) != 1 or bk.marker:
            return
        (x0, y0, x1, y1), size, boxes = bk.box, bk.size, self.boxes[bk.page]
        rules = self.rules.get(bk.page, [])
        page_l, page_r = min(b[0] for b in boxes), max(b[2] for b in boxes)
        wide = page_r - page_l
        for r in rules:
            if r[3] - r[1] < 3 and 3 * size < r[2] - r[0] < 0.6 * wide and -0.3 * size < r[1] - y1 < 1.6 * size \
                    and x0 > r[0] - 2 * size and x1 < r[2] + 2 * size and not any(
                        q[3] - q[1] > size and (abs(q[0] - r[0]) < 3 or abs(q[2] - r[2]) < 3) for q in rules):
                bk.anchor = (min(r[0], x0), max(r[2], x1))
                if abs((x0 + x1) - (r[0] + r[2])) < 0.8 * size:
                    bk.align = "C"
                return
        for r in [q for q in rules if q[3] - q[1] > 1.2 * size and _over(q, bk.box) > 0.95] + [
                (q[0], 0, q[2], 0) for q in self.marks.get(bk.page, []) if -size < q[1] - y1 < 2 * size]:
            # the middle of a button or a coloured bar, or under an icon
            if abs((x0 + x1) - (r[0] + r[2])) < 0.8 * size and (not r[3] or r[2] - r[0] > x1 - x0 + 3 * size):
                bk.align = "C"
                return
        # an icon beside it counts as company too: a screenshot's row, next to its
        # logo, sat mid-page by chance and was centred as a title (2026-12-22)
        beside = boxes + self.solid.get(bk.page, []) + self.marks.get(bk.page, [])
        alone = not any(b[1] < y1 - 1 and b[3] > y0 + 1 and b != bk.lines[0].box for b in beside)
        # in the middle of the text, or of the page itself: a letter's text sits
        # right of a footer's, and its centred title was taken for right-aligned
        near, far = self.edges.get(bk.page, (page_l, page_r))
        middle = (abs((x0 + x1) - (page_l + page_r)) < 0.04 * wide
                  or abs((x0 + x1) - (near + far)) < 0.04 * (far - near))
        if alone and min(x0 - page_l, page_r - x1) > 0.1 * wide and middle:
            bk.align = "C"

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
    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL,
                src: str | None = None) -> bytes:
        self.tgt = tgt
        self._place_of = {id(b): self.places[i] for i, b in enumerate(self.blocks) if i in self.places}
        src = src or languages.source_of(self.segments, tgt)
        self.fallbacks = "arial", languages.get(src).script.fallback      # for a sign the chosen font lacks, a name kept as it was
        self.turns = languages.get(src).rtl != languages.get(tgt).rtl
        import pikepdf
        pdf = pikepdf.open(io.BytesIO(self.data))
        by_page: dict[int, list[tuple[Block, str]]] = {}
        for bk, seg, t in zip(self.blocks, self.segments, translations):
            if src != tgt and t == seg and languages.surely(markup.plain(seg), tgt, (src, tgt)):
                continue                                # in the target language already: not touched at all
            by_page.setdefault(bk.page, []).append((bk, t))
        for bk in self.follow:
            by_page.setdefault(bk.page, []).append((bk, markup.escape(_text(bk.lines[0]))))

        # 1. remove the old text; each block padded by its OWN size (one page-wide
        #    pad, set by the smallest footer, left justified lines behind: QA C6)
        for pno, items in by_page.items():
            mk = [bk.marker for bk, _ in items if bk.marker]
            if pno in self.scans:
                gone = [b for bk, _ in items for ln in bk.lines for b in _word_boxes(ln)] + [m.box for m in mk]
                scans.set_picture(pdf, pdf.pages[pno], scans.erase(
                    self.scans[pno], gone + self.unders.get(pno, []), self.rules.get(pno, [])))
                continue
            lead = [(x, c.y, x, c.y) for bk, _ in items for ln in [*bk.lines, *([bk.marker] if bk.marker else [])]
                    for c in ln.chars
                    for x in [self.leads.get(pno, {}).get(_spot(c))] if x is not None]
            strip_text(pdf, pno, [bk.box for bk, _ in items] + [m.box for m in mk] + lead,
                       [bk.size * 0.8 for bk, _ in items] + [_size(m) * 0.5 for m in mk] + [0.5] * len(lead),
                       self.unders.get(pno, []))
        if style.signatures == "remove":
            self._unsign(pdf)
        left = self._left_behind(pdf, by_page)
        for pno, bks in left.items():                     # second pass, wider, where it showed
            strip_text(pdf, pno, [bk.box for bk in bks], [bk.size * 2.5 for bk in bks])
        for pno, bks in self._left_behind(pdf, {p: [(b, "") for b in v] for p, v in left.items()}).items():
            self.notes.append(f"page {pno + 1}: {len(bks)} block(s) of the original text could "
                              "not be removed and show under the translation")
        lost = self._lost_kept(pdf)

        # 2. draw, on a page the size of the MediaBox (a CropBox or /Rotate put the
        #    overlay in the wrong place when sized from the visible page: QA C7)
        over = _sheet()
        over.set_auto_page_break(False)
        over.set_margins(0, 0, 0)
        over.c_margin = 0
        loaded: set = set()
        boxes = {}
        for pno in range(self.page_count):
            mb = [float(v) for v in pdf.pages[pno].mediabox]
            boxes[pno] = mb
            over.add_page(format=(mb[2] - mb[0], mb[3] - mb[1]))
            self.taken[pno] = {id(bk): bk.box for bk, _ in by_page.get(pno, [])}
            self.depths[pno] = []
            plans = [self._plan(over, bk, t, tgt, loaded, style) for bk, t in by_page.get(pno, [])]
            self._flow(over, plans, pno, mb)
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

    def _unsign(self, pdf) -> None:
        """Take the handwritten signatures out. On a scan their ink is painted
        over; otherwise what draws them (a picture, pen strokes, a signature
        field) is dropped. Found on the ORIGINAL page, its words known."""
        import numpy as np
        gone = 0
        for pno in range(self.page_count):
            sc = self.scans.get(pno)
            if sc:
                im, scale, high, left = scans.picture(sc), sc.scale, sc.height, 0.0
                words = [(w.text, w.box) for w in sc.words if w.sure >= 70]
                lines = [scans.to_pixels(sc, r) for r in self.rules.get(pno, []) + self.unders.get(pno, [])]
            else:
                if not has_drawings(pdf, pno):
                    continue
                with PDFIUM_LOCK:
                    doc = _opened(self.data)
                    page = doc[pno]
                    left, low, right, high = visible(page)
                    if page.get_rotation():
                        doc.close()
                        continue
                    scale = min(150 / 72, 4000 / max(right - left, high - low))
                    im = np.array(page.render(scale=scale).to_pil().convert("RGB"))
                    read = [c for c in read_chars(page) if c]
                    doc.close()
                words = []
                for ln in group_lines(read) if read else []:
                    for b in _word_boxes(ln):
                        words.append(("", b))
                    words.append((_text(ln), ln.box))
                words = [(t, ((b[0] - left) * scale, (high - b[3]) * scale, (b[2] - left) * scale,
                              (high - b[1]) * scale)) for t, b in words]
                lines = [((b[0] - left) * scale, (high - b[3]) * scale, (b[2] - left) * scale, (high - b[1]) * scale)
                         for b in self.rules.get(pno, []) if min(b[2] - b[0], b[3] - b[1]) < 3]
            found = signatures.find(im, words, lines, scale, self.eye)
            boxes = [(x0 / scale + left, high - y1 / scale, x1 / scale + left, high - y0 / scale)
                     for x0, y0, x1, y1 in found]
            if sc and boxes:
                gone += len(boxes)
                words_at = [b for ln in self.kept.get(pno, []) for b in _word_boxes(ln)]
                ruled = [r for r in self.rules.get(pno, []) if not any(
                    q[0] - 4 <= r[0] and r[2] <= q[2] + 4 and q[1] - 4 <= r[1] and r[3] <= q[3] + 4 for q in boxes)]
                scans.set_picture(pdf, pdf.pages[pno], scans.erase(
                    sc, boxes, ruled + words_at, over=scans.page_picture(pdf.pages[pno])))
            if not sc:
                gone += drop_drawn(pdf, pno, boxes)
        self.notes.append(signatures.removed(gone))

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
                if pno in self.scans:
                    continue                            # in the picture, where it always was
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
        for font in dict.fromkeys((family, *self.fallbacks)):
            for style in ("", "B", "I", "BI"):
                if (font, style) in loaded:
                    continue
                path = _font_path(font, style, languages.get(self.tgt).script.probe)
                if path is None:
                    raise TranslateError(f"No font with {languages.name(self.tgt)} letters was found on the main "
                                         "computer, so PDF translations cannot be written. "
                                         "Install one (Liberation, DejaVu or Arial).")
                kw = {"variations": {"wght": 700 if "B" in style else 400}} if "-wght" in path else {}
                over.add_font(f"T{font}", style, path, **kw)
                loaded.add((font, style))
        over.set_fallback_fonts([f"T{f}" for f in dict.fromkeys(self.fallbacks)], exact_match=False)

    def _room(self, bk: Block, align: str) -> tuple[float, float]:
        """Where a block is drawn, left to right. Its box is only as wide as its
        source words, so a longer translation was squeezed to 60% (QA C8); and
        when the alignment flips with the language, text that hugged the right
        edge in Hebrew started mid-page in English. So it may widen to the
        nearest text beside it, the cell border or bar it sits in, or the
        page's text edge — on ONE side only, so that two cells side by side
        never grow into each other: kept alignment grows away from its anchor;
        a flipped one moves its anchor to the free edge. `self.taken` holds the
        other blocks whole, and as widened so far: a block beside a ragged
        paragraph saw only the line next to it, and two columns each took the
        space between them."""
        x0, y0, x1, y1 = bk.box
        if bk.anchor:
            return bk.anchor
        if bk.marker:
            x0, x1 = min(x0, bk.marker.box[0]), max(x1, bk.marker.box[2])
        boxes = self.boxes.get(bk.page, [])
        if not boxes:
            return x0, x1
        page_l, page_r = min(b[0] for b in boxes), max(b[2] for b in boxes)
        near, far = self.edges[bk.page]
        if len(bk.lines) == 1:                       # a heading may reach the page's own margin
            page_l, page_r = min(page_l, near + far - page_r), max(page_r, near + far - page_l)
        own = {ln.box for ln in bk.lines} | ({bk.marker.box} if bk.marker else set())
        around = boxes + self.solid.get(bk.page, []) + self.marks.get(bk.page, []) + [
            b for k, b in self.taken.get(bk.page, {}).items() if k != id(bk)]
        band = [b for b in around if b[1] < y1 - 1 and b[3] > y0 + 1 and b not in own]
        lefts = [b[2] + bk.size for b in band if b[2] <= x0 + 1]
        rights = [b[0] - bk.size for b in band if b[0] >= x1 - 1]
        mid, inset = (y0 + y1) / 2, 0.3 * bk.size
        for r in self.rules.get(bk.page, []):
            if r[1] <= mid <= r[3] and r[3] - r[1] > 0.8 * bk.size:
                lefts += [x + inset for x in (r[0], r[2]) if x <= x0 + 1]
                rights += [x - inset for x in (r[0], r[2]) if x >= x1 - 1]
            elif r[3] - r[1] < 3 and r[2] - r[0] > 2 * bk.size and -0.8 * bk.size < r[1] - y0 < 0.4 * (y1 - y0):
                lefts += [r[2] + inset] if r[2] <= x0 + 1 else []      # a form's blank to write on
                rights += [r[0] - inset] if r[0] >= x1 - 1 else []
        flipped = bk.align != "C" and align != bk.align
        if flipped:
            # the side it moves to keeps the margin the text kept on the side it
            # came from, mirrored on the page; and only that: on a page read from
            # the right the leftmost text is ragged, and holding to it stopped a
            # paragraph mid-page beside lines that reached the margin
            text_l, text_r = _margins(boxes)
            lefts.append(near + far - text_r)
            rights.append(near + far - text_l)
            # and it keeps to its column: beside the end of a shorter one, a paragraph
            # ran across both. A column is a paragraph's edge no other paragraph crosses
            paras = [o.box for o in self.blocks if o.page == bk.page and len(o.lines) > 1]
            open_ = [x for o in paras for x in (o[0], o[2]) if not any(q[0] + 5 < x < q[2] - 5 for q in paras)]
            lefts += [x + bk.size for x in open_ if x <= x0 - 3 and any(o[2] == x for o in paras)]
            rights += [x - bk.size for x in open_ if x >= x1 + 3 and any(o[0] == x for o in paras)]
            lo, hi = min(max(lefts), x0), max(min(rights), x1)
        else:
            lo, hi = min(max(lefts + [page_l]), x0), max(min(rights + [page_r]), x1)
        if align in ("R", "J"):
            return (x0, hi) if flipped else (lo, x1)
        if align == "L":
            return (lo, x1) if flipped else (x0, hi)
        grow = max(0.0, min(x0 - lo, hi - x1))
        return x0 - grow, x1 + grow

    def _ticked(self, bk: Block) -> bool:
        """Does a drawn box to tick stand right before the block's first word?"""
        x0, y0, x1, y1 = bk.box
        return any(0.5 < (r[2] - r[0]) / bk.size < 1.4 and abs((r[2] - r[0]) - (r[3] - r[1])) < 2 and r[1] < y1 and r[3] > y0
                   and -1 < (r[0] - x1 if bk.align == "R" else x0 - r[2]) < 1.2 * bk.size
                   for r in self.rules.get(bk.page, []))

    def _moved(self, bk: Block, where: str, x0: float, x1: float) -> tuple[float, float]:
        """Where the user put a block: as wide as it was going to be, against the
        page text's left or right margin, or in the middle of the page."""
        near, far = self.edges[bk.page]
        boxes = self.boxes.get(bk.page) or [bk.box]
        # the side more lines keep to is the margin; the other side is its mirror
        # (a page read from the right has ragged left ends, and two short lines
        # starting together there are no margin)
        (text_l, on_l), (text_r, on_r) = _edge([b[0] for b in boxes], -1), _edge([b[2] for b in boxes], 1)
        if on_r > on_l:
            text_l = near + far - text_r
        elif on_l > on_r:
            text_r = near + far - text_l
        if text_r - text_l < 3 * bk.size:              # nothing to go by: the page's own edges
            text_l, text_r = near, far
        w = min(x1 - x0, text_r - text_l)
        if where == "L":
            return text_l, text_l + w
        if where == "R":
            return text_r - w, text_r
        mid = (near + far) / 2
        return mid - w / 2, mid + w / 2

    def _plan(self, over, bk: Block, marked: str, tgt: str, loaded: set, style: Style) -> dict:
        """The block's text, font, place and the size it SHOULD have: the one
        whose letters look as big as the original's, times the user's choice."""
        chosen = style.font(tgt)
        font = bk.family if chosen == ORIGINAL_FONT or bk.family == "mono" else chosen
        self._fonts(over, font, loaded)
        mark = None
        marked = TINTED.sub("", marked)          # the document's own (inside a flag emoji) are not our colours
        if bk.marker:
            m = _text(bk.marker)
            mark = split_letter(m, tgt)[0].strip() or _glyph(m or "•")
        plain, marked = markup.plain(marked), languages.apart(marked, BREAK)
        text, rich = _md(marked, bk.spans, bk.style, over.inks)
        lang = languages.get(tgt)
        align = bk.align                        # text that changes direction changes sides
        if self.turns and not self._ticked(bk):         # (a box's label belongs beside its box)
            align = {(True, "L"): "R", (False, "R"): "L"}.get((lang.rtl, align), align)
        x0, x1 = self._room(bk, align)
        moved = self._place_of.get(id(bk))
        if moved:
            align, (x0, x1) = moved, self._moved(bk, moved, x0, x1)
        self.taken[bk.page][id(bk)] = (x0, bk.box[1], x1, bk.box[3])
        hung = None
        # The paragraph's direction is the LANGUAGE's, not its first letter's:
        # "A: הגדלת מענק" otherwise ran left to right, its A on the wrong side.
        own, usual = lang.script, lang.script.height
        looked = statistics.median(self.heights.get(bk.font) or [1.0])
        scale = looked / (_letter_height(_font_path(font, "", own.probe), own) / usual)
        size = bk.size * min(1.2, max(1 / 1.2, scale)) * style.size
        if mark:
            hung = self._hang(over, bk, mark, font, size, lang.rtl, x0, x1)
            if hung is None:                     # nowhere to hang it: it leads the text, as before
                text, rich = _md(f"{mark} {marked}", bk.spans, bk.style, over.inks)
            else:
                x0, x1 = hung["x0"], hung["x1"]
        plan = {"bk": bk, "plain": plain, "text": text, "rich": rich, "align": align,
                "dir": ("rtl" if lang.rtl else "ltr") if own.has(text) else None, "font": font,
                "x0": x0, "width": x1 - x0 + 2, "top": bk.box[3], "want": size, "size": size, "hung": hung,
                # the original's line spacing, in lines of its own type; looser than
                # 1.6 is a form's ruled lines, and those are kept as they are
                "lead": max(1.08, bk.pitch / bk.size) if len(bk.lines) > 1 else 1.2}
        # no word cut in two: a label's box narrower than its longest word set
        # "Superviso" over "r in Chief"; the type gets smaller first (to 70%)
        words = languages.apart(plain).split()
        if words:
            over.set_font(f"T{font}", bk.style, size)
            longest = max(over.get_string_width(w) for w in words)
            if longest > plan["width"] - 1:
                plan["want"] = plan["size"] = size = size * max(0.7, (plan["width"] - 1) / longest)
        if len(bk.lines) == 1:                  # a heading a little too long stays one line
            for k in (1.0, 0.95, 0.9, 0.85):
                if self._tall(over, plan, size * k) <= size * k * 1.25:
                    plan["want"] = plan["size"] = size * k
                    break
        return plan

    def _hang(self, over, bk: Block, mark: str, font: str, size: float, rtl: bool,
              x0: float, x1: float) -> dict | None:
        """A list number in a column of its own, the text hanging beside it:
        "1.4.1." then its words, and the lines under them start under the
        words, not under the number. It keeps the original's depth — how far
        the number stood in from the margin its reader starts at — measured
        on the other side when the text changes sides, so a sub-item stays
        deeper than its item. (Written into the line, the numbers ran down
        the margin and every level looked the same.)"""
        boxes = self.boxes.get(bk.page, [])
        if not boxes:
            return None
        mb, tb = bk.marker.box, bk.box
        page_l, page_r = min(b[0] for b in boxes), max(b[2] for b in boxes)
        was_rtl = mb[0] >= tb[2] - 1                  # the number stood right of its text
        depth = page_r - mb[2] if was_rtl else mb[0] - page_l
        gap = mb[0] - tb[2] if was_rtl else tb[0] - mb[2]
        if depth < 0 or depth > 0.25 * (page_r - page_l) or gap < 0:
            depth = 0.0                               # a second column, or not beside it: no depth to keep
        seen = self.depths.setdefault(bk.page, [])
        near = [d for d in seen if abs(d - depth) < 0.6 * bk.size]
        if near:                                      # one level, one column: a scan's few points of wobble
            depth = near[0]
        else:
            seen.append(depth)
        over.set_font(f"T{font}", bk.style, size)
        wide = over.get_string_width(mark)
        hang = max(wide + 0.35 * size, (mb[2] - mb[0]) + gap)
        level = self.hangs.setdefault((bk.page, round(depth)), [])
        hang = next((h for h in level if abs(h - hang) < 0.6 * bk.size), None) or level.append(hang) or hang
        if rtl:
            end = min(x1, page_r - depth)
            out = {"x0": x0, "x1": end - hang, "mark_x": end - wide}
        else:
            start = max(x0, page_l + depth)
            out = {"x0": start + hang, "x1": x1, "mark_x": start}
        if out["x1"] - out["x0"] < 6 * size:          # too narrow to hang in
            return None
        return {**out, "mark": mark, "wide": wide}

    def _tall(self, over, plan: dict, size: float, tight: float = 1.0) -> float:
        """Height of the block set at `size` (infinite: narrower than a letter).
        `tight` closes the line spacing up, to no less than 1.05."""
        from fpdf.errors import FPDFException
        key = (round(size, 2), tight)
        memo = plan.setdefault("memo", {})
        if key not in memo:
            over.set_text_shaping(True, direction=plan["dir"])
            over.set_font(f"T{plan['font']}", plan["bk"].style, size)
            try:
                memo[key] = over.multi_cell(
                    plan["width"], size * max(1.05, plan["lead"] * tight), plan["text"], align=plan["align"],
                    markdown=plan["rich"], dry_run=True, output="HEIGHT", padding=0)
            except FPDFException:
                memo[key] = float("inf")
        return memo[key]

    def _flow(self, over, plans: list[dict], pno: int, mb: list) -> None:
        """Set a page the way a person would: paragraphs that stood under each
        other stay a column, at ONE size. A paragraph that comes out longer
        pushes the next one down into the free space; only when the column is
        full does all of it close up a little, then shrink a little, together.
        (Each block used to shrink alone into its old box, and a page came out
        in five sizes, some of them unreadable.) What stands beside other text
        on its own line — a table's row, a form's label — keeps its place."""
        rules, boxes = self.rules.get(pno, []), self.boxes.get(pno, [])
        plans.sort(key=lambda p: -p["bk"].box[3])
        page_floor = min([b[1] for b in boxes] + [mb[3]])
        floor = min(page_floor, max(mb[1] + 28, page_floor - 60))
        for p in plans:
            bk = p["bk"]
            own = {ln.box for ln in bk.lines} | ({bk.marker.box} if bk.marker else set())
            x0, x1 = p["x0"], p["x0"] + p["width"]
            y0, y1 = bk.box[1], bk.box[3]
            others = [b for b in boxes if b not in own]
            row = any(b[1] < y1 - 1 and b[3] > y0 + 1 for b in others) and len(bk.lines) == 1
            edge = len(bk.lines) == 1 and (y1 < mb[1] + 0.09 * (mb[3] - mb[1]) or y0 > mb[3] - 0.07 * (mb[3] - mb[1]))
            p["fixed"] = row or edge
            stops = [floor]
            for r in rules:
                if r[0] < x1 - 1 and r[2] > x0 + 1 and r[2] - r[0] > 1.5 * bk.size:
                    stops += [y + 1.5 for y in (r[1], r[3]) if y <= y0 + 1]
            stops += [s[3] + 1 for s in self.solid.get(pno, []) if s[0] < x1 - 1 and s[2] > x0 + 1 and s[3] <= y0 + 2]
            p["stop"] = max(stops)
        # who stands right above whom; what cannot move is a floor to the text
        # above it, and no part of the column (one tight header cell had shrunk
        # the whole page under it)
        for i, p in enumerate(plans):
            p["above"] = []
            b = p["bk"].box
            for q in reversed(plans[:i]):
                a = q["bk"].box
                if p["fixed"] or q["fixed"]:
                    if a[1] >= b[3] - 2 \
                            and min(q["x0"] + q["width"], p["x0"] + p["width"]) - max(q["x0"], p["x0"]) > 4:
                        q["stop"] = max(q["stop"], b[3] + 2)
                    continue
                if a[1] >= b[3] - 2 and min(q["x0"] + q["width"], p["x0"] + p["width"]) - max(q["x0"], p["x0"]) > 4 \
                        and not any(q in up["up"] for up in p["above"]) and not _walled(rules, a, b):
                    p["above"].append(q)
            p["up"] = [q for q in p["above"]] + [u for q in p["above"] for u in q["up"]]
        # columns: blocks joined by standing under one another
        col = {id(p): {id(p)} for p in plans}
        for p in plans:
            for q in p["above"]:
                if col[id(p)] is not col[id(q)]:
                    both = col[id(p)] | col[id(q)]
                    for k in both:
                        col[k] = both
        columns = {id(c): [p for p in plans if id(p) in c] for c in col.values()}
        # first the spacing closes up, lines and gaps alike, then the type shrinks
        tried = [(1.0, t) for t in (1.0, 0.92, 0.85, 0.78, 0.7)] + \
                [(round(1 - 0.02 * n, 2), 0.7) for n in range(1, 16)]
        fits: dict[int, tuple] = {}
        for key, ps in columns.items():
            fits[key] = next((t for t in tried if self._lay(over, ps, *t)), tried[-1])
        # Side by side columns of one page share a size when they are close to it,
        # and lone labels alike come down to their group's middle size.
        long = [k for k, ps in columns.items() if len(ps) > 1]
        if long:
            low = min(fits[k] for k in long)
            if low[0] >= 0.84:
                fits.update(dict.fromkeys(long, low))
        lone: dict[tuple, list[int]] = {}
        for k, ps in columns.items():
            if len(ps) == 1:
                bk = ps[0]["bk"]
                lone.setdefault((round(bk.size * 2), bk.style, ps[0]["font"]), []).append(k)
        for same in lone.values():
            mid = sorted(fits[k] for k in same)[len(same) // 2]
            for k in same:
                fits[k] = min(fits[k], mid)
        for key, ps in columns.items():
            ok = self._lay(over, ps, *fits[key], final=True)
            if not ok:                                    # no room at any decent size: each on its own
                for p in ps:
                    self._squeeze(over, p)
        self._alike(plans)

    @staticmethod
    def _alike(plans: list[dict]) -> None:
        """A form's labels or a table's cells that start or end together, each made
        to fit alone, came out in sizes a third apart. The larger come down to a
        tenth over the smallest; never by more than a fifth, or below 7 points."""
        ones = [p for p in plans if len(p["bk"].lines) == 1]
        was = {id(p): p["size"] for p in ones}
        for p in ones:
            a = p["bk"]
            like = [was[id(q)] for q in ones if (b := q["bk"]) and b.style == a.style and abs(b.size - a.size) < 0.3
                    and min(abs(a.box[0] - b.box[0]), abs(a.box[2] - b.box[2])) < 3]
            if len(like) > 2:
                p["size"] = min(p["size"], max(1.1 * min(like), 0.8 * p["want"], 7.0))

    def _lay(self, over, ps: list[dict], scale: float, tight: float, final: bool = False) -> bool:
        """Place a column at one scale; True when everything clears what is
        below it."""
        good = True
        at: dict[int, float] = {}
        tops: dict[int, float] = {}
        for p in ps:                                      # top to bottom
            bk, size = p["bk"], p["want"] * scale
            top = bk.box[3]
            for q in p["above"]:
                gap = max(0.0, q["bk"].box[1] - bk.box[3])
                top = min(top, at[id(q)] - min(gap, max(0.2 * size, tight * gap)))
            if p["fixed"] and top < bk.box[3] - 0.75:
                good, top = False, bk.box[3]
            h = self._tall(over, p, size, tight)
            lead = size * max(1.05, p["lead"] * tight)
            tops[id(p)] = top
            if top - (h - lead) - 0.92 * size < min(p["stop"], bk.box[1]) - 0.2 * size:      # where its last line's ink ends
                good = False
            # one that takes no more lines than the original pushes nothing down: measured
            # by its type alone, each row of a list pushed the next, out of its card at the end
            at[id(p)] = top - (h - lead) - min(0.92 * size, statistics.median(ln.box[3] - ln.box[1] for ln in bk.lines))
        if final:
            for p in ps:
                p.update(top=tops[id(p)], size=p["want"] * scale, tight=tight)
                p["bk"].fit = (scale, good)
        return good

    def _squeeze(self, over, p: dict) -> None:
        """One block back in its own box, as large as fits, never below 60%."""
        bk = p["bk"]
        room = bk.box[3] - min(p["stop"], bk.box[1]) + 0.35 * bk.size
        below = [b[3] for b in self.boxes.get(bk.page, []) if b[3] <= bk.box[1] + 1
                 and b[0] < p["x0"] + p["width"] and b[2] > p["x0"]]
        if below:
            room = max(bk.box[3] - bk.box[1] + 0.35 * bk.size, min(room, bk.box[3] - max(below)))
        size = p["want"]
        while size > p["want"] * MIN_SCALE and self._tall(over, p, size, 0.93) > room + 0.5:
            size = max(p["want"] * MIN_SCALE, size - 0.25)
        ok = self._tall(over, p, size, 0.93) <= room + 0.5
        p.update(size=size, tight=0.93, top=bk.box[3])
        bk.fit = (size / p["want"], ok)

    def _put(self, over, plan: dict, mb: list) -> None:
        from fpdf.errors import FPDFException
        bk, size = plan["bk"], plan["size"]
        over.set_text_shaping(True, direction=plan["dir"])
        over.set_text_color(*bk.color)
        lead = size * max(1.05, plan["lead"] * plan["tight"])
        left = plan["x0"] - 1 - mb[0]
        # a cell centres its line: lift it so the first line's top is the box's
        top = mb[3] - plan["top"] - (lead - size) / 2 - 0.12 * size
        over.set_font(f"T{plan['font']}", bk.style, size)
        if plan.get("hung"):
            h = plan["hung"]
            over.set_xy(h["mark_x"] - mb[0], top)
            over.cell(over.get_string_width(h["mark"]) + 1, lead, h["mark"])
        over.set_xy(left, top)
        try:
            over.multi_cell(plan["width"], lead, plan["text"],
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
