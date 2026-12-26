"""Configuration loading and validation."""

import copy
import os
import time
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from assistant.exceptions import ConfigError


class HotkeyConfig(BaseModel):
    modifiers: list[str]
    key: str

    @field_validator("modifiers")
    @classmethod
    def validate_modifiers(cls, v: list[str]) -> list[str]:
        allowed = {"cmd", "shift", "ctrl", "alt"}
        for m in v:
            if m not in allowed:
                raise ValueError(f"Unknown modifier '{m}'. Allowed: {allowed}")
        return v


class WhisperConfig(BaseModel):
    model_size: str = "base"
    compute_type: str = "int8"
    device: str = "cpu"
    language: str | None = "en"
    beam_size: int = 1  # 1 = greedy decode; faster for short voice commands


class MlxWhisperConfig(BaseModel):
    """Whisper on the Apple GPU via MLX (stt_engine: "mlx")."""
    model: str = "mlx-community/whisper-base-mlx"   # …/whisper-small-mlx, …/whisper-large-v3-turbo
    language: str | None = "en"


class OllamaConfig(BaseModel):
    base_url: str = "http://localhost:11434"
    model: str = "llama3.1:8b"
    temperature: float = 0.1
    timeout_seconds: int = 60
    # Keep the model resident in memory between commands ("30m", "-1" = forever).
    # Ollama's default (5 min) means the first command after a pause pays a
    # multi-second reload — that's most of the perceived latency.
    keep_alive: int | str = -1   # int seconds (-1 = forever) or "30m"
    # Two-tier models: `model` answers the user (latency matters); `verify_model`
    # does the background self-check / re-reasoning where a slower, stronger
    # model is fine. None = same as `model`.
    verify_model: str | None = None
    # Context window. Ollama's default (4096) is SMALLER than our system prompt
    # (~4k tokens): the window overflows on every call, the prefix cache is
    # lost and the date table gets truncated. 8192 fits prompt + few-shot + output.
    num_ctx: int = 8192
    # Warm the model at startup so the first command is fast.
    warm_up: bool = True


class GpuConfig(BaseModel):
    """Models on the graphics cards (assistant/gpu/). The CHOICES (mode, which card
    each model uses) are not here: they live in the placement store, changed
    from Settings."""
    #: The program that runs the models (assistant/gpu/server.py, SERVERS).
    server: str = "ollama"
    #: {model: context size}: one size per model for the whole app, taken in
    #: graphics memory when the model loads. The command model's is
    #: `ollama.num_ctx`; a model with none here gets 8192.
    contexts: dict[str, int] = {"qwen3.6:27b": 16384, "qwen3:14b": 16384}
    #: how long a model other than the command model stays loaded after its last call
    keep_loaded: str = "10m"


class OpenAIConfig(BaseModel):
    api_key: str | None = None
    model: str = "gpt-4o"
    temperature: float = 0.1


class GeminiConfig(BaseModel):
    api_key: str | None = None
    model: str = "gemini-1.5-pro"
    temperature: float = 0.1


class ClaudeConfig(BaseModel):
    api_key: str | None = None
    model: str = "claude-3-5-sonnet-20240620"
    temperature: float = 0.1


class MicrosoftConfig(BaseModel):
    client_id: str
    tenant_id: str = "common"
    token_cache_path: str = "~/.assistant_tools/msal_token_cache.json"


class AudioConfig(BaseModel):
    silence_threshold: float = 0.01
    silence_duration_sec: float = 20.0   # stop after 20s of silence
    max_recording_sec: int = 120         # hard cap
    # Comma-separated words/phrases that trigger early recording stop.
    # Merged with the built-in defaults (execute, done, stop, …).
    stop_phrases: list[str] = []
    # Optional spoken separator between multiple events in one recording.
    # When non-empty, the transcript is split on this phrase and each
    # segment is parsed independently (faster — avoids LLM for multi-event).
    # Recommended: "next event"  e.g. "meeting at 10am next event lunch at noon"
    event_separator: str = ""
    # After recording, show a Redo / Add more / Send bar for `review_seconds`
    # before sending (the same bar the iPhone shows). A spoken stop word
    # ("execute", "done", …) always sends immediately — saying it *is* the
    # decision, so there's nothing left to wait for.
    review_before_send: bool = True
    review_seconds: int = 3


class TTSConfig(BaseModel):
    mute: bool = False
    voice: str = "Samantha"
    rate: int = 200


class TodoSyncConfig(BaseModel):
    mode: Literal["today", "general", "off"] = "off"
    auto_sync_on_open: bool = False


class TodoConfig(BaseModel):
    sync: TodoSyncConfig = TodoSyncConfig()
    show_completed: bool = False
    # "Tag mode": every newly created task (Mac UI, voice, API without explicit
    # tags) automatically gets this tag. Empty = off.
    auto_tag: str = ""
    # When no tag was said and tag mode is off, infer one from the title
    # ("buy chicken" → Groceries). Only tags already in the palette are used.
    auto_tag_infer: bool = True
    # Second net under `client_token` for callers that send no token at all.
    # A token-less POST /todos naming a task that is ALREADY open, spelled the
    # same, in the same list, and created less than this many seconds ago is
    # treated as a replay of that create rather than a new ask. The partial
    # unique index only referees non-empty tokens, so without this a token-less
    # client could still stack copies — which is exactly how 45 "buy groceries"
    # rows accumulated (2026-08-31..09-07). 0 disables the net.
    duplicate_window_seconds: int = 120
    # A SECOND tag (DEVQA Q100, Gil 2026-11-30: "allow secondary tag if the
    # probability without looking at the primary tag is high enough … default
    # on"): added only when another tag's OWN score (one-vs-rest, never
    # conditioned on the first) reaches the threshold. Settings ▸ Tasks.
    # OFF by default since 2026-12-01 (Gil): on unseen subjects half the
    # second tags were wrong (label/experiments/RESULTS.md, 72c); on again
    # once the retrained tagger (72d) shows better on the test split.
    second_tag: bool = False
    second_tag_threshold: float = 0.6
    # A task's files live on the hub (Gil, 2026-12-02). "every_device": each
    # device downloads every file and keeps it, so it opens offline;
    # "on_demand": a file is fetched from the hub when it is opened. Anything
    # else reads as on_demand (features/tasks/attachments.py).
    attachment_copies: str = "on_demand"

    @field_validator("second_tag_threshold")
    @classmethod
    def _threshold(cls, v: float) -> float:
        v = float(v)
        if not 0.3 <= v <= 0.99:
            raise ValueError("second_tag_threshold is between 0.3 and 0.99")
        return v


# The longest fade delay the HUD honours (ui.thinking_hide_after_sec): a
# hand-edited huge value would overflow QTimer's int. Settings' box spans it.
THINKING_HIDE_MAX_SEC = 3600.0


class UIConfig(BaseModel):
    # The view the calendar window opens on (Settings → Appearance). Week by
    # default (Gil, 2026-09-24); the phone keeps its own choice.
    start_view: Literal["month", "week", "day", "agenda"] = "week"
    # How the toolbar mic shows it is hearing you while it listens
    # (calendar_ui/mic_meter.py, Gil 2026-10-09): bars beside it, or rings,
    # a sunburst or dancing dots around it. Edited in Settings ▸ Voice; the
    # phone keeps its own choice.
    mic_visual: Literal["bars", "rings", "sunburst", "dots"] = "bars"
    # How overlapping events are drawn in Day and Week (calendar_ui/stack_layout.py,
    # Gil 2026-12-06): a small even indent, the binder stack, side-by-side lanes,
    # or a long event as a band beside the short ones. Settings ▸ Appearance.
    overlap_layout: Literal["indent", "stack", "lanes", "band"] = "indent"
    # The hours Week and Day fit to the window, first to last (24 = midnight);
    # the rest stay a scroll away (calendar_ui/visible_hours.py).
    hours_from: int = 7
    hours_to: int = 24
    # How the calendar is drawn (calendar_ui/view_prefs.py): the week's first
    # day, the clock, the days Week shows, and a fixed hour-row height in px
    # (0 = fit the shown hours to the window).
    week_starts: Literal["sunday", "monday"] = "sunday"
    clock: Literal["12h", "24h"] = "12h"
    timezone: str = ""                  # e.g. "Europe/London"; empty = this computer's own
    week_days: list[str] = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
    hour_height: int = 0
    font_month: int = 11
    font_week: int = 11
    font_day: int = 13
    font_tasks: int = 13
    font_coursework: int = 13
    compact_ui: bool = False
    accent_color: str = "#f5a524"  # hex; brand accent used app-wide (Settings → Accent Color)
    # The tabs kept in the sidebar after Calendar and Tasks; the rest sit under
    # "More tabs" (T26, 2026-12-21). Settings ▸ Tabs; the phone keeps its own.
    front_tabs: list[str] = ["timer", "ask"]
    show_coursework: bool = True  # toggled off from Settings to hide the Coursework tab entirely
    show_week_numbers: bool = True  # ISO week number column in the month grid
    # Same per-tab switches the phone has (iOS Settings › Tabs)
    show_workout: bool = True
    show_timer: bool = True
    # Show the assistant's stage-by-stage thinking HUD while a voice command
    # runs (the Mac twin of iOS Settings › Voice › Show assistant thinking).
    # The HUD is its own app — assistant.thinking_hud — and re-reads this.
    show_thinking: bool = True
    # Seconds the HUD stays up after a command finishes, then it fades away
    # by itself; 0 = stay until closed (the old behaviour). It stays while the
    # pointer is over it, and for a result that needs you (an error, a word to
    # fix, a question, a queued command, a Revert).
    thinking_hide_after_sec: float = 6     # at most THINKING_HIDE_MAX_SEC
    # Which screen corner the thinking HUD parks itself in (until you drag it).
    thinking_corner: Literal["bottom-right", "bottom-left", "top-right", "top-left"] = "bottom-right"


class ApiConfig(BaseModel):
    key: str | None = None   # X-API-Key header value; null = no auth required
    # Where the phone API listens. The launcher passes --port; this is what
    # other local processes (the thinking HUD) use to reach it.
    port: int = 8080


class PairingConfig(BaseModel):
    """How devices find and join this server (DEVQA Q69, assistant/pairing/)."""
    # Announce the server on the local network (Bonjour) so a phone on the
    # same Wi-Fi lists it — no address to type.
    advertise: bool = True
    # How long a QR code's one-time code stays valid.
    code_minutes: int = 10
    # True: a device on another machine can join ONLY with a one-time code
    # (the QR); plain /devices/enroll then answers 403 except from this Mac.
    require_code: bool = False


class OccasionsConfig(BaseModel):
    """Occasions and extra calendars (assistant/occasions/, DEVQA Q73)."""
    # Which Jewish holidays show as banners (display only — the Shabbat /
    # yom tov rules always see every holiday).
    holiday_types: list[str] = ["major", "minor", "fast", "modern"]
    # Jewish weekly extras, each its own switch.
    parasha: bool = True
    omer: bool = True
    rosh_chodesh: bool = True
    daf_yomi: bool = False
    # Other calendars. country: an ISO code ("US", "GB", "IL", …); "" = off.
    country: str = ""
    christian: bool = False
    islamic: bool = False
    # Banner colour per kind of occasion / calendar.
    colors: dict[str, str] = {
        "birthday": "#ec4899", "anniversary": "#f43f5e", "yahrzeit": "#94a3b8",
        "countdown": "#f5a524", "custom": "#8b5cf6", "jewish": "#d4a72c",
        "national": "#0ea5e9", "christian": "#22c55e", "islamic": "#14b8a6",
    }
    # Days ahead a reminder comes, per kind (0 = on the day; -1 = none).
    remind_days: dict[str, int] = {
        "birthday": 3, "anniversary": 3, "yahrzeit": 1, "countdown": 0, "custom": 1,
    }
    # Which days the assistant reads BY NAME in a command (assistant/
    # named_days.py): "on 12 Adar", "erev Pesach" (jewish); "on Easter"
    # (christian); "on Eid al-Fitr" (islamic); "on Dana's birthday" (mine).
    # A family switched off reads exactly as it did before there was a reader.
    by_name: dict[str, bool] = {"jewish": True, "christian": True, "islamic": True,
                                "mine": True}


class HebrewCalendarConfig(BaseModel):
    # Settings ▸ "Jewish features": the one switch over everything Jewish (Gil,
    # 2026-12-26). Off, `_without_jewish` reads every part as off, whatever its own
    # line says. Not written: on when any part of the calendar is.
    enabled: bool = True
    # "english" = Gregorian only, "hebrew" = Hebrew (gematria) only, "both" = show both
    display_mode: Literal["english", "hebrew", "both"] = "both"
    show_holidays: bool = True
    # True = Israel holiday schedule (1-day Yom Tov); False = Diaspora (2-day)
    israel_holidays: bool = True
    # Yellow lines on the Day and Week grids at the exact minute Shabbat / yom
    # tov begins (candle lighting) and ends (tzeit), from observance.py.
    show_shabbat_times: bool = True
    # Each kind of day tinted, the whole day, in its own colour (2026-11-30):
    # shabbat, chag, chol_hamoed, fast_major, fast_minor, festive, national.
    # Display only: what may be booked is the observance switches' business.
    tint_days: bool = True
    # Overrides of observance.DEFAULT_DAY_COLORS, "#rrggbb" per kind.
    day_colors: dict[str, str] = Field(default_factory=dict)


class ObservanceConfig(BaseModel):
    """Where sundown is computed for, and how much room to leave around it.

    Drives workout scheduling only (see assistant/observance.py) — the Hebrew
    date *display* settings live in HebrewCalendarConfig above and are
    deliberately separate: one answers "what is today called?", this one
    answers "may I train, and when?".
    """
    # The master gate observance.is_enabled() reads. This field existing here
    # is what makes the yaml key real: pydantic silently discards unknown
    # keys, so before it was declared, `enabled: false` in config.yaml was
    # dropped on load and only the MACALENDAR_OBSERVANCE env override worked.
    enabled: bool = True
    latitude: float = 31.7683            # Jerusalem
    longitude: float = 35.2137
    timezone: str = "Asia/Jerusalem"
    city: str = "Jerusalem"
    # Solar depression for tzeit hakochavim; 8.5 deg is common Israeli practice.
    tzeit_depression: float = 8.5
    candle_lighting_minutes: int = 18
    # How long before candle lighting a session must be finished.
    erev_buffer_minutes: int = 90
    motzei_buffer_minutes: int = 30
    earliest_hour: int = 5
    latest_evening: str = "22:30"
    # Minor fasts (Tzom Gedalia, 17 Tammuz...) as full rest days rather than
    # pushing the session past nightfall.
    minor_fast_is_rest_day: bool = True
    # Allow motzei Shabbat / motzei chag as a last resort when a chag would
    # otherwise cost a session outright.
    allow_motzei_fallback: bool = True


class NotificationsConfig(BaseModel):
    """Pre-event notifications (see assistant/notify.py for the policy).

    category_leads maps a category name to its lead in minutes; 0 MUTES the
    whole category (Gil's rule), mirroring the event-level 0 = "explicitly
    none". default_lead_minutes 0 means opt-in only: reminders fire only
    where an event or category asked for one."""
    enabled: bool = True

    # THE DAY PANEL (Gil, 2026-09-11): "it's on or off and it shows in a nice
    # manner the event calendar and tasks for today". One summary of the day,
    # not a stream of things about to start — so `daily_digest` is the single
    # switch the iOS app exposes, and `digest_time` is a config knob rather
    # than another control to think about.
    daily_digest: bool = True
    digest_time: str = "07:00"          # local, HH:MM

    # THE LOCK-SCREEN AGENDA CARD, iPhone only (Gil, 2026-09-17). Shared here
    # rather than kept device-local so the two apps cannot disagree about it and
    # the choice survives a reinstall — the same reason `daily_digest` is shared.
    # The Mac draws no Live Activity, so nothing on the Mac READS this; the Mac's
    # settings dialog only offers it, and the phone is what acts on it.
    #
    # The phone also keeps it in UserDefaults (`agendaCardEnabled`), because
    # `LiveActivityManager` has to answer "is this on?" synchronously and with no
    # server in reach. This field is the shared truth; that key is its cache.
    agenda_card: bool = True

    # SHARED CALENDARS, in their own group (Gil, 2026-12-20, amending DEVQA
    # Q67's "never"): what people share with you notifies again, kept apart
    # from your own, and WHERE is a switch per surface. The lock-screen card
    # and the widget are on by default; the day panel and the reminders are
    # off. Only people who share WITH you count — the admin's "show in my
    # calendar" switches are a view, not a subscription.
    shared_lock_screen: bool = True
    shared_day_panel: bool = False
    shared_reminders: bool = False

    # The PRE-EVENT reminders (a banner N minutes before something starts).
    # Off by default since the day panel replaced them — Gil asked for the
    # panel "and not when something is about to pop up". The machinery below
    # is intact and dormant rather than deleted: `reminder_minutes` is a
    # frozen engine contract and "with a 15 minute reminder" still parses and
    # stores, so turning this back on restores it whole.
    pre_event: bool = False
    default_lead_minutes: int = 0
    category_leads: dict[str, int] = {}

    respect_observance: bool = True
    catch_up_minutes: int = 10          # Mac: fire late if missed by <= this
    sound: bool = True
    speak: bool = False                 # Mac only: read aloud via tts


class NLUConfig(BaseModel):
    # Words that trigger instant fast-path create + background LLM title fix.
    # When a voice command's extracted title matches one of these, the event is
    # created immediately with the keyword as a placeholder title, then the LLM
    # silently patches it with a proper title derived from the full transcript.
    event_keywords: list[str] = ["meeting", "appointment", "activity"]
    # Few-shot personalisation: inject the k most similar past commands
    # (with user corrections) into the LLM prompt. 0 = off — run 7 measured
    # no effect at k=4 (98% vs 97%, and 100% on the only path that reads
    # them), so the engine ships without it; rows 74/76 are the experiments
    # that would justify turning it back on.
    memory_examples: int = 0
    # Record every command + outcome to ~/.assistant_tools/nlu_memory.db
    memory_enabled: bool = True


class EngineConfig(BaseModel):
    """The engine's knobs (DOCUMENTATION/ENGINE.md). Stage behaviour only —
    the routing threshold stays with the rule parser."""
    # The assistant's on/off switch (Settings ▸ Assistant, on the Mac and the
    # phone). Off: no command reaches the engine — voice or typed — and the
    # mics are disabled; the calendar itself works as always.
    enabled: bool = True
    # Step 1's gate: when the vocabulary doubts a word, ask the speaker to
    # check the transcription before anything executes (clients that declared
    # supports_edit only). Off = proceed with the best guess + tap-a-word.
    confirm_transcript: bool = False
    # Step 4's gate: an interrogative create ("should I add yoga tomorrow?")
    # is offered for confirmation instead of being executed or dropped
    # (clients that declared supports_confirm only). Off = the pre-ruling
    # behaviour, where deep decides on its own.
    confirm_create: bool = True
    # Step 6 on the fast track: cross-check every command, or only ones the
    # rules were less sure about. Decided by loop telemetry, not by taste.
    reconcile: Literal["always", "uncertain"] = "always"
    # Escape hatch: route everything through the foreground deep track.
    fast_track: bool = True
    # The event-or-to-do router (decompose_validate/kind_router.py, Gil
    # 2026-09-24: "basic rules, otherwise model"): off = the tagger's catch-all
    # `event` stands on the items no rule decided.
    kind_router: bool = True
    # Step 0: queued commands are coalesced into one ("…")and("…") input up
    # to this budget; overflow runs sequentially.
    coalesce_max_tokens: int = 300
    # A ceiling on what the engine itself may BUILD for a create_event — never
    # applied to a manual GUI edit, which never reaches this stage. Exceeding
    # it clips end_time back to start_time + this many hours.
    max_event_hours: float = 4.0
    # A window the engine will not place a start or end time in without
    # saying so — a FLAG, not a clip, on ANY engine-built create_event
    # (spoken or defaulted). "HH:MM"; start > end means it spans midnight.
    quiet_hours_start: str = "23:00"
    quiet_hours_end: str = "06:00"


class EventsConfig(BaseModel):
    """How long an event lasts when its end was not said, and how far apart
    chained events sit (DEVQA Q51, Gil 2026-09-25). `assistant/event_defaults.py`
    is the one read: a category's own `default_minutes` / `chain_gap_minutes`
    wins, then these, then the built-in 60 / 0.

    Out-of-range or unreadable values are CLAMPED rather than refused: a bad
    number here would otherwise fail `AppConfig` as a whole, and the assistant
    would not boot over an event length."""
    event_length_minutes: int = 60
    chain_gap_minutes: int = 0

    @field_validator("event_length_minutes", mode="before")
    @classmethod
    def _clamp_length(cls, v):
        return _clamp_minutes(v, 60, low=MIN_EVENT_LENGTH)

    @field_validator("chain_gap_minutes", mode="before")
    @classmethod
    def _clamp_gap(cls, v):
        return _clamp_minutes(v, 0, low=0)

    # A SERIES WITH NO END GETS A DEFAULT ONE (DEVQA Q57, Gil 2026-09-26: *"for
    # daily up to 2 weeks default, for weekly up to 8 weeks, monthly up to 12
    # months, yearly up to 10 years. can be changed in settings."*) — each in
    # its own cadence's unit, so the number is also how many times it happens.
    series_end_daily_days: int = 14
    series_end_weekly_weeks: int = 8
    series_end_monthly_months: int = 12
    series_end_yearly_years: int = 10

    @field_validator("series_end_daily_days", "series_end_weekly_weeks",
                     "series_end_monthly_months", "series_end_yearly_years", mode="before")
    @classmethod
    def _clamp_series(cls, v, info):
        default, top = SERIES_END_BOUNDS[info.field_name]
        if isinstance(v, bool):
            return default
        try:
            return max(1, min(top, int(v)))
        except (TypeError, ValueError):
            return default


#: field -> (default, the most a setting may ask for). Bounded so a slip in
#: Settings cannot write a series out for centuries.
SERIES_END_BOUNDS = {
    "series_end_daily_days": (14, 366),
    "series_end_weekly_weeks": (8, 104),
    "series_end_monthly_months": (12, 120),
    "series_end_yearly_years": (10, 50),
}

#: The bounds every surface uses for the two event defaults (the Mac spin
#: boxes, the phone's steppers, `PATCH /config`). A zero length is refused
#: because `fill_defaults` treats end == start as "no end said".
MIN_EVENT_LENGTH = 5
MAX_EVENT_MINUTES = 24 * 60


def _clamp_minutes(v, default: int, low: int) -> int:
    if isinstance(v, bool):
        return default
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(low, min(MAX_EVENT_MINUTES, n))


class TitleEmojiConfig(BaseModel):
    """Icons beside titles (TASKS 51): up to `count` icons are drawn beside an
    event's or a to-do's title, one per word that clearly names one (a dog
    for "walk my dog"); the title itself stays words. 0 = off (the default),
    1 or 2. Each KIND has its own switch, on unless set off (Gil, 2026-10-01)
    — the keys are `title_icons.GROUPS`, and a test keeps the two lists
    equal. The key is still `title_emoji`: it predates the drawings, and
    every saved config uses it. `engine/label/title_icons.py`."""
    count: int = 0
    animals: bool = True
    sport: bool = True
    health: bool = True
    food: bool = True
    occasions: bool = True
    travel: bool = True
    home: bool = True
    work: bool = True
    jewish: bool = True

    @field_validator("count")
    @classmethod
    def _count(cls, v: int) -> int:
        if v not in (0, 1, 2):
            raise ValueError("title_emoji.count must be 0, 1 or 2")
        return v


class LabelsConfig(BaseModel):
    """The learned labellers (`assistant/engine/label/`).

    DECLARED, not just documented. pydantic silently DISCARDS a section that is
    not a field — `observance.enabled` was set in config.yaml and ignored for
    weeks because of exactly that, and the fix was declaring it. A flag the user
    can set and the code can never see is worse than no flag.

    Both default OFF. A model deciding an event's category changes what lands on
    the calendar, so it ships behind a switch with the keyword rules as the
    default — the same caution `self_check_apply` carries.
    """

    model_event: bool = False
    model_task: bool = False
    #: MODEL FIRST (Gil, 2026-09-22: "I want the ML models on that instead of
    #: rule based"). Off: the model only fills a row the rules had no opinion
    #: about. On: a confident model answer wins over the rules' guess, and the
    #: rules answer only where the model abstains. Needs `model_event` /
    #: `model_task` on too; a missing or unconfident model still falls back.
    model_first: bool = False


class JudeConfig(BaseModel):
    """Jude — the Judaic study assistant, integrated but NOT vendored.

    Jude is its own repository (github.com/GilCaplan/JudeTheJudaicChatBot) with
    its own corpus and a ~3 GB vector index; copying it in here would make this
    repo unclonable and would fork a project that is still being worked on. So
    `path` points at a checkout beside this one, and anyone else clones that
    repo themselves — see assistant/jude/ARCHITECTURE.md.

    Not found, or `enabled: false`, means every Jude surface says so politely
    and nothing else changes.
    """
    enabled: bool = False
    # Relative to this repository's root, or absolute. "~" is expanded.
    path: str = "../JudeTheJudaicChatBot"
    port: int = 8000
    # Start Jude's server ourselves when it is not already listening. Off means
    # "I run it myself"; the bridge then only connects.
    autostart: bool = True
    # Which Ollama model Jude's roles use. Empty = whatever `ollama.model` is,
    # so Jude and the assistant share one loaded model rather than making a
    # laptop hold two.
    model: str = ""
    # Jude ships a cloud fallback cascade (Gemini → LLMod → Ollama). This
    # project does not touch the internet — tests/unit/test_offline.py fails
    # the build if that stops being true — so every role is pinned to local
    # Ollama. Setting this true hands Jude back its own .env and its cloud
    # providers; it is then YOUR call, and the traffic is Jude's, not the
    # assistant's. The ollama gate stays in place either way.
    allow_cloud: bool = False
    # Where the arbitrating ollama proxy listens. Jude is pointed at THIS
    # rather than at ollama, so every call it makes passes through
    # model_protocol.hold() like every call this project makes — see
    # assistant/integrations/ollama_gate.py. It must not be ollama's own port.
    gate_port: int = 11435
    # "background" (default) or "live". Background makes Jude YIELD the model
    # to voice commands between calls; live makes it race them, which is the
    # contention the gate exists to remove. See ollama_gate.py for why the
    # asymmetry means "live" is almost never what you want here.
    priority: str = "background"


class CalendarSyncConfig(BaseModel):
    """The brain's periodic sync of connected calendars (ICS links, Outlook,
    Google). Runs in `assistant.api`, so it keeps going with the calendar window
    closed. Nothing is contacted unless a source is actually connected — hosted
    calendar sync is the one documented OPT-IN exception to "never touches the
    internet" (DOCUMENTATION/CALENDAR_SYNC.md)."""
    enabled: bool = True
    interval_minutes: int = 15


class SyncConfig(BaseModel):
    """This machine as a REPLICA of another MACalendar server (the hub):
    it keeps its own file — so it works with the hub away — and sends every
    change to the hub and takes the hub's (assistant/sync/ARCHITECTURE.md).
    Empty `hub` = this machine is its own server, as before."""
    hub: str = ""                 # e.g. "http://100.x.y.z:8080"
    api_key: str = ""             # the hub's `api.key`, if it set one
    replica_name: str = ""        # how the hub names this machine; default: the hostname
    pull_seconds: float = 3.0     # how often to ask the hub what changed
    port: int = 8080              # this machine's API port, in the addresses it tells the hub —
                                  # the phone's way back to it when the hub is away (DEVQA Q96)


class GoogleCalendarConfig(BaseModel):
    """Google Calendar two-way sync. OFF until credentials exist: with no
    Desktop client JSON at `client_secret_path` and no `ios_client_id`, every
    surface reports "set-up needed" and the sync never calls Google.
    See DOCUMENTATION/CALENDAR_SYNC.md for creating both clients."""
    enabled: bool = True
    # The "Desktop app" OAuth client JSON downloaded from Google Cloud. Signing
    # in FROM THE MAC uses it (loopback redirect to 127.0.0.1).
    client_secret_path: str = "~/.assistant_tools/google_client_secret.json"
    # An "iOS" OAuth client (bundle id com.macalendar.app). Signing in FROM THE
    # PHONE uses it; iOS clients have no secret.
    ios_client_id: str = ""
    calendar_id: str = "primary"
    # Push plain local events created after connecting up to Google as well.
    # Off: only events that came FROM Google (or that you mirror one by one)
    # are pushed back.
    mirror_new_events: bool = False


class DeviceConfig(BaseModel):
    """This machine's display name (TASKS item 62). Empty = automatic: the
    ComputerName on macOS, the host name elsewhere, and the platform the OS
    reports. Read by `assistant.device_identity`, never by `source`."""
    name: str = ""
    platform: str = ""


class UpdateConfig(BaseModel):
    """Where "Update everything" reaches (TASKS 77). Per machine, in the
    gitignored config.yaml; empty means skip that device."""
    mac_host: str = ""              # user@address of the Mac (Tailscale), "" = no Mac
    mac_key: str = "~/.ssh/id_ed25519_mac"
    mac_checkout: str = ""          # the Mac's MACalendar checkout
    mac_python: str = "python3.11"  # what stage one picks on the Mac
    iphone_build_id: str = ""       # xcodebuild destination id (the phone's UDID)
    iphone_device_id: str = ""      # devicectl device id
    # the branch every device runs and updates to (Gil, 2026-12-22): "dev" while
    # testing, main reached only by a dev -> main PR with every check green
    branch: str = "main"


class HistoryConfig(BaseModel):
    """How long History keeps what was done by hand or by upload (TASKS 63d).
    Commands are the command memory's and keep its own retention."""
    keep_days: int = 365

    @field_validator("keep_days")
    @classmethod
    def _bounded(cls, v: int) -> int:
        return max(7, min(int(v), 3650))


class PlaygroundConfig(BaseModel):
    """The tab playground (T9). `builtin_descriptions` lists each built-in tab
    that ships a description (`playground/builtin/`) as a second row beside
    its hand-built screen, "<label> (described)", so the two can be compared;
    the hand-built one stays until the description matches it."""
    builtin_descriptions: bool = False
    #: a folder of texts a tab may read one section a day from (a text_pair
    #: with source "corpus"): `<folder>/<language>/<any group>/<work>.md`, one
    #: line per passage, `[<work> <section>:<n>] text`. A relative path is
    #: under `jude.path`. Empty: no tab reads texts. Never committed: what a
    #: person reads is theirs (config.yaml is gitignored).
    reading_corpus: str = ""
    #: the model a daily line's Suggest writes with: a larger one writes
    #: clearly better lines than the everyday parser (2026-12-07, Gil's pick),
    #: at 7-28s; empty, or a model this machine lacks, uses `ollama.model`
    suggest_model: str = "mistral-small3.2:24b"


class PhotosConfig(BaseModel):
    """Photo Finder (T9h; assistant/photos/DECISION.md). Machine-wide
    defaults; the per-user choices (K, session length, pause) live in the
    user's own photos.db and start from these."""
    #: how many results a search returns
    k: int = 20
    #: cards per "Who is this?" session
    session_length: int = 10
    #: labelled examples of a person before they are ever auto-tagged
    min_examples: int = 5
    #: the false-tag rate the auto-tag threshold is chosen for (held-out labels)
    false_tag_target: float = 0.02
    #: where the face model runs: "local" on this machine; the PC's GPU is the
    #: default host and a Mac the fallback (DECISION.md (b))
    face_device: str = "cpu"
    #: the CUDA device face work may use; the PC keeps GPU 1 idle
    gpu_index: int = 0
    #: optional local image-text ranking for the free-text part of a search
    text_ranking: bool = True
    #: leave photos of someone without a shirt out of search results (CLIP;
    #: each search can still show them)
    hide_shirtless: bool = True
    #: defensive parsing: files bigger than this are skipped (MB)
    max_file_mb: int = 80
    #: and images with more pixels than this (decompression-bomb limit)
    max_pixels: int = 90_000_000
    #: how often the PC reads new photos in the granted folders and looks
    #: inside them on its own (minutes; 0 = only when photos arrive)
    refresh_minutes: int = 60

    @field_validator("k", "session_length")
    @classmethod
    def _small(cls, v: int) -> int:
        return max(1, min(int(v), 200))

    @field_validator("min_examples")
    @classmethod
    def _floor(cls, v: int) -> int:
        return max(5, min(int(v), 500))

    @field_validator("gpu_index")
    @classmethod
    def _gpu(cls, v: int) -> int:
        return max(0, int(v))


class TranslateConfig(BaseModel):
    """The Translate tab (assistant/features/translate/)."""
    model: str = "gemma4:12b"
    batch: int = 12                  # passages between two reports of how far it is
    max_upload_mb: int = 50
    soffice: str = "soffice"         # LibreOffice, for legacy formats and to-PDF
    # How a translated file looks unless the tab says otherwise (translate/style.py)
    # The languages it starts with, by code, in order: files in translate/languages/.
    # With more than two, the tab asks which one to translate INTO.
    languages: list[str] = ["en", "he"]
    fonts: dict[str, str] = {}       # code -> font id; a language left out gets its own default
    size: float = 1.0                # 1.0 matches the original by eye
    signatures: Literal["keep", "remove"] = "keep"      # handwritten ones, in the translation
    # While this file exists a running translation waits between passages (and
    # between scan pages): a GPU watchdog writes it when the cards are under
    # strain. Empty: never waits.
    pause_file: str = ""
    names: Literal["keep", "target"] = "keep"   # names as written, or in the translation's letters


#: what "Jewish features" off means in config.yaml, block by block
JEWISH_OFF = {
    "hebrew_calendar": {"enabled": False, "display_mode": "english", "show_holidays": False,
                        "show_shabbat_times": False, "tint_days": False},
    "observance": {"enabled": False},
    "occasions": {"parasha": False, "omer": False, "rosh_chodesh": False, "daf_yomi": False},
    "title_emoji": {"jewish": False},
    "notifications": {"respect_observance": False},
    "jude": {"enabled": False},
}


def jewish_in(data: dict) -> bool:
    """Is "Jewish features" on, in config.yaml as it was read? An older file has no
    line for it: on when any part of the calendar is, and every part's default is on."""
    hc, ob = data.get("hebrew_calendar") or {}, data.get("observance") or {}
    if isinstance(hc.get("enabled"), bool):
        return hc["enabled"]
    return (hc.get("display_mode", "both") != "english" or bool(ob.get("enabled", True))
            or any(hc.get(k, True) for k in ("show_holidays", "show_shabbat_times")))


class AppConfig(BaseModel):
    hotkey: HotkeyConfig
    stt_engine: Literal["whisper", "mlx"] = "whisper"
    llm_engine: Literal["ollama", "openai", "gemini", "claude"] = "ollama"
    whisper: WhisperConfig = WhisperConfig()
    mlx_whisper: MlxWhisperConfig = MlxWhisperConfig()
    ollama: OllamaConfig = OllamaConfig()
    gpu: GpuConfig = GpuConfig()
    openai: OpenAIConfig = OpenAIConfig()
    gemini: GeminiConfig = GeminiConfig()
    claude: ClaudeConfig = ClaudeConfig()
    microsoft: MicrosoftConfig | None = None
    calendar_sync: CalendarSyncConfig = CalendarSyncConfig()
    sync: SyncConfig = SyncConfig()
    google_calendar: GoogleCalendarConfig = GoogleCalendarConfig()
    confirmation_level: int = 1
    # Apply the self-check's corrections automatically? The 2026-08-26 audit showed the
    # verifier proposes changes on ~98% of commands and fixes fewer than it breaks, so
    # by default it is ADVISORY: logged + shown in the trace, not applied.
    self_check_apply: bool = False
    labels: LabelsConfig = LabelsConfig()
    title_emoji: TitleEmojiConfig = TitleEmojiConfig()
    audio: AudioConfig = AudioConfig()
    tts: TTSConfig = TTSConfig()
    todo: TodoConfig = TodoConfig()
    api: ApiConfig = ApiConfig()
    pairing: PairingConfig = PairingConfig()
    occasions: OccasionsConfig = OccasionsConfig()
    nlu: NLUConfig = NLUConfig()
    engine: EngineConfig = EngineConfig()
    events: EventsConfig = EventsConfig()
    theme: Literal["light", "dark"] = "dark"
    ui: UIConfig = UIConfig()
    hebrew_calendar: HebrewCalendarConfig = HebrewCalendarConfig()
    observance: ObservanceConfig = ObservanceConfig()
    notifications: NotificationsConfig = NotificationsConfig()
    jude: JudeConfig = JudeConfig()
    device: DeviceConfig = DeviceConfig()
    update: UpdateConfig = UpdateConfig()
    history: HistoryConfig = HistoryConfig()
    playground: PlaygroundConfig = PlaygroundConfig()
    photos: PhotosConfig = PhotosConfig()
    translate: TranslateConfig = TranslateConfig()

    @model_validator(mode="before")
    @classmethod
    def _without_jewish(cls, data):
        if not isinstance(data, dict) or not all(isinstance(data.get(k) or {}, dict) for k in JEWISH_OFF) or jewish_in(data):
            return data
        data = {**data, **{k: {**(data.get(k) or {}), **off} for k, off in JEWISH_OFF.items()}}
        by_name = data["occasions"].get("by_name") or OccasionsConfig().by_name
        data["occasions"]["by_name"] = {**by_name, "jewish": False}
        return data

    @field_validator("confirmation_level")
    @classmethod
    def validate_confirmation_level(cls, v: int) -> int:
        if not 0 <= v <= 3:
            raise ValueError("confirmation_level must be between 0 and 3")
        return v


#: {path: (its size and time, what it says)}: parsing takes 18 ms, and one model
#: call reads the settings a dozen times
_read: dict[str, tuple[tuple[int, int], object]] = {}


def _parsed(path: str):
    """The file's own words, parsed again only when it has changed."""
    at = os.stat(path)
    stamp = (at.st_mtime_ns, at.st_size)
    if _read.get(path, (None,))[0] != stamp:
        with open(path) as f:
            _read[path] = (stamp, yaml.safe_load(f))
    return copy.deepcopy(_read[path][1])


def load_config(path: str = "config.yaml") -> AppConfig:
    """Load and validate config from a YAML file.

    Supports environment variable overrides:
      ASSISTANT_OLLAMA_MODEL   → ollama.model
      ASSISTANT_STT_ENGINE     → stt_engine
      ASSISTANT_CONFIRMATION   → confirmation_level
    """
    # MACALENDAR_CONFIG redirects the DEFAULT config, like every other store in
    # this project honours an override. It was the one that did not, and the
    # gap was not theoretical: the moment `jude.enabled` was switched on in the
    # real config.yaml, the test suite read it, found the real checkout beside
    # it, and SPAWNED JUDE'S UVICORN — a 2 GB index load, from a unit test.
    # Before that it was safe only because the flag happened to be false.
    #
    # An explicitly-named file still wins, so `load_config("config.example.yaml")`
    # is unaffected; only "the default config" is redirectable.
    if path == "config.yaml":
        path = os.environ.get("MACALENDAR_CONFIG") or path
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        raise ConfigError(
            f"Config file not found: {path}\n"
            f"Copy config.example.yaml to config.yaml and fill in your values."
        )

    try:
        data = _parsed(path)
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {path}: {e}") from e

    if data is None:
        raise ConfigError(f"Config file is empty: {path}")

    # Environment variable overrides
    if model := os.environ.get("ASSISTANT_OLLAMA_MODEL"):
        data.setdefault("ollama", {})["model"] = model
    if engine := os.environ.get("ASSISTANT_STT_ENGINE"):
        data["stt_engine"] = engine
    if level := os.environ.get("ASSISTANT_CONFIRMATION"):
        data["confirmation_level"] = int(level)

    try:
        cfg = AppConfig(**data)
    except Exception as e:
        raise ConfigError(f"Configuration error: {e}") from e
    if cfg.ui.timezone and cfg.ui.timezone != os.environ.get("TZ"):
        os.environ["TZ"] = cfg.ui.timezone      # what "now" and "today" mean here, and in what this starts
        time.tzset()
    return cfg
