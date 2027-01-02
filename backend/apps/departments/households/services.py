"""D17 Stage 1 services.

Who sees a household (§24):
  - household administrators (d17.households.administer): everything here,
    and they set households up and grant roles;
  - representatives with an active role: the household view, plus the named
    powers of their role;
  - current members with accounts: the household, its occupants and its rules
    in effect;
  - domestic staff and guests ("limited"): the household's name, the rules
    that concern them, and their own membership only (§24.2);
  - nobody else in the family.
Nothing here opens anyone's private records in other departments (§24.1).
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.context import say
from apps.platform.audit.services import record_audit
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Household, HouseholdEvent, HouseholdMember, HouseholdProperty, HouseholdRole, HouseholdRule

PERM_ADMIN = "d17.households.administer"
M = HouseholdMember.Status
R = HouseholdRule.Status
MEMBER_TRANSITIONS = {
    M.PROPOSED: {M.PENDING, M.ACTIVE, M.ENDED},
    M.PENDING: {M.ACTIVE, M.ENDED},
    M.ACTIVE: {M.ABSENT, M.SUSPENDED, M.DEPARTING, M.ENDED},
    M.ABSENT: {M.ACTIVE, M.DEPARTING, M.ENDED},
    M.SUSPENDED: {M.ACTIVE, M.ENDED},
    M.DEPARTING: {M.ACTIVE, M.ENDED},
    M.ENDED: {M.ARCHIVED},
    M.ARCHIVED: set(),
}


@dataclass
class View:
    level: str | None = None  # "limited" | "member" | "admin"
    powers: set = field(default_factory=set)
    membership: HouseholdMember | None = None

    def can(self, power: str) -> bool:
        return self.level == "admin" or power in self.powers


class Ctx:
    def __init__(self, account, family_group):
        self.account = account
        self.family_group = family_group
        self.member = has_active_membership(person=account.person, family_group=family_group)
        self.admin = self.member and has_permission(account=account, family_group=family_group, permission_code=PERM_ADMIN)


def _may_name(household, person):
    """Who may be told a household member's name: whoever sees its members in full (not staff or guests), and them."""
    def allowed(account) -> bool:
        return account.person_id == person.id or view_of(Ctx(account, household.family_group), household).level in ("member", "admin")

    return allowed


def active_roles(household, account, at=None):
    at = at or timezone.now()
    return household.roles.filter(account=account, revoked_at__isnull=True).filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=at), Q(expires_at__isnull=True) | Q(expires_at__gt=at)
    )


def view_of(ctx: Ctx, household: Household) -> View:
    if not ctx.member or household.family_group_id != ctx.family_group.id:
        return View()
    if ctx.admin:
        return View(level="admin")
    membership = household.members.filter(person=ctx.account.person, status__in=HouseholdMember.CURRENT).first()
    powers = set()
    for role in active_roles(household, ctx.account):
        powers |= set(role.powers or [])
    if powers:
        return View(level="member", powers=powers, membership=membership)
    if membership is None:
        return View()
    level = "limited" if membership.occupancy in HouseholdMember.LIMITED else "member"
    return View(level=level, membership=membership)


def get_household(*, account, household_id, family_group):
    ctx = Ctx(account, family_group)
    try:
        household = Household.objects.get(id=household_id, family_group=family_group)
    except (Household.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Household not found.") from exc
    view = view_of(ctx, household)
    if view.level is None:
        raise PermissionDeniedError("Household not found.")
    return household, view, ctx


def my_households(*, account, family_group):
    ctx = Ctx(account, family_group)
    out = []
    for h in Household.objects.filter(family_group=family_group).exclude(status=Household.Status.ARCHIVED):
        view = view_of(ctx, h)
        if view.level:
            out.append((h, view))
    return out


def _require(view: View, power: str):
    if not view.can(power):
        raise PermissionDeniedError("Your household role doesn't include that.")


def _log(household, actor, action, summary, detail=None):
    HouseholdEvent.objects.create(household=household, actor=actor, action=action, detail=detail or {})
    record_audit(department="D17", action=f"household.{action}", summary=summary, actor=actor,
                 family_group=household.family_group, object_type="Household", object_id=str(household.id), after=detail)


# ---- households ----------------------------------------------------------------------


def create_household(*, account, family_group, data: dict) -> Household:
    ctx = Ctx(account, family_group)
    if not ctx.admin:
        raise PermissionDeniedError("Only household administrators can register households.")
    name = (data.get("name") or "").strip()
    if not name:
        raise ValidationPlatformError("A household needs a name.")
    try:
        category = Household.Category(data.get("category")).value
    except ValueError as exc:
        raise ValidationPlatformError("Choose a household category.") from exc
    household = Household.objects.create(
        family_group=family_group, name=name[:255], category=category,
        location=(data.get("location") or "").strip()[:255], description=(data.get("description") or "").strip(),
        created_by=account,
    )
    _log(household, account, "created", f"Household registered: {household.name}", {"category": category})
    say(f"New household: “{household.name}”")
    return household


def update_household(*, account, household, view: View, data: dict) -> Household:
    _require(view, "manage_information")
    changed = []
    for f in ("name", "location", "description"):
        if f in data:
            value = (data[f] or "").strip()
            if f == "name" and not value:
                raise ValidationPlatformError("A household needs a name.")
            setattr(household, f, value[:255] if f != "description" else value)
            changed.append(f)
    if "status" in data:
        if view.level != "admin":
            raise PermissionDeniedError("Only household administrators change a household's status.")
        try:
            household.status = Household.Status(data["status"]).value
        except ValueError as exc:
            raise ValidationPlatformError("Unknown status.") from exc
        changed.append("status")
    household.save()
    _log(household, account, "updated", f"Household updated: {household.name}", {"changed": changed})
    say(f"The household “{household.name}” was updated")
    return household


def _may_house_people_in(account, prop) -> bool:
    """A family property: whoever may see it. A private one: its owner, or the guardian of the child who owns it."""
    from apps.departments.places import people, registry

    registry.load()
    kind = registry.kind_of("property")
    return not kind.is_private(prop) or people.is_owner(account, kind, prop, prop.family_group)


def link_property(*, account, household, view: View, property_id, basis: str, is_primary=False, starts_on=None):
    """Occupancy, not ownership (§3.2, rule 1). The property must be one the
    person linking it is allowed to see in D05."""
    from apps.departments.properties.models import Property

    _require(view, "manage_information")
    if not can_view_record(account=account, family_group=household.family_group, object_type="Property", object_id=property_id):
        raise ValidationPlatformError("Property not found.")
    prop = Property.objects.get(id=property_id)
    if not _may_house_people_in(account, prop):
        raise PermissionDeniedError("Only the owner of a private property can say a household lives there.")
    from apps.departments.properties import privacy as pv

    private = pv.is_private(prop)
    try:
        basis = HouseholdProperty.Basis(basis).value
    except ValueError as exc:
        raise ValidationPlatformError("Say on what basis the household occupies it.") from exc
    if is_primary:
        household.properties.filter(is_primary=True).update(is_primary=False)
    link = HouseholdProperty.objects.create(household=household, property=prop, basis=basis, is_primary=bool(is_primary), starts_on=starts_on,
                                            private_home=private)
    _log(household, None if private else account, "property_linked", "A home was linked to the household" if private else "Property linked to household",
         {"basis": basis} if private else {"property_id": str(prop.id), "basis": basis})
    return link


def end_property_link(*, account, household, link, ended_on=None, view: View | None = None, by_owner=False):
    """"Moved out": the household no longer lives at the property. Nothing else ended this link before.
    The household's managers may do it, and so may the owner of the property (`by_owner`, checked by the property's own rules)."""
    if view is not None and not by_owner:
        _require(view, "manage_information")
    if link.household_id != household.id:
        raise ValidationPlatformError("That property isn't linked to this household.")
    if link.ended_on:
        raise ValidationPlatformError("They have already moved out.")
    when = ended_on or timezone.localdate()
    if when > timezone.localdate():
        raise ValidationPlatformError("The date they moved out can't be in the future.")
    if link.starts_on and when < link.starts_on:
        raise ValidationPlatformError("The date they moved out can't be before they moved in.")
    link.ended_on = when
    link.save(update_fields=["ended_on", "updated_at"])
    from .home_asks import is_private_home, link_ended

    if is_private_home(link):  # the history never names a private home
        _log(household, None if by_owner else account, "property_moved_out", "Moved out of a home", {"ended_on": str(when)})
        link_ended(household=household, link=link, actor=account, by_owner=by_owner)
    else:
        _log(household, account, "property_moved_out", "Moved out of a property", {"property_id": str(link.property_id), "ended_on": str(when)})
    return link


# ---- membership -----------------------------------------------------------------------


def add_member(*, account, household, view: View, person, occupancy: str, starts_on=None, expected_end=None,
               status: str = M.ACTIVE, responsibilities: str = "") -> HouseholdMember:
    _require(view, "manage_membership")
    try:
        occupancy = HouseholdMember.Occupancy(occupancy).value
        status = M(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown occupancy or status.") from exc
    if status not in {M.PROPOSED, M.PENDING, M.ACTIVE}:
        raise ValidationPlatformError("A new member starts as proposed, pending approval or active.")
    in_family = has_active_membership(person=person, family_group=household.family_group)
    if not in_family and occupancy not in HouseholdMember.LIMITED:
        # Staff and guests needn't be family members; residents must be.
        raise ValidationPlatformError("Residents must be members of this family group; staff and guests needn't be.")
    if household.members.filter(person=person, status__in=HouseholdMember.CURRENT | {M.PROPOSED, M.PENDING}).exists():
        raise ValidationPlatformError("That person is already part of this household.")
    if expected_end and starts_on and expected_end < starts_on:
        raise ValidationPlatformError("The expected end must be after the start.")
    member = HouseholdMember.objects.create(
        household=household, person=person, occupancy=occupancy, status=status,
        starts_on=starts_on or (timezone.localdate() if status == M.ACTIVE else None), expected_end=expected_end,
        responsibilities=(responsibilities or "").strip(), added_by=account,
    )
    _log(household, account, "member_added", "Household member added",
         {"person_id": str(person.id), "occupancy": occupancy, "status": status})
    say(f"The household “{household.name}” was updated",
        named=f"{person.display_name} was added to the household “{household.name}”", may_name=_may_name(household, person))
    return member


def change_member_status(*, account, household, view: View, member: HouseholdMember, status: str, reason: str = "") -> HouseholdMember:
    is_self = member.person_id == account.person_id
    try:
        status = M(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    # Members may record their own absence or departure; everything else needs the power.
    if not (is_self and status in {M.ABSENT, M.ACTIVE, M.DEPARTING} and member.status in HouseholdMember.CURRENT):
        _require(view, "manage_membership")
    old = member.status
    if status not in MEMBER_TRANSITIONS.get(old, set()):
        raise ValidationPlatformError(f"A membership can't go from {old} to {status}.")
    reason = (reason or "").strip()
    if status in {M.ENDED, M.SUSPENDED} and not reason:
        raise ValidationPlatformError(f"Give a reason for {status}.")
    if status == M.ENDED:
        # Departure ends the membership; it doesn't erase it (§4.2).
        member.ended_on = timezone.localdate()
        member.end_reason = reason
    if status == M.ACTIVE and member.starts_on is None:
        member.starts_on = timezone.localdate()
    member.status = status
    member.save()
    _log(household, account, "member_status", "Household membership changed",
         {"person_id": str(member.person_id), "from": old, "to": status, "reason": reason})
    if status == M.ENDED:
        from .handoff import member_left

        member_left(household, member.person, reason, account)
    say(f"The household “{household.name}” was updated",
        named=f"{member.person.display_name} is no longer in the household “{household.name}”" if status == M.ENDED else "",
        may_name=_may_name(household, member.person))
    return member


# ---- roles (representatives) ----------------------------------------------------------


def grant_role(*, account, household, view: View, grantee, role: str, powers, title: str = "", purpose: str = "",
               starts_at=None, expires_at=None) -> HouseholdRole:
    """Admins grant any powers; a representative may only pass on powers they
    hold themselves (never more than their own authority)."""
    if view.level != "admin" and "manage_membership" not in view.powers:
        raise PermissionDeniedError("You can't grant household roles.")
    try:
        role = HouseholdRole.Role(role).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown role.") from exc
    if not isinstance(powers, list) or not powers or not set(powers) <= set(HouseholdRole.POWERS):
        raise ValidationPlatformError(f"Choose powers from: {', '.join(HouseholdRole.POWERS)}.")
    if view.level != "admin" and not set(powers) <= view.powers:
        raise PermissionDeniedError("You can only grant powers you hold yourself.")
    if not has_active_membership(person=grantee.person, family_group=household.family_group):
        raise ValidationPlatformError("Representatives must be members of this family group.")
    if expires_at and starts_at and expires_at <= starts_at:
        raise ValidationPlatformError("A role must expire after it starts.")
    if expires_at and expires_at <= timezone.now():
        raise ValidationPlatformError("The expiry must be in the future.")
    if role == HouseholdRole.Role.CUSTOM and not (title or "").strip():
        raise ValidationPlatformError("Name a custom role.")
    granted = HouseholdRole.objects.create(
        household=household, account=grantee, role=role, title=(title or "").strip()[:128], powers=sorted(set(powers)),
        purpose=(purpose or "").strip(), starts_at=starts_at, expires_at=expires_at, granted_by=account,
    )
    _log(household, account, "role_granted", f"Household role granted to {grantee.username}",
         {"role": role, "powers": granted.powers, "expires_at": str(expires_at) if expires_at else None})
    return granted


def revoke_role(*, account, household, view: View, role: HouseholdRole, reason: str) -> HouseholdRole:
    if not (view.level == "admin" or role.granted_by_id == account.id or role.account_id == account.id):
        raise PermissionDeniedError("Only an administrator, whoever granted the role, or its holder can end it.")
    if role.revoked_at:
        raise ValidationPlatformError("This role has already ended.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Give a reason.")
    role.revoked_at = timezone.now()
    role.revoke_reason = reason
    role.save()
    _log(household, account, "role_revoked", f"Household role ended for {role.account.username}", {"reason": reason})
    from .handoff import helper_left

    helper_left(household, role.account, account)
    return role


# ---- rules ---------------------------------------------------------------------------------


def effective_status(rule: HouseholdRule, on=None) -> str:
    d = on or timezone.localdate()
    if rule.status == R.IN_EFFECT:
        if rule.expires_on and rule.expires_on < d:
            return R.EXPIRED
        if rule.effective_from and rule.effective_from > d:
            return "scheduled"
    return rule.status


def visible_rules(*, household, view: View):
    rules = household.rules.all()
    if view.level == "limited":
        return [r for r in rules if effective_status(r) == R.IN_EFFECT and r.category in HouseholdRule.STAFF_VISIBLE | {HouseholdRule.Category.QUIET_HOURS}]
    if not view.can("manage_rules"):
        return [r for r in rules if effective_status(r) in {R.IN_EFFECT, "scheduled"}]
    return list(rules)


def draft_rule(*, account, household, view: View, category: str, title: str, text: str, supersedes=None,
               effective_from=None, review_on=None, expires_on=None) -> HouseholdRule:
    _require(view, "manage_rules")
    try:
        category = HouseholdRule.Category(category).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown rule category.") from exc
    title, text = (title or "").strip(), (text or "").strip()
    if not title or not text:
        raise ValidationPlatformError("A rule needs a title and text.")
    if supersedes is not None and (supersedes.household_id != household.id or supersedes.status != R.IN_EFFECT):
        raise ValidationPlatformError("Only a rule in effect in this household can be amended.")
    if expires_on and effective_from and expires_on < effective_from:
        raise ValidationPlatformError("A rule must expire after it takes effect.")
    rule = HouseholdRule.objects.create(
        household=household, category=category, title=title[:255], text=text, supersedes=supersedes,
        effective_from=effective_from, review_on=review_on, expires_on=expires_on, author=account,
    )
    _log(household, account, "rule_drafted", f"Household rule drafted: {rule.title}",
         {"rule_id": str(rule.id), "amends": str(supersedes.id) if supersedes else None})
    return rule


def publish_rule(*, account, household, view: View, rule: HouseholdRule) -> HouseholdRule:
    _require(view, "manage_rules")
    if rule.status != R.DRAFT:
        raise ValidationPlatformError("Only a draft can be published.")
    with transaction.atomic():
        if rule.supersedes_id:
            HouseholdRule.objects.filter(id=rule.supersedes_id).update(status=R.SUPERSEDED)
        rule.status = R.IN_EFFECT
        rule.effective_from = rule.effective_from or timezone.localdate()
        rule.approved_by = account
        rule.approved_at = timezone.now()
        rule.save()
        _log(household, account, "rule_published", f"Household rule in effect: {rule.title}", {"rule_id": str(rule.id)})
    return rule


def archive_rule(*, account, household, view: View, rule: HouseholdRule, reason: str) -> HouseholdRule:
    _require(view, "manage_rules")
    if rule.status == R.ARCHIVED:
        raise ValidationPlatformError("Already archived.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    rule.status = R.ARCHIVED
    rule.save()
    _log(household, account, "rule_archived", f"Household rule archived: {rule.title}", {"reason": reason})
    return rule


def today() -> datetime.date:
    return timezone.localdate()
