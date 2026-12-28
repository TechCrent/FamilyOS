"""Notices in a browser, which carry nothing (ADR 0007)."""

import base64
import json
import re
import urllib.error

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from django.utils import timezone

from apps.platform.authn.models import AuthSession
from apps.platform.family_web import push, services
from apps.platform.notifications import contacts
from apps.platform.notifications.channels import ChannelError
from apps.platform.notifications.models import ContactMethod, Notification, NotificationDelivery

from .test_family_web import URL, _account, _join, _web, ama, holder  # noqa: F401 - fixtures

pytestmark = pytest.mark.django_db
PUSH_AT = "https://web.push.apple.com/QExampleOnly"


@pytest.fixture
def _key(settings):
    settings.WEB_PUSH_KEY = push.new_key()


@pytest.mark.parametrize("bad", [
    None, 5, "", "http://web.push.apple.com/x", "https://example.com/x", "https://web.push.apple.com.evil.com/x", "https://127.0.0.1/x",
    "https://web.push.apple.com:8443/x", "https://a@web.push.apple.com/x", "https://[bad/x", "https://evil.com/#web.push.apple.com",
])
def test_notices_only_go_to_the_browsers_own_services(holder, ama, bad, _key):  # noqa: F811
    page, *_ = _join(holder, ama)
    assert page.call("POST", URL + "push/", {"endpoint": bad}).status_code == 400


def _notice(account, family_group):
    return Notification.objects.create(recipient=account, title="Someone died", body="Private words", department="D01", family_group=family_group)


def test_a_notice_carries_nothing_and_is_signed_by_us(holder, ama, family_group, _key, monkeypatch):  # noqa: F811
    page, *_ = _join(holder, ama)
    assert page.call("POST", URL + "push/", {"endpoint": PUSH_AT}).json() == {"on": True}
    sent = []

    class _Opener:
        def open(self, request, timeout):
            sent.append(request)
            import contextlib
            return contextlib.nullcontext()

    monkeypatch.setattr(push.urllib.request, "build_opener", lambda *a: _Opener())
    [target] = contacts.push_targets(_notice(ama, family_group), _prefs(ama))
    push.send(target)
    request = sent[0]
    assert request.full_url == PUSH_AT and request.data == b""
    token, key = re.fullmatch(r"vapid t=(\S+), k=(\S+)", request.get_header("Authorization")).groups()
    head, claims, signature = token.split(".")

    def raw(x):
        return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))

    s = raw(signature)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw(key))
    public.verify(encode_dss_signature(int.from_bytes(s[:32], "big"), int.from_bytes(s[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    assert json.loads(raw(claims))["aud"] == "https://web.push.apple.com"


def test_a_notice_goes_out_by_the_usual_route(holder, ama, family_group, _key, monkeypatch):  # noqa: F811
    page, *_ = _join(holder, ama)
    page.call("POST", URL + "push/", {"endpoint": PUSH_AT})
    sent = []
    monkeypatch.setattr(push, "send", lambda contact: sent.append(contact.address) or {"provider": "web"})
    delivery = NotificationDelivery.objects.create(notification=_notice(ama, family_group), channel="push")
    contacts.send_delivery(delivery)
    delivery.refresh_from_db()
    assert len(sent) == 1 and sent[0].startswith("web:")
    assert delivery.status not in ("failed", "queued"), delivery.status


def _prefs(account):
    from apps.platform.notifications.services import get_or_create_preferences

    return get_or_create_preferences(account=account)


@pytest.mark.parametrize("how", ["sign out", "switched off", "browser removed", "all off"])
def test_notices_stop(holder, ama, family_group, _key, how):  # noqa: F811
    page, *_ = _join(holder, ama)
    page.call("POST", URL + "push/", {"endpoint": PUSH_AT})
    notice = _notice(ama, family_group)
    AuthSession.objects.filter(id=page.session_id).update(last_activity_at=timezone.now())
    assert len(contacts.push_targets(notice, _prefs(ama))) == 1
    if how == "sign out":
        page.call("POST", "/api/v1/auth/logout/")
    elif how == "switched off":
        page.call("DELETE", URL + "push/")
    elif how == "browser removed":
        AuthSession.objects.get(id=page.session_id).device.__class__.objects.filter(account=ama).update(status="revoked")
    else:
        services.set_access(holder=holder, account=ama, enabled=False)
    assert contacts.push_targets(notice, _prefs(ama)) == []


def test_a_shared_computers_notices_move_to_the_next_person(holder, ama, family_group, _key):  # noqa: F811
    kofi = _account("kofi", family_group)
    services.set_access(holder=holder, account=kofi, enabled=True)
    (page, *_), (other, *_) = _join(holder, ama), _join(holder, kofi)
    page.call("POST", URL + "push/", {"endpoint": PUSH_AT})
    other.call("POST", URL + "push/", {"endpoint": PUSH_AT})
    assert list(ContactMethod.objects.filter(app="web", is_active=True).values_list("account__username", flat=True)) == ["kofi"]


def test_a_browser_that_left_is_not_tried_again(holder, ama, _key, monkeypatch):  # noqa: F811
    page, *_ = _join(holder, ama)
    page.call("POST", URL + "push/", {"endpoint": PUSH_AT})

    class _Gone:
        def open(self, request, timeout):
            raise urllib.error.HTTPError(PUSH_AT, 410, "Gone", None, None)

    monkeypatch.setattr(push.urllib.request, "build_opener", lambda *a: _Gone())
    with pytest.raises(ChannelError) as failed:
        push.send(ContactMethod.objects.get(app="web"))
    assert failed.value.permanent and str(failed.value) == "DeviceNotRegistered"


def test_without_the_key_the_page_says_so(settings, holder, ama):  # noqa: F811
    settings.WEB_PUSH_KEY = ""
    page, *_ = _join(holder, ama)
    assert page.call("GET", URL + "push/").json() == {"key": "", "on": False}
