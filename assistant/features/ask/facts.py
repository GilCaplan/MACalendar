"""What the person said that must not get lost, apart from the text that may be
shortened.

A long conversation is folded into two things, because they fail differently:

- **facts**, one short line each, in a table. Code keeps them; the model only
  finds them. Asked to carry its own notes over, a small model wrote "Health: no
  change" and the allergy was gone (2026-12-21).
- **a summary**, a few sentences on what the talk is about. The model rewrites
  it at every fold, and may lose something: nothing depends on it.

The same fact said again is the same row with a higher `times`, which also goes
up when it answers a question. When there are more than fit, the ones said or
used most often, then most lately, are given to the model; the others stay in
the table and are still found by a question that names them.
"""

from __future__ import annotations

import re

#: how much of the model's room the facts it is always given may take, in tokens
ROOM = 600
#: how many one conversation keeps at all; past it the least used go
KEPT = 200

_COMMON = set("what when where which whose have does this that with from about them they their there your yours want will would "
              "could should tell told said know need like still been were into than then some much many today tomorrow week "
              "user users person wants the and for are was has had his her him she its our out any all can who how why not but "
              "get got did may too let per you one also".split())
_DAYS = {w[:5] for w in ("sunday monday tuesday wednesday thursday friday saturday january february march april june july "
                         "august september october november december").split()}
_NOT = re.compile(r"\b(?:no|not|never|cannot|without)\b|n't\b|\bלא\b|\bאין\b", re.I)
#: a line that says there is nothing to say
_EMPTY = re.compile(r"\b(?:no|not|none|nothing|without)\b.{0,20}\b(?:change|mention|specif|stated|provided|given|known|information|details?|decided)"
                    r"|\bunknown\b|\bunspecified\b|^\W*$", re.I)


def _plain(text: str) -> str:
    """1,850 and 1850 are one number."""
    return re.sub(r"(?<=\d),(?=\d{3})", "", text)


def stems(text: str) -> set[str]:
    """The words that carry it, cut so "allergy" and "allergic" meet."""
    return {w[:5] for w in re.findall(r"\w{3,}", _plain(text).lower()) if w not in _COMMON}


_OWN = re.compile(r"\b(?:I|I'm|I've|I'll|me|my|mine|we|we're|we've|our|us)\b|(?<!\w)(?:\u05d0\u05e0\u05d9|\u05e9\u05dc\u05d9|\u05dc\u05d9|\u05d0\u05e0\u05d7\u05e0\u05d5|\u05e9\u05dc\u05e0\u05d5|\u05dc\u05e0\u05d5)(?!\w)", re.I)
#: talking to the chatbot, not telling it something
_ASKS = re.compile(r"^\W*(?:(?:can|could|would|will|do|did|does|is|are|what|when|where|who|which|how|why)\b|(?:please )?(?:show|tell|give|help|explain|list|find) (?:me|us)\b"
                   r"|i (?:want|need|would like) (?:you )?to (?:know|ask|see|hear)\b|(?:thank|sorry|ok|okay)\b)", re.I)


def sentences(text: str) -> list[str]:
    """What a message states, a sentence each; its questions are left out."""
    every = [x.strip() for x in re.findall(r"[^.!?\n]+(?:[.!?]+(?=\S)[^.!?\n]+)*[.!?]*", text)]
    return [x for x in every if x and not x.endswith("?")]


def own(text: str) -> list[str]:
    """The short statements about themselves, or with a number, in what they wrote. A small model
    leaves some out of its list, a different one each time."""
    return [x for x in sentences(text) if len(x) <= 160 and (_OWN.search(x) or re.search(r"\d", x)) and not _ASKS.search(x)]


def _values(text: str) -> set[str]:
    """What makes two lines about one thing different facts: numbers and days."""
    return set(re.findall(r"\d+", _plain(text))) | (stems(text) & _DAYS)


def same(a: str, b: str) -> bool:
    """Do two lines say one thing? Different numbers or days never do: a
    second flight is kept beside the first, not written over it."""
    va, vb, wa, wb = _values(a), _values(b), stems(a), stems(b)
    if not (va <= vb or vb <= va) or not wa or not wb:
        return a.strip(" .").lower() == b.strip(" .").lower()
    return len(wa & wb) >= 0.7 * min(len(wa), len(wb))


def _better(old: str, new: str) -> str:
    """The wording to keep: the fuller one, or the later when one says not."""
    if bool(_NOT.search(old)) != bool(_NOT.search(new)):
        return new
    return new if (len(_values(new)), len(stems(new))) >= (len(_values(old)), len(stems(old))) else old


def merged(have: list[dict], found: list[str], source: str, turn: int) -> list[dict]:
    """`have` with what one fold found: each {text, times, last}. `source` is
    what they said; a line whose words or numbers are not in it is made up
    ("I have a plan to execute"), and left out."""
    rows, counted = [dict(f) for f in have], []
    said, words = set(re.findall(r"\d+", _plain(source))), stems(source)
    for text in found:
        text = " ".join(str(text).split()).strip(" -*")[:200]
        if _EMPTY.search(text) or not set(re.findall(r"\d+", _plain(text))) <= said:
            continue
        if not (own := stems(text)) or len(own & words) < 0.7 * len(own):
            continue
        row = next((f for f in rows if same(f["text"], text)), None)
        if row is None:
            row = {"text": text, "times": 0, "last": turn}
            rows.append(row)
        else:
            row["text"] = _better(row["text"], text)
        if not any(row is c for c in counted):               # listed twice in one fold is said once
            counted.append(row)
            row["times"] += 1
            row["last"] = turn
    return _best(rows)[:KEPT]


def _best(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda f: (-f["times"], -f["last"]))


def given(rows: list[dict], tokens, room: int = ROOM) -> list[dict]:
    """The facts the model always gets: the most said and used that fit, in the
    order they were last said, so a later one that disagrees comes after."""
    out, size = [], 0
    for f in _best(rows):
        size += tokens(line(f))
        if size > room:
            break
        out.append(f)
    return sorted(out, key=lambda f: f["last"])


def line(f: dict) -> str:
    return f"- {f['text']}" + (f" (came up {f['times']} times)" if f["times"] > 1 else "")


def about(rows: list[dict], asked: str) -> list[dict]:
    """The facts that share a word with a question, whether or not they fit."""
    want = stems(asked)
    return [f for f in sorted(rows, key=lambda f: f["last"]) if want & stems(f["text"])]
