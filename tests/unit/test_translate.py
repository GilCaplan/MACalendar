"""Translate: the tab's registration and its HTTP surface, end to end with the
pseudo translator (no model). Files are invented in the test."""

from __future__ import annotations

import io
import shutil
import time
import zipfile

import pytest
from flask import Flask

from assistant.features import registry
from assistant.features.translate.translators import Pseudo
from tests.unit.test_translate_core import SAMPLE, make_docx


def test_translate_is_registered():
    f = registry.get("translate")
    assert f is not None and f.label == "MACTranslate" and f.order == 55


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_TRANSLATE", str(tmp_path / "api" / "translations.db"))
    from assistant.features.translate import jobs
    monkeypatch.setattr(jobs, "make_translator", lambda cfg, cache: Pseudo())
    from assistant.features.translate.routes import blueprint
    app = Flask(__name__)
    app.register_blueprint(blueprint)
    return app.test_client()


def _upload(client, data: bytes, name: str, **form):
    return client.post("/translate/jobs", data={"file": (io.BytesIO(data), name), **form},
                       content_type="multipart/form-data")


def _wait(client, jid, until=("done", "failed"), timeout=20):
    t0 = time.time()
    j = None
    while time.time() - t0 < timeout:
        j = client.get(f"/translate/jobs/{jid}").json["job"]
        if j["status"] in until:
            return j
        time.sleep(0.05)
    raise AssertionError(f"job stuck: {j}")


def test_a_word_file_goes_in_and_a_hebrew_one_comes_out(client):
    r = _upload(client, make_docx(SAMPLE), "plan.docx")
    assert r.status_code == 202, r.json
    jid = r.json["id"]
    j = _wait(client, jid)
    assert j["status"] == "done", j
    assert (j["src"], j["tgt"], j["result_ext"]) == ("en", "he", "docx")
    assert j["done"] == j["total"] == 5
    res = client.get(f"/translate/jobs/{jid}/result")
    assert res.status_code == 200 and res.data[:2] == b"PK"
    assert "plan (he).docx" in res.headers["Content-Disposition"]
    assert [x["id"] for x in client.get("/translate/jobs").json["jobs"]] == [jid]


def test_correcting_a_sentence_rerenders_with_it(client):
    jid = _upload(client, make_docx(SAMPLE), "plan.docx").json["id"]
    _wait(client, jid)
    segs = client.get(f"/translate/jobs/{jid}/segments").json["segments"]
    assert len(segs) == 5 and segs[0]["source"].startswith("The meeting")
    r = client.patch(f"/translate/jobs/{jid}/segments/0", json={"text": "הפגישה ביום שלישי"})
    assert r.status_code == 200
    j = _wait(client, jid)
    assert j["status"] == "done"
    segs = client.get(f"/translate/jobs/{jid}/segments").json["segments"]
    assert segs[0]["target"] == "הפגישה ביום שלישי" and segs[0]["edited"]
    body = client.get(f"/translate/jobs/{jid}/result").data
    xml = zipfile.ZipFile(io.BytesIO(body)).read("word/document.xml").decode()
    assert "הפגישה ביום שלישי" in xml


def _paste(client, **body):
    """Post a text and wait for its job: (status of the post, job, translation)."""
    r = client.post("/translate/text", json=body)
    if r.status_code != 202:
        return r.status_code, r.json, ""
    j = _wait(client, r.json["job"]["id"])
    return 202, j, client.get("/translate/text").json["translation"]


def test_a_pasted_text_is_a_job_the_screen_can_leave(client):
    code, j, out = _paste(client, text="Good morning\n\nSee you at 10")
    assert code == 202 and j["status"] == "done"
    assert j["src"] == "en" and j["tgt"] == "he"
    assert client.get("/translate/text").json["text"].startswith("Good morning")
    assert client.get("/translate/jobs").json["jobs"] == []          # not among the documents
    lines = out.split("\n")
    assert lines[1] == "" and "10" in lines[2]


def test_refusals_say_why(client):
    assert _upload(client, b"\x00\x01binary", "x.bin").status_code == 415
    assert _upload(client, b"", "x.txt").status_code == 400
    assert _upload(client, b"hello there", "x.txt", src="en", tgt="en").status_code == 400
    assert _upload(client, b"hello there", "x.txt", src="fr").json["error"].startswith("Languages")
    assert client.get("/translate/jobs/nope").status_code == 404
    assert client.post("/translate/text", json={"text": "x" * 6000}).status_code == 413
    jid = _upload(client, b"hello there", "x.txt").json["id"]
    _wait(client, jid)
    assert client.delete(f"/translate/jobs/{jid}").json == {"ok": True}
    assert client.get(f"/translate/jobs/{jid}").status_code == 404


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_pages_preview_both_sides_and_pdf_output(client):
    jid = _upload(client, make_docx(SAMPLE), "plan.docx", out="pdf").json["id"]
    j = _wait(client, jid, timeout=120)
    assert j["status"] == "done" and j["result_ext"] == "pdf", j
    for side in ("source", "result"):
        r = client.get(f"/translate/jobs/{jid}/page/0?side={side}&width=400")
        assert r.status_code == 200 and r.data[:4] == b"\x89PNG" and r.headers["X-Pages"] == "1"
    assert client.get(f"/translate/jobs/{jid}/page/3").status_code == 400


# ---------------------------------------------------------------- QA phase 1 regressions

def test_a_job_id_is_never_a_path(client, tmp_path):
    """QA C1: DELETE /translate/jobs/.. removed the user's whole data folder."""
    import os
    folder = os.path.dirname(os.environ["MACALENDAR_TRANSLATE"])
    canary = os.path.join(folder, "canary.txt")
    os.makedirs(folder, exist_ok=True)
    open(canary, "w").write("keep me")
    for bad in ("..", ".", "../..", "%2e%2e"):
        assert client.delete(f"/translate/jobs/{bad}").status_code in (404, 405)
    from assistant.features.translate.store import JobStore
    store = JobStore(os.environ["MACALENDAR_TRANSLATE"])
    assert store.delete("..") is False and store.delete(".") is False
    assert os.path.exists(canary)


def test_an_edit_during_a_render_is_not_lost(client, monkeypatch):
    """QA C15: a correction made while the file was being rebuilt was dropped,
    because the running render finished as `done` over it."""
    jid = _upload(client, make_docx(SAMPLE), "plan.docx").json["id"]
    _wait(client, jid)

    from assistant.features.translate import chain
    orig = chain.translate_document
    fired = {"n": 0}

    def slow(*a, **kw):
        if fired["n"] == 0:                 # while the first re-render runs, correct again
            fired["n"] = 1
            client.patch(f"/translate/jobs/{jid}/segments/1", json={"text": "EDIT-TWO"})
        return orig(*a, **kw)
    monkeypatch.setattr(chain, "translate_document", slow)
    client.patch(f"/translate/jobs/{jid}/segments/0", json={"text": "EDIT-ONE"})
    import time
    time.sleep(0.2)
    j = _wait(client, jid)
    assert j["status"] == "done", j
    xml = zipfile.ZipFile(io.BytesIO(client.get(f"/translate/jobs/{jid}/result").data)) \
        .read("word/document.xml").decode()
    assert "EDIT-ONE" in xml and "EDIT-TWO" in xml


def test_the_output_choice_is_checked_before_translating(client):
    """QA C18: out=docx for a PDF failed only after the whole translation ran."""
    r = _upload(client, b"%PDF-1.4\n", "x.pdf", out="docx")
    assert r.status_code == 400 and "PDF" in r.json["error"]
    assert _upload(client, b"hello there", "x.txt", out="docx").status_code == 202


def test_a_picture_goes_in_and_can_come_back_as_a_picture(client):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "PNG")
    r = _upload(client, buf.getvalue(), "photo.png", out="docx")
    assert r.status_code == 400 and "PNG picture" in r.json["error"]          # a page is not a Word file
    r = _upload(client, buf.getvalue(), "photo.png", out="jpg")
    assert r.status_code == 202, r.json
    assert client.get(f"/translate/jobs/{r.json['id']}").json["job"]["fmt"] == "png"
    assert _upload(client, b"hello there", "x.txt", out="png").status_code == 202


def test_pasted_text_is_text_whatever_it_starts_with(client):
    """QA C17: text starting %PDF, <html or PK, or with a control byte, gave 500."""
    for t in ("%PDF is a format", "<html> tags are fine", "PK is my initials",
              "1\n00:00:01,000 --> 00:00:02,000\nhello"):
        code, j, out = _paste(client, text=t)
        assert code == 202 and j["status"] == "done" and out, (t, j)


def test_naming_only_the_target_never_translates_into_itself(client):
    """QA C20: tgt=en alone on an English file ran English -> English."""
    _, j, _ = _paste(client, text="Good morning", tgt="en")
    assert j["status"] == "failed" and "already in English" in j["error"]
    _, j, _ = _paste(client, text="Good morning", tgt="he")
    assert j["status"] == "done" and j["src"] == "en"


def test_a_file_that_keeps_crashing_is_set_aside(tmp_path):
    """QA S1: a job left `running` by a crash was retried for ever."""
    from assistant.features.translate import jobs
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("x.txt", b"hello there", "txt")
    store.update(jid, attempts=jobs.MAX_ATTEMPTS)

    class Cfg:
        class translate:
            soffice = "soffice"
            batch = 4
    jobs.run_job(store, jid, Pseudo(), Cfg)
    j = store.get(jid)
    assert j["status"] == "failed" and "set aside" in j["error"]


def test_a_look_is_chosen_at_upload_and_changed_without_translating_again(client, monkeypatch):
    from assistant.features.translate import jobs
    calls = []

    class Counting(Pseudo):
        def translate(self, batch, src, tgt, notes=None):
            calls.extend(batch)
            return super().translate(batch, src, tgt, notes)
    import tempfile

    from assistant.features.translate.translators import Cached
    cache = tempfile.mkdtemp() + "/c.db"
    monkeypatch.setattr(jobs, "make_translator", lambda cfg, c: Cached(Counting(), cache))
    o = client.get("/translate/options").json
    assert o["defaults"] == {"fonts": {"en": "times", "he": "david"}, "size": 1.0, "signatures": "keep",
                             "names": "keep"}
    assert {"id": "david", "label": "David"} in next(x for x in o["languages"] if x["code"] == "he")["fonts"]
    r = _upload(client, make_docx(SAMPLE), "plan.docx", fonts='{"he": "arial"}')
    jid = r.json["id"]
    assert _wait(client, jid)["style"] == {"fonts": {"he": "arial"}, "size": 1.0, "signatures": "keep",
                             "names": "keep"}

    def xml():
        z = zipfile.ZipFile(io.BytesIO(client.get(f"/translate/jobs/{jid}/result").data))
        return z.read("word/document.xml").decode()
    n = len(calls)
    assert client.patch(f"/translate/jobs/{jid}", json={"fonts": {"he": "frank"}, "size": 1.5}).status_code == 200
    assert _wait(client, jid)["style"] == {"fonts": {"he": "frank"}, "size": 1.5, "signatures": "keep",
                                           "names": "keep"}
    assert len(calls) == n and xml()
    # names in the translation's letters change the WORDS: asked again, and only then
    assert client.patch(f"/translate/jobs/{jid}", json={"names": "target"}).status_code == 200
    assert _wait(client, jid)["style"]["names"] == "target" and len(calls) > n
    assert client.patch(f"/translate/jobs/{jid}", json={"names": "latin"}).status_code == 400
    assert client.patch(f"/translate/jobs/{jid}", json={"fonts": {"he": "comic"}}).status_code == 400
    assert _upload(client, b"hello there", "x.txt", size="9").status_code == 400


def test_the_usual_choices_are_kept_on_the_main_computer_for_every_screen(client):
    """They lived in the PC window's own settings, so the phone always started
    from config.yaml. Now any screen saves them and every screen starts there."""
    first = client.get("/translate/usual").json
    assert first == {"defaults": {"fonts": {"en": "times", "he": "david"}, "size": 1.0, "signatures": "keep",
                                  "names": "keep"}, "src": None, "tgt": None, "out": "same"}
    r = client.put("/translate/usual", json={"fonts": {"he": "frank"}, "size": 1.2, "names": "target",
                                             "src": "en", "tgt": "he", "out": "pdf"})
    assert r.status_code == 200
    assert r.json == {"defaults": {"fonts": {"en": "times", "he": "frank"}, "size": 1.2, "signatures": "keep",
                                   "names": "target"}, "src": "en", "tgt": "he", "out": "pdf"}
    o = client.get("/translate/options").json
    assert o["defaults"] == r.json["defaults"] and o["usual"] == {"src": "en", "tgt": "he", "out": "pdf"}
    # one choice at a time: the others stay
    assert client.put("/translate/usual", json={"size": 1.0}).json["defaults"]["fonts"]["he"] == "frank"
    # a new document with no look given starts from the usual one
    jid = _upload(client, b"hello there", "x.txt", start="0").json["id"]
    assert client.get(f"/translate/jobs/{jid}").json["job"]["style"]["fonts"] == {"he": "frank"}
    for bad in ({"fonts": {"he": "comic"}}, {"out": "gif"}, {"src": "en", "tgt": "en"}, {"names": "latin"}):
        assert client.put("/translate/usual", json=bad).status_code == 400, bad
    assert client.get("/translate/usual").json["out"] == "pdf"


def test_the_measured_languages_are_picked_in_the_app_two_or_more(client):
    """Gil, 2026-12-22: "why only english and hebrew". The list was config.yaml's
    alone; now any screen picks from the measured ones, and every screen follows."""
    o = client.get("/translate/options").json
    assert [x["code"] for x in o["offered"]] == ["en", "he", "ar", "fr", "ru", "pt", "es", "tr"] and o["chosen"] == ["en", "he"]
    r = client.put("/translate/usual", json={"languages": ["ar", "en", "fr"]})
    assert r.status_code == 200 and set(r.json["defaults"]["fonts"]) == {"ar", "en", "fr"}
    o = client.get("/translate/options").json
    assert o["chosen"] == ["ar", "en", "fr"] and [d["tgt"] for d in o["directions"]] == ["ar", "en", "fr"]   # three: "To X", from whichever
    assert client.put("/translate/usual", json={"src": "fr", "tgt": "en"}).status_code == 200
    for bad in ({"languages": ["en"]}, {"languages": ["en", "xx"]}, {"languages": "en,he"}, {"languages": ["en", "de"]}):
        assert client.put("/translate/usual", json=bad).status_code == 400, bad
    assert client.get("/translate/options").json["chosen"] == ["ar", "en", "fr"]
    client.put("/translate/usual", json={"languages": ["en", "he"]})
    from tests.unit._ios_sources import ios_source
    phone = ios_source("TranslateView.swift")
    assert 'accessibilityIdentifier("translate-languages")' in phone and "picked.count >= 2" in phone
    assert '"languages": codes' in ios_source("TranslateAPI.swift")


def test_the_phone_names_no_language_and_no_font():
    """It had its own copy of both lists; now it shows what /translate/options says."""
    import pathlib

    from assistant.features.translate import languages, style
    folder = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Translate"
    for f in folder.glob("*.swift"):
        code = "\n".join(line.split("//")[0] for line in f.read_text().splitlines())
        for lang in languages.registry().values():
            assert lang.name not in code and f'"{lang.code}"' not in code, (f.name, lang.name)
        assert not [i for i in style.FONTS if f'"{i}"' in code], f.name
        assert "/translate/options" in code or f.name != "TranslateAPI.swift"


# ---------------------------------------------------------------- it goes on without you

class _Cfg:
    class translate:
        languages = ["en", "he"]
        soffice = "soffice"
        batch = 1


def test_a_restart_goes_on_with_what_it_interrupted(tmp_path, monkeypatch):
    """A job left running waited until somebody opened the tab again."""
    monkeypatch.setenv("MACALENDAR_TRANSLATE", str(tmp_path / "t.db"))
    from assistant.features.translate import jobs, routes
    monkeypatch.setattr(jobs, "make_translator", lambda cfg, cache: Pseudo())
    assert routes.resume_all() == 0 and not (tmp_path / "t.db").exists()     # never used: nothing made
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("x.txt", b"hello there", "txt")
    store.update(jid, status="running")                        # the process died here
    assert routes.resume_all() == 1
    t0 = time.time()
    while store.get(jid)["status"] != "done" and time.time() - t0 < 10:
        time.sleep(0.02)
    assert store.get(jid)["status"] == "done"


def test_restarts_do_not_set_aside_a_long_document_that_is_getting_on(tmp_path):
    from assistant.features.translate import jobs
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("x.txt", "\n".join(f"line number {w} here" for w in "abcdefgh").encode(), "txt")

    class Dies(Pseudo):
        def __init__(self, after):
            self.left = after

        def translate(self, batch, src, tgt, notes=None):
            self.left -= 1
            if self.left < 0:
                raise KeyboardInterrupt                        # the API restarted
            return super().translate(batch, src, tgt, notes)
    for after in (1, 2, 3, 4, 5):                             # further each time
        with pytest.raises(KeyboardInterrupt):
            jobs.run_job(store, jid, Dies(after), _Cfg)
    jobs.run_job(store, jid, Pseudo(), _Cfg)
    assert store.get(jid)["status"] == "done"


def test_deleting_a_running_translation_stops_it(tmp_path):
    from assistant.features.translate import jobs
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("x.txt", "\n".join(f"line number {w} here" for w in "abcdefgh").encode(), "txt")
    asked = []

    class Watch(Pseudo):
        def translate(self, batch, src, tgt, notes=None):
            asked.extend(batch)
            if len(asked) == 2:
                store.delete(jid)
            return super().translate(batch, src, tgt, notes)
    jobs.run_job(store, jid, Watch(), _Cfg)
    assert len(asked) == 2 and store.get(jid) is None


def test_a_pasted_text_does_not_wait_for_a_long_document(client, monkeypatch):
    import threading

    from assistant.features.translate import jobs
    gate = threading.Event()

    class Slow(Pseudo):
        def translate(self, batch, src, tgt, notes=None):
            if any("document" in s for s in batch):
                gate.wait(10)
            return super().translate(batch, src, tgt, notes)
    monkeypatch.setattr(jobs, "make_translator", lambda cfg, cache: Slow())
    doc = _upload(client, b"A long document text", "x.txt").json["id"]
    _, j, out = _paste(client, text="Good morning")
    assert j["status"] == "done" and out
    assert client.get(f"/translate/jobs/{doc}").json["job"]["status"] == "running"
    gate.set()
    assert _wait(client, doc)["status"] == "done"


# ---------------------------------------------------------------- projects

def _numbered(n: int, word: str = "Page") -> bytes:
    """A PDF whose page i says "<word> number i of the plan"."""
    fpdf = pytest.importorskip("fpdf")
    from assistant.features.translate.style import _font_path
    pdf = fpdf.FPDF(unit="pt", format=(300, 200))
    pdf.add_font("S", "", _font_path("sans", ""))
    for i in range(1, n + 1):
        pdf.add_page()
        pdf.set_font("S", "", 14)
        pdf.text(30, 60, f"{word} number {i} of the plan")
    return bytes(pdf.output())


def _draft(client, *files):
    (data, name), *rest = files
    jid = _upload(client, data, name, start="0").json["id"]
    for d, n in rest:
        r = client.post(f"/translate/jobs/{jid}/parts", data={"file": (io.BytesIO(d), n)},
                        content_type="multipart/form-data")
        assert r.status_code == 201, r.json
    return jid


def _pages(data: bytes) -> list[str]:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    return [doc[i].get_textpage().get_text_range() for i in range(len(doc))]


def test_a_draft_waits_and_only_the_chosen_pages_are_translated(client):
    jid = _draft(client, (_numbered(4), "plan.pdf"))
    time.sleep(0.3)
    assert client.get(f"/translate/jobs/{jid}").json["job"]["status"] == "draft"
    [part] = client.get(f"/translate/jobs/{jid}/parts").json["parts"]
    assert part["count"] == 4 and part["pages"] is None
    assert client.get(f"/translate/jobs/{jid}/parts/0/page/3?width=160").data[:4] == b"\x89PNG"
    assert client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 0, "pages": [0, 9]}]}).status_code == 400
    assert client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 0, "pages": []}]}).status_code == 400
    assert client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 0, "pages": [3, 1]}]}).status_code == 200
    assert client.post(f"/translate/jobs/{jid}/start", json={"src": "en", "tgt": "he"}).status_code == 202
    assert _wait(client, jid)["status"] == "done"
    out = _pages(client.get(f"/translate/jobs/{jid}/result").data)
    assert len(out) == 2 and "2" in out[0] and "4" in out[1]
    assert client.get(f"/translate/jobs/{jid}/page/1?side=source").headers["X-Pages"] == "2"


def test_documents_are_joined_in_the_order_chosen(client):
    jid = _draft(client, (_numbered(1, "First"), "a.pdf"), (_numbered(2, "Second"), "b.pdf"))
    assert client.get(f"/translate/jobs/{jid}").json["job"]["name"] == "a + 1 more"
    client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 1}, {"id": 0}]})
    client.post(f"/translate/jobs/{jid}/start", json={"src": "en", "tgt": "he"})
    assert _wait(client, jid)["status"] == "done"
    segs = [s["source"] for s in client.get(f"/translate/jobs/{jid}/segments").json["segments"]]
    assert [s.split()[0] for s in segs] == ["Second", "Second", "First"]
    assert len(_pages(client.get(f"/translate/jobs/{jid}/result").data)) == 3
    # taken out again, and translated as the one document it is
    client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 0}]})
    assert client.get(f"/translate/jobs/{jid}").json["job"]["name"] == "a.pdf"
    client.post(f"/translate/jobs/{jid}/start", json={"src": "en", "tgt": "he"})
    assert _wait(client, jid)["status"] == "done"
    assert len(_pages(client.get(f"/translate/jobs/{jid}/result").data)) == 1


def test_documents_can_come_back_each_on_its_own(client):
    jid = _draft(client, (make_docx(SAMPLE), "plan.docx"), (_numbered(3), "b.pdf"))
    client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 0}, {"id": 1, "pages": [2]}]})
    jobs = client.post(f"/translate/jobs/{jid}/start", json={"join": False, "src": "en", "tgt": "he"}).json["jobs"]
    assert [j["name"] for j in jobs] == ["plan.docx", "b.pdf"]
    done = [_wait(client, j["id"]) for j in jobs]
    assert [j["result_ext"] for j in done] == ["docx", "pdf"]               # Word stays Word
    assert len(_pages(client.get(f"/translate/jobs/{jobs[1]['id']}/result").data)) == 1


def _shown(client, jid: str, side: str = "source") -> tuple[int, bytes]:
    r = client.get(f"/translate/jobs/{jid}/page/0?side={side}&width=200")
    return int(r.headers["X-Pages"]), r.data


def test_the_original_shown_is_the_document_that_was_translated(client):
    """The first document was moved down and each translated on its own: the
    first project showed the OTHER document as its original."""
    jid = _draft(client, (_numbered(3, "First"), "a.pdf"), (_numbered(1, "Second"), "b.pdf"))
    alone = _draft(client, (_numbered(1, "Second"), "b.pdf"))
    client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 1}, {"id": 0}]})
    jobs = client.post(f"/translate/jobs/{jid}/start", json={"src": "en", "tgt": "he", "join": False}).json["jobs"]
    assert _shown(client, jobs[0]["id"]) == _shown(client, alone) and _shown(client, jobs[0]["id"])[0] == 1
    for j in jobs:
        _wait(client, j["id"])
    assert _shown(client, jobs[0]["id"])[0] == 1 and _shown(client, jobs[1]["id"])[0] == 3


def test_a_finished_translation_can_come_back_as_another_kind_of_file(client):
    jid = _upload(client, _numbered(2), "a.pdf", src="en", tgt="he").json["id"]
    _wait(client, jid)
    was = client.get(f"/translate/jobs/{jid}/result").data
    assert client.patch(f"/translate/jobs/{jid}", json={"out": "docx"}).status_code == 400       # not from a PDF
    r = client.patch(f"/translate/jobs/{jid}", json={"out": "txt"})
    assert r.status_code == 200 and r.json["job"]["result_ext"]                            # the old one is still there
    _wait(client, jid)
    now = client.get(f"/translate/jobs/{jid}/result").data
    assert was.startswith(b"%PDF") and not now.startswith(b"%PDF")


def test_a_scan_is_never_called_translated(client):
    """A nine-page scan came back unchanged, marked done."""
    import pikepdf
    pdf = pikepdf.new()
    pdf.add_blank_page()
    buf = io.BytesIO()
    pdf.save(buf)
    j = _wait(client, _upload(client, buf.getvalue(), "scan.pdf").json["id"])
    assert j["status"] == "failed" and "Nothing was translated" in j["error"]


def test_documents_are_not_changed_under_a_running_translation(client, monkeypatch):
    from assistant.features.translate import routes
    monkeypatch.setattr(routes, "_worker", lambda store: type("W", (), {"poke": lambda s: None})())
    jid = _upload(client, _numbered(2), "plan.pdf").json["id"]              # queued, and nobody takes it
    for r in (client.patch(f"/translate/jobs/{jid}", json={"parts": [{"id": 0}]}),
              client.post(f"/translate/jobs/{jid}/start", json={}),
              client.post(f"/translate/jobs/{jid}/parts", data={"file": (io.BytesIO(b"hello there"), "x.txt")},
                          content_type="multipart/form-data")):
        assert r.status_code == 400 and "being translated" in r.json["error"]


def test_a_joined_form_can_still_be_filled_in(tmp_path):
    import io

    import pikepdf

    from assistant.features.translate import projects
    from assistant.features.translate.store import JobStore
    pdf = pikepdf.open(io.BytesIO(_numbered(2)))
    box = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget, FT=pikepdf.Name.Tx,
        T=pikepdf.String("full_name"), Rect=[10, 10, 100, 30]))
    pdf.pages[0].Annots = pikepdf.Array([box])
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=[box])
    buf = io.BytesIO()
    pdf.save(buf)
    store = JobStore(tmp_path / "t.db")
    jid = store.create("form.pdf", buf.getvalue(), "pdf", "same", "en", "he", status="draft")
    projects.add(store, jid, "more.pdf", _numbered(1), "pdf")
    data, _ = projects.assemble(store, jid, "soffice")
    made = pikepdf.open(io.BytesIO(data))
    assert [str(f.T) for f in made.Root.AcroForm.Fields] == ["full_name"]


def test_a_date_or_a_sum_left_in_english_is_written_in_hebrew():
    from assistant.features.translate import languages
    from assistant.features.translate.languages.dates import settle
    he, en = languages.get("he"), languages.get("en")
    for left, right in (("נחתם ב-3 June 2024 בין", "נחתם ב-3 ביוני 2024 בין"),
                        ("ל-December 31, 1974--", "ל-31 בדצמבר 1974--"),
                        ("עדכון June 2025", "עדכון יוני 2025"),
                        ("4,200 NIS לחודש", '4,200 ש"ח לחודש'),
                        ("סך NIS 4,200.50.", 'סך 4,200.50 ש"ח.')):
        assert settle(left, en, he) == right
    for same in ("גברת May הגיעה", "November 1–3, 1973", "ארגון NIS"):     # a name, a range, another NIS
        assert settle(same, en, he) == same
    assert settle("signed on 3 June 2024", he, en) == "signed on 3 June 2024"


def test_a_failed_translation_can_be_tried_again_as_it_was(client):
    """The Try again button: a job that failed (the model went away mid-run)
    goes back in the queue with its own direction and look, and only a failed
    one can."""
    from assistant.features.translate.routes import store_path
    from assistant.features.translate.store import JobStore
    jid = _upload(client, make_docx(SAMPLE), "plan.docx").json["id"]
    assert _wait(client, jid)["status"] == "done"
    assert client.post(f"/translate/jobs/{jid}/retry").status_code == 409     # not failed
    JobStore(store_path()).update(jid, status="failed", error="Translation failed: ConnectionError")
    r = client.post(f"/translate/jobs/{jid}/retry")
    assert r.status_code == 202 and r.json["job"]["error"] == ""
    j = _wait(client, jid)
    assert (j["status"], j["src"], j["tgt"]) == ("done", "en", "he")
    assert client.post("/translate/jobs/nope/retry").status_code == 404


def test_a_translation_waits_while_the_pause_file_is_there(tmp_path, monkeypatch):
    """The GPU watchdog's file: between two passages the job waits, says so,
    and goes on by itself when the file goes. Deleting it ends the wait."""
    import threading
    from types import SimpleNamespace

    from assistant.calendar_ui.translate_trail import bar_text
    from assistant.features.translate import jobs
    monkeypatch.setattr(jobs, "PAUSE_POLL", 0.02)
    store = jobs.JobStore(tmp_path / "t.db")
    jid = store.create("a.txt", b"hello", "txt")
    flag = tmp_path / "PAUSED"
    cfg = SimpleNamespace(translate=SimpleNamespace(pause_file=str(flag)))
    jobs.hold(store, jid, cfg)                                   # no file: straight on
    flag.write_text("hot")
    t = threading.Thread(target=jobs.hold, args=(store, jid, cfg))
    t.start()
    for _ in range(200):
        if jobs.PAUSED in store.get(jid)["notes"]:
            break
        time.sleep(0.01)
    j = store.get(jid)
    assert t.is_alive() and bar_text(dict(j, status="running")).startswith("Paused")
    flag.unlink()
    t.join(2)
    assert not t.is_alive() and jobs.PAUSED not in store.get(jid)["notes"]
    flag.write_text("hot")                                        # deleted while it waits
    ended = []

    def wait():
        try:
            jobs.hold(store, jid, cfg)
        except jobs._Deleted:
            ended.append("deleted")
    t = threading.Thread(target=wait)
    t.start()
    time.sleep(0.05)
    store.delete(jid)
    t.join(2)
    assert not t.is_alive() and ended == ["deleted"]
    jobs.hold(store, jid, SimpleNamespace(translate=SimpleNamespace(pause_file="")))   # off: never waits


def test_a_hebrew_prefix_hyphen_does_not_follow_the_word_into_english():
    """"ה<1>-Agile</1>" came back "in the <1>-Agile</1> world", and a comma
    closing a span got the model's own after it: "<1>Roadmap, </1>, prioritizing"."""
    from assistant.features.translate.markup import tidy
    assert tidy("מבוא לניהול מוצר בעולם ה<1>-Agile</1>", "Introduction to product management in the <1>-Agile</1> world", "he") \
        == "Introduction to product management in the <1>Agile</1> world"
    assert tidy("תכנון ו-MVP", "Planning and -MVP", "he") == "Planning and MVP"
    assert tidy("תכנון ו-MVP", "תכנון ו-MVP", "he") == "תכנון ו-MVP"           # in Hebrew it stays
    assert tidy("a well-known -flag", "well-known -flag", "en") == "well-known -flag"   # no Hebrew prefix: untouched
    assert tidy("בניית תוכנית ו<1>-Roadmap, </1>תיעדוף", "Building a plan and <1>-Roadmap, </1>, prioritizing", "he") \
        == "Building a plan and <1>Roadmap, </1> prioritizing"
    assert tidy("a, <1>b, </1>, c", "a, <1>b, </1>, c") == "a, <1>b, </1>, c"   # the source doubles it: kept


def _english_pdf() -> bytes:
    fpdf = pytest.importorskip("fpdf")
    from assistant.features.translate.style import _font_path
    if not _font_path("sans", ""):
        pytest.skip("no Liberation fonts on this machine")
    d = fpdf.FPDF(unit="pt", format=(420, 300))
    d.add_page()
    d.add_font("S", fname=_font_path("sans", ""))
    d.set_font("S", size=12)
    d.text(40, 60, "The office is open every morning.")
    d.text(40, 120, "Please bring the signed form with you.")
    return bytes(d.output())


def test_a_sentence_is_moved_on_the_page_and_stays_moved(client):
    jid = _upload(client, _english_pdf(), "note.pdf", tgt="he").json["id"]
    assert _wait(client, jid)["status"] == "done"
    r = client.get(f"/translate/jobs/{jid}/segments").json
    assert r["placeable"] and [s["place"] for s in r["segments"]] == ["", ""]
    assert client.patch(f"/translate/jobs/{jid}/segments/0", json={"place": "middle"}).status_code == 400
    r = client.patch(f"/translate/jobs/{jid}/segments/0", json={"place": "centre"})
    assert r.status_code == 200 and r.json["job"]["status"] in ("queued", "running", "done")    # the worker may have it already
    assert _wait(client, jid)["status"] == "done"
    segs = client.get(f"/translate/jobs/{jid}/segments").json["segments"]
    assert [s["place"] for s in segs] == ["C", ""]                 # kept through the rebuild
    client.patch(f"/translate/jobs/{jid}/segments/0", json={"place": "auto"})
    _wait(client, jid)
    assert client.get(f"/translate/jobs/{jid}/segments").json["segments"][0]["place"] == ""


def test_a_word_file_keeps_its_own_layout_so_nothing_is_moved(client):
    jid = _upload(client, make_docx(SAMPLE), "plan.docx").json["id"]
    _wait(client, jid)
    assert client.get(f"/translate/jobs/{jid}/segments").json["placeable"] is False


def test_the_phone_bar_names_the_step_running():
    """"Translating…" said nothing while one step ran for minutes (Gil,
    2026-12-17): the phone reads the job's steps and says which one runs,
    and during the translation itself how many passages are done."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Translate"
    api = (root / "TranslateAPI.swift").read_text()
    view = (root / "TranslateView.swift").read_text()
    assert "let steps: [TranslateStep]?" in api            # optional: an older saved answer still decodes
    assert 'steps?.first(where: { $0.state == "running" })' in api
    assert '"Translating – \\(job.stage)"' in view


def test_the_phone_page_zooms_inside_its_box():
    """Gil, 2026-12-20: enlarge the original or the translation on the phone
    "without changing or affecting the rest of the tab". The page is a
    UIScrollView zoom held to the fitted page's aspect ratio, so the box keeps
    its size, and a new page or side starts at the whole page again."""
    import pathlib
    view = (pathlib.Path(__file__).resolve().parents[2]
            / "MACalendar-iOS/MACalendar-iOS/Features/Translate/TranslateView.swift").read_text()
    assert "ZoomablePage(image: image)" in view
    assert ".aspectRatio(image.size, contentMode: .fit)" in view   # the box is the page, zoomed or not
    assert "func viewForZooming(in scrollView: UIScrollView)" in view
    assert "numberOfTapsRequired = 2" in view                      # double-tap in and back out
    assert "scroll.setZoomScale(1, animated: false)" in view       # next page starts whole


def test_a_file_from_the_first_version_gets_the_columns_added_since(tmp_path):
    """Opened by today's code, then once more: its translation is still there and can be corrected."""
    import sqlite3

    from assistant.features.translate.store import JobStore
    path = tmp_path / "t.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE jobs (id TEXT PRIMARY KEY, created REAL, name TEXT, fmt TEXT, out_fmt TEXT, src TEXT, tgt TEXT,
                status TEXT, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0, error TEXT DEFAULT '', flagged TEXT DEFAULT '[]',
                notes TEXT DEFAULT '[]', engine TEXT DEFAULT '', result_ext TEXT DEFAULT '', updated REAL);
            CREATE TABLE segments (job TEXT, i INTEGER, source TEXT, target TEXT, problems TEXT DEFAULT '',
                edited INTEGER DEFAULT 0, PRIMARY KEY (job, i));
            INSERT INTO jobs (id, created, name, fmt, out_fmt, status) VALUES ('0123456789ab', 1, 'a.txt', 'txt', 'same', 'done');
            INSERT INTO segments (job, i, source, target) VALUES ('0123456789ab', 0, 'one', 'uno');
        """)
    JobStore(path)
    store = JobStore(path)
    job = store.list()[0]
    assert (job["parts"], job["meant"], job["edits"], job["kind"]) == ([], {}, 0, "file")
    store.edit_segment(job["id"], 0, "un")
    store.place_segment(job["id"], 0, "C")
    after = store.get(job["id"])
    assert (after["status"], after["edits"]) == ("queued", 2)
    assert store.overrides(job["id"]) == {"one": "un"} and store.places(job["id"]) == {"one": "C"}


def test_what_a_check_found_is_served_in_words(client, monkeypatch):
    """The phone printed the check's own name ("numbers"). Every check there is has its words."""
    import inspect
    import re

    from assistant.features.translate import checks
    codes = set(re.findall(r'(?:out\.append\(|return \[)"(\w+)"', inspect.getsource(checks.problems)))
    assert codes and codes == set(checks.WORDS)
    jid = _upload(client, make_docx(SAMPLE), "plan.docx").json["id"]
    _wait(client, jid)
    segs = client.get(f"/translate/jobs/{jid}/segments").json["segments"]
    assert segs and all(s["check"] == checks.in_words(s["problems"]) for s in segs)
