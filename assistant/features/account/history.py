"""History: what the assistant did, on which device, and how it was asked.

A READ VIEW, not a new record (TASKS 63, DEVQA Q97). Every command already
leaves a durable, per-user row in the command memory (`intent/memory.py`:
what was said, the result, every row it created or changed with the
before-state), and every phone reading the hub replaced leaves one in the
offline log (`offline/log.py`, with the differences). History joins the two,
plus what was done by hand or by upload, which never passes the engine and so
has its own small table in the person's calendar file (`activity.py`, 63d).
`trace_bus.jsonl` is not used, because it is capped and calls itself
transient.

Each entry is shown, never acted on: its text is the user's own words and the
engine's reply, and the Mac and phone render it as plain text.
"""
from __future__ import annotations

import datetime as _dt
import logging
import time

#: How it arrived. "prompt" is a command whose kind was not recorded (older
#: rows, the pending-queue retry, clients that do not say); "manual" was done
#: by hand in an editor, "upload" came in a JSON upload (`activity.py`).
TYPES = ("voice", "text", "prompt", "manual", "upload", "photo_search")
#: Rows of the activity table, not commands ("photo_search": a Photo Finder
#: request, said = what was typed, did = how many photos it found).
ACTIVITY_TYPES = ("manual", "upload", "photo_search")
_DONE = {"created": "Created", "changed": "Changed", "deleted": "Deleted",
         "completed": "Completed", "reopened": "Reopened"}
_NOUN = {"event": "event", "todo": "to-do"}
logger = logging.getLogger(__name__)

MAX_DAYS = 365
MAX_LIMIT = 500


def device_label(source: str, device: str) -> str:
    """The name a person knows the device by. A verified id is looked up in
    the enrolment registry; an isolated (unverified or revoked) stream is
    named as such, never as the device it claimed to be."""
    from assistant import device_identity, model_protocol
    dev = (device or "").strip()
    # The stream key's three tiers (model_protocol.stream_key):
    # `src:<issued id>` verified, `src:untrusted:<hash>`, `src:anon:<…>`.
    if ":untrusted:" in dev:
        return "Unverified device"
    if ":anon:" in dev or not dev:
        return device_identity.label(source)
    issued = dev.split(":", 1)[1] if ":" in dev else dev
    entry = model_protocol.devices().get(issued)
    if entry and entry.get("label"):
        return device_identity.clean_name(entry["label"]) or device_identity.label(source)
    return device_identity.label(source)


def _fixes() -> dict[int, dict]:
    """memory_id -> what the hub changed when it re-read a phone's command."""
    from assistant.offline import log
    out: dict[int, dict] = {}
    for row in log.rows():
        mid = row.get("memory_id")
        if row.get("verdict") != "changed" or not isinstance(mid, int):
            continue
        out[mid] = {"phone_said": row.get("phone_text") or "",
                    "hub_said": row.get("mac_text") or "",
                    "differences": row.get("differences") or {}}
    return out


def _activity(since: float, limit: int) -> list[dict]:
    """What was done by hand or by upload, as History entries. Their ids are
    NEGATIVE (the table's own, sign flipped): a command's id is positive, so
    the two never collide in a client that keys rows by id."""
    from assistant.db import get_db
    try:
        rows = get_db().get_activity(since=since, limit=limit)
    except Exception:            # noqa: BLE001 — a missing table never hides the commands
        logger.debug("History: no activity rows", exc_info=True)
        return []
    out = []
    for a in rows:
        if a.get("source") == "test" or a.get("kind") not in ACTIVITY_TYPES:
            continue
        if a.get("kind") == "photo_search":
            from assistant.features.account.activity import photo_search_parts
            found, text = photo_search_parts(a.get("what") or "")
            out.append({
                "id": -int(a["id"]),
                "at": _dt.datetime.fromtimestamp(float(a["at"])).astimezone().isoformat(timespec="seconds"),
                "_ts": float(a["at"]),
                "type": "photo_search",
                "device": a.get("machine") or device_label(a.get("source") or "", a.get("device") or ""),
                "said": text,
                "did": f"Photo search: {found} photo{'' if found == 1 else 's'} found",
                "ok": True, "changes": [], "fixed": None,
            })
            continue
        rid = a.get("event_id") if a.get("record_type") == "event" else a.get("todo_id")
        out.append({
            "id": -int(a["id"]),
            "at": _dt.datetime.fromtimestamp(float(a["at"])).astimezone().isoformat(timespec="seconds"),
            "_ts": float(a["at"]),
            "type": a["kind"],
            "device": a.get("machine") or device_label(a.get("source") or "", a.get("device") or ""),
            "said": "",
            "did": f"{_DONE.get(a.get('action'), 'Changed')} "
                   f"{_NOUN.get(a.get('record_type'), 'item')}: {a.get('what') or ''}".strip(),
            "ok": True,
            "changes": [{"record_type": a.get("record_type"), "record_id": rid,
                         "action": a.get("action")}] if rid is not None else [],
            "fixed": None,
        })
    return out


def entries(days: int = 30, limit: int = 200, kind: str | None = None) -> list[dict]:
    """Newest first. `days` and `limit` are clamped; `kind` filters by TYPES.
    Raises ValueError for an unknown `kind` (the route turns it into a 400)."""
    if kind is not None and kind not in TYPES:
        raise ValueError("unknown kind")
    days = max(1, min(int(days), MAX_DAYS))
    limit = max(1, min(int(limit), MAX_LIMIT))
    from assistant.intent.memory import get_memory
    from assistant.pairing.addresses import server_name
    since = time.time() - days * 86400
    rows = [] if kind in ACTIVITY_TYPES else \
        get_memory().history(since_ts=since, limit=limit)
    fixes = _fixes() if rows else {}
    hub = server_name()
    out = []
    if kind not in ("voice", "text", "prompt"):
        out.extend(a for a in _activity(since, limit) if kind is None or a["type"] == kind)
    for r in rows:
        typ = r.get("input") if r.get("input") in ("voice", "text") else "prompt"
        if kind is not None and typ != kind:
            continue
        fix = fixes.get(int(r["id"]))
        out.append({
            "id": r["id"],
            "at": _dt.datetime.fromtimestamp(r["ts"]).astimezone().isoformat(timespec="seconds"),
            "type": typ,
            "device": device_label(r.get("source") or "", r.get("device") or ""),
            "said": r.get("transcript") or "",
            "did": r.get("result") or "",
            "ok": bool(r.get("success")),
            "changes": [{"record_type": c["record_type"], "record_id": c["record_id"],
                         "action": c["action"]} for c in r.get("records") or []],
            "fixed": dict(fix, by=hub) if fix else None,
            "_ts": float(r["ts"]),
        })
    out.sort(key=lambda e: e["_ts"], reverse=True)
    for e in out:
        del e["_ts"]
    return out[:limit]
