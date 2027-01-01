"""What a business answers for itself when it is asked about (places/registry.py).

A business is private when `ownership == "private"`; its owner is `owner_person`. Everyone else asks `is_private` and
`owner_authority` here, so the rule is written once."""

from __future__ import annotations

import hashlib
import uuid

from django.utils import timezone

from apps.departments.places.registry import Kind, register

from . import places_flow
from .models import Business

DELETED = "place_deleted"  # archive_reason of a business hidden by a delete (so a restore finds exactly those)


from .privacy import is_private, owner_authority, owner_of  # noqa: F401


# --- the registry's answers -----------------------------------------------------------------------------------------------


def find(family_group, target_id, deleted=False):
    try:
        uuid.UUID(str(target_id))
    except (ValueError, TypeError):
        return None
    qs = Business.objects.filter(family_group=family_group, id=target_id)
    return qs.filter(is_archived=True, archive_reason=DELETED).first() if deleted else qs.filter(is_archived=False).first()


def managers(business) -> list:
    from .services import _managers

    return _managers(business)


def may_manage(account, business) -> bool:
    from .services import actions_for

    return "manage" in actions_for(account, business)


def others_in(business, person) -> list[str]:
    """What other people still have in it, that must be settled before it can be `person`'s alone."""
    from apps.departments.finance.place_ownership import stops_private

    from .services import active_members

    pid = person.id if person is not None else None
    members = {m.account.person_id for m in active_members(business).select_related("account")} - {pid}
    shares = business.ownership_interests.filter(is_archived=False, ended_on__isnull=True).exclude(verification_status="rejected")
    held = len(members | {i.holder_person_id or i.id for i in shares if pid is None or i.holder_person_id != pid})
    out = [f"{held} other {'person holds' if held == 1 else 'people hold'} a share or a role in it. Settle those first."] if held else []
    out += stops_private(business, person)
    from apps.departments.properties.place import others_in as others_in_property
    from apps.departments.properties.privacy import owned_by

    for p in owned_by(business).filter(is_archived=False):  # they become private with it
        out += [f"{p.name}: {line}" for line in others_in_property(p, person)]
    return out


def blockers(business, action) -> list[str]:
    """Plain sentences for what stops a delete or a change to private."""
    from .models import CommercialContract, SharedService

    out: list[str] = []
    from apps.departments.properties.privacy import owned_by

    owned = list(owned_by(business).filter(is_archived=False).values_list("name", flat=True))
    if owned:
        out.append(f"It still owns {', '.join(owned[:3])}{' and more' if len(owned) > 3 else ''}. Delete those or give them another owner first.")
    if business.finance_entity_id:
        from apps.departments.finance.keepers import balance
        from apps.departments.finance.models import FinancialEntity

        entity = FinancialEntity.objects.filter(id=business.finance_entity_id).first()
        if entity is not None and any(balance(a) > 0 for a in entity.accounts.filter(is_archived=False, parent__isnull=True)
                                      if a.account_type not in a.LIABILITY_TYPES):
            out.append("Money is still held in its accounts. Move it out first.")
    if business.contracts.filter(status=CommercialContract.Status.ACTIVE).exists():
        out.append("It still has active contracts.")
    if SharedService.objects.filter(client=business, terminated_at__isnull=True).exists() or \
            SharedService.objects.filter(provider=business, terminated_at__isnull=True).exists():
        out.append("A shared service with another business is still running.")
    return out


def fingerprint(business) -> str:
    raw = "|".join(str(x) for x in (business.name, business.ownership, business.owner_person_id, business.status, business.review_status))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def hide(business, actor, reason) -> dict:
    cascaded = {"status": business.status}
    business.is_archived, business.archived_at, business.archive_reason = True, timezone.now(), DELETED
    business.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    from .services import _event

    _event(business, actor, "deleted", reason or "")
    return cascaded


def unhide(business, actor, cascaded) -> None:
    business.is_archived, business.archived_at, business.archive_reason = False, None, ""
    business.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    from .services import _event

    _event(business, actor, "restored", "")


def has_history(business) -> bool:
    """Real records mean it is hidden for good and never erased."""
    from apps.departments.places.history import has_records
    from apps.departments.properties.privacy import owned_by

    if business.finance_entity_id or owned_by(business).exists() or business.members.count() > 1:
        return True
    return has_records(business, ignore=("BusinessEvent", "BusinessMember"))


def set_owner(business, person, actor) -> None:
    """A private business changes hands: the new owner runs it, the old owner's place as owner ends."""
    from .models import BusinessMember
    from .services import _event, active_members

    acc = getattr(person, "account", None)
    if acc is None:
        return
    before = business.owner_person
    business.owner_person = person
    business.save(update_fields=["owner_person", "updated_at"])
    mine = active_members(business).filter(account=acc).first()
    if mine is None:
        BusinessMember.objects.create(business=business, account=acc, role=BusinessMember.Role.OWNER, appointed_by=actor)
    elif mine.role != BusinessMember.Role.OWNER:
        mine.role = BusinessMember.Role.OWNER
        mine.save(update_fields=["role", "updated_at"])
    old = getattr(before, "account", None) if before is not None else None
    if old is not None and old.id != acc.id:
        for m in active_members(business).filter(account=old, role=BusinessMember.Role.OWNER):
            m.ended_at, m.ended_by, m.end_reason = timezone.now(), actor, "Handed over"
            m.save()
    _event(business, actor, "owner_changed", f"{getattr(before, 'display_name', '')} -> {person.display_name}")


register(Kind(name="business", label="business", source_type="Business", find=find, is_private=is_private, owner_person=owner_of,
              managers=managers, may_manage=may_manage, blockers=blockers, fingerprint=fingerprint, hide=hide, unhide=unhide,
              has_history=has_history, set_owner=set_owner, others_in=others_in, waiting_registrations=places_flow.waiting_registrations))
