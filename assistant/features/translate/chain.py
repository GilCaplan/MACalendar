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
from assistant.features.translate.formats import Document, open_document
from assistant.features.translate.languages import dates
from assistant.features.translate.lists import split_leader, split_letter
from assistant.features.translate.style import ORIGINAL, Style
from assistant.features.translate.terms.lists import Lists
from assistant.features.translate.terms.settle import Terms, settle
from assistant.features.translate.trail import Steps, plural
from assistant.features.translate.translators import Translator


def translate_document(data: bytes, translator: Translator, src: str | None = None, tgt: str | None = None,
                       **options) -> Result:
    """The whole translation, a step a line. What differs by language is asked of the
    `Language` (its file in `languages/`), what differs by file type of the `Document`
    (`formats/`). `options` are `Translation`'s fields."""
    job = Translation(data, translator, src, tgt, **options)
    job.read()               # the file type: its passages
    job.recognise()
    job.keep()               # the user's own, and what is already translated
    job.prepare()            # the source language: its years, list letters
    job.explain()            # abbreviations
    job.translate()          # the only step that is a model
    job.check()
    job.retry()              # once, told what was wrong
    job.repair()             # made safe, and reported
    job.rebuild()            # the file type: everything back in its place
    job.verify()             # the finished file, read again
    job.remember()
    return job.result()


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


@dataclass
class Passage:
    """One distinct text of the document, on its way through the steps."""
    source: str                                         # as the document has it, marks and all
    text: str = ""                                      # its translation, so far
    asked: str = ""                                     # the source, as its language prepared it
    letter: str = ""                                    # its list letter, mapped by table
    core: str = ""                                      # what the model is asked: `asked` without letter and leader
    leader: str = ""                                    # a form line's dot leader, put back after
    problems: list[str] = field(default_factory=list)   # what the checks say of `text`
    trail: dict = field(default_factory=dict)           # how it got its translation, for the tab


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


@dataclass
class Translation:
    """What was asked for, and what each step leaves for the next."""
    data: bytes
    translator: Translator
    src: str | None = None
    tgt: str | None = None
    fmt: str | None = None
    batch: int = 12                                                    # passages between two calls of `progress`
    progress: Callable[[int, int], None] | None = None
    overrides: dict[str, str] | None = None                            # passage -> what the USER wrote for it: used as is
    style: Style = ORIGINAL                                            # the fonts and the text size of the result
    among: tuple[str, ...] = languages.DEFAULT                         # what it may be in, when `src` does not say
    reading: Callable[[int, int], None] | None = None                  # told which scanned page is being read
    lists: Lists | None = None                                         # the word lists
    meant: dict[str, str] | None = None                                # what the user said an abbreviation stands for
    steps: Callable[[list[dict]], None] | None = None                  # told the steps each time one starts or ends
    pages: Callable[[bytes, str], int] | None = None                   # counts a file's pages
    places: dict[str, str] | None = None                               # passage -> "L", "C", "R": where the user put it

    def read(self) -> None:
        self.log = Steps(self.steps)
        self.fmt = self.fmt or detect_format(self.data)
        self.among = tuple(dict.fromkeys((*self.among, *(c for c in (self.src, self.tgt) if c))))
        self.log.start("read", self.fmt.upper())
        self.doc: Document = open_document(self.fmt, self.data, self.among, self.reading)
        self.segs: list[str] = self.doc.segments
        self.passages = {s: Passage(s) for s in self.segs}         # the same line twice is translated once
        self.log.done("read", f"{self.fmt.upper()}, {plural(len(self.segs), 'passage')}")

    def recognise(self) -> None:
        self.log.start("language")
        seen = languages.identify(" ".join(markup.plain(s) for s in self.segs), self.among)
        if not self.src and self.tgt and seen == self.tgt:
            # only the target was named and the text is already in it (QA C20)
            raise TranslateError(f"This is already in {languages.name(self.tgt)}. Choose the other direction.")
        self.guessed = not self.src
        self.src = self.src or seen or (languages.partner(self.tgt, self.among) if self.tgt else self.among[0])
        self.tgt = self.tgt or languages.partner(self.src, self.among)
        self.log.done("language", f"{languages.name(self.src)} → {languages.name(self.tgt)}"
                      + (" (recognised)" if self.guessed else ""))

    def keep(self) -> None:
        self.log.start("keep")
        mine, already, self.todo = [], [], []
        for p in self.passages.values():
            words = markup.plain(p.source)
            if p.source in (self.overrides or {}):
                mine.append(p)
                p.text, p.trail = self.overrides[p.source], {"how": "yours"}
            elif len(re.findall(r"[^\W\d_]", words)) >= 3 and languages.surely(words, self.tgt, (self.src, self.tgt)):
                # already in the target language (a bilingual form's other half): kept
                # as it is, never sent to the model (QA S6)
                already.append(p)
                p.text, p.trail = p.source, {"how": "already"}
            else:
                self.todo.append(p)
        why = [w for w in (plural(len(mine), "your correction") if mine else "",
                           f"{plural(len(already), 'passage')} already in {languages.name(self.tgt)}" if already else "") if w]
        (self.log.done if why else self.log.skip)("keep", ", ".join(why) or "nothing")
        here = sum(len(markup.plain(s)) for s in self.passages)
        self.both = self.guessed and sum(len(p.source) for p in mine + already     # nobody said which way
                                         if p.text == p.source) > here * 0.3
        if self.passages and not self.todo and not self.overrides and self.src != self.tgt:
            # every line was already in the target language: handing the file back
            # unchanged as "done" would say it had been translated
            raise TranslateError(f"This is already in {languages.name(self.tgt)}. Choose the other direction.")

    def prepare(self) -> None:
        """What the language's own rules can settle is settled here (a Hebrew year in letters
        becomes digits), and the checks then hold the model to it. A list letter is mapped by
        table, and a dot leader kept aside; the rest goes without them."""
        for p in self.todo:
            p.asked = languages.get(self.src).prepare(p.source)
            p.letter, rest = split_letter(p.asked, self.tgt)
            p.core, p.leader = split_leader(rest)
            p.trail = {"how": "model"}
            if markup.plain(p.asked) != markup.plain(p.source):
                p.trail["prepared"] = markup.plain(p.asked)
            if p.letter:
                p.trail["letter"] = p.letter.strip()
        waiting = {p.source: p for p in self.todo}
        self.translator.use_names(self.style.names)             # before any answer is looked up: it is in the key
        self.translator.use_document([waiting[s].core if s in waiting else s for s in self.segs])

    def explain(self) -> None:
        self.terms = Terms(self.src, self.tgt)
        if self.translator.ask and self.src != self.tgt:
            self.log.start("terms")
            whole = [markup.plain(self.passages[s].asked or s) for s in self.segs]
            self.terms = settle(whole, self.src, self.tgt, self.lists or Lists(), self.translator.ask, self.meant)
            found = self.terms.dump()
            self.log.done("terms", (f"{plural(len(found), 'found')}, {sum(t['told'] for t in found):,} explained"
                                    if found else "none found"))
        else:
            self.log.skip("terms", "not needed")
        def told(item: str) -> str:
            return self.terms.told(markup.plain(item))
        self.translator.use_terms(told)
        for p in self.todo:
            if meaning := told(p.core):
                p.trail["told"] = meaning

    def translate(self) -> None:
        self.log.start("translate", plural(len(self.todo), "passage"))
        for b in range(0, len(self.todo), self.batch):
            chunk = self.todo[b:b + self.batch]
            for p, text in zip(chunk, self._ask(chunk)):
                p.text = text
            if self.progress:
                self.progress(min(b + self.batch, len(self.todo)), len(self.todo))
        saved = [p for p in self.todo if p.core and p.core in self.translator.remembered]
        fixed = sum("model_wrote" in p.trail for p in self.todo)
        if self.todo:
            self.log.done("translate", plural(len(self.todo), "passage")
                          + (f", {len(saved):,} already done before (saved)" if saved else "")
                          + (f", {fixed:,} with a date or sum set right by code" if fixed else ""))
        else:
            self.log.skip("translate", "nothing to translate")
        for p in self.todo:
            p.trail["first"] = markup.plain(p.text)
        for p in saved:
            p.trail["remembered"] = True

    def _ask(self, chunk: list[Passage], notes: list[str] | None = None) -> list[str]:
        """The model's answer to each, whole again: with its letter and its leader."""
        send = [(p, n) for p, n in zip(chunk, notes or [None] * len(chunk)) if p.core]
        got = self.translator.translate([p.core for p, _ in send], self.src, self.tgt,
                                        [n for _, n in send] if notes else None) if send else []
        text = {p.source: p.letter for p in chunk if not p.core}
        for (p, _), t in zip(send, got):
            raw = markup.tidy(p.core, t or "", self.src)
            answer = dates.settle(raw, languages.get(self.src), languages.get(self.tgt))
            if answer != raw:
                p.trail["retry_model_wrote" if notes else "model_wrote"] = markup.plain(raw)
            if answer:
                text[p.source] = p.letter + answer + p.leader
        return [text.get(p.source, "") for p in chunk]

    def check(self) -> None:
        self.log.start("check")
        for p in self.todo:
            p.problems = checks.problems(p.asked, p.text, self.tgt, self.src)
        self.failed = [p for p in self.todo if p.problems]
        for p in self.failed:
            p.trail["problems"] = p.problems
        self.log.done("check", f"{len(self.todo) - len(self.failed):,} of {len(self.todo):,} passed" if self.todo
                      else "nothing to check")

    def retry(self) -> None:
        if not self.failed:
            self.log.skip("retry", "nothing failed")
            return
        self.log.start("retry", plural(len(self.failed), "passage"))
        better = 0
        for b in range(0, len(self.failed), self.batch):
            chunk = self.failed[b:b + self.batch]
            for p, text in zip(chunk, self._ask(chunk, [",".join(p.problems) for p in chunk])):
                still = checks.problems(p.asked, text, self.tgt, self.src) if text else ["empty"]
                p.trail.update(retry=markup.plain(text), retry_problems=still)
                if text and len(still) < len(p.problems):
                    p.text, p.problems = text, still
                    p.trail["used"] = "retry"
                    better += 1
        self.log.done("retry", f"{better:,} of {len(self.failed):,} better the second time")

    def repair(self) -> None:
        self.flagged = []
        for p in self.todo:
            # a soft problem bought a second try and is not reported: what the model
            # still keeps after being told is most likely a name or a title
            left = [x for x in p.problems if x not in checks.SOFT]
            if not left:
                continue
            fix = "kept"
            if "empty" in left or "repeats" in left:       # nonsense is worse than the original
                p.text, fix = p.source, "source kept"
            elif "marks" in left:                          # words kept in base look; atoms re-added at rebuild
                p.text, fix = markup.strip_to_atoms(p.text), "formatting dropped"
            self.flagged.append({"i": self.segs.index(p.source), "source": markup.plain(p.source),
                                 "target": markup.plain(p.text), "problems": left, "fix": fix})
            p.trail.update(fix=fix, left=left)

    def rebuild(self) -> None:
        self.doc.places = {i: self.places[s] for i, s in enumerate(self.segs) if s in (self.places or {})}
        self.log.start("rebuild", self.fmt.upper())
        self.out, self.smaller = self._built(self.doc, self.style), ""
        if self.pages and self.doc.flows and self.style.size == 1:      # a size the user chose is theirs
            self.out, self.smaller = _keep_pages(self.data, self.out, self.fmt, self.pages, self._again)
        self.log.done("rebuild", self.fmt.upper() + (f", {self.smaller}" if self.smaller else ""))

    def _built(self, doc: Document, style: Style) -> bytes:
        doc.eye = self.translator.eye
        return doc.rebuild([self.passages[s].text for s in self.segs], self.tgt, style, self.src)

    def _again(self, size: float) -> bytes:
        """Smaller, in a document opened again: a rebuild writes into the one it was given."""
        return self._built(open_document(self.fmt, self.data), dataclasses.replace(self.style, size=size))

    def verify(self) -> None:
        self.log.start("verify")
        self.notes = self.doc.verify(self.out, self.tgt)
        try:
            found = leftovers.find(self.out, self.fmt, self.src, self.tgt, [p.text for p in self.passages.values()])
            over = leftovers.note(found, self.src)
        except Exception as e:  # noqa: BLE001 - the file is finished: a look at it that fails must not lose it
            logging.getLogger(__name__).warning("could not look for words left over: %s", type(e).__name__)
            over = ""
        self.notes += [over] if over else []
        self.log.done("verify", plural(len(self.notes), "note") if self.notes else "all good")
        self.notes += [self.smaller] if self.smaller else []
        if self.both:
            self.notes.insert(0, f"much of this was already in {languages.name(self.tgt)} and was left as it is; "
                                 f"to translate it into {languages.name(self.src)}, choose that direction")
        if self.style.signatures == "remove" and self.fmt in ("docx", "pptx", "xlsx"):
            self.out, gone = signatures.clean_office(self.out, self.doc.eye)
            self.notes.append(signatures.removed(gone))

    def remember(self) -> None:
        """What ends up in the file is what a rerun must give back: store it, so the
        cache never answers with a retry the checks had rejected (QA C16)."""
        for p in self.todo:
            if p.core:                          # as it was asked: without its letter or leader
                self.translator.put(p.core, self.src, self.tgt, p.text.removeprefix(p.letter).removesuffix(p.leader))

    def result(self) -> Result:
        every = list(self.passages.values())
        return Result(self.out, self.fmt, self.src, self.tgt, len(self.segs), len(every), self.flagged, self.notes,
                      pairs=[(p.source, p.text) for p in every], ordered=[self.passages[s].text for s in self.segs],
                      terms=self.terms.dump(), steps=self.log.dump(), trails=[p.trail for p in every])
