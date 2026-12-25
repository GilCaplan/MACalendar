"""Translation jobs: a file in, a translated file out, run one at a time in the
background so a 40-page document never blocks the API or a voice command.

The store is the tab's own per-user file (`routes.store_path()`, overridden by
MACALENDAR_TRANSLATE) with a folder beside it holding each job's files:

    <store>.files/<id>/source.<ext>    what was uploaded
    <store>.files/<id>/result.<ext>    the translation
    <store>.files/<id>/*.pdf           rendered copies for the page previews

Rows: `jobs` (status, progress, what was flagged) and `segments` (each unique
source segment and its translation, so the user can correct one). A correction
is stored as an EDIT and the job is re-rendered: the model is not called for
it, and the translation cache answers every other segment, so nothing else
changes. A job left `running` by an API restart is picked up again, and the
cache makes the resume cheap. A job may hold several documents, or only some
pages of one: `projects.py`. A `draft` waits to be started.
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid

from assistant.exceptions import GpuUnavailableError
from assistant.features.translate import languages, markup
from assistant.features.translate.style import HERE, Style

logger = logging.getLogger(__name__)

LEGACY = {"doc": "docx", "odt": "docx", "rtf": "docx", "odp": "pptx", "ods": "xlsx",
          "xls": "xlsx", "ppt": "pptx"}
EXT = {"docx": "docx", "pptx": "pptx", "xlsx": "xlsx", "pdf": "pdf", "txt": "txt"}
OUT_FORMATS = ("same", "pdf", "docx", "txt", "png", "jpg")
JOB_ID = re.compile(r"^[0-9a-f]{12}$")
KEEP_TEXTS = 20
MAX_ATTEMPTS = 3        # a file that crashes the process is not retried for ever
RESUME_WAIT = 30        # seconds before a job whose model stopped answering is taken up again
_UPDATE_JOB = ("UPDATE jobs SET name=?, fmt=?, out_fmt=?, src=?, tgt=?, status=?, done=?, total=?,"
               " error=?, flagged=?, notes=?, engine=?, result_ext=?, updated=?, edits=?, attempts=?, parts=?, terms=?, steps=?"
               " WHERE id=?")
_ADD_EDITS = "ALTER TABLE jobs ADD COLUMN edits INTEGER DEFAULT 0"
_ADD_KIND = "ALTER TABLE jobs ADD COLUMN kind TEXT DEFAULT 'file'"
_ADD_STYLE = "ALTER TABLE jobs ADD COLUMN style TEXT DEFAULT ''"
_ADD_PARTS = "ALTER TABLE jobs ADD COLUMN parts TEXT DEFAULT ''"
_ADD_TERMS = "ALTER TABLE jobs ADD COLUMN terms TEXT DEFAULT '[]'"
_ADD_STEPS = "ALTER TABLE jobs ADD COLUMN steps TEXT DEFAULT '[]'"
_ADD_TRAIL = "ALTER TABLE segments ADD COLUMN trail TEXT DEFAULT '{}'"
_ADD_PLACE = "ALTER TABLE segments ADD COLUMN place TEXT DEFAULT ''"
PLACES = ("L", "C", "R")        # where the user put a sentence on a page; '' is where it was
_ADD_MEANT = "ALTER TABLE jobs ADD COLUMN meant TEXT DEFAULT '{}'"
_ADD_ATTEMPTS = "ALTER TABLE jobs ADD COLUMN attempts INTEGER DEFAULT 0"


def valid_id(jid) -> bool:
    """A job id is 12 hex characters, never a path: `..` as an id once made
    delete remove the user's whole data folder (QA C1)."""
    return isinstance(jid, str) and bool(JOB_ID.match(jid))


def put(path: pathlib.Path, data: bytes) -> None:
    """Write a file whole: whoever is reading the old one never sees half of the new."""
    part = path.with_name(f"{path.name}.{threading.get_ident()}.part")
    part.write_bytes(data)
    os.replace(part, path)


class JobError(Exception):
    """A sentence for the user: what went wrong and what to do; `code` is what
    the route answers with."""

    def __init__(self, text: str, code: int = 400):
        super().__init__(text)
        self.code = code


class JobStore:
    def __init__(self, path: str | os.PathLike):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.files = self.path.with_suffix(self.path.suffix + ".files")
        self.files.mkdir(exist_ok=True)
        self._lock = threading.Lock()
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, created REAL, name TEXT, fmt TEXT, out_fmt TEXT,
                    src TEXT, tgt TEXT, status TEXT, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
                    error TEXT DEFAULT '', flagged TEXT DEFAULT '[]', notes TEXT DEFAULT '[]',
                    engine TEXT DEFAULT '', result_ext TEXT DEFAULT '', updated REAL);
                CREATE TABLE IF NOT EXISTS segments (
                    job TEXT, i INTEGER, source TEXT, target TEXT, problems TEXT DEFAULT '',
                    edited INTEGER DEFAULT 0, PRIMARY KEY (job, i));
                CREATE TABLE IF NOT EXISTS usual (key TEXT PRIMARY KEY, value TEXT);
            """)
            have = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            if "edits" not in have:
                db.execute(_ADD_EDITS)
            if "kind" not in have:
                db.execute(_ADD_KIND)
            if "style" not in have:
                db.execute(_ADD_STYLE)
            if "attempts" not in have:
                db.execute(_ADD_ATTEMPTS)
            if "parts" not in have:
                db.execute(_ADD_PARTS)
            if "terms" not in have:
                db.execute(_ADD_TERMS)
            if "meant" not in have:
                db.execute(_ADD_MEANT)
            if "steps" not in have:
                db.execute(_ADD_STEPS)
            seg_cols = {r[1] for r in db.execute("PRAGMA table_info(segments)")}
            if "trail" not in seg_cols:
                db.execute(_ADD_TRAIL)
            if "place" not in seg_cols:
                db.execute(_ADD_PLACE)

    def _db(self):
        db = sqlite3.connect(str(self.path), timeout=30)
        db.row_factory = sqlite3.Row
        return db

    # ------------------------------------------------------------ jobs
    def create(self, name: str, data: bytes, fmt: str, out_fmt: str = "same",
               src: str | None = None, tgt: str | None = None, style: Style | None = None,
               kind: str = "file", status: str = "queued") -> str:
        if out_fmt not in OUT_FORMATS:
            raise JobError(f"Output must be one of: {', '.join(OUT_FORMATS)}.")
        jid = uuid.uuid4().hex[:12]
        d = self.files / jid
        d.mkdir(parents=True)
        (d / f"source.{fmt}").write_bytes(data)
        now = time.time()
        with self._lock, self._db() as db:
            db.execute("INSERT INTO jobs (id, created, name, fmt, out_fmt, src, tgt, status, updated, style, kind)"
                       " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (jid, now, name, fmt, out_fmt, src or "", tgt or "", status, now,
                        (style or Style.chosen()).dump(), kind))
        return jid

    def create_text(self, text: str, src: str | None, tgt: str | None) -> str:
        """A pasted text is a job like a file, so leaving the screen loses
        nothing. The last few are kept; the newest is what the tab shows."""
        jid = self.create("Pasted text", text.encode("utf-8"), "txt", "same", src, tgt, kind="text")
        with self._db() as db:
            old = [r["id"] for r in db.execute(
                "SELECT id FROM jobs WHERE kind='text' ORDER BY created DESC LIMIT -1 OFFSET ?", (KEEP_TEXTS,))]
        for j in old:
            self.delete(j)
        return jid

    def latest_text(self) -> dict | None:
        with self._db() as db:
            r = db.execute("SELECT * FROM jobs WHERE kind='text' ORDER BY created DESC LIMIT 1").fetchone()
        return _job(r) if r else None

    def get(self, jid: str) -> dict | None:
        if not valid_id(jid):
            return None
        with self._db() as db:
            r = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        return _job(r) if r else None

    def list(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM jobs WHERE kind='file' ORDER BY created DESC").fetchall()
        return [_job(r) for r in rows]

    _COLUMNS = ("name", "fmt", "out_fmt", "src", "tgt", "status", "done", "total", "error",
                "flagged", "notes", "engine", "result_ext", "updated", "edits", "attempts", "parts", "terms", "steps")

    def update(self, jid: str, **fields) -> None:
        """Merge `fields` into the job and write the whole row with one fixed
        statement (no SQL is assembled from names)."""
        unknown = set(fields) - set(self._COLUMNS)
        if unknown:
            raise ValueError(f"no such job field: {sorted(unknown)}")
        for k in ("flagged", "notes", "parts", "terms", "steps"):
            if k in fields:
                fields[k] = json.dumps(fields[k], ensure_ascii=False)
        fields["updated"] = time.time()
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                return
            merged = {k: fields.get(k, row[k]) for k in self._COLUMNS}
            db.execute(_UPDATE_JOB, (*merged.values(), jid))

    def set_parts(self, jid: str, parts: list[dict]) -> None:
        """The project's documents changed: it waits to be started again."""
        self.update(jid, parts=parts, fmt=parts[0]["fmt"], status="draft", error="", flagged=[], notes=[],
                    done=0, total=0, result_ext="", steps=[])
        with self._lock:
            (self.dir(jid) / "joined.pdf").unlink(missing_ok=True)

    def copy_look(self, jid: str, to: str) -> None:
        with self._lock, self._db() as db:
            db.execute("UPDATE jobs SET style=(SELECT style FROM jobs WHERE id=?) WHERE id=?", (jid, to))

    # ------------------------------------------------------------ the usual choices
    def usual(self) -> dict:
        """What a new translation starts with, as last chosen on any screen:
        `fonts`, `size`, `signatures`, `names`, `src`, `tgt`, `out` (each only
        once chosen). Kept here, on the main computer, so the phone starts
        where the PC left off."""
        with self._db() as db:
            out = {}
            for r in db.execute("SELECT key, value FROM usual"):
                try:
                    out[r["key"]] = json.loads(r["value"])
                except ValueError:
                    continue
            return out

    def set_usual(self, values: dict) -> None:
        with self._lock, self._db() as db:
            db.executemany("INSERT INTO usual (key, value) VALUES (?, ?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           [(k, json.dumps(v)) for k, v in values.items()])

    def set_style(self, jid: str, style: Style) -> None:
        """The look of a translation that has not been started yet."""
        with self._lock, self._db() as db:
            db.execute("UPDATE jobs SET style=? WHERE id=?", (style.dump(), jid))

    def delete(self, jid: str) -> bool:
        if not valid_id(jid):
            return False
        with self._lock, self._db() as db:
            n = db.execute("DELETE FROM jobs WHERE id=?", (jid,)).rowcount
            db.execute("DELETE FROM segments WHERE job=?", (jid,))
        if n:                                   # only a folder this store made, by its id
            folder = (self.files / jid).resolve()
            if folder.parent == self.files.resolve():
                shutil.rmtree(folder, ignore_errors=True)
        return bool(n)

    def retry(self, jid: str) -> bool:
        """A failed job back in the queue as it was: same documents, direction and
        look. What it translated before is in the cache, so it goes on from there."""
        with self._lock, self._db() as db:
            n = db.execute("UPDATE jobs SET status='queued', error='', attempts=0, updated=?"
                           " WHERE id=? AND status='failed'", (time.time(), jid)).rowcount
        return bool(n)

    def next_queued(self, kind: str = "file") -> str | None:
        with self._db() as db:
            r = db.execute("SELECT id FROM jobs WHERE status IN ('queued','running') AND kind=?"
                           " ORDER BY created LIMIT 1", (kind,)).fetchone()
        return r["id"] if r else None

    # ------------------------------------------------------------ files
    def dir(self, jid: str) -> pathlib.Path:
        if not valid_id(jid):
            raise JobError("No such translation.")
        return self.files / jid

    def result_path(self, jid: str) -> pathlib.Path | None:
        j = self.get(jid)
        if not j or not j["result_ext"]:
            return None
        p = self.dir(jid) / f"result.{j['result_ext']}"
        return p if p.exists() else None

    # ------------------------------------------------------------ segments
    def segments(self, jid: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM segments WHERE job=? ORDER BY i", (jid,)).fetchall()
        return [{"i": r["i"], "source": markup.plain(r["source"]), "target": markup.plain(r["target"]),
                 "problems": [p for p in r["problems"].split(",") if p], "edited": bool(r["edited"]),
                 "place": r["place"] or "", "trail": json.loads(r["trail"] or "{}")}
                for r in rows]

    def save_segments(self, jid: str, pairs: list[tuple[str, str]], flagged: dict[str, list],
                      trails: list[dict] | None = None) -> None:
        """`trails`, beside `pairs`: how each one got its translation (chain.Result.trails)."""
        trails = trails or [{}] * len(pairs)
        with self._lock, self._db() as db:
            edited = {r["source"]: r["target"] for r in db.execute(
                "SELECT source, target FROM segments WHERE job=? AND edited=1", (jid,))}
            placed = self.places(jid, db)
            db.execute("DELETE FROM segments WHERE job=?", (jid,))
            db.executemany("INSERT INTO segments (job, i, source, target, problems, edited, trail, place)"
                           " VALUES (?,?,?,?,?,?,?,?)", [
                (jid, i, s, edited.get(s, t), ",".join(flagged.get(s, [])), int(s in edited),
                 json.dumps(tr, ensure_ascii=False), placed.get(s, ""))
                for i, ((s, t), tr) in enumerate(zip(pairs, trails))])

    def edit_segment(self, jid: str, i: int, text: str) -> None:
        """The user's own translation for one segment. Stored marked: the words
        escaped; any picture or field in it is put back by the rebuild."""
        with self._lock, self._db() as db:
            row = db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
            if row and row["status"] == "draft":
                raise JobError("Its documents were changed: press Translate first.")
            n = db.execute("UPDATE segments SET target=?, edited=1, problems='' WHERE job=? AND i=?",
                           (markup.escape(text.strip()), jid, i)).rowcount
            if not n:
                raise JobError("That sentence is not part of this translation.")
            # `edits` counts corrections: a render that started before this one
            # sees the count move and queues itself again (QA C15: the edit was
            # lost when a running render finished as `done` over it)
            db.execute("UPDATE jobs SET status='queued', edits=edits+1, attempts=0, updated=?"
                       " WHERE id=?", (time.time(), jid))

    def restyle(self, jid: str, style: Style, out_fmt: str) -> None:
        """New fonts, size or kind of file for a finished translation: rebuilt
        from the cached sentences, nothing is translated again. Counted like a
        correction, so a render already under way runs once more with it. The
        finished file stays until the new one is there."""
        with self._lock, self._db() as db:
            db.execute("UPDATE jobs SET style=?, out_fmt=?, status='queued', edits=edits+1, attempts=0, updated=?"
                       " WHERE id=?", (style.dump(), out_fmt, time.time(), jid))

    def set_meaning(self, jid: str, short: str, meaning: str) -> None:
        """What an abbreviation stands for in this document, said by the user.
        Only the sentences it is in are translated again; "" = do not explain it."""
        with self._lock, self._db() as db:
            row = db.execute("SELECT status, terms, meant FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None or row["status"] == "draft":
                raise JobError("Press Translate first.")
            if short not in {t["short"] for t in json.loads(row["terms"] or "[]")}:
                raise JobError("That abbreviation is not in this document's list.")
            meant = {**json.loads(row["meant"] or "{}"), short: meaning.strip()}
            db.execute("UPDATE jobs SET meant=?, status='queued', edits=edits+1, attempts=0, updated=? WHERE id=?",
                       (json.dumps(meant, ensure_ascii=False), time.time(), jid))

    def place_segment(self, jid: str, i: int, place: str) -> None:
        """Where the user put one sentence on the page: left, centre or right of
        its text, or '' for where the translation put it. The file is drawn again;
        nothing is translated again."""
        if place not in ("", *PLACES):
            raise JobError("A sentence goes left, centre or right, or back where it was.")
        with self._lock, self._db() as db:
            row = db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
            if row and row["status"] == "draft":
                raise JobError("Its documents were changed: press Translate first.")
            if not db.execute("UPDATE segments SET place=? WHERE job=? AND i=?", (place, jid, i)).rowcount:
                raise JobError("That sentence is not part of this translation.")
            db.execute("UPDATE jobs SET status='queued', edits=edits+1, attempts=0, updated=?"
                       " WHERE id=?", (time.time(), jid))

    def places(self, jid: str, db=None) -> dict[str, str]:
        """{source: where the user put it}."""
        if db is None:
            with self._db() as db:
                return self.places(jid, db)
        return {r["source"]: r["place"] for r in db.execute(
            "SELECT source, place FROM segments WHERE job=? AND place != ''", (jid,))}

    def overrides(self, jid: str) -> dict[str, str]:
        with self._db() as db:
            return {r["source"]: r["target"] for r in db.execute(
                "SELECT source, target FROM segments WHERE job=? AND edited=1", (jid,))}


def _job(r) -> dict:
    d = dict(r)
    d["flagged"] = json.loads(d["flagged"] or "[]")
    d["notes"] = json.loads(d["notes"] or "[]")
    d["parts"] = json.loads(d.get("parts") or "[]")
    d["terms"] = json.loads(d.get("terms") or "[]")
    d["steps"] = json.loads(d.get("steps") or "[]")
    d["meant"] = json.loads(d.get("meant") or "{}")
    d["style"] = json.loads(Style.load(d.get("style") or "").dump())
    return d


# ---------------------------------------------------------------- conversion

def convert(data: bytes, from_ext: str, to_ext: str, soffice: str = "soffice") -> bytes:
    """LibreOffice, headless, in a throwaway profile (a shared profile makes a
    second conversion wait on the first, or fail, while the GUI's is open).
    A picture to or from pages is drawn here, without LibreOffice."""
    from assistant.features.translate.formats import image
    if from_ext in image.IMAGES and to_ext == "pdf":
        return image.to_pdf(data)
    if to_ext in image.IMAGES:
        return image.from_pdf(data if from_ext == "pdf" else convert(data, from_ext, "pdf", soffice), to_ext)
    if not shutil.which(soffice):
        raise JobError("LibreOffice is not installed on the main computer, so this "
                       "format cannot be opened or made here.")
    with tempfile.TemporaryDirectory(prefix="translate-") as tmp:
        src = pathlib.Path(tmp) / f"in.{from_ext}"
        src.write_bytes(data)
        r = subprocess.run([soffice, "--headless", f"-env:UserInstallation=file://{tmp}/profile",
                            "--convert-to", to_ext, "--outdir", tmp, str(src)],
                           capture_output=True, timeout=300, env={**os.environ, **_fonts(tmp)})
        out = pathlib.Path(tmp) / f"in.{to_ext}"
        if r.returncode or not out.exists():
            raise JobError(f"LibreOffice could not turn this {from_ext} into {to_ext}.")
        return out.read_bytes()


def _fonts(tmp: str) -> dict[str, str]:
    """Where this LibreOffice alone finds the fonts that ship here. A computer without
    David drew it in some other font, wider or narrower: the preview, a PDF made
    from Word, and the count of pages a translation is fitted to were all off."""
    system = os.environ.get("FONTCONFIG_FILE", "/etc/fonts/fonts.conf")
    if not pathlib.Path(system).exists():                # a Mac or Windows finds fonts its own way
        return {}
    ours = "".join(f'<alias binding="same"><family>{a}</family><accept><family>{b}</family></accept></alias>'
                   for a, b in (("David", "David Libre"), ("FrankRuehl", "Frank Ruhl Libre")))
    conf = pathlib.Path(tmp) / "fonts.conf"
    conf.write_text(f'<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
                    f'<dir>{HERE}</dir>{ours}<include>{system}</include></fontconfig>')
    return {"FONTCONFIG_FILE": str(conf)}


def preview_pdf(store: JobStore, jid: str, side: str, soffice: str = "soffice") -> pathlib.Path:
    """A PDF of the source or the result, for the page previews; made once."""
    j = store.get(jid)
    if side == "source":
        from assistant.features.translate.projects import source_pdf
        return source_pdf(store, jid, soffice)
    p = store.result_path(jid)
    if p is None:
        raise JobError("The translation is not ready yet.")
    ext = j["result_ext"]
    if ext == "pdf":
        return p
    cached = store.dir(jid) / f"preview-{side}.pdf"
    if not cached.exists() or cached.stat().st_mtime < p.stat().st_mtime:
        cached.write_bytes(convert(p.read_bytes(), ext, "pdf", soffice))
    return cached


def page_count(pdf: bytes) -> int:
    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf import PDFIUM_LOCK
    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf)
        n = len(doc)
        doc.close()
    return n


def render_page(pdf_path: pathlib.Path, page: int, width: int = 900) -> tuple[bytes, int]:
    """(PNG of one page, number of pages)."""
    import io

    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf import PDFIUM_LOCK
    with PDFIUM_LOCK:                       # pdfium is not thread-safe (QA C2)
        try:
            doc = pdfium.PdfDocument(str(pdf_path))
        except pdfium.PdfiumError as e:
            raise JobError("This PDF cannot be opened (is it password-protected?).") from e
        n = len(doc)
        if not 0 <= page < n:
            doc.close()
            raise JobError(f"There is no page {page + 1}; the document has {n}.")
        pg = doc[page]
        img = pg.render(scale=width / pg.get_width()).to_pil()
        doc.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), n


# ---------------------------------------------------------------- running

def make_translator(cfg, cache_path):
    from assistant.features.translate.translators import NMT, Cached, Hybrid, Ollama
    tc = cfg.translate
    llm = Ollama(tc.model, url=cfg.ollama.base_url)
    engine = llm
    if tc.nmt_dir:
        from assistant.gpu import placement
        device, index, _why = placement.device_for("app:nmt", tc.nmt_device, tc.nmt_gpu)
        engine = Hybrid(NMT(tc.nmt_dir, device=device, device_index=index), llm)
    return Cached(engine, cache_path)


def picture_sent(store: JobStore, jid: str) -> bytes | None:
    """The picture sent, when the job is one whole picture: what a picture
    coming back is drawn the size of."""
    from assistant.features.translate import projects
    from assistant.features.translate.formats.image import IMAGES
    j = store.get(jid)
    if not j or not projects.whole(j) or projects.format_of(j) not in IMAGES:
        return None
    return projects.part_path(store, jid, projects.parts(j)[0]).read_bytes()


def allowed_outputs(fmt: str) -> tuple[str, ...]:
    """What each input can come back as. Checked when the job is CREATED, so a
    wrong choice is refused at once instead of after the whole translation."""
    from assistant.features.translate.formats.image import IMAGES
    base = LEGACY.get(fmt, fmt)
    pictures = ("png", "jpg")
    if base in IMAGES:
        return ("same", "pdf", "txt", *pictures)
    return {"docx": ("same", "pdf", "txt", "docx", *pictures), "pptx": ("same", "pdf", "txt", "pptx", *pictures),
            "xlsx": ("same", "pdf", "txt", "xlsx", *pictures), "pdf": ("same", "txt", "pdf", *pictures),
            "txt": ("same", "docx", "pdf", "txt", *pictures)}.get(base, ("same",))


NO_TEXT_PDF = ("Nothing was translated: these pages are pictures (a scan or a photo), and there is "
               "no text in them that could be read.")


class _Deleted(Exception):
    """The job was deleted while it ran: stop, there is nobody to finish it for."""


def _unreachable() -> tuple[type, ...]:
    import requests
    return (requests.ConnectionError, requests.Timeout)


PAUSED = "Paused: the graphics cards are under strain. It goes on by itself when they calm down"
PAUSE_POLL = 5.0


def hold(store: JobStore, jid: str, cfg) -> None:
    """Wait, between two passages, while the pause file exists. Its note is up
    while it waits and gone after; deleting the job ends the wait."""
    path = getattr(cfg.translate, "pause_file", "") or ""
    flag = pathlib.Path(path).expanduser() if path else None
    if flag is None or not flag.exists():
        return
    was = (store.get(jid) or {}).get("notes") or []
    store.update(jid, notes=[PAUSED, *[n for n in was if n != PAUSED]])
    logger.info("translate %s: paused while %s exists", jid, flag)
    while flag.exists():
        if store.get(jid) is None:
            raise _Deleted
        time.sleep(PAUSE_POLL)
    now = (store.get(jid) or {}).get("notes") or []
    store.update(jid, notes=[n for n in now if n != PAUSED])


def _as_pictured(style: Style, j: dict) -> Style:
    """A picture keeps the look of the picture: the usual fonts (David, Times)
    are a document's, and a phone's screenshot came back in them (Gil,
    2026-12-22). Its letters are drawn in the plain face its own resemble."""
    from assistant.features.translate import projects
    from assistant.features.translate.formats.image import IMAGES
    from assistant.features.translate.style import ORIGINAL_FONT
    if projects.format_of(j) not in IMAGES:
        return style
    import dataclasses
    return dataclasses.replace(style, fonts={code: ORIGINAL_FONT for code in style.fonts}, defaults=False)


def run_job(store: JobStore, jid: str, translator, cfg) -> None:
    from assistant.features.translate.chain import TranslateError, translate_document
    j = store.get(jid)
    if j is None:
        return
    before = j["done"] or 0                # how far an interrupted run had got

    def progress(done: int, total: int) -> None:
        if store.get(jid) is None:
            raise _Deleted
        # Getting further than the last run did is not "crashing on this file":
        # a long document can live through any number of restarts.
        more = {"attempts": 0} if done > before else {}
        store.update(jid, done=done, total=total, **more)
        hold(store, jid, cfg)

    def reading(page: int, of: int) -> None:
        if store.get(jid) is None:
            raise _Deleted
        store.update(jid, notes=[f"Reading the scan: page {page} of {of}"])
        hold(store, jid, cfg)

    attempts = (j.get("attempts") or 0) + 1
    if attempts > MAX_ATTEMPTS:
        store.update(jid, status="failed", error="This document stopped the translator several "
                     "times, so it was set aside. Try exporting it again as PDF or Word.")
        return
    edits_at_start = j.get("edits") or 0
    store.update(jid, status="running", error="", done=0, total=0, attempts=attempts, steps=[])

    def steps(now: list[dict]) -> None:
        if store.get(jid) is None:
            raise _Deleted
        store.update(jid, steps=now)
    try:
        from assistant.features.translate import projects
        from assistant.features.translate.projects import assemble
        soffice = cfg.translate.soffice
        data, fmt = assemble(store, jid, soffice)
        res = translate_document(
            data, translator, src=j["src"] or None, tgt=j["tgt"] or None,
            batch=cfg.translate.batch, overrides=store.overrides(jid), places=store.places(jid),
            style=_as_pictured(Style.load(json.dumps(j["style"])), j),
            among=languages.active(cfg, store.usual().get("languages")), fmt=fmt, progress=progress,
            reading=reading, meant=j["meant"], steps=steps,
            pages=lambda b, ext: page_count(convert(b, ext, "pdf", soffice)) if shutil.which(soffice) else 0)
        if not res.unique:
            # handing the same pages back as "done" said a scan had been translated
            why = next((m.group(1) for n in res.notes if (m := re.search(r"a scan, not translated \((.+)\)", n))), "")
            if why:
                raise JobError(f"Nothing was translated: this is a scan, and {why} on the main computer.")
            raise JobError(NO_TEXT_PDF if fmt == "pdf" else "There is no text to translate in this document.")
        out, ext = res.data, fmt
        want = j["out_fmt"]
        like = picture_sent(store, jid)
        if want == "same" and like:
            from assistant.features.translate.formats.image import SAVES
            sent = projects.format_of(j)
            want = sent if sent in SAVES else "png"       # a HEIC or GIF comes back as PNG
        if want == "txt" and ext != "txt":
            # document order, every paragraph (the unique pairs lost repeats: QA C18)
            out, ext = "\n\n".join(markup.plain(t) for t in res.ordered).encode(), "txt"
        elif like and ext == "pdf" and want in ("png", "jpg", "webp", "tiff", "bmp"):
            from assistant.features.translate.formats.image import from_pdf
            out, ext = from_pdf(out, want, like=like), want       # the size it was sent at
        elif want not in ("same", ext):
            out, ext = convert(out, ext, want, soffice), want
        put(store.dir(jid) / f"result.{ext}", out)
        for old in store.dir(jid).glob("preview-result.pdf"):
            old.unlink()
        flagged_by_src = {}
        plain_to_src = {markup.plain(s): s for s, _ in res.pairs}
        for f_ in res.flagged:
            s = plain_to_src.get(f_["source"])
            if s:
                flagged_by_src[s] = f_["problems"]
        store.save_segments(jid, res.pairs, flagged_by_src, res.trails)
        now = store.get(jid)
        again = (now.get("edits") or 0) != edits_at_start      # corrected while we ran
        store.update(jid, status="queued" if again else "done", src=res.src, tgt=res.tgt,
                     result_ext=ext, flagged=res.flagged, notes=res.notes, terms=res.terms, engine=translator.name,
                     done=res.unique, total=res.unique, attempts=0)
    except _Deleted:
        return
    except GpuUnavailableError as e:
        # no card has room: not the job's fault, so it costs it no attempt
        store.update(jid, status="queued", error="", attempts=0,
                     notes=[f"{e}. It starts by itself when there is room; delete it to stop waiting"])
        time.sleep(RESUME_WAIT)
    except (JobError, TranslateError) as e:
        store.update(jid, status="failed", error=str(e), attempts=0)
    except _unreachable() as e:
        # the model stopped answering even after its own retries: back in the
        # queue, to resume from the saved answers; `attempts` caps it
        store.update(jid, status="queued", error="", notes=[
            f"The translator was not answering ({type(e).__name__}); it will go on from where it stopped"])
        time.sleep(RESUME_WAIT)
    except Exception as e:                               # noqa: BLE001 — a job never kills the worker
        store.update(jid, status="failed", attempts=0,
                     error=f"Translation failed: {type(e).__name__}: {e}"[:400])


class Worker:
    """The background threads of one store: each picks its oldest queued job,
    runs it, repeats, and sleeps when there is nothing to do. No client is part
    of it — the Mac and the phone send a job and look in on it, and it goes on
    whatever they do. Two lanes: files, behind everything else on the model;
    and pasted texts, so a sentence never waits for a 40-page document."""

    _workers: dict[str, Worker] = {}
    _guard = threading.Lock()

    def __init__(self, store: JobStore, translator_factory, cfg):
        self.store, self.factory, self.cfg = store, translator_factory, cfg
        from assistant.features.translate.formats import scan
        scan.keep_on_disk(store.path.with_suffix(".scans"))     # a restart does not read a scan again
        self.lanes = {}
        for kind in ("file", "text"):
            wake = threading.Event()
            t = threading.Thread(target=self._loop, args=(kind, wake), name=f"translate-{kind}", daemon=True)
            self.lanes[kind] = (t, wake)
            t.start()

    @classmethod
    def for_store(cls, store: JobStore, translator_factory, cfg) -> Worker:
        with cls._guard:
            w = cls._workers.get(str(store.path))
            if w is None or not all(t.is_alive() for t, _ in w.lanes.values()):
                w = cls._workers[str(store.path)] = cls(store, translator_factory, cfg)
            return w

    def poke(self) -> None:
        for _, wake in self.lanes.values():
            wake.set()

    def _loop(self, kind: str, wake: threading.Event) -> None:
        from assistant import model_protocol
        translator = None
        level = model_protocol.LIVE if kind == "text" else model_protocol.BACKGROUND
        while True:
            jid = None
            try:
                jid = self.store.next_queued(kind)
                if jid is None:
                    wake.wait(30)
                    wake.clear()
                    continue
                translator = translator or self.factory()
                with model_protocol.at_priority(level):
                    run_job(self.store, jid, translator, self.cfg)
            except Exception:                        # noqa: BLE001 — the lane outlives any one job
                logger.exception("translate %s lane: job %s", kind, jid)
                wake.wait(10)
