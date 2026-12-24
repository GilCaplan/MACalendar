"""The hub's half: hand a replica what changed, take what it changed.

The hub is an ordinary MACalendar server — the phone keeps using its REST
routes, unchanged. Its triggers log every write, the phone's included, and a
replica reads that log; a replica's writes come back through `apply_push`
under the replica's name, so the log can skip them on the way out.
"""
from __future__ import annotations

import json
import sqlite3
import time

from assistant.db import versions
from assistant.db.versions import WATCHED
from assistant.sync import changelog as cl

PAGE = 2000
#: How long the hub keeps its log. A replica away longer re-reads everything.
KEEP_DAYS = 30
#: Where each replica said it can be reached. `_sync` keeps it out of
#: replication, like the log: it is a fact about this hub's replicas.
REPLICAS = "_sync_replicas"
#: Each row a replica created, by its own id and moment, and the id it got here: a push
#: sent again because its reply was lost finds itself instead of making a second row.
RECEIPTS = "_sync_receipts"
#: A replica not heard from in this long is not offered as a backup.
REPLICA_FRESH_DAYS = 7
#: How stale `seen` may get before a pull rewrites it. Every write moves the
#: database file, and the file's stamp IS the phone's "anything changed?"
#: (`GET /changes`): writing `seen` on every pull (a replica pulls every few
#: seconds) made that answer "yes" every 3 s with nothing changed, so the
#: phone re-downloaded its calendar all day (found 2026-12-01: 1,161 pulls and
#: ~125 full reloads an hour, with nobody touching anything).
SEEN_EVERY = 600


def note_replica(conn: sqlite3.Connection, name: str, urls: list[str]) -> None:
    """Remember where `name` is, from its own pull (DEVQA Q96): a phone asks
    the hub for this while the hub is up, and uses that address while it is
    not. A pull with no addresses (an older replica) leaves the record alone."""
    conn.execute(f"CREATE TABLE IF NOT EXISTS {REPLICAS} ("
                 "name TEXT PRIMARY KEY, urls TEXT NOT NULL, seen REAL NOT NULL)")
    if urls:
        now, packed = time.time(), json.dumps(urls)
        have = conn.execute(f"SELECT urls, seen FROM {REPLICAS} WHERE name = ?", (name,)).fetchone()
        if have is not None and have[0] == packed and now - float(have[1]) < SEEN_EVERY:
            return                                      # nothing new to remember: no write
        conn.execute(f"INSERT INTO {REPLICAS}(name, urls, seen) VALUES (?, ?, ?) "
                     "ON CONFLICT(name) DO UPDATE SET urls = excluded.urls, seen = excluded.seen",
                     (name, packed, now))


def replicas(conn: sqlite3.Connection, now: float | None = None) -> list[dict]:
    """Replicas heard from lately, most recent first."""
    conn.execute(f"CREATE TABLE IF NOT EXISTS {REPLICAS} ("
                 "name TEXT PRIMARY KEY, urls TEXT NOT NULL, seen REAL NOT NULL)")
    cutoff = (now or time.time()) - REPLICA_FRESH_DAYS * 86400
    return [{"name": r["name"], "urls": json.loads(r["urls"]), "seen": r["seen"]}
            for r in conn.execute(f"SELECT * FROM {REPLICAS} WHERE seen >= ? ORDER BY seen DESC", (cutoff,))]


#: The longest a pull or a /changes may wait for a change, in seconds: under
#: every client's timeout, so an idle wait ends as an empty answer, not an error.
MAX_WAIT = 55.0
#: How often a waiting request looks at its own database (local, no network).
WAIT_STEP = 0.5


def wait_for_change(conn: sqlite3.Connection, since: int, replica: str, wait: float) -> None:
    """Hold until the log has an entry after `since` that this replica did not
    make, or `wait` seconds pass (Gil, 2026-12-01: sync after something changes,
    not on a timer). A replica then asks about once a minute while nothing
    happens, and hears of a change within WAIT_STEP of it."""
    deadline = time.monotonic() + max(0.0, min(float(wait), MAX_WAIT))
    while True:
        hit = conn.execute(f"SELECT 1 FROM {cl.LOG} WHERE seq > ? AND origin != ? LIMIT 1",
                           (since, replica)).fetchone()
        if hit is not None or time.monotonic() >= deadline:
            return
        time.sleep(WAIT_STEP)


def pull(conn: sqlite3.Connection, since: int | None, replica: str, mark: int = 0) -> dict:
    """Changes after `since`, newest state of each row, minus the replica's own.

    `since` None (a first sync), older than the log reaches, or counted in
    another file (`mark`: this one was restored from a backup) → a SNAPSHOT:
    every row of every table, and the cursor to continue from."""
    cl.install(conn)
    (low,) = conn.execute(f"SELECT MIN(seq) FROM {cl.LOG}").fetchone()
    (top,) = conn.execute(f"SELECT COALESCE(MAX(seq), 0) FROM {cl.LOG}").fetchone()
    mine = cl.mark(conn)
    if since is None or (low is not None and since < low - 1) or (mark and mark != mine):
        tabs = cl.tables(conn)
        return {"snapshot": True, "cursor": top, "mark": mine, "layout": cl.layout(conn),
                "tables": {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in tabs}}
    tabs = cl.tables(conn)
    rows = conn.execute(
        f"SELECT tbl, rid, MAX(seq) AS seq FROM {cl.LOG} WHERE seq > ? "
        f"GROUP BY tbl, rid ORDER BY seq LIMIT ?", (since, PAGE)).fetchall()
    changes = []
    for r in rows:
        if r["tbl"] not in tabs:
            continue
        (origin,) = conn.execute(f"SELECT origin FROM {cl.LOG} WHERE seq = ?", (r["seq"],)).fetchone()
        if origin == replica:
            continue                                    # its own change, coming back
        changes.append({"t": r["tbl"], "id": r["rid"],
                        "row": cl.row(conn, r["tbl"], tabs[r["tbl"]], r["rid"])})
    cursor = rows[-1]["seq"] if len(rows) == PAGE else top
    return {"snapshot": False, "cursor": cursor, "mark": mine, "layout": cl.layout(conn), "changes": changes, "more": len(rows) == PAGE}


def trim(conn: sqlite3.Connection) -> int:
    """Drop log entries older than KEEP_DAYS, and all but the last of its kind for each
    row (whoever reads the log reads the row as it is now); how many went. A calendar
    that was never shared has no log."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (cl.LOG,)).fetchone():
        return 0
    if conn.execute(f"SELECT cursor FROM {cl.STATE}").fetchone()[0] is not None:
        return 0                                # a replica's log is what it has not sent yet
    versions.trim(conn)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (RECEIPTS,)).fetchone():
        conn.execute(f"DELETE FROM {RECEIPTS} WHERE julianday(made) < julianday('now') - ?", (KEEP_DAYS,))
    return conn.execute(f"DELETE FROM {cl.LOG} WHERE at < strftime('%Y-%m-%dT%H:%M:%fZ','now', ?) OR seq NOT IN "
                        f"(SELECT MAX(seq) FROM {cl.LOG} GROUP BY tbl, rid, origin, op)", (f"-{KEEP_DAYS} days",)).rowcount


def apply_push(conn: sqlite3.Connection, replica: str, changes: list) -> dict:
    """Apply a replica's changes, oldest first, in one transaction.

    A row the replica CREATED (`new`) keeps its id when the hub has no such
    row. If the hub does — the phone took that id in the meantime — the row
    gets a fresh id, and `remap` tells the replica to move its copy. A row with a
    receipt is the same row resent (the reply to an earlier push was lost), not a
    collision; an older replica sends no `made`, and its last write here decides."""
    cl.install(conn)
    conn.execute(f"""CREATE TABLE IF NOT EXISTS {RECEIPTS} (replica TEXT NOT NULL, tbl TEXT NOT NULL, rid NOT NULL,
        made TEXT NOT NULL, new NOT NULL, PRIMARY KEY (replica, tbl, rid, made))""")
    tabs = cl.tables(conn)
    remap: dict[str, dict] = {}
    rejected = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"UPDATE {cl.STATE} SET origin = ?", (replica,))
        for ch in changes:
            t, rid, data = ch.get("t"), ch.get("id"), ch.get("row")
            if t not in tabs:
                rejected.append({"t": t, "id": rid, "error": "unknown table"})
                continue
            pk = tabs[t]
            if data is None:
                conn.execute(f"DELETE FROM {t} WHERE {pk} = ?", (rid,))
                continue
            data = dict(data)
            for child_col_parent in _parents(t):        # follow ids moved earlier in this push
                col, parent = child_col_parent
                moved = remap.get(parent, {}).get(str(data.get(col)))
                if moved is not None:
                    data[col] = moved
            savepoint = "sp"
            conn.execute(f"SAVEPOINT {savepoint}")
            try:
                if ch.get("new") and isinstance(rid, int):
                    key = (replica, t, rid, ch.get("made") or "")
                    sent = conn.execute(f"SELECT new FROM {RECEIPTS} WHERE replica = ? AND tbl = ? AND rid = ? "
                                        "AND made = ?", key).fetchone() if key[3] else None
                    if sent:
                        data[pk] = sent["new"]
                    elif cl.row(conn, t, pk, rid) is not None and (key[3] or not _from(conn, t, rid, replica)):
                        data[pk] = cl.free_id(conn, t, pk)
                    if data[pk] != rid:
                        remap.setdefault(t, {})[str(rid)] = data[pk]
                    if key[3] and not sent:
                        conn.execute(f"INSERT INTO {RECEIPTS} VALUES (?, ?, ?, ?, ?)", (*key, data[pk]))
                here, was = cl.row(conn, t, pk, data[pk]), ch.get("was")
                if here and was is not None:            # changed there: these fields. The rest stays as it is here
                    meant = {k: data[k] for k in was}
                    clash = any(here.get(k) not in (was[k], meant[k]) for k in set(was) & set(WATCHED.get(t, ())))
                    merged = {**here, **meant}
                    cl.upsert(conn, t, pk, merged)
                    if any(merged[k] != data.get(k) for k in merged):       # and it hears how the row stands now
                        conn.execute(f"INSERT INTO {cl.LOG}(tbl, rid, op) VALUES (?, ?, 'u')", (t, data[pk]))
                    if clash:
                        conn.execute("UPDATE versions SET clash = 1 WHERE id = "
                                     "(SELECT MAX(id) FROM versions WHERE tbl = ? AND rid = ?)", (t, data[pk]))
                else:
                    cl.upsert(conn, t, pk, data)
                conn.execute(f"RELEASE {savepoint}")
            except sqlite3.Error as e:
                conn.execute(f"ROLLBACK TO {savepoint}")
                conn.execute(f"RELEASE {savepoint}")
                remap.get(t, {}).pop(str(rid), None)
                rejected.append({"t": t, "id": rid, "error": str(e)})
        conn.execute(f"UPDATE {cl.STATE} SET origin = ''")
        trim(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"remap": remap, "rejected": rejected}


def _parents(table: str) -> list[tuple[str, str]]:
    """(column, parent table) for every id column of `table` that points at a parent."""
    return [(col, parent) for parent, kids in cl.FKS.items() for child, col in kids if child == table]


def _from(conn: sqlite3.Connection, table: str, rid, replica: str) -> bool:
    r = conn.execute(f"SELECT origin FROM {cl.LOG} WHERE tbl = ? AND rid = ? ORDER BY seq DESC LIMIT 1",
                     (table, rid)).fetchone()
    return bool(r) and r["origin"] == replica
