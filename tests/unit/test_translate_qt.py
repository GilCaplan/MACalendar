"""The Translate panel, driven by real clicks against a stand-in client (no
network, no model). Invented documents and text."""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QImage  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

from assistant.calendar_ui.translate_view import TranslateView  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _png() -> bytes:
    from PyQt6.QtCore import QBuffer, QIODevice
    img = QImage(40, 56, QImage.Format.Format_RGB32)
    img.fill(QColor("#ffffff"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


class FakeClient:
    def __init__(self):
        self.calls = []
        self.job = {"id": "j1", "name": "plan.docx", "status": "done", "done": 2, "total": 2,
                    "src": "en", "tgt": "he", "fmt": "docx", "result_ext": "docx", "flagged": [], "notes": [],
                    "error": "", "updated": 1.0,
                    "style": {"fonts": {"en": "times", "he": "david"}, "size": 1.0, "signatures": "keep", "names": "keep"}}
        self.segs = [{"i": 0, "source": "Weekly plan", "target": "תוכנית שבועית",
                      "problems": [], "edited": False},
                     {"i": 1, "source": "See you at 10", "target": "נתראה ב-10",
                      "problems": ["marks"], "edited": False}]

    def options(self):
        from assistant.features.translate import languages
        from tests.unit.test_translate_languages import settings
        u = getattr(self, "usual", {})
        got = languages.options(settings(*self.offered), u.get("languages"))
        d = got["defaults"]
        return {**got, "defaults": {**d, **{k: u[k] for k in ("size", "signatures", "names") if k in u},
                                    "fonts": {**d["fonts"], **u.get("fonts", {})}},
                "usual": {"src": u.get("src"), "tgt": u.get("tgt"), "out": "same"}}

    def set_usual(self, values):
        """The main computer keeps the usual choices (PUT /translate/usual)."""
        self.calls.append(("usual", values))
        u = getattr(self, "usual", {})
        self.usual = {**u, **values, "fonts": {**u.get("fonts", {}), **values.get("fonts", {})}}
        for k in ("src", "tgt"):
            if self.usual.get(k) == "auto":
                self.usual[k] = None
        return self.usual

    offered = ("en", "he")

    def jobs(self):
        self.calls.append(("jobs",))
        return [self.job]

    docs = ()                                                  # a draft's documents

    def _draft(self, **more):
        self.job = dict(self.job, updated=self.job["updated"] + 1, parts=[
            {k: d[k] for k in ("id", "name", "pages")} for d in self.docs], **more)
        return self.job

    def upload(self, path, look=None):
        self.calls.append(("upload", os.path.basename(path)))
        self.docs = [{"id": 0, "name": os.path.basename(path), "fmt": path.rsplit(".", 1)[1],
                      "pages": None, "count": 3, "error": ""}]
        return self._draft(status="draft", name=os.path.basename(path))

    def add_part(self, jid, path):
        if path.endswith(".bin"):
            raise RuntimeError("This kind of file cannot be translated yet.")
        self.calls.append(("add", os.path.basename(path)))
        self.docs = [*self.docs, {"id": len(self.docs), "name": os.path.basename(path), "fmt": "docx",
                                  "pages": None, "count": 2, "error": ""}]
        return self._draft()

    def parts(self, jid):
        return [dict(d) for d in self.docs]

    def arrange(self, jid, parts):
        self.calls.append(("arrange", parts))
        by = {d["id"]: d for d in self.docs}
        self.docs = [{**by[p["id"]], **p} for p in parts]
        return self._draft(status="draft")

    def part_page(self, jid, part, n, width=160):
        return _png()

    def start(self, jid, src, tgt, out, look, join=True):
        self.calls.append(("start", src, tgt, out, join))
        self.look = look
        return [self._draft(status="done", out_fmt=out, style=look)]

    def restyle(self, jid, look):
        self.calls.append(("restyle", jid, look))
        self.job = dict(self.job, style={k: v for k, v in look.items() if k != "out"}, out_fmt=look["out"], updated=2.0)
        return self.job

    def segments(self, jid):
        return self.segs

    def page(self, jid, n, side, width=700):
        self.calls.append(("page", side, n))
        return _png(), 2

    def edit(self, jid, i, text):
        self.calls.append(("edit", i, text))
        return self.job

    def place(self, jid, i, place):
        self.calls.append(("place", i, place))
        return self.job

    def set_meaning(self, jid, short, meaning):
        self.calls.append(("mean", short, meaning))
        self.job = dict(self.job, updated=self.job["updated"] + 1, status="running", terms=[
            {**t, "meaning": meaning, "why": "you", "options": [t["meaning"]]} for t in self.job["terms"]])
        return self.job

    def text(self, text, src, tgt):
        self.calls.append(("text", text, src, tgt))
        self.pasted = {"job": {"status": "running", "error": "", "src": "en", "tgt": "he", "flagged": []},
                       "text": text, "translation": ""}
        return self.pasted

    pasted = {"job": None, "text": "", "translation": ""}

    def latest_text(self):
        if self.pasted["job"]:                                # done by the next look
            self.pasted = {**self.pasted, "job": {**self.pasted["job"], "status": "done"},
                           "translation": "בוקר טוב"}
        return self.pasted

    def result(self, jid):
        return b"PK..."

    def delete(self, jid):
        self.calls.append(("delete", jid))
        return {"ok": True}


def _settle(qapp, until, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        qapp.processEvents()
        if until():
            return
        time.sleep(0.01)
    raise AssertionError("panel never got there")


def _translate(qapp, v):
    _settle(qapp, lambda: v.draft.isVisible() and v.draft.cards and v.draft.go.isEnabled())
    QTest.mouseClick(v.draft.go, Qt.MouseButton.LeftButton)


def _open(fake):
    v = TranslateView(client=fake)
    v.resize(1200, 800)
    v.show()
    return v


def _click_page(card, i):
    at = card.pages.visualItemRect(card.pages.item(i)).center()
    QTest.mouseClick(card.pages.viewport(), Qt.MouseButton.LeftButton, pos=at)


def test_documents_wait_with_their_pages_until_translate_is_pressed(qapp, tmp_path):
    """Gil dropped a document, saw no button and nothing happen."""
    fake = FakeClient()
    v = _open(fake)
    v.drop.dropped.emit([str(tmp_path / n) for n in ("a.pdf", "b.docx", "c.bin")])
    _settle(qapp, lambda: len(v.draft.cards) == 2)
    assert not any(c[0] == "start" for c in fake.calls) and v.draft.go.isVisible()
    assert "Nothing is translated yet" in v.draft.hint.text()
    assert "c.bin: This kind of file" in v.status.text()       # the refused one is named, the rest are in
    first = v.draft.cards[0]
    _click_page(first, 1)                                      # take page 2 out
    _settle(qapp, lambda: ("arrange", [{"id": 0, "pages": [0, 2]}, {"id": 1, "pages": None}]) in fake.calls)
    assert first.ranges.text() == "1, 3" and first.count.text() == "2 of 3 pages"
    _click_page(first, 1)                                      # and back
    assert first.choice()["pages"] is None
    first.ranges.setFocus()
    first.ranges.selectAll()
    QTest.keyClicks(first.ranges, "2-3")
    QTest.keyClick(first.ranges, Qt.Key.Key_Return)
    assert first.choice()["pages"] == [1, 2]
    _settle(qapp, lambda: any(c == ("arrange", [{"id": 0, "pages": [1, 2]}, {"id": 1, "pages": None}])
                              for c in fake.calls))
    _settle(qapp, lambda: v.draft.cards and v.draft.cards[0].choice()["pages"] == [1, 2])
    QTest.mouseClick(v.draft.cards[0].down, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: [c.part["id"] for c in v.draft.cards] == [1, 0])
    QTest.mouseClick(v.draft.apart, Qt.MouseButton.LeftButton)
    QTest.mouseClick(v.draft.go, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("start", None, None, "same", False) in fake.calls)
    _settle(qapp, lambda: v.save_btn.isVisible() and v.pages_btn.isEnabled())
    QTest.mouseClick(v.pages_btn, Qt.MouseButton.LeftButton)   # a finished one can be changed
    _settle(qapp, lambda: v.draft.isVisible() and len(v.draft.cards) == 2)
    QTest.mouseClick(v.draft.cards[1].take_out, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: len(v.draft.cards) == 1 and not v.draft.joined.isVisible())


def test_pages_typed_wrong_go_back_to_what_they_were():
    from assistant.calendar_ui.translate_pages import page_ranges, read_ranges
    assert read_ranges("1-3, 6", 8) == [0, 1, 2, 5] and page_ranges([0, 1, 2, 5]) == "1-3, 6"
    for bad in ("", "0", "9", "3-1", "x", "1-", "-2"):
        assert read_ranges(bad, 8) is None, bad


def test_zooming_moves_both_pages_together_and_asks_for_a_sharper_one(qapp):
    fake = FakeClient()
    wide = []
    page = fake.page

    def asked(jid, n, side, width=700):
        wide.append(width)
        return page(jid, n, side, width)
    fake.page = asked
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.src_img._pm is not None and v.dst_img._pm is not None)
    fitted = v.src_img.pixmap().width()
    before = max(wide)
    for _ in range(4):
        QTest.mouseClick(v.zoom_in, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: max(wide) > before)
    assert v.zoom_label.text() == "300%" and abs(v.src_img.pixmap().width() - 3 * fitted) < 6
    bar = v.src_img.area.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    other = v.dst_img.area.verticalScrollBar()
    assert abs(other.value() / other.maximum() - 1) < 0.02     # the other page follows
    QTest.mouseDClick(v.dst_img.area.viewport(), Qt.MouseButton.LeftButton)
    assert v.zoom_label.text() == "Fit" and abs(v.src_img.pixmap().width() - fitted) < 3
    qapp.processEvents()
    at = v.dst_img.area.viewport().rect().center() + QPoint(20, -60)
    (x, y), _ = v.dst_img.under(at)
    QTest.mouseDClick(v.dst_img.area.viewport(), Qt.MouseButton.LeftButton, pos=at)
    (x2, y2), _ = v.dst_img.under(at)
    assert abs(x - x2) < 0.02 and abs(y - y2) < 0.02           # what was clicked stays under the pointer


def test_text_mode_translates_and_lays_hebrew_out_right_to_left(qapp):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    QTest.mouseClick(v.mode_text, Qt.MouseButton.LeftButton)
    assert v.stack.currentIndex() == 1 and v.mode_text.isChecked() and not v.mode_doc.isChecked()
    v.direction.setCurrentIndex(1)                            # English → Hebrew
    QTest.keyClicks(v.text_in, "Good morning")
    QTest.mouseClick(v.text_go, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: v.text_out.toPlainText() == "בוקר טוב")
    assert ("text", "Good morning", "en", "he") in fake.calls
    assert v.text_out.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert v.text_out.document().defaultTextOption().alignment() & Qt.AlignmentFlag.AlignRight
    assert v.text_in.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert not v.output.isVisible()                           # output format is for documents
    QTest.mouseClick(v.text_swap, Qt.MouseButton.LeftButton)   # translate it back
    assert v.text_in.toPlainText() == "בוקר טוב" and v.direction.currentIndex() == 2
    assert v.text_in.layoutDirection() == Qt.LayoutDirection.RightToLeft


def test_a_job_shows_both_pages_and_its_sentences(qapp, tmp_path):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    v.output.setCurrentIndex(1)                               # PDF
    doc = tmp_path / "plan.docx"
    doc.write_bytes(b"PK")
    v.drop.dropped.emit([str(doc)])                           # what a drop delivers
    _translate(qapp, v)
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert ("start", None, None, "pdf", True) in fake.calls
    _settle(qapp, lambda: v.src_img.pixmap() is not None and not v.src_img.pixmap().isNull()
            and v.dst_img.pixmap() is not None and not v.dst_img.pixmap().isNull())
    assert v.page_label.text() == "Page 1 of 2"
    assert v.save_btn.isEnabled() and not v.prev_btn.isEnabled() and v.next_btn.isEnabled()
    he = v.table.item(0, 1)
    assert he.text() == "תוכנית שבועית"
    from PyQt6.QtWidgets import QStyleOptionViewItem
    opt = QStyleOptionViewItem()
    v.table.itemDelegate().initStyleOption(opt, v.table.model().index(0, 1))
    assert opt.direction == Qt.LayoutDirection.RightToLeft      # the full stop lands on the right
    v.table.itemDelegate().initStyleOption(opt, v.table.model().index(0, 0))
    assert opt.direction == Qt.LayoutDirection.LeftToRight
    assert "Did not pass a check" in v.table.item(1, 1).toolTip()
    QTest.mouseClick(v.next_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("page", "result", 1) in fake.calls)
    _settle(qapp, lambda: v.page_label.text() == "Page 2 of 2")


def test_correcting_a_sentence_sends_it(qapp, tmp_path):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    cell = v.table.visualItemRect(v.table.item(1, 1)).center()
    QTest.mouseClick(v.table.viewport(), Qt.MouseButton.LeftButton, pos=cell)
    QTest.mouseDClick(v.table.viewport(), Qt.MouseButton.LeftButton, pos=cell)
    box = v.table.viewport().findChild(QPlainTextEdit, "translateCell")
    assert box is not None and box.height() >= 3 * box.fontMetrics().lineSpacing()       # room for the whole sentence
    QTest.keyClicks(box, "See you at ten")
    QTest.keyClick(box, Qt.Key.Key_Return)
    _settle(qapp, lambda: ("edit", 1, "See you at ten") in fake.calls)


def test_choosing_the_pages_again_keeps_the_translation_until_translate(qapp):
    """One click on Change pages threw a finished translation away."""
    fake = FakeClient()
    fake.docs = [{"id": 0, "name": "a.pdf", "fmt": "pdf", "pages": None, "count": 3, "error": ""},
                 {"id": 1, "name": "b.pdf", "fmt": "pdf", "pages": None, "count": 2, "error": ""}]
    fake._draft()
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.pages_btn.isVisible() and v.pages_btn.isEnabled())
    QTest.mouseClick(v.pages_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: len(v.draft.cards) == 2 and v.draft.isVisible())
    QTest.mouseClick(v.draft.cards[0].down, Qt.MouseButton.LeftButton)
    assert [c.part["id"] for c in v.draft.cards] == [1, 0]
    assert not any(c[0] == "arrange" for c in fake.calls) and fake.job["status"] == "done"
    QTest.mouseClick(v.draft.back_btn, Qt.MouseButton.LeftButton)
    assert v.detail.currentIndex() == 1 and v.save_btn.isEnabled()
    QTest.mouseClick(v.pages_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: len(v.draft.cards) == 2 and v.draft.go.isEnabled())
    _click_page(v.draft.cards[0], 0)
    QTest.mouseClick(v.draft.go, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: any(c[0] == "start" for c in fake.calls))
    assert ("arrange", [{"id": 0, "pages": [1, 2]}, {"id": 1, "pages": None}]) in fake.calls


def test_only_what_a_file_can_come_back_as_is_offered(qapp, tmp_path):
    """Word was offered for a PDF, and Translate then did nothing."""
    fake = FakeClient()
    v = _open(fake)
    _settle(qapp, lambda: v.job_list.count() == 1)       # the first list is in: late, it redrew the new project
    v.output.setCurrentIndex(v.output.findData("docx"))
    v.drop.dropped.emit([str(tmp_path / "a.pdf")])
    _settle(qapp, lambda: len(v.draft.cards) == 1)
    assert [v.output.itemData(i) for i in range(v.output.count())] == ["same", "txt", "png", "jpg"]
    assert "cannot come back as Word" in v.status.text()


def test_a_finished_upload_does_not_wipe_what_the_new_project_said(qapp, tmp_path):
    """CI, 2026-12-19: the poll drew the new project first and said it
    cannot come back as Word; the upload finishing then cleared the line."""
    fake = FakeClient()
    v = _open(fake)
    v._adding = "Adding 1 document…"
    v._say("This cannot come back as Word; it comes back in its own format unless you choose another.")
    v._uploaded((None, [], 0), None)
    assert "cannot come back as Word" in v.status.text()
    v._say(v._adding)
    v._uploaded((None, [], 0), None)
    assert v.status.text() != v._adding                 # "Adding…" itself is cleared


def test_a_picture_can_come_back_as_a_page_text_or_another_picture(qapp, tmp_path):
    fake = FakeClient()
    v = _open(fake)
    v.drop.dropped.emit([str(tmp_path / "photo.png")])
    _settle(qapp, lambda: len(v.draft.cards) == 1)
    assert [v.output.itemData(i) for i in range(v.output.count())] == ["same", "pdf", "txt", "jpg"]


def test_a_finished_file_stays_while_it_is_made_again(qapp):
    fake = FakeClient()
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.dst_img._pm is not None and v.table.rowCount() == 2)
    fake.job = dict(fake.job, status="queued")
    v.reload()
    _settle(qapp, lambda: "the new one is being made" in v.status.text())
    assert v.save_btn.isEnabled() and v.dst_img._pm is not None and v.table.rowCount() == 2
    v._say("Saved it.")                                        # news is not wiped by the next look at the jobs
    v._jobs_done([fake.job], None)
    assert v.status.text() == "Saved it."


def test_the_longer_side_decides_how_many_pages_there_are(qapp):
    """A one-page Word file came back as a two-page PDF whose second page could
    not be reached."""
    fake = FakeClient()
    fake.page = lambda jid, n, side, width=700: (_png(), 1 if side == "source" else 2)
    v = _open(fake)
    assert not v.next_btn.isEnabled() and not v.prev_btn.isEnabled()      # no page is there yet
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.next_btn.isEnabled())
    assert v.page_label.text() == "Page 1 of 2"


def test_switching_to_another_job_never_leaves_its_sentences_editable(qapp):
    """QA C21: after picking a failed job, the previous job's sentences stayed
    on screen and an edit there was sent to the NEW job with the old index."""
    fake = FakeClient()
    failed = dict(fake.job, id="j2", name="broken.pdf", status="failed", error="It failed.")
    fake.jobs = lambda: [fake.job, failed]
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    v.job_list.setCurrentRow(1)                                # pick the failed job
    _settle(qapp, lambda: v.table.rowCount() == 0)
    assert "It failed." in v.dst_img.image.text()
    assert not any(c[0] == "edit" for c in fake.calls)


def test_fonts_and_size_go_with_the_file_and_can_be_changed_after(qapp, tmp_path):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1100, 700)
    v.show()
    QTest.mouseClick(v.options_btn, Qt.MouseButton.LeftButton)     # the file's look folds away until asked for
    assert v._look() == {"fonts": {"en": "times", "he": "david"}, "size": 1.0, "signatures": "keep",
                         "names": "keep"}                                                    # the defaults
    doc = tmp_path / "plan.docx"
    doc.write_bytes(b"PK")
    v.drop.dropped.emit([str(doc)])
    _translate(qapp, v)
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert fake.look == v._look() and not v.look_btn.isVisible()
    v.font_boxes["he"].setCurrentIndex(v.font_boxes["he"].findData("arial"))
    v.size.setCurrentIndex(v.size.findData(1.25))
    assert v.look_btn.isVisible()                             # the document on show has another look
    QTest.mouseClick(v.look_btn, Qt.MouseButton.LeftButton)
    look = {"fonts": {"en": "times", "he": "arial"}, "size": 1.25, "signatures": "keep", "names": "keep",
            "out": "same"}
    _settle(qapp, lambda: ("restyle", "j1", look) in fake.calls)
    _settle(qapp, lambda: not v.look_btn.isVisible())
    v.signatures.setCurrentIndex(v.signatures.findData("remove"))
    assert v.look_btn.isVisible()                             # so is taking its signatures out
    QTest.mouseClick(v.look_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("restyle", "j1", {**look, "signatures": "remove"}) in fake.calls)
    _settle(qapp, lambda: not v.look_btn.isVisible())
    names = v.names.findData("target")                        # names in the translation's letters
    assert names >= 0 and v.names.isVisible()
    v.names.setCurrentIndex(names)
    assert v.look_btn.isVisible()
    QTest.mouseClick(v.look_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("restyle", "j1", {**look, "signatures": "remove", "names": "target"}) in fake.calls)
    _settle(qapp, lambda: not v.look_btn.isVisible())
    v.names.setCurrentIndex(0)
    again = _open(fake)                                       # remembered, by the main computer
    again.reload()
    _settle(qapp, lambda: again._look()["fonts"]["he"] == "arial")
    again.close()
    v.font_boxes["he"].setCurrentIndex(0)
    v.size.setCurrentIndex(v.size.findData(1.0))
    v.signatures.setCurrentIndex(0)
    QTest.mouseClick(v.mode_text, Qt.MouseButton.LeftButton)
    assert not v.look.isVisible()                             # a pasted text has no font


def test_a_text_sent_before_the_window_closed_is_there_when_it_opens(qapp):
    fake = FakeClient()
    fake.text("Good morning", None, None)                      # sent, then the window was closed
    v = TranslateView(client=fake)
    v.show()
    _settle(qapp, lambda: v.text_out.toPlainText() == "בוקר טוב")
    assert v.text_in.toPlainText() == "Good morning" and v.text_go.isEnabled()


def test_what_an_abbreviation_stands_for_is_shown_and_can_be_changed(qapp):
    fake = FakeClient()
    fake.job["terms"] = [{"short": "PM", "meaning": "prime minister", "gloss": "", "why": "list", "count": 2,
                          "told": True, "options": ["project manager"]}]
    v = _open(fake)
    _settle(qapp, lambda: v.job_list.count() == 1)
    v.job_list.setCurrentRow(0)
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert v.list_btns[1].isVisible() and v.list_btns[1].text() == "Abbreviations (1)"
    QTest.mouseClick(v.list_btns[1], Qt.MouseButton.LeftButton)
    t = v.terms_table
    assert t.isVisible() and not v.table.isVisible()
    assert [t.item(0, k).text() for k in range(3)] == ["PM", "prime minister", "from the word lists"]
    QTest.mouseClick(t.viewport(), Qt.MouseButton.LeftButton, pos=t.visualItemRect(t.item(0, 1)).center())
    offered = {a.text(): a for a in v._menu.actions() if a.text()}
    assert list(offered) == ["prime minister", "project manager", "Something else…", "Leave it to the translator"]
    assert offered["prime minister"].isChecked()
    offered["project manager"].trigger()
    v._menu.close()
    _settle(qapp, lambda: t.item(0, 1).text() == "project manager")
    assert ("mean", "PM", "project manager") in fake.calls and t.item(0, 2).text() == "your choice"
    v.close()


def test_a_document_without_abbreviations_shows_only_its_sentences(qapp):
    v = _open(FakeClient())
    _settle(qapp, lambda: v.job_list.count() == 1)
    v.job_list.setCurrentRow(0)
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert not v.list_btns[1].isVisible() and v.table.isVisible()
    v.close()


def test_the_fonts_menu_lists_each_language_the_translation_first(qapp):
    from PyQt6.QtCore import QTimer
    fake = FakeClient()
    v = _open(fake)
    v.direction.setCurrentIndex(2)                            # Hebrew -> English
    QTest.mouseClick(v.options_btn, Qt.MouseButton.LeftButton)     # the file's look folds away until asked for
    assert v.fonts_btn.text().startswith("Fonts: Times New Roman · ")
    assert v.fonts_btn.isVisible() and not any(b.isVisible() for b in v.font_boxes.values())
    seen = {}

    def pick():
        m = v.fonts_menu
        seen["sections"] = [a.text() for a in m.actions() if a.isSeparator() and a.text()]
        arial = next(a for a in m.actions() if a.text() == "Arial" and not a.isSeparator()
                     and m.actions().index(a) > [x.text() for x in m.actions()].index(seen["sections"][1]))
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(arial).center())
    QTimer.singleShot(150, pick)
    QTest.mouseClick(v.fonts_btn, Qt.MouseButton.LeftButton)  # opens the menu; `pick` clicks in it
    _settle(qapp, lambda: v._look()["fonts"]["he"] == "arial")
    assert seen["sections"] == ["English · the translation", "Hebrew · words kept from the original"]
    assert "Arial" in v.fonts_btn.text()
    v.font_boxes["he"].setCurrentIndex(v.font_boxes["he"].findData("david"))
    v._offer({**v._options, "sizes": [*v._options["sizes"], 3.0]})   # the main computer's answer rebuilds them
    qapp.processEvents()
    assert v.fonts_btn.isVisible() and not any(b.isVisible() for b in v.font_boxes.values())
    assert v.fonts_btn.text().startswith("Fonts: Times New Roman · David")


def test_clicking_a_sentence_shows_how_it_was_translated(qapp):
    fake = FakeClient()
    fake.segs = [dict(fake.segs[0], trail={"how": "already"}),
                 dict(fake.segs[1], trail={"how": "model", "first": "נתראה ב-", "problems": ["numbers"],
                                           "retry": "נתראה ב-10", "retry_problems": [], "used": "retry"})]
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    at = v.table.visualItemRect(v.table.item(1, 0)).center()
    QTest.mouseClick(v.table.viewport(), Qt.MouseButton.LeftButton, pos=at)
    text = v.trail_view.toPlainText()
    assert "a number changed or went missing" in text and "Second try" in text and "was used" in text
    at = v.table.visualItemRect(v.table.item(0, 0)).center()
    QTest.mouseClick(v.table.viewport(), Qt.MouseButton.LeftButton, pos=at)
    assert "Already in Hebrew" in v.trail_view.toPlainText()


def test_a_running_job_shows_its_steps_and_the_time_left(qapp):
    from assistant.features.translate.trail import Steps
    fake = FakeClient()
    steps = Steps().dump()
    at = next(i for i, s in enumerate(steps) if s["id"] == "translate")      # by id: steps get added
    for s in steps[:at]:
        s["state"] = "done"
    steps[at].update(state="running", started=time.time() - 60)
    fake.job = dict(fake.job, status="running", done=10, total=40, result_ext="", steps=steps)
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.progress.isVisible())
    assert v.progress.format().startswith("Translating 10 of 40 · about")
    assert "min left" in v.progress.format()
    assert v.steps_label.isVisible() and "Translate" in v.steps_label.text()


def test_a_failed_translation_has_a_try_again_button(qapp):
    fake = FakeClient()
    fake.job = dict(fake.job, status="failed", error="Translation failed: ConnectionError")

    def retry(jid):
        fake.calls.append(("retry", jid))
        fake.job = dict(fake.job, status="queued", error="", updated=fake.job["updated"] + 1)
        return fake.job
    fake.retry = retry
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.retry_btn.isVisible())
    QTest.mouseClick(v.retry_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("retry", "j1") in fake.calls)
    _settle(qapp, lambda: not v.retry_btn.isVisible())               # queued again: the button goes
    v.close()


def test_a_choice_made_on_the_pc_is_kept_on_the_main_computer_for_the_phone(qapp):
    """The usual look lived in this window's own settings, so the phone never
    saw it. A choice is sent to the main computer and a new window starts there."""
    from PyQt6.QtCore import QTimer
    fake = FakeClient()
    v = _open(fake)

    def pick():
        m = v.fonts_menu
        frank = next(a for a in m.actions() if a.text() == "Frank Ruehl" and not a.isSeparator())
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(frank).center())
    QTest.mouseClick(v.options_btn, Qt.MouseButton.LeftButton)     # the file's look folds away until asked for
    QTimer.singleShot(150, pick)
    QTest.mouseClick(v.fonts_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("usual", {"fonts": {"he": "frank"}}) in fake.calls)
    v.direction.setCurrentIndex(v.direction.findData(["he", "en"]))
    _settle(qapp, lambda: ("usual", {"src": "he", "tgt": "en"}) in fake.calls)
    w = _open(fake)
    w.reload()
    _settle(qapp, lambda: w._look()["fonts"]["he"] == "frank" and w.direction.currentData() == ["he", "en"])
    v.close()
    w.close()


def _right_click(qapp, v, row, monkeypatch, choose):
    """Right-click a sentence: the menu's choice `choose` is taken, as a click on it would."""
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QMenu
    shown = []

    def take(menu, *_):
        shown.append([a.text() for a in menu.actions() if a.text()])
        next(a for a in menu.actions() if a.text() == choose).trigger()
    monkeypatch.setattr(QMenu, "exec", take)
    at = v.table.visualItemRect(v.table.item(row, 1)).center()
    QApplication.sendEvent(v.table.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at,
                                                                  v.table.viewport().mapToGlobal(at)))
    qapp.processEvents()
    return shown


def test_a_sentence_of_a_pdf_is_moved_from_its_menu(qapp, monkeypatch):
    fake = FakeClient()
    fake.job = dict(fake.job, name="note.pdf", fmt="pdf", result_ext="pdf", out_fmt="same")
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    shown = _right_click(qapp, v, 1, monkeypatch, "Centre")
    assert shown == [["Place on the page", "Automatic", "Left", "Centre", "Right"]]
    _settle(qapp, lambda: ("place", 1, "centre") in fake.calls)


def test_a_word_files_sentences_have_no_place_to_move_to(qapp, monkeypatch):
    fake = FakeClient()
    v = _open(fake)
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert _right_click(qapp, v, 1, monkeypatch, "Centre") == []


def test_languages_are_ticked_in_a_menu_and_two_are_always_kept(qapp):
    """Gil, 2026-12-22: "why only english and hebrew". The measured ones can be
    ticked; the choice is kept on the main computer, and the directions follow."""
    from PyQt6.QtCore import QTimer
    fake = FakeClient()
    v = _open(fake)

    def tick(name):
        def go():
            m = v.langs_menu
            a = next(a for a in m.actions() if a.text() == name)
            QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(a).center())
        QTimer.singleShot(150, go)
        QTest.mouseClick(v.langs_btn, Qt.MouseButton.LeftButton)
    tick("French")
    _settle(qapp, lambda: ("usual", {"languages": ["en", "he", "fr"]}) in fake.calls)
    _settle(qapp, lambda: any("French" in v.direction.itemText(i) for i in range(v.direction.count())))
    tick("Hebrew")
    _settle(qapp, lambda: ("usual", {"languages": ["en", "fr"]}) in fake.calls)
    tick("French")                                             # the last two stay
    _settle(qapp, lambda: "at least two" in v.status.text())
    assert ("usual", {"languages": ["en"]}) not in fake.calls
