"""The phone's Servers & logs filters the server log like the computer's does
(TASKS 76 gave the computer's panel a level and a request filter; the phone
showed every line). Held without building Swift: the phone's choices must be
ones the server accepts, or the log answers 400 and goes blank."""
from __future__ import annotations

import re

from assistant.host import logs
from tests.unit._ios_sources import ios_source

SRC = ios_source("ServersView.swift")


def _choices(name: str) -> list[str]:
    block = SRC[SRC.index(f"static let {name}"):]
    block = block[:block.index("]\n")]
    return re.findall(r'\("([A-Za-z]+)", "', block)


def test_every_level_the_phone_offers_is_one_the_server_accepts():
    assert set(_choices("levels")) == set(logs.LEVELS)


def test_every_request_filter_the_phone_offers_is_one_the_server_accepts():
    assert set(_choices("requestFilters")) == set(logs.REQUEST_FILTERS)


def test_the_choice_reaches_the_server_and_reloads_the_log():
    assert "&level=\\(level)&requests=\\(requests)&since=\\(since)" in SRC
    assert "serverLog(level: logLevel, requests: logRequests, since: logSince)" in SRC
    assert ".onChange(of: logLevel)" in SRC and ".onChange(of: logRequests)" in SRC
    assert ".onChange(of: logSince)" in SRC


def test_every_time_choice_the_phone_offers_is_one_the_server_accepts():
    block = SRC[SRC.index("static let sinceChoices"):]
    block = block[:block.index("]\n")]
    assert set(re.findall(r'\("([0-9a-z]+)", "', block)) == set(logs.SINCE)


def test_the_route_filters_what_the_phone_asks_for():
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=True)
    got = app.test_client().get("/servers/logs?lines=50&level=warning&requests=none")
    assert got.status_code == 200
    assert not [ln for ln in got.get_json()["lines"] if " INFO " in ln]
