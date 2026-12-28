"""One of the family app or Family Circle per phone. The apps block it themselves; this is the
server's half. Both apps send the same phone id in X-Phone-Id (Android gives apps signed with one key the same id);
only its hash is kept, on the device record."""

from __future__ import annotations

from apps.platform.common.exceptions import PermissionDeniedError

REFUSED = "This app can't be used on this phone."


def phone_hash(request) -> str:
    from .models import hash_token

    raw = (request.META.get("HTTP_X_PHONE_ID", "") if request is not None else "").strip()[:128]
    return hash_token(raw) if raw else ""


def _side(account) -> str:
    return "circle" if getattr(account, "realm", "family") == "outside" else "family"


def refuse_other_app(request, account) -> str:
    """Refuse when the other app's account uses this phone. Returns the phone's hash ("" when the app sent none)."""
    from .models import RegisteredDevice

    phone = phone_hash(request)
    if not phone or getattr(account, "is_console_holder", False):
        return phone
    others = (RegisteredDevice.objects.filter(metadata__phone=phone)
              .exclude(status=RegisteredDevice.Status.REVOKED).exclude(account=account).select_related("account"))
    if any(_side(d.account) != _side(account) and not d.account.is_console_holder for d in others):
        raise PermissionDeniedError(REFUSED)
    return phone


def earlier_install(device):
    """The same person's earlier entry for this same phone, when this one looks like the app put back on it
    ("Same phone, reinstalled"), or None.

    A HINT ONLY. The phone id comes from the app, so anyone holding the password could send someone else's id.
    So it only ever points at a phone of the SAME account that is still approved (never a refused, signed-out or
    blocked one, so no easy way back for those), it is ignored when the two report different platforms, and it
    changes nothing by itself: the console holder still approves the new phone by hand. Phones of other accounts
    never match. The family app and Circle sign in with different kinds of account, and FamilyAI sends no phone id,
    so those apps are never merged with each other."""
    from .models import RegisteredDevice

    phone = (device.metadata or {}).get("phone")
    if not phone or device.status != RegisteredDevice.Status.PENDING:
        return None
    for old in (RegisteredDevice.objects.filter(account_id=device.account_id, metadata__phone=phone,
                                                status=RegisteredDevice.Status.AUTHORISED)
                .exclude(id=device.id).order_by("-last_seen_at", "-created_at")):
        if old.web_links.exists():
            continue
        if old.platform and device.platform and old.platform != device.platform:
            continue
        return old
    return None


def remember_phone(device, phone: str) -> None:
    if phone and (device.metadata or {}).get("phone") != phone:
        device.metadata = {**(device.metadata or {}), "phone": phone}
        device.save(update_fields=["metadata", "updated_at"])
