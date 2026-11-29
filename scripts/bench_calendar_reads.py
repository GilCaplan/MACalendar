"""Benchmark CalendarDB event read queries at 200 / 2,000 / 20,000 events.

All stores are redirected to a temporary directory BEFORE importing assistant
so ~/.assistant_tools is never touched.
"""
from __future__ import annotations

import datetime
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_SCRATCH = tempfile.TemporaryDirectory(prefix="macalendar-bench-")
for _var, _name in (
    ("MACALENDAR_DB", "calendar.db"),
    ("MACALENDAR_MEMORY_DB", "nlu_memory.db"),
    ("MACALENDAR_VOCAB", "vocab.json"),
    ("MACALENDAR_CATEGORIES", "categories.json"),
    ("MACALENDAR_LOCATION", "location.json"),
    ("MACALENDAR_OBSERVANCE_EXCEPTIONS", "observance_exceptions.json"),
    ("MACALENDAR_MODELS", "models"),
    ("MACALENDAR_LABEL_FEEDBACK", "label_feedback.jsonl"),
    ("MACALENDAR_MODEL_LOCK", "model.lock"),
    ("MACALENDAR_USERS", "users.json"),
    ("MACALENDAR_SESSIONS", "sessions.json"),
    ("MACALENDAR_SESSION_FILE", "session.json"),
):
    os.environ[_var] = os.path.join(_SCRATCH.name, _name)

import assistant.db as adb  # noqa: E402
from assistant.db import CalendarDB  # noqa: E402

SIZES = (200, 2_000, 20_000)
REPEATS = 20
YEAR_START = datetime.date(2026, 1, 1)
YEAR_END = datetime.date(2026, 12, 31)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def _populate(db: CalendarDB, target: int, observance: bool) -> int:
    adb.RECURRENCE_SKIPS_OBSERVANCE = observance
    series_end = "2026-02-28" if target < 500 else "2026-12-31"
    n_daily = max(1, target // 1000)
    for i in range(n_daily):
        db.create_event_from_dict({
            "title": f"Daily review {i}",
            "date": "2026-01-01",
            "start_time": "08:00",
            "end_time": "08:30",
            "recurrence": "daily",
            "recurrence_end": series_end,
        })

    n_weekly = max(1, target // 500)
    for i in range(n_weekly):
        db.create_event_from_dict({
            "title": f"Team standup {i}",
            "date": "2026-01-05",
            "start_time": "09:30",
            "end_time": "10:00",
            "recurrence": "weekly",
            "recur_days": ["monday", "wednesday", "friday"],
            "recurrence_end": series_end,
        })

    n_monthly = max(1, target // 200)
    for i in range(n_monthly):
        db.create_event_from_dict({
            "title": f"Monthly check {i}",
            "date": f"2026-01-{(i % 28) + 1:02d}",
            "start_time": "14:00",
            "end_time": "15:00",
            "recurrence": "monthly",
            "recurrence_end": "2026-12-31",
        })

    with db._conn() as conn:
        have = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        remaining = max(0, target - have)
        if remaining:
            now = datetime.datetime.now().isoformat()
            rows = []
            for i in range(remaining):
                d = (YEAR_START + datetime.timedelta(days=i % 365)).isoformat()
                if i % 10 == 0:
                    st, et = "00:00", "23:59"
                else:
                    hr = 8 + (i % 10)
                    st, et = f"{hr:02d}:00", f"{hr:02d}:45"
                rows.append((
                    f"Synthetic event {i}", d, st, et, "", "", "",
                    "#0078d4", now, now, "Work",
                ))
            conn.executemany(
                "INSERT INTO events "
                "(title, date, start_time, end_time, attendees, location, description, "
                "color, created_at, updated_at, category) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])


def _time_call(fn, repeats: int = REPEATS) -> tuple[float, float]:
    samples: list[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    return statistics.median(samples), _percentile(samples, 95)


def _bench_one(observance: bool, target: int) -> None:
    db_path = os.path.join(_SCRATCH.name, f"bench_{observance}_{target}.db")
    db = CalendarDB(db_path)
    actual = _populate(db, target, observance)

    day = datetime.date(2026, 6, 15)
    week_start = datetime.date(2026, 6, 14)
    calls = [
        ("get_events_for_day", lambda: db.get_events_for_day(day)),
        ("get_events_for_week", lambda: db.get_events_for_week(week_start)),
        ("get_events_for_month", lambda: db.get_events_for_month(2026, 6)),
        ("get_events_between", lambda: db.get_events_between(YEAR_START, YEAR_END)),
    ]
    obs_label = "on" if observance else "off"
    for name, fn in calls:
        med, p95 = _time_call(fn)
        print(f"{obs_label:<10} {actual:>7} {name:<22} {med:>10.3f} {p95:>10.3f}")


def main() -> None:
    print(f"{'observance':<10} {'size':>7} {'call':<22} {'median_ms':>10} {'p95_ms':>10}")
    print("-" * 64)
    for observance in (True, False):
        for target in SIZES:
            _bench_one(observance, target)
    _SCRATCH.cleanup()


if __name__ == "__main__":
    main()
