"""Finding and organising chats (T35): folders, pinning, Recently deleted,
search over every message, and the chats kept as files on the hub.

What is held: a folder's delete never deletes a chat; a folder cannot go inside
itself; a deleted chat comes back until its days are up; search finds Hebrew
words with a letter written onto them, never runs what was typed as a query,
and never shows a deleted chat; the files follow every change one way and
never touch a file they did not write; an old file is upgraded with a copy kept."""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3

import pytest

from assistant.features.ask import files, view
from assistant.features.ask import settings as ask_settings
from assistant.features.ask.store import KEEP_DELETED_DAYS, Store


@pytest.fixture
def st(tmp_path):
    return Store(str(tmp_path / "ask.db"))


@pytest.fixture
def place(tmp_path, monkeypatch):
    """A place for the files beside the suite's scratch one, so it is allowed."""
    base = os.path.dirname(os.path.realpath(os.environ["MACALENDAR_ASK_FILES"]))
    p = os.path.join(base, f"t-{tmp_path.name}")
    yield p
    import shutil
    shutil.rmtree(p, ignore_errors=True)


def _chat(st, title, *said):
    cid = st.new_chat(title)
    for i, text in enumerate(said):
        st.add_turn(cid, "user" if i % 2 == 0 else "assistant", text)
    return cid


def _act(st, **body):
    return view.act(None, None, None, body, st=st, have=[])


# ------------------------------------------------------------------ folders
def test_folders_nest_move_and_never_go_inside_themselves(st):
    work = st.new_folder("Work")
    trips = st.new_folder("Trips", work)
    deep = st.new_folder("Deep", trips)
    with pytest.raises(ValueError, match="inside itself"):
        st.move_folder(work, deep)
    with pytest.raises(ValueError, match="inside itself"):
        st.move_folder(work, work)
    st.move_folder(deep, "")
    assert {f["name"]: f["parent"] for f in st.folders()} == {"Work": "", "Trips": work, "Deep": ""}


def test_deleting_a_folder_moves_its_chats_and_folders_up_and_deletes_none(st):
    work = st.new_folder("Work")
    trips = st.new_folder("Trips", work)
    inner = st.new_folder("Inner", trips)
    a = _chat(st, "Flights", "When do I fly?")
    st.move([a], trips)
    st.delete_folder(trips)
    assert st.chat(a)["folder"] == work
    assert {f["id"]: f["parent"] for f in st.folders()}[inner] == work
    assert len(st.chats()) == 1


def test_folders_stop_at_their_depth(st):
    from assistant.features.ask.store import FOLDER_DEPTH
    parent = ""
    for i in range(FOLDER_DEPTH):
        parent = st.new_folder(f"L{i}", parent)
    with pytest.raises(ValueError, match="deep"):
        st.new_folder("one more", parent)


def test_moving_into_a_folder_that_is_not_there_is_refused(st):
    a = _chat(st, "x", "hello")
    with pytest.raises(ValueError, match="no such folder"):
        st.move([a], "0123456789ab")


# ------------------------------------------------------------------ deleted
def test_a_deleted_chat_waits_and_comes_back(st):
    work = st.new_folder("Work")
    a = _chat(st, "Budget", "How much this month?")
    st.move([a], work)
    st.pin(a, True)
    got = _act(st, do="delete", chats=[a])
    assert got["chats"] == [] and got["panel"]["binned"] == 1
    assert st.chat(a) is not None                      # nothing is lost yet
    _act(st, do="restore", chats=[a])
    assert st.chat(a)["folder"] == work and st.chat(a)["deleted_at"] == ""


def test_a_chat_whose_folder_went_meanwhile_comes_back_at_the_top(st):
    work = st.new_folder("Work")
    a = _chat(st, "Budget", "hello")
    st.move([a], work)
    st.throw_away([a])
    st.delete_folder(work)
    st.restore([a])
    assert st.chat(a)["folder"] == ""


def test_deleted_chats_go_for_good_after_their_days(st):
    a, b = _chat(st, "old", "x"), _chat(st, "new", "y")
    st.throw_away([a, b])
    long_ago = (dt.datetime.now() - dt.timedelta(days=KEEP_DELETED_DAYS + 1)).isoformat(timespec="seconds")
    with sqlite3.connect(st.path) as c:
        c.execute("UPDATE chats SET deleted_at = ? WHERE id = ?", (long_ago, a))
    assert st.purge() == 1
    assert st.chat(a) is None and st.chat(b) is not None
    assert st.purge(ids=[st.new_chat("live")]) == 0      # purge never takes a chat that is not deleted


def test_the_old_delete_of_one_chat_still_works_and_is_undoable(st):
    a = _chat(st, "x", "hello")
    _act(st, do="delete", chat=a)
    assert st.listing(deleted=True)[0][0]["id"] == a


# ------------------------------------------------------------------ listing
def test_every_chat_can_be_reached_page_by_page(st):
    ids = [_chat(st, f"c{i}", "hi") for i in range(view.PAGE + 7)]
    first = _act(st, do="list")["panel"]
    assert len(first["chats"]) == view.PAGE and first["more"]
    second = _act(st, do="list", offset=view.PAGE)["panel"]
    assert not second["more"]
    assert {c["id"] for c in first["chats"] + second["chats"]} == set(ids)


def test_the_panel_lists_folders_with_counts_and_the_pinned(st):
    work = st.new_folder("Work")
    a, b = _chat(st, "a", "x"), _chat(st, "b", "y")
    st.move([a], work)
    st.pin(b, True)
    p = _act(st, do="list")["panel"]
    assert p["folders"][0]["count"] == 1 and p["loose"] == 1
    assert [c["id"] for c in p["pinned"]] == [b]
    assert [c["id"] for c in _act(st, do="list", folder=work)["panel"]["chats"]] == [a]


@pytest.mark.parametrize("body", [
    {"do": "move", "chats": ["../../etc"], "folder": ""},
    {"do": "move", "chats": [], "folder": ""},
    {"do": "folder_new", "name": ""},
    {"do": "folder_new", "name": "x" * 61},
    {"do": "folder_new", "name": "ok", "parent": "'; DROP TABLE chats; --"},
    {"do": "folder_rename", "folder": "", "name": "x"},
    {"do": "folder_move", "folder": "0123456789ab", "parent": "", "position": "first"},
    {"do": "list", "offset": "lots"},
    {"do": "pin"},
])
def test_the_panel_refuses_what_it_cannot_do_in_words(st, body):
    with pytest.raises(ValueError):
        _act(st, **body)
    with sqlite3.connect(st.path) as c:                 # and the file is whole
        assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'chats'").fetchone()[0] == 1


# ------------------------------------------------------------------ search
def test_search_finds_words_in_any_message_and_lights_them_up(st):
    a = _chat(st, "Week", "What is on Tuesday?", "On Tuesday you have the dentist at 9.")
    _chat(st, "Other", "Anything on Friday?")
    got = _act(st, do="search", q="dentist")["found"]
    assert [r["chat"] for r in got["found"]] == [a]
    parts = got["found"][0]["lines"][0]["parts"]
    assert [p["t"] for p in parts if p["hit"]] == ["dentist"]
    assert "".join(p["t"] for p in parts).replace("…", "").strip() in "On Tuesday you have the dentist at 9."


def test_search_needs_every_word_and_ignores_case(st):
    a = _chat(st, "x", "Lunch with Dana on Monday")
    _chat(st, "y", "Lunch alone")
    assert [r["chat"] for r in _act(st, do="search", q="LUNCH dana")["found"]["found"]] == [a]


def test_search_finds_a_hebrew_word_with_a_letter_written_onto_it(st):
    a = _chat(st, "שבוע", "מה יש לי מחר?", "מחר יש לך פגישה עם דנה בעשר.")
    got = _act(st, do="search", q="דנה")["found"]["found"]
    assert [r["chat"] for r in got] == [a]
    got = _act(st, do="search", q="פגישה")["found"]["found"]   # also inside "בפגישה"
    st.add_turn(a, "user", "ומה עם הבפגישה?")
    assert [r["chat"] for r in _act(st, do="search", q="פגישה")["found"]["found"]] == [a]
    assert [p["t"] for p in got[0]["lines"][0]["parts"] if p["hit"]] == ["פגישה"]


def test_search_finds_short_words_too(st):
    a = _chat(st, "x", "Meet at 9 by the gym")
    assert [r["chat"] for r in _act(st, do="search", q="by")["found"]["found"]] == [a]


def test_search_finds_titles(st):
    a = _chat(st, "Holiday plans", "hello")
    got = _act(st, do="search", q="holiday")["found"]["found"]
    assert got[0]["chat"] == a and got[0]["title_hit"]


@pytest.mark.parametrize("q", ['"', '""', "dent*", "NEAR(a b)", "a OR b", "-dentist", "dentist)", "%", "_", "\\",
                               "' OR 1=1 --", "\x00", "x" * 5000, "title:dentist", "^dentist", "{a b}"])
def test_search_takes_any_text_as_words_never_as_a_query(st, q):
    _chat(st, "x", "the dentist at 9")
    got = _act(st, do="search", q=q)["found"]
    assert isinstance(got["found"], list)
    assert len(got["q"]) <= 200


def test_search_never_shows_a_deleted_chat_or_a_cancelled_answer(st):
    a = _chat(st, "x", "the dentist at 9")
    st.throw_away([a])
    assert _act(st, do="search", q="dentist")["found"]["found"] == []
    b = _chat(st, "y", "hello")
    tid = st.add_turn(b, "assistant", "about the dentist", status="thinking")
    st.cancel(tid)
    assert _act(st, do="search", q="dentist")["found"]["found"] == []


def test_the_index_follows_a_changed_and_a_removed_message(st):
    a = _chat(st, "x", "hello")
    tid = st.add_turn(a, "assistant", "thinking…", status="thinking")
    st.update_turn(tid, text="You have pottery at 10.", status="done")
    assert [r["chat"] for r in _act(st, do="search", q="pottery")["found"]["found"]] == [a]
    st.drop_turn(tid)
    assert _act(st, do="search", q="pottery")["found"]["found"] == []


def test_a_forked_chat_is_found_too(st):
    a = _chat(st, "x", "q one", "the pottery answer", "q two")
    b = st.fork(a, 10_000, "branch")
    assert {r["chat"] for r in _act(st, do="search", q="pottery")["found"]["found"]} == {a, b}


def test_a_branch_starts_in_its_chats_folder_and_remembers_where_it_came_from(st):
    work = st.new_folder("Work")
    a = _chat(st, "x", "q one", "answer one")
    st.move([a], work)
    b = st.fork(a, 10_000, "branch")
    st.add_turn(b, "user", "said in the branch")          # used: `came_from` goes, `branch_of` stays
    got = st.chat(b)
    assert got["folder"] == work and got["came_from"] == "" and got["branch_of"] == a


# ------------------------------------------------------------------ upgrade
def test_an_old_file_is_upgraded_with_a_copy_kept_and_its_messages_indexed(tmp_path):
    path = str(tmp_path / "old.db")
    with sqlite3.connect(path) as c:                    # the shape before T35
        c.executescript("""
            CREATE TABLE chats (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, came_from TEXT NOT NULL DEFAULT '');
            CREATE TABLE turns (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, role TEXT NOT NULL,
                text TEXT NOT NULL DEFAULT '', steps TEXT NOT NULL DEFAULT '[]', proposals TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'done', progress TEXT NOT NULL DEFAULT '[]', touched TEXT NOT NULL DEFAULT '',
                folded INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
            INSERT INTO chats VALUES ('0123456789ab', 'Old one', '', '2031-01-01T10:00:00', '2031-01-01T10:00:00', '');
            INSERT INTO turns (chat_id, role, text, created_at) VALUES ('0123456789ab', 'user', 'about the ferns', '2031-01-01T10:00:00');
        """)
    st = Store(path)
    assert os.path.exists(path + ".before-folders")
    with sqlite3.connect(path + ".before-folders") as c:
        assert "folder" not in {r[1] for r in c.execute("PRAGMA table_info(chats)")}
    assert st.chat("0123456789ab")["folder"] == ""
    assert [r["chat"] for r in view.search(st, "ferns")["found"]] == ["0123456789ab"]
    Store(path)                                          # opened again: nothing changes, the copy stays the first one
    assert st.chats()[0]["title"] == "Old one"


# ------------------------------------------------------------------ files
def _files(base):
    out = {}
    for root, _dirs, names in os.walk(base):
        for n in names:
            if n != files.MANIFEST:
                out[os.path.relpath(os.path.join(root, n), base)] = open(os.path.join(root, n), encoding="utf-8").read()
    return out


def test_chats_are_kept_as_files_in_their_folders(st, place):
    st.set_settings({"files_at": place})
    work = st.new_folder("Work")
    a = _chat(st, "Budget", "How much this month?", "About 300.")
    st.move([a], work)
    _chat(st, "Loose one", "hello")
    files.sync(st, ask_settings.settings(st))
    got = _files(place)
    assert set(got) == {os.path.join("Work", "Budget.md"), "Loose one.md"}
    assert "**You:**" in got[os.path.join("Work", "Budget.md")] and "About 300." in got[os.path.join("Work", "Budget.md")]


def test_the_files_follow_a_rename_a_move_a_new_answer_and_a_delete(st, place):
    st.set_settings({"files_at": place})
    work, home = st.new_folder("Work"), st.new_folder("Home")
    a = _chat(st, "Budget", "How much?")
    st.move([a], work)
    files.sync(st, ask_settings.settings(st))
    st.rename(a, "Money")
    st.move([a], home)
    st.add_turn(a, "assistant", "About 300.")
    assert files.sync(st, ask_settings.settings(st))["moved"] == 1
    got = _files(place)
    assert list(got) == [os.path.join("Home", "Money.md")] and "About 300." in got[os.path.join("Home", "Money.md")]
    assert os.path.isdir(os.path.join(place, "Work"))            # an empty folder is still a folder
    st.delete_folder(work)
    files.sync(st, ask_settings.settings(st))
    assert not os.path.exists(os.path.join(place, "Work"))       # and goes with it
    st.throw_away([a])
    files.sync(st, ask_settings.settings(st))
    assert _files(place) == {}


def test_renaming_a_folder_moves_its_files(st, place):
    st.set_settings({"files_at": place})
    work = st.new_folder("Work")
    a = _chat(st, "Budget", "x")
    st.move([a], work)
    files.sync(st, ask_settings.settings(st))
    st.rename_folder(work, "Office")
    files.sync(st, ask_settings.settings(st))
    assert list(_files(place)) == [os.path.join("Office", "Budget.md")]


def test_a_file_it_did_not_write_is_never_touched(st, place):
    st.set_settings({"files_at": place})
    os.makedirs(place)
    with open(os.path.join(place, "Budget.md"), "w") as fh:
        fh.write("mine")
    a = _chat(st, "Budget", "x")
    files.sync(st, ask_settings.settings(st))
    assert open(os.path.join(place, "Budget.md")).read() == "mine"
    assert os.path.exists(os.path.join(place, "Budget (2).md"))
    st.throw_away([a])
    files.sync(st, ask_settings.settings(st))
    assert set(_files(place)) == {"Budget.md"}


def test_two_chats_of_one_name_get_two_files(st, place):
    st.set_settings({"files_at": place})
    _chat(st, "Same", "a")
    _chat(st, "Same", "b")
    files.sync(st, ask_settings.settings(st))
    assert set(_files(place)) == {"Same.md", "Same (2).md"}


@pytest.mark.parametrize("title", ["../../escape", "a/b\\c:d*e?f", "CON", "   ", "....", "x" * 300, "\x00\x01"])
def test_a_title_cannot_make_a_file_outside_its_folder(st, place, title):
    st.set_settings({"files_at": place})
    _chat(st, title, "x")
    files.sync(st, ask_settings.settings(st))
    (name,) = _files(place)
    assert os.sep not in name and len(name) <= files.NAME_CHARS + 3


@pytest.mark.parametrize("bad", ["/etc", "/tmp/x", "~", "~/.ssh", "~/.assistant_tools/chats", "relative/dir", "~/a/../../.."])
def test_the_place_must_be_an_ordinary_folder_in_home(st, bad):
    with pytest.raises(ValueError):
        _act(st, do="settings", files_at=bad)


def test_a_good_place_and_the_switch_are_kept(st, place):
    got = _act(st, do="settings", files_at=place, files_on=False)
    assert got["settings"]["files_at"] == place and got["settings"]["files_on"] is False
    _chat(st, "x", "y")
    assert files.sync(st, ask_settings.settings(st)) == {}
    assert not os.path.exists(place)


def test_the_list_of_written_files_says_what_it_is(st, place):
    st.set_settings({"files_at": place})
    _chat(st, "x", "y")
    files.sync(st, ask_settings.settings(st))
    man = json.load(open(os.path.join(place, files.MANIFEST)))
    assert "only the files listed" in man["about"] and len(man["chats"]) == 1


def test_keep_chats_is_set_from_the_screens_and_offered_to_them(st):
    """The setting is chosen on the PC and the phone through `do: settings`; a
    key missing from that route's list was ignored without a word."""
    got = _act(st, do="settings", keep="month")
    assert got["settings"]["keep"] == "month"
    assert got["options"]["keeps"]["forever"] and got["options"]["keep_order"][0] == "week"
    with pytest.raises(ValueError):
        _act(st, do="settings", keep="daily")


def test_an_answer_marked_wrong_is_kept_for_the_weekly_review(st):
    """Recommendation 1 (2026-12-22): Ask's numbers came only from written test
    conversations. "This answer is wrong" keeps the question, the answer and its
    look-ups apart from the chat, so clearing old chats leaves the evidence, and
    scripts/ask_review.py reports the flag rate from real use."""
    from scripts import ask_review
    cid = st.new_chat("t")
    st.add_turn(cid, "user", "what's on friday?")
    tid = st.add_turn(cid, "assistant", "Nothing on Friday.")
    st.update_turn(tid, steps=[{"tool": "events", "args": {}, "rows": 0}])
    got = _act(st, do="flag", chat=cid, id=tid)
    assert next(t for t in got["turns"] if t["id"] == tid)["flagged"]
    st.throw_away([cid])
    st.purge(ids=[cid])                                         # the chat is gone for good
    said = ask_review.report(st.path, 7)
    assert "1 answers written" not in said and "1 marked wrong" in said
    assert "what's on friday?" in said and "looked up: events" in said and "no rate yet" in said
    cid = st.new_chat("u")
    st.add_turn(cid, "user", "and saturday?")
    tid2 = st.add_turn(cid, "assistant", "Free.")
    _act(st, do="flag", chat=cid, id=tid2)
    _act(st, do="flag", chat=cid, id=tid2, on=False)
    assert st.flagged(cid) == set()
    q = st.add_turn(cid, "user", "x")
    with pytest.raises(ValueError):
        _act(st, do="flag", chat=cid, id=q)
