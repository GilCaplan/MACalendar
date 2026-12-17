"""The ONE box that is not deterministic: turning segments into the other language.

Every translator is `translate(batch, src, tgt, notes=None) -> list[str]`,
one output per input, in order, with the inline marks of `markup` kept. `notes`
carries, per segment, the problem a previous attempt had ("marks", "numbers"…),
so a retry is told what to fix.

    Identity        returns its input — the format tests' translator
    Pseudo          the target's letters, 30% longer, marks kept: exercises any
                    pair's direction and overflow without a model
    Ollama          a local LLM, numbered-line protocol, seeded, background priority
    NMT             a dedicated model through CTranslate2 (no marks: plain only)
    Hybrid          plain segments to one engine, marked ones to another
    Cached          remembers every answer, so a rerun is identical and free
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from typing import Protocol

from assistant.features.translate import languages, markup, signatures


class Translator(Protocol):
    name: str

    def translate(self, batch: list[str], src: str, tgt: str,
                  notes: list[str] | None = None) -> list[str]: ...


class Identity:
    name = "identity"

    def translate(self, batch, src, tgt, notes=None):
        return list(batch)


class Pseudo:
    """Deterministic stand-in translation: every letter becomes one of the
    target's alphabet, and every third is doubled so the text grows ~30%, as a
    real translation does in a fixed box. Marks pass through."""
    name = "pseudo"

    def translate(self, batch, src, tgt, notes=None):
        return [self._one(s, src, tgt) for s in batch]

    @staticmethod
    def _one(marked: str, src: str, tgt: str) -> str:
        a, b = languages.get(src).script.alphabet, languages.get(tgt).script.alphabet
        if a == b:
            b = b[1:] + b[:1]                          # one alphabet: every letter moves on by one
        b = (b * (len(a) // len(b) + 1))[:len(a)]
        table = str.maketrans(a + a.upper(), b + b) if a != a.upper() else str.maketrans(a, b)
        out, pos = [], 0
        for m in markup.MARK_RE.finditer(marked):
            out.append(Pseudo._text(marked[pos:m.start()], table))
            out.append(m.group(0))
            pos = m.end()
        out.append(Pseudo._text(marked[pos:], table))
        return "".join(out)

    @staticmethod
    def _text(s: str, table) -> str:
        # entities (&lt; …) are left whole; letters elsewhere are mapped
        parts = re.split(r"(&\w+;)", s)
        res = []
        for p in parts:
            if p.startswith("&") and p.endswith(";"):
                res.append(p)
                continue
            t = p.translate(table)
            res.append("".join(c * 2 if c.isalpha() and i % 3 == 2 else c
                               for i, c in enumerate(t)))
        return "".join(res)


# How long to wait before asking the model again after a call failed (a
# timeout, the server restarting, a 5xx). Then the error goes up and the job
# goes back in the queue (jobs.run_job), resuming from its saved answers.
RETRY_WAITS = (5, 20, 60)


class Stuck(Exception):
    """The model repeated itself until ollama aborted the answer (a 500 that
    says "token repeat limit reached"). At temperature 0 the same question
    gets stuck the same way, so it is not asked again: that one item has no
    answer, and the checks retry it or keep its source. Taken for a server
    fault, it failed a whole tax form after three identical retries."""


def post_with_retries(payload: dict, timeout, url: str | None, waits=None):
    """`model_protocol.route_post`, asked again after each of `waits` when the
    call did not get through. A 4xx is the request's own fault and is not
    retried; nor is a model stuck repeating itself (`Stuck`)."""
    import requests

    from assistant import model_protocol
    waits = RETRY_WAITS if waits is None else waits
    for k in range(len(waits) + 1):
        try:
            r = model_protocol.route_post("/api/chat", payload, timeout, url)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            if isinstance(e, requests.HTTPError) and e.response is not None and "repeat limit" in e.response.text:
                raise Stuck(e.response.text[:200]) from e
            client = isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code < 500
            if client or k == len(waits):
                raise
            time.sleep(waits[k])
    raise AssertionError("unreachable")


def parse_numbered(text: str, n: int) -> list[str]:
    """`1<TAB>…` lines -> n strings ('' where a number is missing). A batch of
    one may come back without its number; take the whole reply then.

    Lines, not a JSON schema: Hebrew writes abbreviations with a double quote
    (ד"ר, יו"ר), and under grammar-constrained JSON the model's `"` closes the
    string — the first bake-off smoke run lost the rest of the sentence so."""
    out = [""] * n
    for line in text.splitlines():
        m = re.match(r"\s*(\d+)\s*(?:\t|[.):]\s*)(.*)$", line)
        if m and 1 <= int(m.group(1)) <= n and not out[int(m.group(1)) - 1]:
            out[int(m.group(1)) - 1] = m.group(2).strip()
    if n == 1 and not out[0]:
        out[0] = text.strip()
    return out


_NOTE = {
    "marks": "Keep every tag exactly once: <1>…</1> around the matching words, and <xN/> where that thing belongs.",
    "numbers": "Keep every number exactly as written in the source.",
    "script": "Write the translation in {tgt}, not in {src}.",
    "length": "Translate the whole item, no more and no less.",
    "spelling": "Use only real, correctly spelled {tgt} words.",
    "foreign": "Translate every ordinary word into {tgt}; leave only names and acronyms as they are.",
    "untranslated": "Some ordinary words were left in {src}: translate them into {tgt}, a defined term in "
                    "quotes and the title of a law or a form included. Leave only the names of people, "
                    "companies, brands, products and publications as they are.",
    "empty": "Do not leave the item empty.",
}


#: what a retry of a looping answer adds: at temperature 0 the same question
#: loops the same way ("the world will little note" -> "ישיים ישיים ..." twice,
#: then the English kept); a mild penalty on repeats lets it finish. A raised
#: temperature or a presence penalty looped all the same.
UNSTUCK = {"repeat_penalty": 1.15}


def _unstick(notes) -> dict:
    """The extra options for a retry whose complaint was a loop or no answer."""
    said = {k for n in notes or () for k in (n or "").split(",")}
    return UNSTUCK if said & {"repeats", "empty"} else {}


PROMPT_VERSION = 6          # raise it whenever `_ask_one`'s wording changes (5: the document's brief; 6: a retry unsticks)


def name_rule(names: str, t: str) -> str:
    """What stays as written and what is translated. A defined term in quotes
    ("Loan Date"), a law's title ("Credit Act") and a form's labels are ordinary
    words, and came back in English inside Hebrew sentences while the rule said
    only "keep names"."""
    every = (f"Translate every other word into {t}, including a defined term in quotes, the title of "
             "a law, form, section or document, a job or role, and units.")
    if names == "target":
        return ("Keep numbers, URLs, e-mail addresses and codes as written. Write the names of people, "
                f"places, companies, brands and products in {t} letters, as {t} writers spell them. " + every)
    return ("Keep numbers, URLs, e-mail addresses, codes and the names of people, companies, brands, "
            "products and publications as written. " + every)


class Ollama:
    """A local LLM through ollama. Seeded and at temperature 0 so the same batch
    gives the same answer; background priority so a voice command never waits
    behind a document; numbered lines parsed in code."""

    def __init__(self, model: str, url: str | None = None, context: str = "", per_item: bool = True):
        self.model = model
        # the name keys the cache: a changed prompt is a different translator
        self.name = f"ollama:{model}:" + (f"p{PROMPT_VERSION}" if per_item else "batched")
        self.url = url or os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
        self.context = context
        # ONE segment per call (the default). A batch of 12 numbered segments
        # came back shifted by one on the first real document: block 14 got
        # block 15's translation, one block's text vanished, and every check
        # passed, because each wrong answer was fluent, the right length and
        # in the right alphabet. One per call cannot land on the wrong segment;
        # the neighbours still go along, marked as context only.
        self.per_item = per_item
        self._near: dict[str, tuple[str, str]] = {}
        self._told: Callable[[str], str] = lambda item: ""      # what its abbreviations mean here
        self.names = "keep"                              # Style.names: how names are written
        self.eye = signatures.Eye(model, self.url)       # tells a signature from a logo

    def use_document(self, segments: list[str]) -> None:
        """Remember each segment's real neighbours. Taken from the batch, they
        were wrong whenever the batch was not the document in order: a retry,
        or the misses of a partly cached run."""
        self._near = {}
        for i, s in enumerate(segments):
            self._near.setdefault(s, (segments[i - 1] if i else "",
                                      segments[i + 1] if i + 1 < len(segments) else ""))

    def use_terms(self, told: Callable[[str], str]) -> None:
        self._told = told

    def use_names(self, names: str) -> None:
        self.names = names

    def _messages(self, batch, src, tgt, notes):
        s, t = languages.name(src), languages.name(tgt)
        rules = [
            f"You are a professional translator. Translate each numbered item from {s} into {t}.",
            "Translate faithfully and completely; do not summarise, explain or add anything.",
            name_rule(self.names, t),
            "Items may contain tags: <1>…</1> marks words with their own formatting, <xN/> marks "
            "something that is not text. Keep every tag exactly once, around or at the words "
            "that translate the tagged ones. &lt; &gt; &amp; are literal characters; keep them.",
            f"Answer with exactly {len(batch)} lines and nothing else: each line is the item's "
            "number, a tab, then its translation on that one line, in the same order.",
        ]
        if self.context:
            rules.append(f"The items come from this document: {self.context}")
        lines = []
        for i, x in enumerate(batch):
            note = (notes or [None] * len(batch))[i]
            fix = " ".join(_NOTE.get(k, "").format(src=s, tgt=t) for k in (note or "").split(",") if k)
            lines.append(f"{i + 1}. {x}" + (f"   [previous attempt failed: {fix}]" if fix else ""))
        return [{"role": "system", "content": " ".join(rules)},
                {"role": "user", "content": "\n".join(lines)}]

    def _ask(self, batch, src, tgt, notes):
        from assistant import model_protocol
        payload = {"model": self.model, "messages": self._messages(batch, src, tgt, notes),
                   "stream": False, "think": False, "keep_alive": "10m",
                   # every layer on a GPU: left alone, ollama parked a 24B model on
                   # one card with 1 GB on the CPU while the other card sat free
                   "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_gpu": 999,
                               **_unstick(notes), **model_protocol.seed_options()}}
        try:
            r = post_with_retries(payload, 600, self.url)
        except Stuck:
            return [""] * len(batch)                   # each is asked alone next
        return parse_numbered(r.json().get("message", {}).get("content", ""), len(batch))

    def _ask_one(self, item: str, before: str, after: str, src, tgt, note) -> str:
        from assistant import model_protocol
        s, t = languages.name(src), languages.name(tgt)
        rules = [
            f"You are a professional translator. Translate the TEXT from {s} into {t}.",
            "Translate faithfully and completely; do not summarise, explain or add anything.",
            name_rule(self.names, t),
            "BEFORE and AFTER are the neighbouring text in the document, for context only: "
            "do not translate them.",
            "Answer with the translation of TEXT only, on one line, and nothing else.",
        ]
        if markup.MARK_RE.search(item):          # told of tags it does not see, the model invents some
            rules.append("The text contains tags: <1>…</1> marks words with their own formatting, "
                         "<x1/> marks something that is not text. Keep every tag exactly once, around "
                         "or at the words that translate the tagged ones, and add no others.")
        if "&" in item:
            rules.append("&lt; &gt; &amp; are literal characters; keep them as written.")
        told = self._told(item)
        if told:
            rules.append(f"In this document: {told}. Write what each one means in natural {t}, or the "
                         f"short form {t} itself uses for it.")
        if self.context:
            rules.append(f"The text comes from this document: {self.context}")
        fix = " ".join(_NOTE.get(k, "").format(src=s, tgt=t) for k in (note or "").split(",") if k)
        user = ((f"BEFORE: {markup.plain(before)}\n" if before else "")
                + (f"AFTER: {markup.plain(after)}\n" if after else "")
                + f"TEXT: {item}"
                + (f"\n[A previous attempt failed: {fix}]" if fix else ""))
        payload = {"model": self.model, "stream": False, "think": False, "keep_alive": "10m",
                   "messages": [{"role": "system", "content": " ".join(rules)},
                                {"role": "user", "content": user}],
                   "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_gpu": 999,
                               **_unstick([note]), **model_protocol.seed_options()}}
        try:
            r = post_with_retries(payload, 600, self.url)
        except Stuck:
            return ""
        text = (r.json().get("message", {}).get("content") or "").strip()
        text = re.sub(r"^(TEXT|Translation)\s*:\s*", "", text, flags=re.I)
        return " ".join(text.splitlines()).strip()

    def ask(self, question: str, length: int = 120) -> str:
        """One short question about the document (what is it about, which of
        these meanings is it); `length` caps the answer, in tokens."""
        from assistant import model_protocol
        payload = {"model": self.model, "stream": False, "think": False, "keep_alive": "10m",
                   "messages": [{"role": "user", "content": question}],
                   "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_gpu": 999,
                               "num_predict": length, **model_protocol.seed_options()}}
        try:
            r = post_with_retries(payload, 600, self.url)
        except Stuck:
            return ""
        return (r.json().get("message", {}).get("content") or "").strip()

    def translate(self, batch, src, tgt, notes=None):
        if self.per_item:
            notes = notes or [None] * len(batch)
            out = []
            for i, x in enumerate(batch):
                # a retry goes without its neighbours: at temperature 0 the same
                # question gets the same answer
                near = ("", "") if notes[i] else self._near.get(x) or (batch[i - 1] if i else "",
                                             batch[i + 1] if i + 1 < len(batch) else "")
                out.append(self._ask_one(x, *near, src, tgt, notes[i]))
            return out
        got = self._ask(batch, src, tgt, notes)
        for i, g in enumerate(got):
            if not g and batch[i].strip():
                got[i] = self._ask([batch[i]], src, tgt, [notes[i]] if notes else None)[0]
        return got


class NMT:
    """A dedicated translation model through CTranslate2 (greedy: deterministic).
    It does not keep inline marks, so Hybrid hands it unmarked segments only.
    `model_dir` holds a CTranslate2 conversion of opus-mt (source.spm/target.spm)."""

    def __init__(self, model_dir: str | os.PathLike, device: str = "auto", device_index: int = 0):
        import ctranslate2
        import sentencepiece as spm
        path = pathlib.Path(model_dir)
        self.name = f"nmt:{path.name}"
        self.tr = ctranslate2.Translator(str(path), device=device, device_index=device_index)
        self.sp_src = spm.SentencePieceProcessor(model_file=str(path / "source.spm"))
        self.sp_tgt = spm.SentencePieceProcessor(model_file=str(path / "target.spm"))

    def translate(self, batch, src, tgt, notes=None):
        texts = [markup.plain(s) for s in batch]
        toks = [self.sp_src.encode(t, out_type=str) + ["</s>"] for t in texts]
        res = self.tr.translate_batch(toks, beam_size=1, max_decoding_length=512)
        return [markup.escape(self.sp_tgt.decode([t for t in r.hypotheses[0] if t != "</s>"]))
                for r in res]


def _tell_context(engine, context: str) -> None:
    """Tell an engine what the document is: through its own hook if it has one
    (a wrapper passes it on), else into the field its prompt reads."""
    if hasattr(engine, "use_context"):
        engine.use_context(context)
    elif hasattr(engine, "context"):
        engine.context = context


class Hybrid:
    """Segments with marks go to `marked` (an LLM keeps them); the rest to `plain`."""

    def __init__(self, plain: Translator, marked: Translator):
        self.plain, self.marked = plain, marked
        for hook in ("use_document", "use_terms", "use_names"):
            setattr(self, hook, lambda x, hook=hook: [getattr(e, hook)(x) for e in (plain, marked)
                                                      if hasattr(e, hook)])
        self.use_context = lambda context: [_tell_context(e, context) for e in (plain, marked)]
        self.ask = getattr(marked, "ask", None)
        self.name = f"hybrid({plain.name}|{marked.name})"

    def translate(self, batch, src, tgt, notes=None):
        notes = notes or [None] * len(batch)
        out: list[str] = [""] * len(batch)
        for engine, pick in ((self.marked, True), (self.plain, False)):
            idx = [i for i, s in enumerate(batch)
                   if bool(markup.MARK_RE.search(s)) == pick or (pick and notes[i])]
            idx = [i for i in idx if not out[i]]
            if idx:
                for i, t in zip(idx, engine.translate([batch[i] for i in idx], src, tgt,
                                                      [notes[i] for i in idx])):
                    out[i] = t
        return out


class Cached:
    """Every answer is kept, keyed by (engine, pair, segment). A rerun of the same
    document is byte-identical and makes no model call; an edit the user makes
    to a translated segment is stored the same way, so the re-render keeps it.
    A retry (`notes` set) is kept under its own key (the sentence and the
    complaint), never answered with the first answer."""

    def __init__(self, inner: Translator, path: str | os.PathLike):
        self.inner = inner
        self.use_document = getattr(inner, "use_document", lambda segs: None)
        self.name = inner.name
        self.eye = getattr(inner, "eye", None)
        self._told: Callable[[str], str] = lambda item: ""
        self.remembered: set[str] = set()      # sentences answered from an earlier run, not asked again
        if hasattr(inner, "ask"):
            self.ask = self._asked
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS seg (k TEXT PRIMARY KEY, v TEXT)")

    def use_terms(self, told: Callable[[str], str]) -> None:
        self._told = told
        if hasattr(self.inner, "use_terms"):
            self.inner.use_terms(told)

    def use_names(self, names: str) -> None:
        self.names = names
        if hasattr(self.inner, "use_names"):
            self.inner.use_names(names)

    def use_context(self, context: str) -> None:
        """What the document is, told with every passage. Not in the key: one
        document asks the same, and the brief's terms, which are, go by `told`."""
        _tell_context(self.inner, context)

    def _get(self, k: str) -> str | None:
        with self._lock:
            r = self.db.execute("SELECT v FROM seg WHERE k=?", (k,)).fetchone()
        return r[0] if r else None

    def _asked(self, question: str, length: int = 120) -> str:
        """A question already answered is not asked again, so a rerun settles
        the same meanings, and at once."""
        k = hashlib.sha256(json.dumps([self.name, "ask", question]).encode()).hexdigest()
        got = self._get(k)
        if got is None:
            got = self.inner.ask(question, length)
            with self._lock:
                self.db.execute("INSERT OR REPLACE INTO seg VALUES (?, ?)", (k, got))
                self.db.commit()
        return got

    def key(self, s: str, src: str, tgt: str) -> str:
        """What a sentence was told is part of the question: another meaning
        for one abbreviation asks again for the sentences it is in, and no others."""
        told = self._told(s)
        names = getattr(self, "names", "keep")          # the default keeps the keys a run already has
        return hashlib.sha256(json.dumps([self.name, src, tgt, s] + ([told] if told else [])
                                         + ([f"names:{names}"] if names != "keep" else [])).encode()).hexdigest()

    def put(self, s: str, src: str, tgt: str, value: str) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO seg VALUES (?, ?)", (self.key(s, src, tgt), value))
            self.db.commit()

    def _again(self, s: str, src: str, tgt: str, note: str) -> str:
        """A retry's own key: the same sentence told the same complaint. Never the
        first answer's key, so a retry is not answered with what failed."""
        return hashlib.sha256(json.dumps([self.key(s, src, tgt), "again", note]).encode()).hexdigest()

    def translate(self, batch, src, tgt, notes=None):
        if notes and any(notes):
            # each answer kept as it comes, so a restart mid-retry asks only
            # what it had not asked yet
            out = []
            for s, n in zip(batch, notes):
                k = self._again(s, src, tgt, n or "")
                got = self._get(k)
                if got is None:
                    got = self.inner.translate([s], src, tgt, [n])[0]
                    if got:
                        with self._lock:
                            self.db.execute("INSERT OR REPLACE INTO seg VALUES (?, ?)", (k, got))
                            self.db.commit()
                else:
                    self.remembered.add(s)
                out.append(got)
        else:
            hit = {i: v for i, s in enumerate(batch) if (v := self._get(self.key(s, src, tgt))) is not None}
            self.remembered.update(batch[i] for i in hit)
            miss = [i for i in range(len(batch)) if i not in hit]
            got = self.inner.translate([batch[i] for i in miss], src, tgt) if miss else []
            out = [hit[i] if i in hit else "" for i in range(len(batch))]
            for i, g in zip(miss, got):
                out[i] = g
        if not (notes and any(notes)):          # a retry is stored only once the chain accepts it
            for s, t in zip(batch, out):
                if t:
                    self.put(s, src, tgt, t)
        return out
