"""Unit tests for request size caps and non-echoing date validation errors."""
from __future__ import annotations

import io

import pytest

import assistant.api.server as server
from assistant.features.flashcards import routes as flashcard_routes


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setenv("MACALENDAR_NO_WARMUP", "1")
    flask_app = server.create_app()
    flask_app.config.update(TESTING=True)
    return flask_app


def test_max_content_length_returns_413_when_exceeded(app) -> None:
    assert server.MAX_UPLOAD_BYTES == 64 * 1024 * 1024
    assert app.config["MAX_CONTENT_LENGTH"] == server.MAX_UPLOAD_BYTES

    app.config["MAX_CONTENT_LENGTH"] = 256
    client = app.test_client()
    resp = client.post("/voice/text", data="x" * 1024, content_type="application/json")
    assert resp.status_code == 413


def test_flashcards_import_rejects_oversized_file_without_echoing(app, monkeypatch) -> None:
    assert flashcard_routes.MAX_IMPORT_BYTES == 5 * 1024 * 1024

    monkeypatch.setattr(flashcard_routes, "MAX_IMPORT_BYTES", 128)
    client = app.test_client()
    payload = b"SECRET_FILE_MARKER_" + (b"a" * 200)
    resp = client.post(
        "/flashcards/import",
        data={"file": (io.BytesIO(payload), "secret-filename.yaml")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 413
    body_text = resp.get_data(as_text=True)
    assert "secret-filename" not in body_text
    assert "SECRET_FILE_MARKER" not in body_text


@pytest.mark.parametrize("param", ["date", "week_start"])
def test_events_list_bad_date_does_not_echo_input(app, param: str) -> None:
    client = app.test_client()
    resp = client.get("/events", query_string={param: "<script>x"})
    assert resp.status_code == 400
    body_text = resp.get_data(as_text=True)
    assert "<script>" not in body_text
    assert resp.get_json() == {"error": "dates must be YYYY-MM-DD", "code": 400}
