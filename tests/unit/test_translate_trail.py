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


# ---------------------------------------------------------------- checkpoints
class _Cfg:
    class translate:
        languages = ["en", "he"]
        soffice = "soffice"
        batch = 1


class _Answer:
    def __init__(self, code=200, text=""):
        self.status_code, self.text = code, text

    def raise_for_status(self):
        import requests
        if self.status_code >= 400:
            e = requests.HTTPError(str(self.status_code))
            e.response = self
            raise e


def test_a_model_call_that_does_not_get_through_is_asked_again(monkeypatch):
    import pytest
    import requests

    from assistant import model_protocol
    from assistant.features.translate import translators
    seen = []

    def post(path, payload, timeout, url):
        seen.append(1)
        if len(seen) < 3:
            raise requests.ConnectionError("the server is restarting")
        return _Answer()
    monkeypatch.setattr(model_protocol, "route_post", post)
    assert translators.post_with_retries({}, 1, None, waits=(0, 0, 0)).status_code == 200 and len(seen) == 3
    seen.clear()
    monkeypatch.setattr(model_protocol, "route_post", lambda *a: (seen.append(1), _Answer(400))[1])
    with pytest.raises(requests.HTTPError):                     # the request's own fault: not again
        translators.post_with_retries({}, 1, None, waits=(0, 0, 0))
    assert len(seen) == 1
    seen.clear()
    monkeypatch.setattr(model_protocol, "route_post", lambda *a: (seen.append(1), _Answer(503))[1])
    with pytest.raises(requests.HTTPError):                     # every wait spent: it goes up
        translators.post_with_retries({}, 1, None, waits=(0, 0))
    assert len(seen) == 3


def test_a_model_stuck_repeating_itself_costs_one_item_not_the_document(monkeypatch):
    """ollama aborts a looping answer with a 500 ("token repeat limit reached").
    At temperature 0 the same question loops the same way: retried three times
    as a server fault, it failed a whole tax form. Now that item has no answer
    and the checks deal with it."""
    from assistant import model_protocol
    from assistant.features.translate import translators
    seen = []
    stuck = _Answer(500, '{"error":"prediction aborted, token repeat limit reached"}')
    monkeypatch.setattr(model_protocol, "route_post", lambda *a: (seen.append(1), stuck)[1])
    eng = translators.Ollama("m")
    assert eng.translate(["a stuck one"], "en", "he") == [""] and len(seen) == 1
    assert eng.ask("what is it?") == ""
    eng.per_item = False
    assert eng.translate(["one", "two"], "en", "he") == ["", ""]


def test_a_retry_of_a_loop_asks_with_a_penalty_on_repeats(monkeypatch):
    """At temperature 0 the same question loops the same way: a retry told
    "repeats" (or that got no answer) must not be the same request again."""
    from assistant import model_protocol
    from assistant.features.translate import translators
    sent = []

    class Ok(_Answer):
        def json(self):
            return {"message": {"content": "1\tתשובה"}}
    monkeypatch.setattr(model_protocol, "route_post", lambda path, payload, *a: (sent.append(payload), Ok())[1])
    eng = translators.Ollama("m")
    eng.translate(["first try"], "en", "he")
    eng.translate(["second try"], "en", "he", ["repeats"])
    eng.translate(["told of tags"], "en", "he", ["marks"])
    assert [p["options"].get("repeat_penalty") for p in sent] == [None, 1.15, None]


def test_a_second_try_is_kept_at_once_and_never_answered_with_the_first(tmp_path):
    from assistant.features.translate.translators import Cached

    class Counting(Pseudo):
        name = "counting"
        asked = 0

        def translate(self, batch, src, tgt, notes=None):
            Counting.asked += len(batch)
            return [("again " if notes and notes[0] else "") + t for t in super().translate(batch, src, tgt, notes)]
    c = Cached(Counting(), tmp_path / "c.db")
    first = c.translate(["Hello there"], "en", "he")
    again = c.translate(["Hello there"], "en", "he", ["numbers"])
    assert again != first and again[0].startswith("again") and Counting.asked == 2
    c2 = Cached(Counting(), tmp_path / "c.db")                  # after a restart
    assert c2.translate(["Hello there"], "en", "he", ["numbers"]) == again and Counting.asked == 2
    assert "Hello there" in c2.remembered


def test_a_job_whose_model_stops_answering_goes_back_in_the_queue(tmp_path, monkeypatch):
    import requests

    from assistant.features.translate import jobs
    monkeypatch.setattr(jobs, "RESUME_WAIT", 0)
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("x.txt", b"hello there friend", "txt")

    class Down(Pseudo):
        def translate(self, batch, src, tgt, notes=None):
            raise requests.ConnectionError("refused")
    jobs.run_job(store, jid, Down(), _Cfg)
    j = store.get(jid)
    assert j["status"] == "queued" and "will go on from where it stopped" in j["notes"][0]
    for _ in range(jobs.MAX_ATTEMPTS):
        jobs.run_job(store, jid, Down(), _Cfg)
    assert store.get(jid)["status"] == "failed"                 # not for ever
    store.update(jid, status="queued", attempts=0)
    jobs.run_job(store, jid, Pseudo(), _Cfg)
    assert store.get(jid)["status"] == "done"


def test_a_job_that_resumes_says_what_was_already_done(tmp_path):
    from assistant.features.translate.translators import Cached
    doc = b"First line of the letter here.\n\nSecond line of the letter here."
    translate_document(doc, Cached(Pseudo(), tmp_path / "c.db"), src="en", tgt="he", fmt="txt")
    r = translate_document(doc, Cached(Pseudo(), tmp_path / "c.db"), src="en", tgt="he", fmt="txt")
    assert "2 already done before (saved)" in {s["id"]: s for s in r.steps}["translate"]["detail"]
    assert all(t.get("remembered") for t in r.trails)


def test_a_scan_page_read_once_is_not_read_again_after_a_restart(tmp_path, monkeypatch):
    from PIL import Image

    from assistant.features.translate.formats import scan
    reads = []
    monkeypatch.setattr(scan, "_look", lambda key, held, *a: (reads.append(key), {"page": key})[1])
    monkeypatch.setattr(scan, "DISK", None)
    scan.keep_on_disk(tmp_path / "scans")
    pil = Image.new("L", (20, 20), 255)
    first = scan.look(pil, 1.0, 10, 10, ("eng",))
    assert scan.look(pil, 1.0, 10, 10, ("eng",)) == first and len(reads) == 1      # from the disk
    assert len(list((tmp_path / "scans").glob("*.page"))) == 1
    scan.look(pil, 1.0, 10, 10, ("heb",))                       # read as another language: read again
    assert len(reads) == 2
    monkeypatch.setattr(scan, "DISK", None)
