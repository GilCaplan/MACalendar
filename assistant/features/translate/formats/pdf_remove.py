"""Taking the original's text off a PDF page: its content stream is walked, and what
shows text inside a translated block is dropped. On a scan the words' ink is painted
over. Handwritten signatures go too, when asked."""
from __future__ import annotations

import io
import re

from assistant.features.translate import signatures
from assistant.features.translate.formats import pdf_read
from assistant.features.translate.formats import scan as scans
from assistant.features.translate.formats.pdf_read import PDFIUM_LOCK, Block, Line, _union, _word_boxes


def remove(doc, pdf, by_page: dict[int, list[Block]], sign: bool) -> dict[int, list[Line]]:
    """The blocks' text off each page of `pdf`, each block padded by its OWN size
    (one page-wide pad, set by the smallest footer, left justified lines behind:
    QA C6). Returns the kept lines that went with it, per page, to be drawn again."""
    for no, bks in by_page.items():
        pg, mk = doc.pages[no], [bk.marker for bk in bks if bk.marker]
        if pg.scan:
            gone = [b for bk in bks for ln in bk.lines for b in _word_boxes(ln)] + [m.box for m in mk]
            scans.set_picture(pdf, pdf.pages[no], scans.erase(pg.scan, gone + pg.unders, pg.rules))
            continue
        lead = [(x, c.y, x, c.y) for bk in bks for ln in bk.parts for c in ln.chars
                for x in [pg.leads.get(pdf_read._spot(c))] if x is not None]
        strip_text(pdf, no, [bk.box for bk in bks] + [m.box for m in mk] + lead,
                   [bk.size * 0.8 for bk in bks] + [pdf_read._size(m) * 0.5 for m in mk] + [0.5] * len(lead), pg.unders)
    if sign:
        _unsign(doc, pdf)
    left = _left_behind(pdf, by_page)
    for no, bks in left.items():                     # second pass, wider, where it showed
        strip_text(pdf, no, [bk.box for bk in bks], [bk.size * 2.5 for bk in bks])
    for no, bks in _left_behind(pdf, left).items():
        doc.notes.append(f"page {no + 1}: {len(bks)} block(s) of the original text could "
                         "not be removed and show under the translation")
    return _lost_kept(doc, pdf)


def _mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D,
            e * A + f * C + E, e * B + f * D + F)


def strip_text(pdf, page_index: int, boxes: list[tuple], pads: list[float],
               unders: list[tuple] = ()) -> None:
    """Drop the text-showing operators on one page whose start point falls in
    one of `boxes` (page space, each with its pad), including inside form XObjects the
    page draws (a form is copied before it is changed, so another page that
    shares it keeps its text)."""
    page = pdf.pages[page_index]
    new_ops, _ = _filter(pdf, page.obj, (1, 0, 0, 1, 0, 0), list(zip(boxes, pads)), unders, depth=0)
    import pikepdf
    page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(new_ops))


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


def _unsign(doc, pdf) -> None:
    """Take the handwritten signatures out. On a scan their ink is painted
    over; otherwise what draws them (a picture, pen strokes, a signature
    field) is dropped. Found on the ORIGINAL page, its words known."""
    import numpy as np
    gone = 0
    for pno, pg in enumerate(doc.pages):
        sc = pg.scan
        if sc:
            im, scale, high, left = scans.picture(sc), sc.scale, sc.height, 0.0
            words = [(w.text, w.box) for w in sc.words if w.sure >= 70]
            lines = [scans.to_pixels(sc, r) for r in pg.rules + pg.unders]
        else:
            if not has_drawings(pdf, pno):
                continue
            with PDFIUM_LOCK:
                pdfium = pdf_read.opened(doc.data)
                page = pdfium[pno]
                left, low, right, high = pdf_read.visible(page)
                if page.get_rotation():
                    pdfium.close()
                    continue
                scale = min(150 / 72, 4000 / max(right - left, high - low))
                im = np.array(page.render(scale=scale).to_pil().convert("RGB"))
                read = [c for c in pdf_read.read_chars(page) if c]
                pdfium.close()
            words = [w for ln in (pdf_read.group_lines(read) if read else [])
                     for w in [*(("", b) for b in _word_boxes(ln)), (pdf_read._text(ln), ln.box)]]
            words = [(t, ((b[0] - left) * scale, (high - b[3]) * scale, (b[2] - left) * scale,
                          (high - b[1]) * scale)) for t, b in words]
            lines = [((b[0] - left) * scale, (high - b[3]) * scale, (b[2] - left) * scale, (high - b[1]) * scale)
                     for b in pg.rules if min(b[2] - b[0], b[3] - b[1]) < 3]
        found = signatures.find(im, words, lines, scale, doc.eye)
        boxes = [(x0 / scale + left, high - y1 / scale, x1 / scale + left, high - y0 / scale)
                 for x0, y0, x1, y1 in found]
        if sc and boxes:
            gone += len(boxes)
            words_at = [b for ln in pg.kept for b in _word_boxes(ln)]
            ruled = [r for r in pg.rules if not any(
                q[0] - 4 <= r[0] and r[2] <= q[2] + 4 and q[1] - 4 <= r[1] and r[3] <= q[3] + 4 for q in boxes)]
            scans.set_picture(pdf, pdf.pages[pno], scans.erase(
                sc, boxes, ruled + words_at, over=scans.page_picture(pdf.pages[pno])))
        if not sc:
            gone += drop_drawn(pdf, pno, boxes)
    doc.notes.append(signatures.removed(gone))


def _still_there(pdf, boxes: dict[int, list[tuple]]) -> dict[int, list[str]]:
    """The text each of these boxes, per page, holds by now."""
    import pypdfium2 as pdfium
    if not boxes:
        return {}
    buf = io.BytesIO()
    pdf.save(buf)
    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(buf.getvalue())
        out = {no: [page.get_text_bounded(*b) for b in bs] for no, bs in boxes.items() for page in [doc[no].get_textpage()]}
        doc.close()
    return out


def _left_behind(pdf, by_page: dict[int, list[Block]]) -> dict[int, list[Block]]:
    """Blocks whose box still holds letters once the text was removed."""
    found = _still_there(pdf, {no: [bk.box for bk in bks] for no, bks in by_page.items()})
    left = {no: [bk for bk, t in zip(by_page[no], ts) if re.search(r"[^\W\d_]", t)] for no, ts in found.items()}
    return {no: bks for no, bks in left.items() if bks}


def _lost_kept(doc, pdf) -> dict[int, list[Line]]:
    """Lines we keep as they are (numbers, bullets) whose text went with an
    operator we removed — "Total due      1,234.56" drawn as one string lost
    its number (QA C5). They are drawn again. (A scan's are in its picture.)"""
    kept = {no: pg.kept for no, pg in enumerate(doc.pages) if pg.kept and not pg.scan}
    found = _still_there(pdf, {no: [(b[0] - 0.5, b[1] - 0.5, b[2] + 0.5, b[3] + 0.5) for b in (ln.box for ln in lines)]
                               for no, lines in kept.items()})
    lost = {no: [ln for ln, t in zip(kept[no], ts) if not t.strip()] for no, ts in found.items()}
    return {no: lines for no, lines in lost.items() if lines}
