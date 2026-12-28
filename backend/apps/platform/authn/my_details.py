"""Your own details, prefilled with what the console entered.

The app shows this screen the first time someone signs in, before anything else, and again whenever they open it from
their settings. Everything can be left as it is.

- Username and password need the current password. A username chosen the first time doesn't use the month's change.
- A full name or date of birth is changed by a correction someone else checks, as everywhere else: the date of birth
  decides who counts as an adult. Everything else saves at once.
- Family Circle accounts change their username, password, phone and email; the console keeps the rest.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import usernames

OWN = ("preferred_name", "gender", "place_of_birth", "nationality", "occupation", "residence_town", "biography")
CHECKED = ("legal_name", "date_of_birth")
REASON = "Corrected by the person themselves."


def first_time(account) -> bool:
    return account.details_confirmed_at is None and not account.is_console_holder


def _circle(account) -> bool:
    return account.realm == "outside"


def _family(account, request):
    from apps.platform.common.api.family_context import resolve_family_group

    return resolve_family_group(request)


def _waiting(account, fg) -> dict:
    return {c.field: c.new_value for c in account.person.identity_corrections.filter(
        family_group=fg, status="pending", submitted_by=account, field__in=CHECKED).order_by("created_at")}


def _email(account):
    from apps.platform.notifications.models import ContactMethod

    return ContactMethod.objects.filter(account=account, kind=ContactMethod.Kind.EMAIL, is_active=True).order_by("created_at").first()


def show(*, account, request) -> dict:
    person = account.person
    out = {"username": account.username, "former_usernames": usernames.former(account),
           "username_change_from": usernames.next_change_at(account), "first_time": first_time(account)}
    if _circle(account):
        from apps.departments.circle.services import own_profile

        profile = own_profile(account)
        return {**out, "legal_name": person.legal_name, "phone": profile.phone, "email": profile.email}
    contact = _email(account)
    return {**out, **{f: getattr(person, f) or "" for f in OWN}, "legal_name": person.legal_name,
            "date_of_birth": person.date_of_birth.isoformat() if person.date_of_birth else "",
            "waiting": _waiting(account, _family(account, request)),
            "email": contact.address if contact else "", "email_confirmed": bool(contact and contact.verified_at)}


def save(*, account, request, data) -> dict:
    """Save what changed, all of it or none of it, and note that they've seen their details."""
    from .services import _require_password, change_password

    first = first_time(account)
    password, new_password = data.get("password") or "", data.get("new_password") or ""
    username = (data.get("username") or account.username).strip()
    new_password = "" if new_password == password else new_password
    if new_password and getattr(getattr(request, "auth_session", None), "surface", "") == "family_web":
        raise ValidationPlatformError("Passwords can't be changed on the web.")
    if new_password or username != account.username:
        _require_password(account, password, request)  # before anything is saved
    fg = None if _circle(account) else _family(account, request)
    with transaction.atomic():
        sent = _save_circle(account, data) if fg is None else _save_family(account, fg, data)
        if username != account.username:
            account = usernames.change(request=request, account=account, password=password, username=username, at_first_sign_in=first)
        if new_password:
            change_password(request=request, account=account, current_password=password, new_password=new_password)
        if first:
            account.details_confirmed_at = timezone.now()
            account.save(update_fields=["details_confirmed_at", "updated_at"])
    note = "" if fg is None else _add_email(account, data.get("email"))
    account.refresh_from_db()
    return {**show(account=account, request=request), "sent_to_check": sent, "email_note": note}


def _save_circle(account, data) -> list:
    from apps.departments.circle.services import own_profile, update_own_contact

    profile = own_profile(account)
    changed = {f: data[f] for f in ("phone", "email") if f in data and (data[f] or "").strip() != getattr(profile, f)}
    if changed:
        update_own_contact(account=account, phone=changed.get("phone"), email=changed.get("email"))
    return []


def _save_family(account, fg, data) -> list:
    from apps.departments.families import services as families

    person = account.person
    own = {f: data[f] for f in OWN if f in data and (data[f] or "").strip() != (getattr(person, f) or "")}
    if own:
        families.update_own_profile(account=account, data=own)
    waiting, sent = _waiting(account, fg), []
    for field in CHECKED:
        new = str(data.get(field) or "").strip()
        now = getattr(person, field)
        if not new or new == str(now or "") or waiting.get(field) == new:
            continue
        if field in waiting:
            raise ValidationPlatformError(f"Your {field.replace('_', ' ')} is already waiting to be checked.")
        families.submit_correction(account=account, fg=fg, person=person, field=field, new_value=new, reason=REASON)
        sent.append(field)
    return sent


def _add_email(account, address) -> str:
    """Their email is saved after the rest: an email that can't be sent never stops them getting in."""
    from apps.platform.notifications.contacts import add_email
    from apps.platform.notifications.models import ContactMethod

    address = (address or "").strip().lower()
    if not address or ContactMethod.objects.filter(account=account, address=address, is_active=True).exclude(
            verified_at__isnull=True, code_expires_at__isnull=True).exists():
        return ""  # confirmed, or already sent its code
    try:
        add_email(account=account, address=address)
    except ValidationPlatformError as exc:
        return str(getattr(exc, "message", "") or exc)
    return f"We sent a code to {address}. Enter it in your settings to confirm it."
