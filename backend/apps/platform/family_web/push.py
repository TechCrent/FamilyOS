"""Notices to a browser that allows them (ADR 0007).

A push carries nothing at all: the browser's own service only learns that something was sent, and the page shows the
fixed words "You have a new notice" (public/sw.js). So nothing has to be encrypted, and nothing can leak.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.channels import ChannelError
from apps.platform.notifications.models import ContactMethod

from . import gate
from .models import WebPush

# The browsers' own push services. An address anywhere else is refused, so our server can't be sent elsewhere.
SERVICES = re.compile(
    r"(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|([a-z0-9-]+\.)*push\.apple\.com|([a-z0-9-]+\.)*notify\.windows\.com)")
KEEP_SECONDS = 24 * 3600
TOKEN_SECONDS = 12 * 3600
TIMEOUT = 10


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def new_key() -> str:
    return _b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))


def _key():
    raw = settings.WEB_PUSH_KEY
    if not raw:
        return None
    value = int.from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), "big")
    return ec.derive_private_key(value, ec.SECP256R1())


def public_key() -> str:
    """What a browser needs to subscribe; empty until the key is set."""
    key = _key()
    if key is None:
        return ""
    return _b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def _token(key, endpoint: str) -> str:
    where = urlparse(endpoint)
    claims = {"aud": f"{where.scheme}://{where.netloc}", "exp": int(time.time()) + TOKEN_SECONDS, "sub": settings.FAMILY_WEB_ORIGIN}
    body = ".".join(_b64(json.dumps(part, separators=(",", ":")).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = decode_dss_signature(key.sign(body.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{body}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def clean_endpoint(value) -> str:
    text = value.strip() if isinstance(value, str) else ""
    try:
        where = urlparse(text)
        port = where.port
    except ValueError:
        where, port = None, None
    if (where is None or len(text) > 1000 or where.scheme != "https" or port not in (None, 443) or where.username is not None
            or not SERVICES.fullmatch(where.hostname or "")):
        raise ValidationPlatformError("This browser's notices aren't supported.")
    return text


@transaction.atomic
def switch_on(*, account, device, endpoint) -> None:
    endpoint = clean_endpoint(endpoint)
    address = "web:" + hashlib.sha256(endpoint.encode()).hexdigest()
    # One browser, one person: on a shared computer it moves to whoever switched it on last.
    ContactMethod.objects.filter(address=address).exclude(account=account).update(is_active=False, disabled_reason="Used by someone else")
    switch_off(device=device)
    contact, _ = ContactMethod.objects.update_or_create(
        account=account, kind=ContactMethod.Kind.PUSH, address=address,
        defaults={"app": "web", "device": device, "label": device.device_label[:120], "verified_at": timezone.now(),
                  "is_active": True, "disabled_reason": ""})
    WebPush.objects.update_or_create(contact=contact, defaults={"endpoint": endpoint})


def switch_off(*, device) -> None:
    ContactMethod.objects.filter(device=device, app="web").update(is_active=False, disabled_reason="Switched off")


def is_on(*, device) -> bool:
    return ContactMethod.objects.filter(device=device, app="web", is_active=True).exists()


def may_receive(contact) -> bool:
    """Still allowed after the day's session ends, until they sign out, the browser is removed or the web is switched off."""
    return contact.device is not None and contact.device.status == "authorised" and gate.is_allowed(contact.account)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send(contact) -> dict:
    from apps.departments.ops.pause import refuse_outgoing

    refuse_outgoing()
    key, saved = _key(), WebPush.objects.filter(contact=contact).first()
    if key is None or saved is None:
        raise ChannelError("push_not_configured", permanent=True)
    endpoint = clean_endpoint(saved.endpoint)
    request = urllib.request.Request(endpoint, data=b"", method="POST", headers={
        "TTL": str(KEEP_SECONDS), "Urgency": "normal", "Content-Length": "0",
        "Authorization": f"vapid t={_token(key, endpoint)}, k={public_key()}"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT):
            return {"provider": "web"}
    except urllib.error.HTTPError as exc:
        gone = exc.code in (404, 410)
        raise ChannelError("DeviceNotRegistered" if gone else f"http_{exc.code}", permanent=gone or exc.code in (400, 401, 403)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ChannelError(type(exc).__name__) from exc
