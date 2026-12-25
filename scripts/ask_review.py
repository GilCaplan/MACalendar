"""Weekly review of the Ask tab (MAChatbot), from your own chats.

How often its answers were marked wrong ("This answer is wrong" in an answer's
menu), and each one with its question and the look-ups it made, so the next
fix is aimed at a real miss instead of a test conversation someone wrote. It
reads the Ask file read-only and changes nothing:

    python -m scripts.ask_review               # last 7 days, prints
    python -m scripts.ask_review --days 30

The rate is a FLAG rate (marked wrong / answers written), not an accuracy: an
answer nobody marked is not known to be right. Under `FEW` answers it says the
count and gives no rate. Answers in chats already cleared and gone are not
counted; a marked one is kept apart for 90 days (`store.KEEP_FLAGS_DAYS`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

#: fewer answers than this and a rate would mean nothing
FEW = 20


def report(path: str, days: int = 7) -> str:
    since = (dt.datetime.now() - dt.timedelta(days=days)).isoformat(timespec="seconds")
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    try:
        answers = int(c.execute("SELECT COUNT(*) FROM turns WHERE role = 'assistant' AND status = 'done' "
                                "AND created_at >= ?", (since,)).fetchone()[0])
        has_flags = c.execute("SELECT 1 FROM sqlite_master WHERE name = 'flags'").fetchone() is not None
        flags = [dict(r) for r in c.execute("SELECT * FROM flags WHERE at >= ? ORDER BY at DESC", (since,))] \
            if has_flags else []
    finally:
        c.close()
    out = [f"Ask, the last {days} days: {answers} answers written, {len(flags)} marked wrong."]
    if answers >= FEW:
        out.append(f"Flag rate {len(flags) / answers:.1%} (marked wrong / written; unmarked is not known right).")
    else:
        out.append(f"Fewer than {FEW} answers: no rate yet.")
    for f in flags:
        looked = [s.get("tool") for s in json.loads(f["steps"] or "[]") if isinstance(s, dict)]
        out += ["", f"{f['at'][:16]}  asked: {f['question'][:200]}",
                f"  answered: {' '.join(f['answer'].split())[:300]}",
                f"  looked up: {', '.join(looked) or 'nothing'}"]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    from assistant.users.paths import personal_store
    print(report(personal_store("ask_chats.db"), a.days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
