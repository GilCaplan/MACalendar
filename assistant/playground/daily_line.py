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
group give the same line on every device. A new day (at `b.turnover`) brings a
new one. The model is asked only when the person presses Suggest, through
`model_protocol` like every other caller, schema-constrained, and what it
returns is never kept until they accept it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import random

from assistant.db.playground import set_key

#: the most lines one Suggest may ask for (the screen offers 1 up to this)
MAX_SUGGEST = 20
#: a line is one sentence, a short one
MAX_LINE = 200
#: the group that means "from every group"
ANY = ""
_PICKS = "_daily"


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


def _worked_out(pool: list[dict], day: str, block: str, group: str) -> dict:
    """The day's line when nobody shuffled: the same on every device."""
    pool = sorted(pool, key=lambda x: x["id"])
    h = int(hashlib.sha256(f"{day}|{block}|{group}".encode()).hexdigest(), 16)
    return pool[h % len(pool)]


def _stored(db, spec, b, day: str) -> dict[str, tuple[str, str]]:
    """group -> (pick row id, line id) Shuffle kept for this block today."""
    out = {}
    for r in db.tab_rows(set_key(spec.name, _PICKS), limit=5000):
        d = r["data"]
        if d.get("block") == b.id and d.get("day") == day:
            out[str(d.get("group") or "")] = (r["id"], str(d.get("line") or ""))
    return out


def view(db, spec, b, now: datetime.datetime | None = None) -> dict:
    """What the block shows: per group (and Any) today's line, how many lines
    each group holds, and the drafts waiting for an answer."""
    day = day_of(b, now)
    lines = _lines(db, spec, b, b.set)
    kept = _stored(db, spec, b, day)
    by_id = {x["id"]: x for x in lines}
    picks, counts = {}, {}
    for g in [ANY, *groups(spec, b)]:
        pool = _in(lines, g)
        counts[g] = len(pool)
        if not pool:
            continue
        keep = kept.get(g)
        picks[g] = by_id[keep[1]] if keep and keep[1] in by_id and by_id[keep[1]] in pool \
            else _worked_out(pool, day, b.id, g)
    return {"day": day, "groups": groups(spec, b), "picks": picks, "counts": counts,
            "drafts": _lines(db, spec, b, b.drafts) if b.drafts else [],
            "suggest": bool(b.drafts), "max_suggest": MAX_SUGGEST}


def shuffle(db, spec, b, group: str, now: datetime.datetime | None = None, rng=random) -> dict:
    """Another line for `group` today, never the one showing (unless it is the only one)."""
    day = day_of(b, now)
    pool = _in(_lines(db, spec, b, b.set), group)
    if not pool:
        raise ValueError("there are no lines in that group yet")
    showing = view(db, spec, b, now)["picks"].get(group, {}).get("id")
    others = [x for x in pool if x["id"] != showing] or pool
    pick = rng.choice(others)
    key = set_key(spec.name, _PICKS)
    have = _stored(db, spec, b, day).get(group)
    data = {"block": b.id, "day": day, "group": group, "line": pick["id"]}
    if have:
        db.update_tab_row(key, have[0], data)
    else:
        db.add_tab_row(key, data)
    for r in db.tab_rows(key, limit=5000):          # yesterday's picks are spent
        if r["data"].get("block") == b.id and r["data"].get("day") != day:
            db.delete_tab_row(key, r["id"])
    return view(db, spec, b, now)


def _clean(text) -> str:
    return " ".join(str(text or "").split())[:MAX_LINE].strip()


def suggest(db, spec, b, group: str, count: int, ask=None) -> dict:
    """Ask the model for `count` new lines for `group` (Any: each in one of the
    groups) and keep them as drafts. A line the lists already hold, as a line
    or a draft, is dropped. `ask` is the model call, swapped in tests."""
    if not b.drafts:
        raise ValueError("this block has no drafts set to suggest into")
    gs = groups(spec, b)
    if group != ANY and group not in gs:
        raise ValueError("that is not one of this block's groups")
    count = max(1, min(int(count), MAX_SUGGEST))
    have = _lines(db, spec, b, b.set) + _lines(db, spec, b, b.drafts)
    seen = {x["text"].lower() for x in have}
    got = (ask or _ask_model)(b.about, group, gs, count, [x["text"] for x in _in(have, group)][:40])
    added = 0
    for item in got:
        text, g = _clean(item.get("text")), str(item.get("group") or group)
        if not text or text.lower() in seen or (gs and g not in gs):
            continue
        seen.add(text.lower())
        data = {b.text: text, **({b.group: g} if b.group else {})}
        db.add_tab_row(set_key(spec.name, b.drafts), data)
        added += 1
        if added >= count:
            break
    return {**view(db, spec, b), "added": added}


def answer(db, spec, b, ids, accept: bool) -> dict:
    """Accept (move to the lines) or reject (drop) the drafts named; `ids` is
    a list of draft ids, or "all"."""
    if not b.drafts:
        raise ValueError("this block has no drafts")
    drafts = _lines(db, spec, b, b.drafts)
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


def act(db, spec, b, body: dict) -> dict:
    """The block's query: nothing (read again), or `do` one of shuffle,
    suggest, accept, reject."""
    do = str(body.get("do") or "")
    group = str(body.get("group") or "")
    if do == "shuffle":
        return shuffle(db, spec, b, group)
    if do == "suggest":
        n = body.get("count")
        return suggest(db, spec, b, group, n if isinstance(n, int) and not isinstance(n, bool) else 5)
    if do in ("accept", "reject"):
        return answer(db, spec, b, body.get("ids"), do == "accept")
    if do:
        raise ValueError("do is one of: shuffle, suggest, accept, reject")
    return view(db, spec, b)


_SYSTEM = ("You write short lines for a person's list. What the list is for: {about}\n"
           "Write {count} NEW lines. Each is one sentence under 120 characters, concrete and "
           "different from the others and from the examples. {groups}"
           "Answer only with the JSON asked for.")


def _ask_model(about: str, group: str, groups_: list[str], count: int, examples: list[str]) -> list[dict]:
    from assistant import model_protocol
    from assistant.config import load_config
    if os.environ.get("MACALENDAR_LLM_DISABLED") == "1":
        raise RuntimeError("model calls are switched off")
    item = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
    if groups_ and group == ANY:
        item["properties"]["group"] = {"type": "string", "enum": groups_}
        item["required"].append("group")
        say = f"Give each line one of these genres: {', '.join(groups_)}. "
    else:
        say = f"Every line is in the genre: {group}. " if group else ""
    schema = {"type": "object", "properties": {"lines": {"type": "array", "items": item,
                                                         "maxItems": count}}, "required": ["lines"]}
    cfg = load_config()
    shown = "\n".join(f"- {e}" for e in examples) or "(none yet)"
    payload = {
        "model": cfg.ollama.model, "stream": False, "format": schema,
        "options": {"temperature": 0.9, **model_protocol.seed_options()},
        "messages": [
            {"role": "system", "content": _SYSTEM.format(about=about or "conversation starters",
                                                         count=count, groups=say)},
            {"role": "user", "content": f"Examples already on the list:\n{shown}"},
        ],
    }
    resp = model_protocol.route_post("/api/chat", payload, 50, cfg.ollama.base_url)
    resp.raise_for_status()
    out = json.loads(resp.json()["message"]["content"])
    lines = out.get("lines") if isinstance(out, dict) else None
    return [x for x in lines if isinstance(x, dict)] if isinstance(lines, list) else []
