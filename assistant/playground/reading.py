"""Texts a tab reads one section a day (T15's machinery): a `text_pair` with
source "corpus" names a WORK and two LANGUAGES; this finds the work's file in
each language under the corpus folder the config names, and hands back the
day's section, passage by passage, side by side.

Nothing about what is read is in this repository: the folder comes from the
config at run time (`playground.reading_corpus`, under `jude.path` when
relative), the work's name from the person's own tab description, and no text
is copied into another store: it is read from the file each time (cached in
memory by the file's modification time). A work is found by comparing names,
never by joining a path from a description, and only inside the folder.

The layout: `<folder>/<language>/<any group>/<work>.md`, one passage a line,
`[<work> <section>:<n>] text`.
"""
from __future__ import annotations

import datetime
import pathlib
import re
import threading

#: `[<work> <section>:<n>] text`, or `[<work> <n>] text` for a work numbered
#: by passage alone (each passage is then its own section)
_LINE = re.compile(r"^\[(?P<ref>.+?) (?P<section>\d+)(?::(?P<n>[\d:]+))?\]\s?(?P<text>.*)$")


def label(section: str, numbering: str = "chapter") -> str:
    """A section as a reader names it: a chapter by its number; a Talmud
    tractate's sections are amudim counted from the first page (3 is 2a)."""
    if numbering == "daf" and section.isdigit():
        k = int(section)
        return f"{(k + 1) // 2}{'a' if k % 2 else 'b'}"
    return section
_lock = threading.Lock()
_cache: dict = {}


def corpus_root(config=None) -> pathlib.Path | None:
    """The corpus folder the config names, or None when none is set or it is missing."""
    if config is None:
        from assistant.config import load_config
        try:
            config = load_config()
        except Exception:                      # noqa: BLE001 - no config, no corpus
            return None
    folder = str(getattr(getattr(config, "playground", None), "reading_corpus", "") or "").strip()
    if not folder:
        return None
    p = pathlib.Path(folder).expanduser()
    if not p.is_absolute():
        base = str(getattr(getattr(config, "jude", None), "path", "") or "").strip()
        if not base:
            return None
        p = pathlib.Path(base).expanduser() / p
    return p if p.is_dir() else None


#: (root, language) -> (when indexed, {work name: file}); a whole library is
#: thousands of files, so the walk is done once in a while, not per read
_index: dict = {}
INDEX_SECONDS = 600


def _works(root: pathlib.Path, language: str) -> dict[str, pathlib.Path]:
    import time
    key = (str(root), language)
    with _lock:
        hit = _index.get(key)
        if hit and time.monotonic() - hit[0] < INDEX_SECONDS:
            return hit[1]
    real = root.resolve()
    names: dict[str, pathlib.Path] = {}
    for f in sorted((root / language).rglob("*.md")):
        if f.stem not in names and real in f.resolve().parents:
            names[f.stem] = f
    with _lock:
        _index[key] = (time.monotonic(), names)
    return names


def find(root: pathlib.Path, language: str, work: str) -> pathlib.Path | None:
    """The work's file in one language, at any depth under that language's
    folder (a library groups by collection, then book, then section): a NAME
    comparison over the files found there, so nothing in a description
    becomes a path, and only files inside the folder count."""
    lang = root / language
    if not re.fullmatch(r"[a-z]{2,8}", language) or not lang.is_dir():
        return None
    return _works(root, language).get(work)


def sections(path: pathlib.Path) -> list[tuple[str, list[tuple[str, str]]]]:
    """[(section, [(passage number, text)])] in the file's order."""
    key = (str(path), path.stat().st_mtime_ns)
    with _lock:
        if key in _cache:
            return _cache[key]
    out: list = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = _LINE.match(line.rstrip("\n"))
            if not m:
                continue
            if not out or out[-1][0] != m["section"]:
                out.append((m["section"], []))
            out[-1][1].append((m["n"] or "1", m["text"]))
    with _lock:
        _cache.clear() if len(_cache) > 8 else None
        _cache[key] = out
    return out


def plan_parts(b) -> list[tuple[str, str, str]]:
    """The reading's plan as (work, first, last): its `parts` when the reader
    built one, else the older shape (`work` from `begin`, then each of `then`
    whole)."""
    parts = getattr(b, "parts", None) or []
    if parts:
        return [(p.work, p.first, p.last) for p in parts]
    return [(b.work, str(getattr(b, "begin", "") or "").strip(), ""),
            *((w, "", "") for w in getattr(b, "then", []) or [])]


def span(secs: list, first: str, last: str, numbering: str = "chapter") -> tuple[int, int, str]:
    """(from, to) indexes of `first`..`last` in a work's sections, as a reader
    names them; the third is the name that is not there ("" when both are)."""
    def at(name):
        return next((i for i, (sec, _) in enumerate(secs) if name in (sec, label(sec, numbering))), -1)
    lo = at(first) if first else 0
    if lo < 0:
        return 0, -1, first
    hi = at(last) if last else len(secs) - 1
    if hi < 0:
        return 0, -1, last
    return lo, max(lo, hi), ""


def reading_day(now: datetime.datetime, turnover: int) -> datetime.date:
    """The day a reading belongs to: it turns over at `turnover` o'clock, not midnight."""
    return (now - datetime.timedelta(hours=turnover)).date()


def today(root: pathlib.Path | None, b, days_done: int, now: datetime.datetime | None = None,
          on: datetime.date | None = None) -> dict:
    """What a corpus text_pair shows today: its passages, each {id, data:
    {left: text, right: text}}, the section(s) as a heading, and where it is.
    `days_done` is how many days are marked done (the `wait` setting moves on
    only by those; `move_on`, the default, by the date)."""
    if root is None:
        return {"items": [], "total": 0, "index": 0, "finished": False,
                "heading": "No texts folder is set on this computer."}
    # one reading across the plan's parts, in order: (work, section, passages)
    numbering = getattr(b, "numbering", "chapter")
    ls, rs = [], {}
    for work, first, last in plan_parts(b):
        left, right = find(root, b.left, work), find(root, b.right, work)
        if left is None or right is None:
            return {"items": [], "total": 0, "index": 0, "finished": False,
                    "heading": f"{work} is not in the texts folder in both languages."}
        secs = sections(left)
        lo, hi, bad = span(secs, first, last, numbering)
        if bad:
            return {"items": [], "total": 0, "index": 0, "finished": False,
                    "heading": f"{bad} is not a {'daf' if numbering == 'daf' else 'chapter'} of {work}."}
        ls += [(work, sec, passages) for sec, passages in secs[lo:hi + 1]]
        rs[work] = dict(sections(right))
    offset = 0
    now = now or datetime.datetime.now()
    # `on`: another day's reading (a day missed, read later from the marks)
    the_day = on or reading_day(now, b.turnover)
    if b.on_missed == "wait" and on is None:
        day = days_done
    else:
        start = datetime.date.fromisoformat(b.start) if b.start else the_day
        day = (the_day - start).days
        if day < 0:                                    # before the reading begins
            return {"items": [], "total": len(ls), "index": 0, "finished": False, "before_start": True,
                    "heading": f"Starts {start.strftime('%A %d %B')}."}
    first = offset + day * b.per_day
    if first >= len(ls):
        return {"items": [], "total": len(ls), "index": len(ls), "finished": True,
                "heading": f"Finished: all {len(ls)} read."}
    todays = ls[first:first + b.per_day]
    several = len(rs) > 1
    items = []
    for work, sec, passages in todays:
        other = dict(rs[work].get(sec, []))
        pid = f"{work}|{sec}" if several else sec
        items += [{"id": f"{pid}:{n}", "data": {b.left: text, b.right: other.get(n, "")}} for n, text in passages]
    first_w, first_s = todays[0][0], todays[0][1]
    last_w, last_s = todays[-1][0], todays[-1][1]
    fl, ll = label(first_s, numbering), label(last_s, numbering)
    where = f"{first_w} {fl}" if several else fl
    if (last_w, last_s) != (first_w, first_s):
        where += "–" + (f"{ll}" if last_w == first_w else f"{last_w} {ll}")
    return {"items": items, "total": len(ls), "index": first, "finished": False,
            "heading": f"{where} ({first + 1} of {len(ls)})" if several else f"{where} of {len(ls)}"}
