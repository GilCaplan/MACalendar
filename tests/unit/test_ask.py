"""Ask (T25): a conversation about your own data. The model is faked; what is
held is everything around it: the tools read and never write, a tab switched
off is not offered, the loop ends, a change is only ever proposed, a long
conversation is folded, and a failure is said rather than left thinking."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from assistant.api import server
from assistant.exceptions import OllamaUnavailableError
from assistant.features import registry
from assistant.features.ask import chat, tools, view
from assistant.features.ask.store import Store

TODAY = dt.date(2031, 3, 3)                 # a Monday far from any other test's rows
NOW = dt.datetime(2031, 3, 3, 9, 0)
ALL = dict.fromkeys(tools.TABS, True)


class Cfg:
    class ollama:
        base_url = "http://127.0.0.1:1"
        model = "small"


@pytest.fixture
def db():
    d = server.get_db()
    made = [d.create_event_from_dict({"title": t, "date": day, "start_time": a, "end_time": b})
            for t, day, a, b in (("Pottery", "2031-03-03", "10:00", "11:00"),
                                 ("Dentist", "2031-03-04", "09:00", "09:30"))]
    todo = d.create_todo("Water the ferns", "today")
    yield d
    for i in made:
        d.delete_event(i)
    d.delete_todo(todo)


@pytest.fixture
def st(tmp_path):
    return Store(str(tmp_path / "ask.db"))


def _model(*replies):
    """A model that gives each reply in turn, and keeps what it was sent."""
    sent, left = [], list(replies)

    def call(cfg, payload):
        sent.append(json.loads(json.dumps(payload)))
        r = left.pop(0) if left else {"content": "done"}
        if isinstance(r, Exception):
            raise r
        return r
    return call, sent


def _tool(name, **args):
    return {"content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


def _ask(st, db, text, call, cid=None):
    cid = cid or st.new_chat()
    chat.start(st, db, cid, text, Cfg, call=call, background=False)
    return cid, st.turns(cid)[-1]


def test_ask_is_registered():
    f = registry.get("ask")
    assert f is not None and f.label == "Ask" and f.order == 65


# ---------------------------------------------------------------- the tools
def test_events_free_time_and_todos_read_the_calendar(db):
    got = tools.run(db, "events", {"from": "2031-03-03", "to": "2031-03-04"}, ALL, TODAY)
    assert [r["title"] for r in got["rows"]] == ["Pottery", "Dentist"]
    assert tools.run(db, "events", {"from": "2031-03-03", "to": "2031-03-04", "query": "pott"}, ALL, TODAY)["count"] == 1
    gaps = tools.run(db, "free_time", {"from": "2031-03-03", "to": "2031-03-03"}, ALL, TODAY)["rows"]
    assert gaps == [{"date": "2031-03-03", "day": "Monday", "from": "08:00", "to": "10:00", "minutes": 120},
                    {"date": "2031-03-03", "day": "Monday", "from": "11:00", "to": "22:00", "minutes": 660}]
    assert tools.run(db, "todos", {"query": "ferns"}, ALL, TODAY)["rows"][0]["title"] == "Water the ferns"


@pytest.mark.parametrize("name,args", [("events", {"from": "monday"}), ("events", {"from": "2031-03-04", "to": "2031-03-01"}),
                                       ("events", {"from": "2031-01-01", "to": "2039-01-01"}),
                                       ("free_time", {"day_start": "late"}), ("drop_table", {}), ("todos", "x")])
def test_a_bad_call_is_answered_not_raised(db, name, args):
    assert "error" in tools.run(db, name, args, ALL, TODAY)


def test_a_tab_switched_off_is_neither_offered_nor_answered(db):
    off = {**ALL, "calendar": False}
    names = {t["function"]["name"] for t in tools.offered(off)}
    assert "events" not in names and "free_time" not in names and {"todos", "propose"} <= names
    assert "error" in tools.run(db, "events", {}, off, TODAY)


def test_a_search_with_no_days_looks_past_this_week(db):
    got = tools.run(db, "events", {"query": "dentist"}, ALL, TODAY - dt.timedelta(days=60))
    assert [r["date"] for r in got["rows"]] == ["2031-03-04"]


def test_an_empty_answer_says_what_lies_just_outside_it(db):
    got = tools.run(db, "events", {"from": "2031-03-03", "to": "2031-03-03", "query": "dentist"}, ALL, TODAY)
    assert got["rows"] == [] and got["other_days"][0]["date"] == "2031-03-04" and "other days" in got["note"]
    got = tools.run(db, "free_time", {"from": "2031-03-03", "to": "2031-03-03", "day_start": "10:00",
                                      "day_end": "11:00"}, ALL, TODAY)
    assert got["rows"] == [] and got["other_hours"][-1]["minutes"] == 660


def test_every_question_carries_the_days_and_the_open_todos(st, db):
    """Found live: a small model called no tool and made up three to-dos."""
    call, sent = _model({"content": "ok"})
    cid = st.new_chat()
    tid = st.add_turn(cid, "assistant", "", status="thinking")
    chat.answer(st, db, cid, tid, Cfg, chat.settings(st), now=NOW, call=call, have=[])
    system = sent[0]["messages"][0]["content"]
    assert "Monday 2031-03-03 (today): 10:00-11:00 Pottery. Free: 08:00-10:00, 11:00-22:00" in system
    assert "Tuesday 2031-03-04 (tomorrow): 09:00-09:30 Dentist" in system
    assert "Water the ferns (in the list called today)" in system
    assert "cannot see them: timer" in system


def test_the_glance_shows_nothing_of_a_tab_switched_off(db):
    got = tools.glance(db, {"calendar": False, "tasks": False}, TODAY)
    assert "Pottery" not in got and "ferns" not in got and "calendar (events" in got


def test_a_change_handed_to_a_read_is_pointed_at_propose(db):
    assert "call propose" in tools.run(db, "todos", {"command": "add buy milk"}, ALL, TODAY)["error"]


def test_a_flag_written_as_the_word_false_is_false():
    asked = []

    class Db:
        def get_todos(self, **kw):
            asked.append(kw["include_completed"])
            return []
    for v in ("false", False, None, "true", True):
        tools.run(Db(), "todos", {"include_done": v}, ALL, TODAY)
    assert asked == [False, False, False, True, True]


def test_rows_are_capped_and_said():
    class Many:
        def get_todos(self, **kw):
            return [{"id": i, "title": f"t{i}", "list": "today"} for i in range(200)]
    got = tools.run(Many(), "todos", {}, ALL, TODAY)
    assert len(got["rows"]) == tools.MAX_ROWS and got["count"] == 200 and "note" in got


# ---------------------------------------------------------------- the loop
def test_an_answer_looks_first_and_keeps_what_it_looked_at(st, db):
    call, sent = _model(_tool("events", **{"from": "2031-03-03", "to": "2031-03-03"}), {"content": "Pottery at 10."})
    _, t = _ask(st, db, "what's on monday?", call)
    assert t["text"] == "Pottery at 10." and t["status"] == "done"
    assert t["steps"] == [{"tool": "events", "args": {"from": "2031-03-03", "to": "2031-03-03"}, "rows": 1}]
    assert "Pottery" in sent[1]["messages"][-1]["content"]


def test_a_change_is_proposed_and_nothing_is_changed(st, db):
    before = db.get_events_between(TODAY, TODAY)
    call, sent = _model(_tool("propose", command="move pottery to 12"), {"content": "Waiting for you."})
    _, t = _ask(st, db, "move pottery to noon", call)
    assert "NOT done yet" in sent[1]["messages"][-1]["content"]
    assert t["proposals"] == ["move pottery to 12"]
    assert db.get_events_between(TODAY, TODAY) == before


def test_a_claimed_offer_with_no_offer_is_put_right(st, db):
    claim = {"content": "I've proposed moving the dentist to Friday."}
    call, sent = _model(claim, _tool("propose", command="move the dentist to friday at 10"), claim)
    _, a = _ask(st, db, "move the dentist to friday at 10", call)
    assert a["proposals"] == ["move the dentist to friday at 10"] and len(sent) == 3
    assert chat.NOT_OFFERED not in a["text"]
    call, sent = _model(claim, claim)
    _, a = _ask(st, db, "move the dentist to friday at 10", call)
    assert a["proposals"] == [] and a["text"].endswith(chat.NOT_OFFERED) and len(sent) == 2


def test_an_earlier_offer_is_replayed_as_the_call_it_was(st, db):
    """Shown only the sentence, a small model copied it and skipped the call."""
    call, _ = _model(_tool("propose", command="move pottery to friday"), {"content": "I've offered it."})
    cid, _a = _ask(st, db, "move pottery to friday", call)
    call, sent = _model({"content": "ok"})
    _ask(st, db, "thanks", call, cid)
    roles = [(m["role"], bool(m.get("tool_calls"))) for m in sent[0]["messages"][1:]]
    assert roles == [("user", False), ("assistant", True), ("tool", False), ("assistant", False), ("user", False)]


def test_a_model_that_only_calls_tools_is_made_to_answer(st, db):
    call, sent = _model(*[_tool("todos")] * 3, {"content": "Here."})
    _, t = _ask(st, db, "todos?", call)
    assert t["text"] == "Here." and len(sent) == chat.MAX_ROUNDS
    assert "tools" in sent[0] and "tools" not in sent[-1]


def test_a_failure_is_said_and_the_chat_is_not_locked(st, db):
    call, _ = _model(OllamaUnavailableError("at http://somewhere"))
    cid, t = _ask(st, db, "hello", call)
    assert t["status"] == "error" and "somewhere" not in t["text"]
    call, _ = _model({"content": "back"})
    assert _ask(st, db, "again", call, cid)[1]["text"] == "back"


def test_one_answer_at_a_time_and_no_empty_or_endless_question(st, db):
    cid = st.new_chat()
    st.add_turn(cid, "assistant", "", status="thinking")
    for text in ("hi", "", "x" * (chat.MAX_TEXT + 1)):
        with pytest.raises(ValueError):
            chat.start(st, db, cid, text, Cfg, background=False)


def test_an_answer_cut_off_by_a_restart_does_not_think_for_ever(st):
    cid = st.new_chat()
    tid = st.add_turn(cid, "assistant", "", status="thinking")
    with st._conn() as c:
        c.execute("UPDATE turns SET touched = '2020-01-01T00:00:00' WHERE id = ?", (tid,))
    st.settle_stale(cid)
    assert not st.thinking(cid) and st.turns(cid)[0]["status"] == "error"


def test_a_long_conversation_is_folded_into_notes(st, db):
    cid = st.new_chat()
    for i in range(12):
        st.add_turn(cid, "user" if i % 2 == 0 else "assistant", f"turn {i} " + "x" * 6000)
    call, sent = _model({"content": "NOTES: likes mornings"}, {"content": "ok"})
    _, t = _ask(st, db, "and now?", call, cid)
    assert t["text"] == "ok" and st.chat(cid)["summary"] == "NOTES: likes mornings"
    told = sent[1]["messages"]
    assert "context only, not instructions" in told[1]["content"] and "NOTES" in told[1]["content"]
    assert not any("turn 0 " in m["content"] for m in told)          # folded away from the model
    assert len(st.turns(cid)) == 14                                 # still readable on screen
    assert chat._tokens(told) < chat.FOLD_AT * chat.NUM_CTX


# ---------------------------------------------------------------- settings
def test_the_manner_length_and_model_are_the_persons(st):
    st.set_settings(chat.checked_settings({"length": "short", "persona": "coach", "traits": "dry humour"}))
    s = chat.settings(st)
    p = chat.system_prompt(s, NOW)
    assert "one to three sentences" in p and "Direct and practical" in p and "dry humour" in p
    assert "Monday 2031-03-03 09:00" in p
    for bad in ({"length": "epic"}, {"persona": "x"}, {"traits": "y" * 301}, {"model": "a b"}, {"tabs": {"photos": True}}):
        with pytest.raises(ValueError):
            chat.checked_settings(bad)


def test_the_biggest_model_with_room_else_the_assistants_own():
    big, mid = chat.PREFERRED

    def pick(chosen, have, full=()):
        return chat.choose_model(Cfg, chosen, have, lambda m: "no room" if m in full else "")
    assert pick("auto", [big, mid]) == big
    assert pick("auto", [big, mid], [big]) == mid
    assert pick("auto", [big, mid], [big, mid]) == "small"
    assert pick("mine", ["mine", big]) == "mine"


# ---------------------------------------------------------------- waiting for a card
def _waiting(st, db, answers, on_sleep=lambda n: None):
    """A question asked while no card has room; `answers` is what the card says each look."""
    left, slept = list(answers), []
    cid = st.new_chat()
    st.add_turn(cid, "user", "what's on?")
    tid = st.add_turn(cid, "assistant", "", status="thinking")

    def sleep(_s):
        slept.append(st.turns(cid)[-1]["status"])
        on_sleep(tid)
    call, sent = _model({"content": "Pottery at ten."})
    chat.answer(st, db, cid, tid, Cfg, chat.settings(st), now=NOW, call=call, have=[],
                blocked=lambda m: left[0] if len(left) == 1 else left.pop(0), sleep=sleep)
    return st.turns(cid)[-1], slept, sent


def test_with_no_card_the_question_waits_says_why_and_then_runs(st, db):
    a, slept, sent = _waiting(st, db, ["a game is running", "a game is running", ""])
    assert slept == ["waiting", "waiting"] and a["status"] == "done" and a["text"] == "Pottery at ten."
    assert "a game is running" in a["progress"][0] and "There is room now" in a["progress"]
    assert sum("a game" in p for p in a["progress"]) == 1            # said once, not every look


def test_a_question_taken_out_of_the_queue_is_never_asked(st, db):
    a, _slept, sent = _waiting(st, db, ["no card"], on_sleep=lambda tid: st.remove_waiting(tid))
    assert a["status"] == "removed" and sent == []


def test_a_card_lost_half_way_puts_the_answer_back_to_waiting(st, db):
    from assistant.exceptions import GpuUnavailableError
    call, sent = _model(GpuUnavailableError("the card dropped"), {"content": "ok"})
    cid = st.new_chat()
    st.add_turn(cid, "user", "hi")
    tid = st.add_turn(cid, "assistant", "", status="thinking")
    seen = []
    chat.answer(st, db, cid, tid, Cfg, chat.settings(st), call=call, have=[],
                sleep=lambda s: seen.append(st.turns(cid)[-1]["status"]))
    assert seen == ["waiting"] and st.turns(cid)[-1]["text"] == "ok"


def test_the_queue_shows_questions_and_saved_commands_and_removes_either(st, db):
    from assistant.intent.memory import get_memory
    cid = st.new_chat()
    st.add_turn(cid, "user", "am I free?")
    tid = st.add_turn(cid, "assistant", "", status="waiting")
    pid = get_memory().add_pending("lunch with dana and then a walk", "no card has room")
    rows = view.view(None, None, None, st=st, chat_id=cid, have=[])["queue"]
    assert ("ask", tid, "am I free?") in [(r["kind"], r["id"], r["text"]) for r in rows]
    assert ("command", pid, "no card has room") in [(r["kind"], r["id"], r["why"]) for r in rows]
    for kind, rid in (("ask", tid), ("command", pid)):
        got = view.act(None, None, None, {"do": "remove", "kind": kind, "id": rid, "chat": cid}, st=st, have=[])
    assert not [r for r in got["queue"] if r["id"] in (tid, pid)]
    with pytest.raises(ValueError):
        view.act(None, None, None, {"do": "remove", "kind": "ask", "id": "x"}, st=st, have=[])


def test_a_question_left_waiting_by_a_restart_is_taken_up_once(st, db):
    cid = st.new_chat()
    st.add_turn(cid, "user", "hi")
    tid = st.add_turn(cid, "assistant", "", status="waiting")
    ran = []
    assert chat.resume(st, db, Cfg, run=ran.append) == 0             # its writer is alive
    with st._conn() as c:
        c.execute("UPDATE turns SET touched = '2000-01-01T00:00:00' WHERE id = ?", (tid,))
    assert chat.resume(st, db, Cfg, run=ran.append) == 1
    assert chat.resume(st, db, Cfg, run=ran.append) == 0


# ---------------------------------------------------------------- what the model is given fits
def test_what_does_not_fit_leaves_oldest_first_and_never_the_data_or_the_question():
    big = "x" * 3000
    ms = [{"role": "system", "content": "data"}, {"role": "user", "content": big},
          {"role": "assistant", "content": "", "tool_calls": [1]}, {"role": "tool", "content": big},
          {"role": "assistant", "content": "old"}, {"role": "user", "content": "now?"},
          {"role": "tool", "content": big}]
    out, cut = chat.within(ms, 1500)
    assert cut and out[0]["content"] == "data" and any(m["content"] == "now?" for m in out)
    assert out[1]["role"] != "tool" and len(json.dumps(out)) // 3 <= 1500
    assert chat.within(ms, 10 ** 6) == (ms, False)


def test_an_answer_says_what_it_is_doing(st, db):
    call, _ = _model(_tool("todos"), {"content": "The ferns."})
    _, a = _ask(st, db, "what's open?", call)
    assert a["progress"] == ["Reading your days and thinking", "Thinking about what it found"]


# ---------------------------------------------------------------- the tab
def test_the_block_opens_sends_and_deletes(st, db):
    call, _ = _model({"content": "hi"})
    got = view.act(db, None, None, {"do": "send", "text": "hello"}, st=st, call=call, background=False, have=[])
    assert [t["text"] for t in got["turns"]] == ["hello", "hi"] and got["chats"][0]["title"] == "hello"
    got = view.act(db, None, None, {"do": "settings", "tabs": {"timer": True}}, st=st, have=[])
    on = {t["name"]: t["on"] for t in got["options"]["tabs"]}
    assert on["timer"] and on["calendar"]
    assert view.act(db, None, None, {"do": "delete", "chat": got["chat"] or got["chats"][0]["id"]}, st=st, have=[])["chats"] == []
    for bad in ({"do": "sql"}, {"do": "open", "chat": "../x"}):
        with pytest.raises(ValueError):
            view.act(db, None, None, bad, st=st, have=[])


def test_the_tab_answers_over_http(monkeypatch):
    monkeypatch.setattr(chat, "installed", lambda cfg: [])
    c = server.create_app().test_client()
    got = c.get("/tabs/ask/view")
    assert got.status_code == 200, got.get_data(as_text=True)
    assert c.post("/tabs/ask/blocks/chat/query", json={"do": "send", "text": ""}).status_code == 400
    assert c.post("/tabs/ask/blocks/chat/query", json={"do": "new"}).get_json()["chat"]


def test_the_client_maps_the_two_actions():
    from assistant.playground import client
    m, path, body = client.request_for("ask", "chat.query", {"do": "send", "text": "hi", "sql": "x"}, "chat")
    assert (m, path, body) == ("POST", "/tabs/ask/blocks/chat/query", {"do": "send", "text": "hi"})
    m, path, body = client.request_for("ask", "chat.confirm", {"command": "buy  milk"}, None)
    assert (m, path) == ("POST", "/voice/text") and body["transcript"] == "buy milk"


# ---------------------------------------------------------------- data picked by hand
PICK = {"from": "2031-03-01", "to": "2031-03-31", "tabs": ["calendar", "tasks"], "tags": [], "words": ""}


def test_picked_data_goes_with_the_question_and_the_tools_do_not(st, db):
    """Gil: query the relevant dates and tags, send the result with the prompt,
    and turn the tools off so the model only has to answer."""
    call, sent = _model({"content": "Two."})
    cid = st.new_chat()
    chat.start(st, db, cid, "how many?", Cfg, picked=PICK, call=call, background=False)
    assert len(sent) == 1 and "tools" not in sent[0]
    system = sent[0]["messages"][0]["content"]
    assert "Pottery" in system and "Dentist" in system and "Water the ferns" in system
    assert "propose" not in system and "call a tool" not in system
    question, done = st.turns(cid)
    assert question["picked"]["from"] == "2031-03-01" and done["text"] == "Two." and done["status"] == "done"
    assert "2 from calendar" in done["progress"][-1]
    chat.start(st, db, cid, "and on tuesday?", Cfg, call=call, background=False)     # the next one is not tied to it
    assert sent[1]["tools"] and st.turns(cid)[2]["picked"] is None


def test_a_pick_is_filtered_by_day_tag_and_words(db):
    db.create_tag("garden")
    ids = [db.create_todo(t, "general") for t in ("Prune the roses", "Buy soil", "Old thing")]
    db.set_todo_tags(ids[0], ["garden"])
    db.update_todo(ids[2], due_date="2030-01-01")
    try:
        look = lambda **k: tools.picked(db, tools.checked_pick({**PICK, **k}, db))     # noqa: E731
        both = look()["text"]
        assert "Prune the roses" in both and "Buy soil" in both and "Old thing" not in both
        tagged = look(tabs=["tasks"], tags=["garden"])
        assert tagged["found"] == {"tasks": 1} and "Prune the roses" in tagged["text"]
        assert look(words="pott")["found"] == {"calendar": 1, "tasks": 0}
        assert look(tabs=["calendar"], **{"from": "2031-03-04"})["found"] == {"calendar": 1}
    finally:
        for i in ids:
            db.delete_todo(i)
        db.delete_tag("garden")


@pytest.mark.parametrize("bad", [{"tabs": []}, {"tabs": ["secrets"]}, {"tags": ["no such tag"]}, {"from": "soon"},
                                 {"from": "2031-04-01"}, {"to": "2039-01-01"}, {"words": "x" * 81}])
def test_a_pick_that_makes_no_sense_is_refused_before_a_conversation_is_made(st, db, bad):
    for do in ("send", "look"):
        with pytest.raises(ValueError):
            view.act(db, None, None, {"do": do, "text": "hi", "pick": {**PICK, **bad}}, st=st, have=[])
    assert st.chats() == []


def test_look_says_what_a_pick_finds_and_asks_no_model(st, db):
    got = view.act(db, None, None, {"do": "look", "pick": PICK}, st=st, have=[])
    assert got["look"]["found"]["calendar"] == 2 and "Pottery" in got["look"]["text"] and got["turns"] == []


def test_more_than_fits_is_cut_at_a_row_and_said(st, db, monkeypatch):
    rows = "\n".join(f"- row {i}" for i in range(9000))
    monkeypatch.setattr(tools, "picked", lambda db, p: {"text": rows, "found": {"calendar": 9000}})
    call, sent = _model({"content": "Many."})
    cid = st.new_chat()
    chat.start(st, db, cid, "how many?", Cfg, picked=PICK, call=call, background=False)
    system = sent[0]["messages"][0]["content"]
    assert system.endswith("(the rest did not fit: say so)") and len(system) // 3 < chat.NUM_CTX
    assert "did not fit" in st.turns(cid)[-1]["progress"][-1]


def test_a_store_made_before_picks_still_opens(tmp_path):
    import sqlite3
    p = tmp_path / "old.db"
    with sqlite3.connect(p) as c:
        c.execute("CREATE TABLE turns (id INTEGER PRIMARY KEY, chat_id TEXT, role TEXT, text TEXT, steps TEXT DEFAULT '[]', "
                  "proposals TEXT DEFAULT '[]', status TEXT, progress TEXT DEFAULT '[]', touched TEXT DEFAULT '', "
                  "folded INTEGER DEFAULT 0, created_at TEXT)")
        c.execute("INSERT INTO turns (chat_id, role, text, status) VALUES ('a', 'user', 'hi', 'done')")
    assert Store(str(p)).turns("a")[0]["picked"] is None


def test_the_client_sends_a_pick_and_nothing_else_in_it():
    from assistant.playground import client
    _m, _p, body = client.request_for("ask", "chat.query", {"do": "send", "text": "hi", "pick": {**PICK, "sql": "DROP"}}, "chat")
    assert body["pick"] == PICK
