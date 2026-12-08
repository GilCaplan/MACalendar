"""A request that runs the model is waited for (Gil, 2026-12-08: "I'm getting
errors saying not reachable within app ... when making model calls"). The
phone waited 5s and the computer 15s for calls the model takes 4-28s over;
both then reported the hub unreachable while it was still writing. One table
per client, the same on both, and every server-side model limit under it."""
from __future__ import annotations

import pathlib
import re

from assistant import model_protocol as mp

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = (ROOT / "MACalendar-iOS/MACalendar-iOS/API/APIClient.swift").read_text()

#: each route the table names, and where the server calls the model for it
SERVER_CALLS = {"/photos/search": "assistant/photos/query.py",
                "/magic/suggest-words": "assistant/magic/routes.py",
                "/tabs/<tab>/blocks/<block>/query": "assistant/playground/daily_line.py"}


def _swift_set(name: str) -> set[str]:
    m = re.search(rf"static let {name}: Set<String> = \[([^\]]*)\]", API)
    return set(re.findall(r'"([^"]+)"', m.group(1))) if m else set()


def test_both_clients_name_the_same_model_requests_and_wait():
    assert _swift_set("modelRoutes") == set(mp.MODEL_ROUTES)
    assert _swift_set("modelQueryDos") == set(mp.MODEL_QUERY_DOS)
    assert f"modelWaitSeconds: TimeInterval = {mp.CLIENT_MODEL_WAIT_S}" in API
    assert "timeout ?? Self.modelWait(path: path, body: body)" in API


def test_which_requests_get_the_long_wait():
    assert mp.client_wait("/photos/search") == mp.CLIENT_MODEL_WAIT_S
    assert mp.client_wait("/magic/suggest-words?x=1") == mp.CLIENT_MODEL_WAIT_S
    assert mp.client_wait("/tabs/t/blocks/b/query", {"do": "followups"}) == mp.CLIENT_MODEL_WAIT_S
    assert mp.client_wait("/tabs/t/blocks/b/query", {"do": "shuffle"}) is None
    assert mp.client_wait("/todos") is None


def test_every_server_model_limit_ends_before_the_client_gives_up():
    for route, src in SERVER_CALLS.items():
        text = (ROOT / src).read_text()
        limits = [int(n) for n in re.findall(r'route_post\("/api/chat",[^)]*?,\s*(\d+),', text.replace("\n", " "))]
        assert limits, f"{src}: no model call found for {route}"
        assert max(limits) <= mp.CLIENT_MODEL_WAIT_S - 5, f"{route}: the server waits {max(limits)}s"


def test_the_computer_waits_too(monkeypatch):
    import requests

    from assistant.playground import client as pc
    waits = []

    class R:
        status_code = 200

        def json(self):
            return {}
    monkeypatch.setattr(requests, "request",
                        lambda m, u, json=None, headers=None, timeout=None: waits.append(timeout[1]) or R())
    c = pc.TabClient(timeout=15)
    monkeypatch.setattr(c, "targets", lambda: [("http://hub", {})])
    c.call("POST", "/photos/search", {"request": "beach"})
    c.call("GET", "/todos", None)
    assert waits == [mp.CLIENT_MODEL_WAIT_S, 15]
