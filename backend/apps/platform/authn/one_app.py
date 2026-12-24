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


def remember_phone(device, phone: str) -> None:
    if phone and (device.metadata or {}).get("phone") != phone:
        device.metadata = {**(device.metadata or {}), "phone": phone}
        device.save(update_fields=["metadata", "updated_at"])
