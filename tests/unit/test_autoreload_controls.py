"""The auto-reinstall's controls (TASKS 66; Gil: on both the Mac and the PC,
running at the defaults): the module reads the agent's state without running
it, changes settings only through the script and within bounds, the routes
answer on the Mac and forward from the PC to the Mac the hub knows, and the
settings panel drives them with real clicks."""
from __future__ import annotations

import time

import pytest

from assistant.host import autoreload, autoreload_routes


@pytest.fixture(autouse=True)
def _mac_not_remembered_away(monkeypatch):
    monkeypatch.setattr(autoreload_routes, "_away_until", 0.0)


@pytest.fixture
def state():
    d = autoreload.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    for f in d.iterdir():
        if f.is_file():
            f.unlink()
    return d


def test_status_reads_the_agents_folder_and_never_runs_its_config(state):
    ok = int(time.time()) - 86400
    (state / "config").write_text('DAYS=5\nINTERVAL_MINUTES=30\nDEVICE_ID="$(touch pwned)"\n')
    (state / "last_success").write_text(str(ok))
    (state / "last_result").write_text("ok")
    st = autoreload.status()
    assert (st["days"], st["interval_minutes"], st["enabled"], st["phone_chosen"]) == (5, 30, True, True)
    assert st["last_good"] == ok and st["next_due"] == ok + 5 * 86400
    assert not (state / "pwned").exists()
    (state / "paused").touch()
    assert autoreload.status()["enabled"] is False


def test_defaults_when_nothing_is_set_yet(state):
    st = autoreload.status()
    assert (st["days"], st["interval_minutes"], st["last_good"]) == (6, 60, None)


def test_settings_are_bounded_before_the_script_is_asked(state, monkeypatch):
    ran = []
    monkeypatch.setattr(autoreload, "_run", lambda *a, **k: ran.append(a))
    with pytest.raises(ValueError):
        autoreload.update(days=9)                       # the profile lasts ~7 days
    with pytest.raises(ValueError):
        autoreload.update(interval_minutes=1)
    assert ran == []
    autoreload.update(enabled=False, days=4, interval_minutes=30)
    assert ran == [("pause",), ("config", "DAYS", "4"), ("reschedule", "30")]


def test_a_mac_without_the_agent_gets_one_at_the_defaults(state, monkeypatch):
    ran = []
    monkeypatch.setattr(autoreload, "available", lambda: True)
    monkeypatch.setattr(autoreload, "_run", lambda *a, **k: ran.append(a) or
                        type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    monkeypatch.setattr(autoreload, "_loaded", lambda: False)
    assert autoreload.ensure_installed() is True and ran == [("install",)]
    # launchd knows the job by its label alone: a second server must not replace the real one
    monkeypatch.setattr(autoreload, "_loaded", lambda: True)
    assert autoreload.ensure_installed() is False
    monkeypatch.setattr(autoreload, "_loaded", lambda: False)
    monkeypatch.setenv("HOME", str(state))
    assert autoreload.ensure_installed() is False and len(ran) == 1
    monkeypatch.setattr(autoreload, "available", lambda: False)
    assert autoreload.ensure_installed() is False         # the PC: nothing to install


@pytest.fixture
def client(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


def test_on_the_mac_the_routes_answer_and_validate(client, state, monkeypatch):
    monkeypatch.setattr(autoreload, "available", lambda: True)
    seen = []
    monkeypatch.setattr(autoreload, "update", lambda **kw: seen.append(kw))
    monkeypatch.setattr(autoreload, "run_now", lambda: "Reinstalling the iPhone app now")
    assert client.get("/autoreload").get_json()["machine"] == "this"
    assert client.patch("/autoreload", json={"days": 4, "enabled": False}).status_code == 200
    assert seen == [{"enabled": False, "days": 4}]
    for bad in ({"days": "4"}, {"enabled": "yes"}, {"interval_minutes": True}):
        assert client.patch("/autoreload", json=bad).status_code == 400
    assert "Reinstalling" in client.post("/autoreload/now").get_json()["message"]


def test_on_the_pc_the_routes_ask_the_mac_the_hub_knows(client, monkeypatch):
    import requests
    monkeypatch.setattr(autoreload, "available", lambda: False)
    monkeypatch.setattr(autoreload_routes, "_replica_urls",
                        lambda: [("mac", ["http://100.1.2.3:8080"])])
    asked = []

    class R:
        status_code = 200

        def json(self):
            return {"available": True, "days": 6, "enabled": True}
    monkeypatch.setattr(requests, "request", lambda m, url, json=None, timeout=None:
                        asked.append((m, url, json)) or R())
    got = client.get("/autoreload").get_json()
    assert got["machine"] == "mac" and got["days"] == 6
    client.patch("/autoreload", json={"days": 5})
    assert asked == [("GET", "http://100.1.2.3:8080/autoreload?here=1", None),
                     ("PATCH", "http://100.1.2.3:8080/autoreload?here=1", {"days": 5})]


def test_a_forwarded_call_never_travels_twice_and_no_mac_says_so(client, monkeypatch):
    monkeypatch.setattr(autoreload, "available", lambda: False)
    assert client.get("/autoreload?here=1").status_code == 404
    monkeypatch.setattr(autoreload_routes, "_replica_urls", lambda: [])
    got = client.get("/autoreload").get_json()
    assert got["available"] is False and "Only a Mac" in got["note"]


def test_a_mac_that_did_not_answer_is_not_asked_again_for_a_minute(client, monkeypatch):
    """Settings ▸ Server waited 6 s on every open while the Mac slept (Gil,
    2026-12-22): one miss is remembered for a look, never for a change."""
    import requests
    monkeypatch.setattr(autoreload, "available", lambda: False)
    monkeypatch.setattr(autoreload_routes, "_replica_urls", lambda: [("mac", ["http://100.1.2.3:8080"])])
    asked = []

    def down(m, url, json=None, timeout=None):
        asked.append(m)
        raise requests.exceptions.ConnectTimeout()
    monkeypatch.setattr(requests, "request", down)
    for _ in range(3):
        assert "Only a Mac" in client.get("/autoreload").get_json()["note"]
    assert asked == ["GET"]                      # the first look only
    client.patch("/autoreload", json={"days": 5})
    assert asked == ["GET", "PATCH"]             # a change always tries
    monkeypatch.setattr(autoreload_routes, "_away_until", 0.0)
    client.get("/autoreload")
    assert asked == ["GET", "PATCH", "GET"]      # the minute is over: asked again


def test_the_mac_takes_changes_forwarded_by_its_own_hub_and_no_one_else(client, monkeypatch):
    """Found live 2026-12-01: the PC forwarded 'Reinstall now' and the Mac
    answered 'log in first' (the session was the PC's). The Mac trusts its own
    sync hub's address; any other remote caller still needs the admin."""
    from assistant import config as _config
    from assistant.users import registry
    cfg = _config.load_config()
    monkeypatch.setattr(cfg.sync, "hub", "http://100.94.0.1:8080")
    monkeypatch.setattr(_config, "load_config", lambda *a, **k: cfg)
    monkeypatch.setattr(registry, "exists", lambda: True)
    monkeypatch.setattr(autoreload, "available", lambda: True)
    monkeypatch.setattr(autoreload, "run_now", lambda: "Reinstalling the iPhone app now")
    from_hub = client.post("/autoreload/now?here=1", environ_base={"REMOTE_ADDR": "100.94.0.1"})
    assert from_hub.status_code == 200 and "Reinstalling" in from_hub.get_json()["message"]
    stranger = client.post("/autoreload/now", environ_base={"REMOTE_ADDR": "100.99.9.9"})
    assert stranger.status_code == 401
    assert client.patch("/autoreload", json={"days": 4},
                        environ_base={"REMOTE_ADDR": "100.99.9.9"}).status_code == 401
