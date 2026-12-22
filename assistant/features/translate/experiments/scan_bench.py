"""How the scan reader's word filter does on many generated pages, not one.

The icon rule (`scan._without_icons`) and the letter cut (`scan._narrow`) were
written from ONE phone screenshot (2026-12-22). This bench draws pages of
several kinds, in several fonts, sizes, colours and both languages, with the
truth of every word and every icon known, reads each page ONCE, and scores the
filter with and without the new rules on the same reading:

  kept     real words the filter keeps, of those the reader found
  key      of those, the ones a rule could wrongly drop: numbers, prices,
           list markers, short words at a line's end
  icons    words the filter keeps that stand on an icon (fewer is better)

Kinds: phone lists (icon, title, grey line, chevron), a screen's header (back
arrow, title, a round button), a tab bar, documents (numbered lists at two
gaps, bullets, a table of contents, prices, a centred title, a page number),
and forms. Generated pages; the text is invented, the layouts are common ones.

    .venv/bin/python -m assistant.features.translate.experiments.scan_bench --pages 600

Seeds below `--pages // 2` are TRAIN (look at their failures), the rest TEST
(report only). One process per core; the readings are kept in
`MACALENDAR_CHECKPOINTS` so a second run only rescores.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pickle
import random
import re
from dataclasses import dataclass, field

FONTS = {
    "sans": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "arial": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "serif": "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
}
HE_FONTS = {
    "heebo": os.path.join(os.path.dirname(__file__), "..", "fonts", "Heebo-wght.ttf"),
    "david": os.path.join(os.path.dirname(__file__), "..", "fonts", "DavidLibre-Regular.ttf"),
}
EN = ("Settings Account Privacy Notifications General Display Battery Storage Messages Calendar Photos Music "
      "Weather Updates Network Security Profile Payments Orders Delivered Shipped Pending Cancelled Successful "
      "Report Budget Meeting Project Review Summary Invoice Balance Transfer Savings Checking Statement").split()
EN_SMALL = "in after for with of on to by from and".split()
HE = ("הגדרות חשבון פרטיות התראות כללי תצוגה סוללה אחסון הודעות לוח שנה תמונות מוזיקה מזג אוויר עדכונים רשת "
      "אבטחה פרופיל תשלומים הזמנות נמסר נשלח ממתין בוטל הצליח דוח תקציב פגישה פרויקט סקירה סיכום חשבונית "
      "יתרה העברה חיסכון").split()
INK = [(20, 20, 20), (60, 60, 67), (120, 120, 128), (40, 90, 200), (110, 60, 200), (30, 120, 60)]


def _checkpoints() -> str:
    """The run folder every board shares (`assistant.checkpoint`), read late so
    the suite's scratch override holds."""
    from assistant import checkpoint
    return str(checkpoint.CHECKPOINT_DIR)


@dataclass
class Page:
    seed: int
    kind: str
    lang: str
    scale: float                               # pixels per point
    words: list = field(default_factory=list)  # (text, box) of every word drawn
    icons: list = field(default_factory=list)  # boxes of every icon drawn
    key: set = field(default_factory=set)      # indices of words a rule could wrongly drop


# ------------------------------------------------------------------ drawing

def _font(lang, rnd, size, bold=False):
    from PIL import ImageFont
    path = rnd.choice(list((HE_FONTS if lang == "he" else FONTS).values()))
    f = ImageFont.truetype(path, size)
    if bold and "wght" in path:
        try:
            f.set_variation_by_axes([700])
        except Exception:  # noqa: BLE001 - a font without the axis draws regular
            pass
    return f


def _say(lang, rnd, n):
    pool = HE if lang == "he" else EN
    out = [rnd.choice(pool) for _ in range(n)]
    if lang == "en" and n > 2 and rnd.random() < 0.5:
        out.insert(rnd.randint(1, n - 1), rnd.choice(EN_SMALL))
    return out


class _Canvas:
    def __init__(self, page: Page, w: int, h: int, paper=(255, 255, 255)):
        from PIL import Image, ImageDraw
        self.page, self.im = page, Image.new("RGB", (w, h), paper)
        self.d = ImageDraw.Draw(self.im)

    def words(self, words, x, y, font, ink, rtl=False, right=None, key=()):
        """Words on one line from x (or ending at `right`), each kept with its box."""
        space = font.getlength(" ")
        widths = [font.getlength(w) for w in words]
        total = sum(widths) + space * (len(words) - 1)
        if right is not None:
            x = right - total
        order = list(range(len(words)))[::-1] if rtl else list(range(len(words)))
        at = x
        for i in order:
            w = words[i]
            shown = w[::-1] if rtl and re.search("[\u05d0-\u05ea]", w) else w   # Hebrew letters right to left
            self.d.text((at, y), shown, font=font, fill=ink)
            l, t, r, b = self.d.textbbox((at, y), shown, font=font)
            k = len(self.page.words)
            self.page.words.append((w, (l, t, r, b)))
            if i in key:
                self.page.key.add(k)
            at += widths[i] + space
        return x, x + total

    def icon(self, box, shape, rnd):
        x0, y0, x1, y1 = box
        c = rnd.choice([(20, 20, 20), (60, 120, 220), (40, 140, 70), (200, 60, 60), (120, 120, 120)])
        if shape == "tile":                          # an app's or a site's logo
            self.d.rounded_rectangle(box, radius=(x1 - x0) // 4, fill=c)
            m = (x1 - x0) // 4
            self.d.ellipse((x0 + m, y0 + m, x1 - m, y1 - m), outline="white", width=max(2, m // 3))
        elif shape == "ring":
            self.d.ellipse(box, outline=c, width=max(3, (x1 - x0) // 7))
        elif shape == "check":
            self.d.line([(x0, (y0 + y1) / 2), ((x0 + x1) / 2.2, y1), (x1, y0)], fill=c, width=max(3, (x1 - x0) // 8))
        elif shape == "chevron":
            self.d.line([(x0, y0), (x1, (y0 + y1) / 2), (x0, y1)], fill=(160, 160, 165), width=max(2, (x1 - x0) // 4))
        elif shape == "back":
            self.d.line([(x1, y0), (x0, (y0 + y1) / 2), (x1, y1)], fill=(20, 20, 20), width=max(3, (x1 - x0) // 4))
        elif shape == "alert":
            self.d.ellipse(box, outline=c, width=max(2, (x1 - x0) // 9))
            cx = (x0 + x1) / 2
            self.d.line([(cx, y0 + (y1 - y0) * 0.25), (cx, y0 + (y1 - y0) * 0.6)], fill=c, width=max(2, (x1 - x0) // 9))
        elif shape == "dots":
            r = (x1 - x0) / 12
            for k in (0.25, 0.5, 0.75):
                cx = x0 + (x1 - x0) * k
                self.d.ellipse((cx - r, (y0 + y1) / 2 - r, cx + r, (y0 + y1) / 2 + r), fill=(20, 20, 20))
        elif shape == "person":
            cx = (x0 + x1) / 2
            self.d.ellipse((cx - (x1 - x0) / 5, y0, cx + (x1 - x0) / 5, y0 + (y1 - y0) / 2.4), outline=c, width=3)
            self.d.arc((x0, y0 + (y1 - y0) / 2, x1, y1 + (y1 - y0) / 2), 180, 360, fill=c, width=3)
        self.page.icons.append(box)


SHAPES_LEAD = ("tile", "ring", "check", "alert", "person")


def _phone_list(page: Page, rnd: random.Random) -> _Canvas:
    W, s = 1170, 3.0
    page.scale = s
    cv = _Canvas(page, W, 2400, rnd.choice([(255, 255, 255), (246, 246, 248)]))
    he = page.lang == "he"
    y = 120
    size = rnd.randint(40, 52)
    for _ in range(rnd.randint(6, 9)):
        lead = rnd.choice(SHAPES_LEAD)
        isz = rnd.randint(int(size * 1.2), int(size * 2.2))
        ix = W - 60 - isz if he else 60
        cv.icon((ix, y, ix + isz, y + isz), lead, rnd)
        if rnd.random() < 0.4:                        # a status mark before the logo
            m = int(size * 0.8)
            mx = W - 40 - m if he else 30
            if he:
                ix -= m + 30
            cv.icon((mx, y + isz // 3, mx + m, y + isz // 3 + m), rnd.choice(("check", "alert")), rnd)
        tx = (ix - 50) if he else ix + isz + 50
        f, f2 = _font(page.lang, rnd, size), _font(page.lang, rnd, int(size * 0.85))
        title = _say(page.lang, rnd, rnd.randint(1, 4))
        if rnd.random() < 0.3:
            title.append(f"({rnd.randint(1, 3)}/{rnd.randint(3, 4)})")
        if he:
            cv.words(title, 0, y, f, INK[0], rtl=True, right=tx)
        else:
            cv.words(title, tx, y, f, INK[0])
        sub = _say(page.lang, rnd, rnd.randint(1, 2)) + [f"{rnd.randint(1, 59)}m", f"{rnd.randint(1, 59)}s"]
        ink = rnd.choice(INK[1:3])
        last = {len(sub) - 1, len(sub) - 2}
        if he:
            cv.words(sub, 0, y + int(size * 1.35), f2, ink, rtl=True, right=tx, key=last)
        else:
            cv.words(sub, tx, y + int(size * 1.35), f2, ink, key=last)
        ch = int(size * 0.5)
        cx = 40 if he else W - 40 - ch
        cv.icon((cx, y + isz // 3, cx + ch, y + isz // 3 + int(ch * 1.6)), "back" if he else "chevron", rnd)
        y += max(isz, int(size * 2.6)) + rnd.randint(50, 90)
    # a header: back arrow, title, a round button
    f = _font(page.lang, rnd, size + 4, bold=True)
    cv.icon((40, 30, 80, 90), "back", rnd)
    cv.icon((W - 140, 25, W - 40, 95), "dots", rnd)
    head = _say(page.lang, rnd, 3)
    if he:
        cv.words(head, 0, 35, f, INK[0], rtl=True, right=W - 220)
    else:
        cv.words(head, 220, 35, f, INK[0])
    return cv


def _tab_bar(page: Page, rnd: random.Random) -> _Canvas:
    W, s = 1170, 3.0
    page.scale = s
    cv = _Canvas(page, W, 700)
    labels = _say(page.lang, rnd, 4)
    f = _font(page.lang, rnd, rnd.randint(30, 38))
    for k, lab in enumerate(labels):
        cx = int(W * (k + 0.5) / 4)
        cv.icon((cx - 35, 200, cx + 35, 270), rnd.choice(SHAPES_LEAD), rnd)
        w = f.getlength(lab)
        cv.words([lab], cx - w / 2, 290, f, INK[rnd.choice((0, 3))], rtl=page.lang == "he")
    return cv


def _document(page: Page, rnd: random.Random) -> _Canvas:
    W, s = 2480, 300 / 72
    page.scale = s
    cv = _Canvas(page, W, 3500)
    he = page.lang == "he"
    L, R = 250, W - 250
    size = rnd.randint(42, 58)
    f, fb = _font(page.lang, rnd, size), _font(page.lang, rnd, int(size * 1.4), bold=True)
    title = _say(page.lang, rnd, 3)
    tw = sum(fb.getlength(w) for w in title) + fb.getlength(" ") * 2
    cv.words(title, (W - tw) / 2, 200, fb, INK[0], rtl=he)
    y = 400
    gap_tab = rnd.random() < 0.5                    # a list's number then a tab, or a space
    for n in range(1, rnd.randint(4, 7)):           # a numbered list
        num = f"{n}."
        words = _say(page.lang, rnd, rnd.randint(3, 7))
        g = size * (1.6 if gap_tab else 0.35)
        if he:
            nw = f.getlength(num)
            cv.words([num], R - nw, y, f, INK[0], key={0})
            cv.words(words, 0, y, f, INK[0], rtl=True, right=R - nw - g)
        else:
            _, x1 = cv.words([num], L, y, f, INK[0], key={0})
            cv.words(words, x1 + g, y, f, INK[0])
        y += int(size * 1.6)
    y += size
    for _ in range(rnd.randint(2, 4)):              # bullets
        words = _say(page.lang, rnd, rnd.randint(3, 6))
        if he:
            cv.words(["•"], R - size * 0.5, y, f, INK[0], key={0})
            cv.words(words, 0, y, f, INK[0], rtl=True, right=R - size * 1.2)
        else:
            cv.words(["•"], L, y, f, INK[0], key={0})
            cv.words(words, L + size * 1.2, y, f, INK[0])
        y += int(size * 1.6)
    y += size
    for _ in range(rnd.randint(3, 5)):              # a table of contents, and prices far right
        words = _say(page.lang, rnd, rnd.randint(1, 3))
        value = rnd.choice([str(rnd.randint(1, 99)), f"₪ {rnd.randint(10, 999)}", f"$ {rnd.randint(10, 999)}",
                            f"{rnd.randint(1, 9)}", "€"])
        vs = value.split()
        if he:
            cv.words(words, 0, y, f, INK[0], rtl=True, right=R)
            cv.words(vs, L, y, f, INK[0], key=set(range(len(vs))))
        else:
            cv.words(words, L, y, f, INK[0])
            cv.words(vs, 0, y, f, INK[0], right=R, key=set(range(len(vs))))
        y += int(size * 1.6)
    y += size
    for _ in range(rnd.randint(2, 4)):              # a paragraph, in grey or colour now and then
        ink = rnd.choice(INK)
        words = _say(page.lang, rnd, rnd.randint(6, 10))
        if he:
            cv.words(words, 0, y, f, ink, rtl=True, right=R)
        else:
            cv.words(words, L, y, f, ink)
        y += int(size * 1.5)
    pn = f"- {rnd.randint(1, 30)} -"
    pw = f.getlength(pn)
    cv.words(pn.split(), (W - pw) / 2, 3300, f, INK[1], key={1})
    return cv


KINDS = {"phone": _phone_list, "tabs": _tab_bar, "document": _document}


def make(seed: int) -> tuple[Page, object]:
    rnd = random.Random(seed)
    kind = ("phone", "phone", "tabs", "document", "document")[seed % 5]
    page = Page(seed, kind, rnd.choice(("en", "he")), 3.0)
    cv = KINDS[kind](page, rnd)
    im = cv.im
    if rnd.random() < 0.3:                          # a photo of a screen or a scan: soft and a little noisy
        from PIL import ImageFilter
        im = im.filter(ImageFilter.GaussianBlur(rnd.uniform(0.4, 1.2)))
    return page, im


# ------------------------------------------------------------------ scoring

def _norm(t: str) -> str:
    return re.sub(r"[^\w₪$€•]", "", t).lower()


def _inside(box, of, share=0.5) -> bool:
    x0, y0, x1, y1 = box
    a0, b0, a1, b1 = of
    w = max(0, min(x1, a1) - max(x0, a0)) * max(0, min(y1, b1) - max(y0, b0))
    return w >= share * max(1, (x1 - x0) * (y1 - y0))


def score(page: Page, kept: list, found: list) -> dict:
    """kept and found: the reader's words after and before the filter."""
    def match(ws):
        hit = set()
        for k, (text, box) in enumerate(page.words):
            if any(_norm(w.text) and (_norm(w.text) in _norm(text) or _norm(text) in _norm(w.text))
                   and _inside(w.box, (box[0] - 6, box[1] - 10, box[2] + 6, box[3] + 10), 0.4) for w in ws):
                hit.add(k)
        return hit
    seen, held = match(found), match(kept)
    on_icon = sum(1 for w in kept if any(_inside(w.box, b, 0.5) for b in page.icons)
                  and not any(_inside(w.box, bx, 0.3) for _, bx in page.words))
    return {"found": len(seen), "kept": len(held & seen), "key_found": len(seen & page.key),
            "key_kept": len(held & seen & page.key), "icons": on_icon,
            "lost": [page.words[k][0] for k in sorted(seen - held)]}


def _one(seed: int) -> dict:
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    import numpy as np

    from assistant.features.translate.formats import scan
    store = os.path.join(_checkpoints(), "scan_bench")
    os.makedirs(store, exist_ok=True)
    page, im = make(seed)
    langs = ("heb", "eng") if page.lang == "he" else ("eng", "heb")
    path = os.path.join(store, f"{seed}.pkl")
    if os.path.exists(path):
        with open(path, "rb") as fh:
            words = pickle.load(fh)
    else:
        words, _ = scan._read(np.array(im), langs, page.scale)
        with open(path, "wb") as fh:
            pickle.dump(words, fh)
    out = {"seed": seed, "kind": page.kind, "lang": page.lang}
    real_narrow, real_icons = scan._narrow, scan._without_icons
    for arm in ("before", "after"):
        if arm == "before":
            scan._narrow, scan._without_icons = (lambda w: None), (lambda ws: ws)
        else:
            scan._narrow, scan._without_icons = real_narrow, real_icons
        kept, _ = scan._believed(copy.deepcopy(words), page.scale)
        out[arm] = score(page, kept, words)
    scan._narrow, scan._without_icons = real_narrow, real_icons
    return out


def _sum(rows: list[dict], arm: str) -> dict:
    t = {k: sum(r[arm][k] for r in rows) for k in ("found", "kept", "key_found", "key_kept", "icons")}
    return {"kept": t["kept"] / max(1, t["found"]), "key": t["key_kept"] / max(1, t["key_found"]),
            "icons": t["icons"], "n_words": t["found"], "n_key": t["key_found"]}


def main(argv=None) -> int:
    from multiprocessing import Pool
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=600)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--show", type=int, default=12, help="TRAIN words lost by the new rules, to read")
    a = ap.parse_args(argv)
    with Pool(a.jobs) as pool:
        rows = []
        for k, r in enumerate(pool.imap_unordered(_one, range(a.pages)), 1):
            rows.append(r)
            if k % 50 == 0:
                print(f"  {k}/{a.pages}", flush=True)
    half = a.pages // 2
    for split, part in (("TRAIN", [r for r in rows if r["seed"] < half]), ("TEST", [r for r in rows if r["seed"] >= half])):
        print(f"\n{split} ({len(part)} pages)")
        for kind in ("phone", "tabs", "document", "all"):
            sel = [r for r in part if kind == "all" or r["kind"] == kind]
            b, f = _sum(sel, "before"), _sum(sel, "after")
            print(f"  {kind:9s} words kept {b['kept']:.4f} -> {f['kept']:.4f}  key kept {b['key']:.4f} -> {f['key']:.4f}"
                  f"  icons as words {b['icons']} -> {f['icons']}  (words {b['n_words']}, key {b['n_key']})")
    lost = [(r["seed"], w) for r in rows if r["seed"] < half
            for w in r["after"]["lost"] if w not in r["before"]["lost"]]
    print(f"\nTRAIN words the new rules dropped ({len(lost)}):", lost[:a.show])
    with open(os.path.join(_checkpoints(), "scan_bench", "rows.json"), "w") as fh:
        json.dump(rows, fh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
