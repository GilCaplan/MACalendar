"""Ranker as its described tab reads it (`playground/builtin/ranker.json`):
the table on screen ranked by the ranking in use, as a `grid` block draws it,
and the saved rankings whole, as a `list_editor` edits them. The ranking is
`rank.py`'s, the same the routes and the phone's port run; this only says it.
"""
from __future__ import annotations

import re

from assistant.features.ranker import rank as ranking
from assistant.features.ranker import store, table

#: past this many numbers with no row, the summary counts them and the
#: missing line lists them (the hand-built panel's MISSING_INLINE)
MISSING_INLINE = 12


def parse_numbers(text: str) -> list[int]:
    """'#1172, 153 209' -> [1172, 153, 209]; unique, in the order typed."""
    out, seen = [], set()
    for n in (int(x) for x in re.findall(r"\d+", text or "")):
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def is_percent(name: str, label: str) -> bool:
    return "%" in (label or "") or "percent" in (name or "").lower()


def format_value(v, name: str = "", label: str = "") -> str:
    """How a cell reads: 3.62e9 -> 3.62B, 568000 -> 568K, 4574.0 -> 4574,
    10.013 (a percent) -> 10%, 2.345 -> 2.3; text unchanged. (The old Mac
    panel divided by 1e5 for K and showed 568,000 as "5.68K".)"""
    n = table.number(v) if not isinstance(v, str) or v.strip() else None
    if n is None:
        return "" if v is None else str(v)
    if is_percent(name, label):
        return f"{n:.0f}%" if abs(n) >= 10 or n == int(n) else f"{n:.1f}%"
    a = abs(n)
    for at, size, suffix in ((1e12, 1e12, "T"), (1e9, 1e9, "B"), (1e6, 1e6, "M"), (1e5, 1e3, "K")):
        if a >= at:
            return f"{n / size:.3g}{suffix}"
    return str(int(n)) if n == int(n) else f"{n:.1f}"


def _columns(lt: dict) -> list[tuple[str, str]]:
    # a column is {name, label}; a table filed by an older client may name it bare
    return [(c["name"], c.get("label") or c["name"]) if isinstance(c, dict) else (str(c), str(c))
            for c in lt.get("columns") or []]


def _ranked(data: dict):
    """(the table, the recipe in use, rank's answer or None, the error said)."""
    lt = data.get("last_table")
    recipe = data.get("presets", {}).get(data.get("preset"))
    if not lt or recipe is None:
        return None, recipe, None, ""
    t = table.Table(_columns(lt), lt.get("rows") or [])
    nums = [int(n) for n in data.get("numbers") or []] if data.get("use_numbers", True) else []
    try:
        return t, recipe, ranking.rank(t, _usable(recipe), nums), ""
    except (ranking.RecipeError, KeyError, TypeError, ValueError, IndexError) as e:
        return t, recipe, None, str(e)


def _usable(recipe: dict) -> dict:
    """Half-built rows left out, as the old panel ranked an edit in progress."""
    r = dict(recipe)
    r["derived"] = [d for d in recipe.get("derived") or [] if d.get("name") and d.get("sum")]
    r["filters"] = [f for f in recipe.get("filters") or [] if str(f.get("value", "")).strip()]
    r["criteria"] = [c for c in recipe.get("criteria") or [] if c.get("column")]
    return r


def grid(limit: int = 500) -> dict:
    """The ranked table: columns (#, Score and the key pinned), rows as text
    with a sort value, each row's score split (`why`), the summary line, the
    ranking's notes, the numbers with no row, and the Columns menu's choices."""
    data = store.load()
    lt = data.get("last_table")
    t, recipe, got, error = _ranked(data)
    loaded = ""
    if lt:
        loaded = " · ".join(x for x in (lt.get("filename") or "", f"{len(lt.get('rows') or [])} rows",
                                        f"{len(_columns(lt))} columns") if x)
    out = {"columns": [], "rows": [], "summary": "", "notes": [], "missing": [], "choose": [],
           "loaded": loaded, "error": error, "keep": recipe.get("name") if recipe else ""}
    if got is None:
        return out
    labels = dict(t.columns) | {d["name"]: d.get("label") or d["name"] for d in recipe.get("derived") or []}
    key = got["key"]
    shown = [(c["name"], c["label"]) for c in got["columns"]]
    if key not in [n for n, _ in shown]:
        shown.insert(0, (key, labels.get(key, key)))
    else:
        shown.sort(key=lambda c: c[0] != key)          # the key first, after # and Score
    rows = got["rows"][:limit]
    scored = bool(rows and rows[0].get("_parts"))
    numeric = {n: all(table.number(r.get(n)) is not None for r in rows[:50] if r.get(n) not in (None, ""))
               for n, _ in shown}
    cols = [{"key": "_rank", "label": "#", "kind": "number", "pinned": True}]
    if scored:
        cols.append({"key": "_score", "label": "Score", "kind": "number", "pinned": True})
    cols += [{"key": n, "label": lab, "kind": "number" if numeric[n] else "text", "pinned": n == key}
             for n, lab in shown]
    crit = {c["column"]: labels.get(c["column"], c["column"]) for c in recipe.get("criteria") or []}
    out_rows = []
    for r in rows:
        cells = {"_rank": {"text": str(r["_rank"]), "sort": r["_rank"]}}
        if scored:
            cells["_score"] = {"text": f"{r['_score']:.1f}", "sort": r["_score"]}
        for n, lab in shown:
            v = r.get(n)
            num = table.number(v) if v is not None and not (isinstance(v, str) and not v.strip()) else None
            cells[n] = {"text": format_value(v, n, lab), "sort": num if num is not None else str(v or "")}
        why = ""
        if scored:
            why = "Percentile per Rank-by column (100 = best):\n" + "\n".join(
                f"  {crit.get(k, k)}: {v:.0f}" for k, v in (r.get("_parts") or {}).items())
        out_rows.append({"id": str(r["_rank"]), "cells": cells, "why": why})
    nums = [int(n) for n in data.get("numbers") or []] if data.get("use_numbers", True) else []
    parts = [f"Ranked {got['kept']} of {len(t.rows)} rows"]
    if nums:
        parts.append(f"matched numbers on {labels.get(key, key)}")
    if got["kept"] < got["total"]:
        parts.append(f"{got['total'] - got['kept']} failed a condition")
    miss = [str(m) for m in got.get("missing") or []]
    if miss:
        noun = "number" if len(miss) == 1 else "numbers"
        parts.append(f"{len(miss)} {noun} not in the table" + (": " + ", ".join(miss) if len(miss) <= MISSING_INLINE
                                                                 else ""))
    on = {n for n, _ in shown}
    every = _order(t, _usable(recipe), key)
    out.update(columns=cols, rows=out_rows, summary=" · ".join(parts), notes=list(got.get("notes") or []),
               missing=miss if len(miss) > MISSING_INLINE else [],
               choose=[{"key": n, "label": labels.get(n, n), "on": n in on} for n in every if n != key])
    return out


def recipes() -> list[dict]:
    """Every saved ranking whole, the one in use first: what the editor shows
    and Save sends back (`body`), and what its column pickers offer
    (`options`: this table's columns, the added-up ones too for Rank by and
    the conditions)."""
    data = store.load()
    lt = data.get("last_table")
    cols = [n for n, _ in _columns(lt)] if lt else []
    use = data.get("preset")
    out = []
    for name, r in data.get("presets", {}).items():
        body = {k: v for k, v in r.items() if k != "name"}
        derived = [d["name"] for d in r.get("derived") or [] if d.get("name")]
        known = list(dict.fromkeys([*cols, *derived, *[c.get("column", "") for c in r.get("criteria") or []],
                                    *[f.get("column", "") for f in r.get("filters") or []]]))
        known = [k for k in known if k]
        out.append({"id": name, "title": name + (" (in use)" if name == use else ""), "body": body,
                    "options": {"key": list(dict.fromkeys([*cols, *([r["key"]] if r.get("key") else [])])),
                                "column": known, "sum": cols}})
    out.sort(key=lambda i: i["id"] != use)
    return out


def _order(t, recipe: dict, key: str) -> list[str]:
    """Every column a result can show, in the order it shows them."""
    return list(dict.fromkeys([key, *[c["column"] for c in recipe.get("criteria") or []],
                               *[d["name"] for d in recipe.get("derived") or []], *t.names]))


def show(name: str, columns: list[str]) -> dict:
    """Keep which columns a ranking's result shows (the Columns menu): the
    key always; every column chosen keeps `show` empty (all, as the table
    grows), none chosen shows the key alone."""
    data = store.load()
    if name not in data.get("presets", {}):
        raise KeyError(name)
    data["preset"] = name
    t, recipe, got, _err = _ranked(data)
    picked = {str(c) for c in columns}
    if got is None:
        data["presets"][name]["show"] = [c for c in columns if str(c).strip()]
    else:
        rest = [n for n in _order(t, _usable(recipe), got["key"]) if n != got["key"]]
        data["presets"][name]["show"] = [] if set(rest) <= picked else [got["key"], *[n for n in rest
                                                                                       if n in picked]]
    store.save(data)
    return data["presets"][name]


def clean_recipe(values: dict) -> dict:
    """A ranking as the editor sends it, checked before it leaves the device:
    each list's rows with what they need, a row still half-filled kept (it
    ranks once finished); ValueError for anything malformed."""
    def text(v, n=80) -> str:
        return " ".join(str(v if v is not None else "").split())[:n]

    def rows(name: str) -> list:
        got = values.get(name) or []
        if not isinstance(got, list) or not all(isinstance(x, dict) for x in got):
            raise ValueError(f"A ranking's {name} is a list of rows.")
        return got[:60]
    out = {"key": text(values.get("key")), "criteria": [], "filters": [], "derived": [],
           "show": [text(c) for c in values.get("show") or [] if text(c)]}
    for c in rows("criteria"):
        better = str(c.get("better") or "higher")
        if better not in ("higher", "lower"):
            raise ValueError("Better is higher or lower.")
        try:
            weight = float(c.get("weight", 1) if str(c.get("weight", "")).strip() else 1)
        except (TypeError, ValueError):
            raise ValueError("A weight is a number.") from None
        out["criteria"].append({"column": text(c.get("column")), "better": better, "weight": weight})
    for f in rows("filters"):
        op = str(f.get("op") or ">=")
        if op not in ranking.OPS:
            raise ValueError(f"A condition compares with one of {' '.join(ranking.OPS)}.")
        out["filters"].append({"column": text(f.get("column")), "op": op, "value": text(f.get("value"))})
    for d in rows("derived"):
        parts = d.get("sum") or []
        parts = [text(x) for x in (parts.split(",") if isinstance(parts, str) else parts) if text(x)]
        name = text(d.get("name"))
        out["derived"].append({"name": name, "label": name, "sum": parts})
    return out
