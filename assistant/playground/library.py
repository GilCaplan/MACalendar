"""The texts folder, a book at a time (Gil, 2026-12-02: "store on pc and
pull what i need from the phone"). The whole library stays on the hub; a
phone searches it and keeps only the works it asked for, so a daily reading
draws on a train without the phone holding thousands of files.

Two reads, both by NAME (`reading._works`, the same index a reading uses):
nothing a client sends becomes a path, and only files inside the folder the
config names are ever opened.

The routes are in `routes.py` (the API reference reads routes from there):

    GET /library?q=<words>          works whose name (or the folders they sit in)
                                    holds every word: name, languages, bytes, where
    GET /library/browse?path=a/b    one level of the folders: its folders (with how
                                    many works under each) and the works in it
    GET /library/<lang>/<work>      one work's text in one language, as the file is

Hebrew names come from `titles.json` beside the language folders, when it is
there ({"works": {name: Hebrew}, "folders": {name: Hebrew}}): a search matches
them too, and every answer carries `he`.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata

from assistant.playground import library_order, reading

_lock = threading.Lock()
_titles: dict = {}

#: a search answers at most this many works; a phone lists, it does not mirror
LIMIT = 40
#: no single work is sent larger than this (the biggest real ones are a few MB)
MAX_BYTES = 30 * 1024 * 1024


def titles(root) -> tuple[dict, dict]:
    """(work -> Hebrew name, folder -> Hebrew name), from titles.json, read
    again only when the file changes; empty when it is missing or unreadable."""
    f = root / "titles.json"
    try:
        stamp = f.stat().st_mtime_ns
    except OSError:
        return {}, {}
    with _lock:
        hit = _titles.get(str(f))
        if hit and hit[0] == stamp:
            return hit[1], hit[2]
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        works = {str(k): str(v) for k, v in (data.get("works") or {}).items()}
        folders = {str(k): str(v) for k, v in (data.get("folders") or {}).items()}
    except (OSError, ValueError, AttributeError):
        works, folders = {}, {}
    with _lock:
        _titles[str(f)] = (stamp, works, folders)
    return works, folders


def _plain(text: str) -> str:
    """Lower-cased, Hebrew vowel points and cantillation dropped, geresh and
    quote marks gone, so "שקלים" finds "שְׁקָלִים" and "רמבם" finds "רמב"ם"."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not (0x0591 <= ord(c) <= 0x05C7))
    return re.sub(r"[\"'״׳]", "", text)


def _langs(root) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.is_dir() and re.fullmatch(r"[a-z]{2,8}", p.name))


def _entry(root, name, by_lang, langs, he_works) -> dict:
    have = [lang for lang in langs if name in by_lang[lang]]
    first = by_lang[have[0]][name]
    return {"name": name, "he": he_works.get(name, ""),
            "where": " / ".join(first.relative_to(root).parts[1:-1]), "languages": have,
            "bytes": sum(by_lang[lang][name].stat().st_size for lang in have)}


def search(root, q: str, limit: int = LIMIT) -> list[dict]:
    words = [_plain(w) for w in re.split(r"\s+", q.strip()) if w][:8]
    langs = _langs(root)
    by_lang = {lang: reading._works(root, lang) for lang in langs}
    he_works, he_folders = titles(root)
    names = sorted({n for works in by_lang.values() for n in works})
    hits = []
    for name in names:
        first = next(by_lang[lang][name] for lang in langs if name in by_lang[lang])
        parts = first.relative_to(root).parts[1:-1]
        own = _plain(f"{name} {he_works.get(name, '')}")
        hay = own + " " + _plain(" ".join(parts) + " " + " ".join(he_folders.get(p, "") for p in parts))
        if words and not all(w in hay for w in words):
            continue
        # the work itself before what is written on it: every word in its own
        # name first, then the shorter name (a commentary's name holds the work's)
        hits.append(((not all(w in own for w in words), len(name), name), name))
    return [_entry(root, name, by_lang, langs, he_works) for _rank, name in sorted(hits)[:limit]]


def browse(root, path: str) -> dict | None:
    """One level of the library: the folders in it (each with its Hebrew name
    and how many works are under it) and the works directly in it. `path` is
    matched NAME by NAME against the folders that exist, never joined; None
    when no language has it."""
    parts = [p for p in str(path or "").split("/") if p][:12]
    langs = _langs(root)
    he_works, he_folders = titles(root)
    here = []
    for lang in langs:
        cur = root / lang
        for part in parts:
            nxt = next((d for d in cur.iterdir() if d.is_dir() and d.name == part), None) if cur.is_dir() else None
            if nxt is None:
                cur = None
                break
            cur = nxt
        if cur is not None:
            here.append(cur)
    if not here:
        return None
    folders: dict[str, int] = {}
    names: set[str] = set()
    for d in here:
        for child in d.iterdir():
            if child.is_dir():
                folders[child.name] = max(folders.get(child.name, 0), sum(1 for _ in child.rglob("*.md")))
            elif child.suffix == ".md":
                names.add(child.stem)
    by_lang = {lang: reading._works(root, lang) for lang in langs}
    return {"path": "/".join(parts),
            "he_path": " / ".join(he_folders.get(p, p) for p in parts),
            # in Sefaria's order, not A to Z (library_order)
            "folders": [{"name": n, "he": he_folders.get(n, ""), "works": c}
                        for n, c in sorted(folders.items(), key=lambda x: library_order.key(x[0]))],
            "works": [_entry(root, n, by_lang, langs, he_works) for n in sorted(names, key=library_order.key)
                      if any(n in by_lang[lang] for lang in langs)]}
