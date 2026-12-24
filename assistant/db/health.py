"""What does not add up in a calendar, counted: links to a row that is gone, dates
and times that are not one, the same event twice. Read on the day's backup, never on
the live file (data review #13). The activity list keeps what was deleted, so it is left out."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from assistant.db.duplicates import event_key
from assistant.db.when import DATES, TIMES, NotAWhen, tidy


def problems(path: str) -> list[str]:
    from assistant.sync import changelog as cl
    said = []
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        tabs = cl.tables(conn)
        for parent, kids in cl.FKS.items():
            for child, col in kids:
                if child != "activity" and {parent, child} <= tabs.keys() and col in cl.columns(conn, child):
                    (n,) = conn.execute(f"SELECT COUNT(*) FROM {child} WHERE COALESCE({col}, 0) != 0 AND {col} "
                                        f"NOT IN (SELECT {tabs[parent]} FROM {parent})").fetchone()
                    said += [f"{n} of {child} point at one of {parent} that is gone ({col})"] if n else []
        for table in ("events", "todos", "assignments"):
            odd = 0
            for r in conn.execute(f"SELECT * FROM {table}"):
                was = {k: r[k] or "" for k in (DATES | TIMES) & set(r.keys())}
                try:
                    odd += tidy(was) != was
                except NotAWhen:
                    odd += 1
            said += [f"{odd} of {table} have a date or time written wrong"] if odd else []
        keys = [event_key(*r) for r in conn.execute("SELECT title, date, start_time FROM events")]
        if len(keys) != len(set(keys)):
            said.append(f"{len(keys) - len(set(keys))} events are there twice")
    return said
