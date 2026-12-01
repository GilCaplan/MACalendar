"""The personal vocabulary lives in calendar.db (DEVQA Q99 step 4).

What moved is only WHERE the words are kept; every rule of matching and
learning is untouched, and those have their own tests. These pin the move: the
old file is taken in once and never written, a replica never takes its own in,
two processes see each other's saves, and a save writes only what changed.
"""
import json
import os
import sqlite3

from assistant.stt import vocab as v


def _file(tmp_path, entries, **settings):
    f = tmp_path / "vocab.json"
    f.write_text(json.dumps({"entries": entries, **settings}))
    return f


def test_the_old_file_is_taken_in_and_never_written(tmp_path):
    f = _file(tmp_path, [{"word": "Zorblat", "aliases": ["sorblat"], "hits": 3, "added": 1.5}],
              threshold=0.9, onboarded=True)
    before = f.read_bytes()
    s = v.VocabStore(str(f))
    assert [e.word for e in s.entries] == ["Zorblat"]
    assert s.threshold == 0.9 and s.onboarded is True
    s.add_word("Quillon", ["kwillon"])
    assert f.read_bytes() == before                      # the file is history now
    assert {e.word for e in v.VocabStore(str(f)).entries} == {"Zorblat", "Quillon"}
    assert (tmp_path / "calendar.db").exists()


def test_an_entry_without_added_is_dated_once_not_on_every_read(tmp_path):
    f = _file(tmp_path, [{"word": "Zorblat"}])
    first = v.VocabStore(str(f)).entries[0].added
    assert v.VocabStore(str(f)).entries[0].added == first


def test_a_changed_file_is_taken_in_again(tmp_path):
    f = _file(tmp_path, [{"word": "Zorblat"}])
    s = v.VocabStore(str(f))
    assert [e.word for e in s.entries] == ["Zorblat"]
    f.write_text(json.dumps({"entries": [{"word": "Quillon"}]}))
    os.utime(f, ns=(1, 10**18))                          # a different stamp, surely
    assert [e.word for e in s.entries] == ["Quillon"]


def test_a_corrupt_file_keeps_what_is_stored(tmp_path):
    f = _file(tmp_path, [{"word": "Zorblat"}])
    s = v.VocabStore(str(f))
    assert [e.word for e in s.entries] == ["Zorblat"]
    f.write_text("{not json")
    os.utime(f, ns=(1, 10**18))
    assert [e.word for e in v.VocabStore(str(f)).entries] == ["Zorblat"]


def test_a_replica_never_takes_its_own_file_in(tmp_path, monkeypatch):
    from assistant import config as cfg
    real = cfg.load_config

    def replica():
        c = real()
        c.sync.hub = "http://hub.invalid:8080"
        return c

    monkeypatch.setattr(cfg, "load_config", replica)
    f = _file(tmp_path, [{"word": "Zorblat"}])
    assert v.VocabStore(str(f)).entries == []


def test_two_processes_see_each_others_saves(tmp_path):
    f = tmp_path / "vocab.json"
    a, b = v.VocabStore(str(f)), v.VocabStore(str(f))
    a.add_word("Zorblat")
    assert [e.word for e in b.entries] == ["Zorblat"]
    b.add_word("Quillon")
    assert {e.word for e in a.entries} == {"Zorblat", "Quillon"}


def test_a_save_writes_only_the_rows_that_changed(tmp_path):
    f = tmp_path / "vocab.json"
    s = v.VocabStore(str(f))
    for w in ("Zorblat", "Quillon", "Marrowfen"):
        s.add_word(w)
    db = str(tmp_path / "calendar.db")
    with sqlite3.connect(db) as conn:                    # count every write the save makes
        conn.execute("CREATE TABLE _written (word TEXT)")
        for op in ("INSERT", "UPDATE"):
            conn.execute(f"CREATE TRIGGER _w_{op} AFTER {op} ON vocab_entries"
                         " BEGIN INSERT INTO _written VALUES (new.word); END")
    s.add_alias("kwillon", "Quillon")
    written = [r[0] for r in sqlite3.connect(db).execute("SELECT word FROM _written")]
    assert written == ["Quillon"]                        # not the other two
    s.remove_word("Marrowfen")
    assert "Marrowfen" not in dict(sqlite3.connect(db).execute("SELECT word, hits FROM vocab_entries"))


def test_the_document_round_trips_exactly(tmp_path):
    entries = [{"word": "Zorblat", "aliases": ["sorblat", "zorblet"], "hits": 4, "added": 2.25},
               {"word": "MT", "aliases": [], "hits": 0, "added": 3.5, "expands_to": "Main Thing"},
               {"word": "Quillon", "aliases": [], "hits": 1, "added": 4.0, "label": "Coursework"}]
    recent = [{"from": "sorblat", "to": "Zorblat"}]
    f = _file(tmp_path, entries, auto_correct=False, learn_aliases=False, threshold=0.8,
              onboarded=True, recent=recent)
    s = v.VocabStore(str(f))
    doc = s._db().vocab_doc()
    assert doc["entries"] == entries                     # order and every field
    assert (doc["auto_correct"], doc["learn_aliases"], doc["threshold"], doc["onboarded"],
            doc["recent"]) == (False, False, 0.8, True, recent)


def test_the_rows_replicate_like_every_other_table(tmp_path):
    from assistant.sync import changelog
    v.VocabStore(str(tmp_path / "vocab.json")).add_word("Zorblat")
    conn = changelog.connect(str(tmp_path / "calendar.db"))
    have = changelog.tables(conn)
    assert have.get("vocab_entries") == "word" and have.get("vocab_settings") == "key"


def test_a_row_that_is_not_a_word_is_dropped_not_stored(tmp_path):
    s = v.VocabStore(str(tmp_path / "vocab.json"))
    db = s._db()
    db.save_vocab_doc({"entries": [{"word": "Zorblat"}, {"word": ""}, {"word": "Bad", "hits": "many"},
                                   "not a dict", {"word": "Zorblat", "hits": 9}]})
    assert [e["word"] for e in db.vocab_doc()["entries"]] == ["Zorblat"]   # first one kept
    assert db.vocab_doc()["entries"][0]["hits"] == 0
