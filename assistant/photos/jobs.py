"""A picture search that reports its steps WHILE it runs (Gil, 2026-12-05:
"show user progress of search at each step").

A search started with `job=1` answers at once with a job id; the work runs on
a thread of its own, in the asking person's context, appending a line per step;
`GET /photos/search/jobs/<id>` answers what is done so far and, at the end, the
result. Polling, not a stream, so the PC and the phone read it with the plain
requests they already make. Jobs live in memory, belong to who started them,
and are dropped a few minutes after they finish.
"""
from __future__ import annotations

import contextvars
import threading
import time
import uuid

#: finished jobs are kept this long for the last poll, then dropped
KEEP_S = 300
#: at most this many jobs at once; the oldest finished ones go first
MAX_JOBS = 50

_lock = threading.Lock()
_jobs: dict[str, dict] = {}


def _owner() -> str:
    from assistant import users
    return str(users.current() or "")


def _prune(now: float) -> None:
    for jid in [j for j, v in _jobs.items() if v["done"] and now - v["ended"] > KEEP_S]:
        _jobs.pop(jid, None)
    while len(_jobs) >= MAX_JOBS:
        oldest = min(_jobs, key=lambda j: (not _jobs[j]["done"], _jobs[j]["started"]))
        _jobs.pop(oldest, None)


def start(work) -> str:
    """Run `work(emit)` on its own thread; it returns (status, payload).
    `emit(text)` adds a step. The person's context goes with it."""
    jid = uuid.uuid4().hex
    now = time.time()
    with _lock:
        _prune(now)
        _jobs[jid] = {"owner": _owner(), "steps": [], "done": False, "status": 0, "result": None,
                      "started": now, "ended": 0.0}

    def emit(text: str) -> None:
        with _lock:
            if jid in _jobs:
                _jobs[jid]["steps"].append(str(text))

    def run() -> None:
        try:
            status, payload = work(emit)
        except Exception:                      # noqa: BLE001 - a job says it failed, never hangs
            status, payload = 500, {"error": "The search stopped with an error.", "code": 500}
        with _lock:
            if jid in _jobs:
                _jobs[jid].update(done=True, status=status, result=payload, ended=time.time())

    ctx = contextvars.copy_context()
    threading.Thread(target=lambda: ctx.run(run), daemon=True, name=f"photo-search-{jid[:8]}").start()
    return jid


def get(jid: str) -> dict | None:
    """What the job has done so far; None for an unknown job or someone else's."""
    with _lock:
        j = _jobs.get(str(jid))
        if j is None or j["owner"] != _owner():
            return None
        out = {"steps": list(j["steps"]), "done": j["done"]}
        if j["done"]:
            out["status"], out["result"] = j["status"], j["result"]
        return out
