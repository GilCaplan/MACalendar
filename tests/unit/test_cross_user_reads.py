"""No one reads or changes another person's data without a share (TASKS 64, DEVQA Q65).

One person's stores are seeded with a marker through the API's own create
routes, and a second person, who has no share, then calls EVERY route the app
serves: each GET with the first person's ids (as stored, and as the shared-id
encoding names them), and each by-id write. The marker must never come back,
and nothing of the first person's may change. Sweeping the URL map, rather
than listing routes, is what makes a NEW route covered the day it is added.

Flask test client and scratch stores only (`tests/conftest.py`).
"""
from __future__ import annotations

import json
import re
import uuid

import pytest

from assistant import users
from assistant.users import registry, sharing

MARK = "zqxsecretmark"           # in the first person's data only
DAY = "2026-12-01"
#: Workout ids are the client's, and a person's folder can outlive one test:
#: "@RUN@" in a seed becomes a fresh suffix for each test, or a reseed answers 409.
_RUN = "@RUN@"

#: (method, path, body) that put the marker into the first person's stores.
SEEDS = [
    ("POST", "/events", {"title": f"{MARK} dentist", "date": DAY, "start_time": "09:00",
                         "end_time": "10:00", "location": MARK, "description": MARK}),
    ("POST", "/events", {"title": f"{MARK} standup", "date": DAY, "start_time": "11:00",
                         "end_time": "11:30", "recurrence": "weekly", "recurrence_end": "2027-01-05"}),
    ("POST", "/todos", {"title": f"{MARK} milk", "notes": MARK}),
    ("POST", "/courses", {"name": f"{MARK} course"}),
    ("POST", "/assignments", {"title": f"{MARK} essay", "course_id": 1, "due_date": "2026-12-05"}),
    ("POST", "/counters", {"title": f"{MARK} counter"}),
    ("POST", "/timers", {"title": f"{MARK} timer"}),
    ("POST", "/occasions", {"title": f"{MARK} birthday", "month": 12, "day": 7, "kind": "birthday"}),
    ("POST", "/tags", {"name": f"{MARK}tag"}),
    ("POST", "/categories", {"name": f"{MARK}cat", "color": "#123456", "keywords": [MARK]}),
    ("POST", "/vocab", {"word": f"{MARK}word"}),
    ("POST", "/vocab/alias", {"wrong": f"{MARK}heard", "right": f"{MARK}word"}),
    ("POST", "/lexicon/calendar_words", {"word": f"{MARK}cal"}),
    ("POST", "/flashcards/subjects", {"name": f"{MARK} subject"}),
    ("POST", "/flashcards/sets", {"subject_id": 1, "name": f"{MARK} set"}),
    ("POST", "/workout/exercises", {"id": f"ex-{_RUN}", "name": f"{MARK} squat"}),
    ("POST", "/workout/templates", {"id": f"tpl-{_RUN}", "name": f"{MARK} legs"}),
    ("POST", "/workout/sessions", {"id": f"ses-{_RUN}", "started_at": f"{DAY}T07:00:00", "name": MARK,
                                   "notes": MARK}),
    ("PUT", "/ranker/history/h1", {"name": f"{MARK} search", "table": {
        "filename": f"{MARK}.html", "columns": [{"name": "n", "label": MARK}], "rows": [{"n": MARK}]}}),
    ("POST", "/calendar_sources", {"kind": "ics_url", "label": f"{MARK} feed",
                                   "url": f"https://example.invalid/{MARK}.ics"}),
    ("POST", "/upload", {"events": [{"title": f"{MARK} upload", "date": DAY, "start_time": "13:00",
                                     "end_time": "14:00"}], "todos": [{"title": f"{MARK} uptodo"}]}),
]

#: Where the first person can see their own marker: proof the seeds landed
#: somewhere readable, so a clean sweep means "not shown", not "never written".
OWN_READS = ["/events?date=" + DAY, "/todos", "/courses", "/assignments", "/counters", "/timers",
             "/occasions", "/tags", "/categories", "/vocab", "/flashcards", "/workout/exercises",
             "/workout/templates", "/workout/sessions", "/ranker/history", "/calendar_sources",
             "/history?days=30", "/memory"]

#: Query strings every GET is also tried with, so a route that only reads
#: with a date range or a search is reached. No param carries the marker:
#: a log route could echo the second person's own query back.
QUERIES = ["", f"?date={DAY}", f"?start={DAY}&end=2027-01-31", "?q=zqx&query=zqx",
           "?days=400&limit=500", "?all=1&include_shared=1&user=u_"]

#: Machine routes whose content is not anyone's calendar: they never hold a
#: person's store and are left out of the read sweep for that reason only.
NOT_A_PERSONS = {"/static/<path:filename>"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    monkeypatch.setenv("MACALENDAR_SESSIONS", str(tmp_path / "sessions.json"))
    from assistant.users import routes
    routes._fails.clear()
    registry.create_user("gil", "admin-pass", role="admin")
    owner = registry.create_user("dana", "dana-pass")
    other = registry.create_user("noa", "noa-pass")
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)   # a crash is a 500 to count
    c = app.test_client()
    tok = {n: c.post("/auth/login", json={"username": n, "password": f"{n}-pass"}
                     ).get_json()["session_token"] for n in ("dana", "noa")}
    run = uuid.uuid4().hex[:8]
    for method, path, body in SEEDS:
        body = json.loads(json.dumps(body).replace("@RUN@", run))
        got = c.open(path, method=method, json=body, headers=_h(tok["dana"]))
        assert got.status_code in (200, 201), (path, got.get_data(as_text=True)[:200])
    _command_memory(owner)
    return app, c, owner, other, tok


def _h(tok):
    return {"X-Session-Token": tok}


def _command_memory(uid):
    """A spoken command in the first person's command memory (its own store)."""
    from assistant.intent.memory import get_memory
    with users.bind(uid):
        get_memory().record(transcript=f"remind me about {MARK}", source="mac",
                            result=f"Created event: {MARK}")


def _ids(owner):
    """Every id a guess could use: as stored, and as another person names it."""
    seq = registry.load()["users"][owner]["seq"]
    raw = [1, 2, 3]
    return raw + [(seq << sharing.SHIFT) | i for i in raw]


def _urls(rule, ids, owner):
    """Concrete URLs for one route rule: each converter filled with each id."""
    args = re.findall(r"<(?:(\w+):)?(\w+)>", rule)
    if not args:
        return [rule]
    out = []
    for i in ids:
        url = rule
        for conv, name in args:
            if conv == "int":
                val = str(i)
            elif conv == "path":
                val = "1/x"
            elif name in ("uid", "user_id"):
                val = owner
            else:
                val = {"hid": "h1", "plan_id": "1", "chat_id": "1", "kind": "kind",
                       "token": "t"}.get(name, str(i))
            url = url.replace(f"<{conv + ':' if conv else ''}{name}>", val, 1)
        out.append(url)
    return list(dict.fromkeys(out))


def _rules(app, methods):
    for r in app.url_map.iter_rules():
        for m in sorted(r.methods & set(methods)):
            yield m, r.rule


def _text(resp) -> str:
    try:
        return resp.get_data(as_text=True)
    except Exception:            # noqa: BLE001 — a binary body is read as bytes
        return resp.get_data().decode("latin-1")


def test_the_seeds_are_readable_by_their_owner(world):
    _app, c, _owner, _other, tok = world
    missing = [p for p in OWN_READS if MARK not in _text(c.get(p, headers=_h(tok["dana"])))]
    assert not missing, f"the owner cannot read their own marker at: {missing}"


def test_no_route_shows_another_persons_data_without_a_share(world):
    app, c, owner, _other, tok = world
    ids = _ids(owner)
    leaks = []
    for _m, rule in _rules(app, {"GET"}):
        if rule in NOT_A_PERSONS:
            continue
        for url in _urls(rule, ids, owner):
            for q in QUERIES:
                got = c.get(url + q, headers=_h(tok["noa"]))
                if got.status_code >= 500:
                    leaks.append(f"GET {url}{q} -> {got.status_code} (crashed)")
                if MARK in _text(got):
                    leaks.append(f"GET {url}{q} -> {got.status_code}")
                    break
    assert not leaks, "another person's data came back:\n" + "\n".join(leaks)


def test_no_by_id_write_reaches_another_persons_data(world):
    """Every write that names an id, aimed at the first person's rows by
    the second, changes nothing the first person can see."""
    app, c, owner, _other, tok = world
    before = {p: _text(c.get(p, headers=_h(tok["dana"]))) for p in OWN_READS}
    ids = _ids(owner)
    crashed = []
    body = {"title": "noa was here", "name": "noa was here", "notes": "noa was here",
            "completed": True, "scope": "all", "date": DAY, "start_time": "08:00"}
    for method, rule in _rules(app, {"POST", "PUT", "PATCH", "DELETE"}):
        if "<" not in rule or rule.startswith(("/admin/", "/devices/", "/shares/")):
            continue             # no id, or not a person's data (admin-only, devices, shares)
        for url in _urls(rule, ids, owner):
            got = c.open(url, method=method, json=body, query_string={"scope": "all"},
                         headers=_h(tok["noa"]))
            if got.status_code >= 500:
                crashed.append(f"{method} {url} -> {got.status_code}")
    assert not crashed, "a write aimed at an id that is not yours crashed:\n" + "\n".join(crashed)
    changed = [p for p in OWN_READS
               if "noa was here" in _text(c.get(p, headers=_h(tok["dana"])))
               or MARK not in _text(c.get(p, headers=_h(tok["dana"])))]
    assert not changed, f"the second person's writes reached the first person's: {changed}"
    after = {p: _text(c.get(p, headers=_h(tok["dana"]))) for p in OWN_READS}
    assert after["/events?date=" + DAY] == before["/events?date=" + DAY]
    assert after["/todos"] == before["/todos"]


def test_no_by_id_write_crashes_on_your_own_data(world):
    """The same sweep, by the owner on their own ids. A by-id route given a
    row it does not expect answers 4xx, never 500. Found this way: pressing a
    counter that does not exist wrote an orphan press and crashed, and
    deleting a series occurrence whose next one had its own to-do raised
    IntegrityError."""
    app, c, owner, _other, tok = world
    crashed = []
    body = {"title": "x", "name": "x", "notes": "x", "completed": True, "scope": "all",
            "date": DAY, "start_time": "08:00"}
    for method, rule in _rules(app, {"POST", "PUT", "PATCH", "DELETE"}):
        if "<" not in rule or rule.startswith(("/admin/", "/devices/", "/shares/")):
            continue
        for url in _urls(rule, [1, 2, 3, 99], owner):
            got = c.open(url, method=method, json=body, query_string={"scope": "all"},
                         headers=_h(tok["dana"]))
            if got.status_code >= 500:
                crashed.append(f"{method} {url} -> {got.status_code}")
    assert not crashed, "a by-id write crashed on the owner's own data:\n" + "\n".join(crashed)
