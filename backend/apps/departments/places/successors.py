"""Who takes over a private business or property if its owner dies, leaves or is seriously ill.

The owner names up to three people, in order, for one place or for all their private ones. Each is asked and says yes or no. Naming
someone is never a handover: that starts only after a confirmed death, a departure or a serious illness (handover.py)."""

from __future__ import annotations

import uuid

from django.db import transaction
from django.utils import timezone

from apps.platform.authz.authority import is_minor
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import registry
from .models import PlaceSuccessor

MAX_SUCCESSORS = 3
A = PlaceSuccessor.Answer


# --- people -----------------------------------------------------------------------------------------------------------


def account_of(person):
    """The person's own family app account, or None."""
    from apps.platform.identity.models import UserAccount

    return UserAccount.objects.filter(person=person, realm="family", is_console_holder=False, is_active=True).order_by("created_at").first()


def name_of(person) -> str:
    return person.display_name if person is not None else "Someone"


def eligible(person, family_group) -> bool:
    """Living, an adult, an active member of the family, not recorded as seriously ill, and able to use the app."""
    from apps.departments.families.life_status import is_unavailable
    from apps.platform.authz.authority import is_minor
    from apps.platform.authz.services import has_active_membership

    return bool(person is not None and not is_unavailable(person) and not is_minor(person)
                and has_active_membership(person=person, family_group=family_group) and account_of(person) is not None)


def candidates(owner_person, family_group) -> list[dict]:
    from apps.departments.families.models import FamilyMembership

    ids = FamilyMembership.objects.filter(family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE,
                                          is_archived=False).values_list("person_id", flat=True)
    from apps.platform.identity.models import Person

    out = [{"person_id": str(p.id), "name": p.display_name} for p in Person.objects.filter(id__in=ids).exclude(id=owner_person.id)
           if eligible(p, family_group)]
    return sorted(out, key=lambda c: c["name"].lower())


def _tell(person, title, body, family_group, row=None):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    account = account_of(person)
    if account is None:
        return
    create_notification(recipient=account, department="D06", family_group=family_group, title=title[:255], body=body,
                        locked_preview="Family update", source_object_type="PlaceSuccessor", source_object_id=str(row.id) if row else "",
                        tag=Notification.Tag.FAMILY)


# --- the places a person owns privately -------------------------------------------------------------------------------

_LISTERS: dict = {}


def register_lister(kind_name: str, fn) -> None:
    """fn(family_group, person) -> records that kind holds privately for this person. A new kind adds its own."""
    _LISTERS[kind_name] = fn


def _business_lister(family_group, person):
    from apps.departments.businesses.models import Business

    return list(Business.objects.filter(family_group=family_group, owner_person=person, ownership="private", is_archived=False))


def _property_lister(family_group, person):
    from apps.departments.properties.models import Property

    return list(Property.objects.filter(family_group=family_group, owner_person=person, ownership=Property.Ownership.INDIVIDUAL,
                                        is_archived=False))


register_lister("business", _business_lister)
register_lister("property", _property_lister)


def private_places_of(family_group, person) -> list[tuple[str, object]]:
    """[(kind name, record)] for every private place this person owns. Only kinds the registry knows, and only those it still
    says are private and theirs."""
    registry.load()
    out = []
    for name, kind in registry.kinds().items():
        lister = _LISTERS.get(name)
        if lister is None:
            continue
        for record in lister(family_group, person):
            owner = kind.owner_person(record)
            if kind.is_private(record) and owner is not None and owner.id == person.id:
                out.append((name, record))
    return out


def _owned(account, family_group, target_type, target_id):
    """The record, when it is a private place of this account's person. Anything else reads the same: not found."""
    person = getattr(account, "person", None)
    kind = registry.kind_of(target_type)
    record = kind.find(family_group, target_id) if _is_uuid(target_id) else None
    owner = kind.owner_person(record) if record is not None else None
    if record is None or person is None or owner is None or owner.id != person.id or not kind.is_private(record):
        raise PermissionDeniedError("Not found.")
    return kind, record


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


# --- the line ---------------------------------------------------------------------------------------------------------


def line_for(owner_person, family_group, target_type="", target_id=None) -> tuple[list, bool]:
    """The rows that apply to a place: its own line, else the one for all their private places. Second value: it is the shared one."""
    base = PlaceSuccessor.objects.filter(family_group=family_group, owner=owner_person)
    if target_type and target_id:
        own = list(base.filter(target_type=target_type, target_id=target_id).select_related("person"))
        if own:
            return own, False
    return list(base.filter(target_type="", target_id__isnull=True).select_related("person")), True


def _row(r: PlaceSuccessor) -> dict:
    return {"id": str(r.id), "person_id": str(r.person_id), "name": name_of(r.person), "position": r.position, "answer": r.answer,
            "answer_label": r.get_answer_display()}


def view(*, account, family_group, target_type="", target_id=None) -> dict:
    person = account.person
    if target_type:
        _owned(account, family_group, target_type, target_id)
    rows, for_all = line_for(person, family_group, target_type, target_id)
    return {"rows": [_row(r) for r in rows], "choices": candidates(person, family_group), "for_all": for_all or not target_type}


@transaction.atomic
def set_line(*, account, family_group, person_ids, target_type="", target_id=None) -> dict:
    """Replace the line for one place, or (no target) for every private place. People already on it keep their answer."""
    from apps.departments.places import handover
    from apps.platform.identity.models import Person

    owner = account.person
    if owner is None or is_minor(owner):
        raise PermissionDeniedError("Only an adult names who takes over.")
    if target_type:
        kind, record = _owned(account, family_group, target_type, target_id)
        stop = handover.blocks(target_type, record, "successor")
        if stop:
            raise ValidationPlatformError(stop)
    else:
        target_type, target_id = "", None
    cleaned = []
    for raw in person_ids or []:
        value = str(raw or "").strip()
        if value and value not in cleaned:
            cleaned.append(value)
    if len(cleaned) > MAX_SUCCESSORS:
        raise ValidationPlatformError("Choose up to 3 people, in the order you want them asked.")
    people = []
    for value in cleaned:
        found = Person.objects.filter(id=value).first() if _is_uuid(value) else None
        if found is None or found.id == owner.id or not eligible(found, family_group):
            raise ValidationPlatformError("Choose from the family's living adults who use the app, other than yourself.")
        people.append(found)
    scope = PlaceSuccessor.objects.filter(family_group=family_group, owner=owner, target_type=target_type or "", target_id=target_id)
    kept = {r.person_id: r for r in scope}
    scope.exclude(person__in=people).delete()
    for position, p in enumerate(people, start=1):
        row = kept.get(p.id)
        if row is None:
            row = PlaceSuccessor.objects.create(family_group=family_group, owner=owner, target_type=target_type or "", target_id=target_id,
                                                position=position, person=p)
            _tell(p, f"{name_of(owner)} would like you to take over if needed",
                  "They named you for what they own privately. Open the page to say yes or no. Nothing happens unless something "
                  "serious happens to them.", family_group, row)
        elif row.position != position:
            row.position = position
            row.save(update_fields=["position", "updated_at"])
    return view(account=account, family_group=family_group, target_type=target_type, target_id=target_id)


@transaction.atomic
def answer(*, account, row_id, yes: bool) -> dict:
    row = PlaceSuccessor.objects.select_for_update().filter(id=row_id if _is_uuid(row_id) else None, person=account.person).first()
    if row is None:
        raise PermissionDeniedError("Not found.")
    row.answer, row.answered_at = (A.YES if yes else A.NO), timezone.now()
    row.save(update_fields=["answer", "answered_at", "updated_at"])
    _tell(row.owner, f"{name_of(row.person)} said {'yes' if yes else 'no'}",
          "They will take over if it is ever needed." if yes else "They won't take over. You can name someone else.", row.family_group, row)
    return _row(row)


def asked_of(*, account, family_group) -> list[dict]:
    """Who named me. Only the kind of place is shown, never its name."""
    out = []
    for r in PlaceSuccessor.objects.filter(family_group=family_group, person=account.person).select_related("owner"):
        label = "everything private they own"
        if r.target_type:
            try:
                label = f"a private {registry.kind_of(r.target_type).label}"
            except ValidationPlatformError:
                label = "a private place"
        out.append({"id": str(r.id), "owner": name_of(r.owner), "owner_id": str(r.owner_id), "what": label, "position": r.position,
                    "answer": r.answer, "answer_label": r.get_answer_display()})
    return out


def forget_place(family_group, target_type, target_id) -> None:
    """The place has a new owner or is gone: the old owner's line for it ends."""
    PlaceSuccessor.objects.filter(family_group=family_group, target_type=target_type, target_id=target_id).delete()
