"""A translation PROJECT: the documents put into one translation, and which of
their pages go in.

    project (a row of `jobs`)
      └─ parts: [{id, name, fmt, pages}]     in the order they are joined
           └─ pages: null = all of them, or the numbers kept (from 0)

A project starts as a DRAFT: nothing is translated until it is started. One
document with all its pages is translated as the file it is (Word stays Word).
Pages picked, or documents joined, only exist as pages, so those are laid out as
PDF first and the translation is a PDF: `assemble` makes that one file.
"""
from __future__ import annotations

import pathlib
import re

from assistant.features.translate.convert import EXT, LEGACY, convert
from assistant.features.translate.errors import JobError
from assistant.features.translate.formats.image import IMAGES
from assistant.features.translate.store import JobStore, put

MAX_PARTS = 40


def parts(job: dict) -> list[dict]:
    """The job's documents. One made before projects existed is its own only part."""
    return job.get("parts") or [{"id": 0, "name": job["name"], "fmt": job["fmt"], "pages": None}]


def whole(job: dict) -> bool:
    """Is it one document with nothing taken out? Then it keeps its own format."""
    ps = parts(job)
    return len(ps) == 1 and ps[0]["pages"] is None


def format_of(job: dict) -> str:
    """The format the translation starts from."""
    return parts(job)[0]["fmt"] if whole(job) else "pdf"


def placeable(job: dict) -> bool:
    """Can a sentence be moved on the page? Where the file is drawn as pages (a
    PDF, a scan, a picture, joined pages); a Word, slide or sheet file keeps its
    own layout, and text has none."""
    return format_of(job) in ("pdf", *IMAGES) and job.get("out_fmt") != "txt"


def part_path(store: JobStore, jid: str, part: dict) -> pathlib.Path:
    name = "source" if part["id"] == 0 else f"part-{int(part['id'])}"
    return store.dir(jid) / f"{name}.{part['fmt']}"


def part_pdf(store: JobStore, jid: str, part: dict, soffice: str) -> pathlib.Path:
    """The part as pages; made once."""
    p = part_path(store, jid, part)
    if part["fmt"] == "pdf":
        return p
    pdf = store.dir(jid) / f"pages-{int(part['id'])}.pdf"
    if not pdf.exists():
        put(pdf, convert(p.read_bytes(), part["fmt"], "pdf", soffice))
    return pdf


def source_pdf(store: JobStore, jid: str, soffice: str) -> pathlib.Path:
    """What is translated, as pages: the document, or its picked and joined pages."""
    job = store.get(jid)
    if whole(job):
        return part_pdf(store, jid, parts(job)[0], soffice)
    joined = store.dir(jid) / "joined.pdf"
    if not joined.exists():                    # asked for before its turn came
        assemble(store, jid, soffice)
    return joined


def page_count(path: pathlib.Path) -> int:
    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf import PDFIUM_LOCK
    with PDFIUM_LOCK:
        try:
            doc = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as e:
            raise JobError("This PDF cannot be opened (is it password-protected?).") from e
        n = len(doc)
        doc.close()
    return n


def described(store: JobStore, jid: str, soffice: str) -> list[dict]:
    """The parts with their page counts, for the screen. One that cannot be
    opened says so in its own place, so the others can still be used."""
    out = []
    for p in parts(store.get(jid)):
        try:
            out.append({**p, "count": page_count(part_pdf(store, jid, p, soffice)), "error": ""})
        except JobError as e:
            out.append({**p, "count": 0, "error": str(e)})
    return out


def add(store: JobStore, jid: str, name: str, data: bytes, fmt: str) -> None:
    ps = parts(store.get(jid))
    if len(ps) >= MAX_PARTS:
        raise JobError(f"Up to {MAX_PARTS} documents go into one translation.")
    part = {"id": max(p["id"] for p in ps) + 1, "name": name, "fmt": fmt, "pages": None}
    part_path(store, jid, part).write_bytes(data)
    store.set_parts(jid, [*ps, part])


def arrange(store: JobStore, jid: str, wanted, soffice: str) -> None:
    """The documents in a new order, with the pages to keep. One left out is
    taken out of the project."""
    have = {p["id"]: p for p in parts(store.get(jid))}
    if not isinstance(wanted, list) or not wanted or not all(isinstance(w, dict) for w in wanted):
        raise JobError("Keep at least one document.")
    ids = [w.get("id") for w in wanted]
    if len(set(ids)) != len(ids) or not all(isinstance(i, int) and i in have for i in ids):
        raise JobError("That document is not part of this project.")
    out = []
    for w in wanted:
        p = dict(have[w["id"]])
        if "pages" in w:
            p["pages"] = _pages(w["pages"], lambda p=p: page_count(part_pdf(store, jid, p, soffice)))
        out.append(p)
    auto = store.get(jid)["name"] == project_name([p["name"] for p in have.values()])       # not renamed by hand
    store.set_parts(jid, out)
    if auto:
        store.update(jid, name=project_name([p["name"] for p in out]))
    for i in set(have) - set(ids):
        for f in (part_path(store, jid, have[i]), store.dir(jid) / f"pages-{i}.pdf"):
            f.unlink(missing_ok=True)


def _pages(pages, count) -> list[int] | None:
    if pages is None:
        return None
    n = count()
    if not isinstance(pages, list) or not all(isinstance(x, int) and 0 <= x < n for x in pages):
        raise JobError(f"Pages are numbers from 1 to {n}.")
    keep = sorted(set(pages))
    if not keep:
        raise JobError("Keep at least one page, or take the document out.")
    return None if len(keep) == n else keep


def assemble(store: JobStore, jid: str, soffice: str) -> tuple[bytes, str]:
    """(the file to translate, its format)."""
    job = store.get(jid)
    ps = parts(job)
    if whole(job):
        data, fmt = part_path(store, jid, ps[0]).read_bytes(), ps[0]["fmt"]
        if fmt in IMAGES:                       # read as a scanned page
            data, fmt = convert(data, fmt, "pdf", soffice), "pdf"
        if fmt in LEGACY:
            data, fmt = convert(data, fmt, LEGACY[fmt], soffice), LEGACY[fmt]
        if fmt not in EXT:
            raise JobError("This kind of file cannot be translated yet.")
        return data, fmt
    import io

    import pikepdf
    out = pikepdf.new()
    for p in ps:
        try:
            src = pikepdf.open(part_pdf(store, jid, p, soffice))
        except pikepdf.PasswordError as e:
            raise JobError(f"{p['name']} is password-protected. Remove the password and add it again.") from e
        keep = range(len(src.pages)) if p["pages"] is None else p["pages"]
        out.add_pages_from(src, list(keep))              # a form's fields come too, still fillable
    buf = io.BytesIO()
    out.save(buf)
    put(store.dir(jid) / "joined.pdf", buf.getvalue())
    return buf.getvalue(), "pdf"


def split(store: JobStore, jid: str) -> list[str]:
    """Each document as a translation of its own; the project keeps the first."""
    job = store.get(jid)
    ps, made = parts(job), [jid]
    for p in ps[1:]:
        new = store.create(p["name"], part_path(store, jid, p).read_bytes(), p["fmt"], job["out_fmt"],
                           job["src"] or None, job["tgt"] or None, status="draft")
        if p["pages"] is not None:
            store.set_parts(new, [{**p, "id": 0}])
        store.copy_look(jid, new)
        made.append(new)
    store.set_parts(jid, ps[:1])
    store.update(jid, name=ps[0]["name"])
    return made


def project_name(names: list[str]) -> str:
    stem = re.sub(r"\.[^.]{1,5}$", "", names[0])
    return names[0] if len(names) == 1 else f"{stem} + {len(names) - 1} more"
