"""What a property answers for itself when it is asked about (places/registry.py).

Individually owned = private (the owner is `owner_person`). Collectively owned = family. Business-owned follows its business:
private when that business is private, with the same owner. Everyone else asks `is_private` and `owner_of` here."""

from __future__ import annotations

import hashlib
import uuid
from decimal import Decimal

from django.utils import timezone

from apps.departments.places.registry import Kind, register

from . import places_flow
from .models import Property

DELETED = "place_deleted"
from .privacy import business_of, choice_of, is_private, owner_of  # noqa: F401


# --- the registry's answers -----------------------------------------------------------------------------------------------


def find(family_group, target_id, deleted=False):
    try:
        uuid.UUID(str(target_id))
    except (ValueError, TypeError):
        return None
    qs = Property.objects.filter(family_group=family_group, id=target_id)
    return qs.filter(is_archived=True, archive_reason=DELETED).first() if deleted else qs.filter(is_archived=False).first()


def managers(prop) -> list:
    from .services import _owners

    if is_private(prop):
        owner = owner_of(prop)
        acc = getattr(owner, "account", None) if owner is not None else None
        return [acc] if acc is not None and acc.is_active else []
    return _owners(prop)


def may_manage(account, prop) -> bool:
    from .services import actions_for

    return "owner" in actions_for(account, prop)


def others_in(prop, person) -> list[str]:
    """What other people still have in it, that must be settled before it can be `person`'s alone."""
    from apps.departments.finance.place_ownership import stops_private

    from .services import active_grants

    pid = person.id if person is not None else None
    grants = {g.grantee.person_id for g in active_grants(prop).select_related("grantee")} - {pid}
    shares = prop.interests.filter(is_archived=False, effective_to__isnull=True).exclude(verification_status="rejected")
    held = len(grants | {i.holder_person_id or i.id for i in shares if pid is None or i.holder_person_id != pid})
    out = [f"{held} other {'person holds' if held == 1 else 'people hold'} a share or a role in it. Settle those first."] if held else []
    from .operating import LIVE

    if prop.operators.filter(status__in=LIVE).exists():
        out.append("A business runs it, or has been offered to. End that first.")
    return out + stops_private(prop, person)


def blockers(prop, action) -> list[str]:
    from .models import MaintenanceRequest, Tenancy
    from .services import statement

    out: list[str] = []
    live = prop.tenancies.filter(status__in=[Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE])
    if live.exists():
        out.append("It has tenants.")
    if any(Decimal(statement(t)["arrears"]) > 0 for t in prop.tenancies.exclude(status=Tenancy.Status.DRAFT)):
        out.append("Rent is still unpaid.")
    if any(Decimal(statement(t)["deposit_held"]) > (t.deposit_returned or 0) for t in prop.tenancies.exclude(status=Tenancy.Status.DRAFT)):
        out.append("A deposit is still held.")
    if prop.maintenance.exclude(status__in=[MaintenanceRequest.Status.VERIFIED, MaintenanceRequest.Status.CANCELLED,
                                                      MaintenanceRequest.Status.REJECTED]).exists():
        out.append("There are repairs that are not finished.")
    from apps.departments.households.models import HouseholdProperty

    if HouseholdProperty.objects.filter(property=prop, ended_on__isnull=True).exclude(household__status="archived").exists():
        out.append("A household lives there. Mark them as moved out first.")
    from .parts import HOLDS

    for fn in HOLDS:
        out += fn(prop, None)
    if prop.finance_entity_id:
        from apps.departments.finance.keepers import balance
        from apps.departments.finance.models import FinancialEntity

        entity = FinancialEntity.objects.filter(id=prop.finance_entity_id).first()
        if entity is not None and any(balance(a) > 0 for a in entity.accounts.filter(is_archived=False, parent__isnull=True)
                                      if a.account_type not in a.LIABILITY_TYPES):
            out.append("Money is still held in its accounts. Move it out first.")
    return out


def fingerprint(prop) -> str:
    raw = "|".join(str(x) for x in (prop.name, prop.ownership, prop.owner_person_id, prop.business_id, prop.status, prop.review_status))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def hide(prop, actor, reason) -> dict:
    cascaded = {"status": prop.status}
    prop.is_archived, prop.archived_at, prop.archive_reason = True, timezone.now(), DELETED
    prop.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    from .services import _event

    _event(prop, actor, "deleted", reason or "")
    return cascaded


def unhide(prop, actor, cascaded) -> None:
    prop.is_archived, prop.archived_at, prop.archive_reason = False, None, ""
    prop.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    from .services import _event

    _event(prop, actor, "restored", "")


def has_history(prop) -> bool:
    """Real records mean it is hidden for good and never erased."""
    from apps.departments.places.history import has_records

    return bool(prop.finance_entity_id) or has_records(prop, ignore=("PropertyEvent",))


def set_owner(prop, person, actor) -> None:
    """A private property changes hands (a business-owned one follows its business, so nothing changes here)."""
    from .services import _event

    if prop.ownership != Property.Ownership.INDIVIDUAL:
        return
    before = prop.owner_person
    prop.owner_person = person
    prop.save(update_fields=["owner_person", "updated_at"])
    _event(prop, actor, "owner_changed", f"{getattr(before, 'display_name', '')} -> {person.display_name}")
    from .operating import new_owner

    new_owner(prop)


register(Kind(name="property", label="property", source_type="Property", find=find, is_private=is_private, owner_person=owner_of,
              managers=managers, may_manage=may_manage, blockers=blockers, fingerprint=fingerprint, hide=hide, unhide=unhide,
              has_history=has_history, set_owner=set_owner, others_in=others_in, waiting_registrations=places_flow.waiting_registrations))
