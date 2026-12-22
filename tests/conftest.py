"""Shared pytest fixtures."""

from __future__ import annotations

# Point every personal store at a throwaway directory BEFORE importing anything
# from `assistant`. The calendar DB, command memory, vocabulary and event
# categories all live in ~/.assistant_tools, and their paths are read at import
# time (they're default arguments and module constants), so a fixture would run
# too late. Without this the integration tests replayed "buy milk" and
# "asdkjhaskjdh unrelated gibberish" straight into the user's real command
# memory and vocabulary, where they became few-shot examples the assistant
# learns from.
import os as _os
import sys
import tempfile as _tempfile

# torch, numpy/scipy and spaCy's BLAS each bring their own threading runtime.
# With another process already holding them — the audit harness, or a second
# pytest — the suite segfaults partway through (SIGSEGV, ~1 run in 4), which
# would eventually be mistaken for a real failure. Nothing here needs threaded
# BLAS, and pinning it to one thread makes the crash go away.
for _threads in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                 "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    _os.environ.setdefault(_threads, "1")

# No test may open a real window: the Qt widgets under test are constructed
# headless, and on a CI runner there is no display to open one on.
_os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# No test announces or browses on the network (mDNS is multicast, and
# test_offline blocks every non-loopback socket anyway). DEVQA Q69/Q70.
_os.environ["MACALENDAR_NO_DISCOVERY"] = "1"

# create_app() otherwise spawns a daemon thread that loads Whisper and spaCy
# while the suite keeps running, and the two unzipping model files on separate
# threads segfault the interpreter — the same spaCy/torch collision the BLAS
# pin above exists for. A test that builds the app wants the routes, never the
# models.
_os.environ.setdefault("MACALENDAR_NO_WARMUP", "1")
# Settings ▸ GPU starts an ollama per device the first time a model is placed
# there. A suite must never: one did, through a mode leaked between tests, and
# the server sat on a real card for hours (2026-12-15).
_os.environ.setdefault("MACALENDAR_GPU_NO_START", "1")
# ...and never decide by this computer's own cards: calls go to the (faked)
# ordinary ollama untouched. The GPU tests take this off and bring invented cards.
_os.environ.setdefault("MACALENDAR_GPU_PASSTHROUGH", "1")
# Unit tests must never reach a live model, even on a dev machine where Ollama
# happens to be up: the engine's LLM stages (segment, decompose, repair) are
# self-skipping and treat transport failure as "keep the deterministic
# reading", so refusing here keeps the suite fast and deterministic. Tests of
# the LLM paths monkeypatch assistant.engine.llm.call_json instead.
_os.environ.setdefault("MACALENDAR_LLM_DISABLED", "1")
# The live-quiet window (model_protocol.LIVE_QUIET_S, 20 s in real use): a test
# that runs a command as a real device stamps it, and every BACKGROUND call in
# a later test — the integration gate's, a board's — then waited the full 20 s
# (test_gate_forwards_to_upstream timed out on exactly that, 2026-09-24).
_os.environ.setdefault("MACALENDAR_LIVE_QUIET_S", "0.2")
# A test run is BACKGROUND traffic: if it ever does reach a model it
# stands aside for the live assistant rather than racing it.
_os.environ.setdefault("MACALENDAR_LLM_PRIORITY", "background")

_SCRATCH = _tempfile.mkdtemp(prefix="macalendar-tests-")
for _var, _name in (("MACALENDAR_DB", "calendar.db"),
                    ("MACALENDAR_MEMORY_DB", "nlu_memory.db"),
                    ("MACALENDAR_VOCAB", "vocab.json"),
                    ("MACALENDAR_CATEGORIES", "categories.json"),
                    # the device-location store was missed for a long time —
                    # its tests were writing the REAL ~/.assistant_tools/
                    # location.json (caught 2026-09-06 when two checkouts'
                    # suites raced through the shared file)
                    ("MACALENDAR_LOCATION", "location.json"),
                    # the observance exception days (2026-09-26) — a personal
                    # store the settings screens write
                    ("MACALENDAR_OBSERVANCE_EXCEPTIONS", "observance_exceptions.json"),
                    ("MACALENDAR_TRACE_BUS", "trace_bus.jsonl"),
                    # the offline reader's comparisons (2026-09-28): what was
                    # said on the phone, so a personal store like the bus
                    ("MACALENDAR_OFFLINE_LOG", "offline_readings.jsonl"),
                    # The LLM console's call log (2026-09-22, found by the
                    # first test to reach the ollama transport): a test that
                    # drives `_call_ollama` was appending to the REAL
                    # ~/.assistant_tools/llm_calls.jsonl.
                    ("MACALENDAR_LLM_BUS", "llm_calls.jsonl"),
                    # The label learner's two stores (2026-09-10). The feedback
                    # file is the one that matters: it holds the user's own
                    # CORRECTIONS, which are the only non-circular label source
                    # this project has, and a test writing junk into it trains
                    # the shipped classifier on junk. Redirected here for the
                    # same reason as the vocabulary — the paths are read at
                    # import time, so a fixture would be too late.
                    ("MACALENDAR_MODELS", "models"),
                    ("MACALENDAR_LABEL_FEEDBACK", "label_feedback.jsonl"),
                    # The cross-process model gate. Scratch it like the rest:
                    # a suite that flock()s the REAL lock file would make the
                    # running assistant wait on the test run, which is the exact
                    # interference this mechanism exists to prevent.
                    ("MACALENDAR_MODEL_LOCK", "model.lock"),
                    # The device HMAC key and the enrolment registry. A suite
                    # that enrolled into the REAL registry would fill it with
                    # phantom devices, and one that read the real SECRET would
                    # mint tokens valid against the running assistant.
                    ("MACALENDAR_DEVICE_SECRET", "device_secret"),
                    ("MACALENDAR_DEVICES", "devices.json"),
                    # Liveness beats and the HUD's own window state (2026-09-25):
                    # neither was redirected, so a suite that built the app or
                    # the HUD could write a heartbeat — a 'client-unknown' one
                    # sits in the real folder — into what `cli health` reads as
                    # the running assistant's pulse.
                    ("MACALENDAR_HEARTBEATS", "heartbeats"),
                    ("MACALENDAR_HUD_STATE", "hud_state.json"),
                    # The one-copy-per-computer locks: a suite holding a real
                    # one would stop the calendar from opening.
                    ("MACALENDAR_RUN_DIR", "run"),
                    # Automatic updates (2026-12-19): which commit each device
                    # runs and whether it is paused. A suite writing the real
                    # one would mark a device updated, or pause it, for real.
                    ("MACALENDAR_AUTO_UPDATE", "auto_update.json"),
                    # Model helpers (DEVQA Q70): the primary's helper list
                    # holds TOKENS for other machines, a helper's token file
                    # decides who may use its model, host.json is this
                    # machine's role, and logs/ is what the Servers pages read.
                    ("MACALENDAR_MODEL_HOSTS", "model_hosts.json"),
                    # Settings ▸ GPU's choices: a suite must never move the
                    # real models between cards or keep them off them.
                    ("MACALENDAR_GPU_PLACEMENT", "gpu_placement.json"),
                    ("MACALENDAR_HELPER_TOKENS", "helper_tokens.json"),
                    ("MACALENDAR_HOST_STATE", "host.json"),
                    # Occasions (Q73): birthdays, yahrzeits … a person entered.
                    ("MACALENDAR_OCCASIONS", "occasions.json"),
                    ("MACALENDAR_LOGS", "logs"),
                    # …and the console-output folder the daily log clean-up
                    # trims (host/logs.prune): never the real one from a test.
                    ("MACALENDAR_CONSOLE_LOGS", "console_logs"),
                    # The iPhone auto-reinstall's folder and its launchd agent:
                    # a suite must never pause, reschedule or uninstall the real one.
                    ("MACALENDAR_AUTORELOAD_HOME", "autoreload"),
                    ("MACALENDAR_AUTORELOAD_AGENTS", "launch_agents"),
                    # Users (2026-09-28). The registry's directory is the root
                    # of every per-user store (users/<uid>/…), so this one
                    # redirect scratches all of them; the other two are the
                    # login sessions and this machine's logged-in user.
                    ("MACALENDAR_USERS", "users.json"),
                    ("MACALENDAR_SESSIONS", "sessions.json"),
                    ("MACALENDAR_SESSION_FILE", "session.json"),
                    # Experiment checkpoints. Scratched so a suite can never
                    # RESUME a real measurement run — it would read half a
                    # board's results as its own and report a number that came
                    # from two different configurations.
                    ("MACALENDAR_CHECKPOINTS", "checkpoints"),
                    # The Mac dialog's own window chrome — currently which
                    # settings sections are folded shut. Trivial state, and
                    # still redirected: the default is the user's REAL macOS
                    # preferences, so a suite building the settings dialog would
                    # reach into the app Gil has open and fold his boxes.
                    ("MACALENDAR_UI_STATE", "ui_state.ini"),
                    # The personal LEXICON — the word lists Gil can extend from
                    # Settings. Same family as the vocabulary: hand-curated, and
                    # a suite writing junk into it would quietly change how the
                    # running assistant reads his speech.
                    ("MACALENDAR_LEXICON", "lexicon.json"),
                    # Connected-calendar credentials (2026-09-24). The token
                    # files are real sign-ins: a suite exercising connect or
                    # disconnect must never read, refresh, overwrite or DELETE
                    # them — disconnect removes the token file by design.
                    ("MACALENDAR_GOOGLE_TOKEN", "google_token.json"),
                    ("MACALENDAR_GOOGLE_CLIENT_SECRET", "google_client_secret.json"),
                    ("MACALENDAR_MSAL_CACHE", "msal_token_cache.json"),
                    # Flashcards (2026-10-11): the decks and the review history
                    # are what you studied — a suite grading cards into the real
                    # store would reschedule your exam prep.
                    ("MACALENDAR_FLASHCARDS", "flashcards.db"),
                    # the Ranker tab's own file.
                    ("MACALENDAR_RANKER", "ranker.json"),
                    # Jude's conversations (2026-10-20): what you asked it and
                    # what it answered — a suite recording turns into the real
                    # store would put test questions in your History.
                    ("MACALENDAR_JUDE_CHATS", "jude_chats.db"),
                    # a task's files on the hub, and this device's copies of them
                    # (2026-12-02): a suite adding files must not fill the real folders
                    ("MACALENDAR_TODO_FILES", "todo_files"),
                    ("MACALENDAR_ATTACHMENT_CACHE", "attachment_cache"),
                    # Photo Finder (T9h): the user's photo index, face
                    # embeddings and the names they gave people. Biometric:
                    # a suite must never index into, or delete, the real one.
                    ("MACALENDAR_PHOTOS", "photos.db"),
                    # the Translate tab's own file.
                    ("MACALENDAR_TRANSLATE", "translations.db"),
                    # what reads scanned pages: a suite must not download into the real one
                    ("MACALENDAR_OCR_DATA", "ocr"),
                    ("MACALENDAR_TRANSLATE_TERMS", "translate_terms"),
                    # the Ask tab's own file.
                    ("MACALENDAR_ASK", "ask_chats.db"),
                    # where Ask keeps its chats as files (T35): a suite must not
                    # write into the real Documents folder
                    ("MACALENDAR_ASK_FILES", "ask_files/chats")):
    _os.environ.setdefault(_var, _os.path.join(_SCRATCH, _name))

# Qt's own per-computer settings (QSettings("MACalendar", ...)): a reading's
# zoom, the task circle size. Their default home is the user's real
# ~/.config/MACalendar, so a suite moving a slider would change the app Gil has
# open (2026-12-06, the task circle size slider). Pointed at the scratch folder
# before any test builds a widget.
try:
    from PyQt6.QtCore import QSettings as _QSettings
    for _fmt in (_QSettings.Format.NativeFormat, _QSettings.Format.IniFormat):
        _QSettings.setPath(_fmt, _QSettings.Scope.UserScope, _os.path.join(_SCRATCH, "qsettings"))
except ImportError:                   # no Qt here (a server-only run): nothing to redirect
    pass

# config.yaml is WRITTEN, not just read: `PATCH /features/<name>` persists tab
# visibility there (assistant/features/settings.py). A suite toggling a feature
# would otherwise rewrite the file the running assistant boots from — and it
# rewrites the WHOLE document, so the blast radius is every setting in it, not
# just the flag under test. Seeded from the real config so what tests read is
# still representative.
_os.environ.setdefault("MACALENDAR_CONFIG", _os.path.join(_SCRATCH, "config.yaml"))
if not _os.path.exists(_os.environ["MACALENDAR_CONFIG"]):
    import shutil as _shutil
    _repo_root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    for _candidate in ("config.yaml", "config.example.yaml"):
        _src = _os.path.join(_repo_root, _candidate)
        if _os.path.exists(_src):
            _shutil.copyfile(_src, _os.environ["MACALENDAR_CONFIG"])
            break
    # EVERY INTEGRATION OFF. The scratch config is seeded from the real one, so
    # switching `jude.enabled` on for actual use leaked straight into the suite:
    # tests read it, found the real checkout beside this repo, and SPAWNED
    # JUDE'S UVICORN — a 2 GB index load, from a unit test, twice.
    #
    # Hosting somebody else's server is never something a test does by
    # accident; one that wants it running says so itself.
    try:
        import yaml as _yaml
        with open(_os.environ["MACALENDAR_CONFIG"]) as _f:
            _cfg = _yaml.safe_load(_f) or {}
        for _name in ("jude",):
            _block = _cfg.get(_name)
            if isinstance(_block, dict):
                _block["enabled"] = False
            else:
                _cfg[_name] = {"enabled": False}
        # THE JEWISH CALENDAR ON. A new install ships with it off
        # (config.example.yaml, Gil 2026-10-02), and CI seeds from that file —
        # but the suite's Shabbat, holiday and observance tests are written
        # against it on, as the real config has it. One state everywhere.
        for _sec, _vals in (("hebrew_calendar", {"display_mode": "both", "show_holidays": True,
                                                 "show_shabbat_times": True}),
                            ("observance", {"enabled": True}),
                            ("occasions", {"parasha": True, "omer": True, "rosh_chodesh": True}),
                            ("title_emoji", {"jewish": True})):
            _block = _cfg.get(_sec) if isinstance(_cfg.get(_sec), dict) else {}
            _block.update(_vals)
            _cfg[_sec] = _block
        with open(_os.environ["MACALENDAR_CONFIG"], "w") as _f:
            _yaml.safe_dump(_cfg, _f)
    except Exception:
        pass

import json
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from assistant.actions import registry as global_registry
from assistant.actions.base import BaseAction, BaseIntent
from assistant.actions.calendar.intent import CalendarIntent
from assistant.config import (
    AppConfig,
    AudioConfig,
    GoogleSTTConfig,
    HotkeyConfig,
    MicrosoftConfig,
    OllamaConfig,
    TTSConfig,
    WhisperConfig,
)

# ---------------------------------------------------------------------------
# The live API is off limits to the suite
# ---------------------------------------------------------------------------
#
# The scratch-store overrides at the top of this file redirect what THIS
# process opens. They cannot redirect an HTTP request: that is served by the
# running `assistant.api` on this Mac, which is holding the real
# ~/.assistant_tools/calendar.db — so a test that posts to localhost:8080
# writes Gil's actual data, scratch dirs or no scratch dirs.
#
# It happened. `test_thinking_hud.py` clicks the HUD's Revert button for real
# (as the UI-testing rule requires), the widget's own
# `revert_requested -> _on_revert` connection is live in the fixture, and
# `_on_revert` POSTs the captured body to `http://127.0.0.1:8080/todos` from a
# daemon thread. Every `pytest tests/unit` run therefore added one more
# "buy groceries" to the real Today list — 45 of them between 2026-08-31 and
# 2026-09-07, arriving 30s-3min after the run as the thread got its turn.
# `test_cli.py::check_engine`'s live probe was doing the same to the real
# command memory and trace bus via POST /voice/text.
#
# So: refuse, loudly, at the one chokepoint every `requests` call passes
# through. Only the MACalendar API port is blocked — Ollama on 11434 and the
# rest of loopback still work, and test_offline.py still owns the
# non-loopback rule.

def _api_ports() -> set:
    """Read at call time, so a test may point the guard at a stub's port."""
    ports = {8080}
    try:
        ports.add(int(_os.environ.get("MACALENDAR_API_PORT") or 8080))
    except (TypeError, ValueError):
        pass
    return ports


class LiveAPIBlocked(RuntimeError):
    """A test tried to reach the running assistant.api. See tests/conftest.py."""


#: Every blocked attempt, as (method, url) — asserted on by the regression test.
BLOCKED_LIVE_API_CALLS: list = []


def _refuse_if_live_api(method: str, url: str) -> None:
    """Raise if `url` points at the running assistant.api. Both transports the
    codebase uses funnel through here — `requests` (the HUD, the phone-facing
    helpers) and `urllib` (assistant.cli / `assistant doctor`)."""
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(str(url))
        host, port = parts.hostname, parts.port
    except Exception:
        return
    if host in ("127.0.0.1", "localhost", "::1") and port in _api_ports():
        BLOCKED_LIVE_API_CALLS.append((str(method).upper(), str(url)))
        raise LiveAPIBlocked(
            f"{method} {url} would hit the RUNNING assistant.api, which owns "
            "the real ~/.assistant_tools stores. Use the Flask test client "
            "(`create_app().test_client()`) or monkeypatch the caller."
        )


@pytest.fixture(autouse=True, scope="session")
def _no_live_api_calls():
    """Make a request to the live API raise instead of writing the real stores."""
    import urllib.request as _urlreq

    import requests.sessions as _sessions

    original_request = _sessions.Session.request
    original_urlopen = _urlreq.urlopen

    def guarded_request(self, method, url, *args, **kwargs):
        _refuse_if_live_api(method, url)
        return original_request(self, method, url, *args, **kwargs)

    def guarded_urlopen(url, *args, **kwargs):
        # urlopen takes a str or a Request; a Request carries its own method.
        target = getattr(url, "full_url", url)
        method = getattr(url, "get_method", lambda: "GET")()
        _refuse_if_live_api(method, target)
        return original_urlopen(url, *args, **kwargs)

    _sessions.Session.request = guarded_request
    _urlreq.urlopen = guarded_urlopen
    try:
        yield
    finally:
        _sessions.Session.request = original_request
        _urlreq.urlopen = original_urlopen


@pytest.fixture
def blocked_live_api_calls():
    """The blocked-call log, emptied for this test."""
    BLOCKED_LIVE_API_CALLS.clear()
    yield BLOCKED_LIVE_API_CALLS
    BLOCKED_LIVE_API_CALLS.clear()


# ---------------------------------------------------------------------------
# Context memory reset — clears anaphora state between tests
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_context_memory():
    """Clear ContextMemory before each test to prevent anaphora state leaking."""
    from assistant.intent.context import context_memory
    context_memory.reset()
    yield
    context_memory.reset()


@pytest.fixture(autouse=True)
def reset_settings_hook():
    """`settings_dialog.ON_OPEN` is module-level: a test that armed it and then
    failed before opening Settings must not hand the NEXT test's dialog to its
    interaction. Only touched when the (Qt) module is already loaded."""
    yield
    mod = sys.modules.get("assistant.calendar_ui.settings_dialog")
    if mod is not None:
        mod.ON_OPEN = None


@pytest.fixture(autouse=True)
def reset_voice_receipts():
    """The run-once store is module-level: two tests posting the same fake
    recording would otherwise get the first test's stored answer."""
    from assistant.api import receipts
    receipts._reset()
    yield
    receipts._reset()


# ---------------------------------------------------------------------------
# Registry isolation — MUST run before each test to prevent pollution
# ---------------------------------------------------------------------------

# Every real action, captured once at import — before any test empties the
# shared registry. `@register` fires on a module's FIRST import only, so a
# fixture that re-imports the module registers nothing the second time round.
import assistant.actions.calendar  # noqa: E402,F401
import assistant.actions.clarify  # noqa: E402,F401
import assistant.actions.occasion  # noqa: E402,F401  (Q73)
import assistant.actions.todo  # noqa: E402,F401

_REAL_ACTIONS = dict(global_registry._actions)


def _reset_server_singletons() -> None:
    """Forget the API server's cached parser, rule parser and registry.

    assistant.api.server builds an IntentParser and a RuleBasedParser once,
    lazily, on first use — and each bakes in a snapshot of the registry at
    that moment: IntentParser computes its Ollama JSON schema in __init__ from
    whatever actions were registered then, and never rebuilds it. Whichever
    test happens to touch the pipeline first freezes that snapshot for every
    test that runs after it in the same process.

    That is invisible until a test exercises the real pipeline without first
    requesting registry_with_real_actions — the registry it sees is emptied by
    isolated_registry below, and if that emptied state is what the parser
    happens to construct itself from, every action but the two or three
    imported as a side effect of _get_registry() vanishes from its schema for
    the rest of the run. A later test asking for "buy milk and bread" then
    gets "Unknown intent" with a full registry sitting right there, because
    the object doing the parsing was never told.

    Only resets a singleton that has actually been created — checking via
    getattr rather than importing the module, since most tests never touch it
    and importing it here would cost every one of them the price of pulling in
    Flask and the rest of the API surface for nothing.
    """
    mod = sys.modules.get("assistant.api.server")
    if mod is None:
        return
    mod._registry = None
    mod._parser = None
    mod._rule_parser = None


@pytest.fixture(autouse=True)
def isolated_registry():
    """Reset the global ActionRegistry before each test.

    Also resets the API server's own parser singletons (see
    _reset_server_singletons) — they are downstream of this registry and must
    not survive it being cleared out from under them.
    """
    original = dict(global_registry._actions)
    global_registry._actions.clear()
    _reset_server_singletons()
    yield global_registry
    global_registry._actions.clear()
    global_registry._actions.update(original)
    _reset_server_singletons()


@pytest.fixture
def registry_with_calendar(isolated_registry):
    """Registry with the real calendar action registered."""
    import assistant.actions.calendar  # noqa: F401 — triggers @register
    isolated_registry._actions.update(_REAL_ACTIONS)
    return isolated_registry


@pytest.fixture
def registry_with_real_actions(isolated_registry):
    """Every real action, for tests that drive the API server end to end."""
    isolated_registry._actions.update(_REAL_ACTIONS)
    return isolated_registry


# ---------------------------------------------------------------------------
# Config fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_config() -> AppConfig:
    return AppConfig(
        hotkey=HotkeyConfig(modifiers=["cmd", "shift"], key="space"),
        stt_engine="whisper",
        whisper=WhisperConfig(model_size="tiny", compute_type="int8", device="cpu"),
        google_stt=GoogleSTTConfig(),
        ollama=OllamaConfig(
            base_url="http://localhost:11434",
            model="llama3.2:3b",
            temperature=0.1,
            timeout_seconds=5,
        ),
        microsoft=MicrosoftConfig(
            client_id="test-client-id",
            tenant_id="common",
            token_cache_path="/tmp/test_token_cache.json",
        ),
        confirmation_level=0,
        audio=AudioConfig(
            sample_rate=16000,
            silence_threshold=0.01,
            silence_duration_sec=1.0,
            max_recording_sec=5,
        ),
        tts=TTSConfig(voice="Samantha", rate=200),
    )


# ---------------------------------------------------------------------------
# Intent fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_calendar_intent() -> CalendarIntent:
    return CalendarIntent(
        title="Team standup",
        date="2026-04-01",
        start_time="09:00",
        end_time="09:30",
        attendees=["Alice", "Bob"],
    )


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_ollama_response():
    """
    Factory: returns a mock requests.Response for Ollama /api/chat.

    Usage:
        mock_response = mock_ollama_response("create_event", {"title": "X", ...})
    """
    def _make(action: str, parameters: dict) -> MagicMock:
        mock = MagicMock()
        mock.status_code = 200
        mock.ok = True
        mock.json.return_value = {
            "message": {
                "content": json.dumps({"action": action, "parameters": parameters})
            }
        }
        mock.raise_for_status = MagicMock()
        return mock

    return _make


@pytest.fixture
def mock_graph_token(monkeypatch):
    """Patch MSAL so get_token() returns a fake token without network calls."""
    monkeypatch.setattr(
        "assistant.actions.calendar.auth.MSALAuth.get_token",
        lambda self: "fake-bearer-token",
    )


@pytest.fixture
def silent_audio() -> np.ndarray:
    """5 seconds of silent audio at 16kHz."""
    return np.zeros(16000 * 5, dtype=np.float32)


@pytest.fixture
def speech_audio() -> np.ndarray:
    """Simulate 1 second of 'speech' (non-silent) followed by silence."""
    speech = np.random.uniform(-0.5, 0.5, 16000).astype(np.float32)
    silence = np.zeros(16000 * 2, dtype=np.float32)
    return np.concatenate([speech, silence])


# ---------------------------------------------------------------------------
# Dummy action for registry tests
# ---------------------------------------------------------------------------

class DummyIntent(BaseIntent):
    message: str = "hello"


class DummyAction(BaseAction):
    action_name = "dummy_action"
    description = "A dummy action for testing."
    intent_model = DummyIntent
    parameters_schema = {
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
    }

    def execute(self, intent: DummyIntent, config: Any) -> str:
        return f"Dummy executed: {intent.message}"


@pytest.fixture
def dummy_action_cls():
    return DummyAction


# ---------------------------------------------------------------------------
# NO UNIT TEST NEEDS A MODEL — and the eleven that looked like they did
#
# A `needs_model` skip mark lived here for a few hours on 2026-09-20, after CI
# failed eleven unit tests with "Ollama offline". It was the wrong fix and Gil
# asked the right question: *"should they not be run, if so, should remove
# them completely."* Neither. They run — they just were not reaching a model.
#
# All eleven ALREADY stubbed the parser (`get_parser`, `get_rule_parser`, or
# `_engine.parse`). What reached for Ollama was the engine's fail-fast
# PRECHECK, which runs BEFORE the stub: a command FastRule declined is about
# to walk three stages to die at the end on a Mac that is already offline, so
# the engine asks first. Right in production, wrong in a test where the walk
# is faked.
#
# So each of those files stubs `is_reachable` alongside the parser it was
# already stubbing, and they run everywhere. Verified with the model port
# HARD-BLOCKED — 88 of them pass while any request to 11434 raises — so this
# is not a skip wearing a different hat.
#
# A skipped test is a claim of coverage nobody is checking. These cover the
# confirm gate, the judge loop and escalation; leaving them unrun on CI, or
# deleting them, would both have been worse than finding out why they failed.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Qt: the thinking card is destroyed by the test that made it
# ---------------------------------------------------------------------------

@pytest.fixture
def destroy_huds():
    """Every ThinkingHUD a test opens is destroyed when that test ends.

    The HUD tests used to only `close()` the card and leave the rest to the
    garbage collector, which then freed it, with its timers and animations,
    whenever it next ran. On CI that was sometimes inside pytest dropping the
    last test's fixtures, and the process segfaulted after every test had
    passed (TASKS 53; runs 285 and the first of #65). Here the card is stopped
    and deleted at one known point, through Qt's own deferred delete, so the
    collector has nothing of it left to free.

    Only the cards this test made: a sweep over every leftover window in a
    shared process made TASKS 53 worse (4 crashes in 4 runs).
    """
    try:
        from PyQt6.QtCore import QAbstractAnimation, QCoreApplication, QEvent, QTimer
        from PyQt6.QtWidgets import QApplication

        from assistant.thinking_hud import ThinkingHUD
    except ImportError:         # no Qt here: the test will skip on its own
        yield
        return

    def cards() -> dict:
        app = QApplication.instance()
        return {id(w): w for w in (app.topLevelWidgets() if app else []) if isinstance(w, ThinkingHUD)}

    before = set(cards())
    yield
    import gc
    for key, card in cards().items():
        if key in before:
            continue
        for timer in card.findChildren(QTimer):
            timer.stop()
        for anim in card.findChildren(QAbstractAnimation):
            anim.stop()
        timer = anim = None
        card.close()
        card.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QCoreApplication.processEvents()
    gc.collect()


@pytest.fixture(autouse=True)
def no_get_db_left_behind(request):
    """After each test, no module may still hold a get_db the test put there.

    `from assistant.db import get_db` copies the function into the importing
    module. A test that REPLACES assistant.db.get_db with a lambda, while a
    module is imported for the first time, leaves that module holding the
    lambda for the rest of the run: monkeypatch restores assistant.db, not the
    copy. That is how every person in later tests came to share one workout
    database (test_cross_user_reads, CI, 2026-11-30). Steer the real one
    instead: `monkeypatch.setattr(assistant.db, "_db_instance", db)`.
    """
    yield
    import sys
    real_mod = sys.modules.get("assistant.db")
    if real_mod is None:
        return
    real = real_mod.get_db
    held = []
    for name, mod in list(sys.modules.items()):
        if not name.startswith("assistant.") or mod is None:
            continue
        got = getattr(mod, "get_db", None)
        if got is None or got is real or not callable(got):
            continue
        if getattr(got, "__module__", None) == name:
            continue                      # the module's own wrapper, defined there
        held.append(f"{name}.get_db = {got!r}")
    if held:
        for name in [h.split(".get_db")[0] for h in held]:
            sys.modules[name].get_db = real     # repair, so one leak is reported once
        pytest.fail(f"{request.node.nodeid} left a stand-in get_db behind:\n" + "\n".join(held)
                    + "\nSteer assistant.db._db_instance instead of replacing get_db.")


@pytest.fixture
def fresh_calendar(tmp_path, monkeypatch):
    """A calendar file of this test's own, which the REAL get_db() returns
    (nobody bound): for stores that live in the calendar, such as categories
    (DEVQA Q99). Steered, never replaced (see no_get_db_left_behind)."""
    import assistant.db as db_module
    from assistant import users
    db = db_module.CalendarDB(path=str(tmp_path / "fresh_calendar.db"))
    monkeypatch.setattr(db_module, "_db_instance", db)
    monkeypatch.setattr(users, "current", lambda: None)
    return db


def _shard() -> tuple[int, int] | None:
    """`MACALENDAR_SHARD=i/N`: this process runs every N-th test, starting at
    the i-th (1-based). CI splits the suite over N machines this way
    (scripts/run_tests.sh); unset, everything runs."""
    # popped, not read: a test that runs pytest in a subprocess must get all of it
    raw = _os.environ.pop("MACALENDAR_SHARD", "").strip()
    if not raw:
        return None
    i, n = (int(x) for x in raw.split("/"))
    if not 1 <= i <= n:
        raise ValueError(f"MACALENDAR_SHARD={raw!r}: want i/N with 1 <= i <= N")
    return i, n


def pytest_collection_modifyitems(config, items):
    # Round-robin over the collected order, not whole files: a slow file's
    # tests are spread over every machine instead of landing on one.
    shard = _shard()
    if shard is None:
        return
    i, n = shard
    keep = [it for k, it in enumerate(items) if k % n == i - 1]
    drop = [it for k, it in enumerate(items) if k % n != i - 1]
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep
