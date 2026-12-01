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

_LINE = re.compile(r"^\[(?P<ref>.+?) (?P<section>\d+):(?P<n>[\d:]+)\]\s?(?P<text>.*)$")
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


def find(root: pathlib.Path, language: str, work: str) -> pathlib.Path | None:
    """The work's file in one language: a NAME comparison over the files in
    that language's folder, so nothing in a description becomes a path."""
    lang = root / language
    if not re.fullmatch(r"[a-z]{2,8}", language) or not lang.is_dir():
        return None
    real = root.resolve()
    for f in sorted(lang.glob("*/*.md")) + sorted(lang.glob("*.md")):
        if f.stem == work and real in f.resolve().parents:
            return f
    return None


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
            out[-1][1].append((m["n"], m["text"]))
    with _lock:
        _cache.clear() if len(_cache) > 8 else None
        _cache[key] = out
    return out


def reading_day(now: datetime.datetime, turnover: int) -> datetime.date:
    """The day a reading belongs to: it turns over at `turnover` o'clock, not midnight."""
    return (now - datetime.timedelta(hours=turnover)).date()


def today(root: pathlib.Path | None, b, days_done: int, now: datetime.datetime | None = None) -> dict:
    """What a corpus text_pair shows today: its passages, each {id, data:
    {left: text, right: text}}, the section(s) as a heading, and where it is.
    `days_done` is how many days are marked done (the `wait` setting moves on
    only by those; `move_on`, the default, by the date)."""
    if root is None:
        return {"items": [], "total": 0, "index": 0, "finished": False,
                "heading": "No texts folder is set on this computer."}
    left, right = find(root, b.left, b.work), find(root, b.right, b.work)
    if left is None or right is None:
        return {"items": [], "total": 0, "index": 0, "finished": False,
                "heading": "This text is not in the texts folder in both languages."}
    ls, rs = sections(left), dict(sections(right))
    now = now or datetime.datetime.now()
    if b.on_missed == "wait":
        day = days_done
    else:
        start = datetime.date.fromisoformat(b.start) if b.start else reading_day(now, b.turnover)
        day = max(0, (reading_day(now, b.turnover) - start).days)
    first = day * b.per_day
    if first >= len(ls):
        return {"items": [], "total": len(ls), "index": len(ls), "finished": True,
                "heading": f"Finished: all {len(ls)} read."}
    todays = ls[first:first + b.per_day]
    items = []
    for sec, passages in todays:
        other = dict(rs.get(sec, []))
        items += [{"id": f"{sec}:{n}", "data": {b.left: text, b.right: other.get(n, "")}} for n, text in passages]
    names = [s for s, _ in todays]
    return {"items": items, "total": len(ls), "index": first, "finished": False,
            "heading": f"{names[0]}" + (f"–{names[-1]}" if len(names) > 1 else "") + f" of {len(ls)}"}
