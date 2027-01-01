"""Circle management in the family app.

An adult member sees the Circle people they are connected through, invites someone by QR code, and asks for a
removal. The console holder decides every invite and every removal; only the console makes or removes accounts."""

from __future__ import annotations

import datetime
import secrets

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import services
from .models import CircleMemberType, CircleProfile, CircleRequest

INVITE_DAYS = 7
MAX_WAITING_INVITES = 5
CRYPTO_PURPOSE = "circle-invite-handoff"
NOT_VALID = "This invite isn't valid."


def _hash(raw: str) -> str:
    from apps.platform.authn.models import hash_token

    return hash_token((raw or "").strip())


def _text(value, name, *, required=True, maximum=200) -> str:
    s = (value or "").strip() if isinstance(value, str) or value is None else str(value).strip()
    if required and not s:
        raise ValidationPlatformError(f"{name} is required.")
    if len(s) > maximum:
        raise ValidationPlatformError(f"{name} is too long.")
    return s


def require_adult_member(account, family_group):
    from apps.departments.families.services import require_member
    from apps.platform.authz.authority import is_minor

    require_member(account, family_group)
    if account.person is None or is_minor(account.person):
        raise PermissionDeniedError("Only adult members manage the circle.")


def _mine(account, family_group):
    """The Circle profiles of the people this member is connected through, or invited."""
    return (CircleProfile.objects.filter(family_group=family_group, account__is_active=True)
            .filter(Q(connected_through=account.person) | Q(invited_by=account)).distinct()
            .select_related("account__person"))


def _name(account) -> str:
    p = account.person
    return (p.preferred_name or p.legal_name) if p else account.username


def _last_active(account):
    from apps.platform.authn.models import RegisteredDevice

    return RegisteredDevice.objects.filter(account=account).aggregate(m=Max("last_seen_at"))["m"]


def my_circle(*, actor, family_group) -> dict:
    require_adult_member(actor, family_group)
    people = []
    for profile in _mine(actor, family_group):
        a = profile.account
        people.append({"account_id": str(a.id), "name": _name(a), "types": [t.name for t in profile.types.all()],
                       "shares": len(services.shared_with(a)), "last_active": _last_active(a),
                       "removal_waiting": CircleRequest.objects.filter(kind=CircleRequest.Kind.REMOVAL, account=a,
                                                                       status=CircleRequest.Status.WAITING).exists()})
    invites = [_request_dict(r) for r in CircleRequest.objects.filter(
        family_group=family_group, requested_by=actor, kind=CircleRequest.Kind.INVITE).order_by("-created_at")[:20]]
    types = [{"id": str(t.id), "name": t.name} for t in services.member_types(family_group, include_retired=False)]
    return {"people": people, "invites": invites, "types": types}


def _activity(account, limit=15) -> list[dict]:
    from apps.platform.audit.models import AuditRecord

    rows = AuditRecord.objects.filter(actor=account, department__in=["D06", "D07"]).order_by("-created_at")[:limit]
    return [{"summary": r.summary, "at": r.created_at} for r in rows]


def person_for_member(*, actor, family_group, account_id) -> dict:
    require_adult_member(actor, family_group)
    profile = _mine(actor, family_group).filter(account_id=account_id).first()
    if profile is None:
        raise PermissionDeniedError("Not found.")
    a = profile.account
    return {"account_id": str(a.id), "name": _name(a), "types": [t.name for t in profile.types.all()],
            "last_active": _last_active(a), "shared": services.shared_with(a), "activity": _activity(a),
            "messages": services.messages_on(a, family_group),
            "removal_waiting": CircleRequest.objects.filter(kind=CircleRequest.Kind.REMOVAL, account=a,
                                                            status=CircleRequest.Status.WAITING).exists()}


def _request_dict(r: CircleRequest, *, for_console=False) -> dict:
    out = {"id": str(r.id), "kind": r.kind, "status": r.status, "name": r.legal_name or (_name(r.account) if r.account_id else ""),
           "created_at": r.created_at, "decided_at": r.decided_at, "expired": bool(r.expires_at and r.expires_at < timezone.now()),
           "opened": r.opened_at is not None}
    if for_console:
        out.update({"requested_by": _name(r.requested_by), "phone": r.phone, "note": r.note, "reason": r.reason,
                    "date_of_birth": str(r.date_of_birth) if r.date_of_birth else None,
                    "types": [{"id": str(t.id), "name": t.name} for t in r.types.all()],
                    "opened_on": r.phone_label, "account_id": str(r.account_id) if r.account_id else None})
    return out


def _console_holders(family_group):
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import manages_family

    return [a for a in UserAccount.objects.filter(is_console_holder=True, is_active=True) if manages_family(a, family_group)]


def _tell_console(family_group, title, request):
    from apps.platform.notifications.services import create_notification

    for holder in _console_holders(family_group):
        create_notification(recipient=holder, department="D02", family_group=family_group, title=title,
                            locked_preview="Circle request", source_object_type="CircleRequest", source_object_id=str(request.id))


def ask_invite(*, actor, family_group, legal_name, phone="", date_of_birth=None, type_ids=(), note="") -> tuple[CircleRequest, str]:
    """A waiting invite and the code for its QR. The code is shown once here; only its hash is kept."""
    require_adult_member(actor, family_group)
    legal_name = _text(legal_name, "Name")
    if CircleRequest.objects.filter(family_group=family_group, requested_by=actor, kind=CircleRequest.Kind.INVITE,
                                    status=CircleRequest.Status.WAITING).count() >= MAX_WAITING_INVITES:
        raise ValidationPlatformError(f"You already have {MAX_WAITING_INVITES} invites waiting.")
    types = list(CircleMemberType.objects.filter(family_group=family_group, id__in=list(type_ids or []), retired_at__isnull=True))
    code = secrets.token_urlsafe(24)
    with transaction.atomic():
        r = CircleRequest.objects.create(family_group=family_group, kind=CircleRequest.Kind.INVITE, requested_by=actor,
                                         legal_name=legal_name, phone=_text(phone, "Phone", required=False, maximum=40),
                                         date_of_birth=date_of_birth or None, note=_text(note, "Note", required=False, maximum=500),
                                         code_hash=_hash(code), expires_at=timezone.now() + datetime.timedelta(days=INVITE_DAYS))
        r.types.set(types)
        services._audit(actor, family_group, "invite_asked", f"{_name(actor)} asked to invite {legal_name}",
                        object_type="CircleRequest", object_id=r.id)
    _tell_console(family_group, f"{_name(actor)} wants to invite {legal_name} to the Circle", r)
    return r, code


def new_code(*, actor, family_group, request_id) -> str:
    """A fresh QR code for a waiting invite that no phone has opened yet (the old one stops working)."""
    r = CircleRequest.objects.filter(id=request_id, family_group=family_group, requested_by=actor,
                                     kind=CircleRequest.Kind.INVITE, status=CircleRequest.Status.WAITING).first()
    if r is None or r.opened_at is not None:
        raise PermissionDeniedError("Not found.")
    code = secrets.token_urlsafe(24)
    r.code_hash, r.expires_at = _hash(code), timezone.now() + datetime.timedelta(days=INVITE_DAYS)
    r.save(update_fields=["code_hash", "expires_at", "updated_at"])
    return code


def ask_removal(*, actor, family_group, account_id, reason) -> CircleRequest:
    require_adult_member(actor, family_group)
    profile = _mine(actor, family_group).filter(account_id=account_id).first()
    if profile is None:
        raise PermissionDeniedError("Not found.")
    reason = _text(reason, "Reason", maximum=500)
    if CircleRequest.objects.filter(kind=CircleRequest.Kind.REMOVAL, account=profile.account, status=CircleRequest.Status.WAITING).exists():
        raise ValidationPlatformError("A removal is already waiting for the console.")
    r = CircleRequest.objects.create(family_group=family_group, kind=CircleRequest.Kind.REMOVAL, requested_by=actor,
                                     account=profile.account, reason=reason)
    services._audit(actor, family_group, "removal_asked", f"{_name(actor)} asked to remove {_name(profile.account)}",
                    object_type="CircleRequest", object_id=r.id)
    _tell_console(family_group, f"{_name(actor)} asks to remove {_name(profile.account)} from the Circle", r)
    return r


def withdraw(*, actor, family_group, request_id) -> CircleRequest:
    r = CircleRequest.objects.filter(id=request_id, family_group=family_group, requested_by=actor,
                                     status=CircleRequest.Status.WAITING).first()
    if r is None:
        raise PermissionDeniedError("Not found.")
    r.status, r.code_hash = CircleRequest.Status.WITHDRAWN, ""
    r.save(update_fields=["status", "code_hash", "updated_at"])
    return r


# --- the console ---------------------------------------------------------------------------------


def waiting_for_console(*, actor, family_group) -> list[dict]:
    services.require_console(actor, family_group)
    return [_request_dict(r, for_console=True) for r in CircleRequest.objects.filter(
        family_group=family_group, status=CircleRequest.Status.WAITING).select_related("requested_by__person", "account__person")]


def decide(*, actor, family_group, request_id, approve: bool, username="", date_of_birth=None, type_ids=None, note="") -> CircleRequest:
    from apps.platform.common import crypto

    services.require_console(actor, family_group)
    with transaction.atomic():
        r = CircleRequest.objects.select_for_update().filter(id=request_id, family_group=family_group,
                                                             status=CircleRequest.Status.WAITING).first()
        if r is None:
            raise PermissionDeniedError("Not found.")
        if approve and r.kind == CircleRequest.Kind.INVITE:
            if r.expires_at and r.expires_at < timezone.now():
                raise ValidationPlatformError("This invite has expired. Ask the member for a new one.")
            types = [str(t) for t in (type_ids if type_ids is not None else r.types.values_list("id", flat=True))]
            account, handoff = services.invite(actor=actor, family_group=family_group, username=_text(username, "Username", maximum=150),
                                               legal_name=r.legal_name, date_of_birth=date_of_birth or r.date_of_birth,
                                               type_ids=types, connected_ids=[str(r.requested_by.person_id)], phone=r.phone)
            CircleProfile.objects.filter(account=account).update(invited_by=r.requested_by)
            r.account, r.handoff_encrypted = account, crypto.encrypt(handoff, CRYPTO_PURPOSE)
            if r.phone_hash:
                _approve_invited_phone(r, account)
        elif approve:
            remove_person(actor=actor, family_group=family_group, account=r.account, reason=r.reason)
        r.status = CircleRequest.Status.APPROVED if approve else CircleRequest.Status.REFUSED
        r.decided_by, r.decided_at, r.decision_note = actor, timezone.now(), _text(note, "Note", required=False, maximum=500)
        if not approve:
            r.code_hash = ""
        r.save()
    from apps.platform.notifications.services import create_notification

    verb = "approved" if approve else "refused"
    what = f"inviting {r.legal_name}" if r.kind == CircleRequest.Kind.INVITE else f"removing {_name(r.account)}"
    create_notification(recipient=r.requested_by, department="D02", family_group=family_group,
                        title=f"The console {verb} {what}", locked_preview="Circle request",
                        source_object_type="CircleRequest", source_object_id=str(r.id))
    return r


def _approve_invited_phone(r, account) -> None:
    """The console saw which phone scanned the invite, so approving the invite approves that phone too. A phone that
    scans later waits for its own approval, like any other."""
    from apps.platform.authn.models import RegisteredDevice

    device = RegisteredDevice.objects.create(account=account, device_fingerprint_hash=r.phone_hash,
                                             device_label=r.phone_label or "Unnamed device")
    device.mark_authorised(method="approved_with_invite")


def remove_person(*, actor, family_group, account, reason) -> None:
    """End everything shared with a Circle person, sign them out everywhere and turn the account off."""
    from apps.platform.authn.models import AuthSession, RegisteredDevice

    services.require_console(actor, family_group)
    if account is None or account.realm != "outside":
        raise PermissionDeniedError("Not found.")
    for share in services.shared_with(account):
        services.take_back(actor=actor, family_group=family_group, kind=share["kind"], share_id=share["id"],
                           reason=reason or "Removed from the Circle")
    services.end_private_shares(actor, account)
    for session in AuthSession.objects.filter(account=account, is_active=True):
        session.revoke()
    for device in RegisteredDevice.objects.filter(account=account).exclude(status=RegisteredDevice.Status.REVOKED):
        device.revoke("Removed from the Circle")
    account.is_active = False
    account.save(update_fields=["is_active", "updated_at"])
    services._audit(actor, family_group, "person_removed", f"{account.username} removed from the Circle", object_id=account.id)


# --- the invited phone (no account yet) ----------------------------------------------------------


def open_invite(*, code, device_fingerprint, device_label="") -> dict:
    """The Circle app on the invited phone. The first phone to open an invite is the only one it works on. Once the
    console approves, that phone gets the username and sign-in code, once."""
    from apps.platform.common import crypto

    fingerprint = (device_fingerprint or "").strip()
    if not (code or "").strip() or not fingerprint:
        raise PermissionDeniedError(NOT_VALID)
    with transaction.atomic():
        r = CircleRequest.objects.select_for_update().filter(code_hash=_hash(code), kind=CircleRequest.Kind.INVITE).first()
        if r is None or r.status in (CircleRequest.Status.WITHDRAWN,) or (r.expires_at and r.expires_at < timezone.now()
                                                                           and r.status == CircleRequest.Status.WAITING):
            raise PermissionDeniedError(NOT_VALID)
        phone = _hash(fingerprint)
        if not r.phone_hash:
            r.phone_hash, r.phone_label, r.opened_at = phone, _text(device_label, "Device", required=False, maximum=120), timezone.now()
            r.save(update_fields=["phone_hash", "phone_label", "opened_at", "updated_at"])
        elif r.phone_hash != phone:
            raise PermissionDeniedError(NOT_VALID)
        if r.status == CircleRequest.Status.REFUSED:
            return {"status": "refused"}
        if r.status == CircleRequest.Status.WAITING:
            return {"status": "waiting", "name": r.legal_name}
        if not r.handoff_encrypted:  # collected already
            return {"status": "done", "username": r.account.username if r.account_id else ""}
        handoff = crypto.decrypt(r.handoff_encrypted, CRYPTO_PURPOSE)
        r.handoff_encrypted, r.collected_at, r.code_hash = "", timezone.now(), ""
        r.save(update_fields=["handoff_encrypted", "collected_at", "code_hash", "updated_at"])
        return {"status": "approved", "username": r.account.username, "handoff_code": handoff}
