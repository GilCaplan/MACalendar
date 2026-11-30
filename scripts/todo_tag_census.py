"""How the user's to-dos are tagged today: AGGREGATES ONLY (TASKS 72a).

Reads a calendar file READ-ONLY (by default the admin's real one, through
`users.paths.personal_store`), never copies it, and prints counts: to-dos,
tags per to-do, uses per tag, which pairs co-occur, and how often the keyword
rules agree with the tag the user kept. A built-in tag is named; a tag the
user made is printed as "(custom)", and no title is ever printed, because
this repository is public.

    python -m scripts.todo_tag_census                 # the real calendar
    python -m scripts.todo_tag_census --db PATH       # another file (a backup)
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3


def census(path: str) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT title, tags, source FROM todos").fetchall()
    builtin = {r["name"] for r in con.execute("SELECT name, builtin FROM todo_tags") if r["builtin"]}
    con.close()
    from assistant.actions.todo import tagging
    per_todo, uses, pairs, sources = (collections.Counter() for _ in range(4))
    rules = collections.Counter()
    for r in rows:
        try:
            tags = json.loads(r["tags"] or "[]")
        except ValueError:
            tags = []
        per_todo[len(tags)] += 1
        sources[r["source"] or ""] += 1
        name = lambda t: t if t in builtin else "(custom)"  # noqa: E731
        for t in tags:
            uses[name(t)] += 1
        if len(tags) >= 2:
            pairs[" + ".join(sorted(name(t) for t in tags[:2]))] += 1
        guess = tagging.suggest_tags(r["title"] or "")
        if not guess:
            rules["no guess"] += 1
        elif not tags:
            rules["guess on an untagged to-do"] += 1
        else:
            rules["agrees" if guess[0] in tags else "disagrees"] += 1
    return {"todos": len(rows), "tags_per_todo": dict(sorted(per_todo.items())),
            "uses": dict(uses.most_common()), "pairs": dict(pairs.most_common()),
            "sources": dict(sources.most_common()), "rules": dict(rules)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", help="a calendar file; default: the admin's real one")
    a = ap.parse_args(argv)
    if a.db:
        path = a.db
    else:
        from assistant.users.paths import personal_store
        path = personal_store("calendar.db")
    print(json.dumps(census(path), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
