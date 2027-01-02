"""Who may see a property and what they may do with it, and the small helpers the other modules share."""

from __future__ import annotations

import datetime
import re

from apps.departments.businesses import reviewing
from apps.departments.businesses.privacy import owner_authority
from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from decimal import Decimal, InvalidOperation
from django.db.models import Q
from django.utils import timezone

from . import part_access as pa
from . import privacy as pv
from .models import MaintenanceRequest, Property, PropertyAccessGrant, PropertyEvent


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
    return acts & {"basic", "view", "parts"} if hold == "hold" else acts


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
        acts |= _granted(g)
    return acts | ({"basic", "parts"} if _operates_part(account, prop) else set())


def _operates_part(account, prop) -> bool:
    from . import operating

    return any(part for fn in pa.SOURCES for part, _acts in fn(account, prop)) or operating.operates_whole(account, prop)


def _granted(g) -> set[str]:
    """Access to the whole property counts everywhere; access to some parts counts only there (part_access.py), so on the
    property itself it only says that there is something to open."""
    return {"basic", "parts"} if g.component_ids else {"basic", "view", *[a for a in g.actions if a in ACTIONS]}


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
        acts |= _granted(g)  # working on it means seeing it
    if _operates_part(account, prop):
        acts |= {"basic", "parts"}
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


def actions_on(account, prop, part=None) -> set[str]:
    acts = actions_for(account, prop)
    return acts | pa.rights_on(account, prop, part) if part and "parts" in acts else acts


def _business_manager(account, business_id) -> bool:
    from apps.departments.businesses.models import BusinessMember
    from apps.departments.businesses.services import active_members

    if not _uuid(business_id):
        return False
    m = BusinessMember.objects.filter(business_id=business_id, account=account).select_related("business").first()
    return bool(m and active_members(m.business).filter(account=account, role__in=["owner", "administrator"]).exists())


def require(account, prop, action: str, part=None) -> set[str]:
    """What they may do, or a refusal. `part` is the component it is about: someone with access to that part may act there."""
    acts = actions_on(account, prop, part)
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


def _with_action(prop, action, part=None) -> list:
    from . import operating

    whole = {g.grantee for g in active_grants(prop).select_related("grantee") if action in g.actions and not g.component_ids
             and has_active_membership(person=g.grantee.person, family_group=prop.family_group)}
    return list(whole | set(pa.people_with(prop, action, part))) + operating.people_with(prop, action, part) + _owners(prop)


def _notify(accounts, prop, title, obj=None, priority="normal"):
    from apps.platform.notifications.services import create_notification

    for a in {x.id: x for x in accounts if x is not None}.values():
        create_notification(recipient=a, department="D05", family_group=prop.family_group, title=title[:255], priority=priority,
                            locked_preview="Property update", source_object_type=type(obj or prop).__name__,
                            source_object_id=str((obj or prop).id))


def _event(prop, actor, action, note="", from_status="", to_status="", audit=True, unnamed=False):
    """`unnamed`: done by the business that runs the place. The property's history says what, not who; the family's log has who."""
    PropertyEvent.objects.create(property=prop, actor=None if unnamed else actor, action=action, note=note[:5000], from_status=from_status, to_status=to_status)
    if audit:
        record_audit(department="D05", action=f"property.{action}", summary=f"{prop.public_id}: {action}"[:255], actor=actor,
                     family_group=prop.family_group, object_type="Property", object_id=str(prop.id))


MONEY_TOO_BIG = Decimal(10) ** 12  # the columns hold 12 digits before the point


def _money(value, what="amount", allow_zero=False) -> Decimal:
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationPlatformError(f"Give the {what}.") from exc
    if not d.is_finite():
        raise ValidationPlatformError(f"Give the {what}.")
    if d < 0 or (d == 0 and not allow_zero):
        raise ValidationPlatformError(f"The {what} must be more than zero.")
    if d >= MONEY_TOO_BIG:
        raise ValidationPlatformError(f"The {what} is too large.")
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


_CREDENTIAL = re.compile(r"password\s*=|api_key", re.IGNORECASE)


def _ops(account, prop, *actions, part=None):
    """Operational records follow the property's own grants. Owners pass;
    a basic-only member does not."""
    acts = require(account, prop, "basic", part)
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
