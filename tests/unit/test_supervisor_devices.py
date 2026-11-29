"""Unit tests for Stack.status() device counting in assistant.host.supervisor."""
from __future__ import annotations

from assistant.host import supervisor
from assistant.pairing import addresses


def _stub_stack(monkeypatch, tmp_path, payload):
    monkeypatch.setattr(supervisor, "port_open", lambda port: port == 8080)
    monkeypatch.setattr(supervisor, "ollama_path", lambda: None)
    monkeypatch.setattr(supervisor, "api_headers", lambda: {})
    monkeypatch.setattr(addresses, "candidate_urls", lambda port: [])
    monkeypatch.setattr(supervisor, "_get", lambda url, timeout=3.0, headers=None: payload)
    return supervisor.Stack(port=8080, log_dir=tmp_path)


def test_status_counts_non_revoked_non_test_devices_from_dict(monkeypatch, tmp_path) -> None:
    payload = {
        "devices": {
            "a": {"source": "ios", "label": "Phone"},
            "b": {"source": "ios", "revoked": True},
            "c": {"source": "test"},
        }
    }
    stack = _stub_stack(monkeypatch, tmp_path, payload)
    assert stack.status()["devices"] == 1


def test_status_tolerates_legacy_list_devices_shape(monkeypatch, tmp_path) -> None:
    payload = {
        "devices": [
            {"id": "a", "source": "ios"},
            {"id": "b", "source": "ios", "revoked": True},
            {"id": "c", "source": "test"},
        ]
    }
    stack = _stub_stack(monkeypatch, tmp_path, payload)
    assert stack.status()["devices"] == 1


def test_status_returns_zero_for_empty_devices_dict(monkeypatch, tmp_path) -> None:
    stack = _stub_stack(monkeypatch, tmp_path, {"devices": {}})
    assert stack.status()["devices"] == 0
