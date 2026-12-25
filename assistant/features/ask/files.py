"""Ask's chats as files on the hub computer (T35, Gil 2026-12-22).

Every chat is also kept as one readable Markdown file, in folders that are the
panel's folders, at a place chosen in Settings (`files_at`; default
`~/Documents/MACalendar Chats`). ONE WAY: the app writes the files and keeps
them in step with the panel; changing the files by hand changes nothing in the
app (Gil's pick: "app to disk only").

Three things this never does:

- It never deletes or overwrites a file it did not write. What it wrote is
  listed in `MANIFEST` in that folder, and only those are moved or removed. A
  file of yours with the same name makes the chat's file take a " (2)".
- It never writes outside the home folder, nor into a hidden one (`~/.ssh`,
  `~/.assistant_tools`): a paired phone can change the place, so the place is
  checked like any other input.
- It never stops the app: a disk that is full or a folder that went away is
  written in the log, and the chat itself, in Ask's own file, is untouched.

Only the hub writes, because only its API holds the chats: the place is a
folder on the hub computer, whichever device chose it.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading

log = logging.getLogger(__name__)

#: where the files go when Settings names no place
DEFAULT_PLACE = "~/Documents/MACalendar Chats"
#: the list of files this wrote, kept in the place itself
MANIFEST = ".macalendar-chats.json"
#: the longest file or folder name it makes
NAME_CHARS = 80
#: the longest place Settings takes
PLACE_CHARS = 300
#: how long after a change the files are brought up to date (several changes in a row are one write)
DELAY_S = 1.5

_BAD = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _home() -> str:
    return os.path.realpath(os.path.expanduser("~"))


def _bases() -> list[str]:
    """Where a place may be: under home; and, for a suite, beside its scratch place."""
    out = [_home()]
    if os.environ.get("MACALENDAR_ASK_FILES"):
        out.append(os.path.dirname(os.path.realpath(os.environ["MACALENDAR_ASK_FILES"])))
    return out


def checked_place(raw) -> str:
    """A place from Settings, or ValueError in fixed words. '' = the default."""
    place = str(raw or "").strip()
    if not place:
        return ""
    if len(place) > PLACE_CHARS or "\x00" in place:
        raise ValueError(f"the place is a folder of at most {PLACE_CHARS} characters")
    full = os.path.realpath(os.path.expanduser(place))
    if not os.path.isabs(os.path.expanduser(place)):
        raise ValueError("the place starts with ~ or /")
    base = next((b for b in _bases() if full == b or full.startswith(b + os.sep)), None)
    if base is None or full == base:
        raise ValueError("the place is a folder inside your home folder")
    if any(part.startswith(".") for part in os.path.relpath(full, base).split(os.sep)):
        raise ValueError("the place cannot be a hidden folder")
    return place


def place(s: dict) -> str | None:
    """The folder the files go in, or None when they are switched off."""
    if not s.get("files_on", True):
        return None
    try:
        chosen = checked_place(s.get("files_at") or "")
    except ValueError:
        return None                                  # a place that stopped being allowed: nothing is written
    return os.path.realpath(os.path.expanduser(chosen or os.environ.get("MACALENDAR_ASK_FILES") or DEFAULT_PLACE))


def safe(name: str, fallback: str) -> str:
    """A name every computer takes as one file or folder name."""
    n = " ".join(_BAD.sub(" ", str(name or "")).split()).strip(" .")[:NAME_CHARS].strip(" .")
    if not n or n.upper().split(".")[0] in _RESERVED:
        n = fallback
    return n


def render(chat: dict, turns: list[dict]) -> str:
    """One chat as Markdown: the title, when, then who said what."""
    lines = [f"# {chat.get('title') or 'New conversation'}", "",
             f"Started {str(chat.get('created_at') or '')[:16].replace('T', ' ')}", ""]
    for t in turns:
        if t.get("status") in ("removed", "thinking", "waiting") or not str(t.get("text") or "").strip():
            continue
        who = "You" if t.get("role") == "user" else "Ask"
        lines += [f"**{who}:**", "", str(t["text"]).strip(), ""]
    return "\n".join(lines).rstrip() + "\n"


def _folder_dirs(folders: list[dict]) -> dict[str, str]:
    """Each folder's path under the place ('' = the place itself). Two
    folders of one name side by side get " (2)"; a loop is cut at the top."""
    by_id = {f["id"]: f for f in folders}
    out: dict[str, str] = {"": ""}
    taken: dict[str, set] = {}

    def path(fid: str, seen: tuple = ()) -> str:
        if fid in out:
            return out[fid]
        f = by_id.get(fid)
        if f is None or fid in seen:
            return ""
        up = path(f["parent"], (*seen, fid)) if f["parent"] in by_id else ""
        name = safe(f["name"], "Folder")
        used = taken.setdefault(up, set())
        n, k = name, 2
        while n.casefold() in used:
            n, k = f"{name} ({k})", k + 1
        used.add(n.casefold())
        out[fid] = os.path.join(up, n) if up else n
        return out[fid]

    for f in sorted(folders, key=lambda f: (f.get("position", 0), f["id"])):
        path(f["id"])
    return out


def _load(base: str) -> dict:
    try:
        with open(os.path.join(base, MANIFEST), encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) and isinstance(got.get("chats"), dict) else {"chats": {}, "dirs": []}
    except (OSError, ValueError):
        return {"chats": {}, "dirs": []}


def _write(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def sync(st, s: dict) -> dict:
    """Bring the files up to date with the chats. Returns how many were
    written, moved and removed; {} when the files are switched off."""
    base = place(s)
    if base is None:
        return {}
    os.makedirs(base, exist_ok=True)
    man = _load(base)
    mine = {cid: dict(v) for cid, v in man["chats"].items() if isinstance(v, dict) and v.get("path")}
    ours = {v["path"] for v in mine.values()}
    dirs = _folder_dirs(st.folders())
    chats, _more = st.listing(folder=None, limit=1_000_000)
    stamps = st.stamps()
    done = {"written": 0, "moved": 0, "removed": 0}
    moved: set[str] = set()
    want: dict[str, dict] = {}
    used: set[str] = set()
    for ch in sorted(chats, key=lambda c: c["id"]):
        d = dirs.get(ch["folder"] or "", "")
        name = safe(ch["title"], "New conversation")
        rel, k = os.path.join(d, name + ".md"), 2
        while rel.casefold() in used or (rel not in ours and os.path.exists(os.path.join(base, rel))):
            rel, k = os.path.join(d, f"{name} ({k}).md"), k + 1
        used.add(rel.casefold())
        want[ch["id"]] = {"path": rel, "stamp": f"{ch['title']}|{stamps.get(ch['id'], '')}"}
    for cid, old in mine.items():                       # deleted, or moved
        new = want.get(cid)
        src = os.path.join(base, old["path"])
        if new is None or new["path"] != old["path"]:
            if not os.path.exists(src):
                continue
            if new is None:
                os.remove(src)
                done["removed"] += 1
            elif not os.path.exists(os.path.join(base, new["path"])):
                os.makedirs(os.path.dirname(os.path.join(base, new["path"])), exist_ok=True)
                os.replace(src, os.path.join(base, new["path"]))
                moved.add(cid)
                done["moved"] += 1
            else:                                        # its new name is another chat's old file: written afresh below
                os.remove(src)
    for cid, w in want.items():                          # new, or changed
        full = os.path.join(base, w["path"])
        same = mine.get(cid, {}).get("path") == w["path"] or cid in moved
        if same and mine.get(cid, {}).get("stamp") == w["stamp"] and os.path.exists(full):
            continue
        chat = st.chat(cid)
        if chat is None:
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        _write(full, render(chat, st.turns(cid)))
        done["written"] += 1
    for d in dirs.values():                              # every folder, empty ones too: the panel's shape
        if d:
            os.makedirs(os.path.join(base, d), exist_ok=True)
    made = sorted({*man.get("dirs", []), *(d for d in dirs.values() if d)}, key=lambda d: -d.count(os.sep))
    for d in made:                                       # folders it made that nothing is in any more
        full = os.path.join(base, d)
        if d not in dirs.values() and os.path.isdir(full) and not os.listdir(full):
            os.rmdir(full)
    _write(os.path.join(base, MANIFEST), json.dumps(
        {"about": "Written by MACalendar's Ask tab. It moves and removes only the files listed here.",
         "chats": want, "dirs": sorted(d for d in dirs.values() if d)}, ensure_ascii=False, indent=1))
    return done


_timer: threading.Timer | None = None
_timer_lock = threading.Lock()
_sync_lock = threading.Lock()


def soon(path: str) -> None:
    """Bring the files up to date shortly, in the background. Changes made
    close together are written once."""
    global _timer

    def run() -> None:
        from assistant.features.ask import settings as _settings
        from assistant.features.ask.store import Store
        if not os.path.exists(path):                    # never makes a store that is not there
            return
        try:
            with _sync_lock:
                st = Store(path)
                sync(st, _settings.settings(st))
        except Exception:  # noqa: BLE001 - the files are a copy: the chat itself is safe
            log.exception("Ask could not write its chats as files")

    with _timer_lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(DELAY_S, run)
        _timer.daemon = True
        _timer.start()
