"""Is a translated segment fit to put back? Deterministic checks, no model.

Each returns a short problem name; an empty list means the segment passes.
The chain retries a failing segment once with the problem named, then falls
back, and never puts a failing one back silently.
"""
from __future__ import annotations

import re
from collections import Counter

from assistant.features.translate import languages, markup

DIGITS = re.compile(r"\d+(?:[.,:/]\d+)*")


def _number(n: str) -> str:
    """One number, written one way: thousands separators dropped (1,000 = 1000),
    a decimal comma read as a point (3,5 = 3.5). The point, colon and slash
    themselves stay, so 3.5 is not 35 and 10:30 is not 10.30 (QA C23)."""
    n = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", n)
    return n.replace(",", ".")


def _decade(n: str, others) -> bool:
    """"The twenties" in two digits (שנות ה-20, les années 20, 20-е годы) or in
    four (1920s): the same decade either way."""
    return len(n) in (2, 4) and n.isdigit() and n[-1] == "0" and any(
        o.isdigit() and {len(o), len(n)} == {2, 4} and o[-2:] == n[-2:] for o in others)


def _numbers(text: str) -> Counter:
    return Counter(_number(n) for n in DIGITS.findall(text))


def _lost(source: Counter, target: Counter) -> bool:
    return any(not _decade(n, target) for n in source - target)


def is_target_script(text: str, lang: str, src: str, share: float = 0.6) -> bool:
    """Are the LETTERS mostly the target's? Names and acronyms keep their own
    inside other text, so the bar is a share, not all. No letters passes."""
    own, other = languages.get(lang).script.count(text), languages.get(src).script.count(text)
    return own + other == 0 or own / (own + other) >= share


def _in_language(source: str, target: str, lang: str, src: str) -> bool:
    """Is the answer in the target language? Names, acronyms and addresses stay
    as they are ("הוראות טופס Grants.gov"), so words carried over from the
    source do not count against it — once it says something in its own letters.
    A one-word name or address may come back whole; a phrase may not."""
    if languages.get(lang).script.id == languages.get(src).script.id:
        # one alphabet: only the words can tell, and only a clear answer counts
        return not languages.surely(target, src, (src, lang))
    own = languages.get(lang).script
    if not own.spaced and any(languages.surely(target, c, (c, lang)) for c, o in languages.registry().items()
                              if o.script.id == own.id and c != lang):
        return False                                    # simplified where traditional was asked, or the other way
    if is_target_script(target, lang, src):
        return True
    kept = set(re.findall(r"[^\s,;:()]+", languages.apart(source)))
    words = re.findall(r"[^\s,;:()]+", languages.apart(target))
    if not own.has(target):
        lettered = [w for w in words if re.search(r"[^\W\d_]", w)]
        return all(w in kept for w in words) and all(
            w.isupper() or re.search(r"\w[.@/]\w", w) for w in lettered)
    return is_target_script(" ".join(w for w in words if w not in kept), lang, src)


FOREIGN = re.compile(r"(?<![\w.@/:+-])[a-z\u00DF-\u00FF]{3,}(?![\w@/]|\.\w)")


def _stray_words(source: str, target: str, lang: str) -> bool:
    """An answer in another alphabet holding an ordinary foreign word: one left untranslated
    ("inches") or from a third language ("traités"). Small letters only: names,
    acronyms, addresses and units keep their form."""
    script = languages.get(lang).script
    if script.id == "latin" or not script.has(target):
        return False
    quoted = re.findall(r"[\"“”'‘’«][^\"“”'‘’»]*[\"“”'‘’»]|\([^)]*\)", target)
    inside = " ".join(quoted)
    return any(w not in inside for w in FOREIGN.findall(target))


SOFT = ("untranslated",)     # retried once, never reported
_words: frozenset[str] | None = None
LATIN_RUN = re.compile(r"(?<![\w.@/:+-])[A-Za-z][\w'’.&/-]*(?:\s+[A-Za-z][\w'’.&/-]*)*")


def _ordinary() -> frozenset[str]:
    """The system's English word list, lower-case entries only (so a surname,
    a building's name or "July" are not in it). None on this machine: the rule is off,
    and only a retry is lost by that; CI installs `wamerican`."""
    global _words
    if _words is None:
        from assistant.stt.vocab import word_list
        _words = frozenset(w for w in word_list() if w.islower())
    return _words


def left_untranslated(target: str, lang: str) -> list[str]:
    """Runs of capitalised English words left in an answer in another alphabet
    that are ALL ordinary words: "Loan Date", "Credit Act", "Standard
    Deduction". A run with a name in it ("Velmont Tower", "Project Gutenberg")
    is a name, and a run in brackets is a gloss ("(caveat)"). On 8,896 lab
    answers this found 87 runs the lower-case check missed, about two in five
    of them real misses and the rest titles and products: hence SOFT."""
    script = languages.get(lang).script
    if script.id == "latin" or not script.has(target):
        return []
    words = _ordinary()
    inside = " ".join(re.findall(r"\([^)]*\)", target))
    out = []
    for m in LATIN_RUN.finditer(target):
        run = m.group(0)
        toks = [w.strip(".,;:!?'’") for w in run.split()]          # "Act." ends a sentence
        if not any(re.fullmatch(r"[A-Z][a-z]{2,}", w) for w in toks) or run in inside:
            continue
        if all(re.fullmatch(r"[A-Za-z][a-z]+", w) and w.lower() in words for w in toks):
            out.append(run)
    return out


def runaway(source: str, target: str) -> bool:
    """Did the model get stuck repeating itself ("ישיים ישיים ישיים ...")? Five
    of the same one to eight words in a row, where the source has no such run."""
    loop = re.compile(r"(?<!\S)(\S+(?:\s+\S+){0,7}?)(?:\s+\1){4,}(?!\S)")
    def words(t):
        return any(re.search(r"\w", m.group(1)) for m in loop.finditer(languages.apart(markup.plain(t))))
    return words(target) and not words(source)


#: what each check found, as the computer and the phone say it
WORDS = {
    "empty": "came back empty",
    "marks": "bold, links or pictures out of place",
    "script": "not in the target language",
    "repeats": "repeated itself",
    "spelling": "broken spelling",
    "foreign": "left a word untranslated",
    "untranslated": "left ordinary words in the original language",
    "numbers": "a number changed or went missing",
    "length": "far shorter or longer than the original",
}


def in_words(codes: list[str]) -> str:
    return ", ".join(WORDS.get(c, c) for c in codes)


def problems(source: str, target: str, tgt_lang: str, src_lang: str | None = None) -> list[str]:
    src_lang = src_lang or languages.partner(tgt_lang)
    broken = languages.get(tgt_lang).script.broken
    src_plain, tgt_plain = markup.plain(source), markup.plain(target)
    out = []
    if src_plain.strip() and not tgt_plain.strip():
        return ["empty"]
    if not markup.marks_intact(source, target):
        out.append("marks")
    if not _in_language(src_plain, tgt_plain, tgt_lang, src_lang):
        out.append("script")
    if runaway(source, target):
        out.append("repeats")
    if broken and re.search(broken, tgt_plain) and not re.search(broken, src_plain):
        out.append("spelling")
    src_words, tgt_words = languages.apart(src_plain), languages.apart(tgt_plain)
    if _stray_words(src_words, tgt_words, tgt_lang):
        out.append("foreign")
    elif left_untranslated(tgt_words, tgt_lang):
        out.append("untranslated")
    if _lost(_numbers(src_plain), _numbers(tgt_plain)) and _lost(      # as they stand, then each language's own way
            _numbers(languages.get(src_lang).numbers(src_words)), _numbers(languages.get(tgt_lang).numbers(tgt_words))):
        out.append("numbers")
    n = len(src_plain.strip())
    if n >= 20:
        usual = languages.get(tgt_lang).length / languages.get(src_lang).length
        r = len(tgt_plain.strip()) / n
        if r < 0.3 * min(1, usual) or r > 3.0 * max(1, usual):
            out.append("length")
    return out
