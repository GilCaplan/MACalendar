"""Writing the translation on a cleaned PDF page: each block in its own box
(fpdf2 + HarfBuzz), right-aligned and right to left for Hebrew, shrunk step by
step until it fits (never below 60% of its size), in a font that holds the
language, then laid over the page."""
from __future__ import annotations

import functools
import io
import re
import statistics

from assistant.features.translate import languages, markup
from assistant.features.translate.errors import TranslateError
from assistant.features.translate.formats.pdf_read import PUA, Block, Line, Page, _family, _text, _walled
from assistant.features.translate.lists import split_letter
from assistant.features.translate.style import ORIGINAL_FONT, Style, _font_path

MIN_SCALE = 0.6
MARGIN_LINES = 3
# Wingdings boxes, empty and ticked; any other symbol-font glyph is a bullet
BOXES = {**dict.fromkeys("\uf06f\uf070\uf071\uf072\uf0a8□❏❑❒☐", "□"),
         **dict.fromkeys("\uf0fe\uf0fd\uf06e■☑☒", "■")}
# Signs that take no width and no part in the reading order, before and after words in another colour.
TINT, PLAIN = 0xE0020, chr(0xE007F)
BREAK = "\u200b"          # where a line may end, in a script that has no spaces
TINTED = re.compile("([\U000E0020-\U000E007F])")


def _glyph(text: str) -> str:
    """A symbol-font character as one the output font can draw."""
    return "".join(BOXES.get(c) or ("•" if PUA.match(c) else c) for c in text)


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


@functools.lru_cache(maxsize=256)
def _letter_height(path: str, script) -> float:
    """How tall a font file draws this alphabet's `probe` letter, in ems."""
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont
    f = TTFont(path, lazy=True)
    glyph = f.getBestCmap().get(ord(script.probe))
    pen = BoundsPen(f.getGlyphSet())
    if glyph:
        f.getGlyphSet()[glyph].draw(pen)
    return (pen.bounds[3] / f["head"].unitsPerEm) if pen.bounds else script.height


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


class Drawing:
    """The translations of one document, set on a sheet of their own."""

    def __init__(self, doc, src: str, tgt: str, style: Style):
        self.pages, self.blocks, self.heights = doc.pages, doc.blocks, doc.heights
        self.lang, self.style = languages.get(tgt), style
        self.places = {id(b): doc.places[i] for i, b in enumerate(doc.blocks) if i in doc.places}
        self.turns = languages.get(src).rtl != self.lang.rtl
        self.fallbacks = "arial", languages.get(src).script.fallback      # for a sign the chosen font lacks, a name kept as it was
        self.loaded: set = set()
        self.over = _sheet()
        self.over.set_auto_page_break(False)
        self.over.set_margins(0, 0, 0)
        self.over.c_margin = 0

    def lay(self, pdf, by_page: dict[int, list[tuple[Block, str]]], lost: dict[int, list[Line]]) -> None:
        """Draw every page and lay it over its own in `pdf`; `lost`: lines to draw
        again. A sheet has the size of the MediaBox (a CropBox or /Rotate put it in
        the wrong place when sized from the visible page: QA C7)."""
        import pikepdf
        sizes = []
        for no, pg in enumerate(self.pages):
            mb = [float(v) for v in pdf.pages[no].mediabox]
            sizes.append(mb)
            self.over.add_page(format=(mb[2] - mb[0], mb[3] - mb[1]))
            pg.taken = {id(bk): bk.box for bk, _ in by_page.get(no, [])}
            pg.depths = []
            plans = [self._plan(bk, t) for bk, t in by_page.get(no, [])]
            self._flow(plans, pg, mb)
            for plan in plans:
                self._put(plan, mb)
            for ln in lost.get(no, []):
                self._redraw(ln, mb)
        over_pdf = pikepdf.open(io.BytesIO(bytes(self.over.output())))
        for no in set(by_page) | set(lost):
            # Placed by hand, in the page's own unrotated space: pikepdf's
            # add_overlay turns an overlay to match /Rotate, but this one is
            # already drawn in user space, so a rotated page got it turned twice.
            page = pdf.pages[no]
            form = pdf.copy_foreign(over_pdf.pages[no].as_form_xobject())
            name = page.add_resource(form, pikepdf.Name.XObject, prefix="Tr")
            x, y = sizes[no][0], sizes[no][1]
            page.contents_add(pdf.make_stream(b"q\n"), prepend=True)      # the page's state stays its own
            page.contents_add(pdf.make_stream(f"\nQ q 1 0 0 1 {x:g} {y:g} cm {name} Do Q\n".encode()))

    def _fonts(self, family: str) -> None:
        for font in dict.fromkeys((family, *self.fallbacks)):
            for style in ("", "B", "I", "BI"):
                if (font, style) in self.loaded:
                    continue
                path = _font_path(font, style, self.lang.script.probe)
                if path is None:
                    raise TranslateError(f"No font with {self.lang.name} letters was found on the main "
                                         "computer, so PDF translations cannot be written. "
                                         "Install one (Liberation, DejaVu or Arial).")
                kw = {"variations": {"wght": 700 if "B" in style else 400}} if "-wght" in path else {}
                self.over.add_font(f"T{font}", style, path, **kw)
                self.loaded.add((font, style))
        self.over.set_fallback_fonts([f"T{f}" for f in dict.fromkeys(self.fallbacks)], exact_match=False)

    def _room(self, bk: Block, align: str) -> tuple[float, float]:
        """Where a block is drawn, left to right. Its box is only as wide as its
        source words, so a longer translation was squeezed to 60% (QA C8); and
        when the alignment flips with the language, text that hugged the right
        edge in Hebrew started mid-page in English. So it may widen to the
        nearest text beside it, the cell border or bar it sits in, or the
        page's text edge — on ONE side only, so that two cells side by side
        never grow into each other: kept alignment grows away from its anchor;
        a flipped one moves its anchor to the free edge. `Page.taken` holds the
        other blocks whole, and as widened so far: a block beside a ragged
        paragraph saw only the line next to it, and two columns each took the
        space between them."""
        x0, y0, x1, y1 = bk.box
        if bk.anchor:
            return bk.anchor
        if bk.marker:
            x0, x1 = min(x0, bk.marker.box[0]), max(x1, bk.marker.box[2])
        pg = self.pages[bk.page]
        boxes = pg.boxes
        if not boxes:
            return x0, x1
        page_l, page_r = pg.across
        near, far = pg.edges
        if len(bk.lines) == 1:                       # a heading may reach the page's own margin
            page_l, page_r = min(page_l, near + far - page_r), max(page_r, near + far - page_l)
        own = {ln.box for ln in bk.parts}
        around = boxes + pg.solid + pg.marks + [
            b for k, b in pg.taken.items() if k != id(bk)]
        band = [b for b in around if b[1] < y1 - 1 and b[3] > y0 + 1 and b not in own]
        lefts = [b[2] + bk.size for b in band if b[2] <= x0 + 1]
        rights = [b[0] - bk.size for b in band if b[0] >= x1 - 1]
        mid, inset = (y0 + y1) / 2, 0.3 * bk.size
        for r in pg.rules:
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
                   for r in self.pages[bk.page].rules)

    def _moved(self, bk: Block, where: str, x0: float, x1: float) -> tuple[float, float]:
        """Where the user put a block: as wide as it was going to be, against the
        page text's left or right margin, or in the middle of the page."""
        near, far = self.pages[bk.page].edges
        boxes = self.pages[bk.page].boxes or [bk.box]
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

    def _plan(self, bk: Block, marked: str) -> dict:
        """The block's text, font, place and the size it SHOULD have: the one
        whose letters look as big as the original's, times the user's choice."""
        lang = self.lang
        chosen = self.style.font(lang.code)
        font = bk.family if chosen == ORIGINAL_FONT or bk.family == "mono" else chosen
        self._fonts(font)
        mark = None
        marked = TINTED.sub("", marked)          # the document's own (inside a flag emoji) are not our colours
        if bk.marker:
            m = _text(bk.marker)
            mark = split_letter(m, lang.code)[0].strip() or _glyph(m or "•")
        plain, marked = markup.plain(marked), languages.apart(marked, BREAK)
        text, rich = _md(marked, bk.spans, bk.style, self.over.inks)
        align = bk.align                        # text that changes direction changes sides
        if self.turns and not self._ticked(bk):         # (a box's label belongs beside its box)
            align = {(True, "L"): "R", (False, "R"): "L"}.get((lang.rtl, align), align)
        x0, x1 = self._room(bk, align)
        moved = self.places.get(id(bk))
        if moved:
            align, (x0, x1) = moved, self._moved(bk, moved, x0, x1)
        self.pages[bk.page].taken[id(bk)] = (x0, bk.box[1], x1, bk.box[3])
        hung = None
        # The paragraph's direction is the LANGUAGE's, not its first letter's:
        # "A: הגדלת מענק" otherwise ran left to right, its A on the wrong side.
        own, usual = lang.script, lang.script.height
        looked = statistics.median(self.heights.get(bk.font) or [1.0])
        scale = looked / (_letter_height(_font_path(font, "", own.probe), own) / usual)
        size = bk.size * min(1.2, max(1 / 1.2, scale)) * self.style.size
        if mark:
            hung = self._hang(bk, mark, font, size, lang.rtl, x0, x1)
            if hung is None:                     # nowhere to hang it: it leads the text, as before
                text, rich = _md(f"{mark} {marked}", bk.spans, bk.style, self.over.inks)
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
            self.over.set_font(f"T{font}", bk.style, size)
            longest = max(self.over.get_string_width(w) for w in words)
            if longest > plan["width"] - 1:
                plan["want"] = plan["size"] = size = size * max(0.7, (plan["width"] - 1) / longest)
        if len(bk.lines) == 1:                  # a heading a little too long stays one line
            for k in (1.0, 0.95, 0.9, 0.85):
                if self._tall(plan, size * k) <= size * k * 1.25:
                    plan["want"] = plan["size"] = size * k
                    break
        return plan

    def _hang(self, bk: Block, mark: str, font: str, size: float, rtl: bool,
              x0: float, x1: float) -> dict | None:
        """A list number in a column of its own, the text hanging beside it:
        "1.4.1." then its words, and the lines under them start under the
        words, not under the number. It keeps the original's depth — how far
        the number stood in from the margin its reader starts at — measured
        on the other side when the text changes sides, so a sub-item stays
        deeper than its item. (Written into the line, the numbers ran down
        the margin and every level looked the same.)"""
        pg = self.pages[bk.page]
        if not pg.boxes:
            return None
        mb, tb = bk.marker.box, bk.box
        page_l, page_r = pg.across
        was_rtl = mb[0] >= tb[2] - 1                  # the number stood right of its text
        depth = page_r - mb[2] if was_rtl else mb[0] - page_l
        gap = mb[0] - tb[2] if was_rtl else tb[0] - mb[2]
        if depth < 0 or depth > 0.25 * (page_r - page_l) or gap < 0:
            depth = 0.0                               # a second column, or not beside it: no depth to keep
        near = [d for d in pg.depths if abs(d - depth) < 0.6 * bk.size]
        if near:                                      # one level, one column: a scan's few points of wobble
            depth = near[0]
        else:
            pg.depths.append(depth)
        self.over.set_font(f"T{font}", bk.style, size)
        wide = self.over.get_string_width(mark)
        hang = max(wide + 0.35 * size, (mb[2] - mb[0]) + gap)
        level = pg.hangs.setdefault(round(depth), [])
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

    def _tall(self, plan: dict, size: float, tight: float = 1.0) -> float:
        """Height of the block set at `size` (infinite: narrower than a letter).
        `tight` closes the line spacing up, to no less than 1.05."""
        from fpdf.errors import FPDFException
        key = (round(size, 2), tight)
        memo = plan.setdefault("memo", {})
        if key not in memo:
            self.over.set_text_shaping(True, direction=plan["dir"])
            self.over.set_font(f"T{plan['font']}", plan["bk"].style, size)
            try:
                memo[key] = self.over.multi_cell(
                    plan["width"], size * max(1.05, plan["lead"] * tight), plan["text"], align=plan["align"],
                    markdown=plan["rich"], dry_run=True, output="HEIGHT", padding=0)
            except FPDFException:
                memo[key] = float("inf")
        return memo[key]

    def _flow(self, plans: list[dict], pg: Page, mb: list) -> None:
        """Set a page the way a person would: paragraphs that stood under each
        other stay a column, at ONE size. A paragraph that comes out longer
        pushes the next one down into the free space; only when the column is
        full does all of it close up a little, then shrink a little, together.
        (Each block used to shrink alone into its old box, and a page came out
        in five sizes, some of them unreadable.) What stands beside other text
        on its own line — a table's row, a form's label — keeps its place."""
        rules, boxes = pg.rules, pg.boxes
        plans.sort(key=lambda p: -p["bk"].box[3])
        page_floor = min([b[1] for b in boxes] + [mb[3]])
        floor = min(page_floor, max(mb[1] + 28, page_floor - 60))
        for p in plans:
            bk = p["bk"]
            own = {ln.box for ln in bk.parts}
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
            stops += [s[3] + 1 for s in pg.solid if s[0] < x1 - 1 and s[2] > x0 + 1 and s[3] <= y0 + 2]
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
            fits[key] = next((t for t in tried if self._lay(ps, *t)), tried[-1])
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
            ok = self._lay(ps, *fits[key], final=True)
            if not ok:                                    # no room at any decent size: each on its own
                for p in ps:
                    self._squeeze(p)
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

    def _lay(self, ps: list[dict], scale: float, tight: float, final: bool = False) -> bool:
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
            h = self._tall(p, size, tight)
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

    def _squeeze(self, p: dict) -> None:
        """One block back in its own box, as large as fits, never below 60%."""
        bk = p["bk"]
        room = bk.box[3] - min(p["stop"], bk.box[1]) + 0.35 * bk.size
        below = [b[3] for b in self.pages[bk.page].boxes if b[3] <= bk.box[1] + 1
                 and b[0] < p["x0"] + p["width"] and b[2] > p["x0"]]
        if below:
            room = max(bk.box[3] - bk.box[1] + 0.35 * bk.size, min(room, bk.box[3] - max(below)))
        size = p["want"]
        while size > p["want"] * MIN_SCALE and self._tall(p, size, 0.93) > room + 0.5:
            size = max(p["want"] * MIN_SCALE, size - 0.25)
        ok = self._tall(p, size, 0.93) <= room + 0.5
        p.update(size=size, tight=0.93, top=bk.box[3])
        bk.fit = (size / p["want"], ok)

    def _put(self, plan: dict, mb: list) -> None:
        from fpdf.errors import FPDFException
        bk, size = plan["bk"], plan["size"]
        self.over.set_text_shaping(True, direction=plan["dir"])
        self.over.set_text_color(*bk.color)
        lead = size * max(1.05, plan["lead"] * plan["tight"])
        left = plan["x0"] - 1 - mb[0]
        # a cell centres its line: lift it so the first line's top is the box's
        top = mb[3] - plan["top"] - (lead - size) / 2 - 0.12 * size
        self.over.set_font(f"T{plan['font']}", bk.style, size)
        if plan.get("hung"):
            h = plan["hung"]
            self.over.set_xy(h["mark_x"] - mb[0], top)
            self.over.cell(self.over.get_string_width(h["mark"]) + 1, lead, h["mark"])
        self.over.set_xy(left, top)
        try:
            self.over.multi_cell(plan["width"], lead, plan["text"],
                            align=plan["align"], markdown=plan["rich"], padding=0)
        except FPDFException:
            # a box narrower than one letter cannot wrap at all: one line,
            # never a crash (QA C3 — one such block failed 9 of 16 PDFs)
            w = self.over.get_string_width(plan["plain"]) + 1
            self.over.set_xy(left if plan["align"] != "R" else left + plan["width"] - w, top)
            self.over.cell(w, bk.size, plan["plain"])
            bk.fit = (MIN_SCALE, False)

    def _redraw(self, ln: Line, mb: list) -> None:
        """A kept line drawn again exactly as it was (visual order, no shaping)."""
        chars = [c for c in ln.chars if c.c.strip()]
        if not chars:
            return
        family = _family(chars[0].font)
        self._fonts(family)
        self.over.set_text_shaping(False)
        style = ("B" if chars[0].bold else "") + ("I" if chars[0].italic else "")
        self.over.set_font(f"T{family}", style, statistics.median(c.size for c in chars))
        self.over.set_text_color(*chars[0].color)
        for c in chars:                                   # each glyph at its own place
            glyph = _glyph(c.c)
            try:
                self.over.text(c.box[0] - mb[0], mb[3] - c.y, glyph)
            except Exception:                             # noqa: BLE001 — a glyph the font lacks
                continue
