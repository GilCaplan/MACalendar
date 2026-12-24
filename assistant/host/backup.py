"""Copies of everything the app keeps, made without anyone asking.

    python -m assistant.host.backup              # what there is
    python -m assistant.host.backup make         # one now
    python -m assistant.host.backup restore NAME

One a day from the update timer (`auto_update`), and one before each update of
this computer. A copy is taken with SQLite's own backup, so a write in the middle
cannot tear it, and it counts only once every file in it has opened and passed
SQLite's check. The day's copy goes to the Mac too: a disk that dies takes its
backups with it.
"""
from __future__ import annotations

import datetime as _dt
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing

from assistant import checkpoint
from assistant.db import health
from assistant.users import paths

#: Built again from the photos and the documents themselves, and large.
REBUILT = {"photos.db", "translate_cache.db"}
DAYS, WEEKS, EXTRA = 7, 4, 3


def folder() -> pathlib.Path:
    return pathlib.Path(paths.root()) / "backups"


def _copy(src, dst) -> None:
    with closing(sqlite3.connect(src, timeout=30)) as a, closing(sqlite3.connect(dst, timeout=30)) as b:
        a.backup(b)
        (said,) = b.execute("PRAGMA quick_check(1)").fetchone()
    if said != "ok":
        raise sqlite3.DatabaseError(f"the copy of {os.path.basename(src)} does not check out: {said}")


def make(name: str = "") -> pathlib.Path | None:
    """Every user's stores, and the settings files beside them; None on a computer with no user yet."""
    done = folder() / (name or _dt.date.today().isoformat())
    part = folder() / f".{done.name}"
    folder().mkdir(mode=0o700, parents=True, exist_ok=True)       # nobody else on the computer
    shutil.rmtree(part, ignore_errors=True)
    for home in (pathlib.Path(paths.root()) / "users").glob("*/"):
        (part / home.name).mkdir(parents=True, mode=0o700)
        for f in home.iterdir():
            if f.suffix == ".db" and f.name not in REBUILT:
                _copy(f, part / home.name / f.name)
            elif f.suffix == ".json":
                shutil.copy2(f, part / home.name / f.name)
    if not part.is_dir():
        return None
    shutil.rmtree(done, ignore_errors=True)
    part.rename(done)
    prune()
    return done


def names() -> list[str]:
    """The copies there are, newest first."""
    there = [p for p in folder().glob("[!.]*/")]
    return [p.name for p in sorted(there, key=lambda p: p.stat().st_mtime, reverse=True)]


def prune() -> None:
    """Keep the last week, four Sundays, and the latest few made for a reason."""
    dated = sorted((n for n in names() if n[:2] == "20"), reverse=True)
    sundays = [n for n in dated if _dt.date.fromisoformat(n).weekday() == 6]
    keep = {*dated[:DAYS], *sundays[:WEEKS], *[n for n in names() if n[:2] != "20"][:EXTRA]}
    for n in names():
        if n not in keep:
            shutil.rmtree(folder() / n)


def daily(cfg, run=subprocess.run, notify=lambda title, body: None) -> str:
    """Today's copy if there is none yet, sent to the Mac; "" when there was."""
    today = folder() / _dt.date.today().isoformat()
    if today.is_dir() or not make():
        return ""
    checkpoint.prune()
    if _dt.date.today().weekday() == 6:                    # once a week: what does not add up in it
        odd = [line for db in today.glob("*/calendar.db") for line in health.problems(str(db))]
        if odd:
            notify("MACalendar: things to look at in your data", ". ".join(odd))
    if not cfg.mac_host:
        return "copied"
    key = os.path.expanduser(cfg.mac_key)
    sent = run(["rsync", "-a", "--delete", "--exclude", ".*", "-e", f"ssh -i {key} -o BatchMode=yes -o ConnectTimeout=10",
                f"{folder()}/", f"{cfg.mac_host}:.assistant_tools/backups/"], capture_output=True, text=True, timeout=900)
    return "copied, and sent to the Mac" if sent.returncode == 0 else "copied here; the Mac could not be reached"


def restore(name: str, user_id: str) -> str:
    """Put one user's stores back as they were in `name`; the name of the copy
    made of today's first. Written INTO the live files, so an open app reads the old
    rows at its next look, and the calendar gets a new mark (`changelog.new_mark`)
    so that every other device takes it whole instead of adding to what it has."""
    src = folder() / os.path.basename(name) / user_id
    if name not in names() or not src.is_dir():
        raise FileNotFoundError(f"no backup called {name}")
    safety = make(f"before-restore-{_dt.datetime.now():%Y%m%d-%H%M%S}").name
    home = pathlib.Path(paths.user_dir(user_id))
    for f in src.iterdir():
        if f.suffix == ".db":
            _copy(f, home / f.name)
        else:
            shutil.copy2(f, home / f.name)
    from assistant.db import CalendarDB
    from assistant.sync import changelog
    CalendarDB(str(home / "calendar.db"))                 # an older layout is brought up to this code's
    with closing(changelog.connect(str(home / "calendar.db"))) as conn:
        changelog.new_mark(conn)
    return safety


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["make"]:
        print(make() or "Nothing to copy yet.")
    elif argv[:1] == ["restore"] and len(argv) == 2:
        user = os.path.basename(os.path.dirname(paths.personal_store("calendar.db", paths.root())))
        print(f"Restored {argv[1]}. What was there before is kept as {restore(argv[1], user)}.")
    else:
        print("\n".join(names()) or "No backups yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
