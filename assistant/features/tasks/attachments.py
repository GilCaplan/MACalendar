"""A task's files (Gil, 2026-12-02): they live on the HUB, the machine whose
API every device talks to, and every device lists them the same way.

Server side, a file is stored under the bound user's `todo_files/` folder as
`<task id>/<32 hex>`, a name this module MADE, never one taken from a request:
the name a person sees is kept beside it in the task's `attachments` column
(a JSON list of `{"id", "name", "size", "added"}`), cleaned of folders and
control characters. A request names a file only by that hex id, checked
against the task's own list, so no request can reach a path.

Client side, `todo.attachment_copies` picks one of two modes for every device:

    every_device   each device downloads every file and keeps it: opens offline
    on_demand      a file is fetched from the hub when it is opened

Either way the device keeps what it fetched in its own cache
(`attachment_cache/`, per user, `MACALENDAR_ATTACHMENT_CACHE`), the copy is
checked against the size the hub listed, and a file the hub no longer lists
is dropped from the cache.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import shutil
import unicodedata

DEFAULT_ROOT = os.path.expanduser("~/.assistant_tools/todo_files")
DEFAULT_CACHE = os.path.expanduser("~/.assistant_tools/attachment_cache")
#: one file, and a task's files together (the hub's disk is shared by everyone)
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILES_PER_TASK = 20
MAX_NAME = 120
MODES = ("every_device", "on_demand")
_ID = re.compile(r"[0-9a-f]{32}")


class AttachmentError(ValueError):
    """A sentence for the person; never carries what the request sent."""


class TooLarge(AttachmentError):
    """Over MAX_FILE_BYTES (a 413)."""


def root() -> str:
    from assistant.users import paths
    return paths.resolve(os.environ.get("MACALENDAR_TODO_FILES") or DEFAULT_ROOT)


def cache_root() -> str:
    from assistant.users import paths
    return paths.resolve(os.environ.get("MACALENDAR_ATTACHMENT_CACHE") or DEFAULT_CACHE)


def safe_name(name) -> str:
    """The name a person sees: no folders, no control characters, no leading
    dots, at most MAX_NAME characters (the extension kept), never empty."""
    base = re.split(r"[\\/]", str(name or ""))[-1]
    base = "".join(c for c in unicodedata.normalize("NFC", base) if unicodedata.category(c)[0] != "C")
    base = " ".join(base.split()).lstrip(".").strip()
    if len(base) > MAX_NAME:
        stem, dot, ext = base.rpartition(".")
        ext = ext[:16] if dot and stem else ""
        base = base[:MAX_NAME - len(ext) - (1 if ext else 0)].rstrip() + ("." + ext if ext else "")
    return base or "file"


def is_id(aid) -> bool:
    return isinstance(aid, str) and bool(_ID.fullmatch(aid))


def listed(todo: dict | None) -> list[dict]:
    """The task's files as stored; an old entry that is not one of ours (the
    retired Mac panel kept that Mac's own file paths here) is left out."""
    try:
        raw = json.loads((todo or {}).get("attachments") or "[]")
    except (TypeError, ValueError):
        return []
    return [{"id": a["id"], "name": safe_name(a.get("name")), "size": int(a.get("size") or 0),
             "added": str(a.get("added") or "")}
            for a in raw if isinstance(a, dict) and is_id(a.get("id"))] if isinstance(raw, list) else []


def _kept_others(todo: dict) -> list:
    """Entries that are not ours, kept as they are (never rewritten away)."""
    try:
        raw = json.loads(todo.get("attachments") or "[]")
    except (TypeError, ValueError):
        return []
    return [a for a in raw if not (isinstance(a, dict) and is_id(a.get("id")))] if isinstance(raw, list) else []


def _folder(todo_id: int) -> str:
    return os.path.join(root(), str(int(todo_id)))


def path_of(todo_id: int, aid: str) -> str:
    if not is_id(aid):
        raise AttachmentError("No such file.")
    return os.path.join(_folder(todo_id), aid)


def add(db, todo: dict, name, stream) -> dict:
    """Store one upload for this task; the stream is read at most one byte
    past the cap, so an oversized upload is refused without being kept."""
    have = listed(todo)
    if len(have) >= MAX_FILES_PER_TASK:
        raise AttachmentError(f"A task holds at most {MAX_FILES_PER_TASK} files.")
    data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise TooLarge(f"A file is at most {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if not data:
        raise AttachmentError("The file is empty.")
    aid = secrets.token_hex(16)
    folder = _folder(todo["id"])
    os.makedirs(folder, mode=0o700, exist_ok=True)
    tmp = os.path.join(folder, aid + ".part")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, os.path.join(folder, aid))
    entry = {"id": aid, "name": safe_name(name), "size": len(data),
             "added": datetime.datetime.now().isoformat(timespec="seconds")}
    db.update_todo(todo["id"], attachments=json.dumps(_kept_others(todo) + have + [entry]))
    return entry


def remove(db, todo: dict, aid: str) -> bool:
    have = listed(todo)
    if not any(a["id"] == aid for a in have):
        return False
    db.update_todo(todo["id"], attachments=json.dumps(_kept_others(todo) + [a for a in have if a["id"] != aid]))
    try:
        os.remove(path_of(todo["id"], aid))
    except FileNotFoundError:
        pass
    return True


def remove_all(todo_id: int) -> None:
    """A deleted task's files go with it."""
    shutil.rmtree(_folder(todo_id), ignore_errors=True)


def mode(cfg=None) -> str:
    if cfg is None:
        from assistant.config import load_config
        cfg = load_config()
    m = str(getattr(getattr(cfg, "todo", None), "attachment_copies", "") or "")
    return m if m in MODES else "on_demand"


def human_size(n: int) -> str:
    n = int(n or 0)
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


# ------------------------------------------------------------------ device cache

def cached_path(todo_id, entry: dict) -> str:
    """Where this device keeps its copy: `<cache>/<task>/<id>/<name>`, every
    part either a number, our hex id, or a cleaned name."""
    if not is_id(entry.get("id")) or not re.fullmatch(r"[\w:-]{1,64}", str(todo_id)):
        raise AttachmentError("No such file.")
    return os.path.join(cache_root(), str(todo_id).replace(":", "_"), entry["id"], safe_name(entry.get("name")))


def have_copy(todo_id, entry: dict) -> bool:
    p = cached_path(todo_id, entry)
    return os.path.isfile(p) and os.path.getsize(p) == int(entry.get("size") or -1)


def keep_copy(todo_id, entry: dict, data: bytes) -> str:
    if len(data) != int(entry.get("size") or -1):
        raise AttachmentError("The file did not arrive whole; try again.")
    p = cached_path(todo_id, entry)
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    tmp = p + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, p)
    return p


def prune(todo_id, entries: list[dict]) -> None:
    """Drop this device's copies of files the hub no longer lists for the task."""
    folder = os.path.dirname(os.path.dirname(cached_path(todo_id, {"id": "0" * 32, "name": "x"})))
    keep = {e["id"] for e in entries if is_id(e.get("id"))}
    if os.path.isdir(folder):
        for aid in os.listdir(folder):
            if aid not in keep:
                shutil.rmtree(os.path.join(folder, aid), ignore_errors=True)
