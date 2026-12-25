"""Scanned pages of a PDF: a picture of text, with no text in the file.

`prepare` replaces each such page by the same picture set straight, and says
which words stand on it and where. From there the page goes through the same
steps as any other PDF page; when its translation is drawn, `erase` paints the
paper over the words that were translated. Everything that was not read as
text (a stamp, a logo, a signature, handwriting) is never touched.
"""
from __future__ import annotations

import functools
import hashlib
import io
import os
import pathlib
import pickle
import re
import statistics
import time
from dataclasses import dataclass

from assistant.features.translate import languages, ocr

DPI = 300
MOST = 5000          # pixels on the long side: a poster is not read at 300 dpi
SURE = 60            # a line read with less confidence than this is left as it is
WORD_SURE = 35
KEEP_DAYS = 30       # a page read is kept on disk this long, then read again if asked
READING = 6          # raise when how a page is read changes: pages kept on disk are read again

# Where pages already read are kept, so a job that stopped (a restart, a crash)
# does not read its scan again. Set by the job worker to a folder beside its
# store; None (tests, scripts) keeps them in memory only.
DISK: pathlib.Path | None = None


def keep_on_disk(folder: pathlib.Path | None) -> None:
    """Pages read go to `folder` too; old ones are cleared out."""
    global DISK
    DISK = folder
    if folder is None:
        return
    folder.mkdir(parents=True, exist_ok=True)
    old = time.time() - KEEP_DAYS * 86400
    for f in folder.glob("*.page"):
        if f.stat().st_mtime < old:
            f.unlink(missing_ok=True)


@dataclass
class Scan:
    """One scanned page: its picture, set straight, and what was read on it."""
    jpeg: bytes
    scale: float                    # pixels per point
    width: float                    # points
    height: float
    words: list                     # ocr.Word
    rules: list[tuple]              # drawn lines and bars, page space (l, b, r, t)
    unread: int                     # lines that could not be read well enough
    langs: tuple[str, ...] = ()     # what it was read as, its own language first

    def to_page(self, box) -> tuple:
        x0, y0, x1, y1 = box
        return x0 / self.scale, self.height - y1 / self.scale, x1 / self.scale, self.height - y0 / self.scale


def is_scan(page) -> bool:
    """Nothing on the page is text a reader sees, and something is drawn: a
    picture over most of it, or letters turned into outlines. A scanner's own
    hidden text layer does not count as text: it is under the picture, and
    translating it left the original's ink in full view."""
    import pypdfium2.raw as raw
    w, h = page.get_size()
    covered, shown, drawn = 0.0, 0, 0
    for obj in page.get_objects(max_depth=3):
        if obj.type == raw.FPDF_PAGEOBJ_TEXT:
            if raw.FPDFTextObj_GetTextRenderMode(obj.raw) != raw.FPDF_TEXTRENDERMODE_INVISIBLE:
                shown += 1
        elif obj.type == raw.FPDF_PAGEOBJ_IMAGE:
            x0, y0, x1, y1 = obj.get_bounds()
            covered += max(0.0, x1 - x0) * max(0.0, y1 - y0) / max(1.0, w * h)
        elif obj.type == raw.FPDF_PAGEOBJ_PATH:
            drawn += 1
    if covered > 0.5:
        return shown <= 3                           # a page number or a stamp added later
    return not shown and (covered > 0.02 or drawn > 20)


def codes(among: tuple[str, ...]) -> tuple[str, ...]:
    """The reader's names for these languages, those whose file is on this
    machine: French ticked and its file missing, a Hebrew scan was refused
    whole (Gil's phone, 2026-12-22). None of them there: all, so that
    `ocr.missing` says which file to install."""
    import os
    every = tuple(dict.fromkeys(c for c in (languages.get(a).ocr for a in among) if c))
    here = tuple(c for c in every if os.path.exists(os.path.join(ocr.data_dir(), f"{c}.traineddata")))
    return here or every


def shoot(page) -> tuple:
    """(the page as a picture, pixels per point, its width and height)."""
    w, h = page.get_size()
    scale = min(DPI / 72, MOST / max(w, h))
    return page.render(scale=scale).to_pil().convert("RGB"), scale, w, h


def look(pil, scale: float, w: float, h: float, langs: tuple[str, ...]) -> Scan:
    """Read one page. What was read is kept, so the same page asked for again
    (a new font, a corrected sentence) is not read again."""
    key = hashlib.sha256(pil.tobytes()).hexdigest()
    disk = None
    if DISK is not None:
        # a new reading file (another language, a better model) reads the page again
        files = tuple(os.path.getmtime(f) if os.path.exists(f) else 0
                      for f in (os.path.join(ocr.data_dir(), f"{c}.traineddata") for c in langs))
        disk = DISK / (hashlib.sha256(repr((READING, key, scale, w, h, langs, files)).encode()).hexdigest() + ".page")
    if disk is not None and disk.exists():
        try:
            with open(disk, "rb") as f:
                return pickle.load(f)      # our own file, written below, in the user's own folder
        except Exception:                  # noqa: BLE001 — a torn file is read again
            disk.unlink(missing_ok=True)
    scan = _look(key, _Held(pil), scale, w, h, langs)
    if disk is not None:
        part = disk.with_suffix(f".{os.getpid()}.part")
        with open(part, "wb") as f:
            pickle.dump(scan, f)
        os.replace(part, disk)             # whole or not at all
    return scan


class _Held:
    """A picture that does not count in the cache's key: its hash stands for it."""
    def __init__(self, pil):
        self.pil = pil

    def __eq__(self, other):
        return isinstance(other, _Held)

    def __hash__(self):
        return 0


@functools.lru_cache(maxsize=120)
def _look(key: str, held: _Held, scale: float, w: float, h: float, langs: tuple[str, ...]) -> Scan:
    import numpy as np
    pil, held.pil = held.pil, None
    im, turned = np.array(pil), False
    words, drawn = _read(im, langs, scale)
    if _trust(words) < 45:                          # on its side, or upside down?
        best = (_trust(words), im, words, drawn, False)
        for k in (1, 3, 2):
            other = np.ascontiguousarray(np.rot90(im, k))
            seen, lines = _read(other, langs, scale)
            if _trust(seen) > best[0] + 15:
                best = (_trust(seen), other, seen, lines, k % 2 == 1)
        _, im, words, drawn, turned = best
    if turned:
        w, h = h, w
    angle, first = tilt(words), _main(words, langs)
    if abs(angle) > 0.15 or first != langs:
        im = _straight(im, angle) if abs(angle) > 0.15 else im
        words, drawn = _read(im, first, scale)
    kept, unread = _believed(words, scale)
    for word in kept:
        for lang in languages.registry().values():
            if lang.ocr in langs:
                for wrong, right in lang.misread:
                    word.text = re.sub(wrong, right, word.text)
    scan = Scan(_jpeg(im), scale, w, h, kept, [], unread, first)
    scan.rules = [_thin(scan.to_page(r)) for r in drawn]
    return scan


def _read(im, langs, scale) -> tuple[list, list[tuple]]:
    """(the words, the drawn lines and boxes), in pixels. The lines are taken
    out of the copy that is read: a table's border came out as "I" and joined
    two columns into one sentence, and a box to tick came out as "L]"."""
    import numpy as np
    from PIL import Image
    grey = _light(im)
    lines, ticks, bars = _rules(grey, scale)
    clean = _lit(grey, bars)
    paper = int(np.percentile(grey[::8, ::8], 70))
    for x0, y0, x1, y1 in lines:
        part = clean[max(0, int(y0) - 1):int(y1) + 1, max(0, int(x0) - 1):int(x1) + 1]
        if y1 - y0 < x1 - x0:                       # a letter's tail through an underline stays
            wide = slice(max(0, int(x0) - 1), int(x1) + 1)
            # a stroke that runs INTO the line is a letter's tail; a foot that
            # stands just above it is not, and left a speck that spoiled the word
            tail = (clean[max(0, int(y0) - 5):max(1, int(y0) - 1), wide] < paper - 40).all(axis=0)
            part[:, ~tail] = paper
        else:
            part[:] = paper
    for x0, y0, x1, y1 in ticks:
        clean[max(0, int(y0) - 2):int(y1) + 2, max(0, int(x0) - 2):int(x1) + 2] = paper
    pil, dpi = Image.fromarray(clean), int(scale * 72)
    words = ocr.read(pil, langs, dpi)
    words = _second_look(pil, words, langs, dpi) if len(langs) > 1 else words
    words += _apart_numbers(pil, clean, words, langs, dpi)
    _numbers(pil, clean, words, langs, dpi)
    _weak_lines(pil, words, langs, dpi)
    _weak_words(pil, words, langs, dpi)
    words = _one_each(words)
    words += _missed(pil, clean, words, langs, dpi)
    _dollars(clean, words)
    return words, lines + ticks + bars


def _light(im):
    """The page in greys, a dark screen turned light: the dark between its light
    letters was taken for drawn lines, which were kept, and underlined the words."""
    import numpy as np
    from PIL import Image
    grey = np.array(Image.fromarray(im).convert("L"))
    return 255 - grey if np.median(grey) < 110 else grey


def ink_map(grey):
    import cv2
    ink = cv2.adaptiveThreshold(grey, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 61, 16)
    return cv2.morphologyEx(ink, cv2.MORPH_OPEN, np_ones((2, 2)))                  # without the scanner's dust


def leftover(grey, words: list, reach: tuple[int, int]) -> list[tuple]:
    """Ink that no word accounts for, as boxes; pieces closer than `reach`
    (pixels across, down) are one."""
    import cv2
    ink = ink_map(grey)
    for w in words:
        x0, y0, x1, y1 = (int(v) for v in w.box)
        ink[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3] = 0
    joined = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np_ones((max(1, reach[1]), max(1, reach[0]))))
    n, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    return [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h, area in stats[1:n] if area > 30]


def _move(words: list, dx: int, dy: int, line: int) -> None:
    """Words read on a crop, in the page's own place."""
    for w in words:
        w.box = (w.box[0] + dx, w.box[1] + dy, w.box[2] + dx, w.box[3] + dy)
        w.letters = [(c, (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)) for c, b in w.letters]
        w.base, w.line = w.base + dy, line


def _one_each(words: list) -> list:
    """Two lines read on one spot (small type, read twice): the surer stays."""
    out: list = []
    for w in sorted(words, key=lambda w: -w.sure * min(4, _letters(w.text))):
        a = w.box
        if not any(o.line != w.line and min(a[2], o.box[2]) - max(a[0], o.box[0]) > 0.3 * (a[2] - a[0])
                   and min(a[3], o.box[3]) - max(a[1], o.box[1]) > 0.5 * (a[3] - a[1]) for o in out):
            out.append(w)
    at = {id(w): i for i, w in enumerate(words)}
    return sorted(out, key=lambda w: at[id(w)])


def _alone(pil, box: tuple, langs, dpi: int, line: int) -> list:
    """The words of one line read by itself, in the page's place. A few pixels of
    margin or a smaller size turn a button's two words from 60% to 92%, so a line
    read with doubt is tried with both, and in its first language alone."""
    best: list = []
    for room in (8, 20):
        x0, y0 = max(0, int(box[0]) - room - 2), max(0, int(box[1]) - room)
        crop = pil.crop((x0, y0, int(box[2]) + room + 2, int(box[3]) + room))
        for zoom in (1.0, 0.6):
            small = crop if zoom == 1 else crop.resize((int(crop.width * zoom), int(crop.height * zoom)))
            for codes in dict.fromkeys((langs, langs[:1])):
                got = ocr.read(small, codes, dpi, one_line=True)
                if _trust(got) > _trust(best):
                    for w in got if zoom != 1 else ():
                        w.box, w.base = tuple(v / zoom for v in w.box), w.base / zoom
                        w.letters = [(c, tuple(v / zoom for v in b)) for c, b in w.letters]
                    _move(got, x0, y0, line)
                    best = got
                if _trust(best) > 85:
                    return best
    return best


def _weak_lines(pil, words: list, langs, dpi: int) -> None:
    """A line read with doubt is read again on its own: with the whole page
    before it, the reader sometimes cuts a line wrongly."""
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w)
    for k, ws in lines.items():
        was = _trust(ws)
        if was > 78 or not any(_letters(w.text) > 1 for w in ws):
            continue
        box = [f(w.box[i] for w in ws) for f, i in ((min, 0), (min, 1), (max, 2), (max, 3))]
        if box[3] - box[1] > 184:
            continue
        got = _alone(pil, box, langs, dpi, k)
        if _trust(got) > max(75, was + 8) and sum(_letters(w.text) for w in got) >= 0.6 * sum(
                _letters(w.text) for w in ws):
            gone = {id(w) for w in ws}
            words[:] = [w for w in words if id(w) not in gone] + got


def _weak_words(pil, words: list, langs, dpi: int) -> None:
    """A word read as nonsense on a line read well, read again on its own with
    the doubtful words beside it: "agree ment", printed with a gap at the
    start of a line, came out as one "a" across both halves at 20%, was cut as
    a speck, and so was neither translated nor taken off the page, and the
    English showed through the translation; "the Buyer" came out "8." + "ee";
    "ככל" opening a paragraph came out ")79" at 56%, a list number that broke
    the paragraph in two.
    Read alone, in the line's whole height, they were right."""
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w)
    for k, ws in lines.items():
        ws = sorted(ws, key=lambda w: w.box[0])
        good = [w for w in ws if w.sure >= 80 and _letters(w.text) > 1]
        if len(good) < 3:
            continue
        # the line's middle height, with half a line of room above and below:
        # cut at the middle exactly, the crop clipped the f and the l ("fore"
        # read "106"); cut at its tallest word, it took in the line under it
        top = statistics.median(w.box[1] for w in good)
        bottom = statistics.median(w.box[3] for w in good)
        tall = bottom - top
        done: set[int] = set()
        for i, w in enumerate(ws):
            if w.sure >= SURE or id(w) in done or w.box[2] - w.box[0] < 1.5 * tall:
                continue                                  # sure enough, or a speck's width
            lo, hi = i, i
            while lo > 0 and ws[lo - 1].sure < 90 and w.box[0] - ws[lo - 1].box[2] < 2 * tall:
                lo -= 1
            while hi + 1 < len(ws) and ws[hi + 1].sure < 90 and ws[hi + 1].box[0] - w.box[2] < 2 * tall:
                hi += 1
            span = ws[lo:hi + 1]
            done.update(id(x) for x in span)
            x0, x1 = max(0, int(span[0].box[0]) - 6), int(span[-1].box[2]) + 6
            # a few pixels decide a lone line ("the Buyer" read "nk" six pixels
            # higher), so three bands are read and the surest one kept
            reads = []
            for up, down in ((0.5, 0.5), (0.3, 0.7), (0.7, 0.3)):
                y0 = max(0, int(top - up * tall))
                reads.append((ocr.read(pil.crop((x0, y0, x1, int(bottom + down * tall))), langs, dpi,
                                       one_line=True), y0))
            got, y0 = max(reads, key=lambda r: _trust(r[0]) if r[0] else -1)
            letters = sum(_letters(g.text) for g in got)
            if not got or _trust(got) < max(WORD_SURE + 15, _trust(span) + 15) or letters < 3 \
                    or letters < 0.7 * sum(len(g.text) for g in got):
                continue
            _move(got, x0, y0, k)
            # a number BESIDE the doubtful word, read again as a number, is the
            # first reading's: "3.5.1." beside a misread word came back "1.";
            # the doubtful word itself goes, even when it looked like a number
            # (")79" for "ככל", "8." for "the")
            number = re.compile(r"[\d.()\-/]+")
            kept = [x for x in span if x is not w and number.fullmatch(x.text)]
            if kept and any(number.fullmatch(g.text) for g in got):
                got = [g for g in got if not number.fullmatch(g.text)]
                span = [x for x in span if x not in kept]
            gone = {id(x) for x in span}
            words[:] = [x for x in words if id(x) not in gone] + got


def _missed(pil, grey, words: list, langs, dpi: int) -> list:
    """Lines the reader passed over (a last row, a pale one), read one by one."""
    sure = [w for w in words if w.sure > 80 and _letters(w.text) > 2]
    if len(sure) < 5:
        return []
    tall = statistics.median(w.box[3] - w.box[1] for w in sure)
    out, line = [], max(w.line for w in words) + 1
    for x0, y0, x1, y1 in leftover(grey, words, (int(tall * 0.9), 3))[:400]:
        if not 0.6 * tall < y1 - y0 < 2 * tall or x1 - x0 < 1.5 * tall:
            continue
        got = _alone(pil, (x0, y0, x1, y1), langs, dpi, line)
        if _trust(got) < 80 or sum(_letters(w.text) for w in got) < 3:
            continue
        out += got
        line += 1
    return out


def _apart_numbers(pil, grey, words: list, langs, dpi: int) -> list:
    """The number of a heading, far enough before it to be taken for a line of
    its own, or passed over: joined to its line, so it goes where that goes."""
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w)
    if not lines:
        return []
    tall = statistics.median(w.box[3] - w.box[1] for w in words)
    alone = {k: ws[0] for k, ws in lines.items() if len(ws) == 1 and re.fullmatch(r"[\d.]{1,6}", ws[0].text)}
    ink = [b for b in leftover(grey, words, (max(2, int(0.35 * tall)), 3))
           if 0.5 * tall < b[3] - b[1] < 1.4 * tall and b[2] - b[0] < 3.5 * tall][:400]
    out = []
    for k, ws in lines.items():
        if k in alone or sum(_letters(w.text) for w in ws) < 3:
            continue
        rtl = sum(len(languages.RTL.findall(w.text)) for w in ws) * 2 > sum(_letters(w.text) for w in ws)
        first = max(ws, key=lambda w: w.box[2]) if rtl else min(ws, key=lambda w: w.box[0])
        if re.match(r"[\d(•●▪-]", first.text):
            continue                                # it has its number

        def near(b, first=first, rtl=rtl):
            gap = b[0] - first.box[2] if rtl else first.box[0] - b[2]
            over = min(b[3], first.box[3]) - max(b[1], first.box[1])
            return 0 < gap < 5 * tall and over > 0.5 * min(b[3] - b[1], first.box[3] - first.box[1])
        found = next((w for w in alone.values() if near(w.box)), None)
        if found:
            found.line = k
            continue
        for b in ink:
            if near(b):
                got = ocr.read(pil.crop((b[0] - 10, b[1] - 8, b[2] + 10, b[3] + 8)), langs[-1:], dpi,
                               one_line=True, only="0123456789.")
                if _trust(got) > 50 and re.fullmatch(r"\d{1,2}(\.\d{1,2})*\.?", "".join(w.text for w in got)):
                    _move(got, b[0] - 10, b[1] - 8, k)
                    for w in got:
                        w.base = first.base
                    out += got
                    break
    return out


def _thin(box: tuple) -> tuple:
    """A drawn line a point or so thick, as a PDF has it, at its middle."""
    x0, b, x1, t = box
    if t - b < 3.2 < x1 - x0:
        return x0, (b + t) / 2 - 0.5, x1, (b + t) / 2 + 0.5
    return ((x0 + x1) / 2 - 0.5, b, (x0 + x1) / 2 + 0.5, t) if x1 - x0 < 3.2 < t - b else box


def _numbers(pil, grey, words: list, langs, dpi: int) -> None:
    """A line's own number ("1.4.2.") read again as digits alone, with all the
    ink that belongs to it, and checked against the one before it: it came out
    as "2.", "13" or "A", and a wrong section number is worse than a wrong word."""
    import numpy as np
    from PIL import ImageOps
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w)
    paper, found = int(np.percentile(grey[::8, ::8], 70)), []
    for ws in lines.values():
        if len(ws) < 2:
            continue
        rtl = sum(len(languages.RTL.findall(w.text)) for w in ws) * 2 > sum(_letters(w.text) for w in ws)
        ws = sorted(ws, key=lambda w: -w.box[2] if rtl else w.box[0])
        first, then = ws[0], ws[1]
        if len(first.text) > 6 or languages.RTL.search(first.text) or not re.search(r"[\dA-Z.]", first.text):
            continue
        if re.search("[A-Za-z]", first.text) and (first.sure > 75 or re.match(r"\d+[A-Za-z]", first.text)):
            continue                                # "5a.", or a word
        tall = max(12, statistics.median(w.box[3] - w.box[1] for w in ws[1:]))
        y0, y1 = int(min(first.box[1], then.box[1]) - 3), int(max(first.box[3], then.box[3]) + 3)
        x0, x1 = (then.box[2] + 4, min(grey.shape[1], first.box[2] + 5 * tall)) if rtl else (
            max(0, first.box[0] - 5 * tall), then.box[0] - 4)
        x0, x1 = int(x0), int(x1)
        ink = (grey[max(0, y0):y1, x0:x1] < 140).any(axis=0) if x1 - x0 > 6 else np.zeros(1, bool)
        xs = np.flatnonzero(ink)
        at = int((first.box[0] + first.box[2]) / 2) - x0
        if not len(xs) or at < 0:
            continue
        run = np.split(xs, np.flatnonzero(np.diff(xs) > 0.6 * tall) + 1)
        part = min(run, key=lambda r: 0 if r[0] <= at <= r[-1] else min(abs(r[0] - at), abs(r[-1] - at)))
        a, b = x0 + int(part[0]), x0 + int(part[-1]) + 1
        if b - a > 6 * tall:
            continue
        rows = np.flatnonzero((grey[max(0, y0):y1, a:b] < 140).any(axis=1))
        crop = ImageOps.expand(pil.crop((a - 10, max(0, y0 - 6), b + 10, y1 + 6)), 40, fill=paper)
        seen = {_number(first.text): first.sure / 100}
        for k in (1.0, 0.7):
            small = crop if k == 1 else crop.resize((int(crop.width * k), int(crop.height * k)))
            got = ocr.read(small, langs[-1:], dpi, one_line=True, only="0123456789.")
            n = _number("".join(g.text for g in got))
            seen[n] = max(seen.get(n, 0), _trust(got) / 100)
        seen.pop((), None)
        if seen:
            found.append((y0, first, seen, (b - a) / max(8, len(rows)), (a, first.box[1], b, first.box[3])))
    found.sort(key=lambda f: f[0])
    for (_, word, _, _, box), best in zip(found, _in_order([(f[2], f[3]) for f in found])):
        if best:
            word.text, word.box, word.sure = ".".join(map(str, best)) + ".", box, max(word.sure, 80)


def _dollars(grey, words: list) -> None:
    """"$60,000" read as "560,000": a dollar sign's bar stands out above and
    below the digits beside it, a 5 never does. Cut at 0.08 of a digit's height
    it put right 203 of 298 amounts misread on a tax form's table and spoiled
    1 true 5 of 8,171; past 0.25 it is a table's line, not the sign's own."""
    import numpy as np
    for w in words:
        digits = [b for s, b in w.letters[1:] if s.isdigit()]
        if not re.match(r"5\d", w.text) or not digits or w.letters[0][0] != "5":
            continue
        top, foot = (int(statistics.median(b[k] for b in digits)) for k in (1, 3))
        tall, pad = foot - top, int(0.35 * (foot - top))
        x0, x1 = int(w.letters[0][1][0]), int(min(w.letters[0][1][2], digits[0][0]))
        part = grey[max(0, top - pad):foot + pad, x0:x1]
        if tall < 5 or not part.size:
            continue
        rows = np.flatnonzero((part < np.percentile(part, 90) - 60).any(axis=1)) + max(0, top - pad)
        if len(rows) and 0.08 < min(top - rows[0], rows[-1] + 1 - foot) / tall < 0.25:
            w.text = "$" + w.text[1:]
            w.letters[0] = ("$", w.letters[0][1])


def _number(text: str) -> tuple[int, ...]:
    text = text.strip(" .‎‏")
    return tuple(int(v) for v in text.split(".")) if re.fullmatch(r"\d{1,2}(\.\d{1,2}){0,3}", text) else ()


def _next(n: tuple[int, ...]) -> dict[tuple[int, ...], float]:
    """What may follow a number in a document, and how readily: after 1.4 come
    1.4.1 and 1.5; 2 a little less; 2.1, its heading missed, least. At the top
    of a page anything may: it goes on from the page before."""
    if not n:
        return {}
    out = {n[:k] + (n[k] + 1,): 0.5 if k == len(n) - 1 else 0.45 for k in range(len(n))}
    out |= {u + (1,): 0.25 for u in list(out)}
    return out | {n + (1,): 0.5}


def _fits(n: tuple[int, ...], wide: float) -> float:
    """Is a line's ink as wide as this number? In digit heights: a digit is
    0.78 wide, a narrow 1 about 0.66, a point 0.39."""
    width = sum(0.39 if c == "." else 0.66 if c == "1" else 0.78 for c in ".".join(map(str, n)) + ".") - 0.1
    return 0.4 if abs(width - wide) < 0.22 * width + 0.1 else -0.6


def _alike(n: tuple[int, ...], read: tuple[int, ...]) -> bool:
    """Could `n` have been read as `read`: one digit off, or its start lost."""
    a, b = ".".join(map(str, n)), ".".join(map(str, read))
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1 or a != b and a.endswith("." + b)


def _in_order(lines: list[tuple[dict[tuple, float], float]]) -> list[tuple]:
    """The number of each line ({reading: how sure}, its ink's width), the page
    settled as a WHOLE: what was read, what follows what, and the width. Line
    by line, one wrong number at the top took every number under it along."""
    pool = {n for seen, _ in lines for n in seen}
    pool |= {n[:k] for n in pool for k in range(1, len(n))}
    pool |= {n[:-1] + (k,) for n in pool for k in range(1, n[-1])}          # those that come before it
    for _ in range(2):
        pool |= {m for n in list(pool) for m in _next(n)}
    paths: list[tuple[float, list]] = [(0.0, [()])]
    for seen, wide in lines:
        score = {n: sure + _fits(n, wide) for n, sure in seen.items()}
        for n in pool - set(seen):
            base = max((0.75 - 0.5 * max(0.5, sure) for m, sure in seen.items() if _alike(n, m)), default=None)
            if base is not None:
                score[n] = base + _fits(n, wide)
        new = []
        for n, v in score.items():
            new.append(max(((p + v + (_next(path[-1]).get(n, 0.15 if n == (1,) else 0)), [*path, n])
                            for p, path in paths), key=lambda x: x[0]))
        paths = sorted(new, key=lambda x: -x[0])[:60]
    best = paths[0][1][1:]
    return [n if n in seen and seen[n] + _fits(n, wide) > 0.9 or _fits(n, wide) > 0 else ()
            for n, (seen, wide) in zip(best, lines)]


def _second_look(pil, words: list, langs, dpi: int) -> list:
    """A word in another alphabet than its line is read again with the line's
    own reader alone: "חוק" in small type came out as "PIN", and surely. A word
    that really is foreign reads as nonsense to it, and is kept."""
    of = {languages.get(c).ocr: languages.get(c).script for c in languages.registry() if languages.get(c).ocr in langs}
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w)
    for ws in lines.values():
        seen = {c: sum(s.count(w.text) for w in ws) for c, s in of.items()}
        main = max(seen, key=seen.get)
        if not seen[main]:
            continue
        for w in ws:
            if not _letters(w.text) or of[main].has(w.text) or re.fullmatch(r"[\d\W]+", w.text):
                continue
            x0, y0, x1, y1 = w.box
            crop = pil.crop((max(0, x0 - 8), max(0, y0 - 12), min(pil.width, x1 + 8), min(pil.height, y1 + 12)))
            again = [a for a in ocr.read(crop, (main,), dpi, one_line=True) if re.search(r"\w", a.text)]
            text = " ".join(a.text for a in again).strip("|'` ")
            if (of[main].has(text) or text.strip(".,)(").isdigit()) and _trust(again) > max(60, w.sure - 5):
                w.text, w.sure = text, _trust(again)
    return words


def _main(words: list, langs: tuple[str, ...]) -> tuple[str, ...]:
    """The languages with the page's own first: the reader leans to the first."""
    seen = {c: 0 for c in langs}
    for lang in languages.registry().values():
        if lang.ocr in seen:
            seen[lang.ocr] = sum(lang.script.count(w.text) for w in words if w.sure > SURE)
    return tuple(sorted(langs, key=lambda c: -seen[c]))          # stable: a tie keeps the order asked for


def _letters(text: str) -> int:
    return len(re.findall(r"[^\W_]", text))


def _trust(words: list) -> float:
    n = sum(_letters(w.text) for w in words)
    return sum(w.sure * _letters(w.text) for w in words) / n if n else 0.0


def tilt(words: list) -> float:
    """Degrees the page leans, from how the words of each line climb."""
    import math
    lines: dict[int, list] = {}
    for w in words:
        if w.sure > SURE and _letters(w.text) > 1:
            lines.setdefault(w.line, []).append(((w.box[0] + w.box[2]) / 2, w.base))
    got = []
    for pts in lines.values():
        a, b = min(pts), max(pts)
        if b[0] - a[0] > 300:
            got += [math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))] * round((b[0] - a[0]) / 300)
    return statistics.median(got) if len(got) >= 3 else 0.0


def _straight(im, angle: float):
    import cv2
    h, w = im.shape[:2]
    paper = tuple(int(v) for v in _paper(im))
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=paper)


def _paper(im):
    """The commonest light colour of the page."""
    import numpy as np
    small = im[::8, ::8].reshape(-1, 3)
    light = small[small.sum(axis=1) >= np.percentile(small.sum(axis=1), 50)]
    return np.median(light, axis=0)


def _jpeg(im) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    pil = Image.fromarray(im)
    if int(abs(im[::4, ::4].astype(int) - im[::4, ::4].mean(axis=2, keepdims=True)).max()) < 12:
        pil = pil.convert("L")                      # a grey scan stays small
    pil.save(out, "JPEG", quality=88)
    return out.getvalue()


def _rules(grey, scale: float) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """(straight lines, empty boxes to tick, dark bars), in pixels: a table's
    cells, an underline, a form's blanks, a heading's black ground."""
    import cv2
    ink = cv2.adaptiveThreshold(grey, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 41, 12)
    bars = _bars(grey)
    for x0, y0, x1, y1 in bars:
        ink[max(0, int(y0) - 3):int(y1) + 3, max(0, int(x0) - 3):int(x1) + 3] = 0
    lines, ticks = [], []
    for k in ((int(18 * scale), 1), (1, int(13 * scale))):
        drawn = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, k))
        near = cv2.dilate(drawn, np_ones((3, 9) if k[1] == 1 else (9, 3)))        # a hair's break is no break
        n, label = cv2.connectedComponents(near)
        label[drawn == 0] = 0
        for x, y, bw, bh, _ in _boxes(label, n):
            if min(bw, bh) >= 6 * scale:            # a picture's edge, not a line
                continue
            if k[0] == 1 and bh < 30 * scale and not all(any(
                    q[2] - q[0] > q[3] - q[1] and q[0] - 4 <= x <= q[2] + 4 and abs((q[1] + q[3]) / 2 - end) < 2 * scale
                    for q in lines) for end in (y, y + bh)):
                continue                            # short: a low cell's side runs from line to line, a letter does not
            lines.append((float(x), float(y), float(x + bw), float(y + bh)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    low, high = 5 * scale, 18 * scale
    for x, y, bw, bh, area in stats[1:n]:
        if low < bw < high and low < bh < high and 0.75 < bw / bh < 1.33 and area < 0.5 * bw * bh:
            part, t = ink[y:y + bh, x:x + bw] > 0, max(2, int(0.18 * min(bw, bh)))
            sides = (part[:t].any(axis=0), part[-t:].any(axis=0), part[:, :t].any(axis=1), part[:, -t:].any(axis=1))
            corners = part[:t, :t].any() and part[:t, -t:].any() and part[-t:, :t].any() and part[-t:, -t:].any()
            if corners and min(v.mean() for v in sides) > 0.9 and part[2 * t:-2 * t, 2 * t:-2 * t].mean() < 0.35:
                ticks.append((float(x), float(y), float(x + bw), float(y + bh)))
    return lines[:4000], ticks[:1000], bars


def np_ones(shape):
    import numpy as np
    return np.ones(shape, np.uint8)


def _boxes(label, n: int) -> list[tuple]:
    import numpy as np
    out = []
    ys, xs = np.nonzero(label)
    which = label[ys, xs]
    order = np.argsort(which, kind="stable")
    ys, xs, which = ys[order], xs[order], which[order]
    for part in np.split(np.arange(len(which)), np.flatnonzero(np.diff(which)) + 1) if len(which) else []:
        x0, x1, y0, y1 = xs[part].min(), xs[part].max(), ys[part].min(), ys[part].max()
        out.append((x0, y0, x1 - x0 + 1, y1 - y0 + 1, len(part)))
    return out


def _bars(grey) -> list[tuple]:
    import cv2
    import numpy as np
    solid = cv2.morphologyEx((grey < 110).astype(np.uint8), cv2.MORPH_OPEN, np_ones((5, 25)))
    solid = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, np_ones((41, 61)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(solid)
    return [(float(x), float(y), float(x + w), float(y + h)) for x, y, w, h, area in stats[1:n]
            if h >= 24 and w >= 40 and area > 0.8 * w * h and w * h < 0.5 * grey.size
            and (grey[y:y + h, x:x + w] < 110).mean() > 0.5 and _edged(grey[y:y + h, x:x + w] < 110)]


def _edged(dark) -> bool:
    """Dark along the middle of its four sides (a button's corners are round): a
    bar, and not a logo's heavy letters."""
    h, w = dark.shape
    mid, wide = dark[int(0.35 * h):int(0.65 * h) + 1], dark[:, min(h // 2, w // 3):w - min(h // 2, w // 3)]
    return min(wide[2:5].mean(), wide[-5:-2].mean(), mid[:, 2:5].mean(), mid[:, -5:-2].mean()) > 0.75


def _lit(grey, bars: list[tuple]):
    """The page with its dark bars turned light: white letters on black were
    skipped or read as noise."""
    out = grey.copy()
    for bar in bars:
        x0, y0, x1, y1 = (int(v) for v in bar)
        out[y0:y1, x0:x1] = 255 - out[y0:y1, x0:x1]
    return out


def _believed(words: list, scale: float) -> tuple[list, int]:
    """The words of the lines that were read well; how many lines were not."""
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w)
    kept, unread = [], 0
    for w in words:
        _narrow(w)
    real = [w.box[3] - w.box[1] for w in words if _letters(w.text) >= 3]       # icons skew a short page's
    usual = statistics.median(real) if real else float("inf")
    for ws in lines.values():
        ws = sorted(ws, key=lambda w: w.box[0])
        ws = [w for w in ws if (w.box[3] - w.box[1]) < 2.5 * max(1, w.box[2] - w.box[0]) / max(1, len(w.text))
              * 3 or len(w.text) < 3]                              # text that runs up the page's side
        # a lone capital I reads as "|"
        latin = sum(len(re.findall("[A-Za-z]", w.text)) for w in ws) * 2 > sum(_letters(w.text) for w in ws)
        for k, w in enumerate(ws):
            if w.text in ("|", "(|") and latin and 0 < k < len(ws) - 1:
                w.text = w.text.replace("|", "I")
            elif len(w.text) > 1 and w.sure > WORD_SURE:
                w.text = w.text.strip("|") or w.text
        # Specks, pieces of a logo and pen strokes come out as odd signs at a
        # line's ends. Inside a line every word stays: left out, it would stand
        # in the original's language in the middle of the translation.
        good = [w.sure >= (WORD_SURE if _letters(w.text) > 1 else SURE) and (bool(re.search(r"\w", w.text))
                                                                          or _money(ws, k))
                for k, w in enumerate(ws)]
        if not any(good):
            continue
        ws = ws[good.index(True):len(good) - good[::-1].index(True)]
        tall = statistics.median(w.box[3] - w.box[1] for w in ws)
        for end, then in ((0, 1), (-1, -2)):        # a logo beside the line, read as a word of it
            if len(ws) > 2 and ws[end].sure < 60 and not re.search(r"\d", ws[end].text) and max(
                    ws[end].box[0] - ws[then].box[2], ws[then].box[0] - ws[end].box[2]) > 0.9 * tall:
                ws.pop(end)
        ws = _without_icons(ws)
        ws = [w for w in ws if w.text.strip("|_-—~‘’'`. ") or w.text in (".", "-", "—")]
        if not ws:
            continue
        # a line that is only an icon: a tab bar's ring above its label read as "O"
        # (scan bench). No digit in it, so a page number alone on its line stays.
        if len(ws) <= 2 and all(len(w.text.strip()) <= 2 and not re.search(r"\d", w.text) for w in ws) \
                and min(w.box[3] - w.box[1] for w in ws) > 1.6 * usual:
            continue
        if _trust(ws) < (SURE if _size(ws, scale) < 26 else 90) or _size(ws, scale) < 4.8 \
                or max(_letters(w.text) for w in ws) < 3 and (_trust(ws) < (75 if _page_number(ws, words) else 85)
                                                              or not _typed(ws)):
            unread += any(_letters(w.text) > 2 for w in ws)
            continue
        kept += ws
    return kept, unread


def _narrow(w) -> None:
    """A letter box far wider than the word's others, cut to their width: the
    last s of "Tests" reached across "/ phone", and the line came out as
    "T e/sts phone" (a phone's screenshot, 2026-12-22)."""
    if len(w.letters) < 3:
        return
    usual = statistics.median(b[2] - b[0] for _, b in w.letters)
    fixed = [(c, (b[0], b[1], b[0] + usual, b[3]) if b[2] - b[0] > 2.5 * usual else b) for c, b in w.letters]
    if fixed != w.letters:
        w.letters = fixed
        w.box = (w.box[0], w.box[1], max(b[2] for _, b in fixed), w.box[3])


def _without_icons(ws: list) -> list:
    """A line without the icons beside it read as words of it: a screenshot's
    back arrow came out as "4", a ring as "O", a chevron as "A", a logo as "2."
    and "₪", and they were translated, and made the line read as bold. An icon
    stands apart at the line's end (more than a line's height from the next
    word, where words are half that), is one or two signs, and is either no
    letter, or not letter-sized (a logo is taller, a chevron shorter), or one
    of two such pieces in a row (a logo read as "0." then "₪"). A list's "2."
    is one piece before its words and stays, at any gap: unsure readings and
    ink measured nothing apart (scan bench, 600 pages, 2026-12-22)."""
    while len(ws) > 1:
        for end, then in ((0, 1), (-1, -2)):
            w, n = ws[end], ws[then]
            # the others' height: with two words a logo's own would set the measure
            tall = statistics.median(o.box[3] - o.box[1] for o in (ws[1:] if end == 0 else ws[:-1]))
            gap = max(w.box[0] - n.box[2], n.box[0] - w.box[2])
            high = (w.box[3] - w.box[1]) / max(1, tall)
            short = len(w.text.strip())
            if gap > tall and (short <= 2 and (high > 1.3 or high < 0.6 or not re.search(r"[^\W_]", w.text)
                                               or _cluster(ws, end, tall))
                               or short == 3 and high > 1.5) \
                    and not (_money(ws, end % len(ws)) and 0.6 <= high <= 1.3):   # a price's sign, letter-sized
                ws = ws[1:] if end == 0 else ws[:-1]
                break
        else:
            return ws
    return ws


def _cluster(ws: list, end: int, tall: float) -> bool:
    """The piece at `end` is followed, inward, by another short piece that also
    stands apart from the words: two fragments of one picture."""
    step = 1 if end == 0 else -1
    if len(ws) < 3:
        return False
    n, m = ws[end + step], ws[end + 2 * step]
    gap = max(m.box[0] - n.box[2], n.box[0] - m.box[2])
    return len(n.text.strip()) <= 2 and gap > 0.9 * tall


def _money(ws: list, k: int) -> bool:
    """A currency sign beside a number ("₪ 7", "212 $"), or read surely at a
    line's end (its number read as a line of its own; at a line's start, before
    a word, a screenshot's logo was read as "₪"). It has no letter and no
    digit, so it was trimmed off the line's end as a speck, and the price came
    out without its money (scan bench: 96 of the 162 numbers and signs lost on
    the TRAIN documents)."""
    return ws[k].text.strip() in ("₪", "$", "€", "£") and (ws[k].sure >= 90 and k == len(ws) - 1 or any(
        re.search(r"\d", ws[j].text) for j in (k - 1, k + 1) if 0 <= j < len(ws)))


def _page_number(ws: list, words: list) -> bool:
    """A line that is one number and nothing else, above or below every other
    word on the page: "-26-", "12". Read a little less surely than a word (83-84
    on the bench), it was dropped with the specks. Only at the page's top or
    foot: in the middle of a screenshot a tick read as "9." is a line alone too."""
    if len(ws) != 1 or not re.fullmatch(r"[-–—(\[]?\d{1,4}[.)\]–—-]?", ws[0].text.strip()):
        return False
    others = [w for w in words if w.line != ws[0].line]
    return not others or ws[0].box[3] <= min(w.box[1] for w in others) or ws[0].box[1] >= max(w.box[3] for w in others)


def _typed(ws: list) -> bool:
    """Short odd words may be pieces of a logo; a number or a list letter is not."""
    return any(re.search(r"\d", w.text) for w in ws) or len(ws) == 1 and len(ws[0].text) <= 2


def chars(scan: Scan, make) -> list:
    """The page's letters as `formats/pdf_read.py` reads them from any page: `make`
    is its Char."""
    out = []
    lines: dict[int, list] = {}
    for w in scan.words:
        lines.setdefault(w.line, []).append(w)
    im = picture(scan) if lines else None
    sizes = _even({k: _size(ws, scan.scale) for k, ws in lines.items()},
                  {k for k, ws in lines.items() if sum(_letters(w.text) for w in ws) < 12},
                  {k: tuple(f(w.box[i] for w in ws) / scan.scale for f, i in ((min, 0), (max, 2))) for k, ws in lines.items()})
    inks = {k: ink(scan, scan.to_page(max(ws, key=lambda w: w.box[2] - w.box[0]).box), im)
            for k, ws in lines.items()}
    # A scan spreads every stroke by the same amount, so small type looks heavy:
    # that amount is what the page's ordinary line has over 5% of its size.
    thick = {k: _stroke(ws, im) / scan.scale for k, ws in lines.items()}
    blur = statistics.median([thick[k] - 0.05 * sizes[k] for k, ws in lines.items() for _ in ws]) if lines else 0
    for k, ws in lines.items():
        look_ = {"color": inks[k], "bold": thick[k] > 1.19 * (blur + 0.05 * sizes[k]), "italic": False,
                                 "font": "scan", "size": sizes[k]}
        base = statistics.median(w.base for w in ws)
        rtl = sum(len(languages.RTL.findall(w.text)) for w in ws) * 2 > sum(_letters(w.text) for w in ws)
        y = scan.height - base / scan.scale
        ws = sorted(ws, key=lambda w: w.box[0] + w.box[2])
        _apart(ws, 0.22 * sizes[k] * scan.scale)
        for w in ws:
            # Each letter gets its share of the WORD's box, in the order it stands
            # on the page: the reader's own letter boxes overlap, and sorted by
            # them "because" came out as "ebcause".
            x0, b, x1, t = scan.to_page(w.box)
            seen = _as_seen(w.text.translate(MIRROR) if rtl else w.text, rtl)
            step = (x1 - x0) / len(seen)
            if any(r[0] <= x0 and x1 <= r[2] and r[1] <= (b + t) / 2 <= r[3] and r[3] - r[1] > 5
                   and r[2] - r[0] > 20 for r in scan.rules):
                look_ = {**look_, "color": ink(scan, (x0, b, x1, t), im)}      # on a dark bar: its own colour
            for n, c in enumerate(seen):
                at = x0 + n * step
                out.append(make(c=c, box=(at, b, at + step * 0.98, t), x=at, y=y, **look_))
        for a, b in zip(ws, ws[1:]):                # a space between each two words
            at = (a.box[2] + b.box[0]) / 2 / scan.scale
            out.append(make(c=" ", box=(at, y, at, y), x=at, y=y, seen=True, **look_))
    return out


def _apart(ws: list, gap: float) -> None:
    """Neighbours on a line, whose boxes the reader lets overlap, with a space
    between them: their letters mixed ("Before you" came out as "Befyoou")."""
    for a, b in zip(ws, ws[1:]):
        if b.box[0] - a.box[2] < gap:
            mid = (a.box[2] + b.box[0]) / 2
            a.box = (a.box[0], a.box[1], max(a.box[0] + 1, mid - gap / 2), a.box[3])
            b.box = (min(b.box[2] - 1, mid + gap / 2), b.box[1], b.box[2], b.box[3])


def _as_seen(text: str, rtl: bool = False) -> str:
    """A word's letters from left to right on the page. `rtl`: it stands in a
    line read from the right, where the full stop after a number is on its left."""
    if not languages.RTL.search(text):
        m = re.match(r"^([^\w(]*)(.*?)([^\w)%]*)$", text, re.S) if rtl else None
        return m.group(3)[::-1] + m.group(2) + m.group(1)[::-1] if m and m.group(2) else text
    # right to left, the numbers and foreign letters in it still left to right
    parts = re.findall(r"[0-9A-Za-z]+(?:[.,:/][0-9A-Za-z]+)*|.", text)
    return "".join(reversed(parts))


def _even(sizes: dict, short: set = frozenset(), ends: dict | None = None) -> dict:
    """Lines set in one size are measured a few percent apart; each takes the
    commonest size near its own, so a paragraph is one paragraph. A line of a
    word or two (`short`) is measured worse: it may be the body text from further off,
    and three or more of them that start or end together (`ends`: a form's labels, a
    list's rows) are one size, their middle one."""
    from collections import Counter
    tops = [s for s, _ in Counter(round(v * 2) / 2 for v in sizes.values()).most_common()]
    out = {}
    for k, v in sizes.items():
        out[k] = next((s for n, s in enumerate(tops) if abs(s - v) <= (0.25 if k in short and not n else 0.1) * v), v)
    for k in short if ends else ():
        for i in (0, 1):
            like = [sizes[j] for j in short if abs(ends[j][i] - ends[k][i]) < 0.4 * sizes[k]
                    and abs(sizes[j] - sizes[k]) < 0.2 * min(sizes[j], sizes[k])]
            if len(like) > 2:
                mid = statistics.median(like)
                out[k] = next((s for s in tops if abs(s - mid) <= 0.05 * mid), mid)
                break
    return out


def _stroke(ws: list, im) -> float:
    """How thick a line of text is drawn, in pixels: its ink over its outline."""
    import cv2
    import numpy as np
    x0, y0 = int(min(w.box[0] for w in ws)), int(min(w.box[1] for w in ws))
    x1, y1 = int(max(w.box[2] for w in ws)), int(max(w.box[3] for w in ws))
    grey = cv2.cvtColor(im[y0:y1 + 1, x0:x1 + 1], cv2.COLOR_RGB2GRAY)
    if grey.size < 50:
        return 1.0
    _, ink_ = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    if np.count_nonzero(ink_) * 2 > ink_.size:
        ink_ = 255 - ink_
    edges, _ = cv2.findContours(ink_, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    around = sum(len(e) for e in edges)
    return 2 * np.count_nonzero(ink_) / around if around else 1.0


MIRROR = str.maketrans("()[]{}<>", ")(][}{><")


def _size(ws: list, scale: float) -> float:
    """The type size of a line, from how tall its ordinary letters stand."""
    usual = {c: s.height for s in languages.alphabets() for c in s.plain}
    ws = [w for w in ws if w.sure > WORD_SURE] or ws    # a misread word's boxes measure nothing
    got = [(b[3] - b[1]) / usual[c] for w in ws for c, b in w.letters if c in usual]
    if len(got) < 3:                                # digits and capitals stand about 0.66 em
        got += [(b[3] - b[1]) / 0.66 for w in ws for c, b in w.letters if c.isdigit() or c.isupper()]
    if not got:
        got = [(w.box[3] - w.box[1]) / 0.75 for w in ws]
    # no bigger than the words are tall: "months." read with tall letter boxes came out as a heading
    most = []
    for w in ws:
        if re.fullmatch(r"[A-Za-z\d.,;:()'’-]+", w.text) and _letters(w.text) > 2:
            up = 0.66 if re.search(r"[A-Zbdfhkl\d]", w.text) else 0.46
            down = 0.2 if re.search(r"[gjpqy,;()]", w.text) else 0
            most.append((w.box[3] - w.box[1]) / (up + down))
    top = 1.1 * statistics.median(most) if most else float("inf")
    return max(3.0, min(statistics.median(got), top) / scale)


def to_pixels(scan: Scan, box: tuple) -> tuple:
    x0, b, x1, t = (v * scan.scale for v in box)
    return x0, scan.height * scan.scale - t, x1, scan.height * scan.scale - b


def erase(scan: Scan, boxes: list[tuple], keep: list[tuple] = (), over: bytes | None = None) -> bytes:
    """The page's picture with the ink inside `boxes` (page space) painted over
    with the paper around it. `keep`: what is to be left standing, a drawn line
    or a word. `over`: the picture as it is by now, some of it erased."""
    import cv2
    import numpy as np
    from PIL import Image
    im = np.array(Image.open(io.BytesIO(over or scan.jpeg)).convert("RGB"))
    H, W = im.shape[:2]
    s = scan.scale

    def px(box, grow):
        x0, b, x1, t = box
        return (max(0, int(x0 * s - grow)), max(0, int((scan.height - t) * s - grow)),
                min(W, int(x1 * s + grow) + 1), min(H, int((scan.height - b) * s + grow) + 1))

    standing = np.zeros((H, W), bool)
    for box in keep:
        if box in scan.rules and min(box[2] - box[0], box[3] - box[1]) > 7.2 \
                and max(box[2] - box[0], box[3] - box[1]) > 20:
            continue                                # a dark bar: what is written on it goes
        x0, y0, x1, y1 = px(box, 0.8 * s)
        standing[y0:y1, x0:x1] = True
    for x0, b, x1, t in boxes:                     # a tall letter often stands out of the box it was read in
        more = 0.15 * (t - b) if t - b < 30 else 0
        x0, y0, x1, y1 = px((x0, b - more, x1, t + more), 0.8 * s)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        part = im[y0:y1, x0:x1].astype(int)
        # the paper is what most of the box is; its edge is often a drawn line
        grey = part.mean(axis=2)
        tone = np.bincount((grey / 12).astype(int).ravel()).argmax() * 12 + 6
        paper = np.median(part[np.abs(grey - tone) <= 14], axis=0)
        # a letter the box cuts through goes whole: its other half stayed as a speck
        far = int(0.7 * (y1 - y0))
        a, z = max(0, x0 - far), min(W, x1 + far)
        inked = ((np.abs(im[y0:y1, a:z].astype(int) - paper).max(axis=2) > 60) & ~standing[y0:y1, a:z]).any(axis=0)
        left, right = inked[:x0 - a + 1][::-1], inked[x1 - a - 1:]
        x0 -= int(np.argmin(left)) if not left.all() else 0
        x1 += max(0, int(np.argmin(right)) - 1) if not right.all() else 0
        part = im[y0:y1, x0:x1].astype(int)
        mask = cv2.dilate((np.abs(part - paper).max(axis=2) > 24).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        mask &= ~standing[y0:y1, x0:x1]
        im[y0:y1, x0:x1][mask] = paper
    return _jpeg(im)


def ink(scan: Scan, box: tuple, picture) -> tuple:
    """The colour a word is printed in: its darkest (on dark, its lightest) tenth."""
    import numpy as np
    s = scan.scale
    x0, b, x1, t = box
    part = picture[max(0, int((scan.height - t) * s)):int((scan.height - b) * s) + 1,
                   max(0, int(x0 * s)):int(x1 * s) + 1].reshape(-1, 3).astype(int)
    if len(part) < 20:
        return (0, 0, 0)
    paper = np.median(part, axis=0)
    far = np.abs(part - paper).sum(axis=1)
    c = np.median(part[far >= np.percentile(far, 97)], axis=0)
    return (0, 0, 0) if c.max() < 100 and c.max() - c.min() < 40 else tuple(int(v) for v in c)


def pictures(scan: Scan, least: tuple[float, float] = (18, 8)) -> list[tuple]:
    """What is drawn on the page beside its words and lines: logos, stamps,
    signatures. In points, those at least `least` (points across, down)."""
    grey = _light(picture(scan))
    for r in scan.rules:                            # gone from the picture, not hidden behind a word's box
        x0, y0, x1, y1 = (int(v) for v in to_pixels(scan, r))
        if min(x1 - x0, y1 - y0) < 6 * scan.scale:
            grey[max(0, y0 - 3):y1 + 4, max(0, x0 - 3):x1 + 4] = 255
    s = scan.scale
    return [scan.to_page(b) for b in leftover(grey, scan.words, (int(8 * s), int(5 * s)))
            if b[2] - b[0] > least[0] * s and b[3] - b[1] > least[1] * s]


def marks(scan: Scan) -> list[tuple]:
    """Every mark beside the words, small ones too: the arrow at a row's end,
    an icon. Too small to keep text off as a picture is, but a translation that
    widens must stop at them; Hebrew drawn over each row's › on a phone's
    screenshot (Gil, 2026-12-22)."""
    return pictures(scan, (2, 4))


def picture(scan: Scan):
    import numpy as np
    from PIL import Image
    return np.array(Image.open(io.BytesIO(scan.jpeg)).convert("RGB"))


def page_picture(page) -> bytes:
    return page.obj.Resources.XObject.Scan.read_raw_bytes()


def image_page(pdf, scan: Scan):
    """A page holding nothing but the scan's picture."""
    import pikepdf
    page = pikepdf.Dictionary(
        Type=pikepdf.Name.Page, MediaBox=[0, 0, scan.width, scan.height],
        Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Scan=pdf.make_stream(b""))),
        Contents=pdf.make_stream(f"q {scan.width:g} 0 0 {scan.height:g} 0 0 cm /Scan Do Q".encode()))
    page = pikepdf.Page(page)
    set_picture(pdf, page, scan.jpeg)
    return page


def set_picture(pdf, page, jpeg: bytes) -> None:
    import pikepdf
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg))
    page.obj.Resources.XObject.Scan = pikepdf.Stream(
        pdf, jpeg, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=im.width, Height=im.height,
        BitsPerComponent=8, Filter=pikepdf.Name.DCTDecode,
        ColorSpace=pikepdf.Name.DeviceGray if im.mode == "L" else pikepdf.Name.DeviceRGB)
