""""Add link" takes whatever a shared calendar came as (Gil, 2026-12-13).

A team calendar arrived as an embed link, an iframe and a calendar id, and the
box only knew the iCal address people never copy. Ids here are invented: the
repo is public.
"""
import pytest

from assistant.calendar_sync.ics_subscription import normalize_calendar_link as norm

CAL = "abc123def456abc123def456abc123def456abc123def456abc123def456abcd"
FEED = f"https://calendar.google.com/calendar/ical/{CAL}%40group.calendar.google.com/public/basic.ics"


@pytest.mark.parametrize("pasted", [
    f"https://calendar.google.com/calendar/embed?src={CAL}%40group.calendar.google.com&ctz=Asia%2FJerusalem",
    f'<iframe src="https://calendar.google.com/calendar/embed?src={CAL}%40group.calendar.google.com'
    f'&ctz=Asia%2FJerusalem" style="border: 0" width="800" height="600"></iframe>',
    f"https://calendar.google.com/calendar/u/0/embedhelper?src={CAL}%40group.calendar.google.com&ctz=UTC",
    f"{CAL}@group.calendar.google.com",
    f"   {CAL}@group.calendar.google.com\n",
    FEED,
])
def test_every_way_a_google_calendar_is_shared_finds_the_same_feed(pasted):
    assert norm(pasted) == FEED


def test_a_personal_address_is_its_public_feed():
    assert norm("someone@gmail.com").endswith("/someone%40gmail.com/public/basic.ics")


def test_other_providers_and_secret_addresses_are_never_touched():
    secret = f"https://calendar.google.com/calendar/ical/me%40gmail.com/private-{CAL}/basic.ics"
    outlook = "https://outlook.live.com/owa/calendar/x/y/reachcalendar.ics"
    assert norm(secret) == secret and norm(outlook) == outlook


def test_webcal_is_https_and_nonsense_is_left_alone():
    assert norm("webcal://example.org/cal.ics") == "https://example.org/cal.ics"
    assert norm("hello there") == "hello there" and norm("") == ""


def test_the_api_stores_the_feed_not_what_was_pasted(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "cal.db"))
    import assistant.db as _db
    monkeypatch.setattr(_db, "_db_instance", None)
    from assistant.api.server import create_app
    c = create_app().test_client()
    r = c.post("/calendar_sources", json={"kind": "ics_url", "label": "Team",
                                          "url": f"{CAL}@group.calendar.google.com"})
    assert r.status_code == 201
    [row] = [s for s in c.get("/calendar_sources").get_json() if s["label"] == "Team"]
    assert row["url"] == FEED
