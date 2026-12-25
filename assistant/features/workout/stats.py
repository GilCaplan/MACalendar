"""Workout numbers over logged sessions: totals per period and each
exercise's best and most recent set, as the Mac's Stats panel computes them
(the Mac's old WorkoutView, retired 2026-12-24), in one place a described tab can read.

A set counts when it was not skipped; VOLUME is weight x reps over sets
done by reps; a session's time counts only when it has an end (a session
without one is incomplete data, not a running clock)."""

from __future__ import annotations

import datetime

#: (key, label, days back; 0 = all time), the Stats panel's Week / Month / All-time
PERIODS = (("week", "Last 7 days", 7), ("month", "Last 30 days", 30), ("all", "All time", 0))


def _seconds(start: str | None, end: str | None) -> float:
    try:
        s = datetime.datetime.fromisoformat(str(start))
        e = datetime.datetime.fromisoformat(str(end)) if end else None
    except ValueError:
        return 0.0
    if e is None:
        return 0.0
    s = s if s.tzinfo else s.astimezone()
    e = e if e.tzinfo else e.astimezone()
    return max(0.0, (e - s).total_seconds())


def duration(seconds: float) -> str:
    """'1h 12m', '34m 05s', '48s'."""
    total = int(seconds)
    h, m, s = total // 3600, (total % 3600) // 60, total % 60
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s" if m else f"{s}s"


def said(log: dict | None) -> str:
    """One set in words: '8 reps @ 60kg', '8 reps (BW)', '45s', or Skipped."""
    if not log:
        return ""
    if log.get("skipped"):
        return "Skipped"
    if log.get("type") == "reps":
        reps, w = log.get("actual_reps") or 0, log.get("actual_weight_kg")
        return f"{reps} reps @ {w:g}kg" if w else f"{reps} reps (BW)"
    return f"{log.get('actual_seconds') or 0}s"


def totals(sessions: list[dict]) -> dict:
    sets, volume, secs = 0, 0.0, 0.0
    for s in sessions:
        secs += _seconds(s.get("started_at"), s.get("ended_at"))
        for log in s.get("set_logs") or []:
            if log.get("skipped"):
                continue
            sets += 1
            if log.get("type") == "reps" and log.get("actual_weight_kg") and log.get("actual_reps"):
                volume += log["actual_weight_kg"] * log["actual_reps"]
    return {"workouts": len(sessions), "sets": sets, "volume": f"{volume:,.0f} kg", "time": duration(secs)}


def records(sessions: list[dict]) -> dict[str, dict]:
    """exercise id -> {best, recent} in words. Best by reps is the heaviest,
    then the most reps; best by time is the longest."""
    out: dict[str, dict] = {}
    for s in sessions:
        for log in s.get("set_logs") or []:
            if log.get("skipped") or not log.get("exercise_id"):
                continue
            e = out.setdefault(log["exercise_id"], {"best": None, "recent": None, "at": ""})
            at = str(log.get("completed_at") or s.get("started_at") or "")
            if at >= e["at"]:
                e["at"], e["recent"] = at, log
            cur = e["best"]
            if log.get("type") == "reps":
                key = (log.get("actual_weight_kg") or 0, log.get("actual_reps") or 0)
                cur_key = ((cur.get("actual_weight_kg") or 0, cur.get("actual_reps") or 0)
                           if cur and cur.get("type") == "reps" else (-1, -1))
            else:
                key = log.get("actual_seconds") or 0
                cur_key = (cur.get("actual_seconds") or 0) if cur and cur.get("type") != "reps" else -1
            if key > cur_key:
                e["best"] = log
    return {ex: {"best": said(e["best"]), "recent": said(e["recent"])} for ex, e in out.items()}
