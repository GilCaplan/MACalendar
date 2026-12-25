"""The Translate chain: detect -> extract -> translate -> check -> rebuild.

Only `translate` is a model; every other step is deterministic. A segment
that fails its checks is retried ONCE with the problem named; if it still
fails it is repaired deterministically where that is safe (spans dropped,
atoms kept) or the source text is kept — and either way it is REPORTED, so
nothing wrong goes back into the document silently.
"""
from __future__ import annotations

import dataclasses
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.features.translate import checks, languages, leftovers, markup, signatures
from assistant.features.translate.detect import detect_format
from assistant.features.translate.errors import TranslateError  # noqa: F401 — re-exported
from assistant.features.translate.formats import open_document
from assistant.features.translate.languages import dates
from assistant.features.translate.lists import split_leader, split_letter
from assistant.features.translate.style import ORIGINAL, Style
from assistant.features.translate.terms.lists import Lists
from assistant.features.translate.terms.settle import Terms, settle
from assistant.features.translate.trail import Steps, plural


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
    terms: list[dict] = field(default_factory=list)    # what each abbreviation was taken to mean
    steps: list[dict] = field(default_factory=list)    # what the chain did, step by step (trail.py)
    trails: list[dict] = field(default_factory=list)   # per unique segment, beside `pairs`: how it got its translation


FLOWING = ("docx",)               # text that flows onto the next page as it grows
SMALLER = (0.95, 0.9, 0.85, 0.8)  # the steps tried, never below 80%


def _keep_pages(data: bytes, out: bytes, fmt: str, pages: Callable[[bytes, str], int],
                again: Callable[[float], bytes]) -> tuple[bytes, str]:
    """A translation is often longer than its source, and in a flowing document
    that pushes text onto a page the original did not have. Count the pages of
    both (rendered, not estimated) and, while the translation has more, rebuild
    it a step smaller. Only when the size is "match the original": a size the
    user chose is theirs. A page count that cannot be made leaves it as it was."""
    try:
        want, got = pages(data, fmt), pages(out, fmt)
        if got <= want:
            return out, ""
        for k in SMALLER:
            tried = again(k)
            got = pages(tried, fmt)
            out = tried
            if got <= want:
                return out, (f"set {round((1 - k) * 100)}% smaller to keep it on "
                             f"{plural(want, 'page')}, like the original")
        return out, (f"set 20% smaller, and still {plural(got, 'page')} "
                     f"where the original has {want}")
    except Exception:                                   # a measure, never a reason to fail
        return out, ""


def _fresh(doc, data: bytes, fmt: str):
    """The document opened again: a rebuild writes into the one it was given."""
    again = open_document(fmt, data)
    again.eye = getattr(doc, "eye", None)
    return again


def translate_document(data: bytes, translator, src: str | None = None, tgt: str | None = None,
                       batch: int = 12, progress: Callable[[int, int], None] | None = None,
                       overrides: dict[str, str] | None = None, fmt: str | None = None,
                       style: Style = ORIGINAL, among: tuple[str, ...] = languages.DEFAULT,
                       reading: Callable[[int, int], None] | None = None,
                       lists: Lists | None = None, meant: dict[str, str] | None = None,
                       steps: Callable[[list[dict]], None] | None = None,
                       pages: Callable[[bytes, str], int] | None = None,
                       places: dict[str, str] | None = None) -> Result:
    """`overrides` maps a source segment to the translation the USER wrote for
    it: used as is, never sent to the model, never second-guessed by a check. `style`
    is how the result looks: the fonts and the text size. `among` are the
    languages the document may be in, when `src` does not say. `reading` is told which scanned page is being read. `lists` are the word
    lists, and `meant` what the user said an abbreviation stands for here. `steps` is
    told the chain's steps each time one starts or ends. `places`: where the user
    put a sentence on the page ("L", "C", "R"), for a document drawn as pages."""
    overrides = overrides or {}
    log = Steps(steps)
    fmt = fmt or detect_format(data)
    among = tuple(dict.fromkeys((*among, *(c for c in (src, tgt) if c))))
    log.start("read", fmt.upper())
    doc = open_document(fmt, data, among, reading)
    segs = doc.segments
    log.done("read", f"{fmt.upper()}, {plural(len(segs), 'passage')}")
    log.start("language")
    text = " ".join(markup.plain(s) for s in segs)
    seen = languages.identify(text, among)
    if not src and tgt and seen == tgt:
        # only the target was named and the text is already in it (QA C20)
        raise TranslateError(f"This is already in {languages.name(tgt)}. Choose the other direction.")
    guessed = not src
    src = src or seen or (languages.partner(tgt, among) if tgt else among[0])
    tgt = tgt or languages.partner(src, among)
    log.done("language", f"{languages.name(src)} → {languages.name(tgt)}" + (" (recognised)" if guessed else ""))

    log.start("keep")
    unique = list(dict.fromkeys(segs))               # the same line twice is translated once
    done: dict[str, str] = {s: overrides[s] for s in unique if s in overrides}
    for s in unique:
        # already in the target language (a bilingual form's other half): kept
        # as it is, never sent to the model (QA S6)
        if s not in done and len(re.findall(r"[^\W\d_]", markup.plain(s))) >= 3 \
                and languages.surely(markup.plain(s), tgt, (src, tgt)):
            done[s] = s
    todo = [s for s in unique if s not in done]
    trail: dict[str, dict] = {s: {"how": "yours"} if s in overrides else {"how": "already"} for s in done}
    mine, kept = sum(s in overrides for s in done), sum(s not in overrides for s in done)
    why = [w for w in (plural(mine, "your correction") if mine else "",
                       f"{plural(kept, 'passage')} already in {languages.name(tgt)}" if kept else "") if w]
    (log.done if why else log.skip)("keep", ", ".join(why) or "nothing")
    here = sum(len(markup.plain(s)) for s in unique)
    both = guessed and sum(len(s) for s in done if done[s] == s) > here * 0.3      # nobody said which way
    if unique and not todo and not overrides and src != tgt:
        # every line was already in the target language: handing the file back
        # unchanged as "done" would say it had been translated
        raise TranslateError(f"This is already in {languages.name(tgt)}. Choose the other direction.")
    # What the language's own rules can settle is settled here (a Hebrew year in
    # letters becomes digits), and the checks then hold the model to it. A list
    # letter is mapped by table; the rest goes without it.
    asked = {s: languages.get(src).prepare(s) for s in todo}
    letter = {s: split_letter(asked[s], tgt) for s in todo}
    leader = {}                                        # a form line's dot leader, put back after
    for s in todo:
        core, leader[s] = split_leader(letter[s][1])
        letter[s] = (letter[s][0], core)
    if hasattr(translator, "use_names"):          # before any answer is looked up: it is in the key
        translator.use_names(style.names)
    if hasattr(translator, "use_document"):
        translator.use_document([letter[s][1] if s in letter else s for s in segs])

    terms = Terms(src, tgt)
    plain = [markup.plain(asked.get(s, s)) for s in segs]     # what the questions about the whole read
    if hasattr(translator, "use_terms") and getattr(translator, "ask", None) and src != tgt:
        log.start("terms")
        terms = settle(plain, src, tgt, lists or Lists(), translator.ask, meant)
        found = terms.dump()
        log.done("terms", (f"{plural(len(found), 'found')}, {sum(t['told'] for t in found):,} explained"
                           if found else "none found"))
    else:
        log.skip("terms", "not needed")
    def told(item: str) -> str:
        """What a passage is told: the meanings of the abbreviations in it."""
        return terms.told(markup.plain(item))
    if hasattr(translator, "use_terms"):
        translator.use_terms(told)
    for s in todo:
        trail[s] = {"how": "model"}
        if markup.plain(asked[s]) != markup.plain(s):
            trail[s]["prepared"] = markup.plain(asked[s])
        if letter[s][0]:
            trail[s]["letter"] = letter[s][0].strip()
        meaning = told(letter[s][1]) if letter[s][1] else ""
        if meaning:
            trail[s]["told"] = meaning

    def ask(chunk: list[str], notes: list[str] | None = None) -> list[str]:
        send = [(s, letter[s][1]) for s in chunk if letter[s][1]]
        by = {s: n for s, n in zip(chunk, notes)} if notes else {}
        got = translator.translate([c for _, c in send], src, tgt,
                                   [by[s] for s, _ in send] if notes else None) if send else []
        ans = {}
        for (s, c), t in zip(send, got):
            raw = markup.tidy(c, t or "", src)
            ans[s] = dates.settle(raw, languages.get(src), languages.get(tgt))
            if ans[s] != raw:
                said[s] = markup.plain(raw)
        return [letter[s][0] + ans[s] + leader[s] if ans.get(s) else (letter[s][0] if not letter[s][1] else "")
                for s in chunk]

    said: dict[str, str] = {}                        # what the model wrote, where code then fixed a date or sum
    log.start("translate", plural(len(todo), "passage"))
    for b in range(0, len(todo), batch):
        chunk = todo[b:b + batch]
        for s, t in zip(chunk, ask(chunk)):
            done[s] = t
        if progress:
            progress(min(b + batch, len(todo)), len(todo))
    remembered = getattr(translator, "remembered", set())
    saved = sum(bool(letter[s][1]) and letter[s][1] in remembered for s in todo)
    if todo:
        log.done("translate", plural(len(todo), "passage") + (
            f", {saved:,} already done before (saved)" if saved else "") + (
            f", {len(said):,} with a date or sum set right by code" if said else ""))
    else:
        log.skip("translate", "nothing to translate")
    for s in todo:
        trail[s]["first"] = markup.plain(done[s])
        if s in said:
            trail[s]["model_wrote"] = said.pop(s)
        if letter[s][1] and letter[s][1] in remembered:
            trail[s]["remembered"] = True

    # check, retry once with the complaint, then repair or keep-and-report
    log.start("check")
    left = {s: checks.problems(asked[s], done[s], tgt, src) for s in todo}     # what each still has
    bad = {s: p for s, p in left.items() if p}
    for s, p in bad.items():
        trail[s]["problems"] = p
    log.done("check", f"{len(todo) - len(bad):,} of {len(todo):,} passed" if todo else "nothing to check")
    if bad:
        log.start("retry", plural(len(bad), "passage"))
        retry = list(bad)
        better = 0
        for b in range(0, len(retry), batch):
            chunk = retry[b:b + batch]
            again = ask(chunk, [",".join(bad[s]) for s in chunk])
            for s, t in zip(chunk, again):
                still = checks.problems(asked[s], t, tgt, src) if t else ["empty"]
                trail[s].update(retry=markup.plain(t), retry_problems=still)
                if t and len(still) < len(bad[s]):
                    done[s], left[s] = t, still
                    trail[s]["used"] = "retry"
                    better += 1
                if s in said:
                    trail[s]["retry_model_wrote"] = said.pop(s)
        log.done("retry", f"{better:,} of {len(bad):,} better the second time")
    else:
        log.skip("retry", "nothing failed")
    flagged = []
    for s in todo:
        # a soft problem bought a second try and is not reported: what the model
        # still keeps after being told is most likely a name or a title
        probs = [p for p in left[s] if p not in checks.SOFT]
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
        trail[s].update(fix=fix, left=probs)

    doc.eye = getattr(translator, "eye", None)
    if places and hasattr(doc, "places"):
        doc.places = {i: places[s] for i, s in enumerate(segs) if s in places}
    log.start("rebuild", fmt.upper())
    out = doc.rebuild([done[s] for s in segs], tgt, style, src)
    smaller = ""
    if pages and fmt in FLOWING and style.size == 1:
        out, smaller = _keep_pages(data, out, fmt, pages,
                                   lambda k: _fresh(doc, data, fmt).rebuild(
                                       [done[s] for s in segs], tgt, dataclasses.replace(style, size=k), src))
    log.done("rebuild", fmt.upper() + (f", {smaller}" if smaller else ""))
    log.start("verify")
    notes = doc.verify(out, tgt) if hasattr(doc, "verify") else []
    try:
        over = leftovers.note(leftovers.find(out, fmt, src, tgt, list(done.values())), src)
    except Exception as e:  # noqa: BLE001 - the file is finished: a look at it that fails must not lose it
        logging.getLogger(__name__).warning("could not look for words left over: %s", type(e).__name__)
        over = ""
    notes += [over] if over else []
    log.done("verify", plural(len(notes), "note") if notes else "all good")
    if smaller:
        notes.append(smaller)
    if both:
        notes.insert(0, f"much of this was already in {languages.name(tgt)} and was left as it is; "
                        f"to translate it into {languages.name(src)}, choose that direction")
    if style.signatures == "remove" and fmt in ("docx", "pptx", "xlsx"):
        out, gone = signatures.clean_office(out, doc.eye)
        notes.append(signatures.removed(gone))
    # What ends up in the file is what a rerun must give back: store it, so the
    # cache never answers with a retry the checks had rejected (QA C16).
    if hasattr(translator, "put"):
        for s in todo:
            lead, core = letter[s]
            if core:                                   # cached as it was asked: without its letter or leader
                kept = done[s][len(lead):] if done[s].startswith(lead) else done[s]
                tail = leader[s]
                translator.put(core, src, tgt, kept[:-len(tail)] if tail and kept.endswith(tail) else kept)
    return Result(out, fmt, src, tgt, len(segs), len(unique), flagged, notes,
                  pairs=[(s, done[s]) for s in unique], ordered=[done[s] for s in segs],
                  terms=terms.dump(), steps=log.dump(), trails=[trail.get(s, {}) for s in unique])
