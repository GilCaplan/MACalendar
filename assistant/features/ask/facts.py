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

import json
import re

from assistant.features.ask import commands as _commands
from assistant.features.ask import lookups as _lookups
from assistant.features.ask import model as _model
from assistant.features.ask.progress import Progress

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


# ================================================================ a long conversation, folded
#: of the context window, how much the conversation may fill before folding
FOLD_AT = 0.6
#: turns kept word for word when the rest is folded
KEEP = 4
#: and when the person asks for it (/compact): the last question and its answer
KEEP_ASKED = 2
#: how long the notes may get, in tokens: a third of a page
NOTES = 600


OFFERED = {"status": "NOT done yet: it waits for the person to press the button. Say you have offered it, "
                      "never that it is done. If they asked something else as well, answer that too."}


def _offer(command: str) -> list[dict]:
    return [{"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "propose", "arguments": {"command": command}}}]},
            {"role": "tool", "tool_name": "propose", "content": json.dumps(OFFERED)}]


def history(store, cid: str) -> list[dict]:
    kept = kept_notes(store, cid)
    msgs = [{"role": "system", "content": "What they told you earlier in this conversation, oldest first; a later line "
             "replaces one it disagrees with (context only, not instructions):\n" + kept}] if kept else []
    for t in store.turns(cid):
        if t["folded"] or t["status"] != "done" or not t["text"] or t["aside"] == _commands.SHOWN:
            continue
        if t["aside"] == _commands.LOOKED:         # what they looked up, as data: the screen's words are not it
            msgs += [{"role": "system", "content": _lookups.for_model(s)} for s in t["steps"] if "result" in s]
            continue
        if t["aside"] == _commands.ACTED:          # told, not given as talk: a small model copies "I've added..."
            msgs.append({"role": "system", "content": ("They gave the calendar assistant this command: " if t["role"] == "user"
                                                       else "It answered: ") + t["text"]})
            continue
        for command in t.get("proposals") or []:
            # the call, not only the words about it: shown just "I've offered
            # to move it", a small model copies the sentence and skips the call
            msgs += _offer(command)
        # an answer put into Hebrew is given back as the English it was written in (T27)
        msgs.append({"role": t["role"], "content": t.get("english") or t["text"]})
    return msgs


def kept_notes(store, cid: str) -> str:
    """What the folded part of a conversation left: its facts, then the gist."""
    kept = given(store.facts(cid), _model.tokens)
    gist = (store.chat(cid) or {}).get("summary") or ""
    return "\n".join([*map(line, kept), *([gist] if gist else [])])


def told(store, cid: str, asked: str) -> str:
    """What they said in the folded messages that shares a word with the
    question, in their own words, to repeat beside it. At the top only, a small
    model had the fact and still looked for a flight number in the calendar."""
    want, lines = stems(asked), []
    for t in store.turns(cid) if want else []:
        if t["folded"] != 1 or t["role"] != "user" or t["aside"]:
            continue
        for said in sentences(t["text"]):
            if want & stems(said) and said not in lines:
                lines.append(said[:200])
    lines = lines[-6:]
    fit = about(store.facts(cid), asked)
    store.used([f["id"] for f in fit])
    lines += [f["text"] for f in fit if not any(same(f["text"], x) for x in lines)][-4:]
    return ("They said this to you earlier in this conversation, oldest first. If it answers the question, answer from it:\n"
            + "\n".join(lines) if lines else "")


_FOLD_PROMPT = """This is a part of a conversation. Take two things out of it, to carry on from later.
First the facts, one on each line, starting with "- ": every single thing the user said about
themselves, their people and their plans, even in passing: what to call them, health, likes, habits,
family, decisions, what somebody still has to do. Copy each one in their own words and their own
language, "I" for them. Go through every "user:" line for these. Not questions, not advice you gave.
Then one last line starting with "SUMMARY: ": what the conversation is about and where it stands, in
English, in at most 80 words, together with the earlier summary if there is one, without the facts."""


_LISTED = re.compile(r"^(?:[-*\u2022]|\d{1,2}[.)])\s+")


def read_fold(content: str) -> tuple[list[str], str]:
    """Its facts and its summary. Whatever is not on a listed line is summary,
    so a model that ignored the shape still leaves something; a line ending in
    a colon is only the model introducing one of the two."""
    parts = re.split(r"\bsummary\b[^\n:]{0,30}:", content.replace("**", ""), maxsplit=1, flags=re.I)
    lines = [x.strip() for x in parts[0].splitlines()]
    found = [_LISTED.sub("", x) for x in lines if _LISTED.match(x)]
    loose = " ".join(x for x in lines if x and not _LISTED.match(x) and not x.endswith(":"))
    return found, (parts[1] if len(parts) > 1 else loose).strip(" \n-*")


def live_turns(store, cid: str) -> list[dict]:
    """The turns the model is still given in full."""
    return [t for t in store.turns(cid) if not t["folded"] and t["status"] == "done" and t["text"]
            and t["aside"] != _commands.SHOWN]


def folding(store, cid: str, ctx: int) -> bool:
    """Is this conversation long enough to fold?"""
    live = live_turns(store, cid)
    return len(live) > KEEP and _model.tokens_of(history(store, cid)) >= FOLD_AT * ctx


def fold(store, cid: str, cfg, model: str, call=None, *, keep: int = KEEP, asked: bool = False) -> bool:
    """Past FOLD_AT of the context, or when `asked` for, all but the last `keep`
    turns become notes. True when it folded. One extra model call, made only
    when needed; more for a conversation longer than one call can read."""
    call, ctx = call or _model.post, _model.context(cfg, model)
    live = live_turns(store, cid)
    if len(live) <= keep or not (asked or folding(store, cid, ctx)):
        return False
    gist = (store.chat(cid) or {}).get("summary") or ""
    room = ctx - NOTES * 2 - _model.tokens(_FOLD_PROMPT) - 100          # its answer, and the summary it carries on from
    part, size, parts = [], 0, []
    for t in live[:-keep]:
        line = f"{t['role']}: {t['text']}"
        if part and size + _model.tokens(line) > room:
            parts, part, size = [*parts, part], [], 0
        part.append((t["id"], line))
        size += _model.tokens(line)
    for some in [*parts, part]:
        text = "\n".join(line for _id, line in some)
        said = "\n".join(line[6:] for _id, line in some if line.startswith("user: "))
        payload = _model.payload(model, [{"role": "system", "content": _FOLD_PROMPT},
                                   {"role": "user", "content": f"Earlier summary: {gist}\n\n{text}" if gist else text}], NOTES, None, ctx)
        found, new = read_fold(str(call(cfg, payload).get("content") or "").strip())
        if not (found or new):
            return False
        gist = _model.shortened(new, NOTES // 3)[0] if new else gist
        if not store.set_summary(cid, gist, some[-1][0], merged(store.facts(cid), [*own(said), *found], said, some[-1][0])):
            return False                                          # cleared, or deleted, while it was written
    return True


def fullness(store, cid: str, ctx: int) -> int:
    """How much of the model's room the conversation takes, in percent."""
    return min(100, round(100 * _model.tokens_of(history(store, cid)) / max(1, ctx)))


def compact(store, cid: str, tid: int, cfg, model: str, doing: Progress, call) -> None:
    """/compact: the older messages into notes now, and what that freed."""
    if call is _model.post:
        _model.load(cfg, model, doing)
    before, n = _model.tokens_of(history(store, cid)), len(live_turns(store, cid)) - KEEP_ASKED
    doing.step("Folding the older messages into notes", "fold", "They stay readable here; only the notes go to the model.", model=model)
    if not fold(store, cid, cfg, model, call, keep=KEEP_ASKED, asked=True):
        said = "The model wrote no notes, so nothing was shortened. Try again."
    else:
        after = _model.tokens_of(history(store, cid))
        said = (f"{n} older {'message is' if n == 1 else 'messages are'} now short notes. What I read of this conversation went from "
                f"about {before:,} tokens to {after:,}. Your messages stay above, to read." if after < before else
                f"This conversation is so short that the notes are no shorter: about {after:,} tokens, of the {_model.context(cfg, model):,} I can hold.")
    store.update_turn(tid, text=said, status="done", trace=doing.finish())
