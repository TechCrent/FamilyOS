"""Registering a property, its review, its details, its status and its parts."""

from __future__ import annotations

from apps.departments.businesses import reviewing
from apps.departments.businesses.privacy import owner_authority
from apps.platform.activity.services import publish_activity_event
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import Q

from . import privacy as pv
from .models import Property, PropertyComponent
from .access import P, R, REVIEW_CODES, _business_manager, _date, _event, _may_review, _money, _notify, _review_parties, _uuid, actions_for, require


# --- registration (§2) -------------------------------------------------------------------------


DETAIL_FIELDS = ("description", "country", "region", "district", "city", "locality", "address_line", "title_reference",
                 "parcel_reference", "acquisition_method", "condition", "area_unit")


def find_duplicates(family_group, name, city="", title_reference="", exclude=None, account=None):
    """Properties that look like this one. A private one is counted only when `account` may see it, so a warning never says
    that someone else's private property exists (with no account given, private ones are left out)."""
    q = Q(name__iexact=(name or "").strip(), city__iexact=(city or "").strip())
    if (title_reference or "").strip():
        q |= Q(title_reference__iexact=title_reference.strip())
    qs = Property.objects.filter(family_group=family_group, is_archived=False).filter(q).exclude(status=P.REJECTED)
    if exclude is not None:
        qs = qs.exclude(id=exclude.id)
    found = [p for p in qs if not pv.is_private(p) or (account is not None and "basic" in actions_for(account, p))]
    return Property.objects.filter(id__in=[p.id for p in found])


def propose_property(*, account, family_group, name: str, confirm_duplicate=False, **fields) -> Property:
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("name is required.")
    choice = {"private": Property.Ownership.INDIVIDUAL, "family": Property.Ownership.COLLECTIVE, "business": Property.Ownership.BUSINESS}
    if fields.get("ownership_choice") and fields["ownership_choice"] not in choice:
        raise ValidationPlatformError("Say whether it is private, a family property or a business's.")
    ownership = choice.get(fields.get("ownership_choice")) or fields.get("ownership") or Property.Ownership.COLLECTIVE
    if ownership not in Property.Ownership.values:
        raise ValidationPlatformError("Say who owns it: an individual, the family, or a business.")
    ptype = fields.get("property_type") or Property.PropertyType.RESIDENTIAL
    if ptype not in Property.PropertyType.values:
        raise ValidationPlatformError("Unknown property type.")
    if not confirm_duplicate and find_duplicates(family_group, name, fields.get("city"), fields.get("title_reference"), account=account).exists():
        err = ValidationPlatformError("A property with this name and town, or this title reference, is already registered. "
                                      "Check it isn't the same one; confirm to register it anyway.")
        err.code = "possible_duplicate"
        raise err
    business_id = None
    if ownership == Property.Ownership.BUSINESS and fields.get("business_id"):
        if not _business_manager(account, fields["business_id"]):
            raise ValidationPlatformError("Only the business's owner or administrators register property for it.")
        business_id = fields["business_id"]
    owner_person = None
    if ownership == Property.Ownership.INDIVIDUAL:
        console = getattr(account, "is_console_holder", False)
        if console and fields.get("owner_person") is None:
            raise ValidationPlatformError("Choose the family member who owns this property. The console can't own it.")
        owner_person = fields.get("owner_person") or account.person
        if not has_active_membership(person=owner_person, family_group=family_group):
            raise ValidationPlatformError("The owner must be a family member.")
        if console:
            from apps.platform.authz.authority import is_minor

            owner_account = getattr(owner_person, "account", None)
            if owner_account is None or getattr(owner_account, "is_console_holder", False) or is_minor(owner_person):
                raise ValidationPlatformError("The owner must be an adult family member with an account.")
        elif owner_authority(account, owner_person, family_group) not in ("owner", "guardian"):
            raise ValidationPlatformError("You can register a private property for yourself, or for a child you look after.")
    from apps.departments.businesses.models import Business

    biz = Business.objects.filter(id=business_id).first() if business_id else None
    private = ownership == Property.Ownership.INDIVIDUAL or bool(biz is not None and biz.ownership == "private")
    prop = Property(family_group=family_group, name=name, property_type=ptype, ownership=ownership, owner_person=owner_person,
                    proposed_by=account, business_id=business_id,
                    status=P.ACTIVE if private else P.PROPOSED, review_status=R.APPROVED if private else R.PENDING)
    for f in DETAIL_FIELDS:
        if fields.get(f):
            setattr(prop, f, str(fields[f]).strip())
    for f in ("latitude", "longitude", "land_area"):
        if fields.get(f) not in (None, ""):
            try:
                setattr(prop, f, Decimal(str(fields[f])))
            except InvalidOperation as exc:
                raise ValidationPlatformError(f"{f.replace('_', ' ').capitalize()} must be a number.") from exc
    prop.acquired_on = _date(fields.get("acquired_on"), "acquisition date", required=False)
    from . import places_flow

    with transaction.atomic():
        prop.save()
        if private:
            _event(prop, account, "registered_private", "Registered as private. Nobody needs to approve it.", "", P.ACTIVE)
        else:
            _event(prop, account, "proposed", "Submitted for review. This does not establish ownership.", "", P.PROPOSED)
            if reviewing.reviewers(family_group, REVIEW_CODES, allow_adult=True, **_review_parties(prop))[1] != reviewing.CONSOLE_ALONE:
                places_flow.ask_register(prop, account)
    if owner_person is not None and owner_person.id != account.person_id and getattr(owner_person, "account", None) is not None:
        _notify([owner_person.account], prop, f"{prop.name} was registered for you.")
    if ownership == Property.Ownership.COLLECTIVE:
        publish_activity_event(family_group=family_group, department="D05", event_type="property.proposed",
                               title=f"Property proposed: {prop.name}", summary="Proposal recorded. This does not establish ownership.",
                               actor=account, source_object_type="Property", source_object_id=str(prop.id))
    return prop


def _may_review_list(prop) -> list:
    return reviewing.reviewers(prop.family_group, REVIEW_CODES, allow_adult=prop.ownership != Property.Ownership.INDIVIDUAL,
                               **_review_parties(prop))[0]


def review_registration(*, account, prop, decision: str, note="") -> Property:
    from . import places_flow

    places_flow.sync_review(prop)
    if prop.review_status in (R.APPROVED, R.REJECTED):
        raise ValidationPlatformError("Already decided.")
    if reviewing.is_party(account, **_review_parties(prop)):
        raise PermissionDeniedError("Someone other than the person who submitted it, or its claimed owner, must review it.")
    ok, mode = _may_review(account, prop)
    if not ok or "review" not in actions_for(account, prop):
        raise PermissionDeniedError("Only property administrators or verifiers review registrations.")
    if decision not in ("approve", "reject", "needs_information"):
        raise ValidationPlatformError("Approve, reject, or ask for more information.")
    if prop.review_status == R.NEEDS_INFORMATION and decision != "reject":
        raise ValidationPlatformError("This is waiting for the sender to add what you asked for. You can reject it, or wait until it is sent back.")
    if decision != "approve" and not (note or "").strip():
        raise ValidationPlatformError("Say why.")
    from . import places_flow

    places_flow.decide_registration(prop, account, decision, (note or "").strip())
    prop.refresh_from_db()
    return prop


def resubmit(*, account, prop, note: str) -> Property:
    if prop.proposed_by_id != account.id or prop.review_status != R.NEEDS_INFORMATION:
        raise ValidationPlatformError("Only a registration waiting for more information can be resubmitted, by its submitter.")
    if not (note or "").strip():
        raise ValidationPlatformError("Say what you added or changed.")
    from . import places_flow

    places_flow.resubmit_registration(prop, account, note)
    _event(prop, account, "resubmitted", note)
    prop.refresh_from_db()
    return prop


def _not_frozen(prop, action):
    """A property on hold while its owner's affairs are settled can only be looked at; a caretaker runs it day to day."""
    from apps.departments.places import handover

    said = handover.blocks("property", prop, action)
    if said:
        raise PermissionDeniedError(said)


@transaction.atomic
def update_property(*, account, prop, changes: dict) -> Property:
    acts = actions_for(account, prop)
    own_pending = prop.proposed_by_id == account.id and prop.review_status in (R.PENDING, R.NEEDS_INFORMATION)
    if "edit" not in acts and not own_pending:
        raise PermissionDeniedError("You can't edit this property.")
    _not_frozen(prop, "edit")
    before = {f: getattr(prop, f) for f in (*DETAIL_FIELDS, "name", "property_type", "maintenance_limit")}
    for f in (*DETAIL_FIELDS, "name"):
        if f in changes:
            setattr(prop, f, str(changes[f] or "").strip())
    if not prop.name:
        raise ValidationPlatformError("name is required.")
    if "property_type" in changes:
        if changes["property_type"] not in Property.PropertyType.values:
            raise ValidationPlatformError("Choose the type of property.")
        prop.property_type = changes["property_type"]
    if "maintenance_limit" in changes:
        if "owner" not in acts:
            raise PermissionDeniedError("Only the owner's authority sets the maintenance approval limit.")
        from .upkeep_limit import change

        change(account, prop, _money(changes["maintenance_limit"], "limit", allow_zero=True))  # a raise waits for another adult
    # Only what this form may change: a limit agreed or lowered meanwhile by someone else is never put back.
    prop.save(update_fields=[*DETAIL_FIELDS, "name", "property_type", *(["maintenance_limit"] if "maintenance_limit" in changes else []), "updated_at"])
    # What changed, with the old and the new value, so nothing is lost (the event keeps both).
    said = [f"{f}: {before[f]!r} -> {getattr(prop, f)!r}" for f in before if str(before[f]) != str(getattr(prop, f))]
    _event(prop, account, "updated", "; ".join(said) or ", ".join(f for f in changes if f in before))
    return prop


TERMINAL = {P.TRANSFERRED, P.DISPOSED, P.ARCHIVED, P.REJECTED}


def set_status(*, account, prop, status: str, note="") -> Property:
    acts = require(account, prop, "edit")
    _not_frozen(prop, "edit")
    if status not in P.values or status in (P.PROPOSED, P.UNDER_REVIEW, P.REJECTED):
        raise ValidationPlatformError("Choose a lifecycle status.")
    if prop.review_status != R.APPROVED:
        raise ValidationPlatformError("The registration must be approved first.")
    if status in TERMINAL and "owner" not in acts:
        raise PermissionDeniedError("Transfer, disposal and archiving need the owner's authority.")
    if status in (*TERMINAL, P.DISPUTED, P.ABANDONED) and not (note or "").strip():
        raise ValidationPlatformError("Give a reason.")
    before = prop.status
    prop.status = status
    prop.save(update_fields=["status", "updated_at"])
    _event(prop, account, "status_changed", note, before, status)
    return prop


# --- hierarchy (§3) -----------------------------------------------------------------------------

def add_component(*, account, prop, name, component_type, parent_id=None, reference="", description="") -> PropertyComponent:
    from . import parts

    return parts.add(account=account, prop=prop, name=name, component_type=component_type, parent_id=parent_id, reference=reference,
                     description=description)


def _component(prop, component_id):
    if not component_id:
        return None
    c = prop.components.filter(id=component_id, is_archived=False).first() if _uuid(component_id) else None
    if c is None:
        raise ValidationPlatformError("That part isn't in this property.")
    return c
