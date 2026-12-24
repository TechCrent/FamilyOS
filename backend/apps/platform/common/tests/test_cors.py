"""The web app runs on another origin: browsers must be allowed to send the
headers it uses."""

import pytest


@pytest.mark.django_db
def test_web_origin_may_send_the_family_header(client):
    r = client.options(
        "/api/v1/tasks/",
        HTTP_ORIGIN="http://localhost:3000",
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type,x-family-group-id",
    )
    allowed = r.headers.get("access-control-allow-headers", "").lower()
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
    for header in ("authorization", "content-type", "x-family-group-id"):
        assert header in allowed


@pytest.mark.django_db
def test_unknown_origins_are_not_allowed(client):
    r = client.options(
        "/api/v1/tasks/",
        HTTP_ORIGIN="https://evil.example",
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-family-group-id",
    )
    assert "access-control-allow-origin" not in r.headers
