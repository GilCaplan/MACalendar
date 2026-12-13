"""An event that is ALSO a to-do says why it is both (DEVQA Q50 / Q51 / Q61).

Reported 2026-12-13: *"sometimes an object made is both todo and event on
calendar. Include reasoning about both and not just one."* The card showed one
row, "Created event …", and the to-do appeared only as a clause in the reply,
so a thing filed twice looked as if it had been read once. Now the rule that
asks for the companion to-do says why on the item, the commit step writes one
trace step naming both readings, and the response carries `linked` — the pair
of ids and the reason — beside the unchanged `committed` list (the phone
compares `committed` against its own reading, so it must not grow).
"""
from __future__ import annotations

import datetime as dt

import pytest

import assistant.engine as engine
from assistant.actions.calendar.intent import CalendarIntent
from assistant.engine.state import EngineState, Item
from assistant.trace import EXECUTE, Trace


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "cal.db"))
    import assistant.db as _db
    monkeypatch.setattr(_db, "_db_instance", None)
    return _db.get_db()


def _filed(db, *, linked, why=None, recurrence=None):
    """An event written the way the executor writes it, and the item that asked."""
    day = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    intent = CalendarIntent(title="call the plumber", date=day, start_time="09:00",
                            end_time="10:00", recurrence=recurrence or "")
    intent.linked_todo = linked
    event_id = db.create_event(intent)
    if linked:
        db.create_linked_todo(event_id)
    slots = {"linked_todo": True} if linked else {}
    if why:
        slots["linked_todo_why"] = why
    item = Item(id="item_1", kind="event", text="call the plumber", slots=slots)
    item.intent = intent
    return item, ("event", event_id, "create_event", 0)


def _state():
    state = EngineState(raw_text="x", text="x")
    state.trace = Trace()
    return state


def test_the_trace_names_both_readings_and_the_reason(db):
    item, record = _filed(db, linked=True, why="it follows 'lunch' in a sequence (Q51)")
    state = _state()
    engine._note_linked_todo(state, item, record)
    [step] = [s for s in state.trace.steps if s.title == "Event and to-do"]
    assert step.stage == EXECUTE
    assert "event" in step.detail and "to-do" in step.detail
    assert "follows 'lunch' in a sequence" in step.detail


def test_the_pair_is_kept_for_the_response(db):
    item, record = _filed(db, linked=True, why="because")
    engine._note_linked_todo(_state(), item, record)
    pair = item.slots["linked"]
    assert pair["event_id"] == record[1]
    assert pair["todo_id"] == db.linked_todo(record[1])["id"]
    assert pair["why"] == "because" and pair["title"] == "call the plumber"


def test_a_plain_event_says_nothing_extra(db):
    item, record = _filed(db, linked=False)
    state = _state()
    engine._note_linked_todo(state, item, record)
    assert "linked" not in item.slots
    assert not [s for s in state.trace.steps if s.title == "Event and to-do"]


def test_nothing_is_claimed_if_the_todo_is_not_there(db):
    """Read back, not assumed: a flag with no row behind it reports nothing."""
    item, record = _filed(db, linked=True, why="because")
    db.delete_todo(db.linked_todo(record[1])["id"])
    state = _state()
    engine._note_linked_todo(state, item, record)
    assert "linked" not in item.slots


def test_a_rule_that_gave_no_reason_gets_an_honest_one(db):
    series, record = _filed(db, linked=True, recurrence="weekly")
    assert "repeats" in engine._why_linked(series)
    one_off, _ = _filed(db, linked=True)
    assert "set time" in engine._why_linked(one_off)


def test_the_sequence_rule_says_why():
    """chain.py is where a chained to-do becomes an event, and it must say so."""
    from pathlib import Path
    src = (Path(engine.__file__).parent / "decompose_validate" / "chain.py").read_text()
    assert 'item.slots["linked_todo_why"]' in src


# ---------------------------------------------------------------------------
# go_to: where the rows are, for the card's buttons
# ---------------------------------------------------------------------------

def _ran(state, item, record, action="create_event", ok=True):
    from assistant.engine.state import ExecutedAction
    state.items.append(item)
    state.executed.append(ExecutedAction(item_id=item.id, action=action, message="",
                                         ok=ok, record=record))


def test_go_to_lists_the_event_then_its_todo(db):
    item, record = _filed(db, linked=True, why="because")
    state = _state()
    _ran(state, item, record)
    engine._note_linked_todo(state, item, record)
    rows = engine._go_to_rows(state)
    assert [r["kind"] for r in rows] == ["event", "todo"]
    assert rows[0]["id"] == record[1] and rows[0]["title"] == "call the plumber"
    assert rows[0]["date"] and rows[0]["start_time"] == "09:00"
    assert rows[1]["id"] == item.slots["linked"]["todo_id"]


def test_go_to_leaves_out_a_row_a_delete_removed(db):
    item, record = _filed(db, linked=False)
    state = _state()
    _ran(state, item, record, action="delete_event")
    assert engine._go_to_rows(state) == []


def test_go_to_leaves_out_a_row_that_is_gone(db):
    item, record = _filed(db, linked=False)
    db.delete_event(record[1])
    state = _state()
    _ran(state, item, record)
    assert engine._go_to_rows(state) == []


def test_go_to_is_capped_and_never_repeats_a_row(db):
    state = _state()
    for n in range(engine._GO_TO_MAX + 5):
        item, record = _filed(db, linked=False)
        item.id = f"item_{n}"
        _ran(state, item, record)
    # the same row said twice is one button
    _ran(state, state.items[0], state.executed[0].record, action="update_event")
    rows = engine._go_to_rows(state)
    assert len(rows) == engine._GO_TO_MAX
    assert len({(r["kind"], r["id"]) for r in rows}) == len(rows)


def test_the_card_on_the_bus_gets_the_go_to_rows_and_the_pair(monkeypatch):
    """The floating card reads ONLY the trace bus, never the HTTP response. The
    first cut put `go_to` on the response and the card's tests fed it straight
    in, so every test passed and the real card drew no buttons."""
    from assistant import trace_bus
    seen = []
    monkeypatch.setattr(trace_bus, "publish",
                        lambda source, steps, result=None, run=None: seen.append(result))
    monkeypatch.setattr(trace_bus, "publish_result", lambda run, result=None: seen.append(result))
    rows = [{"kind": "event", "id": 7, "title": "call the plumber", "date": "2026-12-15",
             "start_time": "09:00"}]
    pair = [{"event_id": 7, "todo_id": 3, "title": "call the plumber", "why": "it repeats"}]
    resp = {"message": "Done", "actions": [], "go_to": rows, "linked": pair}
    engine._publish(_state(), resp, "run-1")
    assert seen and all(p["go_to"] == rows and p["linked"] == pair for p in seen)


def test_a_command_that_wrote_nothing_puts_no_go_to_on_the_bus(monkeypatch):
    from assistant import trace_bus
    seen = []
    monkeypatch.setattr(trace_bus, "publish",
                        lambda source, steps, result=None, run=None: seen.append(result))
    engine._publish(_state(), {"message": "Nothing to do", "actions": []}, None)
    assert seen and "go_to" not in seen[0] and "linked" not in seen[0]
