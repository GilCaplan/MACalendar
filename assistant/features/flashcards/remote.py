"""The flashcards of a REPLICA's window, kept on the hub (Gil, 2026-12-01:
"the Mac uses the PC for these"). One copy of the decks and of every review,
on the hub; the Mac's flashcards screen reads and writes it through the hub's
own `/flashcards` routes, the ones the phone uses, so studying on the Mac and
on the phone moves ONE schedule instead of two that never meet.

`RemoteFlashcardStore` answers the same calls as `FlashcardStore` for what the
screen uses, so the screen does not change. Two things stay on this machine:

* **the inbox** is a folder here: a set file dropped into it is uploaded
  (with the pictures it names) and moved to `imported/` or `failed/`, exactly
  as the local inbox does;
* **pictures** are fetched from the hub once and cached here, because the
  screen draws them from a file.

When the hub does not answer, every call raises FlashcardError with a
sentence saying flashcards need the main computer; the screen shows it, and
nothing is written to a local copy that would drift again.
"""
from __future__ import annotations

import io
import os
import shutil
import zipfile

from assistant.features.flashcards import cardformat
from assistant.features.flashcards.store import FlashcardError, _load, _now, _safe_rel

AWAY = "Flashcards live on the main computer, and it isn't reachable right now."


class RemoteFlashcardStore:
    remote = True

    def __init__(self, hub: str, api_key: str = "", base: str | None = None) -> None:
        self.hub = hub.rstrip("/")
        self._headers = {"X-API-Key": api_key} if api_key else {}
        base = base or os.path.join(os.path.expanduser("~"), ".assistant_tools")
        self.inbox_dir = os.path.join(base, "flashcards_inbox")
        self.media_dir = os.path.join(base, "flashcards_media_cache")

    # ------------------------------------------------------------ transport
    def _call(self, method: str, path: str, *, json=None, files=None, data=None, raw: bool = False,
              timeout: float = 30):
        import requests
        try:
            r = requests.request(method, self.hub + path, json=json, files=files, data=data,
                                 headers=self._headers, timeout=(3, timeout))
        except requests.exceptions.RequestException as e:
            raise FlashcardError(AWAY) from e
        if r.status_code >= 400:
            try:
                msg = r.json().get("error") or ""
            except ValueError:
                msg = ""
            raise FlashcardError(msg or f"The main computer answered {r.status_code}.")
        return r.content if raw else r.json()

    # ------------------------------------------------------------ library
    def library(self, now=None) -> list[dict]:
        return self._call("GET", "/flashcards")["subjects"]

    def subject_id(self, name: str, *, create: bool = True, client_token: str = "") -> int:
        return int(self._call("POST", "/flashcards/subjects",
                              json={"name": name, "client_token": client_token})["id"])

    def rename_subject(self, subject_id: int, name: str) -> None:
        self._call("PATCH", f"/flashcards/subjects/{int(subject_id)}", json={"name": name})

    def delete_subject(self, subject_id: int) -> None:
        self._call("DELETE", f"/flashcards/subjects/{int(subject_id)}")

    def set_archived(self, kind: str, oid: int, archived: bool) -> None:
        where = {"subject": "subjects", "set": "sets"}[kind]
        self._call("PATCH", f"/flashcards/{where}/{int(oid)}", json={"archived": bool(archived)})

    def create_set(self, subject, name: str, *, slug: str = "", source: str = "", lang: str = "",
                   dir: str = "", client_token: str = "") -> int:
        key = "subject_id" if isinstance(subject, int) else "subject"
        return int(self._call("POST", "/flashcards/sets", json={
            key: subject, "name": name, "source": source, "lang": lang, "dir": dir,
            "client_token": client_token})["id"])

    def get_set(self, set_id: int) -> dict:
        return self._call("GET", f"/flashcards/sets/{int(set_id)}")

    def update_set(self, set_id: int, **fields) -> None:
        self._call("PATCH", f"/flashcards/sets/{int(set_id)}", json=fields)

    def delete_set(self, set_id: int) -> None:
        self._call("DELETE", f"/flashcards/sets/{int(set_id)}")

    def reset_progress(self, set_id: int) -> None:
        self._call("POST", f"/flashcards/sets/{int(set_id)}/reset")

    def export_doc(self, set_id: int) -> dict:
        import yaml
        return yaml.safe_load(self._call("GET", f"/flashcards/sets/{int(set_id)}/export", raw=True))

    # ------------------------------------------------------------ study
    def study(self, set_ids: list[int], *, mode: str = "smart", types=None, limit: int = 20,
              now=None, seed=None) -> list[dict]:
        return self._call("POST", "/flashcards/study", json={
            "set_ids": [int(x) for x in set_ids], "mode": mode, "types": types, "limit": limit})["queue"]

    def review(self, card_id: int, item: str, grade: int, *, at: str | None = None,
               source: str = "", client_token: str = "") -> dict:
        return self._call("POST", "/flashcards/review", json={
            "card_id": int(card_id), "item": item, "grade": int(grade), "at": at,
            "source": source or "mac", "client_token": client_token})

    # ------------------------------------------------------------ pictures
    def media_path(self, set_id: int, rel: str) -> str:
        """A file the screen can draw: the hub's picture, fetched once."""
        path = os.path.join(self.media_dir, str(int(set_id)), _safe_rel(rel))
        if not os.path.isfile(path):
            try:
                data = self._call("GET", f"/flashcards/media/{int(set_id)}/{_safe_rel(rel)}", raw=True)
            except FlashcardError:
                return path                     # the screen shows a missing picture as such
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        return path

    # ------------------------------------------------------------ import
    def import_path(self, path: str, *, mode: str = "replace") -> list[dict]:
        """Upload a set file; a YAML/JSON file goes up zipped with the
        pictures it names that sit beside it, as the local import reads them."""
        with open(path, "rb") as f:
            data = f.read()
        name = os.path.basename(path)
        if not name.lower().endswith(".zip"):
            data, name = self._with_pictures(path, name, data)
        got = self._call("POST", "/flashcards/import", files={"file": (name, data)},
                         data={"mode": mode}, timeout=120)
        return got["imported"]

    @staticmethod
    def _with_pictures(path: str, name: str, data: bytes) -> tuple[bytes, str]:
        doc = _load(name, data)
        sets = doc.get("sets") if isinstance(doc.get("sets"), list) else [doc]
        pics = {p for s in sets for c in (s.get("cards") or []) for p in cardformat.images(c)}
        here = os.path.dirname(os.path.abspath(path))
        found = [p for p in sorted(pics) if os.path.isfile(os.path.join(here, _safe_rel(p)))]
        if not found:
            return data, name
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(name, data)
            for p in found:
                zf.write(os.path.join(here, _safe_rel(p)), p)
        return buf.getvalue(), os.path.splitext(name)[0] + ".zip"

    def import_inbox(self) -> list[dict]:
        """This machine's inbox, uploaded: the same order, modes and
        imported/ failed/ filing as `FlashcardStore.import_inbox`."""
        os.makedirs(self.inbox_dir, exist_ok=True)
        results = []
        for name in sorted(os.listdir(self.inbox_dir), key=lambda n: (".append." in n.lower(), n)):
            path = os.path.join(self.inbox_dir, name)
            if not os.path.isfile(path) or not name.lower().endswith((".yaml", ".yml", ".json", ".zip")):
                continue
            mode = "append" if ".append." in name.lower() else "replace"
            try:
                res = self.import_path(path, mode=mode)
                dest = os.path.join(self.inbox_dir, "imported")
                results += [{**r, "file": name} for r in res]
            except FlashcardError as e:
                if str(e) == AWAY:
                    raise                       # nothing was sent: leave the file for next time
                dest = os.path.join(self.inbox_dir, "failed")
                os.makedirs(dest, exist_ok=True)
                with open(os.path.join(dest, name + ".error.txt"), "w", encoding="utf-8") as f:
                    f.write(str(e) + "\n")
                results.append({"file": name, "error": str(e)})
            os.makedirs(dest, exist_ok=True)
            stamp = _now().strftime("%Y%m%d-%H%M%S")
            shutil.move(path, os.path.join(dest, f"{stamp}-{name}"))
        return results


def for_this_machine():
    """The store the calendar window should use: the hub's, on a replica
    whose default user is signed in (one copy, Gil 2026-12-01); otherwise
    this machine's own file, as before."""
    from assistant.client_route import hub_for_commands
    from assistant.config import load_config
    from assistant.features.flashcards.store import FlashcardStore
    cfg = load_config()
    hub = hub_for_commands(cfg)
    if hub:
        return RemoteFlashcardStore(hub, getattr(cfg.sync, "api_key", "") or "")
    return FlashcardStore()
