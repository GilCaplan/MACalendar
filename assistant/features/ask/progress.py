"""What an answer is doing, step by step, so a person can tell slow from stuck.

Each step is `{say, kind, model, at, end, beat, more, live}`: what it is doing,
when it started and ended, the last sign of life, details worth reading, and a
line that changes while it runs ("84 words so far"). They are kept on the turn
as they happen; `told` is what a screen is sent: seconds instead of clock times
(a phone's clock is not the server's) and, for the step that is running, one
line saying how it is going against how long it usually takes.

The kinds: model (choosing one), wait (no card has room), load, read, think,
look (a tool), check, write.
"""
from __future__ import annotations

import time

#: what a step is taken to need until enough of them have been seen, in seconds
USUAL = {"load": 10.0, "think": 6.0, "write": 8.0}
#: quiet for this long, a step that should be talking is worth a word
QUIET = {"load": 90, "think": 45, "write": 15, "wait": 25}
#: a call with no word from the model for this long is given up (model.CALL_TIMEOUT)
GIVES_UP = 180


class Progress:
    """The steps of one answer, written to its turn as they happen."""

    def __init__(self, store, tid: int, clock=time.time):
        self.store, self.tid, self.clock, self.steps, self._saved = store, tid, clock, [], 0.0

    def step(self, say: str, kind: str, *more: str, model: str = "") -> None:
        """The next thing it does; the one before it is finished."""
        now = self.clock()
        self._end(now)
        self.steps.append({"say": say, "kind": kind, "model": model, "at": now, "end": None, "beat": now,
                           "more": [m for m in more if m], "live": ""})
        self._save()

    def more(self, *lines: str) -> None:
        """Details of the step that is running."""
        self.steps[-1]["more"] += [x for x in lines if x and x not in self.steps[-1]["more"]]
        self._save()

    def why(self, line: str) -> None:
        """The one reason it is waiting, as it is now: replaced, not piled up."""
        self.steps[-1].update(more=[line], beat=self.clock())
        self._save()

    def alive(self, live: str = "") -> None:
        """A sign of life; written at most once a second."""
        self.steps[-1].update(beat=self.clock(), live=live)
        if self.clock() - self._saved >= 1:
            self._save()

    def finish(self) -> list[dict]:
        self._end(self.clock())
        return self.steps

    def _end(self, now: float) -> None:
        """The running step is over; what it last said of itself is kept."""
        s = self.steps[-1] if self.steps else None
        if s and s["end"] is None:
            s.update(end=now, more=s["more"] + ([s["live"].replace(" so far", "") + "."] if s["live"] else []), live="")

    def _save(self) -> None:
        self._saved = self.clock()
        # `progress` is what a phone from before 2026-12-21 draws: only the words
        self.store.update_turn(self.tid, trace=self.steps, progress=[s["say"] for s in self.steps])


def usual(traces: list[list[dict]], kind: str, model: str) -> float:
    """How long this kind of step takes here: the middle one of those seen."""
    took = sorted(s["end"] - s["at"] for t in traces for s in t
                  if s.get("kind") == kind and s.get("model") == model and s.get("end"))
    return took[len(took) // 2] if len(took) >= 3 else USUAL.get(kind, 0.0)


def _secs(n: float) -> str:
    return f"{n:.0f} s" if n < 90 else f"{n / 60:.0f} min"


def how_it_goes(step: dict, typical: float, now: float, card=None) -> tuple[str, bool]:
    """(one line about the running step, whether it looks stuck). ``card()``
    is how busy the graphics cards are, in percent, or None: a busy card is a
    slow answer, an idle one an answer that has stopped."""
    kind, ran, quiet = step["kind"], now - step["at"], now - step["beat"]
    working = card() if card and kind != "wait" and quiet > min(15, QUIET.get(kind, 15)) else None
    if working is not None and working >= 20 and quiet < GIVES_UP:
        return (f"No word for {_secs(quiet)}, but the graphics card is {working}% busy, so it is most likely still working. "
                f"It gives up by itself after {_secs(GIVES_UP)} of silence."), False
    if quiet > QUIET.get(kind, 1e9):
        return {
            "wait": "It should look again every 5 s and has not. The computer may be restarting.",
            "load": f"Nothing for {_secs(quiet)}. The graphics card may be stuck: cancel and ask again, "
                    "and if it happens twice, restart the computer.",
        }.get(kind, f"Nothing for {_secs(quiet)}"
                    + (", and the graphics card is idle, so it has probably stopped. " if working is not None else
                       ". The model may be stuck, or answering something else first. ")
                    + f"Cancel and ask again, or wait: it gives up by itself after {_secs(GIVES_UP)}."), True
    if kind == "wait":
        return "It looks again every 5 s and goes on by itself.", False
    if typical and ran > max(2 * typical, typical + 10):
        return f"Slower than usual (about {_secs(max(1, typical))}), but still going.", False
    if typical and kind == "load":
        return f"Usually about {_secs(max(1, typical))}.", False
    return "", False


def told(trace: list[dict], past: list[list[dict]], now: float | None = None, card=None) -> list[dict]:
    """The steps as a screen draws them."""
    now = time.time() if now is None else now
    out = []
    for s in trace:
        running = s["end"] is None
        note, stuck = how_it_goes(s, usual(past, s["kind"], s["model"]), now, card) if running else ("", False)
        out.append({"say": s["say"], "state": ("waiting" if s["kind"] == "wait" else "now") if running else "done",
                    "secs": round(max(0.0, (now if running else s["end"]) - s["at"]), 1),
                    "more": s["more"] + ([s["live"]] if s["live"] else []), "note": note, "stuck": stuck})
    return out
