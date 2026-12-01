"""The Mac's flashcards live on the hub (Gil, 2026-12-01: one copy). The
remote store drives the hub's own /flashcards routes, here a real app in this
process behind a fake `requests`. Invented, neutral cards only."""
from __future__ import annotations

import io
import os

import pytest
import requests

from assistant.features.flashcards import remote
from assistant.features.flashcards.store import FlashcardError

HUB = "http://hub.invalid:8080"


class _Resp:
    def __init__(self, r):
        self.status_code = r.status_code
        self.content = r.get_data()
        self._r = r

    def json(self):
        return self._r.get_json()


@pytest.fixture
def hub(tmp_path, monkeypatch):
    """A hub with its own flashcards file, reached through `requests`."""
    monkeypatch.setenv("MACALENDAR_FLASHCARDS", str(tmp_path / "hub" / "flashcards.db"))
    from assistant.api.server import create_app
    client = create_app().test_client()
    calls = []

    def fake(method, url, json=None, files=None, data=None, headers=None, timeout=None):
        assert url.startswith(HUB)
        path = url[len(HUB):]
        calls.append((method, path))
        if files:
            name, body = files["file"]
            form = {"file": (io.BytesIO(body), name), **(data or {})}
            return _Resp(client.open(path, method=method, data=form, content_type="multipart/form-data"))
        return _Resp(client.open(path, method=method, json=json))
    monkeypatch.setattr(requests, "request", fake)
    return client, calls


@pytest.fixture
def store(tmp_path, hub):
    return remote.RemoteFlashcardStore(HUB, base=str(tmp_path / "mac"))


DECK = {"subject": "Colours", "set": "Colour words",
        "cards": [{"type": "basic", "front": "red", "back": "rouge"},
                  {"type": "basic", "front": "blue", "back": "bleu"}]}


def _import(store, tmp_path, doc=DECK, name="colours.yaml"):
    import yaml
    p = tmp_path / name
    p.write_text(yaml.safe_dump(doc, allow_unicode=True))
    return store.import_path(str(p))


def test_a_deck_made_on_the_mac_is_the_hubs_deck(store, tmp_path, hub):
    client, _ = hub
    got = _import(store, tmp_path)
    assert got[0]["set"] == "Colour words" and got[0]["added"] == 2
    lib = client.get("/flashcards").get_json()["subjects"]       # the hub's own view
    assert [s["name"] for s in lib[0]["sets"]] == ["Colour words"]
    assert store.library() == lib


def test_studying_on_the_mac_moves_the_hubs_schedule(store, tmp_path, hub):
    client, _ = hub
    set_id = _import(store, tmp_path)[0]["set_id"]
    queue = store.study([set_id], limit=5)
    assert queue
    first = queue[0]
    store.review(first["card_id"], first.get("item") or "", 3)
    again = client.post("/flashcards/study", json={"set_ids": [set_id], "limit": 5}).get_json()["queue"]
    assert first["card_id"] not in [q["card_id"] for q in again]   # the hub scheduled it


def test_sets_subjects_and_archive_go_through_the_hub(store, tmp_path, hub):
    client, calls = hub
    sid = store.subject_id("Shapes")
    set_id = store.create_set(sid, "Shape words", dir="ltr")
    store.update_set(set_id, name="Shapes and sizes")
    store.set_archived("set", set_id, True)
    assert client.get(f"/flashcards/sets/{set_id}").get_json()["name"] == "Shapes and sizes"
    store.rename_subject(sid, "Geometry")
    store.reset_progress(set_id)
    doc = store.export_doc(set_id)
    assert doc["set"] == "Shapes and sizes"
    store.delete_set(set_id)
    store.delete_subject(sid)
    assert ("DELETE", f"/flashcards/subjects/{sid}") in calls


def test_pictures_beside_a_set_file_go_up_with_it_and_come_back_cached(store, tmp_path, hub):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "dot.png").write_bytes(b"\x89PNG fake picture")
    doc = {"subject": "Colours", "set": "With a picture",
           "cards": [{"type": "image", "image": "images/dot.png", "back": "un point"}]}
    set_id = _import(store, tmp_path, doc, "pic.yaml")[0]["set_id"]
    path = store.media_path(set_id, "images/dot.png")
    assert open(path, "rb").read() == b"\x89PNG fake picture"
    assert path.startswith(store.media_dir)


def test_the_macs_inbox_is_uploaded_and_filed(store, tmp_path, hub):
    import yaml
    os.makedirs(store.inbox_dir)
    with open(os.path.join(store.inbox_dir, "colours.yaml"), "w") as f:
        yaml.safe_dump(DECK, f)
    with open(os.path.join(store.inbox_dir, "broken.yaml"), "w") as f:
        f.write("cards: [")
    got = store.import_inbox()
    assert {r["file"] for r in got} == {"colours.yaml", "broken.yaml"}
    assert os.listdir(os.path.join(store.inbox_dir, "imported"))[0].endswith("colours.yaml")
    assert any(n.endswith("broken.yaml") for n in os.listdir(os.path.join(store.inbox_dir, "failed")))


def test_away_from_the_hub_every_call_says_so_and_nothing_is_written_here(tmp_path, monkeypatch):
    def down(*a, **k):
        raise requests.exceptions.ConnectionError("refused")
    monkeypatch.setattr(requests, "request", down)
    s = remote.RemoteFlashcardStore(HUB, base=str(tmp_path / "mac"))
    with pytest.raises(FlashcardError, match="main computer"):
        s.library()
    os.makedirs(s.inbox_dir)
    (tmp_path / "mac" / "flashcards_inbox" / "c.yaml").write_text("subject: S\nset: T\ncards: []\n")
    with pytest.raises(FlashcardError):
        s.import_inbox()
    assert os.listdir(s.inbox_dir) == ["c.yaml"]                 # left for next time


def test_a_replica_uses_the_hubs_decks_and_a_hub_its_own(monkeypatch):
    from assistant import client_route
    from assistant.features.flashcards.store import FlashcardStore
    monkeypatch.setattr(client_route, "hub_for_commands", lambda cfg: HUB)
    assert isinstance(remote.for_this_machine(), remote.RemoteFlashcardStore)
    monkeypatch.setattr(client_route, "hub_for_commands", lambda cfg: None)
    assert isinstance(remote.for_this_machine(), FlashcardStore)
