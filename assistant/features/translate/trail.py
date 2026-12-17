"""What the chain did, kept so the tab can show it: the document's STEPS, live
while it runs, and each sentence's own TRAIL once it is done.

A step is {"id", "label", "state", "detail", "secs", "started"}; `state` is
waiting, running, done or skipped, and `started` the wall-clock second it
began, which with the job's done/total gives the time left. The list is told to `on_change` whenever a step
starts or ends, so a job can store it and the tab can draw it as it moves.
"""
from __future__ import annotations

import time
from collections.abc import Callable

# In the order the chain runs them. A step a document does not need is
# "skipped", never left out, so every document draws the same row.
STEPS = (
    ("read", "Read"),
    ("language", "Language"),
    ("keep", "Already done"),
    ("terms", "Abbreviations"),
    ("subject", "Subject"),
    ("translate", "Translate"),
    ("check", "Check"),
    ("retry", "Try again"),
    ("rebuild", "Rebuild"),
    ("verify", "Check the file"),
)


class Steps:
    def __init__(self, on_change: Callable[[list[dict]], None] | None = None):
        self.on_change = on_change
        self.steps = [{"id": k, "label": label, "state": "waiting", "detail": "", "secs": None, "started": None}
                      for k, label in STEPS]
        self._began: dict[str, float] = {}

    def _get(self, k: str) -> dict:
        return next(s for s in self.steps if s["id"] == k)

    def _tell(self) -> None:
        if self.on_change:
            self.on_change(self.dump())

    def start(self, k: str, detail: str = "") -> None:
        self._began[k] = time.monotonic()
        self._get(k).update(state="running", detail=detail, started=round(time.time(), 1))
        self._tell()

    def done(self, k: str, detail: str = "") -> None:
        began = self._began.get(k)
        self._get(k).update(state="done", detail=detail,
                            secs=round(time.monotonic() - began, 1) if began is not None else None)
        self._tell()

    def skip(self, k: str, detail: str = "") -> None:
        self._get(k).update(state="skipped", detail=detail)
        self._tell()

    def dump(self) -> list[dict]:
        return [dict(s) for s in self.steps]


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"
