"""A `daily_line` block: one line a day from a tab's own records, per group,
with Shuffle, and model-drafted new lines that wait to be accepted.

Everything it reads and writes is the tab's own rows (`tab_rows`):

- the lines: the block's record set (`b.set`), field `b.text`, grouped by the
  choice field `b.group` when it names one;
- the drafts: another record set (`b.drafts`) with the same two fields, filled
  by Suggest and emptied by Accept (moved to the lines) or Reject;
- today's pick per group, once Shuffle chose one: a hidden set `_daily`
  ("_" cannot start a declared set's name, so a description never reaches it).

Without a Shuffle the day's line is worked out, not stored: the same day and
group give the same line on every device, and a line added or taken away
elsewhere on the list does not move it (each line draws its own lot for the
day; the highest shows, among the lines there before the day began).
Accepting drafts keeps the day's lines where they are. A new day (at `b.turnover`) brings a new one. Shuffle goes through the
lines not yet shown today before it repeats one. The model is asked only when the person presses Suggest, through
`model_protocol` like every other caller, schema-constrained, and what it
returns is never kept until they accept it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
import random

from assistant.db.playground import set_key

#: the most lines one Suggest may ask for (the screen offers 1 up to this)
MAX_SUGGEST = 20
#: a line is one sentence, a short one
MAX_LINE = 200
#: what a person may type to steer one Suggest
REQUEST_MAX = 200
#: the group that means "from every group"
ANY = ""
_PICKS = "_daily"
#: the follow-ups written for a day's line, kept for that day (a hidden set too)
_FOLLOW = "_follow"
#: how many other lines "Or try" offers under the day's line
MORE = 3
#: how many follow-ups one press writes
FOLLOW_UPS = 3
#: Suggest's request hint when the tab gives none
HINT = "What kind? e.g. a first date"
log = logging.getLogger(__name__)


def _lines(db, spec, b, record_set: str) -> list[dict]:
    """[{id, text, group}] of a record set, empty texts left out."""
    out = []
    for r in db.tab_rows(set_key(spec.name, record_set), limit=5000):
        text = " ".join(str(r["data"].get(b.text) or "").split())
        if text:
            out.append({"id": r["id"], "text": text,
                        "group": str(r["data"].get(b.group) or "") if b.group else ""})
    return out


def groups(spec, b) -> list[str]:
    if not b.group:
        return []
    f = next((x for x in spec.fields_of(b.set) if x.key == b.group), None)
    return list(f.choices) if f else []


def day_of(b, now: datetime.datetime | None = None) -> str:
    from assistant.playground import reading
    return reading.reading_day(now or datetime.datetime.now(), b.turnover).isoformat()


def _in(lines: list[dict], group: str) -> list[dict]:
    return [x for x in lines if group == ANY or x["group"] == group]


def _lot(day: str, block: str, group: str, line_id: str) -> int:
    return int(hashlib.sha256(f"{day}|{block}|{group}|{line_id}".encode()).hexdigest(), 16)


def _worked_out(pool: list[dict], day: str, block: str, group: str) -> dict:
    """The day's line when nobody shuffled: the same on every device. Each
    line draws its own lot, so a line added or removed elsewhere in the pool
    leaves the day's line where it is (a pool-size modulo moved it on every
    accepted draft)."""
    return max(pool, key=lambda x: _lot(day, block, group, x["id"]))


def _added_on(db, spec, b, day: str) -> set[str]:
    """The lines written on `day` (by the form, a draft accepted, any device):
    they wait for tomorrow's draw, so adding one cannot move today's line."""
    out = set()
    for r in db.tab_rows(set_key(spec.name, b.set), limit=5000):
        try:
            at = datetime.datetime.fromtimestamp(float(r.get("created_at") or 0))
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if day_of(b, at) == day:
            out.add(r["id"])
    return out


def _stored_rows(db, spec, b, day: str) -> dict[str, dict]:
    """group -> the pick row (id, data) kept for this block today."""
    out = {}
    for r in db.tab_rows(set_key(spec.name, _PICKS), limit=5000):
        d = r["data"]
        if d.get("block") == b.id and d.get("day") == day:
            out[str(d.get("group") or "")] = r
    return out


def _stored(db, spec, b, day: str) -> dict[str, tuple[str, str]]:
    """group -> (pick row id, line id) kept for this block today."""
    return {g: (r["id"], str(r["data"].get("line") or "")) for g, r in _stored_rows(db, spec, b, day).items()}


def _spent(db, spec, b, day: str) -> None:
    """Earlier days' picks are spent."""
    key = set_key(spec.name, _PICKS)
    for r in db.tab_rows(key, limit=5000):
        if r["data"].get("block") == b.id and r["data"].get("day") != day:
            db.delete_tab_row(key, r["id"])


def _pin(db, spec, b, now: datetime.datetime | None = None) -> None:
    """Keep the line each group shows now, so lines arriving cannot move it."""
    day = day_of(b, now)
    kept = _stored(db, spec, b, day)
    for g, pick in view(db, spec, b, now)["picks"].items():
        if g not in kept:
            db.add_tab_row(set_key(spec.name, _PICKS),
                           {"block": b.id, "day": day, "group": g, "line": pick["id"], "seen": [pick["id"]]})
    _spent(db, spec, b, day)


def view(db, spec, b, now: datetime.datetime | None = None) -> dict:
    """What the block shows: per group (and Any) today's line, how many lines
    each group holds, and the drafts waiting for an answer."""
    day = day_of(b, now)
    lines = _lines(db, spec, b, b.set)
    kept = _stored(db, spec, b, day)
    new = _added_on(db, spec, b, day)
    by_id = {x["id"]: x for x in lines}
    picks, counts, more = {}, {}, {}
    rows = _stored_rows(db, spec, b, day)
    for g in [ANY, *groups(spec, b)]:
        pool = _in(lines, g)
        counts[g] = len(pool)
        if not pool:
            continue
        keep = kept.get(g)
        picks[g] = by_id[keep[1]] if keep and keep[1] in by_id and by_id[keep[1]] in pool \
            else _worked_out([x for x in pool if x["id"] not in new] or pool, day, b.id, g)
        seen = {str(i) for i in ((rows.get(g) or {}).get("data") or {}).get("seen") or []}
        others = [x for x in pool if x["id"] != picks[g]["id"] and x["id"] not in seen] \
            or [x for x in pool if x["id"] != picks[g]["id"]]
        # a few more to choose from, the same on every device: each line's lot for the day
        more[g] = sorted(others, key=lambda x: -_lot(day, b.id, g + "|more", x["id"]))[:MORE]
    return {"day": day, "groups": groups(spec, b), "picks": picks, "counts": counts, "more": more,
            "drafts": _lines(db, spec, b, b.drafts) if b.drafts else [],
            "suggest": bool(b.drafts), "max_suggest": MAX_SUGGEST, "hint": b.hint or HINT,
            "follow": _follow_ups(db, spec, b, day, picks)}


def choose(db, spec, b, group: str, line_id: str, now: datetime.datetime | None = None) -> dict:
    """One of "Or try" made the day's line for `group` (kept for the day, and
    counted as seen, so Shuffle moves on from it)."""
    day = day_of(b, now)
    pool = _in(_lines(db, spec, b, b.set), group)
    if not any(x["id"] == line_id for x in pool):
        raise ValueError("that line is not in this group")
    showing = view(db, spec, b, now)["picks"].get(group, {}).get("id")
    key = set_key(spec.name, _PICKS)
    have = _stored_rows(db, spec, b, day).get(group)
    seen = {str(i) for i in (have["data"].get("seen") or []) if i} if have else set()
    seen |= {str(showing or ""), line_id}
    data = {"block": b.id, "day": day, "group": group, "line": line_id, "seen": sorted(i for i in seen if i)}
    if have:
        db.update_tab_row(key, have["id"], data)
    else:
        db.add_tab_row(key, data)
    _spent(db, spec, b, day)
    return view(db, spec, b, now)


def shuffle(db, spec, b, group: str, now: datetime.datetime | None = None, rng=random) -> dict:
    """Another line for `group` today, never the one showing (unless it is the
    only one), and none already shown today until every line has been."""
    day = day_of(b, now)
    pool = _in(_lines(db, spec, b, b.set), group)
    if not pool:
        raise ValueError("there are no lines in that group yet")
    showing = view(db, spec, b, now)["picks"].get(group, {}).get("id")
    key = set_key(spec.name, _PICKS)
    have = _stored_rows(db, spec, b, day).get(group)
    seen = {str(i) for i in (have["data"].get("seen") or []) if i} if have else set()
    seen.add(str(showing or ""))
    fresh = [x for x in pool if x["id"] not in seen]
    if not fresh:                                   # every line shown today: round again
        seen = {str(showing or "")}
        fresh = [x for x in pool if x["id"] != showing] or pool
    pick = rng.choice(fresh)
    seen.add(pick["id"])
    data = {"block": b.id, "day": day, "group": group, "line": pick["id"],
            "seen": sorted(i for i in seen if i)}
    if have:
        db.update_tab_row(key, have["id"], data)
    else:
        db.add_tab_row(key, data)
    _spent(db, spec, b, day)
    return view(db, spec, b, now)


def _clean(text) -> str:
    return " ".join(str(text or "").split())[:MAX_LINE].strip()


_ASKS = ("what", "which", "who", "where", "when", "why", "how", "is", "are", "do", "did", "does", "would",
         "could", "have", "has", "if", "can", "should")


def _choice(t: str) -> bool:
    """A this-or-that ("Tea or coffee, for the rest of your life"): its first
    clause is a few words with an "or" in the middle."""
    head = t.split(",")[0].lower().split()
    return 3 <= len(head) <= 4 and "or" in head[1:-1]


def tidy(text: str) -> str:
    """A drafted line as the list writes them: a capital first, quotes off,
    and an end mark: a question gets "?", anything else "."."""
    t = _clean(text).strip("\"'\u201c\u201d ")
    if not t:
        return ""
    t = t[0].upper() + t[1:]
    if t[-1] not in ".?!":
        first = t.split()[0].lower().strip(",")
        t += "?" if first in _ASKS or first.startswith(("what", "who")) or _choice(t) else "."
    return t


#: a drafted line this close to one already there (0..1) is the same line said again
SAME = 0.8
#: the most rounds Suggest asks the model before settling for fewer
ROUNDS = 3
#: seconds after which no further round starts
ROUND_BUDGET = 25
_STOP = frozenset("a an the and or but to of in on at for with you your yours they them their it is are was "
                  "what whats what's do did does would could if ask then that this about".split())


def _words(text: str) -> set[str]:
    import re
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _STOP}


def similarity(a: str, b: str) -> float:
    """How alike two lines are (0..1): the largest of their spelling's overlap,
    their content words' overlap, and how much of the shorter one's words the
    longer holds, so a reworded copy scores high too."""
    import difflib
    spelt = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
    wa, wb = _words(a), _words(b)
    shared = len(wa & wb) / len(wa | wb) if wa and wb else 0.0
    # a short line said again inside a longer one: all of its words are there
    inside = 0.9 * len(wa & wb) / min(len(wa), len(wb)) if min(len(wa), len(wb)) >= 3 else 0.0
    return max(spelt, shared, inside)


def _closest(text: str, others: list[str]) -> float:
    return max((similarity(text, o) for o in others), default=0.0)


#: the most of the list's own lines shown to the model as examples
EXAMPLES = 30


def _examples(pool: list[dict], labelled: bool) -> list[dict]:
    """Up to EXAMPLES of the lines ({text, group}), in a new order. For Any
    they are dealt round the groups, so the model sees what each genre holds;
    with none, it was left to guess and filed a TV-show question under food
    and places."""
    if not labelled:
        pool = list(pool)
        random.shuffle(pool)
        return pool[:EXAMPLES]
    by: dict[str, list[dict]] = {}
    for x in pool:
        by.setdefault(x["group"], []).append(x)
    for xs in by.values():
        random.shuffle(xs)
    out, deal = [], list(by.values())
    random.shuffle(deal)
    while len(out) < EXAMPLES and any(deal):
        for xs in deal:
            if xs and len(out) < EXAMPLES:
                out.append(xs.pop())
    return out


def _shown(examples: list[dict], labelled: bool) -> str:
    """The examples as the model reads them: under their genre's name for Any
    (a "[genre] line" list made it answer with genre names), else a list."""
    if not examples:
        return "(none yet)"
    if not labelled:
        return "\n".join(f"- {e['text']}" for e in examples)
    by: dict[str, list[str]] = {}
    for e in examples:
        by.setdefault(e.get("group") or "", []).append(e["text"])
    return "\n".join(f"{g}:\n" + "\n".join(f"- {t}" for t in ts) for g, ts in by.items())


def suggest(db, spec, b, group: str, count: int, request: str = "", ask=None) -> dict:
    """Ask the model for new lines for `group` (Any: each in one of the groups)
    and keep exactly `count` of them as drafts when it can: it is asked for
    more than that, a line too like one already there (a line or a draft) or
    one just picked is dropped, the rest go most-different first, and it is
    asked again (up to ROUNDS) when too few were left. `request` is what the
    person typed for this time. `ask` is the model call, swapped in tests."""
    if not b.drafts:
        raise ValueError("this block has no drafts set to suggest into")
    gs = groups(spec, b)
    if group != ANY and group not in gs:
        raise ValueError("that is not one of this block's groups")
    count = max(1, min(int(count), MAX_SUGGEST))
    request = _clean(request)[:REQUEST_MAX]
    have = [x["text"] for x in _lines(db, spec, b, b.set) + _lines(db, spec, b, b.drafts)]
    examples = _examples(_in(_lines(db, spec, b, b.set), group), labelled=group == ANY and bool(gs))
    kept: list[dict] = []
    import time
    began = time.monotonic()
    for _ in range(ROUNDS):
        if kept and time.monotonic() - began > ROUND_BUDGET:   # the screen waits 60s; keep what there is
            break
        want = count - len(kept)
        # a few spare, to drop near-copies and keep the most different (the larger model is slower per line)
        got = (ask or _ask_model)(b.about, group, gs, min(want + max(3, want // 2), 2 * MAX_SUGGEST),
                                  examples, request)
        scored = []
        for item in got:
            text, g = tidy(item.get("text")), str(item.get("group") or group)
            if not text or (gs and g not in gs) or text.rstrip(".?!").lower() in {x.lower() for x in gs}:
                continue                                # a genre's name is not a line
            near = _closest(text, have + [k["text"] for k in kept] + [t for t, _g, _s in scored])
            if near < SAME:
                scored.append((text, g, near))
        scored.sort(key=lambda x: x[2])                # the most different first
        kept += [{"text": t, "group": g} for t, g, _s in scored[:want]]
        if len(kept) >= count:
            break
    for k in kept:
        db.add_tab_row(set_key(spec.name, b.drafts), {b.text: k["text"], **({b.group: k["group"]} if b.group else {})})
    return {**view(db, spec, b), "added": len(kept), "asked": count}


def answer(db, spec, b, ids, accept: bool) -> dict:
    """Accept (move to the lines) or reject (drop) the drafts named; `ids` is
    a list of draft ids, or "all"."""
    if not b.drafts:
        raise ValueError("this block has no drafts")
    drafts = _lines(db, spec, b, b.drafts)
    if accept:                                      # the day's lines stay where they are
        _pin(db, spec, b)
    if ids != "all":
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ValueError("ids is a list of draft ids, or \"all\"")
        drafts = [d for d in drafts if d["id"] in set(ids)]
    for d in drafts:
        if accept:
            db.add_tab_row(set_key(spec.name, b.set),
                           {b.text: d["text"], **({b.group: d["group"]} if b.group else {})})
        db.delete_tab_row(set_key(spec.name, b.drafts), d["id"])
    return view(db, spec, b)


def edit(db, spec, b, row_id: str, text: str, drafts: bool = False) -> dict:
    """A line's (or a draft's) words changed by the person; kept as written."""
    record_set = b.drafts if drafts else b.set
    if drafts and not b.drafts:
        raise ValueError("this block has no drafts")
    text = _clean(text)
    if not text:
        raise ValueError("a line needs some words")
    if not db.update_tab_row(set_key(spec.name, record_set), str(row_id), {b.text: text}):
        raise ValueError("no such line")
    return view(db, spec, b)


def remove(db, spec, b, row_id: str) -> dict:
    """A line taken off the list (the screen asks first); today's pick moves on."""
    if not db.delete_tab_row(set_key(spec.name, b.set), str(row_id)):
        raise ValueError("no such line")
    return view(db, spec, b)


def _follow_ups(db, spec, b, day: str, picks: dict) -> dict[str, list[str]]:
    """line id -> its follow-ups written today, for the lines showing today."""
    showing = {p["id"] for p in picks.values()}
    out = {}
    for r in db.tab_rows(set_key(spec.name, _FOLLOW), limit=5000):
        d = r["data"]
        if d.get("block") == b.id and d.get("day") == day and d.get("line") in showing:
            out[d["line"]] = [str(x) for x in d.get("items") or []]
    return out


def follow_up(db, spec, b, line_id: str, ask=None, now: datetime.datetime | None = None) -> dict:
    """Write FOLLOW_UPS follow-up questions for one of today's lines, once a
    day: asked again, the day's are shown. Follow-ups are what keep the talk
    going after the first answer (Huang et al. 2017: follow-up questions are
    the ones that make people like the asker)."""
    day = day_of(b, now)
    line = next((x for x in _lines(db, spec, b, b.set) if x["id"] == str(line_id)), None)
    if line is None:
        raise ValueError("no such line")
    key = set_key(spec.name, _FOLLOW)
    rows = db.tab_rows(key, limit=5000)
    if not any(r["data"].get("block") == b.id and r["data"].get("day") == day and r["data"].get("line") == line["id"]
               for r in rows):
        got = [tidy(x) for x in (ask or _ask_follow_ups)(b.about, line["text"], FOLLOW_UPS)]
        got = [x for x in got if x][:FOLLOW_UPS]
        if got:
            db.add_tab_row(key, {"block": b.id, "day": day, "line": line["id"], "items": got})
        for r in rows:                                   # yesterday's are spent
            if r["data"].get("block") == b.id and r["data"].get("day") != day:
                db.delete_tab_row(key, r["id"])
    return view(db, spec, b, now)


def act(db, spec, b, body: dict) -> dict:
    """The block's query: nothing (read again), or `do` one of shuffle,
    suggest, accept, reject, edit (a line or, with set "drafts", a draft) and
    remove (a line)."""
    do = str(body.get("do") or "")
    group = str(body.get("group") or "")
    if do == "shuffle":
        return shuffle(db, spec, b, group)
    if do == "suggest":
        n = body.get("count")
        return suggest(db, spec, b, group, n if isinstance(n, int) and not isinstance(n, bool) else 5,
                       request=str(body.get("prompt") or ""))
    if do in ("accept", "reject"):
        return answer(db, spec, b, body.get("ids"), do == "accept")
    if do == "edit":
        return edit(db, spec, b, str(body.get("id") or ""), str(body.get("text") or ""),
                    drafts=body.get("set") == "drafts")
    if do == "remove":
        return remove(db, spec, b, str(body.get("id") or ""))
    if do == "pick":
        return choose(db, spec, b, group, str(body.get("id") or ""))
    if do == "followups":
        return follow_up(db, spec, b, str(body.get("id") or ""))
    if do:
        raise ValueError("do is one of: shuffle, pick, suggest, accept, reject, edit, remove, followups")
    return view(db, spec, b)


_SYSTEM = (
    "You write short lines for a person's list. What the list is for, in the person's own brief:\n"
    "<<<BRIEF\n{about}\nBRIEF>>>\n"
    "{ask}"
    "Write {count} NEW lines. {genres}\n"
    "How to write them:\n"
    "- plain, natural everyday English, the way a friend would say it; no quotes, numbering or emoji\n"
    "- one line each, under 120 characters, and each makes sense on its own\n"
    "- vary the form and the topic: do not start two lines the same way, and do not reword the examples\n"
    "- warm and respectful: nothing manipulative, prying, embarrassing, sexual or demeaning\n"
    "Answer only with the JSON asked for.")


def slots(groups_: list[str], count: int, rng=random) -> dict[str, int]:
    """How many of `count` lines each genre gets when the person asked for Any:
    spread round the genres in a new order each time, so every line's genre is
    decided before it is written rather than guessed after. Guessing was
    measured on the 93 hand-sorted lines (2026-12-07, each held out): words
    22%, embeddings 17-44%, the model itself 55% (8B) and 68% (24B)."""
    order = rng.sample(groups_, len(groups_))
    out: dict[str, int] = {}
    for n in range(count):
        g = order[n % len(order)]
        out[g] = out.get(g, 0) + 1
    return out


def _model(cfg) -> str:
    pg = getattr(cfg, "playground", None)
    return str(getattr(pg, "suggest_model", "") or "").strip() or cfg.ollama.model


def _ask_model(about: str, group: str, groups_: list[str], count: int, examples: list[dict],
               request: str = "") -> list[dict]:
    from assistant import model_protocol
    from assistant.config import load_config
    if os.environ.get("MACALENDAR_LLM_DISABLED") == "1":
        raise RuntimeError("model calls are switched off")
    if groups_ and group == ANY:
        # each genre its own slot, sized up front: the model writes for a genre, never guesses one
        share = slots(groups_, count)
        props = {g: {"type": "array", "items": {"type": "string"}, "minItems": n, "maxItems": n}
                 for g, n in share.items()}
        schema = {"type": "object", "properties": props, "required": list(share)}
        genres = ("Write them under these genres, exactly this many in each: "
                  + "; ".join(f"{g}: {n}" for g, n in share.items())
                  + ". Each line must clearly belong to the genre it is under; the examples show what each holds.")
    else:
        schema = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"},
                                                             "maxItems": count}}, "required": ["lines"]}
        genres = f"Every line is in the genre: {group}." if group else ""
    cfg = load_config()
    shown = _shown(examples, bool(groups_) and group == ANY)
    # what they typed leads: said in the user turn after thirty examples, it was mostly lost
    ask = (f"This time they asked for:\n<<<ASK\n{request}\nASK>>>\nEvery line must suit that request, "
           "and still follow the brief.\n") if request else ""
    payload = {
        "stream": False, "format": schema,
        "options": {"temperature": 0.9, **model_protocol.seed_options()},
        "messages": [
            {"role": "system", "content": _SYSTEM.format(about=about or "conversation starters", ask=ask,
                                                         count=count, genres=genres)},
            {"role": "user", "content": f"Lines already on the list (write different ones):\n{shown}"
                                        + (f"\nRemember, this time: {request}" if request else "")},
        ],
    }
    model = _model(cfg)
    resp = model_protocol.route_post("/api/chat", {"model": model, **payload}, 50, cfg.ollama.base_url)
    if resp.status_code == 404 and model != cfg.ollama.model:   # this machine lacks it: the everyday model
        log.info("suggest model %s not here; using %s", model, cfg.ollama.model)
        resp = model_protocol.route_post("/api/chat", {"model": cfg.ollama.model, **payload}, 50,
                                         cfg.ollama.base_url)
    resp.raise_for_status()
    out = json.loads(resp.json()["message"]["content"])
    if not isinstance(out, dict):
        return []
    if "lines" in out and isinstance(out["lines"], list):
        return [{"text": t, "group": group} for t in out["lines"] if isinstance(t, str)]
    return [{"text": t, "group": g} for g, ts in out.items() if g in groups_ and isinstance(ts, list)
            for t in ts if isinstance(t, str)]


_FOLLOW_SYSTEM = (
    "You help a person keep a conversation going. What their list is for, in their own brief:\n"
    "<<<BRIEF\n{about}\nBRIEF>>>\n"
    "They will open with the line below. Write {count} short follow-up questions they could ask after the "
    "other person answers: each builds on a likely answer and invites a story, a reason or a detail. "
    "Said straight to the other person, using 'you'; plain everyday English; under 90 characters each; "
    "open-ended, never yes or no; warm, nothing prying. Answer only with the JSON asked for.")


def _ask_follow_ups(about: str, line: str, count: int) -> list[str]:
    from assistant import model_protocol
    from assistant.config import load_config
    if os.environ.get("MACALENDAR_LLM_DISABLED") == "1":
        raise RuntimeError("model calls are switched off")
    cfg = load_config()
    schema = {"type": "object", "properties": {"followups": {"type": "array", "items": {"type": "string"},
                                                             "minItems": count, "maxItems": count}},
              "required": ["followups"]}
    payload = {"stream": False, "format": schema,
               "options": {"temperature": 0.7, **model_protocol.seed_options()},
               "messages": [{"role": "system", "content": _FOLLOW_SYSTEM.format(about=about or "conversation starters",
                                                                               count=count)},
                            {"role": "user", "content": f"The opening line: {line}"}]}
    model = _model(cfg)
    resp = model_protocol.route_post("/api/chat", {"model": model, **payload}, 50, cfg.ollama.base_url)
    if resp.status_code == 404 and model != cfg.ollama.model:
        resp = model_protocol.route_post("/api/chat", {"model": cfg.ollama.model, **payload}, 50,
                                         cfg.ollama.base_url)
    resp.raise_for_status()
    out = json.loads(resp.json()["message"]["content"])
    got = out.get("followups") if isinstance(out, dict) else None
    return [x for x in got if isinstance(x, str)] if isinstance(got, list) else []
