"""Make the word lists on this computer: `python -m assistant.features.translate.terms.build`.

From public downloads (about 290 MB, kept only while they are read):

    Hebrew Wiktionary     abbreviations and their meanings          CC BY-SA
    Hebrew Wikipedia      what an abbreviation's page leads to, and
                          the English name of every article         CC BY-SA
    English Wiktionary    English meanings of Hebrew entries       CC BY-SA

and from any `extra/*.tsv` beside the lists: abbreviation, meaning, field,
name in the other language (the last two may be missing). The result stays here;
it is never part of the repository.
"""
from __future__ import annotations

import bz2
import collections
import csv
import glob
import gzip
import json
import os
import re
import shutil
import sqlite3
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET

from assistant.features.translate import languages
from assistant.features.translate.terms.lists import SCHEMA, data_dir

_DUMPS = "https://dumps.wikimedia.org/"
FILES = {
    "wiktionary.xml.bz2": _DUMPS + "hewiktionary/latest/hewiktionary-latest-pages-articles.xml.bz2",
    "page.sql.gz": _DUMPS + "hewiki/latest/hewiki-latest-page.sql.gz",
    "redirect.sql.gz": _DUMPS + "hewiki/latest/hewiki-latest-redirect.sql.gz",
    "props.sql.gz": _DUMPS + "hewiki/latest/hewiki-latest-page_props.sql.gz",
    "langlinks.sql.gz": _DUMPS + "hewiki/latest/hewiki-latest-langlinks.sql.gz",
    "kaikki.jsonl": "https://kaikki.org/dictionary/Hebrew/kaikki.org-dictionary-Hebrew.jsonl",
}
SHORT = re.compile(r'^[א-ת]+"[א-ת]$')
HEBREW = re.compile("[א-ת]")


def tidy(text: str) -> str:
    """One way of writing: plain quote marks, no vowel points."""
    text = text.replace("''", '"').replace("_", " ")
    for a, b in (("״", '"'), ("”", '"'), ("“", '"'), ("׳", "'")):
        text = text.replace(a, b)
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).strip()


def _key(text: str) -> list[str]:
    """Two spellings of one meaning have one key: with or without "the" and the
    letters that only carry a vowel."""
    return [w for w in (re.sub("[^א-ת]|[יו]", "", x).lstrip("ה") for x in text.split()) if w]


# ------------------------------------------------------------------ reading the downloads

def wiktionary(path: str) -> dict[str, list[tuple[str, str]]]:
    """abbreviation -> [(meaning, field)]"""
    out, title = {}, None
    for _, el in ET.iterparse(bz2.open(path)):
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "title":
            title = tidy(el.text or "")
        elif tag == "text" and title and SHORT.match(title):
            got = []
            for line in (el.text or "").split("\n"):
                if not re.match(r"^#[^:*#]", line):
                    continue
                where = re.search(r'\{\{משלב/ר"ת\|([^}|]*)', line)
                line = re.sub(r"\{\{.*?\}\}|<.*?>", " ", line.replace("'''", ""))
                line = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", line)
                got.append((line.lstrip("# ").strip(), where.group(1) if where else ""))
            out[title] = got
        elif tag == "page":
            el.clear()
    return out


def _rows(path: str, shape: str):
    """(first number, the groups of `shape`) for every row of a table's dump."""
    row = re.compile(r"\((\d+)," + shape)
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            if line.startswith(("INSERT", "(")):
                for m in row.finditer(line):
                    yield int(m.group(1)), [re.sub(r"\\(.)", r"\1", g) for g in m.groups()[1:]]


class Wikipedia:
    """Article names, what each leads to, and what each is called in English."""

    def __init__(self, folder: str):
        text = r"'((?:[^'\\]|\\.)*)'"
        page = {i: tidy(t) for i, (t,) in _rows(os.path.join(folder, "page.sql.gz"), "0," + text)}
        self.leads = {page[i]: tidy(t) for i, (t,) in _rows(os.path.join(folder, "redirect.sql.gz"), "0," + text)
                      if i in page}
        self.english = {page[i]: t for i, (t,) in _rows(os.path.join(folder, "langlinks.sql.gz"), "'en'," + text)
                        if i in page}
        self.lists = {page[i] for i, _ in _rows(os.path.join(folder, "props.sql.gz"), "'(disambiguation)'")
                      if i in page}

    def name(self, text: str) -> str:
        """The English name of what `text` means; "" for a wider subject's page."""
        for t in dict.fromkeys((text, re.sub(r"\s*\(.*?\)", "", text))):
            t = t.strip(" .")
            to = self.leads.get(t, t)
            if to != t and _key(to) != _key(t):
                continue
            if to in self.english and to not in self.lists and not HEBREW.search(self.english[to]):
                return re.sub(r"\s*\(.*?\)$", "", self.english[to])
        return ""


def _named(said: str) -> str:
    """An entry's English meaning as a NAME: "limited", not "limited; a firm whose …"."""
    said = re.split(r"[;:(]|, | \. ", re.sub(r"\s*\(.*?\)", "", said))[0].strip(" .,")
    return said if 0 < len(said) <= 40 else ""


def dictionary(path: str) -> tuple[dict[str, str], dict[str, str]]:
    """English meanings of (words and phrases, abbreviations)"""
    words, shorts = {}, {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            said = [s["glosses"][-1] for s in r.get("senses", [])
                    if s.get("glosses") and "form-of" not in s.get("tags", [])]
            w = tidy(r["word"])
            if not said or HEBREW.search(said[0]) or not _named(said[0]):
                continue
            said[0] = _named(said[0])
            if SHORT.match(w):
                shorts.setdefault(w, said[0])
            elif " " in w or len(said) == 1:
                words.setdefault(w, said[0])
    return words, shorts


# ------------------------------------------------------------------ one list

_NOTE = re.compile(r"(,? ?קוראים|הצבא הלאומי|משמעותו|תרגום|הכינוי הנפוץ|זהו(?!ת)|ניתן להבחין|שנת הלימודים"
                   r"|דרגת קצין|בתשבצים).*")


def meaning(text: str) -> str:
    """The meaning alone, without the note an entry goes on with."""
    text = re.sub(r"(?i)^#?(redirect|הפניה)\b.*", "", tidy(text))
    text = re.split(r"\. | - | – | / |; |: ", _NOTE.sub("", text))[0]
    whole = re.match(r"^[^(]*\(ה?[א-ת]+\)$", text)
    text = text.replace("(", "").replace(")", "") if whole else re.sub(r"\s*\([^)]*\)?", "", text)
    return re.sub(r"\s+", " ", text).strip(" .;,:-–")


class Merged:
    """abbreviation -> its meanings, each once, whoever listed it."""

    def __init__(self):
        self.of: dict[str, list[dict]] = collections.defaultdict(list)

    def add(self, short: str, text: str, where: str, source: str, gloss: str = "", loose: bool = True) -> None:
        text = meaning(text)
        if not text or len(text) > 70 or "גימטריה" in text or '"' in text:
            return                                     # a number, or said with an abbreviation again
        for m in self.of[short]:
            if _key(m["text"]) == _key(text):
                m["sources"].add(source)
                m["field"] = m["field"] or where
                m["gloss"] = m["gloss"] or gloss
                return
        if loose or self._begins(short, text):
            self.of[short].append({"text": text, "field": where, "gloss": gloss, "sources": {source}})

    @staticmethod
    def _begins(short: str, text: str) -> bool:
        """Its letters stand in the meaning, in order, from its first word on."""
        fold = languages.get("he").fold
        a, b = fold(short).replace('"', ""), re.sub("[^א-ת]", "", fold(text))
        rest = iter(b)
        return bool(b) and a[0] in (b[0], b[1:2] if b[0] == "ה" else b[0]) and all(c in rest for c in a)


def extras(folder: str) -> list[list[str]]:
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "extra", "*.tsv"))):
        with open(path, encoding="utf-8", newline="") as f:
            out += [[os.path.basename(path)[:-4], *(c.strip() for c in row), "", "", ""][:5]
                    for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if len(row) > 1]
    return out


def build(folder: str, extra: list[list[str]], out: str, say=print) -> None:
    wiki, (words, shorts) = Wikipedia(folder), dictionary(os.path.join(folder, "kaikki.jsonl"))
    say(f"   {len(wiki.english):,} articles with an English name")
    all_ = Merged()
    for short, got in wiktionary(os.path.join(folder, "wiktionary.xml.bz2")).items():
        for text, where in got:
            all_.add(short, text, where, "wiktionary")
    for short, to in wiki.leads.items():
        if SHORT.match(short) and not SHORT.match(to):
            all_.add(short, to.split("#")[0], "", "wikipedia", loose=False)
    for source, short, text, where, gloss in extra:
        all_.add(tidy(short), text, where, source, gloss)
    for short, said in shorts.items():
        if len(all_.of[short]) == 1 and not all_.of[short][0]["gloss"]:
            all_.of[short][0]["gloss"] = wiki.name(all_.of[short][0]["text"]) or said

    fold_he = languages.get("he").fold
    os.makedirs(os.path.dirname(out), exist_ok=True)
    part = out + ".part"
    if os.path.exists(part):
        os.remove(part)
    db = sqlite3.connect(part)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO short VALUES ('he','en',?,?,?,?,?,?)", (
        (fold_he(short), n, m["text"], m["gloss"] or wiki.name(m["text"]) or words.get(m["text"], ""),
         m["field"], ",".join(sorted(m["sources"])))
        for short, got in sorted(all_.of.items()) for n, m in enumerate(got)))
    db.commit()
    n = db.execute("SELECT count(DISTINCT key) FROM short").fetchone()[0]
    db.close()
    os.replace(part, out)
    say(f"   the meanings of {n:,} abbreviations are in place")


def download(folder: str, say=print) -> None:
    os.makedirs(folder, exist_ok=True)
    for name, url in FILES.items():
        path = os.path.join(folder, name)
        if os.path.exists(path):
            continue
        say(f"   getting {name}")
        ask = urllib.request.Request(url, headers={"User-Agent": "word-list-builder/1.0"})
        with urllib.request.urlopen(ask, timeout=120) as r, open(path + ".part", "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        os.replace(path + ".part", path)


def main(say=print) -> int:
    here = data_dir()
    folder = os.path.join(here, "downloads")
    try:
        download(folder, say)
        build(folder, extras(here), os.path.join(here, "terms.db"), say)
    except Exception as e:                             # noqa: BLE001 — the translator works without the lists
        say(f"   could not make the word lists ({type(e).__name__}: {e}); translation works without them")
        return 1
    shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
