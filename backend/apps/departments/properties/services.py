"""D05 Estate and Property, Stage 1.

Access (§5): what someone may do with a property is worked out per property.
  - individually owned: private to the (claimed) owner and people they grant;
  - collectively owned: once approved, any active member sees the basics;
    details, money and legal matters need property administrators
    (d05.property.administer) or a grant;
  - business owned: the person who registered it, property administrators
    and grantees, until D06 supplies its own arrangements;
  - grants name actions (view, edit, tenants, maintenance, inspections,
    finance, documents), an optional set of components, a purpose and an
    expiry. Management never includes the owner's authority (§5.4).
While a registration awaits review, property administrators and verifiers
(d05.property.verify) see it to review it.

Submitting a property or an interest never establishes ownership (§2.3, §4.4):
verification is by someone other than the submitter and the holder, and
records a basis; competing claims are kept side by side.
"""

from __future__ import annotations

import calendar
import datetime
import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.platform.common.home import home_currency
from apps.platform.activity.services import publish_activity_event
from apps.platform.audit.services import record_audit
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text
from apps.platform.identity.models import UserAccount

from apps.departments.businesses import reviewing

from apps.departments.businesses.privacy import owner_authority

from . import privacy as pv
from .models import (
    Contractor,
    ContractorEngagement,
    Encumbrance,
    FarmUnit,
    Inspection,
    InsurancePolicy,
    LivestockGroup,
    LivestockMovement,
    MaintenanceRequest,
    MaintenanceSchedule,
    MeterReading,
    Occupancy,
    Property,
    PropertyAccessGrant,
    PropertyComponent,
    PropertyDocumentLink,
    PropertyEvent,
    PropertyInterest,
    RentCharge,
    RentPayment,
    Tenancy,
    UtilityAccount,
    Valuation,
)

PERM_ADMIN = "d05.property.administer"
PERM_VERIFY = "d05.property.verify"
ACTIONS = set(PropertyAccessGrant.ACTIONS)
ALL = ACTIONS | {"basic", "owner"}
P = Property.Status
R = Property.Review
M = MaintenanceRequest.Status
SPLIT_WINDOW_DAYS = 30


# --- access ---------------------------------------------------------------------------------------


def _perm(account, family_group, code) -> bool:
    return has_permission(account=account, family_group=family_group, permission_code=code)


def active_grants(prop, account=None):
    today = timezone.localdate()
    qs = prop.grants.filter(revoked_at__isnull=True).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today)).filter(
        Q(starts_on__isnull=True) | Q(starts_on__lte=today))
    return qs.filter(grantee=account) if account is not None else qs


def _who(account, fg) -> dict:
    member = has_active_membership(person=account.person, family_group=fg)
    return {"member": member, "admin": member and _perm(account, fg, PERM_ADMIN), "verify": member and _perm(account, fg, PERM_VERIFY)}


def _private_actions(account, prop) -> set[str]:
    from apps.departments.places import handover

    acts, hold = _private_rights(account, prop), handover.hold_of("property", prop, account)
    if hold == "caretaker":  # rent, repairs and papers keep going; "owner" (sell, share, give rights) is never theirs
        return acts | ACTIONS | {"basic"}
    return acts & {"basic", "view"} if hold == "hold" else acts


def _private_rights(account, prop) -> set[str]:
    """A private property is checked first and alone: its owner has everything; people the owner added (grants, the managers
    of its private business) keep exactly what they were given; nobody else, not the console and not any role, learns it exists.
    No review or claim rule applies."""
    from apps.departments.businesses.privacy import owner_authority

    standing = owner_authority(account, pv.owner_of(prop), prop.family_group)
    if standing in ("owner", "guardian"):
        return set(ALL)
    if prop.ownership == Property.Ownership.BUSINESS and prop.business_id and _business_manager(account, prop.business_id):
        return set(ALL)
    acts: set[str] = {"basic"} if standing == "child" else set()  # under 18: that it exists, not its amounts
    for g in active_grants(prop, account):
        acts |= {"basic", "view", *[a for a in g.actions if a in ACTIONS]}
    return acts


def actions_for(account, prop: Property, who: dict | None = None) -> set[str]:
    fg = prop.family_group
    who = who or _who(account, fg)
    if not who["member"]:
        return set()
    if pv.is_private(prop):
        return _private_actions(account, prop)
    acts: set[str] = set()
    admin = who["admin"]
    pending = prop.review_status in (R.PENDING, R.NEEDS_INFORMATION)
    if admin:
        return set(ALL) | ({"review"} if pending and _may_review(account, prop)[0] else set())
    if prop.ownership == Property.Ownership.BUSINESS:
        if prop.proposed_by_id == account.id:
            acts |= {"basic", "view"}
        if prop.business_id and _business_manager(account, prop.business_id):
            return set(ALL)  # §5.3: the business's own arrangements decide
    if prop.review_status != R.APPROVED:
        if prop.proposed_by_id == account.id:
            acts |= {"basic", "view"}
        if pending and _may_review(account, prop)[0]:
            acts |= {"basic", "view", "review"}
    elif prop.ownership == Property.Ownership.COLLECTIVE:
        acts.add("basic")
    for g in active_grants(prop, account):
        acts |= {"basic", "view", *[a for a in g.actions if a in ACTIONS]}  # working on it means seeing it
    if who["verify"] and \
            prop.interests.filter(verification_status__in=["reported", "under_review"]).exists():
        acts |= {"basic", "verify_interests"}  # sees the claims it has to verify, not the rest
    return acts


REVIEW_CODES = (PERM_ADMIN, PERM_VERIFY)


def _review_parties(prop) -> dict:
    return {"accounts": [prop.proposed_by], "persons": [prop.owner_person]}


def _may_review(account, prop) -> tuple[bool, str]:
    """Who may decide a registration: never the submitter or claimed owner (the console and its steward count as one).
    If nobody else holds the role, any other adult may, except for a private property, which stays with its owner."""
    return reviewing.may_review(account, prop.family_group, REVIEW_CODES, allow_adult=prop.ownership != Property.Ownership.INDIVIDUAL,
                                **_review_parties(prop))


def owner_alone(account, prop) -> bool:
    """The owner of a private (individual) property, deciding on their own money and repairs: nobody else is needed."""
    owner = pv.owner_of(prop)
    return bool(owner is not None and owner.id == getattr(account, "person_id", None) and not getattr(account, "is_console_holder", False))


def is_caretaker(account, prop) -> bool:
    from apps.departments.places import handover

    return pv.is_private(prop) and handover.hold_of("property", prop, account) == "caretaker"


def decides_alone(account, prop) -> str:
    """Why nobody else is needed for rent and repairs of a private property, as a note for its history; "" when someone else is:
    the owner, whoever looks after a child who owns it, or the caretaker while its owner is ill."""
    if not pv.is_private(prop):
        return ""
    if owner_alone(account, prop):
        return "owner alone"
    if owner_authority(account, pv.owner_of(prop), prop.family_group) == "guardian":
        return "guardian alone"
    return "caretaker alone" if is_caretaker(account, prop) else ""


def _business_manager(account, business_id) -> bool:
    from apps.departments.businesses.models import BusinessMember
    from apps.departments.businesses.services import active_members

    if not _uuid(business_id):
        return False
    m = BusinessMember.objects.filter(business_id=business_id, account=account).select_related("business").first()
    return bool(m and active_members(m.business).filter(account=account, role__in=["owner", "administrator"]).exists())


def require(account, prop, action: str) -> set[str]:
    acts = actions_for(account, prop)
    if "basic" not in acts and action != "basic":
        raise PermissionDeniedError("Property not found.")
    if action not in acts:
        raise PermissionDeniedError({
            "owner": "This needs the owner's authority (the owner, or a property administrator for family property).",
            "basic": "Property not found.",
        }.get(action, f"You don't have '{action}' access to this property."))
    return acts


def get_property(*, account, family_group, property_id) -> tuple[Property, set[str]]:
    prop = Property.objects.filter(id=property_id, family_group=family_group, is_archived=False).first() if _uuid(property_id) else None
    if prop is None:
        raise PermissionDeniedError("Property not found.")
    acts = actions_for(account, prop)
    if "basic" not in acts:
        raise PermissionDeniedError("Property not found.")
    return prop, acts


def read_property(*, account, family_group, property_id) -> tuple[Property, set[str]]:
    """The property to look at only: also opens for the console when the owner approved its private-access request.
    Anything that changes a property uses get_property."""
    try:
        return get_property(account=account, family_group=family_group, property_id=property_id)
    except PermissionDeniedError:
        from apps.platform.authz.private_access import opened_for

        if not opened_for(account=account, family_group=family_group, object_type="Property", object_id=property_id):
            raise
        return Property.objects.get(id=property_id, family_group=family_group), {"basic", "view"}


def visible_properties(*, account, family_group):
    if not has_active_membership(person=account.person, family_group=family_group):
        return []
    rows = Property.objects.filter(family_group=family_group, is_archived=False).select_related("owner_person", "family_group")
    who = _who(account, family_group)
    out = []
    for p in rows:
        acts = actions_for(account, p, who)
        if "basic" in acts:
            out.append((p, acts))
    return out


def _uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _owners(prop) -> list:
    """People holding the owner's authority, for notifications: the owner of a private property; for family or business
    property everyone who can administer properties now (the console included), and the business's managers."""
    if pv.is_private(prop):
        owner = pv.owner_of(prop)
        acc = getattr(owner, "account", None) if owner is not None else None
        return [acc] if acc is not None and acc.is_active else []
    from apps.platform.authz.audience import accounts_with_permission

    found = accounts_with_permission(prop.family_group, PERM_ADMIN)
    if prop.business_id and _uuid(prop.business_id):
        from apps.departments.businesses.models import Business
        from apps.departments.businesses.services import _managers

        business = Business.objects.filter(id=prop.business_id).first()
        found += _managers(business) if business else []
    return reviewing.one_per_person(found)


def _with_action(prop, action) -> list:
    return list({g.grantee for g in active_grants(prop).select_related("grantee") if action in g.actions}) + _owners(prop)


def _notify(accounts, prop, title, obj=None, priority="normal"):
    from apps.platform.notifications.services import create_notification

    for a in {x.id: x for x in accounts if x is not None}.values():
        create_notification(recipient=a, department="D05", family_group=prop.family_group, title=title[:255], priority=priority,
                            locked_preview="Property update", source_object_type=type(obj or prop).__name__,
                            source_object_id=str((obj or prop).id))


def _event(prop, actor, action, note="", from_status="", to_status="", audit=True):
    PropertyEvent.objects.create(property=prop, actor=actor, action=action, note=note[:5000], from_status=from_status, to_status=to_status)
    if audit:
        record_audit(department="D05", action=f"property.{action}", summary=f"{prop.public_id}: {action}"[:255], actor=actor,
                     family_group=prop.family_group, object_type="Property", object_id=str(prop.id))


def _money(value, what="amount", allow_zero=False) -> Decimal:
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationPlatformError(f"Give the {what}.") from exc
    if d < 0 or (d == 0 and not allow_zero):
        raise ValidationPlatformError(f"The {what} must be more than zero.")
    return d


def _date(value, what="date", required=True):
    if value in (None, ""):
        if required:
            raise ValidationPlatformError(f"Give the {what}.")
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError(f"Give the {what} as YYYY-MM-DD.") from exc


def _hist(obj, actor, action, note=""):
    obj.history = [*obj.history, {"at": timezone.now().isoformat(), "by": getattr(actor, "username", None), "action": action, "note": note}]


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


def update_property(*, account, prop, changes: dict) -> Property:
    acts = actions_for(account, prop)
    own_pending = prop.proposed_by_id == account.id and prop.review_status in (R.PENDING, R.NEEDS_INFORMATION)
    if "edit" not in acts and not own_pending:
        raise PermissionDeniedError("You can't edit this property.")
    _not_frozen(prop, "edit")
    before = {f: getattr(prop, f) for f in (*DETAIL_FIELDS, "name", "maintenance_limit")}
    for f in (*DETAIL_FIELDS, "name"):
        if f in changes:
            setattr(prop, f, str(changes[f] or "").strip())
    if not prop.name:
        raise ValidationPlatformError("name is required.")
    if "maintenance_limit" in changes:
        if "owner" not in acts:
            raise PermissionDeniedError("Only the owner's authority sets the maintenance approval limit.")
        prop.maintenance_limit = _money(changes["maintenance_limit"], "limit", allow_zero=True)
    prop.save()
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

COMPONENT_TYPES = ("portfolio", "parcel", "building", "floor", "unit", "room", "facility")


def add_component(*, account, prop, name, component_type, parent_id=None, reference="", description="") -> PropertyComponent:
    require(account, prop, "edit")
    if component_type not in COMPONENT_TYPES:
        raise ValidationPlatformError("Parcel, building, floor, unit, room, facility or portfolio.")
    parent = None
    if parent_id:
        parent = prop.components.filter(id=parent_id, is_archived=False).first() if _uuid(parent_id) else None
        if parent is None:
            raise ValidationPlatformError("The parent must be part of the same property.")
    if not (name or "").strip():
        raise ValidationPlatformError("Name it.")
    c = PropertyComponent.objects.create(property=prop, parent=parent, name=name.strip(), component_type=component_type,
                                         reference=(reference or "").strip(), description=description or "")
    _event(prop, account, "component_added", f"{component_type} {c.name}")
    return c


def _component(prop, component_id):
    if not component_id:
        return None
    c = prop.components.filter(id=component_id, is_archived=False).first() if _uuid(component_id) else None
    if c is None:
        raise ValidationPlatformError("That part isn't in this property.")
    return c


# --- delegated access (§5.4) ----------------------------------------------------------------------


def grant_access(*, account, prop, grantee, actions: list, purpose: str, expires_on=None, component_ids=(), restrictions="") -> PropertyAccessGrant:
    require(account, prop, "owner")
    _not_frozen(prop, "share")
    actions = sorted(set(actions or []))
    if not actions or not set(actions) <= ACTIONS:
        raise ValidationPlatformError("Choose what they may do: " + ", ".join(sorted(ACTIONS)) + ".")
    if not (purpose or "").strip():
        raise ValidationPlatformError("Say what the access is for.")
    if not has_active_membership(person=grantee.person, family_group=prop.family_group):
        raise ValidationPlatformError("Access is for family members.")
    if getattr(grantee, "is_console_holder", False):
        raise ValidationPlatformError("The family console can't be given access to a property. Choose a family member.")
    if grantee.id == account.id:
        raise ValidationPlatformError("You already have this access.")
    comps = [str(_component(prop, c).id) for c in component_ids or []]
    expires = _date(expires_on, "expiry", required=False)
    if expires and expires < timezone.localdate():
        raise ValidationPlatformError("The expiry is in the past.")
    g = PropertyAccessGrant.objects.create(property=prop, grantee=grantee, granted_by=account, actions=actions, purpose=purpose.strip(),
                                           expires_on=expires, component_ids=comps, restrictions=restrictions or "",
                                           starts_on=timezone.localdate())
    _event(prop, account, "access_granted", f"{grantee.username}: {', '.join(actions)}, {purpose}")
    _notify([grantee], prop, f"You've been given access to {prop.name}: {', '.join(actions)}", obj=prop)
    return g


def revoke_access(*, account, prop, grant: PropertyAccessGrant, reason: str) -> PropertyAccessGrant:
    require(account, prop, "owner")
    if grant.revoked_at:
        raise ValidationPlatformError("Already revoked.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    grant.revoked_at, grant.revoked_by, grant.revoke_reason = timezone.now(), account, reason.strip()
    grant.save()
    _event(prop, account, "access_revoked", f"{grant.grantee.username}: {reason}")
    return grant


# --- interests and encumbrances (§4) ----------------------------------------------------------


def record_interest(*, account, prop: Property, interest_type: str, holder_person=None, holder_name: str = "", share_percentage=None,
                    notes: str = "", component_id=None, effective_from=None, evidence_document_id=None, source="",
                    restrictions="") -> PropertyInterest:
    if "basic" not in actions_for(account, prop):
        raise PermissionDeniedError("Property not found.")
    _not_frozen(prop, "claim")
    if interest_type not in PropertyInterest.InterestType.values:
        raise ValidationPlatformError("interest_type is required.")
    if holder_person is None and not (holder_name or "").strip():
        raise ValidationPlatformError("Say who holds the interest.")
    share = None
    if share_percentage not in (None, ""):
        try:
            share = Decimal(str(share_percentage))
        except InvalidOperation as exc:
            raise ValidationPlatformError("The share must be a number.") from exc
        if not (0 < share <= 100):
            raise ValidationPlatformError("The share must be between 0 and 100.")
    if evidence_document_id and not can_view_record(account=account, family_group=prop.family_group, object_type="Document",
                                                    object_id=evidence_document_id):
        raise ValidationPlatformError("Evidence document not found.")
    interest = PropertyInterest.objects.create(
        property=prop, component=_component(prop, component_id), interest_type=interest_type, holder_person=holder_person,
        holder_name=(holder_name or "").strip(), share_percentage=share, notes=notes or "", recorded_by=account,
        verification_status=PropertyInterest.VerificationStatus.REPORTED, effective_from=_date(effective_from, required=False),
        evidence_document_id=evidence_document_id or None, source=source or "", restrictions=restrictions or "",
    )
    _hist(interest, account, "reported")
    interest.save(update_fields=["history"])
    if evidence_document_id:
        from apps.departments.documents.links import link_if_allowed

        link_if_allowed(account=account, family_group=prop.family_group, record_type="Property", record_id=str(prop.id),
                        document_id=evidence_document_id, kind="ownership_evidence")
    _event(prop, account, "interest_reported", interest.get_interest_type_display())
    from . import places_flow

    alone = pv.is_private(prop) and places_flow.confirmers(prop, account, holder_person)[1]
    if alone:  # a private property with nobody else to confirm it: the owner's own word is enough
        places_flow.apply_verification(interest, account, "verified", "Recorded by the owner alone.")
    else:
        places_flow.ask_claim(interest, account)
    if prop.ownership == Property.Ownership.COLLECTIVE and prop.review_status == R.APPROVED:
        publish_activity_event(family_group=prop.family_group, department="D05", event_type="property.interest_reported",
                               title=f"Interest reported on {prop.name}",
                               summary="Reported interest requires verification before it is treated as established ownership.",
                               actor=account, source_object_type="PropertyInterest", source_object_id=str(interest.id))
    return interest


def total_verified_share(prop, interest_type=None, exclude=None) -> Decimal:
    qs = prop.interests.filter(verification_status="verified", is_archived=False, effective_to__isnull=True,
                               interest_type__in=["legal_ownership", "joint", "co_ownership", "beneficial", "family_collective",
                                                  "business_entity"])
    if exclude is not None:
        qs = qs.exclude(id=exclude.id)
    return qs.aggregate(t=Sum("share_percentage"))["t"] or Decimal(0)


def _may_verify(account, interest) -> bool:
    prop = interest.property
    if pv.is_private(prop):
        from . import places_flow

        return places_flow.may_answer_claim(account, interest)
    return bool(_perm(account, prop.family_group, PERM_VERIFY) and has_active_membership(person=account.person, family_group=prop.family_group))


def verify_interest(*, account, interest: PropertyInterest, decision: str, basis: str) -> PropertyInterest:
    """§4.4: independent verification. The system records the decision; it
    doesn't establish legal title."""
    prop = interest.property
    if not _may_verify(account, interest):
        raise PermissionDeniedError("Only designated verifiers verify interests." if not pv.is_private(prop)
                                    else "Only the owner and the person named confirm this, and not who recorded it.")
    if interest.verification_status in ("verified", "rejected") and decision != "disputed":
        raise ValidationPlatformError("Already decided; it can only be disputed now.")
    if reviewing.is_party(account, accounts=[interest.recorded_by]):
        raise PermissionDeniedError("You reported this claim, so someone else must verify it.")
    if not pv.is_private(prop) and reviewing.is_party(account, persons=[interest.holder_person]):
        raise PermissionDeniedError("You can't verify your own interest.")  # a private one is confirmed by the person named
    if decision not in ("verified", "disputed", "rejected", "under_review"):
        raise ValidationPlatformError("Verify, dispute, reject or mark under review.")
    if not (basis or "").strip():
        raise ValidationPlatformError("Record the evidence and basis for the decision.")
    if decision == "verified" and interest.share_percentage:
        over = total_verified_share(prop, exclude=interest) + interest.share_percentage
        if over > 100:
            # Don't pick a winner silently (§4.3): flag the conflict instead.
            raise ValidationPlatformError(f"Verified ownership shares would total {over}%. Dispute the competing claim first, or "
                                          "mark this one disputed.")
    from . import places_flow

    if not places_flow.decide_claim(interest, account, decision, basis.strip()):
        places_flow.apply_verification(interest, account, decision, basis)  # a claim from before requests: answered directly
    interest.refresh_from_db()
    return interest


def record_encumbrance(*, account, prop, kind, description, holder_name="", amount=None, currency="", component_id=None,
                       effective_from=None) -> Encumbrance:
    require(account, prop, "view")
    _not_frozen(prop, "edit")
    if kind not in Encumbrance.Kind.values:
        raise ValidationPlatformError("Choose the kind of encumbrance.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe it.")
    e = Encumbrance.objects.create(property=prop, component=_component(prop, component_id), kind=kind, description=description.strip(),
                                   holder_name=holder_name or "", amount=_money(amount) if amount not in (None, "") else None,
                                   currency=(currency or prop.currency).upper()[:3] if amount not in (None, "") else "",
                                   effective_from=_date(effective_from, required=False), recorded_by=account)
    _event(prop, account, "encumbrance_recorded", e.get_kind_display())
    return e


def review_encumbrance(*, account, encumbrance: Encumbrance, status: str, note: str) -> Encumbrance:
    prop = encumbrance.property
    if not _perm(account, prop.family_group, PERM_VERIFY):
        raise PermissionDeniedError("Only designated verifiers do this.")
    if status in ("verified", "disputed", "discharged") and (encumbrance.status == "discharged" or encumbrance.status == status):
        raise ValidationPlatformError("Already decided.")
    if reviewing.is_party(account, accounts=[encumbrance.recorded_by]):
        raise PermissionDeniedError("Someone other than the person who recorded it must review it.")
    if status not in ("verified", "disputed", "discharged") or not (note or "").strip():
        raise ValidationPlatformError("Choose verified, disputed or discharged, and give the basis.")
    encumbrance.status, encumbrance.reviewed_by, encumbrance.review_note = status, account, note.strip()
    if status == "discharged":
        encumbrance.effective_to = timezone.localdate()
    encumbrance.save()
    _event(prop, account, f"encumbrance_{status}", note)
    return encumbrance


# --- documents (§6) -------------------------------------------------------------------------------


def link_document(*, account, prop, document_id, doc_type, component_id=None, original_location="", custodian="", expires_on=None):
    require(account, prop, "documents")
    if not (doc_type or "").strip():
        raise ValidationPlatformError("Say what kind of document it is.")
    if not _uuid(document_id) or not can_view_record(account=account, family_group=prop.family_group, object_type="Document",
                                                     object_id=document_id):
        raise ValidationPlatformError("Document not found.")
    if prop.document_links.filter(document_id=document_id).exists():
        raise ValidationPlatformError("That document is already linked.")
    link = PropertyDocumentLink.objects.create(property=prop, component=_component(prop, component_id), document_id=document_id,
                                               doc_type=doc_type.strip(), original_location=original_location or "",
                                               custodian=custodian or "", expires_on=_date(expires_on, required=False), added_by=account)
    # Also in D11's shared links (the property's Documents section), but only if this person uploaded
    # the document or may change it: a link opens it to the property's viewers.
    from apps.departments.documents.links import link_if_allowed

    from .documents_links import kind_for

    link_if_allowed(account=account, family_group=prop.family_group, record_type="Property", record_id=str(prop.id),
                    document_id=document_id, kind=kind_for(doc_type))
    _event(prop, account, "document_linked", doc_type)
    return link


# --- occupancy and tenancy (§7) ------------------------------------------------------------------


def add_occupancy(*, account, prop, category, starts_on, occupant_person=None, occupant_name="", component_id=None,
                  access_arrangements="") -> Occupancy:
    require(account, prop, "tenants")
    if category not in Occupancy.Category.values:
        raise ValidationPlatformError("Choose the kind of occupancy.")
    if occupant_person is None and not (occupant_name or "").strip():
        raise ValidationPlatformError("Say who occupies it.")
    if occupant_person is not None:
        if not has_active_membership(person=occupant_person, family_group=prop.family_group):
            raise ValidationPlatformError("Person not found.")
        today = timezone.localdate()
        same_place = Occupancy.objects.filter(property=prop, occupant_person=occupant_person, component_id=component_id or None)
        if same_place.filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)).exists():
            raise ValidationPlatformError(f"{occupant_person.display_name} is already an occupant here.")
    o = Occupancy.objects.create(property=prop, component=_component(prop, component_id), category=category,
                                 starts_on=_date(starts_on, "start date"), occupant_person=occupant_person,
                                 occupant_name=(occupant_name or "").strip(), authorised_by=account,
                                 access_arrangements=access_arrangements or "")
    _event(prop, account, "occupancy_added", o.get_category_display())
    return o


def end_occupancy(*, account, occupancy, ends_on=None, handover_notes="") -> Occupancy:
    require(account, occupancy.property, "tenants")
    if occupancy.ends_on:
        raise ValidationPlatformError("Already ended.")
    occupancy.ends_on = _date(ends_on, required=False) or timezone.localdate()
    occupancy.handover_notes = handover_notes or ""
    occupancy.save()
    _event(occupancy.property, account, "occupancy_ended", handover_notes)
    return occupancy


def create_tenancy(*, account, prop, tenant_name, rent_amount, frequency, starts_on, ends_on=None, deposit_amount=0, currency="",
                   component_id=None, tenant_contact="", tenant_person=None, lease_document_id=None) -> Tenancy:
    require(account, prop, "tenants")
    if not (tenant_name or "").strip():
        raise ValidationPlatformError("Name the tenant.")
    if frequency not in Tenancy.Frequency.values:
        raise ValidationPlatformError("Choose how often rent is due.")
    start, end = _date(starts_on, "start date"), _date(ends_on, "end date", required=False)
    if end and end <= start:
        raise ValidationPlatformError("The end date must be after the start.")
    if frequency == Tenancy.Frequency.UPFRONT and not end:
        raise ValidationPlatformError("An upfront tenancy needs an end date.")
    if lease_document_id and not can_view_record(account=account, family_group=prop.family_group, object_type="Document",
                                                 object_id=lease_document_id):
        raise ValidationPlatformError("Lease document not found.")
    t = Tenancy.objects.create(property=prop, component=_component(prop, component_id), tenant_name=tenant_name.strip(),
                               tenant_contact=tenant_contact or "", tenant_person=tenant_person, rent_amount=_money(rent_amount, "rent"),
                               currency=(currency or prop.currency).upper()[:3], frequency=frequency,
                               deposit_amount=_money(deposit_amount or 0, "deposit", allow_zero=True), starts_on=start, ends_on=end,
                               lease_document_id=lease_document_id or None, created_by=account)
    _hist(t, account, "drafted")
    t.save(update_fields=["history"])
    if lease_document_id:
        from apps.departments.documents.links import link_if_allowed

        link_if_allowed(account=account, family_group=prop.family_group, record_type="Property", record_id=str(prop.id),
                        document_id=lease_document_id, kind="lease")
    _event(prop, account, "tenancy_drafted", t.tenant_name)
    return t


def _add_months(d: datetime.date, months: int, day: int) -> datetime.date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return datetime.date(year, month, min(day, calendar.monthrange(year, month)[1]))


def due_dates(t: Tenancy, until: datetime.date) -> list[datetime.date]:
    end = min(until, t.ends_on - datetime.timedelta(days=1)) if t.ends_on else until
    if t.frequency == Tenancy.Frequency.UPFRONT:
        return [t.starts_on] if t.starts_on <= until else []
    out, n = [], 0
    step = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "annual": 12}.get(t.frequency)
    while n < 1000:
        d = t.starts_on + datetime.timedelta(weeks=n) if t.frequency == Tenancy.Frequency.WEEKLY else _add_months(t.starts_on, step * n, t.starts_on.day)
        if d > end:
            break
        out.append(d)
        n += 1
    return out


def generate_charges(t: Tenancy, until=None) -> int:
    if t.status not in (Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE):
        return 0
    until = until or timezone.localdate()
    have = set(t.charges.values_list("due_on", flat=True))
    new = [RentCharge(tenancy=t, due_on=d, amount=t.rent_amount) for d in due_dates(t, until) if d not in have]
    RentCharge.objects.bulk_create(new, ignore_conflicts=True)
    return len(new)


def change_tenancy(*, account, tenancy: Tenancy, action: str, note="", deposit_returned=None) -> Tenancy:
    prop = tenancy.property
    require(account, prop, "tenants")
    T = Tenancy.Status
    if action == "activate":
        if tenancy.status != T.DRAFT:
            raise ValidationPlatformError("Only a draft tenancy can start.")
        tenancy.status = T.ACTIVE
    elif action == "notice":
        if tenancy.status != T.ACTIVE or not (note or "").strip():
            raise ValidationPlatformError("Record the notice given on an active tenancy.")
        tenancy.status, tenancy.notice_note = T.NOTICE, note.strip()
    elif action == "end":
        if tenancy.status not in (T.ACTIVE, T.NOTICE):
            raise ValidationPlatformError("Only a running tenancy can end.")
        if not (note or "").strip():
            raise ValidationPlatformError("Record the move-out inspection and handover.")
        returned = _money(deposit_returned if deposit_returned not in (None, "") else 0, "deposit returned", allow_zero=True)
        if returned > tenancy.deposit_amount:
            raise ValidationPlatformError("More than the deposit can't be returned.")
        if returned < tenancy.deposit_amount and len(note.strip()) < 10:
            raise ValidationPlatformError("Explain the deductions from the deposit.")
        generate_charges(tenancy)
        tenancy.status, tenancy.move_out_note, tenancy.deposit_returned = T.ENDED, note.strip(), returned
        tenancy.deposit_deductions_note = note.strip() if returned < tenancy.deposit_amount else ""
        tenancy.ends_on = tenancy.ends_on if tenancy.ends_on and tenancy.ends_on <= timezone.localdate() else timezone.localdate()
    else:
        raise ValidationPlatformError("Unknown action.")
    _hist(tenancy, account, action, note)
    tenancy.save()
    if action == "activate":
        generate_charges(tenancy)
    _event(prop, account, f"tenancy_{action}", tenancy.tenant_name)
    return tenancy


def statement(t: Tenancy, today=None) -> dict:
    today = today or timezone.localdate()
    due = t.charges.filter(due_on__lte=today, waived=False).exclude(
        status=RentCharge.PayStatus.PAID).aggregate(s=Sum("amount"))["s"] or Decimal(0)
    paid = t.payments.filter(status="verified", kind="rent").aggregate(s=Sum("amount"))["s"] or Decimal(0)
    pending = t.payments.filter(status="recorded", kind="rent").aggregate(s=Sum("amount"))["s"] or Decimal(0)
    deposit_paid = t.payments.filter(status="verified", kind="deposit").aggregate(s=Sum("amount"))["s"] or Decimal(0)
    def f(x):
        return f"{x:.2f}"

    return {"due_to_date": f(due), "paid_verified": f(paid), "awaiting_verification": f(pending),
            "arrears": f(max(due - paid, Decimal(0))), "credit": f(max(paid - due, Decimal(0))), "deposit_held": f(deposit_paid)}


def record_payment(*, account, tenancy: Tenancy, amount, paid_on, method="", reference="", kind="rent") -> RentPayment:
    """A record of money received elsewhere (§7.4). D07 stays the ledger."""
    acts = require(account, tenancy.property, "basic")
    if not ({"tenants", "finance"} & acts):
        raise PermissionDeniedError("Only people managing tenants or the property's finances record payments.")
    if kind not in ("rent", "deposit"):
        raise ValidationPlatformError("Rent or deposit.")
    if tenancy.status == Tenancy.Status.DRAFT:
        raise ValidationPlatformError("Start the tenancy first.")
    paid_on = _date(paid_on, "payment date")
    if paid_on > timezone.localdate():
        raise ValidationPlatformError("The payment date is in the future.")
    if reference and tenancy.payments.filter(reference__iexact=reference.strip()).exclude(status="rejected").exists():
        raise ValidationPlatformError("A payment with this reference is already recorded.")
    p = RentPayment.objects.create(tenancy=tenancy, amount=_money(amount), paid_on=paid_on, method=method or "", reference=(reference or "").strip(),
                                   kind=kind, recorded_by=account)
    _event(tenancy.property, account, "payment_recorded", f"{money_text(tenancy.currency, p.amount)} {kind}", audit=True)
    others = [a for a in _with_action(tenancy.property, "finance") if a.id != account.id]
    _notify(others, tenancy.property, f"Rent payment to verify on {tenancy.property.name}", obj=tenancy.property)
    return p


def verify_payment(*, account, payment: RentPayment, accept: bool, note="") -> RentPayment:
    prop = payment.tenancy.property
    acts = require(account, prop, "basic")
    if not ({"finance", "owner"} & acts):
        raise PermissionDeniedError("Only people with the property's finance access verify payments.")
    if payment.status != RentPayment.Status.RECORDED:
        raise ValidationPlatformError("Already decided.")
    alone = decides_alone(account, prop) if payment.recorded_by_id == account.id else ""
    if reviewing.is_party(account, accounts=[payment.recorded_by]) and not alone:
        raise PermissionDeniedError("Someone other than the person who recorded it must verify it.")
    if payment.finance_transaction_id:  # never in Finance before it is verified; refuse if it somehow is
        raise ValidationPlatformError("This is already in Finance. Undo that record first.")
    if not accept and not (note or "").strip():
        raise ValidationPlatformError("Say why it's rejected.")
    payment.status = RentPayment.Status.VERIFIED if accept else RentPayment.Status.REJECTED
    payment.verified_by, payment.verify_note = account, ((note or "").strip() + (f" ({alone})" if alone else "")).strip()
    payment.save()
    _event(prop, account, "payment_verified" if accept else "payment_rejected", payment.verify_note)
    return payment


def waive_charge(*, account, charge: RentCharge, reason: str) -> RentCharge:
    require(account, charge.tenancy.property, "owner")
    if charge.status != RentCharge.PayStatus.UNPAID:
        raise ValidationPlatformError("This charge is already with Finance or has been paid.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    charge.waived, charge.waive_reason = True, reason.strip()
    charge.save()
    _event(charge.tenancy.property, account, "charge_waived", f"{charge.due_on}: {reason}")
    return charge


# --- maintenance (§8) ------------------------------------------------------------------------------


def _mref(prop) -> str:
    last = prop.maintenance.order_by("-reference").values_list("reference", flat=True).first()
    return f"MR-{int(last.split('-')[1]) + 1 if last else 1:04d}"


def report_maintenance(*, account, prop, category, description, priority="normal", component_id=None, estimated_cost=None,
                       schedule=None) -> MaintenanceRequest:
    """Anyone who can see the property may report a problem."""
    if "basic" not in actions_for(account, prop):
        raise PermissionDeniedError("Property not found.")
    if category not in MaintenanceRequest.Category.values or priority not in MaintenanceRequest.Priority.values:
        raise ValidationPlatformError("Choose the category and priority.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe the problem.")
    with transaction.atomic():
        r = MaintenanceRequest.objects.create(property=prop, component=_component(prop, component_id), reference=_mref(prop),
                                              category=category, description=description.strip(), priority=priority, reported_by=account,
                                              currency=prop.currency, schedule=schedule,
                                              estimated_cost=_money(estimated_cost, "estimate") if estimated_cost not in (None, "") else None)
        _hist(r, account, "reported")
        r.save(update_fields=["history"])
    _event(prop, account, "maintenance_reported", f"{r.reference} {r.get_category_display()}", audit=False)
    _notify([a for a in _with_action(prop, "maintenance") if a.id != account.id], prop,
            f"Maintenance reported on {prop.name}: {r.get_category_display()}", obj=prop,
            priority="high" if priority in ("emergency", "urgent") else "normal")
    return r


def report_maintenance_for_household(*, reporter, passed_on_by, prop, category, description, priority="normal") -> MaintenanceRequest:
    """A repair passed on from a household. The caller has already checked the household's live link to this property, so
    the reporter and whoever passed it on need no access to the property itself. The reporter stays the reporter."""
    if category not in MaintenanceRequest.Category.values or priority not in MaintenanceRequest.Priority.values:
        raise ValidationPlatformError("Choose the category and priority.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe the problem.")
    with transaction.atomic():
        r = MaintenanceRequest.objects.create(property=prop, reference=_mref(prop), category=category, description=description.strip(),
                                              priority=priority, reported_by=reporter, currency=prop.currency)
        _hist(r, passed_on_by or reporter, "reported", "passed on from a household")
        r.save(update_fields=["history"])
    _event(prop, passed_on_by or reporter, "maintenance_reported", f"{r.reference} {r.get_category_display()}", audit=False)
    _notify([a for a in _with_action(prop, "maintenance") if a.id != reporter.id], prop,
            f"Maintenance reported on {prop.name}: {r.get_category_display()}", obj=prop,
            priority="high" if priority in ("emergency", "urgent") else "normal")
    return r


def reporter_not_fixed(*, account, request: MaintenanceRequest, note: str) -> MaintenanceRequest:
    """The person who reported a repair says it isn't fixed: it goes back to in progress and its maintenance people are told."""
    return progress_maintenance(account=account, request=request, action="not_fixed", note=note)


def plan_maintenance(*, account, request: MaintenanceRequest, estimated_cost, manager=None, contractor_name="", contractor_account=None):
    """A manager prices the work and sends it for approval."""
    prop = request.property
    require(account, prop, "maintenance")
    if request.status not in (M.REPORTED, M.AWAITING_APPROVAL, M.REJECTED):
        raise ValidationPlatformError("This request is past planning.")
    request.estimated_cost = _money(estimated_cost, "estimate", allow_zero=True)
    request.manager = manager or request.manager or account
    request.contractor_name = contractor_name or request.contractor_name
    if contractor_account is not None:
        request.contractor_account = contractor_account
    request.status = M.AWAITING_APPROVAL
    _hist(request, account, "planned", f"estimate {money_text(request.currency, request.estimated_cost)}")
    request.save()
    needs_owner = _needs_owner(request, request.estimated_cost)
    approvers = _owners(prop) if needs_owner else _with_action(prop, "maintenance")
    _notify([a for a in approvers if a.id != account.id], prop, f"Maintenance {request.reference} on {prop.name} awaiting approval", obj=prop)
    return request


def _window_total(request, cost) -> Decimal:
    """Same property and category over the last 30 days, approved at
    manager level: catches one job split into small ones (§8.4)."""
    since = timezone.now() - datetime.timedelta(days=SPLIT_WINDOW_DAYS)
    others = request.property.maintenance.filter(category=request.category, created_at__gte=since, approval_level="manager",
                                                 status__in=[M.APPROVED, M.IN_PROGRESS, M.COMPLETED, M.VERIFIED]).exclude(id=request.id)
    return (others.aggregate(s=Sum("approved_cost"))["s"] or Decimal(0)) + cost


def _needs_owner(request, cost) -> bool:
    limit = request.property.maintenance_limit
    return cost > limit or _window_total(request, cost) > limit


def approve_maintenance(*, account, request: MaintenanceRequest, approve=True, approved_cost=None, note="") -> MaintenanceRequest:
    prop = request.property
    acts = require(account, prop, "basic")
    if request.status != M.AWAITING_APPROVAL:
        raise ValidationPlatformError("This request isn't waiting for approval." if request.status == M.REPORTED
                                      else "Already decided.")
    if request.contractor_account_id and reviewing.is_party(account, accounts=[request.contractor_account]):
        raise PermissionDeniedError("A contractor can't approve their own work.")
    # A second person approves the cost, the owner's authority included. The one
    # exception is someone who owns the property outright: it's their own money and there may be nobody else.
    own_property = decides_alone(account, prop)
    own_item = reviewing.is_party(account, accounts=[request.reported_by, request.manager])
    if own_item and not own_property:
        raise PermissionDeniedError("Someone other than the requester or the manager pricing it must approve it.")
    alone_note = f" ({own_property})" if own_property and own_item else ""
    if not approve:
        if not ({"maintenance", "owner"} & acts) or not (note or "").strip():
            raise ValidationPlatformError("Give the reason for rejecting.")
        request.status = M.REJECTED
        _hist(request, account, "rejected", (note or "") + alone_note)
        request.save()
        _notify([request.reported_by, request.manager], prop, f"Maintenance {request.reference} rejected", obj=prop)
        return request
    cost = _money(approved_cost if approved_cost not in (None, "") else request.estimated_cost, "approved cost", allow_zero=True)
    if _needs_owner(request, cost):
        if "owner" not in acts and not is_caretaker(account, prop):
            combined = _window_total(request, cost)
            why = (f"over the manager limit of {money_text(prop.currency, prop.maintenance_limit)}" if cost > prop.maintenance_limit
                   else f"with similar work in the last {SPLIT_WINDOW_DAYS} days it totals {money_text(prop.currency, combined)}, over the manager limit")
            raise PermissionDeniedError(f"This is {why}; it needs the owner's authority.")
        level = "owner" if "owner" in acts else "caretaker"
    else:
        if not ({"maintenance", "owner"} & acts):
            raise PermissionDeniedError("Only maintenance managers or the owner's authority approve work.")
        level = "owner" if "owner" in acts else "manager"
    request.status, request.approved_cost, request.approved_by, request.approval_level = M.APPROVED, cost, account, level
    _hist(request, account, "approved", f"{money_text(request.currency, cost)} ({level}){alone_note}")
    request.save()
    _make_task(account, request)
    _notify([request.reported_by, request.manager], prop, f"Maintenance {request.reference} approved", obj=prop)
    _notify([request.contractor_account], prop, f"New job for you: {request.reference} {request.get_category_display()} at {prop.name}",
            obj=request)
    return request


def _make_task(account, request):
    who = request.contractor_account or request.manager
    if who is None or request.task_id:
        return
    from apps.departments.tasks.models import TaskCategory
    from apps.departments.tasks.services import create_task

    # Filed under Maintenance, so the Tasks filter finds it.
    category = TaskCategory.objects.filter(family_group=None, code="maintenance").first()
    task = create_task(account=account, family_group=request.property.family_group, category_id=category.id if category else None,
                       title=f"{request.reference} {request.get_category_display()} at {request.property.name}"[:255],
                       description=request.description, assignee=who, priority="high" if request.priority in ("emergency", "urgent") else "normal",
                       originating_department="D05", source_object_type="MaintenanceRequest", source_object_id=str(request.id))
    request.task_id = task.id
    request.save(update_fields=["task_id", "updated_at"])


def emergency_start(*, account, request: MaintenanceRequest, reason: str, cost_limit) -> MaintenanceRequest:
    """§8.4: emergency repairs go ahead now and are reviewed afterwards."""
    prop = request.property
    require(account, prop, "maintenance")
    if request.priority != MaintenanceRequest.Priority.EMERGENCY:
        raise ValidationPlatformError("Only emergency-priority work can skip approval.")
    if request.status not in (M.REPORTED, M.AWAITING_APPROVAL):
        raise ValidationPlatformError("This request is past approval.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why it can't wait.")
    request.status, request.approved_by, request.approval_level = M.APPROVED, account, "emergency"
    request.approved_cost = _money(cost_limit, "spending cap", allow_zero=True)
    request.manager = request.manager or account
    _hist(request, account, "emergency_start", reason)
    request.save()
    _make_task(account, request)
    _notify([a for a in _owners(prop) if a.id != account.id], prop, f"Emergency repair started on {prop.name}, please review",
            obj=prop, priority="high")
    return request


def review_emergency(*, account, request: MaintenanceRequest, note: str) -> MaintenanceRequest:
    require(account, request.property, "owner")
    if request.approval_level != "emergency" or request.emergency_reviewed_by_id:
        raise ValidationPlatformError("Nothing to review.")
    if request.approved_by_id == account.id:
        raise PermissionDeniedError("Someone other than the person who started it reviews it.")
    if not (note or "").strip():
        raise ValidationPlatformError("Record the review's conclusion.")
    request.emergency_reviewed_by, request.emergency_review_note = account, note.strip()
    _hist(request, account, "emergency_reviewed", note)
    request.save()
    return request


def _cost_when_done(request, actual_cost):
    """What it cost. Once that is in Finance (or waiting there) it stays, so the repair and the books always agree."""
    from apps.departments.finance.area_money_records import _live

    if not (request.finance_transaction_id and _live([request.finance_transaction_id], waiting=True)):
        return _money(actual_cost, "actual cost", allow_zero=True)
    if actual_cost in (None, "") or _money(actual_cost, "actual cost", allow_zero=True) == request.actual_cost:
        return request.actual_cost
    raise ValidationPlatformError("The cost of this repair is already in Finance, so it can't change here. Leave the cost as it was, "
                                  "and report a new repair for anything extra.")


def _tell_reporter(request, prop, account, action) -> None:
    """Whoever reported a repair hears how it ended. Someone who reported it in their household is told there, once, as they may not be
    able to open the property."""
    if action not in ("complete", "verify", "cancel"):
        return
    from apps.departments.households.models import HouseholdRequest
    from apps.departments.households.repairs import maintenance_closed

    maintenance_closed(request)
    if action == "cancel" or request.reported_by is None or request.reported_by_id == account.id \
            or HouseholdRequest.objects.filter(property_request_id=request.id).exists():
        return
    told = (f"Your repair report {request.reference} at {prop.name} is done. If it isn't fixed, say so."
            if action == "complete" else f"Your repair report {request.reference} at {prop.name} was checked and closed.")
    _notify([request.reported_by], prop, told, obj=prop)


def progress_maintenance(*, account, request: MaintenanceRequest, action: str, actual_cost=None, note="") -> MaintenanceRequest:
    prop = request.property
    acts = actions_for(account, prop)
    is_contractor = request.contractor_account_id == account.id
    if action == "start":
        if request.status != M.APPROVED or not ({"maintenance", "owner"} & acts or is_contractor):
            raise ValidationPlatformError("Only approved work can start, by its manager or contractor.")
        request.status = M.IN_PROGRESS
    elif action == "complete":
        if request.status not in (M.APPROVED, M.IN_PROGRESS) or not ({"maintenance", "owner"} & acts or is_contractor):
            raise ValidationPlatformError("Only work under way can be completed, by its manager or contractor.")
        if not (note or "").strip():
            raise ValidationPlatformError("Describe what was done.")
        request.actual_cost = _cost_when_done(request, actual_cost)
        request.completion_note, request.status = note.strip(), M.COMPLETED
    elif action == "verify":
        if request.status != M.COMPLETED:
            raise ValidationPlatformError("Only completed work can be verified.")
        if not ({"maintenance", "owner"} & acts):
            raise PermissionDeniedError("Only maintenance managers or the owner's authority verify work.")
        last_completer = next((h["by"] for h in reversed(request.history) if h["action"] == "complete"), None)
        completer = UserAccount.objects.filter(username=last_completer).first() if last_completer else None
        own_work = is_contractor or reviewing.is_party(account, accounts=[request.contractor_account, completer])
        alone = decides_alone(account, prop)
        if own_work and not alone:
            raise PermissionDeniedError("Someone other than the contractor or the person who marked it complete verifies it.")
        if own_work:
            note = f"{(note or '').strip()} ({alone})".strip()
        over = request.approved_cost is not None and request.actual_cost is not None and request.actual_cost > request.approved_cost * Decimal("1.10")
        if over and "owner" not in acts and not is_caretaker(account, prop):
            raise PermissionDeniedError("It cost more than 10% over what was approved, so the owner's authority must verify it.")
        request.status, request.verified_by = M.VERIFIED, account
    elif action == "not_fixed":
        if request.status not in (M.COMPLETED, M.VERIFIED) or not reviewing.is_party(account, accounts=[request.reported_by]):
            raise ValidationPlatformError("Only the person who reported it can say it isn't fixed, once it is marked done.")
        if not (note or "").strip():
            raise ValidationPlatformError("Say what is still wrong.")
        request.status, request.verified_by = M.IN_PROGRESS, None
    elif action == "cancel":
        if request.status in (M.COMPLETED, M.VERIFIED, M.CANCELLED) or not ({"maintenance", "owner"} & acts or request.reported_by_id == account.id):
            raise ValidationPlatformError("This can't be cancelled.")
        if not (note or "").strip():
            raise ValidationPlatformError("Give a reason.")
        request.status = M.CANCELLED
    else:
        raise ValidationPlatformError("Unknown action.")
    _hist(request, account, action, note)
    over_cap = (action == "complete" and request.approval_level == "emergency" and request.approved_cost is not None
                and request.actual_cost is not None and request.actual_cost > request.approved_cost)
    if over_cap:  # flagged when it's completed, not only at verify
        _hist(request, account, "over_cap",
              f"Cost {money_text(prop.currency, request.actual_cost)}, over the emergency cap of {money_text(prop.currency, request.approved_cost)}")
    request.save()
    if over_cap:
        _notify(_owners(prop), prop, f"Emergency repair {request.reference} went over its cap", obj=request, priority="high")
    _tell_reporter(request, prop, account, action)
    if action == "not_fixed":
        _notify([x for x in [request.manager, request.contractor_account, *_with_action(prop, "maintenance")] if x is not None and x.id != account.id], prop,
                f"{request.reference} at {prop.name} was reported as not fixed.", obj=prop, priority="high")
    if action == "verify" and request.schedule_id:
        s = request.schedule
        s.last_done = timezone.localdate()
        s.next_due = _add_months(s.last_done, s.every_months, s.last_done.day)
        s.overdue_notified_on = None
        s.save()
    _event(prop, account, f"maintenance_{action}", request.reference, audit=action in ("verify", "cancel", "not_fixed"))
    return request


def add_schedule(*, account, prop, name, category, every_months, next_due, responsible=None, component_id=None) -> MaintenanceSchedule:
    require(account, prop, "maintenance")
    if category not in MaintenanceRequest.Category.values or not (name or "").strip():
        raise ValidationPlatformError("Name it and choose the category.")
    try:
        every = int(every_months)
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("How many months between visits?") from exc
    if not (1 <= every <= 120):
        raise ValidationPlatformError("Between 1 and 120 months.")
    if responsible is not None and not ({"maintenance", "owner"} & actions_for(responsible, prop)):
        raise ValidationPlatformError("The responsible person needs maintenance access to this property.")
    return MaintenanceSchedule.objects.create(property=prop, component=_component(prop, component_id), name=name.strip(), category=category,
                                              every_months=every, next_due=_date(next_due, "first due date"),
                                              responsible=responsible or account, created_by=account)


def property_daily(today=None) -> dict:
    """Rent charges up to today; overdue preventive maintenance raises a
    request once and tells the responsible person and the owners."""
    today = today or timezone.localdate()
    charges = sum(generate_charges(t, today) for t in Tenancy.objects.filter(status__in=["active", "notice"]))
    overdue = 0
    for s in MaintenanceSchedule.objects.filter(active=True, next_due__lt=today, overdue_notified_on__isnull=True).select_related("property"):
        prop = s.property
        open_req = s.requests.exclude(status__in=[M.VERIFIED, M.CANCELLED, M.REJECTED]).exists()
        if not open_req and s.responsible:
            report_maintenance(account=s.responsible, prop=prop, category=s.category, description=f"Preventive: {s.name} (due {s.next_due})",
                               component_id=s.component_id, schedule=s)
        _notify([s.responsible, *_owners(prop)], prop, f"Overdue preventive maintenance on {prop.name}: {s.name}", priority="high")
        s.overdue_notified_on = today
        s.save(update_fields=["overdue_notified_on", "updated_at"])
        overdue += 1
    reminded = remind_insurance(today)
    return {"charges": charges, "overdue_schedules": overdue, "insurance_reminders": reminded}


# --- stage 2: inspections, contractors, value, cover, utilities, farms, rent -----

FARM_TYPES = {"agricultural", "farm", "plantation", "land"}
_CREDENTIAL = re.compile(r"password\s*=|api_key", re.IGNORECASE)
_INCREASE = {LivestockMovement.Kind.BORN, LivestockMovement.Kind.BOUGHT}
_DECREASE = {LivestockMovement.Kind.DIED, LivestockMovement.Kind.SOLD, LivestockMovement.Kind.TRANSFERRED}


def _ops(account, prop, *actions):
    """Operational records follow the property's own grants. Owners pass;
    a basic-only member does not."""
    acts = require(account, prop, "basic")
    if "owner" not in acts and not (set(actions) & acts):
        raise PermissionDeniedError("You don't have access to do this on this property.")
    return acts


def _no_credentials(*values, what="notes"):
    for value in values:
        if value and _CREDENTIAL.search(str(value)):
            raise ValidationPlatformError(f"Don't put passwords or API keys in the {what}.")


def _whole(value, what, allow_zero=False) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError(f"Give the {what} as a whole number.") from exc
    if n < 0 or (n == 0 and not allow_zero):
        raise ValidationPlatformError(f"The {what} must be more than zero.")
    return n


def _farm(prop):
    if prop.property_type not in FARM_TYPES:
        raise ValidationPlatformError(
            "Farm and livestock records are only for agricultural land, farms, plantations or undeveloped land."
        )
    if prop.review_status != R.APPROVED:  # as parts and repairs
        raise ValidationPlatformError("The registration must be approved first.")


# --- inspections (§10) -------------------------------------------------------------------------


def schedule_inspection(*, account, prop, purpose, timing="one_off", scheduled_on=None, component_id=None,
                        contractor_id=None) -> Inspection:
    _ops(account, prop, "inspections")
    if timing not in Inspection.Timing.values:
        raise ValidationPlatformError("An inspection is scheduled or one-off.")
    if not (purpose or "").strip():
        raise ValidationPlatformError("Say what the inspection is for.")
    when = _date(scheduled_on, "inspection date", required=timing == Inspection.Timing.SCHEDULED)
    contractor = None
    if contractor_id:
        contractor = Contractor.objects.filter(id=contractor_id, family_group=prop.family_group).first() if _uuid(contractor_id) else None
        if contractor is None:
            raise ValidationPlatformError("That contractor isn't in this family's register.")
    row = Inspection.objects.create(
        property=prop, component=_component(prop, component_id), timing=timing, purpose=purpose.strip(),
        scheduled_on=when, contractor=contractor, created_by=account, status=Inspection.Status.SCHEDULED,
    )
    _hist(row, account, "scheduled", purpose.strip())
    row.save(update_fields=["history"])
    _event(prop, account, "inspection_scheduled", row.purpose)
    return row


def progress_inspection(*, account, inspection: Inspection, action: str, findings="") -> Inspection:
    prop = inspection.property
    acts = actions_for(account, prop)
    if "basic" not in acts:
        raise PermissionDeniedError("Property not found.")
    subject = bool(inspection.contractor_id and inspection.contractor.account_id
                   and reviewing.is_party(account, accounts=[inspection.contractor.account]))
    if action == "complete" and subject:
        raise PermissionDeniedError("The contractor this inspection is about can't complete it.")
    if action != "complete":
        if "owner" not in acts and "inspections" not in acts:
            raise PermissionDeniedError("You don't have access to do this on this property.")
    S = Inspection.Status
    if action == "start":
        if inspection.status != S.SCHEDULED:
            raise ValidationPlatformError("Only a scheduled inspection can start.")
        inspection.status = S.IN_PROGRESS
    elif action == "complete":
        if inspection.status != S.IN_PROGRESS:
            raise ValidationPlatformError("Start the inspection before recording it as complete.")
        text = (findings or inspection.findings or "").strip()
        if not text:
            raise ValidationPlatformError("Record what you found.")
        inspection.findings = text
        inspection.status = S.COMPLETED
        inspection.completed_by = account
    elif action == "cancel":
        if inspection.status not in (S.SCHEDULED, S.IN_PROGRESS):
            raise ValidationPlatformError("This inspection is already finished.")
        if not (findings or "").strip():
            raise ValidationPlatformError("Say why it's cancelled.")
        inspection.status = S.CANCELLED
    else:
        raise ValidationPlatformError("Unknown action.")
    _hist(inspection, account, action, findings or "")
    inspection.save()
    _event(prop, account, f"inspection_{action}", inspection.purpose, audit=action == "complete")
    return inspection


# --- contractors (§9) --------------------------------------------------------------------------


def _manages_work(account, family_group) -> bool:
    for _prop, acts in visible_properties(account=account, family_group=family_group):
        if {"owner", "maintenance", "inspections"} & acts:
            return True
    return False


def register_contractor(*, account, family_group, name, trade, contact_reference="", username="") -> Contractor:
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    if not _manages_work(account, family_group):
        raise PermissionDeniedError("You don't have access to keep the contractor register.")
    if not (name or "").strip() or not (trade or "").strip():
        raise ValidationPlatformError("Give the contractor's name and trade.")
    linked = None
    if username:
        from apps.platform.identity.models import UserAccount

        linked = UserAccount.objects.filter(username=username).first()
        if linked is None or not has_active_membership(person=linked.person, family_group=family_group):
            raise ValidationPlatformError("That user isn't an active member of this family.")
    return Contractor.objects.create(
        family_group=family_group, name=name.strip(), trade=trade.strip(),
        contact_reference=(contact_reference or "").strip()[:64], account=linked, created_by=account,
    )


def set_contractor_status(*, account, contractor: Contractor, status: str) -> Contractor:
    if not _manages_work(account, contractor.family_group):
        raise PermissionDeniedError("You don't have access to keep the contractor register.")
    if status not in Contractor.Status.values:
        raise ValidationPlatformError("Active, suspended or retired.")
    if contractor.account_id and reviewing.is_party(account, accounts=[contractor.account]):
        raise PermissionDeniedError("A contractor can't change their own standing.")
    contractor.status = status
    contractor.save(update_fields=["status", "updated_at"])
    return contractor


def visible_contractors(*, account, family_group):
    """Contractors engaged on a property this person can see, plus ones they registered."""
    visible_ids = [p.id for p, acts in visible_properties(account=account, family_group=family_group) if "view" in acts]
    return Contractor.objects.filter(family_group=family_group).filter(
        Q(engagements__property_id__in=visible_ids) | Q(created_by=account)
    ).distinct().select_related("account")


def engage_contractor(*, account, prop, contractor_id, scope, starts_on, ends_on=None) -> ContractorEngagement:
    _ops(account, prop, "maintenance", "inspections")
    contractor = Contractor.objects.filter(id=contractor_id, family_group=prop.family_group).first() if _uuid(contractor_id) else None
    if contractor is None:
        raise ValidationPlatformError("That contractor isn't in this family's register.")
    if contractor.status != Contractor.Status.ACTIVE:
        raise ValidationPlatformError("Only an active contractor can be engaged.")
    if not (scope or "").strip():
        raise ValidationPlatformError("Say what they're engaged to do.")
    start = _date(starts_on, "start date")
    end = _date(ends_on, "end date", required=False)
    if end and end < start:
        raise ValidationPlatformError("The engagement can't end before it starts.")
    row = ContractorEngagement.objects.create(
        property=prop, contractor=contractor, scope=scope.strip(), starts_on=start, ends_on=end, created_by=account,
    )
    _event(prop, account, "contractor_engaged", f"{contractor.name}: {scope.strip()[:200]}")
    return row


# --- valuation (§15) ---------------------------------------------------------------------------


def record_valuation(*, account, prop, amount, as_of, basis, valued_by, currency="", component_id=None) -> Valuation:
    """An opinion only. Ownership shares and the owner are left untouched."""
    _ops(account, prop, "finance", "edit")
    if not (basis or "").strip() or not (valued_by or "").strip():
        raise ValidationPlatformError("Say who valued it and on what basis.")
    row = Valuation.objects.create(
        property=prop, component=_component(prop, component_id), amount=_money(amount, "value"),
        currency=(currency or prop.currency or home_currency())[:3], as_of=_date(as_of, "valuation date"),
        basis=basis.strip(), valued_by=valued_by.strip(), recorded_by=account,
    )
    _event(prop, account, "valuation_recorded", f"{money_text(row.currency, row.amount)} as of {row.as_of} (opinion, not a sale)")
    return row


# --- insurance (§16) ---------------------------------------------------------------------------


def record_policy(*, account, prop, provider_name, policy_reference, cover, starts_on, ends_on,
                  premium_reference="") -> InsurancePolicy:
    _ops(account, prop, "finance", "edit")
    if not (provider_name or "").strip() or not (policy_reference or "").strip() or not (cover or "").strip():
        raise ValidationPlatformError("Give the insurer, the policy reference and what it covers.")
    start, end = _date(starts_on, "start date"), _date(ends_on, "end date")
    if end < start:
        raise ValidationPlatformError("The policy can't end before it starts.")
    row = InsurancePolicy.objects.create(
        property=prop, provider_name=provider_name.strip(), policy_reference=policy_reference.strip(),
        cover=cover.strip(), starts_on=start, ends_on=end, premium_reference=(premium_reference or "").strip()[:128],
        recorded_by=account,
    )
    _event(prop, account, "insurance_recorded", row.policy_reference)
    return row


def remind_insurance(today=None) -> int:
    """Tell the owner once when cover ends within 30 days. A reminder is not a renewal."""
    today = today or timezone.localdate()
    horizon = today + datetime.timedelta(days=30)
    sent = 0
    due = InsurancePolicy.objects.filter(
        property__is_archived=False, ends_on__gte=today, ends_on__lte=horizon, last_reminded_on__isnull=True,
    ).select_related("property", "property__owner_person")
    for policy in due:
        owners = [a for a in _owners(policy.property) if a is not None]
        if not owners:
            continue
        _notify(owners, policy.property, f"Insurance on {policy.property.name} ends {policy.ends_on.isoformat()}", obj=policy)
        policy.last_reminded_on = today
        policy.save(update_fields=["last_reminded_on", "updated_at"])
        sent += 1
    return sent


# --- utilities (§18) ---------------------------------------------------------------------------


def add_utility(*, account, prop, kind, account_reference, provider_name, notes="") -> UtilityAccount:
    _ops(account, prop, "finance", "edit")
    if kind not in UtilityAccount.Kind.values:
        raise ValidationPlatformError("Electricity, water, gas, internet or other.")
    if not (account_reference or "").strip() or not (provider_name or "").strip():
        raise ValidationPlatformError("Give the provider and the account reference.")
    _no_credentials(account_reference, provider_name, notes, what="utility notes")
    return UtilityAccount.objects.create(
        property=prop, kind=kind, account_reference=account_reference.strip()[:128],
        provider_name=provider_name.strip(), notes=(notes or "").strip(), recorded_by=account,
    )


def record_reading(*, account, utility: UtilityAccount, read_on, value, unit) -> MeterReading:
    if "basic" not in actions_for(account, utility.property):
        raise PermissionDeniedError("Property not found.")
    _ops(account, utility.property, "finance", "edit")
    if not (unit or "").strip():
        raise ValidationPlatformError("Give the unit.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationPlatformError("Give the meter reading.") from exc
    if amount < 0:
        raise ValidationPlatformError("A meter reading can't be negative.")
    return MeterReading.objects.create(
        utility=utility, read_on=_date(read_on, "reading date"), value=amount, unit=unit.strip()[:32], recorded_by=account,
    )


# --- farms and livestock (§20) -----------------------------------------------------------------


def _approved(prop):
    # Farm records wait for the registration like parts and repairs do.
    if prop.review_status != R.APPROVED:
        raise ValidationPlatformError("The registration must be approved first.")


def add_farm_unit(*, account, prop, name, use) -> FarmUnit:
    _ops(account, prop, "edit")
    _approved(prop)
    _farm(prop)
    if not (name or "").strip() or not (use or "").strip():
        raise ValidationPlatformError("Name the farm unit and how it's used.")
    return FarmUnit.objects.create(property=prop, name=name.strip(), use=use.strip(), created_by=account)


def add_livestock(*, account, prop, species, count, as_of, farm_unit_id=None) -> LivestockGroup:
    _ops(account, prop, "edit")
    _approved(prop)
    _farm(prop)
    if not (species or "").strip():
        raise ValidationPlatformError("Say which animals.")
    unit = None
    if farm_unit_id:
        unit = prop.farm_units.filter(id=farm_unit_id).first() if _uuid(farm_unit_id) else None
        if unit is None:
            raise ValidationPlatformError("That farm unit isn't on this property.")
    return LivestockGroup.objects.create(
        property=prop, farm_unit=unit, species=species.strip(), count=_whole(count, "count", allow_zero=True),
        as_of=_date(as_of, "count date"), recorded_by=account,
    )


def record_movement(*, account, group: LivestockGroup, kind, quantity, reason) -> LivestockMovement:
    """The only way a head count changes."""
    group.refresh_from_db()
    prop = group.property
    _ops(account, prop, "edit")
    _farm(prop)
    if kind not in LivestockMovement.Kind.values:
        raise ValidationPlatformError("Born, died, sold, bought or transferred.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why the count changed.")
    qty = _whole(quantity, "quantity")
    if kind in _INCREASE:
        new_count = group.count + qty
    elif kind in _DECREASE:
        if qty > group.count:
            raise ValidationPlatformError("That would take the count below zero.")
        new_count = group.count - qty
    else:
        raise ValidationPlatformError("Born, died, sold, bought or transferred.")
    group.count = new_count
    group.as_of = timezone.localdate()
    group._count_via_movement = True
    group.save(update_fields=["count", "as_of", "updated_at"])
    return LivestockMovement.objects.create(
        group=group, kind=kind, quantity=qty, reason=reason.strip(), count_after=new_count, recorded_by=account,
    )


# --- rent into Finance (§7.4, D07) -------------------------------------------------------------


def request_rent_payment(*, account, charge: RentCharge, entity_id, from_account_id) -> RentCharge:
    """Ask a D07 fund to pay a rent charge. Maker-checker stays in Finance.

    The description is only the property and the due date: no tenant notes.
    This does not mark the charge paid and does not post a second ledger.
    """
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialEntity

    prop = charge.tenancy.property
    _ops(account, prop, "finance")
    if charge.waived:
        raise ValidationPlatformError("This charge was waived.")
    if charge.status == RentCharge.PayStatus.PAID:
        raise ValidationPlatformError("This charge is already paid.")
    if charge.status == RentCharge.PayStatus.PAYMENT_REQUESTED:
        raise ValidationPlatformError("A payment has already been requested for this charge.")
    entity = FinancialEntity.objects.filter(id=entity_id, family_group=prop.family_group, is_archived=False).first() if _uuid(entity_id) else None
    if entity is None:
        raise ValidationPlatformError("Choose a family fund.")
    category = entity.ledger_accounts.filter(name="Housing and rent").first()
    if category is None:
        raise ValidationPlatformError("This fund has no housing and rent category.")
    from .privacy import is_private

    # A fund other people read and approve never learns the name of a private property.
    named = "a private property" if is_private(prop) and not entity.is_personal else prop.name
    description = f"Rent {named} due {charge.due_on.isoformat()}"
    payment = fin.prepare_payment(
        actor=account, entity=entity, kind="other", amount=charge.amount, from_account_id=from_account_id,
        payee=named, description=description, category_id=category.id,
        source_type="property_rent", source_id=str(charge.id),
    )
    charge.payment_id = payment.id
    charge.status = RentCharge.PayStatus.PAYMENT_REQUESTED
    charge.save(update_fields=["payment_id", "status", "updated_at"])
    _event(prop, account, "rent_payment_requested", description)
    return charge


def sync_rent_payment(charge: RentCharge) -> RentCharge:
    """Paid only when Finance says the payment settled. Rejected or cancelled goes back to unpaid."""
    if charge.status != RentCharge.PayStatus.PAYMENT_REQUESTED or not charge.payment_id:
        return charge
    from apps.departments.finance.models import PaymentRequest

    payment = PaymentRequest.objects.filter(id=charge.payment_id).first()
    if payment is None:
        return charge
    if payment.status == PaymentRequest.Status.SETTLED:
        charge.status = RentCharge.PayStatus.PAID
        charge.save(update_fields=["status", "updated_at"])
        _event(charge.tenancy.property, None, "rent_paid", f"Finance {payment.reference} settled")
    elif payment.status in (PaymentRequest.Status.REJECTED, PaymentRequest.Status.CANCELLED):
        charge.status = RentCharge.PayStatus.UNPAID
        charge.payment_id = None
        charge.save(update_fields=["status", "payment_id", "updated_at"])
        _event(charge.tenancy.property, None, "rent_payment_stopped", f"Finance {payment.reference} {payment.status}")
    return charge
