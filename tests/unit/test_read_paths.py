"""Read paths (TASKS 64): hostile query values never echo back, never crash
a route, and a page size is always capped."""
from __future__ import annotations

import pytest

from assistant.api import server

HOSTILE = "<script>x</script>"


@pytest.fixture
def client():
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.mark.parametrize("path", [
    f"/sync/bootstrap?year={HOSTILE}",
    f"/sync/bootstrap?month={HOSTILE}",
    f"/holidays?start={HOSTILE}&end={HOSTILE}",
    f"/events?date={HOSTILE}",
    f"/events?week_start={HOSTILE}",
])
def test_a_bad_value_is_refused_without_repeating_it(client, path):
    resp = client.get(path)
    assert resp.status_code == 400
    assert "<script>" not in resp.get_data(as_text=True)


@pytest.mark.parametrize("path", ["/memory", "/memory/unreviewed", "/workout/sessions"])
@pytest.mark.parametrize("limit", ["x", "-5", "0", "10000000", "1e9", ""])
def test_a_hostile_limit_is_clamped_not_a_crash(client, path, limit):
    resp = client.get(f"{path}?limit={limit}")
    assert resp.status_code == 200


def test_the_clamp_is_inclusive_and_defaults_on_nonsense():
    app = server.create_app()
    with app.test_request_context("/?limit=999999"):
        assert server._clamped_arg("limit", 50) == server.MAX_PAGE
    with app.test_request_context("/?limit=-3"):
        assert server._clamped_arg("limit", 50) == 1
    with app.test_request_context("/?limit=abc"):
        assert server._clamped_arg("limit", 50) == 50
