"""The Translate chain: detect -> extract -> translate -> check -> rebuild.

Only `translate` is a model; every other step is deterministic. A segment
that fails its checks is retried ONCE with the problem named; if it still
fails it is repaired deterministically where that is safe (spans dropped,
atoms kept) or the source text is kept — and either way it is REPORTED, so
nothing wrong goes back into the document silently.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.features.translate import checks, markup
from assistant.features.translate.detect import detect_format, detect_language
from assistant.features.translate.errors import TranslateError  # noqa: F401 — re-exported
from assistant.features.translate.formats import open_document
from assistant.features.translate.lists import split_letter
from assistant.features.translate.style import ORIGINAL, Style
from assistant.features.translate.years import to_digits

OTHER = {"en": "he", "he": "en"}
LANG_NAME = {"en": "English", "he": "Hebrew"}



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
    pairs: list[tuple[str, str]] = field(default_factory=list)   # (source, translation) per unique segment
    ordered: list[str] = field(default_factory=list)   # every segment's translation, document order


def translate_document(data: bytes, translator, src: str | None = None, tgt: str | None = None,
                       batch: int = 12, progress: Callable[[int, int], None] | None = None,
                       overrides: dict[str, str] | None = None, fmt: str | None = None,
                       style: Style = ORIGINAL) -> Result:
    """`overrides` maps a source segment to the translation the USER wrote for
    it: used as is, never sent to the model, never second-guessed by a check. `style`
    is how the result looks: the fonts and the text size."""
    overrides = overrides or {}
    fmt = fmt or detect_format(data)
    doc = open_document(fmt, data)
    segs = doc.segments
    seen = detect_language(" ".join(markup.plain(s) for s in segs))
    if not src and tgt and seen == tgt:
        # only the target was named and the text is already in it (QA C20)
        raise TranslateError(f"This is already in {LANG_NAME[tgt]}. Choose the other direction.")
    src = src or (OTHER[tgt] if tgt else seen) or "en"
    tgt = tgt or OTHER[src]

    unique = list(dict.fromkeys(segs))               # the same line twice is translated once
    done: dict[str, str] = {s: overrides[s] for s in unique if s in overrides}
    for s in unique:
        # already in the target language (a bilingual form's other half): kept
        # as it is, never sent to the model (QA S6)
        if s not in done and len(re.findall(r"[^\W\d_]", markup.plain(s))) >= 3 \
                and detect_language(markup.plain(s)) == tgt:
            done[s] = s
    todo = [s for s in unique if s not in done]
    if unique and not todo and not overrides and src != tgt:
        # every line was already in the target language: handing the file back
        # unchanged as "done" would say it had been translated
        raise TranslateError(f"This is already in {LANG_NAME[tgt]}. Choose the other direction.")
    # Years written in letters are worked out here, and the checks then hold the
    # model to them. A list letter is mapped by table; the rest goes without it.
    asked = {s: to_digits(s) if src == "he" else s for s in todo}
    letter = {s: split_letter(asked[s], tgt) for s in todo}
    if hasattr(translator, "use_document"):
        translator.use_document([letter[s][1] if s in letter else s for s in segs])

    def ask(chunk: list[str], notes: list[str] | None = None) -> list[str]:
        send = [(s, letter[s][1]) for s in chunk if letter[s][1]]
        by = {s: n for s, n in zip(chunk, notes)} if notes else {}
        got = translator.translate([c for _, c in send], src, tgt,
                                   [by[s] for s, _ in send] if notes else None) if send else []
        ans = {s: markup.tidy(c, t or "") for (s, c), t in zip(send, got)}
        return [letter[s][0] + ans[s] if ans.get(s) else (letter[s][0] if not letter[s][1] else "")
                for s in chunk]

    for b in range(0, len(todo), batch):
        chunk = todo[b:b + batch]
        for s, t in zip(chunk, ask(chunk)):
            done[s] = t
        if progress:
            progress(min(b + batch, len(todo)), len(todo))

    # check, retry once with the complaint, then repair or keep-and-report
    bad = {s: checks.problems(asked[s], done[s], tgt) for s in todo}
    bad = {s: p for s, p in bad.items() if p}
    if bad:
        retry = list(bad)
        for b in range(0, len(retry), batch):
            chunk = retry[b:b + batch]
            again = ask(chunk, [",".join(bad[s]) for s in chunk])
            for s, t in zip(chunk, again):
                if t and len(checks.problems(asked[s], t, tgt)) < len(bad[s]):
                    done[s] = t
    flagged = []
    for s in todo:
        probs = checks.problems(asked[s], done[s], tgt)
        if not probs:
            continue
        fix = "kept"
        if probs == ["marks"] or ("marks" in probs and not {"empty", "repeats"} & set(probs)):
            done[s] = markup.strip_to_atoms(done[s])      # words kept in base look; atoms re-added at rebuild
            fix = "formatting dropped"
        if "empty" in probs or "repeats" in probs:     # nonsense is worse than the original
            done[s] = s
            fix = "source kept"
        flagged.append({"i": segs.index(s), "source": markup.plain(s),
                        "target": markup.plain(done[s]), "problems": probs, "fix": fix})

    out = doc.rebuild([done[s] for s in segs], tgt, style)
    notes = doc.verify(out, tgt) if hasattr(doc, "verify") else []
    # What ends up in the file is what a rerun must give back: store it, so the
    # cache never answers with a retry the checks had rejected (QA C16).
    if hasattr(translator, "put"):
        for s in todo:
            lead, core = letter[s]
            if core:                                   # cached as it was asked: without its letter
                translator.put(core, src, tgt, done[s][len(lead):] if done[s].startswith(lead) else done[s])
    return Result(out, fmt, src, tgt, len(segs), len(unique), flagged, notes,
                  pairs=[(s, done[s]) for s in unique], ordered=[done[s] for s in segs])
