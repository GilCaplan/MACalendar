"""The replica's half: keep this machine's file in step with the hub.

The file stays the source the window and the engine read and write, so the
Mac works with the hub away. Its triggers queue every local write; `push`
sends them (within a second of the write), `pull` brings the hub's (the
phone's, the PC's) every few seconds. Order matters and is fixed: push, then
pull — a row still waiting to go up is never overwritten by the hub's older
copy of it.

`transport(method, path, body) -> dict` is the only door to the network, so
the tests drive a real hub through Flask's test client.
"""
from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable
from urllib.parse import quote

from assistant.sync import changelog as cl

logger = logging.getLogger(__name__)

Transport = Callable[[str, str, "dict | None"], dict]
BATCH = 500


class Replica:
    def __init__(self, path: str, name: str, transport: Transport, urls: list[str] | None = None):
        self.path = path
        self.name = name
        self.transport = transport
        #: Where a phone can reach this machine; told to the hub on every pull,
        #: so the hub can offer it as the phone's backup (DEVQA Q96).
        self.urls = list(urls or [])

    # ------------------------------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        conn = cl.connect(self.path)
        cl.install(conn)
        return conn

    def cursor(self) -> int | None:
        conn = self._conn()
        try:
            (c,) = conn.execute(f"SELECT cursor FROM {cl.STATE}").fetchone()
            return c
        finally:
            conn.close()

    def _mark(self) -> int:
        """Which life of the hub's calendar this copy follows; 0 = never told."""
        conn = self._conn()
        try:
            return conn.execute("PRAGMA application_id").fetchone()[0]
        finally:
            conn.close()

    def aside(self) -> list[dict]:
        """The rows that did not get across, newest first: {t, id, way, why, at, title}."""
        conn = self._conn()
        try:
            tabs, out = cl.tables(conn), []
            for r in conn.execute(f"SELECT * FROM {cl.ASIDE} ORDER BY at DESC").fetchall():
                row = cl.row(conn, r["tbl"], tabs[r["tbl"]], r["rid"]) if r["tbl"] in tabs else None
                out.append({"t": r["tbl"], "id": r["rid"], "way": r["way"], "why": r["why"], "at": r["at"],
                            "title": str((row or {}).get("title") or (row or {}).get("name") or "")})
            return out
        finally:
            conn.close()

    def pending(self) -> int:
        conn = self._conn()
        try:
            (n,) = conn.execute(f"SELECT COUNT(DISTINCT tbl || ':' || rid) FROM {cl.LOG} "
                                f"WHERE origin = ''").fetchone()
            return n
        finally:
            conn.close()

    # ------------------------------------------------------------------
    def push(self) -> int:
        """Send what was written here and not yet acknowledged. Returns how many rows."""
        conn = self._conn()
        try:
            tabs = cl.tables(conn)
            rows = conn.execute(
                f"SELECT tbl, rid, MAX(seq) AS seq, MAX(op = 'i') AS new, "
                f"MIN(CASE WHEN op = 'i' THEN at END) AS made, MIN(CASE WHEN was IS NOT NULL THEN seq END) AS first FROM {cl.LOG} "
                f"WHERE origin = '' GROUP BY tbl, rid ORDER BY MIN(seq) LIMIT ?", (BATCH,)).fetchall()
            if not rows:
                return 0
            changes, sent = [], []
            for r in rows:
                sent.append((r["tbl"], r["rid"], r["seq"]))
                if r["tbl"] not in tabs:
                    continue
                data = cl.row(conn, r["tbl"], tabs[r["tbl"]], r["rid"])
                if data is None and r["new"]:
                    continue                    # made and deleted here; the hub never knew
                ch = {"t": r["tbl"], "id": r["rid"], "row": data, "new": bool(r["new"]), "made": r["made"]}
                if r["first"] and data and not r["new"]:       # only what changed here is meant, and from what
                    (was,) = conn.execute(f"SELECT was FROM {cl.LOG} WHERE seq = ?", (r["first"],)).fetchone()
                    ch["was"] = {k: v for k, v in json.loads(was).items() if k in data and data[k] != v}
                changes.append(ch)
            reply = self.transport("POST", "/sync/push", {"replica": self.name, "changes": changes}) \
                if changes else {"remap": {}, "rejected": []}
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(f"UPDATE {cl.STATE} SET mute = 1")
                for t, rid, seq in sent:
                    conn.execute(f"DELETE FROM {cl.LOG} WHERE tbl = ? AND rid = ? AND seq <= ? AND origin = ''",
                                 (t, rid, seq))
                    cl.set_aside(conn, t, rid, "up")
                for rej in reply.get("rejected") or []:
                    cl.set_aside(conn, rej.get("t"), rej.get("id"), "up", str(rej.get("error") or "refused"))
                for t, moves in (reply.get("remap") or {}).items():
                    for old, new in moves.items():
                        self._move(conn, t, tabs[t], _id(old), new)
                conn.execute(f"UPDATE {cl.STATE} SET mute = 0")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            for rej in reply.get("rejected") or []:
                logger.warning("sync: the hub refused %s %s: %s", rej.get("t"), rej.get("id"), rej.get("error"))
            return len(changes)
        finally:
            conn.close()

    def pull(self, wait: float = 0) -> int:
        """Bring in the hub's changes. Returns how many rows changed here.
        `wait`: let the hub hold the first answer until it has something new
        (at most that many seconds); later pages of a long answer never wait."""
        n, whole = 0, False
        while True:
            conn = self._conn()
            try:
                ours = cl.layout(conn)
                (kept,) = conn.execute(f"SELECT layout FROM {cl.STATE}").fetchone()
            finally:
                conn.close()
            # A column one side did not have was dropped on the way and never asked for
            # again: when either layout changes, everything is read once more.
            whole = whole or kept.partition("/")[0] != ours
            since = None if whole else self.cursor()
            q = f"/sync/pull?replica={quote(self.name)}" + (f"&since={since}" if since is not None else "")
            q += f"&mark={self._mark()}"
            if wait and since is not None:
                q += f"&wait={wait:g}"
                wait = 0
            q += "".join(f"&url={quote(u, safe='')}" for u in self.urls)
            reply = self.transport("GET", q, None)
            both = f"{ours}/{reply.get('layout', '')}"
            if not whole and not reply.get("snapshot") and both != kept:
                whole = True
                continue
            n += self._apply(reply, both)
            if not reply.get("more"):
                return n

    def sync(self) -> tuple[int, int]:
        return self.push(), self.pull()

    # ------------------------------------------------------------------
    def _apply(self, reply: dict, layout: str = "") -> int:
        conn = self._conn()
        try:
            tabs = cl.tables(conn)
            pending = {(r["tbl"], r["rid"]): r["new"] for r in conn.execute(
                f"SELECT tbl, rid, MAX(op = 'i') AS new FROM {cl.LOG} WHERE origin = '' GROUP BY tbl, rid")}
            n = 0
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(f"UPDATE {cl.STATE} SET mute = 1")
                if reply.get("snapshot"):
                    refused = {(r["tbl"], r["rid"]) for r in conn.execute(f"SELECT tbl, rid FROM {cl.ASIDE} WHERE way = 'up'")}
                    incoming = []
                    for t, rows in (reply.get("tables") or {}).items():
                        if t not in tabs:
                            continue
                        pk = tabs[t]
                        keep = {r[pk] for r in rows}
                        for (rid,) in conn.execute(f"SELECT {pk} FROM {t}").fetchall():
                            if rid not in keep and (t, rid) not in pending and (t, rid) not in refused:
                                conn.execute(f"DELETE FROM {t} WHERE {pk} = ?", (rid,))
                                n += 1
                        incoming += [(t, r[pk], r) for r in rows]
                else:
                    incoming = [(c["t"], c["id"], c["row"]) for c in reply.get("changes") or []
                                if c["t"] in tabs]
                for t, rid, data in incoming:
                    pk = tabs[t]
                    if (t, rid) in pending:
                        if not pending[(t, rid)]:
                            continue            # edited here, not yet pushed: ours goes up next
                        # Created here, and the hub gave the same id to another row.
                        self._move(conn, t, pk, rid, cl.free_id(conn, t, pk) if isinstance(rid, int) else None)
                        pending.pop((t, rid))
                    conn.execute("SAVEPOINT one")       # one bad row used to stop every row, for good
                    try:
                        if data is None:
                            conn.execute(f"DELETE FROM {t} WHERE {pk} = ?", (rid,))
                        else:
                            cl.make_way(conn, t, pk, data)
                            cl.upsert(conn, t, pk, data)
                        cl.set_aside(conn, t, rid, "down")
                        n += 1
                    except sqlite3.Error as e:
                        conn.execute("ROLLBACK TO one")
                        cl.set_aside(conn, t, rid, "down", str(e))
                        logger.warning("sync: %s %s could not be brought in: %s", t, rid, e)
                    conn.execute("RELEASE one")
                conn.execute(f"UPDATE {cl.STATE} SET mute = 0, cursor = ?", (reply.get("cursor"),))
                if reply.get("snapshot"):
                    conn.execute(f"UPDATE {cl.STATE} SET layout = ?", (layout,))
                if reply.get("mark"):
                    cl.new_mark(conn, reply["mark"])
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            return n
        finally:
            conn.close()

    def _move(self, conn: sqlite3.Connection, table: str, pk: str, old, new) -> None:
        """Renumber a row this machine made; whatever already sits at `new`
        (another of our unsent rows) moves out of the way first."""
        if new is None or old == new:
            return
        if cl.row(conn, table, pk, new) is not None:
            self._move(conn, table, pk, new, cl.free_id(conn, table, pk))
        cl.renumber(conn, table, pk, old, new)

    # ------------------------------------------------------------------
    def reconcile_plan(self) -> dict:
        """First sync of a file that already has a life of its own: compare it
        with the hub's and say, per table, what each side has that the other lacks."""
        snap = self.transport("GET", f"/sync/pull?replica={self.name}", None)
        conn = self._conn()
        try:
            tabs = cl.tables(conn)
            plan = {"snapshot": snap, "tables": {}}
            for t, pk in tabs.items():
                hub_rows = {r[pk]: r for r in snap["tables"].get(t, [])}
                tokens = {r.get("client_token"): r[pk] for r in hub_rows.values() if r.get("client_token")}
                same = 0
                push, take, collide, edited = [], [], [], []
                local = {r[pk]: dict(r) for r in conn.execute(f"SELECT * FROM {t}")}
                for rid, mine in local.items():
                    theirs = hub_rows.get(rid)
                    if mine.get("client_token") and tokens.get(mine["client_token"]) not in (None, rid):
                        edited.append(rid)          # one row under two ids: the hub's wins
                    elif theirs is None:
                        push.append(rid)
                    elif _same(mine, theirs):
                        same += 1
                    elif _created(mine) and _created(theirs) and _created(mine) != _created(theirs):
                        collide.append(rid)         # two different rows that took the same id
                    else:
                        edited.append(rid)          # one row, changed on both: the hub's wins
                take = [rid for rid in hub_rows if rid not in local]
                if push or take or collide or edited:
                    plan["tables"][t] = {"same": same, "mac_only": push, "hub_only": take,
                                         "different_rows_same_id": collide, "edited_both": edited}
            return plan
        finally:
            conn.close()

    def reconcile(self, plan: dict, backup: bool = True) -> None:
        """Send what only this machine has (and rows that only share an id),
        then become an exact copy of the hub."""
        if backup:
            shutil.copy2(self.path, self.path + time.strftime(".bak-sync-%Y%m%d-%H%M%S"))
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(f"DELETE FROM {cl.LOG} WHERE origin = ''")
            for t, p in plan["tables"].items():
                for rid in p["mac_only"] + p["different_rows_same_id"]:
                    conn.execute(f"INSERT INTO {cl.LOG}(tbl, rid, op) VALUES (?, ?, 'i')", (t, rid))
            conn.execute(f"UPDATE {cl.STATE} SET cursor = NULL")
            conn.execute("COMMIT")
        finally:
            conn.close()
        while self.push():
            pass
        # Nothing is pending now, so the snapshot replaces every row it names.
        self.pull()


def _id(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def _same(a: dict, b: dict) -> bool:
    return all(a[k] == b[k] for k in a.keys() & b.keys())


def _created(r: dict):
    return r.get("created_at") or r.get("pressed_at") or r.get("start_time")


# ----------------------------------------------------------------------
# The background loop, started by the API server when `sync.hub` is set.
# ----------------------------------------------------------------------

THREAD_NAME = "macalendar-replica-sync"
#: How long a pull lets the hub hold it while nothing changes (the hub caps it at 55).
PULL_WAIT = 50.0
_started = False
_lock = threading.Lock()
status: dict = {"hub": "", "ok": None, "last_ok": None, "error": "", "pending": 0}


def report() -> dict:
    """How this computer stands with its hub (`GET /sync/status`, Settings ▸ Server)."""
    from assistant.config import load_config
    from assistant.db import get_db
    cfg = load_config()
    if not cfg.sync.hub:
        return {"role": "hub"}
    rep = Replica(get_db().path, cfg.sync.replica_name, transport=None)
    out = {"role": "replica", "hub": cfg.sync.hub, "ok": bool(status.get("ok")), "last_ok": status.get("last_ok"),
           "error": status.get("error") or "", "cursor": rep.cursor(), "pending": rep.pending(), "aside": rep.aside()}
    return {**out, "text": in_words(out)}


def in_words(s: dict) -> str:
    """One line for Settings, from what `/sync/status` answers."""
    when = f" since {time.strftime('%d %b %H:%M', time.localtime(s['last_ok']))}" if s.get("last_ok") else ""
    said = "In step with the main computer." if s.get("ok") else f"Not in step{when}: {s.get('error') or 'starting'}."
    if s.get("pending"):
        said += f" {s['pending']} changes wait to go up."
    if s.get("aside"):
        named = ", ".join(a["title"] or a["t"] for a in s["aside"][:3])
        said += f" Couldn't sync {len(s['aside'])}: {named}{'…' if len(s['aside']) > 3 else ''} ({s['aside'][0]['why']})."
    return said


def http_transport(hub: str, api_key: str = "", timeout: float = 10) -> Transport:
    import requests
    base = hub.rstrip("/")
    if not base.startswith("http"):
        base = "http://" + base
    headers = {"X-API-Key": api_key} if api_key else {}

    def call(method: str, path: str, body: dict | None) -> dict:
        # A pull that asks the hub to wait gets that long on top of the usual timeout.
        from urllib.parse import parse_qs, urlsplit
        try:
            waits = float(parse_qs(urlsplit(path).query).get("wait", ["0"])[0])
        except ValueError:
            waits = 0.0
        r = requests.request(method, base + path, json=body, headers=headers, timeout=timeout + waits)
        r.raise_for_status()
        return r.json()
    return call


def start_background(cfg) -> bool:
    """Run push/pull forever for the calendar this process serves by default.

    Started whether or not `sync.hub` is set: it idles until it is, and the
    config is re-read each cycle (at most twice a minute when sending), so
    pointing a machine at a hub (or back) needs no restart."""
    global _started
    with _lock:
        if _started:
            return False
        _started = True

    # Two loops (2026-12-01, Gil: "sync only after some action"). SENDING
    # looks at this machine's own outbox once a second, a local read with no
    # network unless something is waiting. RECEIVING keeps one pull open that
    # the hub answers the moment it has something new (or after PULL_WAIT
    # with nothing), so an idle Mac asks about once a minute, not every 3 s.
    from assistant.config import load_config
    from assistant.db import get_db

    def _replica(c, urls) -> Replica:
        import socket
        return Replica(get_db().path, c.sync.replica_name or socket.gethostname(),
                       http_transport(c.sync.hub, c.sync.api_key), urls=urls)

    def _failed(c, e) -> None:
        if status.get("ok") is not False or status.get("error") != str(e)[:200]:
            away = isinstance(e, OSError) and getattr(e, "response", None) is None
            logger.warning("sync: %s %s (%s) — working from this computer's copy", c.sync.hub,
                           "could not be reached" if away else "was reached, but the sync failed", e)
        status.update(ok=False, error=str(e)[:200])

    def _send() -> None:
        c, read_at, backoff = None, 0.0, 1.0
        while True:
            if c is None or time.time() - read_at > 30:   # config: twice a minute, not every tick
                c, read_at = load_config(), time.time()
            if not c.sync.hub:
                time.sleep(5)
                continue
            try:
                rep = _replica(c, [])
                if rep.cursor() is not None and rep.pending():
                    rep.push()
                    status.update(pending=rep.pending())
                backoff = 1.0
                time.sleep(1.0)
            except Exception as e:  # noqa: BLE001 — the loop must outlive the hub being away
                _failed(c, e)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60.0)

    def _receive() -> None:
        from assistant.pairing.addresses import candidate_urls
        backoff = 1.0
        urls, urls_at = [], 0.0
        while True:
            c = load_config()
            if not c.sync.hub:
                time.sleep(5)
                continue
            if time.time() - urls_at > 300:     # addresses change (Wi-Fi, tailnet); asking costs a CLI call
                try:
                    urls = candidate_urls(int(c.sync.port or 8080))
                except Exception:  # noqa: BLE001 — no address is no reason to stop syncing
                    urls = []
                urls_at = time.time()
            rep = _replica(c, urls)
            status["hub"] = c.sync.hub
            try:
                if rep.cursor() is None:
                    # Never synced: do not guess. `python -m assistant.sync reconcile`
                    # shows the merge and makes it; until then nothing moves.
                    status.update(ok=False, error="first sync not done — run `python -m assistant.sync reconcile`")
                    time.sleep(30)
                    continue
                t0 = time.monotonic()
                got = rep.pull(wait=PULL_WAIT)
                if not status.get("ok"):
                    logger.info("sync: in step with %s", c.sync.hub)
                status.update(ok=True, last_ok=time.time(), error="", pending=rep.pending())
                backoff = 1.0
                if not got and time.monotonic() - t0 < 1.0:
                    # An older hub answers at once instead of waiting: keep its old pace.
                    time.sleep(c.sync.pull_seconds)
            except Exception as e:  # noqa: BLE001 — the loop must outlive the hub being away
                _failed(c, e)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60.0)

    threading.Thread(target=_send, daemon=True, name=THREAD_NAME + "-send").start()
    threading.Thread(target=_receive, daemon=True, name=THREAD_NAME).start()
    if cfg.sync.hub:
        logger.info("Replica sync started → %s", cfg.sync.hub)
    return True
