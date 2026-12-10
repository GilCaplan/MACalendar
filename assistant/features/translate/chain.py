"""The Translate chain: detect -> extract -> translate -> check -> rebuild.

Only `translate` is a model; every other step is deterministic. A segment
that fails its checks is retried ONCE with the problem named; if it still
fails it is repaired deterministically where that is safe (spans dropped,
atoms kept) or the source text is kept — and either way it is REPORTED, so
nothing wrong goes back into the document silently.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.features.translate import checks, markup
from assistant.features.translate.detect import detect_format, detect_language
from assistant.features.translate.formats import open_document

OTHER = {"en": "he", "he": "en"}


@dataclass
class Result:
    data: bytes
    fmt: str
    src: str
    tgt: str
    segments: int
    unique: int
    flagged: list[dict] = field(default_factory=list)   # {"i", "source", "target", "problems", "fix"}
    notes: list[str] = field(default_factory=list)      # what the output check found (pdf: fit, leftovers)


def translate_document(data: bytes, translator, src: str | None = None, tgt: str | None = None,
                       batch: int = 12, progress: Callable[[int, int], None] | None = None) -> Result:
    fmt = detect_format(data)
    doc = open_document(fmt, data)
    segs = doc.segments
    src = src or detect_language(" ".join(markup.plain(s) for s in segs)) or "en"
    tgt = tgt or OTHER[src]

    unique = list(dict.fromkeys(segs))               # the same line twice is translated once
    done: dict[str, str] = {}
    for b in range(0, len(unique), batch):
        chunk = unique[b:b + batch]
        for s, t in zip(chunk, translator.translate(chunk, src, tgt)):
            done[s] = t
        if progress:
            progress(min(b + batch, len(unique)), len(unique))

    # check, retry once with the complaint, then repair or keep-and-report
    bad = {s: checks.problems(s, done[s], tgt) for s in unique}
    bad = {s: p for s, p in bad.items() if p}
    if bad:
        retry = list(bad)
        for b in range(0, len(retry), batch):
            chunk = retry[b:b + batch]
            again = translator.translate(chunk, src, tgt, [",".join(bad[s]) for s in chunk])
            for s, t in zip(chunk, again):
                if t and len(checks.problems(s, t, tgt)) < len(bad[s]):
                    done[s] = t
    flagged = []
    for s in unique:
        probs = checks.problems(s, done[s], tgt)
        if not probs:
            continue
        fix = "kept"
        if probs == ["marks"] or ("marks" in probs and "empty" not in probs):
            done[s] = markup.strip_to_atoms(done[s])      # words kept in base look; atoms re-added at rebuild
            fix = "formatting dropped"
        if "empty" in probs:
            done[s] = s
            fix = "source kept"
        flagged.append({"i": segs.index(s), "source": markup.plain(s),
                        "target": markup.plain(done[s]), "problems": probs, "fix": fix})

    out = doc.rebuild([done[s] for s in segs], tgt)
    notes = doc.verify(out, tgt) if hasattr(doc, "verify") else []
    return Result(out, fmt, src, tgt, len(segs), len(unique), flagged, notes)
