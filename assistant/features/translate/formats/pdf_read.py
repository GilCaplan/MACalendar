"""Reading a PDF page: each character with its box, baseline, size, font and
colour (pypdfium2); characters -> lines -> blocks (a paragraph or a cell). A page
that is a picture is read by `scan.py` and goes through the same steps. What is
found is kept in a `Page`, which `pdf_remove.py` and `pdf_draw.py` work from."""
from __future__ import annotations

import ctypes
import io
import math
import re
import statistics
import threading
from dataclasses import dataclass, field, replace

from assistant.features.translate import languages, markup
from assistant.features.translate.errors import TranslateError
from assistant.features.translate.formats import scan as scans
from assistant.features.translate.formats.scan import MIRROR
from assistant.features.translate.languages import RTL, item_letters, reads_rtl
from assistant.features.translate.style import _font_path

# pdfium is not thread-safe: two pages rendering at once (the panel asks for
# the source and the result page together) corrupted the heap and killed the
# API (QA C2). Every pdfium call in this feature holds this lock.
PDFIUM_LOCK = threading.RLock()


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

    @property
    def parts(self) -> list:
        """Its lines, and its bullet or number."""
        return [*self.lines, *([self.marker] if self.marker else [])]


@dataclass
class Page:
    """One page as it was read, and where its blocks stand while it is laid out."""
    scan: scans.Scan | None = None                       # a page that is a picture of text
    edges: tuple = (0, 0)                                # the visible page's left and right
    boxes: list[tuple] = field(default_factory=list)     # every line's box (room to grow)
    rules: list[tuple] = field(default_factory=list)     # ruled lines, cells and bars
    unders: list[tuple] = field(default_factory=list)    # underlines: part of the text, not the page
    solid: list[tuple] = field(default_factory=list)     # logos, stamps, signatures: nothing is set over them
    marks: list[tuple] = field(default_factory=list)     # a scan's small marks too: a widened line stops at them
    leads: dict[tuple, float] = field(default_factory=dict)     # where the spaces before a letter start
    kept: list[Line] = field(default_factory=list)       # lines left as they are
    taken: dict[int, tuple] = field(default_factory=dict)       # where each block stands while a page is laid out
    depths: list[float] = field(default_factory=list)    # list numbers' depths, and their hangs (`_hang`)
    hangs: dict[int, list[float]] = field(default_factory=dict)

    @property
    def across(self) -> tuple[float, float]:
        """Where the page's text starts and ends."""
        return min(b[0] for b in self.boxes), max(b[2] for b in self.boxes)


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


def _word_boxes(ln: Line) -> list[tuple]:
    out, cur = [], []
    for c in [*ln.chars, None]:
        if c is not None and c.c.strip():
            cur.append(c.box)
        elif cur:
            out.append(_union(cur))
            cur = []
    return out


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


def _seen_height(chars: list) -> dict[str, float]:
    """The original's letter height in ems per font, measured on the page
    against the usual one for its alphabet: 1.14 for Arial, 1.0 for Times."""
    got: dict[str, list[float]] = {}
    usual = {c: s.height for s in languages.alphabets() for c in s.plain}
    for c in chars:
        if c and c.size > 3 and c.c in usual:
            got.setdefault(c.font, []).append((c.box[3] - c.y) / c.size / usual[c.c])
    return {f: statistics.median(v) for f, v in got.items() if len(v) >= 8}


def opened(data: bytes):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise TranslateError("This PDF cannot be opened: it may be password-protected "
                             "or damaged. Remove the password and try again.") from e


def read_scans(data: bytes, among: tuple[str, ...], reading, notes: list[str]) -> tuple[bytes, dict[int, scans.Scan]]:
    """The document with each scanned page set straight, and its words read
    from the picture. The lock is let go between pages: reading takes
    seconds, and a page shown on screen must not wait for all of them."""
    import pikepdf
    with PDFIUM_LOCK:
        doc = opened(data)
        todo = [i for i in range(len(doc)) if scans.is_scan(doc[i])]
    langs, found = scans.codes(among), {}
    why = scans.ocr.missing(langs) if todo else ""
    if why:
        notes += [f"page {i + 1}: a scan, not translated ({why})" for i in todo]
    todo = [] if why else todo
    for k, i in enumerate(todo):
        if reading:
            reading(k + 1, len(todo))
        with PDFIUM_LOCK:
            shot = scans.shoot(doc[i])
        found[i] = scans.look(*shot, langs)
        langs = found[i].langs             # the next page is most likely in it too
        if found[i].unread:
            notes.append(f"page {i + 1}: {found[i].unread} line(s) of the scan were too unclear "
                              "to read and were left as they are")
    with PDFIUM_LOCK:
        doc.close()
    if not found:
        return data, found
    pdf = pikepdf.open(io.BytesIO(data))
    for i, sc in found.items():
        pdf.pages[i] = scans.image_page(pdf, sc)
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue(), found


def read_page(pg: Page, page, no: int, chars: list, lines: list[Line]) -> tuple[list[Block], list[str], list[Block]]:
    """Fill in the record of one page from its characters and lines: (its blocks,
    their segments, the numbers that are not translated but move with the text)."""
    blocks, segments, follow = [], [], []
    pg.rules = pg.scan.rules if pg.scan else read_rules(page)
    pg.edges = visible(page)[::2]
    pg.leads = leading_spaces(chars)
    pg.unders = underline(lines, pg.rules)
    gone = set(pg.unders)
    pg.rules = [q for q in pg.rules if q not in gone]
    lines = split_lines(lines, pg.rules)
    rtl = read_direction(lines)
    lines, marks = take_markers(lines, pg.rules)
    pg.boxes = [ln.box for ln in [*lines, *marks.values()]]
    pg.solid, pg.marks = ([b for b in found if not any(_over(b, o) > 0.5 for o in pg.boxes)] for found in (
        scans.pictures(pg.scan) if pg.scan else read_pictures(page), scans.marks(pg.scan) if pg.scan else ()))
    for bk in group_blocks(lines, no, marks, pg.rules):
        _placed(bk, pg)
        seg = block_segment(bk)
        if sum(bk.color) > 300 and not pg.scan:
            bk.color = top_colour(page, bk)
        letters = re.findall(r"[^\W\d_]", markup.plain(seg))
        if letters and (len(letters) > 2 or languages.is_short_word("".join(letters))):      # "כן", "no"; not a formula's "xy"
            blocks.append(bk)
            segments.append(seg)
        elif _lone(bk, pg, rtl):       # "35.252" on a line of its own
            follow.append(bk)
        else:                          # numbers, bullets, a lone math letter
            pg.kept += bk.parts
    return blocks, segments, follow


def _placed(bk: Block, pg: Page) -> None:
    """A line that belongs to a PLACE on the page, not to the side it is
    read from: the name under a signature line, a title in the middle."""
    if len(bk.lines) != 1 or bk.marker:
        return
    (x0, y0, x1, y1), size, boxes = bk.box, bk.size, pg.boxes
    rules, (page_l, page_r) = pg.rules, pg.across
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
            (q[0], 0, q[2], 0) for q in pg.marks if -size < q[1] - y1 < 2 * size]:
        # the middle of a button or a coloured bar, or under an icon
        if abs((x0 + x1) - (r[0] + r[2])) < 0.8 * size and (not r[3] or r[2] - r[0] > x1 - x0 + 3 * size):
            bk.align = "C"
            return
    # an icon beside it counts as company too: a screenshot's row, next to its
    # logo, sat mid-page by chance and was centred as a title (2026-12-22)
    beside = boxes + pg.solid + pg.marks
    alone = not any(b[1] < y1 - 1 and b[3] > y0 + 1 and b != bk.lines[0].box for b in beside)
    # in the middle of the text, or of the page itself: a letter's text sits
    # right of a footer's, and its centred title was taken for right-aligned
    near, far = pg.edges
    middle = (abs((x0 + x1) - (page_l + page_r)) < 0.04 * wide
              or abs((x0 + x1) - (near + far)) < 0.04 * (far - near))
    if alone and min(x0 - page_l, page_r - x1) > 0.1 * wide and middle:
        bk.align = "C"


def _lone(bk: Block, pg: Page, rtl: bool) -> bool:
    """A number alone on its line at the edge the page is read from: a
    section number. When the text changes sides it goes along; left where
    it was, it stood across the page from the section it numbers."""
    b, (page_l, page_r) = bk.box, pg.across
    if len(bk.lines) != 1 or not re.search(r"\d", _text(bk.lines[0])):
        return False
    if any(o != bk.lines[0].box and o[1] < b[3] - 1 and o[3] > b[1] + 1 for o in pg.boxes):
        return False
    edge = page_r if rtl else page_l
    bk.align = "R" if rtl else "L"
    return abs((b[2] if rtl else b[0]) - edge) < 2 * bk.size
