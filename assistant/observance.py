"""Which parts of a day are available for training, given Shabbat and the chagim.

`hebrew_calendar.py` answers "what is today called?" for *display*. This module
answers a different question — "may I run, and when?" — and the two must not be
confused. `enumerate_holidays()` deliberately collapses consecutive days sharing
a name into one span, so Sukkot comes back as a single block from erev (25 Sep
2026) through Hoshana Rabbah (2 Oct). Scheduling against that span would blank
out all of chol hamoed, which is the single freest training week of the autumn.

The distinction that matters here is yom tov vs. chol hamoed, and pyluach draws
it precisely:

    HebrewDate.festival(israel=True, include_working_days=False)

returns the festival name only on days when work is forbidden, and `None` on
chol hamoed, Chanukah and Purim. That predicate — not `holiday()`, and not
`enumerate_holidays()` — is the one this module is built on.

# The evening belongs to the next day

A Jewish day runs sundown to sundown, so the evening *after* Saturday 12 Sep
2026 is not "Saturday night, free" — it is the start of Rosh Hashanah II, and
it is blocked. Every function here models a civil date as two independently
governed slots:

    daytime  — governed by this date's own status
    evening  — governed by the FOLLOWING date's status

That is why `availability()` looks at `date + 1` before it will hand back an
evening window, and it is the reason motzei-Shabbat is available on 3 Oct 2026
(Shmini Atzeret ends) but not on 12 Sep 2026 (a second day of chag follows).

# What is a rule and what is a training decision

Only observance lives here. "No running the day after a 25-hour fast" is a
sound coaching call but it is not halacha, so it belongs to the plan that
consumes this module, never to the module itself. Keeping that line sharp is
what lets the scheduler trust these answers absolutely: an LLM may *propose*
dates, but placement is validated here, deterministically, and halacha is
never left to a language model's judgement.
"""

from __future__ import annotations

import dataclasses
import datetime
import functools
import json
import os
import re
from typing import Literal

from astral import LocationInfo
from astral.sun import sun
from pyluach.dates import HebrewDate

# The two 25-hour fasts, which begin at sundown the evening before rather than
# at dawn. Every other fast (Tzom Gedalia, Asara B'Tevet, Ta'anit Esther, 17
# Tammuz) starts at first light, so the night before one is ordinary training
# time. pyluach spells Tisha B'Av "9 of Av"; the variants are listed so a
# spelling drift in a future release cannot silently reclassify it.
_MAJOR_FASTS = {"Yom Kippur", "Tisha B'Av", "Tishah B'Av", "9 of Av"}

# pyluach reports Yom Kippur through `festival()` and NOT through `fast_day()`,
# which returns None for it. That is a quirk of pyluach's taxonomy, not of the
# day: Yom Kippur is both a festival and a fast, and callers asking either
# question deserve a true answer. `fast_day_name()` normalises it back in.
_YOM_KIPPUR = "Yom Kippur"

Status = Literal["free", "daytime_only", "evening_only", "blocked"]

_SATURDAY = 5  # datetime.date.weekday(): Monday = 0


@dataclasses.dataclass(frozen=True)
class TimeWindow:
    """A run-able span on one civil date, in local wall-clock time."""

    start: datetime.time
    end: datetime.time
    label: str            # 'daytime' | 'morning' | 'evening'
    # True when this window is only reachable after Shabbat or a chag has
    # ended. The scheduler treats these as a last resort: a session lands
    # here only when a chag has squeezed the week and it would otherwise be
    # lost entirely.
    fallback: bool = False

    def duration_minutes(self) -> int:
        lo = self.start.hour * 60 + self.start.minute
        hi = self.end.hour * 60 + self.end.minute
        return max(0, hi - lo)


@dataclasses.dataclass(frozen=True)
class DayAvailability:
    """What a single civil date offers a training plan, and why."""

    date: datetime.date
    status: Status
    windows: tuple[TimeWindow, ...]
    reason: str            # why the day is limited; '' when fully free
    holiday_name: str      # the yom tov / fast responsible, if any

    @property
    def is_blocked(self) -> bool:
        return self.status == "blocked"

    @property
    def has_ordinary_window(self) -> bool:
        """True if anything here is schedulable without spending the fallback."""
        return any(not w.fallback for w in self.windows)


@dataclasses.dataclass(frozen=True)
class ObservanceSettings:
    """Where sundown is computed for, and how much room to leave around it."""

    latitude: float = 31.7683          # Jerusalem
    longitude: float = 35.2137
    timezone: str = "Asia/Jerusalem"
    city: str = "Jerusalem"
    # Solar depression for tzeit hakochavim. 8.5 deg is the common Israeli
    # practice (~35-40 min after sunset here); astral's own default of 6 deg
    # is civil dusk and lands too early to rely on.
    tzeit_depression: float = 8.5
    # Candle lighting before sunset, and how long before candle lighting a
    # session must have finished — time to get home, shower and prepare.
    candle_lighting_minutes: int = 18
    erev_buffer_minutes: int = 90
    # How long after tzeit before an evening session may start.
    motzei_buffer_minutes: int = 30
    # Don't schedule before this hour even if the sun is up.
    earliest_hour: int = 5
    # Latest an evening session may start.
    latest_evening: datetime.time = datetime.time(22, 30)


#: The fallback, used only when config.yaml cannot be read at all. It is NOT
#: what the module normally uses — see `current_settings()`.
DEFAULT_SETTINGS = ObservanceSettings()

_settings_cache: ObservanceSettings | None = None

#: Where a device's reported position is kept. Outside the repository with the
#: other personal stores, and honoured over config.yaml — the configured place
#: is where you usually are, this is where you are now.
LOCATION_PATH = os.environ.get("MACALENDAR_LOCATION") or os.path.expanduser(
    "~/.assistant_tools/location.json")


#: THE PER-DAY OVERRIDES (DEVQA Q59, generalised by Q60): rows in the user's
#: calendar since DEVQA Q99 step 3 (`day_overrides`), so the backup gates as
#: the hub does. This names the OLD file, taken in once when it appears or
#: changes: ``{"allow": [...], "keep_off": [...]}``, or Q59's ``{"dates"}``
#: (read as ``allow``, which is what it meant).
EXCEPTIONS_PATH = os.environ.get("MACALENDAR_OBSERVANCE_EXCEPTIONS") or os.path.expanduser(
    "~/.assistant_tools/observance_exceptions.json")


def _exceptions_path():
    """`EXCEPTIONS_PATH` for the bound user (assistant/users); unchanged when none."""
    from assistant.users import paths as _users_paths
    return _users_paths.resolve(EXCEPTIONS_PATH)

_exc_cache: dict = {}

# ---------------------------------------------------------------------------
# The per-day switch: "keep engine events off this day" (DEVQA Q60)
# ---------------------------------------------------------------------------
#
# Every day has one switch. ON: an event the ENGINE makes on it is still
# added, with a note (the 2026-09-08 flag ruling), and a repeating series
# skips the day. OFF: the engine books as on any day. What the switch
# defaults to depends on what kind of day it is; any single date can be
# flipped either way. The global `observance.enabled` sits above all of it —
# off means no gating anywhere, whatever the days say.
#
# The polarity lives HERE and nowhere else — the label and the per-kind
# default. The routes serve both; the Mac reads them directly.

#: The switch's words, for every surface that draws it.
SWITCH_LABEL = "Keep engine events off this day"

#: What the switch is on each kind of day when nobody has flipped it (Gil,
#: 2026-09-26: "yom tov or shabbat by default on, for chol hamoed off"). A
#: fast is off: the day is ordinary for events, and a MEAL before the fast
#: ends is flagged by its own check, which this switch does not replace.
DEFAULT_KEPT_OFF = {
    "shabbat": True,
    "yom_tov": True,
    "chol_hamoed": False,
    "fast": False,
    "ordinary": False,
}

#: The kinds whose "kept off" is the halachic rule: bounded by candle
#: lighting and tzeit, with meals / leyning / davening exempt. Any other day
#: the user keeps off is kept off for its whole CALENDAR day, no exemption.
HOLY_KINDS = ("shabbat", "yom_tov")

KEEP_OFF, ALLOW = "keep_off", "allow"


def _parse_file(data) -> dict[datetime.date, str]:
    """The old file's shapes: Q59's {"dates"} (allow), {"allow", "keep_off"},
    and "block" read as keep_off. A date listed both ways is KEPT OFF: the
    side that cannot book something the user did not want."""
    out: dict[datetime.date, str] = {}
    if not isinstance(data, dict):
        return out
    for key, verdict in (("dates", ALLOW), ("allow", ALLOW),
                         ("block", KEEP_OFF), ("keep_off", KEEP_OFF)):
        for d in data.get(key) or []:
            try:
                day = datetime.date.fromisoformat(str(d)[:10])
            except ValueError:
                continue
            if out.get(day) != KEEP_OFF:
                out[day] = verdict
    return out


def _store():
    from assistant.db import get_db
    return get_db()


def _take_in_file(db) -> None:
    """The old overrides FILE, taken in once when it appears or changes (DEVQA
    Q99 step 3); never written. A replica never takes its own in."""
    p = _exceptions_path()
    try:
        st = os.stat(p)
    except OSError:
        return
    key, stamp = f"observance:{p}", f"{st.st_size}:{st.st_mtime_ns}"
    if db.file_import_stamp(key) == stamp:
        return
    replica = False
    try:
        from assistant.config import load_config
        replica = bool(load_config().sync.hub)
    except Exception:            # noqa: BLE001
        pass
    if not replica:
        try:
            with open(p, encoding="utf-8") as f:
                got = _parse_file(json.load(f) or {})
            db.replace_day_overrides({d.isoformat(): v for d, v in got.items()})
        except (OSError, ValueError):
            pass
    db.set_file_import_stamp(key, stamp)


def _read_overrides() -> dict[datetime.date, str]:
    """Every flipped day, from the rows in the user's calendar (DEVQA Q99)."""
    try:
        db = _store()
        _take_in_file(db)
        rows = db.day_override_rows()
    except Exception:            # noqa: BLE001 — no store: every day follows its default
        return {}
    out: dict[datetime.date, str] = {}
    for d, v in rows.items():
        try:
            out[datetime.date.fromisoformat(d)] = v
        except ValueError:
            continue
    return out


def day_overrides() -> dict[datetime.date, str]:
    """Every date the user has flipped: date -> "keep_off" | "allow"."""
    return dict(_read_overrides())


def day_override(date: datetime.date) -> str | None:
    """"keep_off", "allow", or None when the date follows its default."""
    return _read_overrides().get(date)


def _as_date(value) -> datetime.date:
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value).strip()[:10])


def _write_overrides(overrides: dict[datetime.date, str], israel: bool = True) -> None:
    """Store them. An override equal to its day's default is dropped: it
    changes nothing, and would silently pin the day if the default moved."""
    keep = {}
    for day, verdict in overrides.items():
        if (verdict == KEEP_OFF) == default_kept_off(day, israel):
            continue
        keep[day.isoformat()] = verdict
    _store().replace_day_overrides(keep)
    _exc_cache.clear()


def set_day_override(date, kept_off: bool | None, israel: bool = True) -> dict:
    """Flip one date: True keeps engine events off it, False lets the engine
    book it, None puts it back to its default. Raises ValueError on a
    non-date or a non-bool BEFORE writing. Returns the day's `day_info`."""
    day = _as_date(date)
    if kept_off is not None and not isinstance(kept_off, bool):
        raise ValueError("kept_off must be true, false or null")
    overrides = dict(_read_overrides())
    overrides.pop(day, None)
    if kept_off is not None:
        overrides[day] = KEEP_OFF if kept_off else ALLOW
    _write_overrides(overrides, israel)
    return day_info(day, israel)


def set_day_overrides(overrides: dict, israel: bool = True) -> dict[datetime.date, str]:
    """Replace every override at once — {date: "keep_off" | "allow"} — for
    the Mac dialog's Save. Validated whole before anything is written."""
    clean: dict[datetime.date, str] = {}
    for d, verdict in (overrides or {}).items():
        if verdict not in (KEEP_OFF, ALLOW):
            raise ValueError(f"an override is {KEEP_OFF!r} or {ALLOW!r}, not {verdict!r}")
        clean[_as_date(d)] = verdict
    _write_overrides(clean, israel)
    return day_overrides()


def exception_dates() -> frozenset[datetime.date]:
    """Q59's view of the store: the dates the user ALLOWED."""
    return frozenset(d for d, v in _read_overrides().items() if v == ALLOW)


def is_exception(date: datetime.date) -> bool:
    """Q59's question — has the user let the engine book this date?"""
    return day_override(date) == ALLOW


def set_exception_dates(dates) -> list[str]:
    """Q59's writer, kept for old clients: replace the ALLOWED dates and leave
    every kept-off date alone. An allow on a day that is not kept off by
    default changes nothing and is dropped. Raises ValueError on anything
    that is not a date, before writing."""
    wanted = {_as_date(d) for d in dates}
    overrides = {d: v for d, v in _read_overrides().items() if v == KEEP_OFF}
    for d in wanted:
        overrides[d] = ALLOW
    _write_overrides(overrides)
    return sorted(d.isoformat() for d in exception_dates())


def set_location(latitude: float, longitude: float, timezone: str,
                 city: str = "", source: str = "device") -> ObservanceSettings:
    """Record where sundown should be computed for, and use it from now on.

    Sundown drifts by more than three hours across a year in one place, and by
    hours again between places, so a calendar that skips Shabbat is wrong the
    moment you travel. The coordinates come from the device that knows them.

    Refuses anything outside the possible range rather than storing it: a
    latitude of 200 does not fail loudly later, it silently computes a sunset
    that never happens and every day becomes available.
    """
    lat, lon = float(latitude), float(longitude)
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"impossible coordinates: {lat}, {lon}")
    if not str(timezone).strip():
        raise ValueError("a timezone is required — a position with no clock is not a place")

    payload = {"latitude": lat, "longitude": lon, "timezone": str(timezone).strip(),
               "city": str(city or "").strip(), "source": source,
               "set_at": datetime.datetime.now().isoformat(timespec="seconds")}
    path = LOCATION_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, path)              # never leave a half-written location
    return reload_settings()


def get_location() -> dict | None:
    """The stored position, or None when nothing has ever reported one."""
    try:
        with open(LOCATION_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and "latitude" in data else None


def clear_location() -> ObservanceSettings:
    """Forget the reported position and fall back to the configured place."""
    try:
        os.remove(LOCATION_PATH)
    except OSError:
        pass
    return reload_settings()


def is_enabled() -> bool:
    """Whether Shabbat / yom tov / fast-day gating applies at all.

    Off ⇒ the engine's observance gate and the recurring-series skip both stand
    down. A user setting (`observance.enabled` in config.yaml, default on) with
    an env override the dataset replay harness uses — MACALENDAR_OBSERVANCE=0 —
    because the dataset's ground truth has no concept of Shabbat, and a replay
    run on a Friday was penalising the engine for correctly refusing to book
    "tomorrow" (loop cycle 2, 2026-09-04; flag decided by Gil 2026-09-05).
    """
    env = os.environ.get("MACALENDAR_OBSERVANCE")
    if env is not None:
        return env.strip().lower() not in ("0", "false", "off", "no")
    try:
        from assistant.config import load_config
        return bool(getattr(load_config().observance, "enabled", True))
    except Exception:
        return True


def settings_from_config(cfg=None) -> ObservanceSettings:
    """Build settings from config.yaml's `observance:` block.

    These fields used to exist in two places that merely happened to agree:
    the dataclass defaults above, and the config block. Nothing connected
    them, so `candle_lighting(date)` called without an explicit settings
    object silently ignored the configured location — and the recurrence
    skipping in db.py is exactly such a caller. Editing the coordinates would
    have moved the workout planner and left the calendar computing sundown
    for wherever the defaults were written.
    """
    # The device's reported position must win even when config.yaml is
    # missing or unreadable — the except path used to return bare defaults and
    # silently ignore it (caught 2026-09-06: a checkout without config.yaml
    # computed sundown for the default city while the phone said London).
    here = get_location() or {}
    try:
        if cfg is None:
            from assistant.config import load_config
            cfg = load_config()
        ob = cfg.observance
    except Exception:
        d = DEFAULT_SETTINGS
        if not here:
            return d
        return dataclasses.replace(
            d,
            latitude=here.get("latitude") or d.latitude,
            longitude=here.get("longitude") or d.longitude,
            timezone=here.get("timezone") or d.timezone,
            city=here.get("city") or d.city,
        )

    def _time(value, fallback):
        if isinstance(value, datetime.time):
            return value
        try:
            hh, _, mm = str(value).partition(":")
            return datetime.time(int(hh), int(mm or 0))
        except (TypeError, ValueError):
            return fallback

    d = DEFAULT_SETTINGS
    # A device that has reported where it is outranks the configured place:
    # the config says where you usually are, the device says where you are.
    # Only the position is taken from it — how long before candle lighting a
    # session must end is a preference, not a fact about the sky.
    return ObservanceSettings(
        latitude=here.get("latitude") or getattr(ob, "latitude", d.latitude),
        longitude=here.get("longitude") or getattr(ob, "longitude", d.longitude),
        timezone=here.get("timezone") or getattr(ob, "timezone", d.timezone),
        city=here.get("city") or getattr(ob, "city", d.city),
        tzeit_depression=getattr(ob, "tzeit_depression", d.tzeit_depression),
        candle_lighting_minutes=getattr(ob, "candle_lighting_minutes", d.candle_lighting_minutes),
        erev_buffer_minutes=getattr(ob, "erev_buffer_minutes", d.erev_buffer_minutes),
        motzei_buffer_minutes=getattr(ob, "motzei_buffer_minutes", d.motzei_buffer_minutes),
        earliest_hour=getattr(ob, "earliest_hour", d.earliest_hour),
        latest_evening=_time(getattr(ob, "latest_evening", d.latest_evening), d.latest_evening),
    )


def current_settings() -> ObservanceSettings:
    """The settings every function here uses when not given one explicitly.

    Cached, because a six-week plan asks for the same handful of dates
    repeatedly; call `reload_settings()` after changing the configuration or
    the device location.
    """
    global _settings_cache
    if _settings_cache is None:
        _settings_cache = settings_from_config()
    return _settings_cache


def reload_settings() -> ObservanceSettings:
    """Forget the cached settings so the next call re-reads the configuration."""
    global _settings_cache
    _settings_cache = None
    _sun_times.cache_clear()
    return current_settings()


# ---------------------------------------------------------------------------
# Sun times
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=2048)
def _sun_times(
    date: datetime.date, lat: float, lon: float, tz: str, depression: float
) -> tuple[datetime.time, datetime.time, datetime.time] | None:
    """(sunrise, sunset, tzeit) in local wall-clock time, or None if unavailable.

    Cached on the primitive arguments rather than the settings object so the
    key stays hashable and stable; a plan spanning six weeks asks for the same
    handful of dates repeatedly as it validates and re-validates placements.
    """
    try:
        loc = LocationInfo(latitude=lat, longitude=lon, timezone=tz)
        s = sun(loc.observer, date=date, tzinfo=loc.timezone)
        dusk = sun(loc.observer, date=date, tzinfo=loc.timezone, dawn_dusk_depression=depression)["dusk"]
        return (s["sunrise"].time(), s["sunset"].time(), dusk.time())
    except Exception:
        # Polar edge cases and out-of-range years must not take the caller
        # down; every consumer treats None as "assume an ordinary day".
        return None


def _shift(t: datetime.time, minutes: int) -> datetime.time:
    base = datetime.datetime.combine(datetime.date(2000, 1, 1), t)
    return (base + datetime.timedelta(minutes=minutes)).time()


def sunrise(date: datetime.date, settings: ObservanceSettings | None = None) -> datetime.time | None:
    """Sunrise at the configured place — "at sunrise" (`intent.time_words`)."""
    settings = settings or current_settings()
    times = _sun_times(date, settings.latitude, settings.longitude,
                       settings.timezone, settings.tzeit_depression)
    return times[0] if times else None


def sunset(date: datetime.date, settings: ObservanceSettings | None = None) -> datetime.time | None:
    settings = settings or current_settings()
    times = _sun_times(date, settings.latitude, settings.longitude,
                       settings.timezone, settings.tzeit_depression)
    return times[1] if times else None


def tzeit(date: datetime.date, settings: ObservanceSettings | None = None) -> datetime.time | None:
    settings = settings or current_settings()
    """Nightfall — when Shabbat or a chag ends on *date*."""
    times = _sun_times(date, settings.latitude, settings.longitude,
                       settings.timezone, settings.tzeit_depression)
    return times[2] if times else None


def candle_lighting(date: datetime.date, settings: ObservanceSettings | None = None) -> datetime.time | None:
    settings = settings or current_settings()
    ss = sunset(date, settings)
    return _shift(ss, -settings.candle_lighting_minutes) if ss else None


# ---------------------------------------------------------------------------
# Day classification
# ---------------------------------------------------------------------------

def is_shabbat(date: datetime.date) -> bool:
    return date.weekday() == _SATURDAY


def yom_tov_name(date: datetime.date, israel: bool = True) -> str:
    """The festival name if work is forbidden on *date*, else ''.

    Returns '' on chol hamoed, Chanukah and Purim — the whole point of using
    `include_working_days=False` rather than `holiday()`.
    """
    try:
        name = HebrewDate.from_pydate(date).festival(
            israel=israel, include_working_days=False
        )
        return name or ""
    except Exception:
        return ""


def is_yom_tov(date: datetime.date, israel: bool = True) -> bool:
    return bool(yom_tov_name(date, israel))


def is_chol_hamoed(date: datetime.date, israel: bool = True) -> bool:
    """A weekday of Pesach or Sukkot: named by `holiday()`, free per `festival()`."""
    try:
        hd = HebrewDate.from_pydate(date)
        if not hd.holiday(israel=israel):
            return False
        if hd.festival(israel=israel, include_working_days=False):
            return False
        return hd.holiday(israel=israel) in {"Succos", "Pesach"}
    except Exception:
        return False


def fast_day_name(date: datetime.date) -> str:
    """The fast falling on *date*, or ''.

    Yom Kippur is folded back in explicitly. pyluach files it under
    `festival()` and returns None from `fast_day()`, but it is a fast — the
    longest of the year — and code asking "is this a fast day?" must not be
    told otherwise merely because the day is also a festival.
    """
    try:
        hd = HebrewDate.from_pydate(date)
        if hd.festival(israel=True, include_working_days=False) == _YOM_KIPPUR:
            return _YOM_KIPPUR
        return hd.fast_day() or ""
    except Exception:
        return ""


def is_fast_day(date: datetime.date) -> bool:
    """Any fast, major or minor. True on Yom Kippur as well as Tzom Gedalia."""
    return bool(fast_day_name(date))


def is_major_fast(date: datetime.date) -> bool:
    """A 25-hour fast — Yom Kippur or Tisha B'Av — binding from the night before."""
    return fast_day_name(date) in _MAJOR_FASTS


def is_minor_fast(date: datetime.date) -> bool:
    """A dawn-to-nightfall fast. Treated as a full rest day by house rule.

    An unrecognised fast name falls here rather than being waved through: the
    safe default for a name we don't know is "don't schedule a run on it".
    """
    name = fast_day_name(date)
    return bool(name) and name not in _MAJOR_FASTS


# ---------------------------------------------------------------------------
# What kind of day, and is the engine kept off it (DEVQA Q60)
# ---------------------------------------------------------------------------

DayKind = Literal["shabbat", "yom_tov", "chol_hamoed", "fast", "ordinary"]


def day_kind(date: datetime.date, israel: bool = True) -> DayKind:
    """The one word the per-day switch's default is keyed on.

    Yom tov outranks Shabbat (Shemini Atzeret on a Saturday is yom tov —
    both are kept off by default, so only the name cares), Shabbat outranks
    chol hamoed (Shabbat chol hamoed is Shabbat), and Yom Kippur is yom tov
    here even though it is also a fast.
    """
    if yom_tov_name(date, israel):
        return "yom_tov"
    if is_shabbat(date):
        return "shabbat"
    if is_chol_hamoed(date, israel):
        return "chol_hamoed"
    if fast_day_name(date):
        return "fast"
    return "ordinary"


#: What a day LOOKS like on the calendar (Gil, 2026-11-30: "a different colour
#: per type … for the whole day … similar to Shabbat. But allow events to be
#: made for those days without it being blocked"). Display only: what the
#: engine may book is still `day_kind` and the Q60 switches, unchanged.
DisplayKind = Literal["shabbat", "chag", "chol_hamoed", "fast_major", "fast_minor",
                      "festive", "national", "ordinary"]

#: In the order a legend lists them, with the words it uses.
DISPLAY_KINDS: list[tuple[str, str]] = [
    ("shabbat", "Shabbat"),
    ("chag", "Chag (yom tov)"),
    ("chol_hamoed", "Chol hamoed"),
    ("fast_major", "Major fast"),
    ("fast_minor", "Minor fast"),
    ("festive", "Festive day (Chanukah, Purim …)"),
    ("national", "Israeli national day"),
]

#: Default colours, overridable per kind in `hebrew_calendar.day_colors`.
DEFAULT_DAY_COLORS: dict[str, str] = {
    "shabbat": "#d4a72c",
    "chag": "#c2410c",
    "chol_hamoed": "#65a30d",
    "fast_major": "#4b5563",
    "fast_minor": "#9ca3af",
    "festive": "#0e9f8c",
    "national": "#2563a8",
}


def display_kind(date: datetime.date, israel: bool = True) -> DisplayKind:
    """Chag outranks Shabbat (it is the bigger day; both look holy), Shabbat
    outranks the rest (Shabbat Chanukah is drawn as Shabbat), Yom Kippur is
    chag. Tisha B'Av is the major fast; every other fast is minor."""
    kind = day_kind(date, israel)
    if kind == "yom_tov":
        return "chag"
    if kind in ("shabbat", "chol_hamoed"):
        return kind
    if kind == "fast":
        return "fast_minor" if is_minor_fast(date) else "fast_major"
    try:
        hol = HebrewDate.from_pydate(date).holiday(israel=israel) or ""
    except Exception:            # noqa: BLE001 — no name is an ordinary day
        hol = ""
    if hol:
        return "festive"
    if _is_national_day(date):
        return "national"
    return "ordinary"


def _is_national_day(date: datetime.date) -> bool:
    try:
        from assistant.hebrew_calendar import enumerate_holidays
        return any(h.category == "modern" for h in enumerate_holidays(date, date))
    except Exception:            # noqa: BLE001
        return False


def tinting() -> bool:
    """`hebrew_calendar.tint_days`: off, every row's colour is "" (the phone
    then tints nothing, as the Mac does)."""
    try:
        from assistant.config import load_config
        return bool(getattr(load_config().hebrew_calendar, "tint_days", True))
    except Exception:            # noqa: BLE001
        return True


def day_colors() -> dict[str, str]:
    """The colour per display kind: the defaults, with the user's overrides."""
    out = dict(DEFAULT_DAY_COLORS)
    try:
        from assistant.config import load_config
        for k, v in (load_config().hebrew_calendar.day_colors or {}).items():
            if k in out and isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                out[k] = v
    except Exception:            # noqa: BLE001 — no config is the defaults
        pass
    return out


def day_name(date: datetime.date, israel: bool = True) -> str:
    """What to call the day on a settings row: 'Shabbat · Shmini Atzeres',
    'Chol hamoed Succos', 'Tzom Gedalia', 'Chanukah', or '' on a plain day."""
    parts: list[str] = []
    if is_shabbat(date):
        parts.append("Shabbat")
    yt = yom_tov_name(date, israel)
    try:
        hol = HebrewDate.from_pydate(date).holiday(israel=israel) or ""
    except Exception:
        hol = ""
    if yt:
        parts.append(yt)
    elif is_chol_hamoed(date, israel):
        parts.append(f"Chol hamoed {hol}")
    else:
        fast = fast_day_name(date)
        if fast:
            parts.append(fast)
        elif hol and hol not in parts:
            parts.append(hol)
    return " · ".join(parts)


def default_kept_off(date: datetime.date, israel: bool = True) -> bool:
    """The switch's position on *date* when the user has not flipped it."""
    return DEFAULT_KEPT_OFF[day_kind(date, israel)]


def kept_off(date: datetime.date, israel: bool = True) -> bool:
    """Is the switch ON for *date* — the default for its kind, then the user's
    override? This is the switch alone; `is_enabled()` is checked by the
    rules that consult it, and switches all of it off."""
    override = day_override(date)
    if override is not None:
        return override == KEEP_OFF
    return default_kept_off(date, israel)


def engine_allowed(date: datetime.date, israel: bool = True) -> bool:
    """May the engine book on *date* as on any day? The switch, inverted."""
    return not kept_off(date, israel)


def holy_kept_off(date: datetime.date, israel: bool = True) -> bool:
    """Shabbat / yom tov with the switch on: the halachic rule applies —
    candle lighting to tzeit, the eve's evening included, meals / leyning /
    davening exempt."""
    return day_kind(date, israel) in HOLY_KINDS and kept_off(date, israel)


def whole_day_kept_off(date: datetime.date, israel: bool = True) -> bool:
    """Any OTHER day the user switched on by hand. Kept off for the whole
    CALENDAR day, 00:00 to 24:00 — not sundown-bounded, because nothing
    halachic begins at candle lighting the evening before a chol hamoed
    Tuesday; the user named a date, and a date is a civil day. No meal
    exemption either: the user chose it."""
    return day_kind(date, israel) not in HOLY_KINDS and kept_off(date, israel)


def day_info(date: datetime.date, israel: bool = True, colors: dict | None = None) -> dict:
    """One row of `GET /observance/days` and the settings lists. `colors` is
    read once by a caller listing many days, not once a day."""
    override = day_override(date)
    colors = colors if colors is not None else day_colors()
    return {
        "date": date.isoformat(),
        "weekday": date.strftime("%a"),
        "kind": day_kind(date, israel),
        "name": day_name(date, israel),
        # What the day looks like (display only; `kind` is what gates).
        "display_kind": (dk := display_kind(date, israel)),
        "color": colors.get(dk, ""),
        "default_kept_off": default_kept_off(date, israel),
        "kept_off": kept_off(date, israel),
        "override": override,
    }


def days_info(start: datetime.date, end: datetime.date, israel: bool = True) -> list[dict]:
    out, cur, colors = [], start, (day_colors() if tinting() else {})
    while cur <= end:
        out.append(day_info(cur, israel, colors))
        cur += datetime.timedelta(days=1)
    return out


#: Sukkot and Pesach: the festivals whose chol hamoed is long enough that
#: "this week" is the wrong unit (Gil, 2026-09-26). Shmini Atzeret and, in
#: the Diaspora, Simchat Torah close Sukkot.
_LONG_FESTIVALS = {"Succos": "Sukkot", "Shmini Atzeres": "Sukkot",
                   "Shemini Atzeres": "Sukkot", "Simchas Torah": "Sukkot",
                   "Pesach": "Pesach"}


def _long_festival(date: datetime.date, israel: bool) -> str:
    try:
        return _LONG_FESTIVALS.get(HebrewDate.from_pydate(date).holiday(israel=israel) or "", "")
    except Exception:
        return ""


def week_span(today: datetime.date | None = None,
              israel: bool = True) -> tuple[datetime.date, datetime.date, str]:
    """(start, end, festival) of the settings' "This week" box: the Sunday to
    Saturday week holding *today*, widened to the whole of Sukkot or Pesach —
    first yom tov through the last — when any day of that week is part of
    one. `festival` is '' when nothing widened it."""
    today = today or datetime.date.today()
    start = today - datetime.timedelta(days=(today.weekday() + 1) % 7)
    end = start + datetime.timedelta(days=6)
    lo, hi, festival = start, end, ""
    one = datetime.timedelta(days=1)
    cur = start
    while cur <= end:
        name = _long_festival(cur, israel)
        if name:
            a, b = cur, cur
            while _long_festival(a - one, israel) == name:
                a -= one
            while _long_festival(b + one, israel) == name:
                b += one
            lo, hi, festival = min(lo, a), max(hi, b), festival or name
        cur += one
    return lo, hi, festival


def _starts_at_sundown(date: datetime.date, israel: bool) -> bool:
    """Does the restriction on *date* already bind from the previous evening?

    True for Shabbat, every yom tov, and the two 25-hour fasts. False for the
    minor fasts, which begin at first light — so the night before one is
    ordinary training time.
    """
    if is_shabbat(date) or is_yom_tov(date, israel):
        return True
    return is_major_fast(date)


def _daytime_blocked(date: datetime.date, israel: bool) -> tuple[bool, str]:
    """(blocked?, reason) for the daylight hours of *date* itself."""
    yt = yom_tov_name(date, israel)
    if is_shabbat(date) and yt:
        return True, f"Shabbat & {yt}"
    if is_shabbat(date):
        return True, "Shabbat"
    if yt:
        return True, yt
    fast = fast_day_name(date)
    if fast:
        return True, fast
    return False, ""


# ---------------------------------------------------------------------------
# The public answer
# ---------------------------------------------------------------------------

def availability(
    date: datetime.date,
    settings: ObservanceSettings | None = None,
    israel: bool = True,
) -> DayAvailability:
    """What *date* offers: its daylight hours, and the evening that follows it.

    The evening slot is governed by `date + 1`, not by `date` — see the module
    docstring. An evening that opens only once Shabbat or a chag has ended is
    marked `fallback=True` so the scheduler can prefer ordinary days and reach
    for motzei Shabbat only when a chag would otherwise cost a session.
    """
    settings = settings or current_settings()
    windows: list[TimeWindow] = []

    day_blocked, day_reason = _daytime_blocked(date, israel)
    try:
        tomorrow = date + datetime.timedelta(days=1)
    except OverflowError:
        # date.max: there is no following day to consult. Treat the evening as
        # ordinary rather than letting the arithmetic take the caller down —
        # the same degrade-never-raise guarantee hebrew_calendar makes.
        tomorrow = date
    eve_blocked = _starts_at_sundown(tomorrow, israel) if tomorrow != date else False
    _, tomorrow_reason = _daytime_blocked(tomorrow, israel) if tomorrow != date else (False, "")

    times = _sun_times(date, settings.latitude, settings.longitude,
                       settings.timezone, settings.tzeit_depression)
    if times is None:
        # No solar data: fall back to fixed civil hours rather than refusing
        # to schedule at all.
        sunrise_t, sunset_t, tzeit_t = (
            datetime.time(6, 30), datetime.time(18, 30), datetime.time(19, 10)
        )
    else:
        sunrise_t, sunset_t, tzeit_t = times

    # --- the day itself ---------------------------------------------------
    if not day_blocked:
        start = max(sunrise_t, datetime.time(settings.earliest_hour, 0))
        if eve_blocked:
            # Erev Shabbat / erev chag: finish, and be home, well before candle
            # lighting. This is what turns Friday 11 Sep 2026 into a morning-only
            # day rather than a lost one.
            cl = _shift(sunset_t, -settings.candle_lighting_minutes)
            end = _shift(cl, -settings.erev_buffer_minutes)
            label = "morning"
        else:
            # An ordinary day runs from first light to a civil cut-off, not to
            # sunset: an 18:30 weeknight run in October is the norm here, not an
            # exception, and stopping the window at sunset would make the
            # post-18-October evening plan unschedulable.
            end = settings.latest_evening
            label = "daytime"
        if end > start:
            windows.append(TimeWindow(start=start, end=end, label=label))

    # --- the evening on the far side of a blocked day -----------------------
    # Only reachable when the day just ended was blocked and the next one is
    # not itself bound from sundown: motzei Shabbat, or motzei chag. Always
    # marked fallback so the scheduler spends it only to save a lost session.
    elif not eve_blocked:
        eve_start = _shift(tzeit_t, settings.motzei_buffer_minutes)
        if eve_start < settings.latest_evening:
            windows.append(TimeWindow(
                start=eve_start, end=settings.latest_evening,
                label="evening", fallback=True,
            ))

    # --- summarise ---------------------------------------------------------
    labels = {w.label for w in windows}
    if not windows:
        status: Status = "blocked"
    elif labels == {"evening"}:
        status = "evening_only"
    elif labels == {"morning"}:
        status = "daytime_only"
    else:
        status = "free"

    reason = day_reason
    if not reason and status == "daytime_only":
        reason = f"Erev {tomorrow_reason}" if tomorrow_reason else "Erev Shabbat"

    return DayAvailability(
        date=date,
        status=status,
        windows=tuple(windows),
        reason=reason,
        holiday_name=day_reason or "",
    )


def blocked_days(
    start: datetime.date,
    end: datetime.date,
    settings: ObservanceSettings | None = None,
    israel: bool = True,
) -> list[DayAvailability]:
    """Every day in [start, end] that is not fully free — for prompts and previews."""
    settings = settings or current_settings()
    out: list[DayAvailability] = []
    cur = start
    while cur <= end:
        av = availability(cur, settings, israel)
        if av.status != "free":
            out.append(av)
        cur += datetime.timedelta(days=1)
    return out


# ---------------------------------------------------------------------------
# Holy windows — when Shabbat / yom tov begins and ends, to the second
# ---------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class HolyWindow:
    """One unbroken stretch of Shabbat and/or yom tov, from candle lighting to tzeit.

    Consecutive holy days are ONE window: Rosh Hashanah running into Shabbat
    is lit once, on the first evening, and ends once, at nightfall after the
    last day — there is no boundary in between to mark.

    `start` and `end` are timezone-aware, in the observance location's zone,
    and keep their seconds. They are the SAME instants the recurring-series
    skip in `db.py` compares against (`candle_lighting(eve)` and `tzeit(last)`,
    microseconds dropped), so a line drawn here is exactly where the calendar
    starts and stops refusing to book.
    """

    start: datetime.datetime      # candle lighting on the eve of the first day
    end: datetime.datetime        # tzeit on the last day
    start_name: str               # what begins: "Shabbat", "Rosh Hashana", ...
    end_name: str                 # what ends
    days: tuple[datetime.date, ...]
    israel: bool = True

    @property
    def name(self) -> str:
        """Every distinct day name in order — "Rosh Hashana & Shabbat"."""
        names: list[str] = []
        for d in self.days:
            n = _holy_day_name(d, self.israel)
            if n not in names:
                names.append(n)
        return " & ".join(names)

    @property
    def start_label(self) -> str:
        """Candle lighting as a minute, TRUNCATED — never later than the real time."""
        return self.start.strftime("%H:%M")

    @property
    def end_label(self) -> str:
        """Nightfall as a minute, rounded UP — never earlier than the real time.

        The one direction that matters for a boundary: a minute shown for the
        end of Shabbat must not fall before Shabbat has ended.
        """
        end = self.end
        if end.second or end.microsecond:
            end = end.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        return end.strftime("%H:%M")

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "start_name": self.start_name,
            "end_name": self.end_name,
            "start": self.start.isoformat(timespec="seconds"),
            "end": self.end.isoformat(timespec="seconds"),
            "start_label": self.start_label,
            "end_label": self.end_label,
            "days": [d.isoformat() for d in self.days],
        }


def _holy_day_name(date: datetime.date, israel: bool) -> str:
    """The yom tov's name, else 'Shabbat', else '' on an ordinary day.

    A yom tov that falls on Shabbat is called by the yom tov's name: the
    label has a few centimetres of a phone's week column to live in, and the
    festival is the thing worth reading there.
    """
    yt = yom_tov_name(date, israel)
    if yt:
        return yt
    return "Shabbat" if is_shabbat(date) else ""


def holy_windows(
    start: datetime.date,
    end: datetime.date,
    settings: ObservanceSettings | None = None,
    israel: bool = True,
) -> list[HolyWindow]:
    """Every Shabbat / yom tov window that touches a civil date in [start, end].

    A window touches its eve (candle lighting falls on it) through its last
    day. When either boundary cannot be computed — polar latitudes, astral
    without data — the window is LEFT OUT rather than guessed: a line drawn
    at a made-up minute is worse than no line, because the minute is the
    whole point.
    """
    settings = settings or current_settings()
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(settings.timezone)
    except Exception:
        return []

    # A window can reach back a few days before `start` (Rosh Hashanah into
    # Shabbat is three), so scan a margin either side and filter at the end.
    margin = datetime.timedelta(days=4)
    try:
        cur, stop = start - margin, end + margin
    except OverflowError:
        return []

    groups: list[list[datetime.date]] = []
    while cur <= stop:
        if _holy_day_name(cur, israel):
            if groups and groups[-1][-1] == cur - datetime.timedelta(days=1):
                groups[-1].append(cur)
            else:
                groups.append([cur])
        cur += datetime.timedelta(days=1)

    out: list[HolyWindow] = []
    for days in groups:
        eve, last = days[0] - datetime.timedelta(days=1), days[-1]
        if last < start or eve > end:
            continue
        # A group cut off by the scan margin has an edge we did not see;
        # the margin is wider than any real run, so this never fires on one.
        if days[0] == start - margin or days[-1] == stop:
            continue
        lit = candle_lighting(eve, settings)
        night = tzeit(last, settings)
        if lit is None or night is None:
            continue
        out.append(HolyWindow(
            start=datetime.datetime.combine(eve, lit.replace(microsecond=0), tzinfo=tz),
            end=datetime.datetime.combine(last, night.replace(microsecond=0), tzinfo=tz),
            start_name=_holy_day_name(days[0], israel),
            end_name=_holy_day_name(days[-1], israel),
            days=tuple(days),
            israel=israel,
        ))
    return out


def place_key(settings: ObservanceSettings | None = None) -> str:
    """A fingerprint of everything that moves a window's minutes.

    A client caching windows keeps this beside them: when a fresh answer
    carries a different key the phone has moved (or the offsets were edited),
    and every cached window — not just the refetched month — is stale.
    """
    s = settings or current_settings()
    return (f"{s.latitude:.4f},{s.longitude:.4f},{s.timezone},"
            f"{s.candle_lighting_minutes},{s.tzeit_depression}")


def holy_windows_payload(
    start: datetime.date,
    end: datetime.date,
    settings: ObservanceSettings | None = None,
    israel: bool = True,
) -> dict:
    """`holy_windows` as JSON, with the place they were computed for.

    One shape for `GET /observance/windows` and `/sync/bootstrap`, so the
    phone caches both the same way.
    """
    s = settings or current_settings()
    return {
        "place": {"latitude": s.latitude, "longitude": s.longitude,
                  "timezone": s.timezone, "city": s.city,
                  "source": "device" if get_location() else "config"},
        "place_key": place_key(s),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "windows": [w.as_dict() for w in holy_windows(start, end, s, israel)],
    }
