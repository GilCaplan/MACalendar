"""History: what the assistant did, on which device, and how it was asked.

A READ VIEW, not a new record (TASKS 63, DEVQA Q97). Every command already
leaves a durable, per-user row in the command memory (`intent/memory.py`:
what was said, the result, every row it created or changed with the
before-state), and every phone reading the hub replaced leaves one in the
offline log (`offline/log.py`, with the differences). History joins the two;
`trace_bus.jsonl` is not used, because it is capped and calls itself
transient.

Each entry is shown, never acted on: its text is the user's own words and the
engine's reply, and the Mac and phone render it as plain text.
"""
from __future__ import annotations

import datetime as _dt
import time

#: How a command arrived. "prompt" is a command whose kind was not recorded
#: (older rows, the pending-queue retry, clients that do not say).
TYPES = ("voice", "text", "prompt")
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


def entries(days: int = 30, limit: int = 200, kind: str | None = None) -> list[dict]:
    """Newest first. `days` and `limit` are clamped; `kind` filters by TYPES.
    Raises ValueError for an unknown `kind` (the route turns it into a 400)."""
    if kind is not None and kind not in TYPES:
        raise ValueError("unknown kind")
    days = max(1, min(int(days), MAX_DAYS))
    limit = max(1, min(int(limit), MAX_LIMIT))
    from assistant.intent.memory import get_memory
    from assistant.pairing.addresses import server_name
    rows = get_memory().history(since_ts=time.time() - days * 86400, limit=limit)
    fixes = _fixes()
    hub = server_name()
    out = []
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
        })
    return out
