"""Three fixes from reading the logs (2026-12-01): the routine checks are out
of the INFO log, the speech model loads from disk without asking the
internet, and a supervised child's console log does not grow forever."""
from __future__ import annotations

import logging
import sys
import types

import pytest

from assistant.api import access_log


@pytest.mark.parametrize("path", ["/sync/pull", "/changes", "/sync/status", "/devices"])
def test_timer_checks_log_at_debug(path):
    assert access_log.level_for("GET", path, 200) == logging.DEBUG


@pytest.mark.parametrize("method,path", [("DELETE", "/events/4"), ("POST", "/sync/push"), ("POST", "/upload")])
def test_every_write_still_logs_at_info(method, path):
    assert access_log.level_for(method, path, 200) == logging.INFO


def test_a_slow_read_logs_at_info_and_a_held_poll_does_not():
    assert access_log.level_for("GET", "/events", 200, access_log.SLOW_MS) == logging.INFO
    assert access_log.level_for("GET", "/changes", 200, 55_000) == logging.DEBUG


def _fake_whisper(monkeypatch, have_local: bool):
    calls = []

    class WhisperModel:
        def __init__(self, name, **kw):
            calls.append(kw.get("local_files_only", False))
            if kw.get("local_files_only") and not have_local:
                raise RuntimeError("not cached")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=WhisperModel))
    return calls


def _cfg():
    return types.SimpleNamespace(model_size="small", device="cpu", compute_type="int8",
                                 language="en", beam_size=1)


def test_the_speech_model_loads_from_disk_without_asking_the_internet(monkeypatch):
    from assistant.stt.whisper_stt import WhisperSTT
    calls = _fake_whisper(monkeypatch, have_local=True)
    WhisperSTT(_cfg())
    assert calls == [True]                      # one load, local only


def test_a_machine_without_the_model_downloads_it_once_and_says_so(monkeypatch, caplog):
    from assistant.stt.whisper_stt import WhisperSTT
    calls = _fake_whisper(monkeypatch, have_local=False)
    with caplog.at_level(logging.WARNING):
        WhisperSTT(_cfg())
    assert calls == [True, False]
    assert "downloading it once" in caplog.text


def test_a_childs_console_log_is_rolled_over_past_the_limit(tmp_path, monkeypatch):
    from assistant.host import supervisor
    monkeypatch.setattr(supervisor, "LOG_LIMIT", 100)
    s = supervisor.Stack(port=1, log_dir=tmp_path)
    (tmp_path / "server-api.log").write_bytes(b"x" * 101)
    s._log("api").close()
    assert (tmp_path / "server-api.log").stat().st_size == 0
    assert (tmp_path / "server-api.log.1").stat().st_size == 101
    (tmp_path / "server-api.log").write_bytes(b"y" * 50)
    s._log("api").close()                      # under the limit: kept as is
    assert (tmp_path / "server-api.log").stat().st_size == 50
