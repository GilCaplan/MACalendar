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
    GET /library/<lang>/<work>      one work's text in one language, as the file is
"""
from __future__ import annotations

import re

from assistant.playground import reading

#: a search answers at most this many works; a phone lists, it does not mirror
LIMIT = 40
#: no single work is sent larger than this (the biggest real ones are a few MB)
MAX_BYTES = 30 * 1024 * 1024


def search(root, q: str, limit: int = LIMIT) -> list[dict]:
    words = [w for w in re.split(r"\s+", q.lower().strip()) if w][:8]
    langs = sorted(p.name for p in root.iterdir() if p.is_dir() and re.fullmatch(r"[a-z]{2,8}", p.name))
    by_lang = {lang: reading._works(root, lang) for lang in langs}
    names = sorted({n for works in by_lang.values() for n in works})
    hits = []
    for name in names:
        first = next(by_lang[lang][name] for lang in langs if name in by_lang[lang])
        where = " / ".join(first.relative_to(root).parts[1:-1])
        if words and not all(w in f"{name} {where}".lower() for w in words):
            continue
        # the work itself before what is written on it: every word in its own
        # name first, then the shorter name (a commentary's name holds the work's)
        hits.append(((not all(w in name.lower() for w in words), len(name), name), name, where, first))
    out = []
    for _rank, name, where, _f in sorted(hits)[:limit]:
        have = [lang for lang in langs if name in by_lang[lang]]
        out.append({"name": name, "where": where, "languages": have,
                    "bytes": sum(by_lang[lang][name].stat().st_size for lang in have)})
    return out
