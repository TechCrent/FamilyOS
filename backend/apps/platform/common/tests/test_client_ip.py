"""R6: the client's address is taken from X-Forwarded-For only for the proxies we run."""

from django.test import RequestFactory, override_settings

from apps.platform.common.net import client_ip

rf = RequestFactory()


def _req(remote="10.0.0.5", forwarded=None):
    meta = {"REMOTE_ADDR": remote}
    if forwarded is not None:
        meta["HTTP_X_FORWARDED_FOR"] = forwarded
    return rf.get("/", **meta)


@override_settings(TRUSTED_PROXY_COUNT=0)
def test_without_a_proxy_a_forwarded_header_is_ignored():
    # Someone sending the header themselves can't choose the address we record or rate-limit on.
    assert client_ip(_req("203.0.113.9", "1.2.3.4")) == "203.0.113.9"


@override_settings(TRUSTED_PROXY_COUNT=1)
def test_behind_one_proxy_the_address_it_saw_is_used():
    assert client_ip(_req("172.18.0.3", "198.51.100.7")) == "198.51.100.7"


@override_settings(TRUSTED_PROXY_COUNT=1)
def test_behind_one_proxy_a_faked_earlier_entry_is_ignored():
    # The client sent "1.2.3.4" itself; the proxy appended the real address last.
    assert client_ip(_req("172.18.0.3", "1.2.3.4, 198.51.100.7")) == "198.51.100.7"


@override_settings(TRUSTED_PROXY_COUNT=1)
def test_behind_a_proxy_a_missing_or_broken_header_falls_back_to_the_connection():
    assert client_ip(_req("172.18.0.3")) == "172.18.0.3"
    assert client_ip(_req("172.18.0.3", "not-an-address")) == "172.18.0.3"


def test_no_request_means_no_address():
    assert client_ip(None) is None
