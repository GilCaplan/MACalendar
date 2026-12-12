"""What the Translate chain keeps about HOW it translated: the document's steps
(live, with the time left) and each sentence's trail. Invented text, the
stand-in translator; no model."""
from __future__ import annotations

from assistant.calendar_ui.translate_trail import bar_text, strip_html, time_left, trail_html
from assistant.features.translate.chain import translate_document
from assistant.features.translate.jobs import JobStore
from assistant.features.translate.trail import STEPS, Steps
from assistant.features.translate.translators import Pseudo

COLORS = {"ok": "#0a0", "accent": "#00f", "muted": "#888", "text": "#000", "warn": "#f90"}
DOC = "Hello world, this is a test.\n\nThe meeting is at 10:30.\n\nשלום לכולם כאן בבית הגדול"


class Stubborn(Pseudo):
    """Drops the number from one sentence the first time, gets it right when told."""
    def translate(self, batch, src, tgt, notes=None):
        out = super().translate(batch, src, tgt, notes)
        return [t.replace("10:30", "") if "10:30" in s and not notes else t for s, t in zip(batch, out)]


def test_every_step_is_reported_in_order_and_ends_done_or_skipped():
    seen = []
    r = translate_document(DOC.encode(), Pseudo(), src="en", tgt="he", fmt="txt", steps=seen.append)
    assert [s["id"] for s in r.steps] == [k for k, _ in STEPS]
    assert {s["state"] for s in r.steps} <= {"done", "skipped"}
    assert seen and seen[0][0]["state"] == "running"            # told as it starts, not only at the end
    by = {s["id"]: s for s in r.steps}
    assert by["language"]["detail"] == "English → Hebrew"
    assert "already in Hebrew" in by["keep"]["detail"]
    assert by["retry"]["state"] == "skipped"


def test_each_sentence_says_how_it_got_its_translation():
    r = translate_document(DOC.encode(), Stubborn(), src="en", tgt="he", fmt="txt",
                           overrides={"Hello world, this is a test.": "שלום עולם"})
    trail = dict(zip((s for s, _ in r.pairs), r.trails))
    assert trail["Hello world, this is a test."] == {"how": "yours"}
    assert trail["שלום לכולם כאן בבית הגדול"] == {"how": "already"}
    t = trail["The meeting is at 10:30."]
    assert t["how"] == "model" and t["problems"] == ["numbers"]
    assert "10:30" not in t["first"] and "10:30" in t["retry"] and t["retry_problems"] == []
    assert t["used"] == "retry"
    assert {s["id"]: s for s in r.steps}["retry"]["detail"] == "1 of 1 better the second time"


def test_the_store_keeps_the_trail_and_the_steps(tmp_path):
    store = JobStore(tmp_path / "t.db")
    jid = store.create("a.txt", b"x", "txt")
    store.save_segments(jid, [("a", "b")], {}, [{"how": "model", "first": "b"}])
    store.update(jid, steps=Steps().dump())
    assert store.segments(jid)[0]["trail"] == {"how": "model", "first": "b"}
    assert [s["id"] for s in store.get(jid)["steps"]] == [k for k, _ in STEPS]


def test_an_old_store_gains_the_columns_and_its_sentences_have_no_trail(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript("""CREATE TABLE jobs (id TEXT PRIMARY KEY, created REAL, name TEXT, fmt TEXT, out_fmt TEXT,
        src TEXT, tgt TEXT, status TEXT, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0, error TEXT DEFAULT '',
        flagged TEXT DEFAULT '[]', notes TEXT DEFAULT '[]', engine TEXT DEFAULT '', result_ext TEXT DEFAULT '',
        updated REAL);
        CREATE TABLE segments (job TEXT, i INTEGER, source TEXT, target TEXT, problems TEXT DEFAULT '',
        edited INTEGER DEFAULT 0, PRIMARY KEY (job, i));
        INSERT INTO jobs (id, name, fmt, status) VALUES ('0123456789ab', 'a', 'txt', 'done');
        INSERT INTO segments (job, i, source, target) VALUES ('0123456789ab', 0, 'a', 'b');""")
    db.commit()
    db.close()
    store = JobStore(tmp_path / "old.db")
    assert store.segments("0123456789ab")[0]["trail"] == {} and store.get("0123456789ab")["steps"] == []


def _job(**over):
    steps = Steps().dump()
    for s in steps:
        s["state"] = "done" if s["id"] in ("read", "language", "keep", "terms") else "waiting"
    return {"status": "running", "done": 10, "total": 40, "notes": [], "steps": steps, **over}


def test_the_time_left_comes_from_how_fast_it_has_gone():
    j = _job()
    tr = next(s for s in j["steps"] if s["id"] == "translate")
    tr.update(state="running", started=1000.0)
    assert time_left(j, now=1060.0) == "about 3 min left"          # 10 in 60s, 30 to go
    assert bar_text(j, now=1060.0) == "Translating 10 of 40 · about 3 min left"
    assert time_left({**j, "done": 0}, now=1060.0) == ""            # nothing to go on yet
    assert time_left({**j, "done": 39}, now=1060.0) == "less than a minute left"
    assert "h" in time_left({**j, "done": 1, "total": 400}, now=1060.0)


def test_a_scan_being_read_is_timed_by_its_pages():
    j = _job(notes=["Reading the scan: page 3 of 7"], total=0, done=0)
    rd = next(s for s in j["steps"] if s["id"] == "read")
    rd.update(state="running", started=1000.0)
    assert time_left(j, now=1060.0) == "about 2 min left"           # 2 pages in 60s, 5 to go
    assert bar_text(j, now=1060.0).startswith("Reading the scan: page 3 of 7")


def test_the_strip_shows_every_step_and_the_trail_names_the_problem_in_words():
    html = strip_html(Steps().dump(), COLORS)
    assert all(label in html for _, label in STEPS)
    seg = {"source": "At 10:30.", "target": "ב-10:30.", "edited": False,
           "trail": {"how": "model", "first": "ב-.", "problems": ["numbers"], "retry": "ב-10:30.",
                     "retry_problems": [], "used": "retry"}}
    out = trail_html(seg, "en", "he", COLORS)
    assert "a number changed or went missing" in out and "second try was better" in out
    assert "dir='rtl'" in out                                       # the Hebrew lines run right to left
    assert "before the tab kept a history" in trail_html({**seg, "trail": {}}, "en", "he", COLORS)
