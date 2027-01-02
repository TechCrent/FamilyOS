"""D07 Phase 2 services.

Who can do what with a financial entity (§3.2, §59, §63.1). Who moves the money in each account: keepers.py.
  - the owner of a personal entity: everything;
  - explicit grants: summary < view < manage, plus approve (implies view);
  - an active D07 emergency-access grant: view, read-only and recorded;
  - nobody else - family administrators, governance leaders and technical
    staff get nothing by default.
People also see their own part of an entity's business without any grant:
their contribution dues, their expense claims, and loans made to them.

Maker-checker (§18.4, §24.4, §46.1): whoever prepares a payment never approves
it; a claimant never reviews their own claim; the person who approved a claim
(and so prepared its payment) never settles it. On personal entities the owner
acts alone - there's no one to check.
"""

from __future__ import annotations

import calendar
import datetime
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.platform.common.home import home_currency
from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_emergency_access, is_minor
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import charges, ledger, marks, payment_rules, periods
from .private_names import scrub
from .keepers import (
    answers_for,
    check_closing,
    check_held,
    check_keeper,
    check_kind,
    confirmers_of,
    first_keeper,
    handover_dict,
    handovers_for,
    holder,
    holds,
    holds_any,
    keeper_or_managers,
    keepers_of,
    kept_funds,
    make_place,
    may_move,
    people_of,
    place_label,
    places_of,
    posted,
    require_move,
    tell_recorders,
    waiting_for,
)
from .keepers import name as name_of_keeper
from .ledger import Line, money, positive
from .models import (
    ZERO,
    AccountingPeriod,
    Budget,
    BudgetLine,
    ContributionDue,
    ContributionPlan,
    ExchangeRate,
    ExpenseClaim,
    FamilyFinanceApprover,
    FinanceEvent,
    FinancialAccessGrant,
    FinancialAccount,
    FinancialEntity,
    LedgerAccount,
    Loan,
    PaymentApproval,
    PaymentRequest,
    Reconciliation,
    RepaymentReport,
    Transaction,
    TransactionRevision,
)

PERM_CREATE_COLLECTIVE = "d07.entities.create"
G = FinancialAccessGrant.AccessLevel
T = Transaction
P = PaymentRequest.Status
C = ExpenseClaim.Status
RANK = {G.SUMMARY: 1, G.MEMBER: 1, G.VIEW: 2, G.MANAGE: 3}


# --- access ------------------------------------------------------------------


@dataclass
class Access:
    summary: bool = False
    view: bool = False
    manage: bool = False
    approve: bool = False
    owner: bool = False
    via_emergency: bool = False
    # Holds at least one of the fund's accounts. Which ones: keepers.may_move.
    keeper: bool = False
    member: bool = False
    # Under 18: sees that records exist, never amounts or totals.
    minor: bool = False
    # Looks after the child whose own book this is.
    guardian: bool = False

    @property
    def any(self) -> bool:
        return self.summary

    def as_dict(self) -> dict:
        return {"summary": self.summary, "view": self.view, "manage": self.manage, "approve": self.approve,
                "owner": self.owner, "via_emergency": self.via_emergency, "keeper": self.keeper, "member": self.member,
                "minor": self.minor, "guardian": self.guardian}


def _day(d) -> str:
    """A date as people write it, "15 Jan 2027", for history and notices."""
    return f"{d.day} {d:%b %Y}"


def console_only(account, entity) -> dict | None:
    """For the console: nobody else can use this fund yet. Names the family member who holds the console, as the first
    person to give access to. None once anyone has access, or for anyone but the console."""
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import is_console_office, name_of, steward_of

    if entity.is_personal or not is_console_office(account):
        return None
    if active_grants(entity).exclude(account=account).exists() or entity.accounts.filter(
            Q(keeper__isnull=False) | Q(held_by__isnull=False), is_archived=False).exists():
        return None
    steward = steward_of(account)
    own = UserAccount.objects.filter(person=steward, is_active=True, is_console_holder=False).first() if steward else None
    if own is not None and not has_active_membership(person=steward, family_group=entity.family_group):
        own = None
    return {"first": {"username": own.username, "name": name_of(own)} if own else None}


def active_grants(entity=None):
    now = timezone.now()
    qs = FinancialAccessGrant.objects.filter(is_archived=False).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    return qs.filter(entity=entity) if entity is not None else qs


# The console sees and manages the
# family's own funds. Approving stays with the fund's approvers, and every
# other book (personal, household, branch, trust) stays closed to it.
CONSOLE_FUND_TYPES = (FinancialEntity.EntityType.FAMILY_FUND, FinancialEntity.EntityType.PURPOSE_FUND)


def _console_fund(account, entity: FinancialEntity) -> bool:
    from apps.surfaces.console import manages_family

    if not manages_family(account, entity.family_group):
        return False
    return entity.entity_type in CONSOLE_FUND_TYPES or _family_place_book(entity)


def _family_place_book(entity: FinancialEntity) -> bool:
    """The console also sees the money of every family business, property and deal, and records in it. Only a
    book that places clearly chosen as the family's use: one private place, or one nobody has chosen for yet, keeps the book closed."""
    if entity.is_personal or entity.entity_type not in (FinancialEntity.EntityType.BUSINESS, FinancialEntity.EntityType.PROPERTY):
        return False
    from apps.departments.places import registry
    from apps.departments.properties.privacy import business_of

    from .area_money import places_using

    registry.load()
    kinds, using = registry.kinds(), places_using([entity.id], deleted=True).get(entity.id, [])
    live = places_using([entity.id]).get(entity.id, [])
    for kind_name, place_id in using:
        kind = kinds.get(kind_name)
        place = _raw_place(kind_name, place_id)  # deleted ones too: their records are still in the book
        if place is None or not getattr(place, "ownership", "") or kind.is_private(place):
            return False
        owner_business = business_of(place) if kind_name == "property" else None
        if owner_business is not None and not owner_business.ownership:
            return False
    return bool(live)


def _raw_place(kind_name, place_id):
    from django.apps import apps

    from .marks import PLACE_RAW, deal_model

    model = deal_model() if kind_name == "deal" else apps.get_model(*PLACE_RAW[kind_name])
    return model.objects.filter(id=place_id).first() if model is not None else None


# Family-wide approvers cover these funds when the fund names no approvers of its own.
FAMILY_APPROVER_TYPES = CONSOLE_FUND_TYPES


def is_child(account) -> bool:
    person = getattr(account, "person", None)
    return bool(person is not None and person.date_of_birth and is_minor(person))


def family_approvers(family_group) -> list:
    from apps.platform.common.request_cache import remembered

    def load():
        rows = FamilyFinanceApprover.objects.filter(family_group=family_group).select_related("account__person")
        return [r.account for r in rows if r.account.is_active and has_active_membership(person=r.account.person, family_group=family_group)]

    return list(remembered(("family_approvers", getattr(family_group, "pk", None)), load))


def _uses_family_approvers(entity) -> bool:
    return entity.entity_type in FAMILY_APPROVER_TYPES and not active_grants(entity).filter(access_level=G.APPROVE).exists()


def access_of(account, entity: FinancialEntity) -> Access:
    from apps.platform.common.request_cache import remembered

    a = remembered(("finance_access", getattr(account, "pk", None), entity.pk), lambda: _access_of(account, entity))
    return Access(**vars(a))  # a copy: callers may not change what's remembered


# ---- children's money (finance plan, Part A) ----------------------------------------------------


def _child_money_grants(person, family_group):
    from apps.platform.common.request_cache import remembered

    from .models import ChildMoneyAccess

    def load():
        today = timezone.localdate()
        return list(ChildMoneyAccess.objects.filter(child=person, family_group=family_group, ended_at__isnull=True).filter(
            Q(ends_on__isnull=True) | Q(ends_on__gte=today)))

    return remembered(("child_money", getattr(person, "pk", None), getattr(family_group, "pk", None)), load)


def child_sees_amounts(account, entity) -> bool:
    """A child may see this fund's amounts: their parent, guardian or the family manager allowed it."""
    person = getattr(account, "person", None)
    if person is None:
        return False
    return any(g.entity_id in (None, entity.id) for g in _child_money_grants(person, entity.family_group))


def wards(account, family_group) -> set:
    """The children whose own money this person looks after: named by the family's manager, or by an approved
    delegation that covers finance. Never past 18, and never by someone under 18 themselves."""
    from apps.platform.common.request_cache import remembered

    def load():
        from apps.platform.authz.authority import has_delegated_authority
        from apps.platform.authz.models import DelegatedAuthority

        from .models import ChildMoneyGuardian

        person = getattr(account, "person", None)
        if person is None or is_circle(account) or is_child(account) or not has_active_membership(person=person, family_group=family_group):
            return set()
        kids = {g.child for g in ChildMoneyGuardian.objects.filter(account=account, family_group=family_group, ended_at__isnull=True)
                .select_related("child")}
        for d in DelegatedAuthority.objects.filter(representative=person, family_group=family_group,
                                                   status=DelegatedAuthority.Status.APPROVED).select_related("represented"):
            if has_delegated_authority(representative_account=account, represented_person=d.represented, family_group=family_group,
                                       department="D07", resource_type="FinancialEntity", action="manage"):
                kids.add(d.represented)
        return {k.id for k in kids if k.date_of_birth and is_minor(k) and not k.is_deceased and has_active_membership(person=k, family_group=family_group)}

    return set(remembered(("money_wards", getattr(account, "pk", None), getattr(family_group, "pk", None)), load))


def no_longer_looked_after(account, family_group) -> set:
    """The children (or, now, adults) whose money this person was named to look after and no longer does."""
    from .models import ChildMoneyGuardian

    named = set(ChildMoneyGuardian.objects.filter(account=account, family_group=family_group).values_list("child_id", flat=True))
    return named - wards(account, family_group) if named else set()


def owner_side(entity) -> list:
    """Who hears about a personal book: its owner and, for a child's, whoever looks after their money."""
    if not entity.owner_person_id:
        return []
    people = [*accounts_of(entity.owner_person), *guardians_of(entity.owner_person, entity.family_group)]
    return list({a.id: a for a in people if a.is_active}.values())


def guardians_of(child, family_group) -> list:
    """The accounts that look after this child's money and private things."""
    from .models import ChildMoneyGuardian

    people = [g.account for g in ChildMoneyGuardian.objects.filter(child_id=child.id, family_group=family_group,
                                                                    ended_at__isnull=True).select_related("account__person")
               if child.id in wards(g.account, family_group)]
    from apps.platform.authz.models import DelegatedAuthority

    for d in DelegatedAuthority.objects.filter(represented_id=child.id, family_group=family_group,
                                               status=DelegatedAuthority.Status.APPROVED).select_related("representative"):
        people += [a for a in accounts_of(d.representative) if child.id in wards(a, family_group)]
    return list({a.id: a for a in people if a.is_active}.values())


def name_money_guardian(*, actor, family_group, child, account, reason: str):
    from .models import ChildMoneyGuardian

    if not can_assign_roles(actor, family_group):
        raise PermissionDeniedError("Only the family's manager or a finance administrator can choose who looks after a child's money.")
    if not child.date_of_birth or not is_minor(child) or not has_active_membership(person=child, family_group=family_group):
        raise ValidationPlatformError("This is for family members under 18.")
    if is_circle(account):
        raise ValidationPlatformError("Choose a member of this family.")
    if account.id == actor.id:
        raise PermissionDeniedError("You can't choose yourself. Ask the family's manager.")
    _adult_member(account, family_group)
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why, so it's clear later.")
    if ChildMoneyGuardian.objects.filter(child=child, account=account, family_group=family_group, ended_at__isnull=True).exists():
        raise ValidationPlatformError("They already look after this child's money.")
    row = ChildMoneyGuardian.objects.create(family_group=family_group, child=child, account=account, named_by=actor, reason=reason)
    _guardian_changed(row, actor, "money_guardian_named", f"{account.person} now looks after {child}'s money", reason)
    return row


def end_money_guardian(*, actor, row, reason: str):
    if not can_assign_roles(actor, row.family_group):
        raise PermissionDeniedError("Only the family's manager or a finance administrator can change who looks after a child's money.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why.")
    if row.ended_at is None:
        row.ended_at, row.ended_by, row.end_reason = timezone.now(), actor, reason
        row.save(update_fields=["ended_at", "ended_by", "end_reason", "updated_at"])
        _guardian_changed(row, actor, "money_guardian_ended", f"{row.account.person} no longer looks after {row.child}'s money", reason)
    return row


def _guardian_changed(row, actor, action, words, reason):
    from apps.platform.notifications.services import create_notification

    record_audit(department="D07", action=f"finance.{action}", summary=f"{words}: {reason}"[:255], actor=actor,
                 family_group=row.family_group, object_type="Person", object_id=str(row.child_id))
    # The one named, the child, and the child's parents or guardians.
    told = [row.account, *_child_people_to_tell(row.child, row.family_group, actor)]
    for acct in {a.id: a for a in told}.values():
        create_notification(recipient=acct, department="D07", family_group=row.family_group, title=words, body=reason,
                            locked_preview="Money access changed")


def is_guardian_of(account, child, family_group) -> bool:
    """A parent or guardian, by an approved guardian delegation that's in force. Someone named only to look after the
    child's own money (wards) isn't one: they don't decide what the child sees of the family's."""
    from apps.platform.authz.authority import GUARDIAN_BASES, active_delegations

    if account is None or getattr(account, "person", None) is None:
        return False
    return active_delegations(representative_person=account.person, represented_person=child, family_group=family_group).filter(
        basis__in=[b.value for b in GUARDIAN_BASES]).exists()


def can_manage_child_money(account, child, family_group) -> bool:
    from apps.surfaces.console import manages_family

    if child is None or not child.date_of_birth or not is_minor(child):
        return False
    return is_guardian_of(account, child, family_group) or manages_family(account, family_group)


def _child_people_to_tell(child, family_group, actor):
    from apps.platform.authz.authority import GUARDIAN_BASES
    from apps.platform.authz.models import DelegatedAuthority

    people = [a for a in accounts_of(child)]
    guardians = DelegatedAuthority.objects.filter(represented=child, family_group=family_group, status=DelegatedAuthority.Status.APPROVED,
                                                  basis__in=[b.value for b in GUARDIAN_BASES]).select_related("representative")
    for d in guardians:
        people.extend(accounts_of(d.representative))
    return [a for a in {a.id: a for a in people}.values() if a.id != actor.id]


def grant_child_money(*, actor, family_group, child, entity=None, reason: str, ends_on=None):
    from .models import ChildMoneyAccess

    reason = (reason or "").strip()
    if not can_manage_child_money(actor, child, family_group):
        raise PermissionDeniedError("Only a parent or guardian, or the family's manager, can allow this.")
    if not reason:
        raise ValidationPlatformError("Say why, so it's clear later.")
    end = _parse_date(ends_on, "end date") if ends_on else None
    if end and end < timezone.localdate():
        raise ValidationPlatformError("The end date has already passed.")
    if entity is not None:
        if entity.family_group_id != family_group.id:
            raise ValidationPlatformError("That fund isn't in this family.")
        if not any(a.summary for a in [_access_of_plain(child, entity)]):
            raise ValidationPlatformError("They can't see that fund at all, so there's nothing to show.")
    live = ChildMoneyAccess.objects.filter(child=child, family_group=family_group, entity=entity, ended_at__isnull=True)
    if live.exists():
        raise ValidationPlatformError("They can already see the amounts there.")
    grant = ChildMoneyAccess.objects.create(family_group=family_group, child=child, entity=entity, granted_by=actor, reason=reason, ends_on=end)
    where = entity.name if entity else "every fund they can see"
    record_audit(department="D07", action="finance.child_money_allowed", summary=f"{child} may see amounts in {where}: {reason}",
                 actor=actor, family_group=family_group, object_type="Person", object_id=str(child.id))
    from apps.platform.notifications.services import create_notification

    for acct in _child_people_to_tell(child, family_group, actor):
        create_notification(recipient=acct, department="D07", family_group=family_group, title=f"{child} can now see amounts in {where}",
                            body=reason, locked_preview="Money access changed", opens=("FinancialEntity", grant.entity_id))
    return grant


def end_child_money(*, actor, grant, reason: str):
    reason = (reason or "").strip()
    if not can_manage_child_money(actor, grant.child, grant.family_group) and actor is not None:
        raise PermissionDeniedError("Only a parent or guardian, or the family's manager, can change this.")
    if grant.ended_at:
        return grant
    if actor is not None and not reason:
        raise ValidationPlatformError("Say why.")
    grant.ended_at, grant.ended_by, grant.end_reason = timezone.now(), actor, reason
    grant.save(update_fields=["ended_at", "ended_by", "end_reason", "updated_at"])
    where = grant.entity.name if grant.entity_id else "every fund"
    record_audit(department="D07", action="finance.child_money_ended", summary=f"{grant.child} no longer sees amounts in {where}: {reason}",
                 actor=actor, family_group=grant.family_group, object_type="Person", object_id=str(grant.child_id))
    if actor is not None:
        from apps.platform.notifications.services import create_notification

        for acct in _child_people_to_tell(grant.child, grant.family_group, actor):
            create_notification(recipient=acct, department="D07", family_group=grant.family_group,
                                title=f"{grant.child} no longer sees amounts in {where}", body=reason, locked_preview="Money access changed",
                                opens=("FinancialEntity", grant.entity_id))
    return grant


def end_child_money_at_18(today=None) -> int:
    """Daily, with the guardianship task: a child who has turned 18 sees everything anyway, so their
    early grants are closed and noted ("restrictions ended at 18")."""
    from .models import ChildMoneyAccess, ChildMoneyGuardian

    today = today or timezone.localdate()
    n = 0
    for row in ChildMoneyGuardian.objects.filter(ended_at__isnull=True).select_related("child"):
        if row.child.date_of_birth and not is_minor(row.child, on=today):
            row.ended_at, row.end_reason = timezone.now(), "Ended at 18."
            row.save(update_fields=["ended_at", "end_reason", "updated_at"])
    for g in ChildMoneyAccess.objects.filter(ended_at__isnull=True).select_related("child", "family_group"):
        if g.child.date_of_birth and not is_minor(g.child, on=today):
            g.ended_at, g.end_reason = timezone.now(), "Restrictions ended at 18."
            g.save(update_fields=["ended_at", "end_reason", "updated_at"])
            record_audit(department="D07", action="finance.child_money_ended", summary=f"{g.child} turned 18: restrictions ended",
                         actor=None, family_group=g.family_group, object_type="Person", object_id=str(g.child_id))
            n += 1
    return n


def _access_of_plain(person, entity):
    """What a person's own account may see of a fund, ignoring the children's rule (used when allowing amounts)."""
    for acct in accounts_of(person):
        a = access_of(acct, entity)
        if a.summary:
            return a
    return Access()


def _is_caretaker(account, entity) -> bool:
    from apps.departments.places.handover import book_caretaker

    c = book_caretaker(entity)
    return c is not None and c.id == account.id


def _access_of(account, entity: FinancialEntity) -> Access:
    a = _access_unfrozen(account, entity)
    if not (a.manage or a.approve or a.keeper) or not entity.owner_person_id:
        return a
    from apps.departments.places.handover import book_blocks

    # While a private place is on hold (its owner died, left or is ill) its own book can be read but not changed. A caretaker may.
    return replace(a, manage=False, approve=False, keeper=False) if book_blocks(entity, "record") else a


def _access_unfrozen(account, entity: FinancialEntity) -> Access:
    if entity.owner_person_id and entity.owner_person_id == getattr(account, "person_id", None):
        return Access(True, True, True, True, owner=True)
    if entity.is_personal and entity.owner_person_id in wards(account, entity.family_group):
        # Whoever looks after a child's money does what the child's own book allows its owner, so approve-level steps are theirs
        # too; sharing it stays the child's own choice (grant_access).
        return Access(summary=True, view=True, manage=True, approve=True, guardian=True)
    if entity.entity_type in (FinancialEntity.EntityType.BUSINESS, FinancialEntity.EntityType.PROPERTY) and _is_caretaker(account, entity):
        # Looking after a private place for its owner who is seriously ill: day-to-day money only, never approving or deleting.
        return Access(summary=True, view=True, manage=True)
    if _console_fund(account, entity):
        return Access(summary=True, view=True, manage=True, approve=False)
    levels = set(active_grants(entity).filter(account=account).values_list("access_level", flat=True))
    rank = max((RANK.get(level, 0) for level in levels), default=0)
    keeper = not entity.is_personal and holds_any(account, entity)
    approve = G.APPROVE in levels or (
        _uses_family_approvers(entity) and any(a.id == account.id for a in family_approvers(entity.family_group)))
    a = Access(summary=rank >= 1 or approve or keeper, view=rank >= 2 or approve or keeper, manage=rank >= 3,
               approve=approve, keeper=keeper, member=G.MEMBER in levels)
    if a.summary and is_child(account):
        # Children never manage, approve or hold money. They see no amounts (enforced in the views)
        # unless a parent, guardian or the family manager allowed it for this fund (Part A).
        a = Access(summary=True, view=a.view, member=a.member, minor=not child_sees_amounts(account, entity))
    if not a.summary and has_emergency_access(account=account, family_group=entity.family_group, department="D07",
                                              resource_type="FinancialEntity", resource_id=str(entity.id)):
        a = Access(summary=True, view=True, via_emergency=True)
    return a


def user_can_view_entity(*, account, entity: FinancialEntity) -> bool:
    """Kept for the authz record-visibility registry (ADR 0001)."""
    return access_of(account, entity).summary


def require(account, entity, level: str) -> Access:
    a = access_of(account, entity)
    if not getattr(a, level):
        if not a.summary:
            raise PermissionDeniedError("You don't have access to this financial entity.")
        raise PermissionDeniedError({
            "view": "Your access shows totals only, not individual records.",
            "manage": "You need manage access to do this.",
            "approve": "You need approver access to do this.",
        }.get(level, "Not allowed."))
    if a.via_emergency and level != "view" and level != "summary":
        raise PermissionDeniedError("Emergency access is read-only.")
    return a


def get_entity(account, family_group, entity_id, level="summary") -> tuple[FinancialEntity, Access]:
    entity = FinancialEntity.objects.filter(id=entity_id, family_group=family_group, is_archived=False).first()
    if entity is None:
        raise PermissionDeniedError("You don't have access to this financial entity.")
    access = require(account, entity, level)
    if access.via_emergency and getattr(account, "is_console_holder", False):
        from apps.platform.authz.private_access import record_private_access_use

        record_private_access_use(account=account, family_group=family_group, object_type="FinancialEntity", object_ids=[entity.id])
    return entity, access


def visible_entities(*, account, family_group):
    from apps.platform.authz.models import EmergencyAccessGrant

    granted = set(active_grants().filter(account=account, entity__family_group=family_group).values_list("entity_id", flat=True))
    now = timezone.now()
    emergency = set(EmergencyAccessGrant.objects.filter(
        family_group=family_group, requested_by=account, department="D07", resource_type="FinancialEntity",
        revoked_at__isnull=True, starts_at__lte=now, expires_at__gt=now).values_list("resource_id", flat=True))
    qs = FinancialEntity.objects.filter(family_group=family_group, is_archived=False)
    from apps.platform.authz.private_access import granted_object_ids

    # Private books a member agreed to show the console: only those, and only while the approval lasts.
    emergency |= granted_object_ids(account=account, family_group=family_group, object_type="FinancialEntity",
                                    object_ids=list(qs.values_list("id", flat=True))) if getattr(account, "is_console_holder", False) else set()
    family_approver = any(a.id == account.id for a in family_approvers(family_group))
    mine_to_mind = wards(account, family_group)
    kept = kept_funds(account)
    return [e for e in qs if e.id in granted or str(e.id) in emergency
            or (e.owner_person_id and e.owner_person_id == account.person_id)
            or (e.is_personal and e.owner_person_id in mine_to_mind)
            or (e.id in kept and not e.is_personal)
            or (family_approver and _uses_family_approvers(e))
            or _console_fund(account, e)]


def _member(account, family_group):
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")


# Family Circle: the wider family see a fund only when it
# grants them summary, linked-member or view access. Never manage, approve or keep.
CIRCLE_LEVELS = {"summary", "member", "view"}


def is_circle(account) -> bool:
    return getattr(account, "realm", "family") == "outside"


def _in_circle_of(account, family_group) -> bool:
    from apps.departments.circle.models import CircleProfile

    return is_circle(account) and CircleProfile.objects.filter(account=account, family_group=family_group).exists()


def _circle_linked(person, entity) -> bool:
    """A Family Circle person linked to this fund as a member: they may owe its dues."""
    account = getattr(person, "account", None)
    return bool(account is not None and is_circle(account) and access_of(account, entity).member)


def _circle_card(account):
    if not is_circle(account):
        return None
    from apps.departments.circle.services import circle_person_card

    return circle_person_card(account)


def _member_or_circle(account, family_group):
    """Family members, or Family Circle people of this family (their own money matters only)."""
    if not _in_circle_of(account, family_group):
        _member(account, family_group)


def _event(entity, actor, action, summary, obj=None, audit=True):
    FinanceEvent.objects.create(entity=entity, actor=actor, action=action, summary=summary[:255],
                                object_type=type(obj).__name__ if obj is not None else "",
                                object_id=str(getattr(obj, "id", "")) if obj is not None else "")
    if audit:
        record_audit(department="D07", action=f"finance.{action}", summary=summary[:255], actor=actor,
                     family_group=entity.family_group, object_type=type(obj).__name__ if obj is not None else "FinancialEntity",
                     object_id=str(getattr(obj, "id", entity.id)), metadata={"entity": entity.public_id})


def _notify(recipients, entity, title, body="", obj=None):
    from apps.platform.notifications.services import create_notification

    for account in {r.id: r for r in recipients if r is not None}.values():
        create_notification(recipient=account, department="D07", title=title, body=body, family_group=entity.family_group,
                            locked_preview="Finance update", source_object_type=type(obj).__name__ if obj else "",
                            source_object_id=str(obj.id) if obj else "")


def _same(a, b) -> bool:
    """One person, one voice: the console and its holder's own account count as the same person."""
    from apps.surfaces.console import same_human

    return same_human(a, b)


def _is_person(person_id, account) -> bool:
    """This person is the one behind the account (for the console, its holder)."""
    from apps.surfaces.console import human_of

    human = human_of(account)
    return human is not None and human.id == person_id


def _need_other_approver(actor, entity, what: str) -> None:
    """Nobody approves their own: refuse at the start when the only approver is the person asking (or their other account)."""
    if not entity.is_personal and not approvers(entity, exclude=[actor]):
        raise ValidationPlatformError(f"There's nobody else who can approve {what}. Another approver has to be added to this fund first.")


def managers_to_tell(entity, *told) -> list:
    """The managers of a family book who hear, for information only, that someone else was asked to approve:
    not anyone already told, nor the person who asked. Someone who also holds the console hears it once, on their own account.
    A private book has nobody to tell."""
    if entity.is_personal:
        return []
    managers = [g.account for g in active_grants(entity).filter(access_level=G.MANAGE).select_related("account__person")]
    out: list = []
    for m in sorted(managers, key=lambda a: a.is_console_holder):
        if m.is_active and access_of(m, entity).manage and not any(_same(m, x) for x in (*told, *out) if x is not None):
            out.append(m)
    return out


def tell_managers(deciders, entity, what: str, note, obj, *told) -> None:
    """`deciders` were asked to approve `what`. The book's other managers are told, with nothing for them to do."""
    from apps.surfaces.console import name_of

    if not deciders:
        return
    body = f"To decide: {', '.join(name_of(a) for a in deciders)}." + (f"\n{note}" if note else "")
    _notify(managers_to_tell(entity, *deciders, *told), entity, f"Waiting for approval: {what}", body, obj)


def approvers(entity, exclude=()):
    """The fund's own approvers, or else the family-wide ones (family and purpose funds). An excluded account also
    drops the same person's other account."""
    excluded = {getattr(x, "id", x) for x in exclude if x is not None}
    people_out = [x for x in exclude if getattr(x, "id", None) is not None]
    people = [g.account for g in active_grants(entity).filter(access_level=G.APPROVE).select_related("account")]
    if not people and entity.entity_type in FAMILY_APPROVER_TYPES:
        people = family_approvers(entity.family_group)
    return [p for p in people if p.id not in excluded and not any(_same(p, x) for x in people_out)]


# --- roles -------------------------------------


def can_assign_roles(account, family_group) -> bool:
    """The console (family affairs manager) or a family finance administrator."""
    from apps.surfaces.console import manages_family

    return manages_family(account, family_group) or has_permission(
        account=account, family_group=family_group, permission_code=PERM_CREATE_COLLECTIVE)


def _adult_member(account, family_group, what="That person"):
    if account is None or not account.is_active or not has_active_membership(person=account.person, family_group=family_group):
        raise ValidationPlatformError(f"{what} must be an active member of this family.")
    if is_child(account):
        raise ValidationPlatformError(f"{what} must be 18 or older.")


def set_default_account(*, actor, entity, account_id, reason="") -> FinancialEntity:
    """Where money requests are paid from unless a manager picks another."""
    if entity.is_personal:
        raise ValidationPlatformError("A personal book has no default account.")
    if not (access_of(actor, entity).manage or can_assign_roles(actor, entity.family_group)):
        raise PermissionDeniedError("Only the fund's managers or a finance administrator set the default account.")
    fa = _account(entity, account_id, "default account", multi=True) if account_id else None
    if getattr(fa, "id", None) == entity.default_account_id:
        return entity
    entity.default_account = fa
    entity.save(update_fields=["default_account", "updated_at"])
    note, reason = f"default account: {fa.name if fa else 'none'}", (reason or "").strip()
    _event(entity, actor, "roles_changed", note + (f" ({reason})" if reason else ""), entity)
    _notify(approvers(entity, exclude=[actor]), entity, f"{entity.name}: default account changed", note)
    return entity


def add_family_approver(*, actor, family_group, account, reason="") -> FamilyFinanceApprover:
    if not can_assign_roles(actor, family_group):
        raise PermissionDeniedError("Only the family affairs manager or a family finance administrator sets family-wide approvers.")
    _adult_member(account, family_group, "An approver")
    if account.id == actor.id:
        # Approving is the oversight role: nobody appoints themselves (as grant_access).
        raise ValidationPlatformError("You can't make yourself an approver. Someone else has to.")
    row, created = FamilyFinanceApprover.objects.get_or_create(family_group=family_group, account=account,
                                                                 defaults={"added_by": actor, "reason": reason})
    if not created:
        raise ValidationPlatformError("They're already a family-wide approver.")
    record_audit(department="D07", action="finance.family_approver_added", summary=f"{account.username} is a family-wide approver",
                 actor=actor, family_group=family_group, object_type="FamilyFinanceApprover", object_id=str(row.id))
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D07", title="You approve the family's fund releases",
                        body=reason or "Requests from family funds without their own approvers come to you.",
                        family_group=family_group, locked_preview="Finance update")
    return row


def remove_family_approver(*, actor, family_group, row: FamilyFinanceApprover, reason="") -> None:
    if not can_assign_roles(actor, family_group):
        raise PermissionDeniedError("Only the family affairs manager or a family finance administrator sets family-wide approvers.")
    if FamilyFinanceApprover.objects.filter(family_group=family_group).count() <= 1:
        relying = [e.name for e in FinancialEntity.objects.filter(family_group=family_group, entity_type__in=FAMILY_APPROVER_TYPES)
                   if not active_grants(e).filter(access_level=G.APPROVE).exists()]
        if relying:
            raise ValidationPlatformError(f"They're the last family-wide approver, and {', '.join(relying[:3])} "
                                          f"{'rely' if len(relying) > 1 else 'relies'} on them. Add another approver first.")
    record_audit(department="D07", action="finance.family_approver_removed",
                 summary=f"{row.account.username} is no longer a family-wide approver" + (f": {reason}" if reason else ""),
                 actor=actor, family_group=family_group, object_type="FamilyFinanceApprover", object_id=str(row.id))
    row.delete()


# --- entities, grants, accounts ------------------------------------------------


def create_financial_entity(*, account, family_group, name, entity_type, description="", primary_currency="",
                            owner_person=None, purpose="", restricted=False, place_owner=None, for_place=False) -> FinancialEntity:
    """`place_owner`: whose the private business or property is that this book is made for (area_money checks it is theirs to do).
    `for_place`: a family place's own book, made by someone who runs the place (place_books checks that): no create-funds permission needed."""
    _member(account, family_group)
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Give it a name.")
    try:
        kind = FinancialEntity.EntityType(entity_type)
    except ValueError as exc:
        raise ValidationPlatformError("Choose what kind of financial entity this is.") from exc
    if kind == FinancialEntity.EntityType.PERSON:
        # A personal book belongs to whoever sets it up, or to the child whose money they look after.
        if owner_person is None or owner_person.id == account.person_id:
            owner_person = account.person
        elif owner_person.id not in wards(account, family_group):
            raise PermissionDeniedError("You can only set up a book for yourself, or for a child whose money you look after.")
    elif place_owner is not None and kind in (FinancialEntity.EntityType.BUSINESS, FinancialEntity.EntityType.PROPERTY):
        owner_person = place_owner
    else:
        owner_person = None
        if not (for_place and kind in (FinancialEntity.EntityType.BUSINESS, FinancialEntity.EntityType.PROPERTY)) and not has_permission(
                account=account, family_group=family_group, permission_code=PERM_CREATE_COLLECTIVE):
            raise PermissionDeniedError("Only family finance administrators can set up collective funds and ledgers.")
    with transaction.atomic():
        entity = FinancialEntity.objects.create(
            family_group=family_group, name=name, entity_type=kind.value, description=description,
            primary_currency=ledger.currency(primary_currency or home_currency()), owner_person=owner_person, created_by=account,
            status=FinancialEntity.Status.ACTIVE, purpose=purpose, restricted=bool(restricted),
        )
        ledger.ensure_chart(entity)
        if owner_person is None:
            # The creator of a collective entity manages it; approval needs someone else.
            FinancialAccessGrant.objects.create(entity=entity, account=account, access_level=G.MANAGE,
                                                granted_by=account, reason="Set up this entity")
        _event(entity, account, "entity_created", f"Set up {entity.name} ({entity.get_entity_type_display()})", entity)
    return entity


ENTITY_FIELDS = {"name", "description", "purpose", "restricted", "status", "jurisdiction"}


def update_entity(*, account, entity, changes: dict) -> FinancialEntity:
    require(account, entity, "manage")
    unknown = set(changes) - ENTITY_FIELDS
    if unknown:
        raise ValidationPlatformError(f"These can't be changed here: {', '.join(sorted(unknown))}.")
    if "status" in changes and changes["status"] not in FinancialEntity.Status.values:
        raise ValidationPlatformError("Unknown status.")
    if "name" in changes and not str(changes["name"]).strip():
        raise ValidationPlatformError("Give it a name.")
    for field, value in changes.items():
        setattr(entity, field, value)
    entity.save()
    _event(entity, account, "entity_updated", f"Updated {', '.join(sorted(changes))}", entity)
    return entity


def _may_appoint_approvers(account, entity, a: Access) -> bool:
    """Who may make someone an approver, and so also remove one: an approver, the owner, or a
    family finance administrator (a new fund has no approver yet, so they appoint the first ones)."""
    return a.approve or a.owner or has_permission(account=account, family_group=entity.family_group,
                                                  permission_code=PERM_CREATE_COLLECTIVE)


def grant_access(*, account, entity, grantee, level, reason="", expires_at=None) -> FinancialAccessGrant:
    a = require(account, entity, "manage")
    if level not in G.values:
        raise ValidationPlatformError("Choose summary, linked member, view, manage or approve.")
    if entity.is_personal and not a.owner:
        raise PermissionDeniedError("Only the owner can share a personal financial workspace.")
    if level == G.APPROVE and not _may_appoint_approvers(account, entity, a):
        raise PermissionDeniedError("Only an approver or a family finance administrator can make someone an approver.")
    if level == G.APPROVE:
        from apps.surfaces.console import is_console_office

        if is_console_office(grantee):  # the console never approves on a fund (ADR 0003)
            raise ValidationPlatformError("The administrator can't be an approver on a fund.")
    if grantee.id == account.id:
        raise ValidationPlatformError("You can't change your own access.")
    if is_circle(grantee):
        if not _in_circle_of(grantee, entity.family_group):
            raise ValidationPlatformError("That person isn't in this family's circle.")
        if level not in CIRCLE_LEVELS:
            raise ValidationPlatformError("Wider family can have summary, linked member or view access only.")
        if entity.is_personal:
            raise ValidationPlatformError("A personal book isn't shared with the wider family.")
    elif not has_active_membership(person=grantee.person, family_group=entity.family_group):
        raise ValidationPlatformError("That person isn't an active member of this family.")
    if level in (G.MANAGE, G.APPROVE) and is_child(grantee):
        raise ValidationPlatformError("Someone under 18 can't manage or approve a fund.")
    if expires_at and expires_at <= timezone.now():
        raise ValidationPlatformError("The expiry must be in the future.")
    grant, created = FinancialAccessGrant.objects.get_or_create(
        entity=entity, account=grantee, access_level=level,
        defaults={"granted_by": account, "reason": reason, "expires_at": expires_at},
    )
    if not created:
        grant.is_archived, grant.archived_at, grant.archive_reason = False, None, ""
        grant.granted_by, grant.reason, grant.expires_at = account, reason, expires_at
        grant.save()
    _event(entity, account, "access_granted", f"Gave {grantee.username} {level} access"
           + (f" until {expires_at:%d %b %Y}" if expires_at else ""), grant)
    _notify([grantee], entity, f"You now have {level} access to {entity.name}", reason)
    return grant


def revoke_access(*, account, entity, grant: FinancialAccessGrant, reason="") -> None:
    a = require(account, entity, "manage")
    if grant.entity_id != entity.id or grant.is_archived:
        raise ValidationPlatformError("That access has already ended.")
    if entity.is_personal and not a.owner:
        raise PermissionDeniedError("Only the owner can change who sees a personal financial workspace.")
    if grant.access_level == G.APPROVE and not _may_appoint_approvers(account, entity, a):
        raise PermissionDeniedError("Only an approver or a family finance administrator can remove an approver.")
    if grant.access_level == G.MANAGE and not entity.is_personal:
        others = active_grants(entity).filter(access_level=G.MANAGE).exclude(id=grant.id)
        if not others.exists():
            raise ValidationPlatformError("This is the last manager. Give someone else manage access first.")
    grant.is_archived, grant.archived_at, grant.archive_reason = True, timezone.now(), reason
    grant.save()
    _event(entity, account, "access_revoked", f"Removed {grant.account.username}'s {grant.access_level} access", grant)


def mask_reference(value: str) -> str:
    """Keep only the last four characters of anything that looks like a full
    account or card number (§5.2: sensitive identifiers protected)."""
    value = (value or "").strip()
    digits = [ch for ch in value if ch.isdigit()]
    if len(digits) > 4:
        return "••••" + "".join(digits[-4:])
    return value[:64]


def add_account(*, actor, entity, name, account_type=FinancialAccount.AccountType.BANK, currency="",
                institution_name="", masked_reference="", opening_balance=None, opened_on=None,
                credit_limit=None, interest_rate=None, keeper=None, places=None, held_by=None, recorders=(), provider_id=None) -> FinancialAccount:
    """`keeper` holds this money, or `held_by` does and the `recorders` write it down for them. A multi-account takes `places` instead of a balance of its own."""
    require(actor, entity, "manage")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Give the account a name.")
    if account_type not in FinancialAccount.AccountType.values:
        raise ValidationPlatformError("Unknown account type.")
    check_kind(account_type, institution_name)
    if keeper is not None:
        check_keeper(keeper, entity)
    if held_by is not None:
        if keeper is not None:
            raise ValidationPlatformError("Choose a keeper, or who holds it and who records it, not both.")
        recorders = check_held(held_by, recorders, entity)
    multi = account_type == FinancialAccount.AccountType.MULTI
    if multi and not places:
        raise ValidationPlatformError("Add at least one place where the money is kept.")
    if multi and opening_balance not in (None, "") and money(opening_balance) != 0:
        raise ValidationPlatformError("Give each place its own opening balance.")
    if places and not multi:
        raise ValidationPlatformError("Only a multi-account has places.")
    cur = ledger.currency(currency or entity.primary_currency)
    with transaction.atomic():
        fa = FinancialAccount.objects.create(
            entity=entity, name=name, account_type=account_type, currency=cur, institution_name=institution_name, keeper=keeper, held_by=held_by,
            masked_reference=mask_reference(masked_reference), opened_on=opened_on,
            credit_limit=positive(credit_limit, "credit limit") if credit_limit not in (None, "") else None,
            interest_rate=Decimal(str(interest_rate)) if interest_rate not in (None, "") else None,
        )
        set_provider(fa, provider_id, actor)
        if held_by is not None:
            fa.recorders.set(recorders)
        for place in places or []:
            make_place(actor=actor, parent=fa, d=place)
        if not multi:
            ledger.ledger_for(fa)
        if opening_balance not in (None, "") and money(opening_balance) != 0:
            set_opening_balance(actor=actor, fin_account=fa, amount=opening_balance, date=opened_on or timezone.localdate())
        _event(entity, actor, "account_added", f"Added account {fa.name} ({cur})" + (f", kept by {keeper.username}" if keeper else f", held by {held_by.display_name}, recorded by {answers_for(fa)}" if held_by else ""), fa)
        if keeper is not None:
            first_keeper(actor=actor, fa=fa, to=keeper)
        if held_by is not None:
            tell_recorders(fa, recorders, exclude=[actor])
    return fa


def set_opening_balance(*, actor, fin_account, amount, date, rate=None) -> Transaction:
    entity = fin_account.entity
    amount = money(amount)
    if amount == 0:
        raise ValidationPlatformError("The opening balance is zero; nothing to record.")
    if fin_account.transactions.filter(kind=T.Kind.OPENING_BALANCE).exclude(status__in=[T.Status.REVERSED, T.Status.CANCELLED]).exists():
        raise ValidationPlatformError("This account already has an opening balance. Reverse it first to change it.")
    r = ledger.rate_for(entity, fin_account.currency, date, rate)
    base = ledger.to_base(abs(amount), r)
    acct = ledger.ledger_for(fin_account)
    equity = ledger.system_account(entity, "opening_equity")
    is_liability = fin_account.account_type in FinancialAccount.LIABILITY_TYPES
    increases_balance = (amount > 0) != is_liability  # True: debit the account
    acct_line = Line(acct, debit=base if increases_balance else ZERO, credit=ZERO if increases_balance else base,
                     currency=fin_account.currency, original_amount=abs(amount), rate=r)
    eq_line = Line(equity, debit=ZERO if increases_balance else base, credit=base if increases_balance else ZERO)
    with transaction.atomic():
        tx = Transaction.objects.create(
            entity=entity, kind=T.Kind.OPENING_BALANCE, status=T.Status.SETTLED, date=date, amount=abs(amount),
            currency=fin_account.currency, exchange_rate=r, description=f"Opening balance of {fin_account.name}",
            account=fin_account, created_by=actor,
        )
        tx.journal = ledger.post(entity=entity, date=date, description=tx.description, lines=[acct_line, eq_line],
                                 actor=actor, source_type="transaction", source_id=tx.id)
        tx.save(update_fields=["journal"])
    return tx


def set_provider(fa, provider_id, actor) -> None:
    """The bank or network an account is with. Its name is kept as text too, which is what older phones show."""
    row = charges.for_account(fa, provider_id, actor)
    if row is None:
        return
    fa.provider = row
    if not (fa.institution_name or "").strip():
        fa.institution_name = row.name
    fa.save(update_fields=["provider", "institution_name", "updated_at"])


@transaction.atomic
def update_account(*, actor, fin_account, changes: dict) -> FinancialAccount:
    if fin_account.parent_id or not access_of(actor, fin_account.entity).manage:
        require_move(actor, fin_account, "change it")  # places are their keeper's to arrange
    allowed = {"name", "status", "institution_name", "masked_reference", "notes", "closed_on", "credit_limit", "interest_rate",
               "provider_id", "charge_rates"}
    if set(changes) - allowed:
        raise ValidationPlatformError("Only name, status, institution, charges, reference, notes and terms can change.")
    if "status" in changes and changes["status"] not in FinancialAccount.Status.values:
        raise ValidationPlatformError("Unknown account status.")
    if "masked_reference" in changes:
        changes["masked_reference"] = mask_reference(changes["masked_reference"])
    closing = changes.get("status") == FinancialAccount.Status.CLOSED
    if closing:
        check_closing(fin_account)
    changes = dict(changes)
    if "provider_id" in changes:
        provider = charges.for_account(fin_account, changes.pop("provider_id"), actor)
        if provider != fin_account.provider:
            fin_account.provider, fin_account.charge_rates = provider, None  # its own charges were for the other one
            changes.setdefault("institution_name", provider.name if provider else "")
    if "charge_rates" in changes:
        kind = charges.kind_of(fin_account) or (fin_account.provider.kind if fin_account.provider else None)
        if changes["charge_rates"] and kind is None:
            raise ValidationPlatformError("Only a bank or mobile money account has charges.")
        changes["charge_rates"] = charges.clean_rates(kind, changes["charge_rates"]) or None if changes["charge_rates"] else None
    for field, value in changes.items():
        setattr(fin_account, field, value)
    fin_account.is_active = fin_account.status not in (FinancialAccount.Status.CLOSED, FinancialAccount.Status.FROZEN)
    fin_account.save()
    if closing:
        for place in places_of(fin_account):
            place.status, place.is_active = FinancialAccount.Status.CLOSED, False
            place.save(update_fields=["status", "is_active", "updated_at"])
    if fin_account.ledger_account_id and "name" in changes:
        LedgerAccount.objects.filter(id=fin_account.ledger_account_id).update(name=fin_account.name)
    _event(fin_account.entity, actor, "account_updated", f"Updated account {fin_account.name}", fin_account)
    return fin_account


def add_category(*, actor, entity, name, kind) -> LedgerAccount:
    require(actor, entity, "manage")
    if kind not in (LedgerAccount.Kind.INCOME, LedgerAccount.Kind.EXPENSE):
        raise ValidationPlatformError("A category is either income or expense.")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Name the category.")
    ledger.ensure_chart(entity)
    if entity.ledger_accounts.filter(kind=kind, name__iexact=name, is_archived=False).exists():
        raise ValidationPlatformError("There's already a category with that name.")
    prefix = "49" if kind == LedgerAccount.Kind.INCOME else "59"
    used = set(entity.ledger_accounts.filter(code__startswith=prefix).values_list("code", flat=True))
    code = next((f"{prefix}{n:02d}" for n in range(1, 100) if f"{prefix}{n:02d}" not in used), None)
    if code is None:
        raise ValidationPlatformError("Too many custom categories of this kind.")
    la = LedgerAccount.objects.create(entity=entity, code=code, name=name, kind=kind)
    _event(entity, actor, "category_added", f"Added {kind} category {name}", la)
    return la


def _account(entity, account_id, label="account", *, multi=False) -> FinancialAccount:
    """`multi`: a multi-account may be chosen, for a plan its keeper settles later. Money itself goes to a place."""
    fa = (FinancialAccount.objects.filter(id=account_id, entity=entity, is_archived=False).select_related("entity", "keeper", "parent").first()
          if account_id else None)
    if fa is None:
        raise ValidationPlatformError(f"Choose an {label} belonging to {entity.name}.")
    for x in (fa, fa.parent):
        if x is not None and x.status in (FinancialAccount.Status.CLOSED, FinancialAccount.Status.FROZEN):
            raise ValidationPlatformError(f"{x.name} is {x.status}; it can't be used.")
    if fa.is_multi and not multi:
        raise ValidationPlatformError(f"Choose where in {fa.name}: {', '.join(p.name for p in places_of(fa))}.")
    return fa


def _category(entity, category_id, kinds) -> LedgerAccount:
    la = LedgerAccount.objects.filter(id=category_id, entity=entity, is_archived=False).first() if category_id else None
    if la is None or la.kind not in kinds:
        raise ValidationPlatformError("Choose a category from this entity's list.")
    return la


def _parse_date(value, what="date") -> datetime.date:
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError(f"Enter the {what} as YYYY-MM-DD.") from exc


# --- transactions ------------------------------------------------------------


def _lines_for(tx: Transaction) -> list[Line]:
    if tx.source_type == "deposit_return":  # waited for its keeper: the payback has its own lines
        from .area_money_records import deposit_return_lines

        return deposit_return_lines(tx)
    entity, base = tx.entity, ledger.to_base(tx.amount, tx.exchange_rate)
    acct = ledger.ledger_for(tx.account)
    native = {"currency": tx.currency, "original_amount": tx.amount, "rate": tx.exchange_rate}
    if tx.kind in (T.Kind.INCOME, T.Kind.CONTRIBUTION):
        return [Line(acct, debit=base, **native), Line(tx.category, credit=base, **native)]
    if tx.kind in (T.Kind.EXPENSE, T.Kind.DISTRIBUTION):
        return [Line(tx.category, debit=base, **native), Line(acct, credit=base, **native)]
    if tx.kind == T.Kind.TRANSFER:
        dest = ledger.ledger_for(tx.to_account)
        to_amount = tx.to_amount if tx.to_amount is not None else tx.amount
        to_rate = tx.to_exchange_rate if tx.to_exchange_rate is not None else tx.exchange_rate
        to_base = ledger.to_base(to_amount, to_rate)
        lines = [Line(acct, credit=base, **native),
                 Line(dest, debit=to_base, currency=tx.to_account.currency, original_amount=to_amount, rate=to_rate)]
        diff = base - to_base
        if diff:
            fx = ledger.system_account(entity, "fx_difference")
            lines.append(Line(fx, debit=diff, memo="Exchange difference") if diff > 0 else Line(fx, credit=-diff, memo="Exchange difference"))
        return lines
    raise ValidationPlatformError("This kind of transaction is recorded through its own workflow.")


def accounts_of(person) -> list:
    """A person has at most one sign-in account (RelatedObjectDoesNotExist is
    an AttributeError, so getattr's default covers 'none')."""
    account = getattr(person, "account", None) if person is not None else None
    return [account] if account is not None else []


def find_duplicate(*, entity, account, kind, amount, date, exclude_id=None):
    qs = Transaction.objects.filter(entity=entity, account=account, kind=kind, amount=amount, date=date).exclude(
        status__in=[T.Status.REVERSED, T.Status.CANCELLED]).exclude(source_type=charges.SOURCE)  # two equal charges in a day are ordinary
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    return qs.first()


def record_transaction(*, actor, entity, kind, amount, date, description, account_id, category_id=None,
                       to_account_id=None, to_amount=None, counterparty="", external_reference="", status=T.Status.SETTLED,
                       exchange_rate=None, to_exchange_rate=None, document_id=None, allow_duplicate=False, marks_rows=None) -> Transaction:
    """`marks_rows`: which places it belongs to (marks.set_marks), checked in the same step, so nothing is recorded if they are refused."""
    access = access_of(actor, entity)
    if not access.keeper:
        require(actor, entity, "manage")
    if kind not in (T.Kind.INCOME, T.Kind.EXPENSE, T.Kind.TRANSFER):
        raise ValidationPlatformError("Record income, an expense or a transfer here.")
    # There's no "pending" in a family ledger, and "expected"
    # means money due in to an account.
    if status not in (T.Status.SETTLED, T.Status.EXPECTED):
        raise ValidationPlatformError("Record what happened, or money you expect to come in.")
    if status == T.Status.EXPECTED and kind != T.Kind.INCOME:
        raise ValidationPlatformError("Only money coming in can be expected. Money going out is asked for with a money request.")
    amount = positive(amount)
    date = _parse_date(date)
    description = (description or "").strip()
    if not description:
        raise ValidationPlatformError("Describe what it was for.")
    fa = _account(entity, account_id)
    theirs = not may_move(actor, fa)  # someone else keeps it
    if theirs and (kind == T.Kind.TRANSFER or not access.manage):
        require_move(actor, fa, "move money out of it" if kind == T.Kind.TRANSFER else "record money there")
    category = to = to_rate = None
    if kind == T.Kind.TRANSFER:
        to = _account(entity, to_account_id, "account to transfer to")
        if to.id == fa.id:
            raise ValidationPlatformError("Choose two different accounts.")
        to_amount = positive(to_amount, "amount received") if to.currency != fa.currency else amount
        to_rate = ledger.rate_for(entity, to.currency, date, to_exchange_rate)
    else:
        to_amount = None
        category = _category(entity, category_id, [LedgerAccount.Kind.INCOME] if kind == T.Kind.INCOME else [LedgerAccount.Kind.EXPENSE])
    if status == T.Status.SETTLED and (theirs or (to is not None and to.is_kept and not may_move(actor, to))):
        status = T.Status.AWAITING  # counts once that account's keeper says yes
    rate = ledger.rate_for(entity, fa.currency, date, exchange_rate)
    if not allow_duplicate:
        dup = find_duplicate(entity=entity, account=fa, kind=kind, amount=amount, date=date)
        if dup is not None:
            err = ValidationPlatformError(
                f"This looks like a duplicate of {dup.reference} ('{dup.description}'). Record it anyway only if it's a separate transaction.")
            err.code = "possible_duplicate"
            raise err
    with transaction.atomic():
        tx = Transaction.objects.create(
            entity=entity, kind=kind, status=status, date=date, amount=amount, currency=fa.currency, exchange_rate=rate,
            description=description[:255], account=fa, to_account=to, to_amount=to_amount, to_exchange_rate=to_rate,
            category=category, counterparty=(counterparty or "")[:255], external_reference=(external_reference or "")[:128],
            document_id=document_id or None, created_by=actor,
        )
        if marks_rows:
            marks.set_marks(actor=actor, carrier=tx, rows=marks_rows)
        if status == T.Status.SETTLED:
            _post_tx(tx, actor)
        _event(entity, actor, "transaction_recorded", f"{tx.get_kind_display()} {money_text(tx.currency, tx.amount)} ({tx.get_status_display().lower()}): {tx.description}", tx)
    if status == T.Status.SETTLED and kind == T.Kind.EXPENSE:
        _check_budget_alert(tx)
    if status == T.Status.AWAITING:
        _notify(confirmers_of(tx), entity, f"{name_of_keeper(actor)} {'moved' if to else 'recorded'} {money_text(tx.currency, tx.amount)} "
                f"{'to' if to else 'in'} {place_label(to or fa)}", f"{tx.description}. Confirm it if that's right.", tx)
    return tx


def _locked_awaiting(tx) -> Transaction:
    tx = Transaction.objects.select_for_update(of=("self",)).select_related(
        "entity", "account__keeper", "account__parent", "to_account__keeper", "to_account__parent", "created_by").get(pk=tx.pk)
    if tx.status != T.Status.AWAITING:
        raise ValidationPlatformError("This isn't waiting to be confirmed any more.")
    _not_a_charge(tx)
    return tx


def _not_a_charge(tx) -> None:
    if tx.charge_of_id:
        raise ValidationPlatformError(f"This is the charge on {tx.charge_of.reference}. Open that record: the two go together.")


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def confirm_waiting(*, actor, tx) -> Transaction:
    """The keeper says the money really came, went or arrived. Only now does it count."""
    with transaction.atomic():
        tx = _locked_awaiting(tx)
        fa = tx.to_account or tx.account
        require_move(actor, fa, "confirm this")
        for x in (tx.account, tx.to_account):
            if x is not None:
                _account(tx.entity, x.id)  # still open
        tx.status = T.Status.SETTLED
        tx.save(update_fields=["status", "updated_at"])
        _post_tx(tx, actor)
        charges.follow_status(tx, actor)
        _event(tx.entity, actor, "transaction_confirmed", f"{tx.reference} confirmed: {money_text(tx.currency, tx.amount)}", tx)
    if tx.kind == T.Kind.EXPENSE:
        _check_budget_alert(tx)
    _notify([tx.created_by] if tx.created_by_id != actor.id else [], tx.entity,
            f"{name_of_keeper(actor)} confirmed {money_text(tx.currency, tx.amount)}", tx.description, tx)
    return tx


def refuse_waiting(*, actor, tx, reason: str) -> Transaction:
    """The keeper says no, or whoever recorded it takes it back. Nothing was ever counted."""
    reason = (reason or "").strip()
    with transaction.atomic():
        tx = _locked_awaiting(tx)
        taking_back = tx.created_by_id == actor.id or (tx.to_account_id and may_move(actor, tx.account))
        if not taking_back:
            require_move(actor, tx.to_account or tx.account, "answer this")
            if not reason:
                raise ValidationPlatformError("Say why, so they know what to do.")
        tx.status, tx.status_reason = T.Status.CANCELLED, reason
        tx.save(update_fields=["status", "status_reason", "updated_at"])
        charges.follow_status(tx, actor, reason)
        _event(tx.entity, actor, "transaction_cancel" if taking_back else "transaction_refused",
               f"{tx.reference} {'cancelled' if taking_back else 'not confirmed'}" + (f": {reason}" if reason else ""), tx)
    from .submissions import not_confirmed

    not_confirmed(tx, actor, reason)
    if taking_back:
        _notify([k for k in confirmers_of(tx) if k.id != actor.id], tx.entity,
                f"No need to confirm {money_text(tx.currency, tx.amount)}: it was cancelled", reason, tx)
    else:
        _notify([tx.created_by], tx.entity, f"{name_of_keeper(actor)} didn't confirm {money_text(tx.currency, tx.amount)}", reason, tx)
    return tx


def _post_tx(tx: Transaction, actor, approved_by=None):
    tx.journal = ledger.post(entity=tx.entity, date=tx.date, description=tx.description, lines=_lines_for(tx), actor=actor,
                             source_type="transaction", source_id=tx.id, approved_by=approved_by)
    tx.save(update_fields=["journal", "updated_at"])
    posted(tx, actor)
    _check_large_payment(tx)  # every settled payment out, whenever it settles (D19 Phase 5)


def may_alter_records(account, entity) -> bool:
    """A personal book's records are changed (reversed, disputed, corrected) only by its owner, or by whoever looks after a child's
    money: a manager someone gave access to may add records but never change what is there."""
    if not entity.is_personal:
        return True
    a = access_of(account, entity)
    return bool(a.owner or a.guardian)


def require_alter(actor, entity) -> None:
    if not may_alter_records(actor, entity):
        raise PermissionDeniedError("Only the owner of a personal book, or whoever looks after a child's money, can change its records.")


def _check_reversal(actor, tx) -> None:
    require_move(actor, tx.account, "change this")
    if tx.to_account_id and not may_move(actor, tx.to_account):
        who = holder(tx.to_account) or "Another account"
        ask = "them" if tx.to_account.keeper_id else answers_for(tx.to_account) or "a manager"
        raise ValidationPlatformError(f"{who} has this money now. Ask {ask} to move it back.")


def change_transaction(*, actor, tx: Transaction, action: str, reason="", date=None) -> Transaction:
    """settle | cancel | reverse | dispute | resolve (§6.1). Expected money follows phase 3's rules."""
    _not_a_charge(tx)
    if tx.status == T.Status.EXPECTED and action == "settle":
        return arrive_expected(actor=actor, tx=tx, date=date)
    if tx.status == T.Status.EXPECTED and action == "cancel":
        return cancel_expected(actor=actor, tx=tx, reason=reason)
    if action == "confirm":
        return confirm_waiting(actor=actor, tx=tx)
    if action == "decline" or (tx.status == T.Status.AWAITING and action == "cancel"):
        return refuse_waiting(actor=actor, tx=tx, reason=reason)
    if action in ("reverse", "dispute", "resolve"):
        require_alter(actor, tx.entity)
    if action in ("settle", "reverse"):
        _check_reversal(actor, tx)
    elif not access_of(actor, tx.entity).keeper:
        require(actor, tx.entity, "manage")  # questioning a record is open to managers and keepers; it moves nothing
    reason = (reason or "").strip()
    with transaction.atomic():
        tx = Transaction.objects.select_for_update().get(pk=tx.pk)
        if action == "settle":
            if tx.status not in (T.Status.PENDING, T.Status.EXPECTED):
                raise ValidationPlatformError("Only expected money can be marked as arrived.")
            if date:
                tx.date = _parse_date(date)
            tx.status = T.Status.SETTLED
            tx.save(update_fields=["status", "date", "updated_at"])
            _post_tx(tx, actor)
        elif action == "cancel":
            if tx.status not in (T.Status.PENDING, T.Status.EXPECTED):
                raise ValidationPlatformError("Only expected money can be cancelled; reverse one that happened.")
            tx.status, tx.status_reason = T.Status.CANCELLED, reason
            tx.save(update_fields=["status", "status_reason", "updated_at"])
        elif action == "reverse":
            if tx.status not in (T.Status.SETTLED, T.Status.DISPUTED):
                raise ValidationPlatformError(
                    "Only settled or disputed transactions can be reversed. A reconciled one must be disputed first.")
            if not reason:
                raise ValidationPlatformError("Say why it's being reversed.")
            if tx.source_type == "investment":
                raise ValidationPlatformError(
                    "This was made by an investment. Undo it from the investment itself, so its capital stays right.")
            if tx.source_type == "deal":
                raise ValidationPlatformError("This was made by a deal. Undo it from the deal itself, so its money stays right.")
            if tx.source_type == "building":
                raise ValidationPlatformError("This was paid for building work. Undo it from the building project on the property, so what is left to pay stays right.")
            if tx.source_type == "operator_rent":
                raise ValidationPlatformError("This is rent paid for a property. Undo it from the property's rent page, so the owner's side stays right.")
            if tx.source_type in ("payment", "loan") or hasattr(tx, "payment"):
                raise ValidationPlatformError(
                    "This came from a payment or loan; correct it there, so the loan or payment stays in step.")
            from .area_money_records import check_undo

            check_undo(tx)  # a deposit partly paid back already can't be undone
            tx.reversal_journal = ledger.reverse(tx.journal, actor=actor, reason=reason)
            tx.status, tx.status_reason = T.Status.REVERSED, reason
            tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
            _unwind_contribution(tx)
        elif action == "dispute":
            if tx.status not in (T.Status.SETTLED, T.Status.RECONCILED):
                raise ValidationPlatformError("Only settled or reconciled transactions can be disputed.")
            if not reason:
                raise ValidationPlatformError("Say what's wrong with it.")
            tx.status, tx.status_reason = T.Status.DISPUTED, reason
            tx.save(update_fields=["status", "status_reason", "updated_at"])
            charges.follow_status(tx, actor, reason)
        elif action == "resolve":
            if tx.status != T.Status.DISPUTED:
                raise ValidationPlatformError("Only a disputed transaction can be resolved.")
            tx.status, tx.status_reason = T.Status.SETTLED, reason
            tx.save(update_fields=["status", "status_reason", "updated_at"])
            charges.follow_status(tx, actor, reason)
        else:
            raise ValidationPlatformError("Unknown action.")
        _event(tx.entity, actor, f"transaction_{action}", f"{tx.reference} {action}" + (f": {reason}" if reason else ""), tx)
    return tx


# --- expected money -----------------------------
#
# Expected = money due in to an account. Keepers, managers and approvers edit or cancel it,
# always with a reason, and every change is kept. Only the keeper (who holds the money) marks it
# arrived; if less arrives, they keep the rest expected or close it with a reason.

EXPECTED_FIELDS = {"amount", "date", "account_id", "counterparty", "description"}


def may_change_expected(account, tx) -> bool:
    a = access_of(account, tx.entity)
    return (a.manage or a.approve or holds(account, tx.account)) and not a.minor and not a.via_emergency and may_alter_records(account, tx.entity)


# Money made by one of these is undone where it was made, so the payment, loan or investment stays in step with the books.
WORKFLOW_SOURCES = ("payment", "loan", "investment", "deal", "building", "operator_rent", "charge")


def tx_actions(account, tx) -> dict:
    if tx.charge_of_id:  # changed, confirmed and undone with the payment it belongs to
        return dict.fromkeys(("arrive", "edit", "cancel", "confirm", "decline", "withdraw", "reverse", "dispute", "charge"), False)
    expected, waiting = tx.status == T.Status.EXPECTED, tx.status == T.Status.AWAITING
    incoming = tx.kind == T.Kind.INCOME
    posted = tx.status in (T.Status.SETTLED, T.Status.RECONCILED, T.Status.DISPUTED)
    a = access_of(account, tx.entity)
    yes = waiting and may_move(account, tx.to_account or tx.account)
    change = expected and may_change_expected(account, tx)
    return {
        "arrive": expected and may_move(account, tx.account),
        "edit": change and incoming,
        "cancel": change,
        "confirm": yes,
        "decline": yes and tx.created_by_id != account.id,
        "withdraw": waiting and (tx.created_by_id == account.id or bool(tx.to_account_id and may_move(account, tx.account))),
        "reverse": (tx.status in (T.Status.SETTLED, T.Status.DISPUTED) and tx.source_type not in WORKFLOW_SOURCES
                    and may_alter_records(account, tx.entity)
                    and may_move(account, tx.account) and (tx.to_account_id is None or may_move(account, tx.to_account))),
        "dispute": posted and tx.status != T.Status.DISPUTED and (a.manage or a.keeper) and may_alter_records(account, tx.entity)
                   and not a.minor and not a.via_emergency,
        "charge": charges.may_change(account, tx),
    }


def _revise(tx, actor, action, reason, changes):
    TransactionRevision.objects.create(transaction=tx, actor=actor, action=action, reason=reason, changes=changes)


def _locked_expected(tx):
    tx = Transaction.objects.select_for_update(of=("self",)).select_related("entity", "account").get(pk=tx.pk)
    if tx.status != T.Status.EXPECTED:
        raise ValidationPlatformError("This isn't expected money any more.")
    return tx


def edit_expected(*, actor, tx, changes: dict, reason: str) -> Transaction:
    reason = (reason or "").strip()
    if not may_change_expected(actor, tx):
        raise PermissionDeniedError("Only a keeper, a manager or an approver of this fund changes expected money.")
    unknown = set(changes) - EXPECTED_FIELDS
    if unknown:
        raise ValidationPlatformError(f"These can't be changed here: {', '.join(sorted(unknown))}.")
    if not reason:
        raise ValidationPlatformError("Say why it's changing.")
    with transaction.atomic():
        tx = _locked_expected(tx)
        if tx.kind != T.Kind.INCOME:
            raise ValidationPlatformError("Expected money going out can only be cancelled or marked as happened.")
        diff = {}
        if "amount" in changes:
            new = positive(changes["amount"])
            if new != tx.amount:
                diff["amount"] = [str(tx.amount), str(new)]
                tx.amount = new
        if "date" in changes:
            new = _parse_date(changes["date"])
            if new != tx.date:
                diff["date"] = [str(tx.date), str(new)]
                tx.date = new
        if "account_id" in changes:
            fa = _account(tx.entity, changes["account_id"])
            if fa.id != tx.account_id and fa.currency != tx.currency:
                # The amount wouldn't mean the same thing in another currency.
                raise ValidationPlatformError(f"Choose a {tx.currency} account, or cancel this and record it again.")
            if fa.id != tx.account_id:
                diff["account"] = [tx.account.name, fa.name]
                tx.account, tx.currency = fa, fa.currency
                tx.exchange_rate = ledger.rate_for(tx.entity, fa.currency, tx.date, None)
        for field in ("counterparty", "description"):
            if field in changes:
                new = (changes[field] or "").strip()[:255]
                if field == "description" and not new:
                    raise ValidationPlatformError("Describe what it is.")
                if new != getattr(tx, field):
                    diff[field] = [getattr(tx, field), new]
                    setattr(tx, field, new)
        if not diff:
            raise ValidationPlatformError("Nothing changed.")
        tx.save()
        _revise(tx, actor, "edited", reason, diff)
        _event(tx.entity, actor, "expected_edited", f"{tx.reference} changed ({', '.join(diff)}): {reason}", tx)
    return tx


def cancel_expected(*, actor, tx, reason: str) -> Transaction:
    reason = (reason or "").strip()
    if not may_change_expected(actor, tx):
        raise PermissionDeniedError("Only a keeper, a manager or an approver of this fund cancels expected money.")
    if not reason:
        raise ValidationPlatformError("Say why it's cancelled.")
    with transaction.atomic():
        tx = _locked_expected(tx)
        tx.status, tx.status_reason = T.Status.CANCELLED, reason
        tx.save(update_fields=["status", "status_reason", "updated_at"])
        _revise(tx, actor, "cancelled", reason, {"status": ["expected", "cancelled"]})
        _event(tx.entity, actor, "expected_cancelled", f"{tx.reference} cancelled: {reason}", tx)
    return tx


def arrive_expected(*, actor, tx, date=None, amount=None, rest="keep", reason="") -> Transaction:
    """Mark expected money as arrived (or, for an old expected outgoing entry, as happened).
    Returns the entry that now counts as received."""
    reason = (reason or "").strip()
    require_move(actor, tx.account, "mark this as arrived")
    with transaction.atomic():
        tx = _locked_expected(tx)
        require_move(actor, tx.account, "mark this as arrived")  # again, now that nobody can move it to another account
        day = _parse_date(date) if date else timezone.localdate()
        if day > timezone.localdate():
            raise ValidationPlatformError("It can't have arrived on a date that hasn't come yet.")
        got = positive(amount, "amount that arrived") if amount not in (None, "") else tx.amount
        if tx.kind != T.Kind.INCOME and got != tx.amount:
            raise ValidationPlatformError("Mark it as happened for the full amount, or cancel it.")
        if got >= tx.amount:
            diff = {"status": ["expected", "settled"]}
            if got != tx.amount:
                diff["amount"] = [str(tx.amount), str(got)]
                tx.amount = got
            if day != tx.date:
                diff["date"] = [str(tx.date), str(day)]
            tx.date, tx.status = day, T.Status.SETTLED
            tx.save()
            _post_tx(tx, actor)
            _revise(tx, actor, "arrived", reason, diff)
            _event(tx.entity, actor, "expected_arrived", f"{tx.reference} arrived: {money_text(tx.currency, tx.amount)}", tx)
            return tx
        # Less arrived than expected: record what came, then keep or close the rest.
        if rest not in ("keep", "close"):
            raise ValidationPlatformError("Keep the rest expected, or close it.")
        if rest == "close" and not reason:
            raise ValidationPlatformError("Say why the rest won't come.")
        came = Transaction.objects.create(
            entity=tx.entity, kind=tx.kind, status=T.Status.SETTLED, date=day, amount=got, currency=tx.currency,
            exchange_rate=ledger.rate_for(tx.entity, tx.currency, day, None), description=tx.description, account=tx.account,
            category=tx.category, counterparty=tx.counterparty, created_by=actor, source_type="expected", source_id=str(tx.id),
            status_reason=f"Part of {tx.reference}",
        )
        _post_tx(came, actor)
        marks.carry(tx, came, amount=got)
        left = tx.amount - got
        _revise(came, actor, "arrived", reason, {"from_expected": [tx.reference, came.reference], "amount": [str(tx.amount), str(got)]})
        if rest == "keep":
            marks.shrink(tx, left)
            _revise(tx, actor, "arrived", reason or "Part arrived; the rest is still expected",
                    {"amount": [str(tx.amount), str(left)], "arrived": [None, f"{got} as {came.reference}"]})
            tx.amount = left
            tx.save(update_fields=["amount", "updated_at"])
            note = f"{got} arrived as {came.reference}; {left} still expected"
        else:
            _revise(tx, actor, "cancelled", reason, {"amount": [str(tx.amount), str(left)], "status": ["expected", "cancelled"],
                                                     "arrived": [None, f"{got} as {came.reference}"]})
            tx.amount, tx.status, tx.status_reason = left, T.Status.CANCELLED, f"The rest won't come: {reason}"
            tx.save(update_fields=["amount", "status", "status_reason", "updated_at"])
            note = f"{got} arrived as {came.reference}; the other {left} closed: {reason}"
        _event(tx.entity, actor, "expected_arrived", f"{tx.reference}: {note}", tx)
        return came


def convert_pending(today=None) -> int:
    """One-off: Pending goes. A past-dated pending entry
    happened; a future one coming in becomes expected; a future one going out is cancelled."""
    today = today or timezone.localdate()
    n = 0
    for tx in Transaction.objects.filter(status=T.Status.PENDING).select_related("entity", "created_by").order_by("date"):
        note = f"Converted from Pending on {today:%d %b %Y}"
        with transaction.atomic():
            if tx.date <= today:
                tx.status, tx.status_reason = T.Status.SETTLED, note
                tx.save(update_fields=["status", "status_reason", "updated_at"])
                _post_tx(tx, tx.created_by)
                new = "settled"
            elif tx.kind == T.Kind.INCOME:
                tx.status, tx.status_reason = T.Status.EXPECTED, note
                tx.save(update_fields=["status", "status_reason", "updated_at"])
                new = "expected"
            else:
                tx.status, tx.status_reason = T.Status.CANCELLED, note + " (money going out is now asked for with a money request)"
                tx.save(update_fields=["status", "status_reason", "updated_at"])
                new = "cancelled"
            _revise(tx, None, "converted", note, {"status": ["pending", new]})
        n += 1
    return n


def reconcile(*, actor, fin_account, statement_date, statement_balance, notes="") -> Reconciliation:
    """Compare the ledger with a statement. If they agree, every settled
    transaction up to that date is marked reconciled; if not, the discrepancy
    is recorded and nothing is marked (§63.3)."""
    if fin_account.is_multi:
        raise ValidationPlatformError("Check each place on its own.")
    require_move(actor, fin_account, "check it against a statement")
    statement_date = _parse_date(statement_date, "statement date")
    statement_balance = money(statement_balance)
    ledger_balance = ledger.native_balance(fin_account, as_of=statement_date)
    difference = statement_balance - ledger_balance
    status = Reconciliation.Status.BALANCED if difference == 0 else Reconciliation.Status.DISCREPANCY
    with transaction.atomic():
        rec = Reconciliation.objects.create(account=fin_account, statement_date=statement_date, statement_balance=statement_balance,
                                            ledger_balance=ledger_balance, difference=difference, status=status,
                                            performed_by=actor, notes=notes)
        if status == Reconciliation.Status.BALANCED:
            Transaction.objects.filter(Q(account=fin_account) | Q(to_account=fin_account), status=T.Status.SETTLED,
                                       date__lte=statement_date).update(status=T.Status.RECONCILED, reconciliation=rec)
        _event(fin_account.entity, actor, "reconciled",
               f"Reconciled {fin_account.name} to {statement_date}: " + ("balanced" if difference == 0 else f"difference {difference}"), rec)
    return rec


# --- periods and rates -------------------------------------------------------


def close_period(*, actor, entity, year: int, month: int) -> AccountingPeriod:
    require(actor, entity, "manage")
    start = datetime.date(int(year), int(month), 1)
    if start > timezone.localdate().replace(day=1):
        raise ValidationPlatformError("A month can't be closed before it has started.")
    period = ledger.period_for(entity, start)
    if period.status == AccountingPeriod.Status.CLOSED:
        raise ValidationPlatformError("That month is already closed.")
    period.status, period.closed_by, period.closed_at = AccountingPeriod.Status.CLOSED, actor, timezone.now()
    period.history = [*period.history, {"action": "closed", "by": actor.username, "at": timezone.now().isoformat()}]
    period.save()
    _event(entity, actor, "period_closed", f"Closed {ledger.start_label(period)}", period)
    return period


def reopen_period(*, actor, entity, period: AccountingPeriod, reason: str) -> AccountingPeriod:
    a = require(actor, entity, "approve")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why the month is being reopened.")
    if period.status != AccountingPeriod.Status.CLOSED:
        raise ValidationPlatformError("That month is open.")
    if _same(period.closed_by, actor) and not (a.owner or a.guardian):
        raise PermissionDeniedError("Someone other than the person who closed the month must reopen it.")
    period.status = AccountingPeriod.Status.OPEN
    period.history = [*period.history, {"action": "reopened", "by": actor.username, "at": timezone.now().isoformat(), "reason": reason}]
    period.save()
    _event(entity, actor, "period_reopened", f"Reopened {ledger.start_label(period)}: {reason}", period)
    return period


def record_rate(*, actor, family_group, from_currency, to_currency, rate, as_of, source="") -> ExchangeRate:
    _member(actor, family_group)
    keeps_books = has_permission(account=actor, family_group=family_group, permission_code=PERM_CREATE_COLLECTIVE) or any(
        access_of(actor, e).manage for e in visible_entities(account=actor, family_group=family_group))
    if not keeps_books:
        raise PermissionDeniedError("Only people who manage a financial workspace can record exchange rates.")
    f, t = ledger.currency(from_currency), ledger.currency(to_currency)
    if f == t:
        raise ValidationPlatformError("Choose two different currencies.")
    value = ledger.parse_rate(rate)
    as_of = _parse_date(as_of)
    if ExchangeRate.objects.filter(family_group=family_group, from_currency=f, to_currency=t, as_of=as_of).exists():
        raise ValidationPlatformError("A rate for that day is already recorded; history isn't overwritten.")
    return ExchangeRate.objects.create(family_group=family_group, from_currency=f, to_currency=t, rate=value,
                                       as_of=as_of, source=source, recorded_by=actor)


# --- budgets -------------------------------------------------------------------


def create_budget(*, actor, entity, name, starts_on, ends_on, lines: list[dict], notes="") -> Budget:
    require(actor, entity, "manage")
    start, end = _parse_date(starts_on, "start date"), _parse_date(ends_on, "end date")
    if end < start:
        raise ValidationPlatformError("The budget ends before it starts.")
    if not (name or "").strip():
        raise ValidationPlatformError("Name the budget.")
    parsed = _budget_lines(entity, lines)
    with transaction.atomic():
        b = Budget.objects.create(entity=entity, name=name.strip(), starts_on=start, ends_on=end, created_by=actor, notes=notes)
        BudgetLine.objects.bulk_create([BudgetLine(budget=b, category=c, amount=amt) for c, amt in parsed])
        _event(entity, actor, "budget_created", f"Drafted budget {b.name}", b)
    return b


def _budget_lines(entity, lines):
    if not lines:
        raise ValidationPlatformError("Add at least one category to the budget.")
    seen, out = set(), []
    for item in lines:
        c = _category(entity, item.get("category_id"), [LedgerAccount.Kind.INCOME, LedgerAccount.Kind.EXPENSE])
        if c.id in seen:
            raise ValidationPlatformError(f"{c.name} appears twice.")
        seen.add(c.id)
        out.append((c, positive(item.get("amount"), f"amount for {c.name}")))
    return out


def change_budget(*, actor, budget: Budget, action: str, lines=None) -> Budget:
    """activate (approver; on shared entities not the person who drafted it),
    revise (copies into a new draft version), archive."""
    entity = budget.entity
    if action == "activate":
        a = require(actor, entity, "approve")
        if budget.status != Budget.Status.DRAFT:
            raise ValidationPlatformError("Only a draft budget can be approved.")
        if _same(budget.created_by, actor) and not (a.owner or a.guardian):
            raise PermissionDeniedError("Someone other than the person who drafted it must approve the budget.")
        with transaction.atomic():
            if budget.revision_of_id:
                Budget.objects.filter(id=budget.revision_of_id).update(status=Budget.Status.SUPERSEDED)
            budget.status, budget.approved_by, budget.approved_at = Budget.Status.ACTIVE, actor, timezone.now()
            budget.save()
    elif action == "revise":
        require(actor, entity, "manage")
        if budget.status != Budget.Status.ACTIVE:
            raise ValidationPlatformError("Only the active budget can be revised.")
        parsed = _budget_lines(entity, lines) if lines else [(ln.category, ln.amount) for ln in budget.lines.all()]
        with transaction.atomic():
            new = Budget.objects.create(entity=entity, name=budget.name, starts_on=budget.starts_on, ends_on=budget.ends_on,
                                        version=budget.version + 1, revision_of=budget, created_by=actor, notes=budget.notes)
            BudgetLine.objects.bulk_create([BudgetLine(budget=new, category=c, amount=amt) for c, amt in parsed])
        _event(entity, actor, "budget_revised", f"Drafted version {new.version} of {budget.name}", new)
        return new
    elif action == "archive":
        require(actor, entity, "manage")
        budget.status = Budget.Status.ARCHIVED
        budget.save(update_fields=["status", "updated_at"])
    else:
        raise ValidationPlatformError("Unknown action.")
    _event(entity, actor, f"budget_{action}", f"{budget.name} v{budget.version}: {action}", budget)
    return budget


def budget_vs_actual(budget: Budget) -> dict:
    values = ledger.balances(budget.entity, as_of=budget.ends_on, start=budget.starts_on)
    rows, budgeted_ids = [], set()
    for ln in budget.lines.select_related("category").order_by("category__code"):
        actual = values.get(ln.category_id, ZERO)
        budgeted_ids.add(ln.category_id)
        used = (actual / ln.amount * 100).quantize(Decimal("1")) if ln.amount else None
        rows.append({"category": ln.category.name, "kind": ln.category.kind, "budgeted": str(ln.amount), "actual": str(actual),
                     "remaining": str(ln.amount - actual), "percent_used": int(used) if used is not None else None,
                     "over": ln.category.kind == LedgerAccount.Kind.EXPENSE and actual > ln.amount})
    unbudgeted = [
        {"category": la.name, "kind": la.kind, "actual": str(values[la.id])}
        for la in budget.entity.ledger_accounts.filter(kind=LedgerAccount.Kind.EXPENSE).exclude(id__in=budgeted_ids)
        if values.get(la.id)
    ]
    return {"rows": rows, "unbudgeted": unbudgeted, "basis": "actual (settled only)", "currency": budget.entity.primary_currency}


OUTGOING = {T.Kind.EXPENSE, T.Kind.DISTRIBUTION, T.Kind.REIMBURSEMENT, T.Kind.LOAN_DISBURSEMENT, T.Kind.LOAN_REPAYMENT,
            T.Kind.INVESTED}


def set_large_payment_alert(*, actor, entity, threshold) -> dict:
    """D19 Phase 5: the account's keeper and the managers are told about any payment out over this amount. Empty switches it off."""
    from .models import LargePaymentAlert

    access = access_of(actor, entity)
    if not (access.keeper or access.manage):
        raise PermissionDeniedError("Only the book's keepers and managers set this.")
    if threshold in (None, ""):
        LargePaymentAlert.objects.filter(entity=entity).delete()
        return {"threshold": None}
    try:
        amount = Decimal(str(threshold)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValidationPlatformError("The amount must be a number.")
    if not amount.is_finite() or amount <= 0:
        raise ValidationPlatformError("The amount must be more than 0.")
    LargePaymentAlert.objects.update_or_create(entity=entity, defaults={"threshold": amount, "set_by": actor})
    _event(entity, actor, "large_payment_alert_set", f"Keepers and managers told about payments over {money_text(entity.primary_currency, amount)}", entity)
    return {"threshold": str(amount)}


def _check_large_payment(tx: Transaction):
    """A settled payment out over the book's set amount: tell the account's keeper and the fund's managers."""
    from .models import LargePaymentAlert

    if tx.kind not in OUTGOING:
        return
    rule = LargePaymentAlert.objects.filter(entity=tx.entity).first()
    base = ledger.to_base(tx.amount, tx.exchange_rate)
    if rule is None or base <= rule.threshold:
        return
    people = [g.account for g in active_grants(tx.entity).filter(access_level=G.MANAGE).select_related("account")]
    people += people_of(tx.account)
    shown = f"{money_text(tx.currency, tx.amount)}" + (f" ({money_text(tx.entity.primary_currency, base)})" if tx.currency != tx.entity.primary_currency else "")
    for who in {p.id: p for p in people if p is not None}.values():  # each reads only the names they may know
        _notify([who], tx.entity, f"Large payment from {tx.entity.name}: {shown}",
                f"{tx.get_kind_display()}: {scrub(tx.description, who, tx.entity.family_group)}. Over the {money_text(tx.entity.primary_currency, rule.threshold)} "
                "you asked to be told about.", tx)


def _check_budget_alert(tx: Transaction):
    """Spending alert (§9.2): tell the managers once a category passes 90% or 100%."""
    budget = tx.entity.budgets.filter(status=Budget.Status.ACTIVE, starts_on__lte=tx.date, ends_on__gte=tx.date).first()
    if budget is None:
        return
    line = budget.lines.filter(category=tx.category).first()
    if line is None:
        return
    actual = ledger.category_activity(tx.entity, tx.category, budget.starts_on, budget.ends_on)
    before = actual - ledger.to_base(tx.amount, tx.exchange_rate)
    for mark in (Decimal("1.0"), Decimal("0.9")):
        threshold = line.amount * mark
        if before < threshold <= actual:
            managers = [g.account for g in active_grants(tx.entity).filter(access_level=G.MANAGE).select_related("account")]
            managers += owner_side(tx.entity)
            managers += people_of(tx.account)  # D19 Phase 5: keeper alerts
            word = "over budget" if mark == 1 else "at 90% of budget"
            _notify(managers, tx.entity, f"{tx.category.name} is {word} in {budget.name}",
                    f"{money_text('', actual)} of {money_text(tx.entity.primary_currency, line.amount)} used.", budget)
            break


# --- contributions -----------------------------------------------------------

MONTHS = {ContributionPlan.Frequency.MONTHLY: 1, ContributionPlan.Frequency.QUARTERLY: 3, ContributionPlan.Frequency.ANNUAL: 12}


def _add_months(d: datetime.date, months: int) -> datetime.date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return d.replace(year=year, month=month, day=min(d.day, calendar.monthrange(year, month)[1]))


def create_plan(*, actor, entity, name, amount, frequency, starts_on, contributors, authority, ends_on=None,
                mandatory=True) -> ContributionPlan:
    require(actor, entity, "manage")
    if entity.is_personal:
        raise ValidationPlatformError("Contribution plans belong to collective funds, not personal workspaces.")
    if frequency not in ContributionPlan.Frequency.values:
        raise ValidationPlatformError("Choose how often contributions are due.")
    if not (authority or "").strip():
        raise ValidationPlatformError("Record the approved decision this contribution rests on (e.g. 'Family assembly, 1 Nov 2026').")
    if not (name or "").strip():
        raise ValidationPlatformError("Name the contribution.")
    people = list(contributors)
    if not people:
        raise ValidationPlatformError("Name who contributes.")
    for p in people:
        if not has_active_membership(person=p, family_group=entity.family_group) and not _circle_linked(p, entity):
            raise ValidationPlatformError(f"{p} isn't an active member of this family.")
    start = _parse_date(starts_on, "start date")
    end = _parse_date(ends_on, "end date") if ends_on else None
    if end and end < start:
        raise ValidationPlatformError("The plan ends before it starts.")
    with transaction.atomic():
        plan = ContributionPlan.objects.create(entity=entity, name=name.strip(), amount=positive(amount), currency=entity.primary_currency,
                                               frequency=frequency, starts_on=start, ends_on=end, mandatory=bool(mandatory),
                                               authority=authority.strip(), created_by=actor)
        plan.contributors.set(people)
        generate_dues(plan)
        _event(entity, actor, "plan_created", f"Contribution plan {plan.name}: {money_text(plan.currency, plan.amount)} {plan.get_frequency_display().lower()}", plan)
    return plan


def generate_dues(plan: ContributionPlan, until: datetime.date | None = None) -> int:
    """Create dues up to ~a month ahead (§10.4 'calculate amounts due')."""
    if not plan.is_active:
        return 0
    until = until or (timezone.localdate() + datetime.timedelta(days=31))
    dates, d = [], plan.starts_on
    if plan.frequency == ContributionPlan.Frequency.ONE_TIME:
        dates = [d]
    else:
        step = MONTHS[plan.frequency]
        n = 0
        while d <= until and (plan.ends_on is None or d <= plan.ends_on):
            dates.append(d)
            n += 1
            d = _add_months(plan.starts_on, step * n)
    created = 0
    for person in plan.contributors.all():
        for due_on in dates:
            _, made = ContributionDue.objects.get_or_create(plan=plan, contributor=person, due_on=due_on,
                                                            defaults={"amount_due": plan.amount})
            created += made
    return created


def pay_due(*, actor, due: ContributionDue, amount, account_id, date=None, external_reference=""):
    """Records it, or for an account someone else keeps, asks its keeper to confirm it (and returns that notice)."""
    entity = due.plan.entity
    if not access_of(actor, entity).keeper:
        require(actor, entity, "manage")
    fa = _account(entity, account_id)
    if not may_move(actor, fa):
        if not access_of(actor, entity).manage:
            require_move(actor, fa, "record money there")
        return _report_paid(actor=actor, due=due, amount=amount, paid_on=date, reference=external_reference, account=fa)
    return _record_due_payment(actor=actor, due=due, amount=amount, account_id=account_id, date=date,
                               external_reference=external_reference)


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def _record_due_payment(*, actor, due: ContributionDue, amount, account_id, date=None, external_reference="") -> Transaction:
    """Records money received against a due. Callers check who may do it first."""
    entity = due.plan.entity
    amount = positive(amount)
    fa = _account(entity, account_id)
    if fa.currency != due.plan.currency:
        raise ValidationPlatformError(f"Record it into a {due.plan.currency} account.")
    date = _parse_date(date) if date else timezone.localdate()
    with transaction.atomic():
        due = ContributionDue.objects.select_for_update(of=("self",)).select_related("plan", "contributor").get(pk=due.pk)
        if due.status in (ContributionDue.Status.PAID, ContributionDue.Status.WAIVED):
            raise ValidationPlatformError("Nothing is owed on this.")
        if amount > due.outstanding:
            raise ValidationPlatformError(f"That's more than the {due.outstanding} still owed.")
        tx = Transaction.objects.create(
            entity=entity, kind=T.Kind.CONTRIBUTION, status=T.Status.SETTLED, date=date, amount=amount, currency=fa.currency,
            exchange_rate=ledger.rate_for(entity, fa.currency, date), description=f"{due.plan.name} from {due.contributor}",
            account=fa, category=ledger.system_account(entity, "contributions"), counterparty=str(due.contributor),
            external_reference=external_reference, created_by=actor, source_type="contribution_due", source_id=str(due.id),
        )
        _post_tx(tx, actor)
        marks.carry(due, tx, amount=amount)
        due.amount_paid += amount
        due.status = ContributionDue.Status.PAID if due.amount_paid >= due.amount_due else ContributionDue.Status.PARTIALLY_PAID
        due.save(update_fields=["amount_paid", "status", "updated_at"])
        _event(entity, actor, "contribution_received", f"{due.contributor} paid {money_text(due.plan.currency, amount)} towards {due.plan.name} due {_day(due.due_on)}", due)
    _notify(accounts_of(due.contributor), entity,
            f"Contribution received: {money_text(entity.primary_currency, amount)}", f"Towards {due.plan.name} due {_day(due.due_on)}.", due)
    return tx


def _unwind_contribution(tx: Transaction):
    if tx.kind == T.Kind.CONTRIBUTION and tx.source_type == "contribution_due":
        due = ContributionDue.objects.select_for_update().filter(id=tx.source_id).first()
        if due:
            due.amount_paid = max(due.amount_paid - tx.amount, ZERO)
            due.status = (ContributionDue.Status.PARTIALLY_PAID if due.amount_paid > 0 else ContributionDue.Status.DUE)
            due.save(update_fields=["amount_paid", "status", "updated_at"])
    elif tx.source_type == "payment_due":
        from .recurring import unwind

        unwind(tx)


def notify_due_paid(*, actor, due: ContributionDue, amount, paid_on=None, reference="", note="", account_id=None):
    """The member who owes says they've paid, and where. Nothing is recorded until that account's keeper confirms it."""
    entity = due.plan.entity
    if due.contributor_id != getattr(actor, "person_id", None):
        raise PermissionDeniedError("Only the person who owes it can say it's been paid.")
    fa = _account(entity, account_id, "account you paid into", multi=True) if account_id else entity.default_account
    return _report_paid(actor=actor, due=due, amount=amount, paid_on=paid_on, reference=reference, note=note, account=fa)


def _report_paid(*, actor, due, amount, paid_on=None, reference="", note="", account=None):
    from .models import DuePaymentNotice as N

    entity = due.plan.entity
    if due.status in (ContributionDue.Status.PAID, ContributionDue.Status.WAIVED):
        raise ValidationPlatformError("Nothing is owed on this.")
    amount = positive(amount)
    if amount > due.outstanding:
        raise ValidationPlatformError(f"That's more than the {due.outstanding} still owed.")
    day = _parse_date(paid_on, "date paid") if paid_on else timezone.localdate()
    if day > timezone.localdate():
        raise ValidationPlatformError("The date paid can't be in the future.")
    if N.objects.filter(due=due, status=N.Status.WAITING).exists():
        raise ValidationPlatformError("You've already said this is paid. The keeper hasn't confirmed it yet.")
    if account is not None and account.currency != due.plan.currency:
        raise ValidationPlatformError(f"Choose a {due.plan.currency} account.")
    own = due.contributor_id == getattr(actor, "person_id", None)
    who = str(due.contributor) if own else f"{actor.username}, for {due.contributor},"
    notice = N.objects.create(due=due, reported_by=actor, account=account, amount=amount, paid_on=day, reference=(reference or "").strip()[:128],
                              note=(note or "").strip())
    _event(entity, actor, "contribution_reported_paid", f"{who} says {money_text(due.plan.currency, amount)} was paid towards {due.plan.name} due {_day(due.due_on)}", due)
    _notify(due_notice_deciders(notice), entity, f"{due.contributor} says they paid {money_text(due.plan.currency, amount)}" if own else
            f"{actor.username} says {due.contributor} paid {money_text(due.plan.currency, amount)}",
            f"Towards {due.plan.name} due {_day(due.due_on)}. Confirm it once it's in the account.", due)
    return notice


def due_notice_deciders(notice) -> list:
    """Who confirms an "I've paid": the keeper of the account it went to. Without one, the fund's keepers and managers.
    Never whoever reported it or owes it; when that leaves nobody, the fund's approvers, so nobody confirms their own
    payment. The same list is told and is allowed to decide."""
    entity = notice.due.plan.entity

    def others(people):
        return [p for p in {p.id: p for p in people}.values()
                if p.id != notice.reported_by_id and not _same(p, notice.reported_by) and not _is_person(notice.due.contributor_id, p)]

    fa = notice.account
    if fa is not None and fa.is_kept:
        found = others(people_of(fa))
    else:
        found = others([*keepers_of(entity), *(g.account for g in active_grants(entity).filter(access_level=G.MANAGE).select_related("account"))])
    return found or others(approvers(entity))


def may_decide_due_notice(actor, notice) -> bool:
    a = access_of(actor, notice.due.plan.entity)
    if a.minor or a.via_emergency:
        return False
    fa = notice.account
    if (fa is None or not fa.is_kept) and a.manage and not _same(notice.reported_by, actor) and not _is_person(notice.due.contributor_id, actor):
        return True
    return actor.id in {d.id for d in due_notice_deciders(notice)}


def _due_notice_account(actor, notice, account_id) -> FinancialAccount:
    """Where a confirmed payment is recorded: the account it was paid into, one of its places, or one the person keeps.
    An approver asked because the keeper can't confirm their own (due_notice_deciders) keeps none, so they name any."""
    entity, said = notice.due.plan.entity, notice.account
    fa = _account(entity, account_id or getattr(said, "id", None) or entity.default_account_id)
    inside = said is not None and said.id in (fa.id, fa.parent_id)
    stands_in = said is None and actor.id not in {k.id for k in keepers_of(entity)} and not access_of(actor, entity).manage
    if not (may_move(actor, fa) or inside or stands_in):
        require_move(actor, fa, "record money there")
    return fa


def decide_due_notice(*, actor, notice, decision: str, account_id=None, reason=""):
    """The keeper confirms the money arrived (which records the payment) or declines, with a reason."""
    from .models import DuePaymentNotice as N

    due = notice.due
    entity = due.plan.entity
    if _same(notice.reported_by, actor):
        raise PermissionDeniedError("Someone else must confirm a payment you reported.")
    if not may_decide_due_notice(actor, notice):
        raise PermissionDeniedError("Only the keeper of the account it was paid into confirms this.")
    with transaction.atomic():
        notice = N.objects.select_for_update(of=("self",)).select_related("account", "due__plan__entity").get(pk=notice.pk)
        if notice.status != N.Status.WAITING:
            raise ValidationPlatformError("This has already been dealt with.")
        if decision == "confirm":
            fa = _due_notice_account(actor, notice, account_id)
            tx = _record_due_payment(actor=actor, due=due, amount=notice.amount, account_id=fa.id, date=notice.paid_on,
                                     external_reference=notice.reference)
            notice.status, notice.transaction = N.Status.CONFIRMED, tx
        elif decision == "decline":
            reason = (reason or "").strip()
            if not reason:
                raise ValidationPlatformError("Say why, so they know what to do.")
            notice.status, notice.decline_reason = N.Status.DECLINED, reason
        else:
            raise ValidationPlatformError("Confirm or decline.")
        notice.decided_by, notice.decided_at = actor, timezone.now()
        notice.save()
    if decision == "decline":
        _event(entity, actor, "contribution_report_declined", f"{due.contributor}'s payment of {money_text(due.plan.currency, notice.amount)} wasn't confirmed: {notice.decline_reason}", due)
        _notify([notice.reported_by], entity, f"Your payment of {money_text(due.plan.currency, notice.amount)} wasn't confirmed",
                notice.decline_reason, due)
    return notice


def change_due(*, actor, due: ContributionDue, action: str, reason: str) -> ContributionDue:
    entity = due.plan.entity
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Give a reason.")
    if action == "waive":
        require(actor, entity, "approve")
        if due.status == ContributionDue.Status.PAID:
            raise ValidationPlatformError("It's already paid.")
        if _is_person(due.contributor_id, actor):
            raise PermissionDeniedError("You can't waive your own contribution.")
        due.status = ContributionDue.Status.WAIVED
    elif action == "dispute":
        if due.contributor_id != actor.person_id and not access_of(actor, entity).manage:
            raise PermissionDeniedError("Only the contributor or a fund manager can dispute this.")
        due.status = ContributionDue.Status.DISPUTED
    elif action == "reinstate":
        require(actor, entity, "approve")
        if due.status not in (ContributionDue.Status.DISPUTED, ContributionDue.Status.WAIVED):
            raise ValidationPlatformError("Only a waived or disputed contribution can be reinstated.")
        due.status = ContributionDue.Status.PARTIALLY_PAID if due.amount_paid > 0 else ContributionDue.Status.DUE
    else:
        raise ValidationPlatformError("Unknown action.")
    due.status_reason = reason
    due.save(update_fields=["status", "status_reason", "updated_at"])
    _event(entity, actor, f"contribution_{action}", f"{due.plan.name} for {due.contributor} due {_day(due.due_on)}: {action} ({reason})", due)
    return due


def arrears(entity) -> list[dict]:
    today = timezone.localdate()
    out: dict = {}
    for due in ContributionDue.objects.filter(plan__entity=entity, due_on__lt=today,
                                              status__in=[ContributionDue.Status.DUE, ContributionDue.Status.PARTIALLY_PAID]
                                              ).select_related("contributor", "plan"):
        row = out.setdefault(due.contributor_id, {"contributor": str(due.contributor), "person_id": str(due.contributor_id),
                                                  "overdue_count": 0, "outstanding": ZERO, "oldest": due.due_on})
        row["overdue_count"] += 1
        row["outstanding"] += due.outstanding
        row["oldest"] = min(row["oldest"], due.due_on)
    return [{**r, "outstanding": str(r["outstanding"]), "oldest": str(r["oldest"])} for r in
            sorted(out.values(), key=lambda r: r["outstanding"], reverse=True)]


def remind_dues() -> int:
    """Daily: generate upcoming dues, and remind each contributor of dues
    within 3 days or overdue, at most once a week per due."""
    from apps.platform.notifications.services import create_notification

    today, sent = timezone.localdate(), 0
    for plan in ContributionPlan.objects.filter(is_active=True, entity__is_archived=False):
        generate_dues(plan)
    week_ago = timezone.now() - datetime.timedelta(days=7)
    qs = ContributionDue.objects.filter(
        status__in=[ContributionDue.Status.DUE, ContributionDue.Status.PARTIALLY_PAID],
        due_on__lte=today + datetime.timedelta(days=3), plan__is_active=True,
    ).filter(Q(reminded_at__isnull=True) | Q(reminded_at__lt=week_ago)).select_related("plan__entity", "contributor")
    # Not while they've said they paid and the keeper hasn't decided.
    from .models import DuePaymentNotice

    qs = qs.exclude(notices__status=DuePaymentNotice.Status.WAITING)
    for due in qs:
        overdue = due.due_on < today
        for account in accounts_of(due.contributor):
            create_notification(
                recipient=account, department="D07", family_group=due.plan.entity.family_group,
                title=f"{'Overdue' if overdue else 'Due soon'}: {due.plan.name}",
                body=f"{money_text(due.plan.currency, due.outstanding)} {'was' if overdue else 'is'} due on {due.due_on:%d %b %Y}.",
                locked_preview="Contribution reminder", source_object_type="ContributionDue", source_object_id=str(due.id),
            )
            sent += 1
        due.reminded_at = timezone.now()
        due.save(update_fields=["reminded_at"])
    return sent


# --- payments (maker-checker) ------------------------------------------------

PAYMENT_CATEGORY_KINDS = {PaymentRequest.Kind.VENDOR, PaymentRequest.Kind.DISTRIBUTION, PaymentRequest.Kind.ASSISTANCE, PaymentRequest.Kind.OTHER}


def required_approvals(entity, amount) -> int:
    """One approval is always enough, however many approvers there are."""
    return 0 if entity.is_personal else 1


def prepare_payment(*, actor, entity, kind, amount, from_account_id, payee, description, category_id=None,
                    payee_person=None, source_type="", source_id="", marks_rows=None) -> PaymentRequest:
    require(actor, entity, "manage")
    if kind not in PAYMENT_CATEGORY_KINDS:
        raise ValidationPlatformError("Reimbursements and loan disbursements are paid from their own records.")
    _need_other_approver(actor, entity, "this payment")
    amount = positive(amount)
    fa = _account(entity, from_account_id, "account to pay from")
    category = _category(entity, category_id, [LedgerAccount.Kind.EXPENSE])
    if not (payee or "").strip() or not (description or "").strip():
        raise ValidationPlatformError("Say who is paid and what for.")
    with transaction.atomic():
        pay = _create_payment(actor=actor, entity=entity, kind=kind, amount=amount, fa=fa, category=category, payee=payee.strip(),
                              payee_person=payee_person, description=description.strip(), source_type=source_type, source_id=source_id)
        if marks_rows:
            marks.set_marks(actor=actor, carrier=pay, rows=marks_rows)
    return pay


def _create_payment(*, actor, entity, kind, amount, fa, category, payee, description, payee_person=None,
                    source_type="", source_id="", approved_by=None) -> PaymentRequest:
    needed = required_approvals(entity, amount)
    with transaction.atomic():
        pay = PaymentRequest.objects.create(
            entity=entity, kind=kind, amount=amount, currency=fa.currency, from_account=fa, category=category, payee=payee[:255],
            payee_person=payee_person, description=description[:255], required_approvals=needed, prepared_by=actor,
            status=P.APPROVED if needed == 0 else P.PENDING_APPROVAL, source_type=source_type, source_id=str(source_id or ""),
        )
        if approved_by is not None and needed:
            # The approval already given (a claim review, a loan approval) counts once.
            PaymentApproval.objects.create(payment=pay, approver=approved_by, decision=PaymentApproval.Decision.APPROVED,
                                           reason="Approved with the underlying claim or loan")
            if needed <= 1:
                pay.status = P.APPROVED
                pay.save(update_fields=["status"])
        _event(entity, actor, "payment_prepared", f"Prepared {pay.reference}: {money_text(pay.currency, pay.amount)} to {pay.payee}", pay)
    if pay.status == P.PENDING_APPROVAL:
        deciders, what = approvers(entity, exclude=[actor]), f"{money_text(pay.currency, pay.amount)} to {pay.payee}"
        _notify(deciders, entity, f"Payment to approve: {what}", pay.description, pay)
        tell_managers(deciders, entity, what, pay.description, pay, actor)
    elif pay.status == P.APPROVED:
        payment_rules.tell_keeper_to_send(pay, actor)
    return pay


def decide_payment(*, actor, payment: PaymentRequest, decision: str, reason="") -> PaymentRequest:
    entity = payment.entity
    payment_rules.decide_check(actor, payment)
    if decision not in PaymentApproval.Decision.values:
        raise ValidationPlatformError("Approve or reject.")
    if decision == PaymentApproval.Decision.REJECTED and not (reason or "").strip():
        raise ValidationPlatformError("Say why it's rejected.")
    with transaction.atomic():
        payment = PaymentRequest.objects.select_for_update().get(pk=payment.pk)
        if payment.status != P.PENDING_APPROVAL:
            raise ValidationPlatformError("This payment isn't waiting for approval.")
        if payment_rules.already_decided(actor, payment):
            raise ValidationPlatformError("You've already decided on this payment.")
        PaymentApproval.objects.create(payment=payment, approver=actor, decision=decision, reason=reason)
        if decision == PaymentApproval.Decision.REJECTED:
            payment.status, payment.status_reason = P.REJECTED, reason
            _release_source(payment, rejected=True, reason=reason)
        elif payment.approvals.filter(decision=PaymentApproval.Decision.APPROVED).count() >= payment.required_approvals:
            payment.status = P.APPROVED
        payment.save(update_fields=["status", "status_reason", "updated_at"])
        _event(entity, actor, f"payment_{decision}", f"{payment.reference} {decision}" + (f": {reason}" if reason else ""), payment)
    _notify([] if _same(payment.prepared_by, actor) else [payment.prepared_by], entity, f"Payment {payment.reference} {payment.get_status_display().lower()}", reason, payment)
    payment_rules.tell_keeper_to_send(payment, actor)
    # The other approvers hear who decided, so nobody acts on it twice.
    _notify(approvers(entity, exclude=[actor, payment.prepared_by]), entity,
            f"{actor.username} {decision} {payment.reference}: {money_text(payment.currency, payment.amount)} to {payment.payee}", reason, payment)
    return payment


def _executor_check(actor, payment):
    payment_rules.executor_check(actor, payment)


def change_payment(*, actor, payment: PaymentRequest, action: str, reason="", provider_reference="", date=None, account_id=None) -> PaymentRequest:
    """initiate | settle | fail | cancel. Initiated means 'sent', not 'arrived':
    only settle touches the books (§18.5). `account_id`: which of the keeper's own accounts an approved claim is released from."""
    entity = payment.entity
    with transaction.atomic():
        # Locked by itself: joined to its account, someone waiting for the lock would find no row once the release changed that account.
        payment = PaymentRequest.objects.select_for_update().get(pk=payment.pk)
        if action in ("initiate", "settle") and payment_rules.is_claim(payment):
            payment_rules.check_not_released(payment)
            if payment.status == P.APPROVED:
                _executor_check(actor, payment)
                payment.from_account = payment_rules.releasing_from(actor, payment, account_id)
                payment.self_requested = payment_rules.to_themselves(actor, payment)
        if action == "initiate":
            _executor_check(actor, payment)
            if payment.status != P.APPROVED:
                raise ValidationPlatformError("Only an approved payment can be sent.")
            payment.status, payment.executed_by, payment.provider_reference = P.INITIATED, actor, provider_reference
        elif action == "settle":
            _executor_check(actor, payment)
            if payment.status not in (P.APPROVED, P.INITIATED):
                raise ValidationPlatformError("Only an approved or sent payment can be confirmed as settled.")
            # Whoever sent it. After a failed send it is whoever releases it now.
            payment.executed_by = payment.executed_by if payment.status == P.INITIATED and payment.executed_by_id else actor
            payment.provider_reference = provider_reference or payment.provider_reference
            payment.status = P.SETTLED
            payment.transaction = _settle_payment_tx(actor, payment, _parse_date(date) if date else timezone.localdate())
        elif action == "fail":
            payment_rules.fail_check(actor, payment)
            if payment.status != P.INITIATED:
                raise ValidationPlatformError("Only a sent payment can fail.")
            if not (reason or "").strip():
                raise ValidationPlatformError("Say what went wrong.")
            payment.status, payment.status_reason = P.APPROVED, f"Failed: {reason}"  # back to approved, to retry or cancel
        elif action == "cancel":
            payment_rules.cancel_check(actor, payment)
            if payment.status not in (P.PENDING_APPROVAL, P.APPROVED):
                raise ValidationPlatformError("Only a payment that hasn't been sent can be cancelled.")
            payment.status, payment.status_reason = P.CANCELLED, reason
            _release_source(payment, rejected=False, reason=reason)
        else:
            raise ValidationPlatformError("Unknown action.")
        payment.save()
        note = " (paid to themselves)" if payment.self_requested and action in ("initiate", "settle") else ""
        _event(entity, actor, f"payment_{action}", f"{payment.reference} {action}{note}" + (f": {reason}" if reason else ""), payment)
    return payment


def _settle_payment_tx(actor, payment: PaymentRequest, date) -> Transaction:
    entity, fa = payment.entity, payment.from_account
    rate = ledger.rate_for(entity, fa.currency, date)
    base = ledger.to_base(payment.amount, rate)
    native = {"currency": fa.currency, "original_amount": payment.amount, "rate": rate}
    if payment.kind == PaymentRequest.Kind.REIMBURSEMENT:
        debit, kind = ledger.system_account(entity, "reimbursements_payable"), T.Kind.REIMBURSEMENT
    elif payment.kind == PaymentRequest.Kind.LOAN_DISBURSEMENT or (payment.kind == PaymentRequest.Kind.MEMBER_REQUEST and payment.is_loan):
        debit, kind = ledger.system_account(entity, "loans_receivable"), T.Kind.LOAN_DISBURSEMENT
    else:
        debit = payment.category
        kind = T.Kind.DISTRIBUTION if payment.kind in (PaymentRequest.Kind.DISTRIBUTION, PaymentRequest.Kind.MEMBER_REQUEST) else T.Kind.EXPENSE
    tx = Transaction.objects.create(
        entity=entity, kind=kind, status=T.Status.SETTLED, date=date, amount=payment.amount, currency=fa.currency, exchange_rate=rate,
        description=f"{payment.description} ({payment.reference})", account=fa, category=debit if debit.kind in ("income", "expense") else None,
        counterparty=payment.payee, external_reference=payment.provider_reference, created_by=actor,
        source_type="payment", source_id=str(payment.id),
    )
    last_approval = payment.approvals.filter(decision=PaymentApproval.Decision.APPROVED).last()
    tx.journal = ledger.post(entity=entity, date=date, description=tx.description,
                             lines=[Line(debit, debit=base, **native), Line(ledger.ledger_for(fa), credit=base, **native)],
                             actor=actor, source_type="payment", source_id=payment.id,
                             approved_by=last_approval.approver if last_approval else None)
    tx.save(update_fields=["journal"])
    marks.carry(payment, tx)
    _complete_source(payment, date)
    if kind == T.Kind.EXPENSE:
        _check_budget_alert(tx)
    posted(tx, actor)
    _check_large_payment(tx)
    return tx


def _complete_source(payment, date):
    _sync_welfare(payment)
    _sync_property(payment)
    if payment.kind == PaymentRequest.Kind.REIMBURSEMENT:
        ExpenseClaim.objects.filter(payment=payment).update(status=C.REIMBURSED)
        claim = ExpenseClaim.objects.filter(payment=payment).select_related("claimant").first()
        if claim and not payment.self_requested:
            _notify([claim.claimant], payment.entity, f"Reimbursed: {money_text(claim.currency, payment.amount)}", claim.description, claim)
    elif payment.kind == PaymentRequest.Kind.LOAN_DISBURSEMENT:
        loan = Loan.objects.filter(id=payment.source_id).first()
        if loan:
            loan.status, loan.principal_outstanding, loan.last_interest_date = Loan.Status.ACTIVE, loan.principal, date
            loan.save(update_fields=["status", "principal_outstanding", "last_interest_date", "updated_at"])


def _release_source(payment, *, rejected: bool, reason: str):
    """A rejected or cancelled payment sends its claim back for review rather
    than silently dropping it."""
    _sync_welfare(payment)
    _sync_property(payment)
    if payment.kind == PaymentRequest.Kind.REIMBURSEMENT:
        claim = ExpenseClaim.objects.filter(payment=payment).first()
        if claim:
            claim.status, claim.decision_reason = C.DISPUTED, f"Payment {'rejected' if rejected else 'cancelled'}: {reason}"
            claim.save(update_fields=["status", "decision_reason", "updated_at"])
    elif payment.kind == PaymentRequest.Kind.LOAN_DISBURSEMENT:
        Loan.objects.filter(id=payment.source_id, status=Loan.Status.APPROVED).update(status_reason=f"Disbursement stopped: {reason}")


def _sync_welfare(payment):
    """Welfare assistance follows its payment once the change is committed."""
    if payment.source_type == "welfare_assistance" and payment.source_id:
        def run():
            from apps.departments.welfare.models import Assistance
            from apps.departments.welfare.response import sync_payment

            a = Assistance.objects.filter(id=payment.source_id).first()
            if a:
                sync_payment(a)
        transaction.on_commit(run)


def _sync_property(payment):
    """Property rent follows its payment once the change is committed."""
    if payment.source_type == "property_rent" and payment.source_id:
        def run():
            from apps.departments.properties.models import RentCharge
            from apps.departments.properties.services import sync_rent_payment

            charge = RentCharge.objects.filter(id=payment.source_id).first()
            if charge:
                sync_rent_payment(charge)
        transaction.on_commit(run)


# --- money requests -----------------------------
#
# A member, keeper or approver linked to a fund asks it for money. Any one approver decides, a manager chooses
# which account pays, and that account's keeper releases (creating the money-out entry) or declines. They may release before
# approval ("early release"), except for their own request; an approver then acknowledges it or
# raises a concern. Nobody approves their own request.

R = PaymentRequest.Status
OPEN_REQUEST = (R.REQUESTED, R.APPROVED)
ACK_REASON = "Acknowledged after an early release"
MR = PaymentRequest.Kind.MEMBER_REQUEST


def requestable_entities(*, account, family_group) -> list:
    """Funds this person is linked to and may ask for money."""
    return [e for e in visible_entities(account=account, family_group=family_group)
            if not e.is_personal and e.status == FinancialEntity.Status.ACTIVE and access_of(account, e).summary
            and not _console_fund_only(account, e) and (not is_circle(account) or access_of(account, e).member)]


def _console_fund_only(account, entity) -> bool:
    from apps.surfaces.console import is_console_office

    return is_console_office(account)


def _request_people(req, *exclude):
    """Everyone with a say in a request: the paying account's keeper (or its managers), approvers and the requester."""
    excluded = {getattr(x, "id", x) for x in exclude if x is not None}
    out = [x for x in exclude if getattr(x, "id", None) is not None]
    people = keeper_or_managers(req.from_account) + approvers(req.entity) + ([req.requester] if req.requester_id else [])
    return [p for p in {p.id: p for p in people}.values() if p.id not in excluded and not any(_same(p, x) for x in out)]


def _req_event(req, actor, action, summary):
    _event(req.entity, actor, f"request_{action}", f"{req.reference}: {summary}", req)


def request_money(*, actor, entity, amount, description, needed_by=None, is_loan=False, repay_by=None) -> PaymentRequest:
    if entity.is_personal:
        raise ValidationPlatformError("You can't ask a personal book for money.")
    _member_or_circle(actor, entity.family_group)
    a = access_of(actor, entity)
    if not a.summary or _console_fund_only(actor, entity) or (is_circle(actor) and not a.member):
        # Family Circle people ask only funds that made them a linked member.
        raise PermissionDeniedError("You can ask a fund for money only if you're linked to it.")
    amount = positive(amount)
    description = (description or "").strip()
    if not description:
        raise ValidationPlatformError("Say what it's for.")
    needed = _parse_date(needed_by, "date needed") if needed_by else None
    repay = _parse_date(repay_by, "date to pay it back by") if (is_loan and repay_by) else None
    if repay and repay < timezone.localdate():
        raise ValidationPlatformError("The date to pay it back by has already passed.")
    fa = entity.default_account or entity.accounts.filter(is_archived=False, parent__isnull=True).exclude(
        status__in=(FinancialAccount.Status.CLOSED, FinancialAccount.Status.FROZEN)).order_by("created_at").first()
    if fa is None:
        raise ValidationPlatformError("This fund has no account to pay from yet.")
    from apps.surfaces.console import name_of

    with transaction.atomic():
        req = PaymentRequest.objects.create(
            entity=entity, kind=MR, status=R.REQUESTED, amount=amount, currency=fa.currency, from_account=fa,
            payee=(name_of(actor) or actor.username)[:255], payee_person=actor.person, description=description[:255],
            required_approvals=1, prepared_by=actor, requester=actor, needed_by=needed, is_loan=bool(is_loan), repay_by=repay,
        )
        _req_event(req, actor, "made", f"{actor.username} asked for {money_text(req.currency, amount)}" + (" as a loan" if req.is_loan else "") + f": {description}")
    asked, what = _request_people(req, actor), f"{money_text(req.currency, amount)} for {req.payee}"
    _notify(asked, entity, f"Money request: {what}", description, req)
    tell_managers(_other_approvers(req), entity, what, description, req, actor, *asked)
    return req


def _other_approvers(req, *also):
    return approvers(req.entity, exclude=[req.requester, *also])


def request_actions(account, req) -> dict:
    """What this person may do with this request now. The services enforce the same rules."""
    from . import disputes

    e = req.entity
    a = access_of(account, e)
    mine = req.requester_id == account.id
    keeper = holds(account, req.from_account) and not a.minor
    approver = a.approve and not _same(req.requester, account)
    requester_is_keeper = holds(req.requester, req.from_account)
    open_ = req.status in OPEN_REQUEST
    waiting_ack = req.status == R.RELEASED and req.released_early and req.acknowledged_at is None
    can_release = keeper and open_ and (req.status == R.APPROVED or not requester_is_keeper) and not disputes.on_hold(req)
    return {
        "approve": approver and req.status == R.REQUESTED,
        "reject": approver and req.status == R.REQUESTED,
        "release": can_release,
        "decline": keeper and open_,
        "change_account": (keeper or (a.manage and not a.via_emergency)) and open_,
        "cancel": mine and open_,
        "acknowledge": waiting_ack and approver and not _same(req.executed_by, account),
        "concern": waiting_ack and approver and not _same(req.executed_by, account),
    }


def _locked(req):
    return PaymentRequest.objects.select_for_update(of=("self",)).select_related(
        "entity", "requester", "from_account__keeper", "from_account__entity").get(pk=req.pk, kind=MR)


def decide_request(*, actor, req, decision: str, reason="") -> PaymentRequest:
    reason = (reason or "").strip()
    with transaction.atomic():
        req = _locked(req)
        if _same(req.requester, actor):
            raise PermissionDeniedError("You can't approve your own request. Another approver has to.")
        require(actor, req.entity, "approve")
        if req.status == R.RELEASED:
            raise ValidationPlatformError("It's already been released: acknowledge it or raise a concern.")
        if req.status != R.REQUESTED:
            raise ValidationPlatformError("This request isn't waiting for a decision.")
        if decision not in ("approve", "reject"):
            raise ValidationPlatformError("Approve or reject.")
        if decision == "reject" and not reason:
            raise ValidationPlatformError("Say why it's rejected.")
        PaymentApproval.objects.create(payment=req, approver=actor, reason=reason,
                                       decision=PaymentApproval.Decision.APPROVED if decision == "approve" else PaymentApproval.Decision.REJECTED)
        req.status = R.APPROVED if decision == "approve" else R.REJECTED
        req.status_reason = reason
        req.save(update_fields=["status", "status_reason", "updated_at"])
        _req_event(req, actor, "approved" if decision == "approve" else "rejected",
                   f"{actor.username} {'approved' if decision == 'approve' else 'rejected'} it" + (f": {reason}" if reason else ""))
    verb = "approved" if decision == "approve" else "rejected"
    _notify(_request_people(req, actor), req.entity, f"{actor.username} {verb} {req.reference}: {money_text(req.currency, req.amount)} for {req.payee}",
            reason, req)
    return req


def change_request_account(*, actor, req, account_id, reason: str) -> PaymentRequest:
    reason = (reason or "").strip()
    with transaction.atomic():
        req = _locked(req)
        manages = access_of(actor, req.entity).manage
        if not (manages or holds(actor, req.from_account)):
            raise PermissionDeniedError("Only the fund's managers choose which account pays.")
        if req.status not in OPEN_REQUEST:
            raise ValidationPlatformError("It can't be changed now.")
        if not reason:
            raise ValidationPlatformError("Say why it comes from a different account.")
        fa = _account(req.entity, account_id, "account to pay from", multi=True)
        if fa.currency != req.currency:
            raise ValidationPlatformError(f"Pay it from a {req.currency} account.")
        if not manages and not holds(actor, fa):
            raise PermissionDeniedError("You can only choose between your own accounts. A manager can choose another.")
        old = place_label(req.from_account)
        req.from_account, req.account_change_reason = fa, reason
        req.save(update_fields=["from_account", "account_change_reason", "updated_at"])
        _req_event(req, actor, "account_changed", f"now from {fa.name} instead of {old}: {reason}")
    _notify(_request_people(req, actor), req.entity, f"{req.reference} will come from {fa.name}", reason, req)
    return req


def _release_category(entity, category_id):
    if category_id:
        return _category(entity, category_id, [LedgerAccount.Kind.EXPENSE])
    cats = entity.ledger_accounts.filter(kind=LedgerAccount.Kind.EXPENSE, is_archived=False)
    return cats.filter(name="Distributions to beneficiaries").first() or cats.order_by("code").first()


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def release_request(*, actor, req, category_id=None, date=None, reference="", account_id=None) -> PaymentRequest:
    """`account_id`: which place it comes from, when a multi-account pays."""
    from . import disputes

    with transaction.atomic():
        req = _locked(req)
        entity = req.entity
        payer = req.from_account
        if not holds(actor, payer) or access_of(actor, entity).minor:
            if not payer.is_kept:
                raise PermissionDeniedError(f"Nobody keeps {payer.name} yet. Choose its keeper first.")
            require_move(actor, payer, "release its money")
            raise PermissionDeniedError("Only its keeper releases its money.")
        if req.status not in OPEN_REQUEST:
            raise ValidationPlatformError("This request can't be released now.")
        disputes.check_not_on_hold(req)
        fa = _account(entity, account_id or payer.id, "account to pay from")
        if fa.id != payer.id and fa.parent_id != payer.id:
            raise ValidationPlatformError(f"Pay it from {payer.name}, or change the account first.")
        req.from_account = fa
        requester_is_keeper = holds(req.requester, fa)
        early = req.status == R.REQUESTED
        # Someone other than the requester and the releaser who could approve or acknowledge it.
        nobody_else = not _other_approvers(req, actor)
        if early and requester_is_keeper:
            raise ValidationPlatformError("A recorder's own request needs an approver's yes before it's released." if fa.held_by_id else
                                          "A keeper's own request needs an approver's yes before it's released.")
        req.released_early = early and not nobody_else
        # Released without anyone independent in the loop: the requester released it, or
        # the requesting approver had no other approver to ask.
        # (A fund with no approvers at all is just released; nothing to flag.)
        has_approvers = bool(approvers(entity))
        req.self_requested = _same(req.requester, actor) or (early and nobody_else and has_approvers)
        req.category = _release_category(entity, category_id)
        if req.category is None:
            raise ValidationPlatformError("This fund has no spending category to book it under.")
        req.executed_by = actor
        req.provider_reference = (reference or "").strip()[:128]
        req.status = R.RELEASED
        day = _parse_date(date) if date else timezone.localdate()
        req.transaction = _settle_payment_tx(actor, req, day)
        req.save()
        if req.is_loan:
            # "I'll pay it back" (phase 4): the money went out as a loan to the requester.
            last = req.approvals.filter(decision=PaymentApproval.Decision.APPROVED).last()
            Loan.objects.create(
                entity=entity, direction=Loan.Direction.LENT, counterparty=req.payee, counterparty_person=req.requester.person,
                principal=req.amount, currency=req.currency, purpose=req.description[:255], status=Loan.Status.ACTIVE,
                principal_outstanding=req.amount, last_interest_date=day, repay_by=req.repay_by, request=req, created_by=actor,
                approved_by=last.approver if last else None,
            )
        _req_event(req, actor, "released", f"{actor.username} released {money_text(req.currency, req.amount)} from {place_label(req.from_account)}"
                   + (" before approval" if req.released_early else "") + (" (self-requested)" if req.self_requested else ""))
    _notify([req.requester] if req.requester_id != actor.id else [], entity, f"Your request {req.reference} was released",
            f"{money_text(req.currency, req.amount)} from {place_label(req.from_account)}", req)
    if req.released_early:
        _notify(_other_approvers(req, actor), entity, f"Released before approval: {req.reference}",
                f"{actor.username} released {money_text(req.currency, req.amount)} for {req.payee}. Acknowledge it or raise a concern.", req)
    else:
        _notify(_other_approvers(req, actor), entity, f"{req.reference} released", f"{money_text(req.currency, req.amount)} for {req.payee}", req)
    return req


def decline_release(*, actor, req, reason: str) -> PaymentRequest:
    reason = (reason or "").strip()
    with transaction.atomic():
        req = _locked(req)
        if not holds(actor, req.from_account):
            raise PermissionDeniedError("Only the keeper of the account that pays says it wasn't released.")
        if req.status not in OPEN_REQUEST:
            raise ValidationPlatformError("This request can't be changed now.")
        if not reason:
            raise ValidationPlatformError("Say why it wasn't released.")
        req.status, req.status_reason, req.executed_by = R.NOT_RELEASED, reason, actor
        req.save(update_fields=["status", "status_reason", "executed_by", "updated_at"])
        _req_event(req, actor, "not_released", f"{actor.username} didn't release it: {reason}")
    _notify(_request_people(req, actor), req.entity, f"{req.reference} wasn't released", reason, req)
    return req


def cancel_request(*, actor, req, reason: str) -> PaymentRequest:
    reason = (reason or "").strip()
    with transaction.atomic():
        req = _locked(req)
        if req.requester_id != actor.id:
            raise PermissionDeniedError("Only the person who asked can cancel it.")
        if req.status not in OPEN_REQUEST:
            raise ValidationPlatformError("It can't be cancelled once it's been released or decided.")
        if not reason:
            raise ValidationPlatformError("Say why you're cancelling it.")
        req.status, req.status_reason = R.CANCELLED, reason
        req.save(update_fields=["status", "status_reason", "updated_at"])
        _req_event(req, actor, "cancelled", f"{actor.username} cancelled it: {reason}")
    _notify(_request_people(req, actor), req.entity, f"{req.reference} was cancelled", reason, req)
    return req


def _early_release_check(actor, req):
    if not (req.status == R.RELEASED and req.released_early and req.acknowledged_at is None):
        raise ValidationPlatformError("This isn't waiting for an acknowledgement.")
    if _same(req.requester, actor) or _same(req.executed_by, actor):
        raise PermissionDeniedError("Another approver has to look at this.")
    require(actor, req.entity, "approve")


def acknowledge_release(*, actor, req) -> PaymentRequest:
    with transaction.atomic():
        req = _locked(req)
        _early_release_check(actor, req)
        PaymentApproval.objects.create(payment=req, approver=actor, decision=PaymentApproval.Decision.APPROVED,
                                       reason=ACK_REASON)
        req.status, req.acknowledged_by, req.acknowledged_at = R.ACKNOWLEDGED, actor, timezone.now()
        req.save(update_fields=["status", "acknowledged_by", "acknowledged_at", "updated_at"])
        _req_event(req, actor, "acknowledged", f"{actor.username} acknowledged the early release")
    _notify(_request_people(req, actor), req.entity, f"{actor.username} acknowledged {req.reference}", "", req)
    return req


def raise_concern(*, actor, req, reason: str) -> PaymentRequest:
    """Recorded as disputed and written to the family log; nothing is reversed automatically."""
    reason = (reason or "").strip()
    with transaction.atomic():
        req = _locked(req)
        _early_release_check(actor, req)
        if not reason:
            raise ValidationPlatformError("Say what the concern is.")
        req.status, req.concern_reason = R.DISPUTED, reason
        req.acknowledged_by, req.acknowledged_at = actor, timezone.now()
        req.save(update_fields=["status", "concern_reason", "acknowledged_by", "acknowledged_at", "updated_at"])
        _req_event(req, actor, "concern", f"{actor.username} raised a concern about the early release: {reason}")
    _notify(_request_people(req, actor), req.entity, f"Concern raised about {req.reference}", reason, req)
    return req


def act_on_request(*, actor, req, action: str, d: dict) -> PaymentRequest:
    if action in ("approve", "reject"):
        return decide_request(actor=actor, req=req, decision=action, reason=d.get("reason") or "")
    if action == "release":
        return release_request(actor=actor, req=req, category_id=d.get("category_id"), date=d.get("date"), reference=d.get("reference") or "",
                               account_id=d.get("account_id") or None)
    if action == "decline":
        return decline_release(actor=actor, req=req, reason=d.get("reason") or "")
    if action == "change_account":
        return change_request_account(actor=actor, req=req, account_id=d.get("account_id"), reason=d.get("reason") or "")
    if action == "cancel":
        return cancel_request(actor=actor, req=req, reason=d.get("reason") or "")
    if action == "acknowledge":
        return acknowledge_release(actor=actor, req=req)
    if action == "concern":
        return raise_concern(actor=actor, req=req, reason=d.get("reason") or "")
    raise ValidationPlatformError("Unknown action.")


def request_dict(req, account) -> dict:
    from apps.surfaces.console import name_of

    from . import disputes

    hide = access_of(account, req.entity).minor and req.requester_id != account.id
    return {
        "id": str(req.id), "reference": req.reference, "entity_id": str(req.entity_id), "entity": req.entity.name,
        "status": req.status, "status_label": req.get_status_display(),
        "amount": None if hide else str(req.amount), "currency": req.currency, "description": scrub(req.description, account, req.entity.family_group),
        "needed_by": str(req.needed_by) if req.needed_by else None,
        "requester": {"id": str(req.requester_id), "name": name_of(req.requester)} if req.requester_id else None,
        "mine": req.requester_id == account.id,
        # A Family Circle person's basic details, for the family members handling their request. Never shown to the person themselves.
        "requester_card": (_circle_card(req.requester) if req.requester_id and req.requester_id != account.id else None),
        "from_account": None if hide else {"id": str(req.from_account_id), "name": place_label(req.from_account)},
        "account_change_reason": req.account_change_reason,
        "released_early": req.released_early, "self_requested": req.self_requested,
        "is_loan": req.is_loan, "repay_by": str(req.repay_by) if req.repay_by else None,
        "waiting_acknowledgement": req.status == R.RELEASED and req.released_early and req.acknowledged_at is None,
        "released_by": name_of(req.executed_by) if req.executed_by_id else None,
        "released_on": str(req.transaction.date) if req.transaction_id else None,
        "reference_note": req.provider_reference,
        "acknowledged_by": name_of(req.acknowledged_by) if req.acknowledged_by_id else None,
        "reason": req.status_reason, "concern": req.concern_reason,
        "decisions": [{"by": name_of(x.approver), "at": x.created_at,
                       "decision": "acknowledged" if x.reason == ACK_REASON else x.decision,
                       "reason": "" if x.reason == ACK_REASON else x.reason}
                      for x in req.approvals.select_related("approver__person")],
        "created_at": req.created_at,
        "actions": request_actions(account, req),
        "dispute": disputes.shown(req, account),
    }


def requests_for(*, account, entity):
    """Everything for keepers, approvers and viewers; only your own otherwise (and for under-18s)."""
    a = access_of(account, entity)
    qs = entity.payment_requests.filter(kind=MR).select_related("entity", "requester__person", "from_account__parent", "executed_by__person",
                                                                 "acknowledged_by__person", "transaction")
    if not (a.view and not a.minor):
        qs = qs.filter(requester=account)
    return list(qs[:300])


def requests_to_act(*, account, family_group) -> list:
    out = []
    for e in visible_entities(account=account, family_group=family_group):
        if e.is_personal:
            continue
        a = access_of(account, e)
        if not (a.keeper or a.approve):
            continue
        for req in e.payment_requests.filter(kind=MR, status__in=[R.REQUESTED, R.APPROVED, R.RELEASED]).select_related(
                "entity", "requester__person", "from_account__keeper", "transaction"):
            can = request_actions(account, req)
            if any(v for k, v in can.items() if k not in ("change_account", "cancel")):
                out.append(req)
    return out


# --- expense claims ------------------------------------------------------------


def claimable_entities(*, account, family_group):
    """Collective entities a member can claim from: names only, no figures."""
    return FinancialEntity.objects.filter(family_group=family_group, is_archived=False, status=FinancialEntity.Status.ACTIVE,
                                          owner_person__isnull=True).exclude(entity_type=FinancialEntity.EntityType.PERSON)


def submit_claim(*, actor, entity, category_id, amount, spent_on, description, receipt_document_id=None, marks_rows=None) -> ExpenseClaim:
    _member(actor, entity.family_group)
    if entity.is_personal:
        raise ValidationPlatformError("Claims are made against a collective fund or household, not a personal workspace.")
    _need_other_approver(actor, entity, "a claim")
    category = _category(entity, category_id, [LedgerAccount.Kind.EXPENSE])
    amount = positive(amount)
    spent_on = _parse_date(spent_on, "date spent")
    if spent_on > timezone.localdate():
        raise ValidationPlatformError("The date spent can't be in the future.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe what was bought.")
    dup = ExpenseClaim.objects.filter(entity=entity, claimant=actor, amount=amount, spent_on=spent_on).exclude(
        status__in=[C.CANCELLED, C.REJECTED]).first()
    with transaction.atomic():  # a claim whose marks are refused is not made at all
        claim = ExpenseClaim.objects.create(entity=entity, claimant=actor, category=category, amount=amount, currency=entity.primary_currency,
                                            spent_on=spent_on, description=description.strip()[:255],
                                            receipt_document_id=receipt_document_id or None, possible_duplicate_of=dup)
        if marks_rows:
            marks.set_marks(actor=actor, carrier=claim, rows=marks_rows)
    _event(entity, actor, "claim_submitted", f"{actor.username} claimed {money_text(claim.currency, amount)}: {claim.description}"
           + (f" (possible duplicate of {dup.reference})" if dup else ""), claim)
    deciders = approvers(entity, exclude=[actor])
    _notify(deciders, entity, f"Expense claim to review: {money_text(claim.currency, amount)}", claim.description, claim)
    tell_managers(deciders, entity, f"expense claim of {money_text(claim.currency, amount)}", claim.description, claim, actor)
    return claim


def _usual_account(entity, currency) -> FinancialAccount:
    """The fund's usual account in this currency, else its first open one."""
    closed = (FinancialAccount.Status.CLOSED, FinancialAccount.Status.FROZEN)
    rows = [a for a in entity.accounts.filter(is_archived=False, currency=currency).exclude(status__in=closed).select_related("parent").order_by("created_at")
            if not a.is_multi and not (a.parent_id and a.parent.status in closed)]
    if not rows:
        raise ValidationPlatformError(f"{entity.name} has no open {currency} account to pay it from. Add one first.")
    return next((a for a in rows if entity.default_account_id in (a.id, a.parent_id)), rows[0])


def review_claim(*, actor, claim: ExpenseClaim, decision: str, reason="", approved_amount=None, pay_from_account_id=None) -> ExpenseClaim:
    """approve | partial | reject. Approval books what's owed to the claimant and
    prepares the payment; someone else must then send it (§24.3-24.4)."""
    entity = claim.entity
    require(actor, entity, "approve")
    if _same(claim.claimant, actor):
        raise PermissionDeniedError("You can't review your own claim.")
    from . import disputes

    disputes.check_review(claim, decision)
    return book_review(actor=actor, claim=claim, decision=decision, reason=reason, approved_amount=approved_amount, pay_from_account_id=pay_from_account_id)


def book_review(*, actor, claim: ExpenseClaim, decision: str, reason="", approved_amount=None, pay_from_account_id=None, tell=True) -> ExpenseClaim:
    """The review itself. It doesn't check that `actor` may decide: only review_claim and an answered dispute (disputes.py) call it."""
    entity = claim.entity
    reason = (reason or "").strip()
    with transaction.atomic():
        claim = ExpenseClaim.objects.select_for_update().get(pk=claim.pk)
        if claim.status not in (C.SUBMITTED, C.DISPUTED):
            raise ValidationPlatformError("This claim isn't waiting for review.")
        if claim.accrual_journal_id and decision != "reject":
            raise ValidationPlatformError("This claim was already approved once; reject it or ask the claimant to resubmit.")
        if decision == "reject":
            if not reason:
                raise ValidationPlatformError("Say why it's rejected.")
            claim.status, claim.decision_reason, claim.reviewed_by = C.REJECTED, reason, actor
            if claim.accrual_journal_id:
                ledger.reverse(claim.accrual_journal, actor=actor, reason=f"Claim {claim.reference} rejected")
        elif decision in ("approve", "partial"):
            amount = claim.amount if decision == "approve" else positive(approved_amount, "approved amount")
            if decision == "partial":
                if amount >= claim.amount:
                    raise ValidationPlatformError("A partial approval is less than the amount claimed.")
                if not reason:
                    raise ValidationPlatformError("Say why only part is approved.")
            # Only where it's expected to come from. Any keeper releases it, from an account of their own.
            fa = _account(entity, pay_from_account_id, "account to pay from") if pay_from_account_id else _usual_account(entity, claim.currency)
            if fa.currency != claim.currency:
                raise ValidationPlatformError(f"Pay it from a {claim.currency} account.")
            today = timezone.localdate()
            base = ledger.to_base(amount, Decimal("1"))
            claim.accrual_journal = ledger.post(
                entity=entity, date=today, description=f"Claim {claim.reference}: {claim.description}",
                lines=[Line(claim.category, debit=base), Line(ledger.system_account(entity, "reimbursements_payable"), credit=base)],
                actor=actor, source_type="claim", source_id=claim.id, approved_by=actor,
            )
            claim.approved_amount, claim.reviewed_by, claim.decision_reason = amount, actor, reason
            claim.status = C.AWAITING_PAYMENT
            claim.payment = _create_payment(
                actor=actor, entity=entity, kind=PaymentRequest.Kind.REIMBURSEMENT, amount=amount, fa=fa, category=None,
                payee=claim.claimant.username, payee_person=claim.claimant.person,
                description=f"Reimburse {claim.reference}: {claim.description}", source_type="claim", source_id=claim.id,
                approved_by=actor,
            )
            marks.carry(claim, claim.payment, amount=amount)
        else:
            raise ValidationPlatformError("Approve, partly approve or reject.")
        claim.save()
        _event(entity, actor, f"claim_{decision}", f"{claim.reference} {decision}" + (f" ({money_text(claim.currency, claim.approved_amount)})" if claim.approved_amount else "")
               + (f": {reason}" if reason else ""), claim)
    if not tell:
        return claim
    _notify([claim.claimant], entity, f"Your claim {claim.reference} was {'rejected' if decision == 'reject' else 'approved'}",
            reason or (f"{money_text(claim.currency, claim.approved_amount)} will be paid." if claim.approved_amount else ""), claim)
    # A keeper hears that it's ready to release instead, not both.
    told = keepers_of(entity) if claim.payment_id and claim.payment.status == P.APPROVED else []
    _notify(approvers(entity, exclude=[actor, claim.claimant, *told]), entity,
            f"{actor.username} {'rejected' if decision == 'reject' else 'approved'} claim {claim.reference}", reason, claim)
    return claim


def change_claim(*, actor, claim: ExpenseClaim, action: str, reason="") -> ExpenseClaim:
    """Claimant actions: cancel (before review) or dispute (after a rejection or partial approval)."""
    if claim.claimant_id != actor.id:
        raise PermissionDeniedError("Only the person who made the claim can do this.")
    if action == "cancel":
        if claim.status != C.SUBMITTED:
            raise ValidationPlatformError("Only a claim that hasn't been reviewed can be cancelled.")
        claim.status = C.CANCELLED
    elif action == "dispute":
        if claim.status != C.REJECTED and not (claim.approved_amount and claim.approved_amount < claim.amount):
            raise ValidationPlatformError("You can dispute a rejection or a partial approval.")
        from . import disputes

        if disputes.changed(disputes.CLAIM, claim):
            raise ValidationPlatformError(disputes.FINAL)
        if not (reason or "").strip():
            raise ValidationPlatformError("Say what you disagree with.")
        if claim.status == C.REJECTED:
            claim.status = C.DISPUTED
        claim.decision_reason = f"{claim.decision_reason}\nDisputed by claimant: {reason}".strip()
    else:
        raise ValidationPlatformError("Unknown action.")
    claim.save()
    _event(claim.entity, actor, f"claim_{action}", f"{claim.reference} {action}" + (f": {reason}" if reason else ""), claim)
    if action == "dispute":
        deciders = approvers(claim.entity, exclude=[actor])
        _notify(deciders, claim.entity, f"Claim {claim.reference} disputed", reason, claim)
        tell_managers(deciders, claim.entity, f"disputed claim {claim.reference}", reason, claim, actor)
    return claim


# --- loans ---------------------------------------------------------------------


def create_loan(*, actor, entity, direction, counterparty, principal, term_months, first_due_on, annual_interest_rate=0,
                counterparty_person=None, purpose="", verified=False, agreement_document_id=None) -> Loan:
    require(actor, entity, "manage")
    if direction not in Loan.Direction.values:
        raise ValidationPlatformError("Say whether the entity lent or borrowed.")
    if not (counterparty or "").strip():
        raise ValidationPlatformError("Name the other party.")
    rate = Decimal(str(annual_interest_rate or 0))
    if rate < 0 or rate > 100:
        raise ValidationPlatformError("Enter the yearly interest rate as a percentage between 0 and 100.")
    term = int(term_months or 0)
    if not 1 <= term <= 600:
        raise ValidationPlatformError("The term is between 1 and 600 months.")
    if counterparty_person is not None and counterparty_person.id == getattr(entity.owner_person, "id", None):
        raise ValidationPlatformError("A workspace can't lend to its own owner.")
    loan = Loan.objects.create(
        entity=entity, direction=direction, counterparty=counterparty.strip()[:255], counterparty_person=counterparty_person,
        principal=positive(principal, "principal"), currency=entity.primary_currency, annual_interest_rate=rate, term_months=term,
        first_due_on=_parse_date(first_due_on, "first repayment date"), purpose=purpose[:255], verified=bool(verified),
        agreement_document_id=agreement_document_id or None, created_by=actor,
        status=Loan.Status.APPROVED if (direction == Loan.Direction.BORROWED or entity.is_personal) else Loan.Status.APPLICATION,
    )
    _event(entity, actor, "loan_recorded", f"Loan {loan.reference} ({loan.get_direction_display().lower()}) {money_text(loan.currency, loan.principal)} with {loan.counterparty}", loan)
    if loan.status == Loan.Status.APPLICATION:
        deciders, what = approvers(entity, exclude=[actor]), f"{money_text(loan.currency, loan.principal)} to {loan.counterparty}"
        _notify(deciders, entity, f"Loan to approve: {what}", loan.purpose, loan)
        tell_managers(deciders, entity, f"loan of {what}", loan.purpose, loan, actor)
    return loan


def instalment(loan: Loan) -> Decimal:
    if not loan.term_months:
        return loan.principal_outstanding  # a family loan: what's left, by the pay-back date
    n, r = loan.term_months, loan.annual_interest_rate / Decimal(1200)
    if r == 0:
        return (loan.principal / n).quantize(ledger.CENT)
    return (loan.principal * r / (1 - (1 + r) ** -n)).quantize(ledger.CENT)


def schedule(loan: Loan) -> dict:
    """Equal monthly instalments (annuity). Arrears = what the schedule expected
    by today minus what has actually been paid. A family loan has no schedule: what's left
    is overdue once its pay-back date passes."""
    if not loan.term_months:
        paid = loan.principal - loan.principal_outstanding if loan.status in (Loan.Status.ACTIVE, Loan.Status.SETTLED) else ZERO
        overdue = loan.status == Loan.Status.ACTIVE and loan.repay_by is not None and loan.repay_by < timezone.localdate()
        return {"instalment": str(loan.principal_outstanding), "rows": [], "expected_to_date": str(loan.principal if overdue else ZERO),
                "paid_to_date": str(paid), "arrears": str(loan.principal_outstanding if overdue else ZERO),
                "repay_by": str(loan.repay_by) if loan.repay_by else None}
    pay, balance, r = instalment(loan), loan.principal, loan.annual_interest_rate / Decimal(1200)
    rows, today, expected = [], timezone.localdate(), ZERO
    for i in range(loan.term_months):
        interest = (balance * r).quantize(ledger.CENT)
        principal = min(pay - interest, balance) if i < loan.term_months - 1 else balance
        balance -= principal
        due = _add_months(loan.first_due_on, i)
        if due <= today:
            expected += principal + interest
        rows.append({"n": i + 1, "due_on": str(due), "payment": str(principal + interest), "principal": str(principal),
                     "interest": str(interest), "balance_after": str(balance)})
    paid = (loan.principal - loan.principal_outstanding if loan.status in (Loan.Status.ACTIVE, Loan.Status.SETTLED) else ZERO) + loan.interest_paid
    in_arrears = max(expected - paid, ZERO) if loan.status == Loan.Status.ACTIVE else ZERO
    return {"instalment": str(pay), "rows": rows, "expected_to_date": str(expected), "paid_to_date": str(paid),
            "arrears": str(in_arrears)}


def loan_interest_due(loan: Loan, on) -> Decimal:
    """Interest owed on a day: what earlier payments didn't cover, plus what has built up since the last interest date
    (simple, yearly rate, actual days)."""
    days = max((on - (loan.last_interest_date or on)).days, 0)
    return loan.interest_unpaid + (loan.principal_outstanding * loan.annual_interest_rate / 100 * days / 365).quantize(ledger.CENT)


def check_repaid_on(loan, when) -> None:
    """Interest is worked out from the last payment, so a repayment can't be dated before it, nor in the future."""
    if when > timezone.localdate():
        raise ValidationPlatformError("It can't have been paid on a date that hasn't come yet.")
    if loan.last_interest_date and when < loan.last_interest_date:
        raise ValidationPlatformError(f"The date can't be before {loan.last_interest_date:%d %b %Y}, when the last payment or the debt began.")


def keep_payment(loan, fa, tx, paid, principal, interest, when, actor) -> None:
    """A repayment of a family debt, with the debt as it was before it, so the latest one can be undone (family_debt.py).
    Call it before the loan's own figures change."""
    from .models import LoanPayment

    LoanPayment.objects.create(loan=loan, account=fa, transaction=tx, amount=paid, principal=principal, interest=interest, paid_on=when,
                               before_last_interest_date=loan.last_interest_date, before_interest_unpaid=loan.interest_unpaid,
                               recorded_by=actor)


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def change_loan(*, actor, loan: Loan, action: str, reason="", account_id=None, amount=None, date=None) -> Loan:
    """approve | reject | disburse (lent: prepares the payment) | receive
    (borrowed: money in) | repay | write_off."""
    entity = loan.entity
    reason = (reason or "").strip()
    with transaction.atomic():
        loan = Loan.objects.select_for_update().get(pk=loan.pk)
        if action in ("approve", "reject"):
            a = require(actor, entity, "approve")
            if loan.status != Loan.Status.APPLICATION:
                raise ValidationPlatformError("This loan isn't waiting for approval.")
            if _same(loan.created_by, actor) and not (a.owner or a.guardian):
                raise PermissionDeniedError("Someone other than the person who recorded it must approve the loan.")
            if loan.counterparty_person_id and _is_person(loan.counterparty_person_id, actor):
                raise PermissionDeniedError("You can't approve a loan to yourself.")
            if action == "reject" and not reason:
                raise ValidationPlatformError("Say why it's rejected.")
            loan.status = Loan.Status.APPROVED if action == "approve" else Loan.Status.REJECTED
            loan.approved_by, loan.status_reason = actor, reason
        elif action == "disburse":
            require(actor, entity, "manage")
            if loan.direction != Loan.Direction.LENT or loan.status != Loan.Status.APPROVED:
                raise ValidationPlatformError("Only an approved loan the entity is giving can be paid out.")
            if PaymentRequest.objects.filter(kind=PaymentRequest.Kind.LOAN_DISBURSEMENT, source_id=str(loan.id)).exclude(
                    status__in=[P.CANCELLED, P.REJECTED]).exists():
                raise ValidationPlatformError("The payout is already prepared.")
            fa = _account(entity, account_id, "account to pay from")
            if fa.currency != loan.currency:
                raise ValidationPlatformError(f"Pay it from a {loan.currency} account.")
            _create_payment(actor=actor, entity=entity, kind=PaymentRequest.Kind.LOAN_DISBURSEMENT, amount=loan.principal, fa=fa,
                            category=None, payee=loan.counterparty, payee_person=loan.counterparty_person,
                            description=f"Loan {loan.reference}", source_type="loan", source_id=loan.id, approved_by=loan.approved_by)
        elif action == "receive":
            if not access_of(actor, entity).keeper:
                require(actor, entity, "manage")
            if loan.direction != Loan.Direction.BORROWED or loan.status != Loan.Status.APPROVED:
                raise ValidationPlatformError("Only a recorded borrowing can be received.")
            fa = _account(entity, account_id, "account it was paid into")
            require_move(actor, fa, "record money there")
            if fa.currency != loan.currency:
                raise ValidationPlatformError(f"Use a {loan.currency} account.")
            when = _parse_date(date) if date else timezone.localdate()
            _loan_tx(actor, loan, fa, when, T.Kind.LOAN_RECEIVED, loan.principal, [
                Line(ledger.ledger_for(fa), debit=loan.principal), Line(ledger.system_account(entity, "loans_payable"), credit=loan.principal)])
            loan.status, loan.principal_outstanding, loan.last_interest_date = Loan.Status.ACTIVE, loan.principal, when
        elif action == "repay":
            if not may_record_repayment(actor, loan):
                raise PermissionDeniedError(_repay_refusal(actor, loan))
            if loan.status != Loan.Status.ACTIVE:
                raise ValidationPlatformError("Only an active loan can be repaid.")
            fa = _account(entity, account_id)
            if not _keeper_is_the_borrower(loan):  # otherwise an approver records it for them (checked above)
                require_move(actor, fa, "record this")
            if fa.currency != loan.currency:
                raise ValidationPlatformError(f"Use a {loan.currency} account.")
            when = _parse_date(date) if date else timezone.localdate()
            if loan.direction == Loan.Direction.BORROWED and not entity.is_personal:
                check_repaid_on(loan, when)
            paid = positive(amount)
            interest_due = loan_interest_due(loan, when)
            interest = min(paid, interest_due)
            principal = paid - interest
            if principal > loan.principal_outstanding:
                raise ValidationPlatformError(f"That's more than the {loan.principal_outstanding + interest_due} needed to settle it.")
            lent = loan.direction == Loan.Direction.LENT
            cash = ledger.ledger_for(fa)
            lines = []
            if lent:
                lines.append(Line(cash, debit=paid))
                if principal:
                    lines.append(Line(ledger.system_account(entity, "loans_receivable"), credit=principal))
                if interest:
                    lines.append(Line(ledger.system_account(entity, "interest_income"), credit=interest))
            else:
                if principal:
                    lines.append(Line(ledger.system_account(entity, "loans_payable"), debit=principal))
                if interest:
                    lines.append(Line(ledger.system_account(entity, "interest_expense"), debit=interest))
                lines.append(Line(cash, credit=paid))
            tx = _loan_tx(actor, loan, fa, when, T.Kind.LOAN_REPAYMENT, paid, lines)
            if not lent and not entity.is_personal:
                keep_payment(loan, fa, tx, paid, principal, interest, when, actor)
            loan.principal_outstanding -= principal
            loan.interest_paid += interest
            loan.interest_unpaid = interest_due - interest
            loan.last_interest_date = when
            if loan.principal_outstanding == 0:
                loan.status = Loan.Status.SETTLED
            reason = f"principal {money_text('', principal)}, interest {money_text('', interest)}"
        elif action == "write_off":
            require(actor, entity, "approve")
            if _is_borrower(actor, loan):
                raise PermissionDeniedError("You can't write off your own loan.")
            if loan.direction != Loan.Direction.LENT or loan.status != Loan.Status.ACTIVE:
                raise ValidationPlatformError("Only an active loan the entity gave can be written off.")
            if not reason:
                raise ValidationPlatformError("Say why it's being written off.")
            amount_left = loan.principal_outstanding
            ledger.post(entity=entity, date=timezone.localdate(), description=f"Write-off of loan {loan.reference}: {reason}",
                        lines=[Line(ledger.system_account(entity, "bad_debts"), debit=amount_left),
                               Line(ledger.system_account(entity, "loans_receivable"), credit=amount_left)],
                        actor=actor, source_type="loan", source_id=loan.id, approved_by=actor)
            loan.status, loan.status_reason, loan.principal_outstanding = Loan.Status.WRITTEN_OFF, reason, ZERO
        else:
            raise ValidationPlatformError("Unknown action.")
        loan.save()
        _event(entity, actor, f"loan_{action}", f"Loan {loan.reference} {action}" + (f": {reason}" if reason else ""), loan)
    if action in ("approve", "reject") and loan.created_by:
        _notify([loan.created_by], entity, f"Loan {loan.reference} {loan.get_status_display().lower()}", reason, loan)
    return loan


# --- family loans --------------------------------


def _is_borrower(account, loan) -> bool:
    return bool(loan.counterparty_person_id and _is_person(loan.counterparty_person_id, account))


def _keeper_is_the_borrower(loan) -> bool:
    """The exception: whoever keeps the fund's accounts is the borrower, so an approver confirms repayments."""
    held = keepers_of(loan.entity)
    return bool(held) and all(k.person_id is not None and k.person_id == loan.counterparty_person_id for k in held)


def may_record_repayment(account, loan) -> bool:
    """A keeper records repayments into their own account, never the borrower. If the only keeper is the borrower, an
    approver does."""
    e = loan.entity
    a = access_of(account, e)
    if a.minor or a.via_emergency or _is_borrower(account, loan):
        return False
    if e.is_personal:
        return a.owner or a.manage
    if a.keeper:
        return True
    if keepers_of(e):
        return a.approve and _keeper_is_the_borrower(loan)
    return a.manage  # a fund nobody keeps yet


def _repay_refusal(account, loan) -> str:
    if _is_borrower(account, loan):
        return "You can't record repayments on your own loan. Tell the keeper with \"I've paid back\"."
    return "Only a keeper of this fund's money records repayments."


def loan_actions(account, loan) -> dict:
    active = loan.status == Loan.Status.ACTIVE
    return {
        "repay": active and may_record_repayment(account, loan),
        "write_off": active and loan.direction == Loan.Direction.LENT and access_of(account, loan.entity).approve
                     and not _is_borrower(account, loan) and not access_of(account, loan.entity).minor,
        "report": active and _is_borrower(account, loan),
    }


def report_repayment(*, actor, loan, amount, date, note="") -> RepaymentReport:
    if not _is_borrower(actor, loan):
        raise PermissionDeniedError("Only the person who borrowed it says what they've paid back.")
    if loan.status != Loan.Status.ACTIVE:
        raise ValidationPlatformError("This loan isn't active.")
    amount = positive(amount)
    if amount > loan.principal_outstanding:
        raise ValidationPlatformError(f"That's more than the {money_text(loan.currency, loan.principal_outstanding)} left.")
    day = _parse_date(date) if date else timezone.localdate()
    if day > timezone.localdate():
        raise ValidationPlatformError("It can't have been paid on a date that hasn't come yet.")
    rep = RepaymentReport.objects.create(loan=loan, amount=amount, paid_on=day, note=(note or "").strip()[:255], reported_by=actor)
    _event(loan.entity, actor, "repayment_reported", f"{actor.username} says they paid back {money_text(loan.currency, amount)} on loan {loan.reference}", rep)
    deciders = keepers_of(loan.entity) if not _keeper_is_the_borrower(loan) else approvers(loan.entity)
    _notify([d for d in deciders if not _is_borrower(d, loan)], loan.entity, f"Repayment to confirm: {money_text(loan.currency, amount)}",
            f"{loan.counterparty} says they paid back {money_text(loan.currency, amount)} on {day:%d %b %Y}.", rep)
    return rep


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def confirm_repayment(*, actor, report, account_id) -> RepaymentReport:
    with transaction.atomic():
        report = RepaymentReport.objects.select_for_update(of=("self",)).select_related("loan__entity").get(pk=report.pk)
        if report.status != RepaymentReport.Status.REPORTED:
            raise ValidationPlatformError("This has already been dealt with.")
        loan = change_loan(actor=actor, loan=report.loan, action="repay", account_id=account_id, amount=report.amount,
                           date=str(report.paid_on))
        report.status, report.decided_by = RepaymentReport.Status.CONFIRMED, actor
        report.transaction = Transaction.objects.filter(source_type="loan", source_id=str(loan.id), kind=T.Kind.LOAN_REPAYMENT).order_by("-created_at").first()
        report.save()
    _notify([report.reported_by], loan.entity, f"Your repayment of {money_text(loan.currency, report.amount)} was confirmed",
            f"{money_text(loan.currency, loan.principal_outstanding)} left." if loan.principal_outstanding else "The loan is paid off.", report)
    return report


def decline_repayment(*, actor, report, reason: str) -> RepaymentReport:
    reason = (reason or "").strip()
    if not may_record_repayment(actor, report.loan):
        raise PermissionDeniedError(_repay_refusal(actor, report.loan))
    if not reason:
        raise ValidationPlatformError("Say why it isn't confirmed.")
    with transaction.atomic():
        report = RepaymentReport.objects.select_for_update().get(pk=report.pk)
        if report.status != RepaymentReport.Status.REPORTED:
            raise ValidationPlatformError("This has already been dealt with.")
        report.status, report.decided_by, report.decided_reason = RepaymentReport.Status.DECLINED, actor, reason
        report.save()
        _event(report.loan.entity, actor, "repayment_declined", f"Didn't confirm {money_text(report.loan.currency, report.amount)}: {reason}", report)
    _notify([report.reported_by], report.loan.entity, f"Your repayment of {money_text(report.loan.currency, report.amount)} wasn't confirmed", reason, report)
    return report


def report_dict(r) -> dict:
    from apps.surfaces.console import name_of

    return {"id": str(r.id), "amount": str(r.amount), "paid_on": str(r.paid_on), "note": r.note, "status": r.status,
            "status_label": r.get_status_display(), "decided_by": name_of(r.decided_by) if r.decided_by_id else None,
            "reason": r.decided_reason, "at": r.created_at}


def _loan_tx(actor, loan, fa, date, kind, amount, lines):
    entity = loan.entity
    tx = Transaction.objects.create(entity=entity, kind=kind, status=T.Status.SETTLED, date=date, amount=amount, currency=fa.currency,
                                    description=f"Loan {loan.reference} with {loan.counterparty}", account=fa, counterparty=loan.counterparty,
                                    created_by=actor, source_type="loan", source_id=str(loan.id))
    tx.journal = ledger.post(entity=entity, date=date, description=tx.description, lines=lines, actor=actor, source_type="loan", source_id=loan.id)
    tx.save(update_fields=["journal"])
    posted(tx, actor)
    return tx


# --- "mine": what a person sees without access to the entity --------------------


def my_finance(*, account, family_group) -> dict:
    _member_or_circle(account, family_group)
    person = account.person
    dues = list(ContributionDue.objects.filter(contributor=person, plan__entity__family_group=family_group, plan__entity__is_archived=False, plan__deleted_at__isnull=True).exclude(
        status=ContributionDue.Status.PAID).select_related("plan__entity").prefetch_related("notices__account__keeper__person").order_by("due_on")[:100])

    def notice_of(d):
        n = next(iter(d.notices.all()), None)  # newest first
        if n is None or n.status in ("confirmed", "withdrawn"):
            return None
        return {"id": str(n.id), "status": n.status, "amount": str(n.amount), "paid_on": str(n.paid_on), "reason": n.decline_reason,
                "keeper": answers_for(n.account) if n.account_id else None}

    paid_into: dict = {}

    def accounts_for(d):
        """Where a contribution can be paid, so the right keeper is asked to confirm it."""
        key = (d.plan.entity_id, d.plan.currency)
        if key not in paid_into:
            open_ = d.plan.entity.accounts.filter(is_archived=False, parent__isnull=True, currency=d.plan.currency,
                                                  status=FinancialAccount.Status.ACTIVE).select_related("keeper__person").order_by("created_at")
            paid_into[key] = [{"id": str(a.id), "name": a.name, "keeper": answers_for(a), "held_by": holder(a) if a.held_by_id else None,
                               "default": a.id == d.plan.entity.default_account_id} for a in open_]
        return paid_into[key]
    claims = ExpenseClaim.objects.filter(claimant=account, entity__family_group=family_group, entity__is_archived=False).select_related("entity", "category")[:100]
    loans = Loan.objects.filter(counterparty_person=person, entity__family_group=family_group, entity__is_archived=False, direction=Loan.Direction.LENT).exclude(
        status=Loan.Status.REJECTED).select_related("entity")
    today = timezone.localdate()
    return {
        "dues": [{"id": str(d.id), "fund": d.plan.entity.name, "entity_id": str(d.plan.entity_id), "plan": d.plan.name, "due_on": str(d.due_on), "amount_due": str(d.amount_due),
                  "amount_paid": str(d.amount_paid), "outstanding": str(d.outstanding), "status": d.status,
                  "overdue": d.due_on < today and d.outstanding > 0, "currency": d.plan.currency, "reason": d.status_reason,
                  "notice": notice_of(d), "accounts": accounts_for(d)}
                 for d in dues],
        "claims": [claim_dict(c) for c in claims],
        "loans": [{"id": str(ln.id), "reference": ln.reference, "lender": ln.entity.name, "principal": str(ln.principal),
                   "currency": ln.currency, "status": ln.status, "outstanding": str(ln.principal_outstanding),
                   "repay_by": str(ln.repay_by) if ln.repay_by else None, "purpose": ln.purpose,
                   "reports": [report_dict(r) for r in ln.repayment_reports.all()[:20]],
                   "actions": loan_actions(account, ln), "schedule": schedule(ln)} for ln in loans],
        # What waits for your yes: money recorded in, or moved to, an account you keep, and accounts handed to you.
        "to_confirm": [waiting_dict(t, account) for t in waiting_for(account, family_group)],
        "handovers": [handover_dict(h, account) for h in handovers_for(account, family_group)],
        # Money requests (phase 2): yours, the ones waiting for you, and funds you can ask.
        "requests": [request_dict(r, account) for r in PaymentRequest.objects.filter(
            requester=account, kind=PaymentRequest.Kind.MEMBER_REQUEST, entity__family_group=family_group, entity__is_archived=False).select_related(
            "entity", "requester__person", "from_account__parent", "transaction")[:100]],
        "requests_to_act": [request_dict(r, account) for r in requests_to_act(account=account, family_group=family_group)],
        "payments_to_send": payment_rules.payments_to_send(account, family_group),
        "requestable": [{"id": str(e.id), "name": e.name, "currency": e.primary_currency}
                        for e in requestable_entities(account=account, family_group=family_group)],
        "claimable": [{"id": str(e.id), "name": e.name,
                       "categories": [{"id": str(c.id), "name": c.name} for c in e.ledger_accounts.filter(kind=LedgerAccount.Kind.EXPENSE, is_archived=False)]}
                      for e in claimable_entities(account=account, family_group=family_group)],
    } | _sent_money(account, family_group)


def _sent_money(account, family_group) -> dict:
    """New keys for my_finance: money sent to be recorded that waits for my yes (submissions_to_confirm), and what I sent that no one has answered
    yet (submissions_sent)."""
    from .submissions_view import for_my_finance

    return for_my_finance(account, family_group)


def waiting_dict(tx, account) -> dict:
    return {"id": str(tx.id), "reference": tx.reference, "entity_id": str(tx.entity_id), "fund": tx.entity.name, "kind": tx.kind,
            "kind_label": tx.get_kind_display(), "amount": str(tx.to_amount if tx.to_amount is not None else tx.amount),
            "currency": tx.to_account.currency if tx.to_account_id else tx.currency, "date": str(tx.date),
            "description": scrub(tx.description, account, tx.entity.family_group),
            "counterparty": scrub(tx.counterparty, account, tx.entity.family_group), "account": place_label(tx.account),
            "to_account": place_label(tx.to_account) if tx.to_account_id else None,
            "by": name_of_keeper(tx.created_by) if tx.created_by_id else None, "actions": tx_actions(account, tx)}


def claim_dict(c: ExpenseClaim, viewer=None) -> dict:
    from . import disputes
    from .private_names import scrub

    fg = c.entity.family_group
    return {"id": str(c.id), "reference": c.reference, "entity": c.entity.name, "entity_id": str(c.entity_id),
            "claimant": c.claimant.username,
            # The name to show; the username stays for comparisons.
            "claimant_name": c.claimant.person.display_name if c.claimant.person_id else c.claimant.username,
            "category": c.category.name, "amount": str(c.amount), "currency": c.currency,
            "spent_on": str(c.spent_on), "description": scrub(c.description, viewer, fg), "status": c.status,
            "approved_amount": str(c.approved_amount) if c.approved_amount is not None else None,
            "decision_reason": scrub(c.decision_reason, viewer, fg), "possible_duplicate_of": c.possible_duplicate_of.reference if c.possible_duplicate_of_id else None,
            "receipt_document_id": str(c.receipt_document_id) if c.receipt_document_id else None,
            "payment_status": c.payment.status if c.payment_id else None, "created_at": c.created_at, "dispute": disputes.shown(c, viewer)}


def expected_out(entity, today) -> Decimal:
    """Regular payments still to be made by the end of this month, overdue ones included, in the book's currency."""
    from .models import PaymentDue

    month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    rows = PaymentDue.objects.filter(plan__entity=entity, plan__currency=entity.primary_currency, due_on__lte=month_end,
                                     status__in=[PaymentDue.Status.EXPECTED, PaymentDue.Status.PART_PAID])
    return sum((d.outstanding for d in rows), ZERO)


def month_summary(entity, today=None) -> dict:
    today = today or timezone.localdate()
    start = today.replace(day=1)
    values = ledger.balances(entity, as_of=today, start=start)
    kinds = dict(entity.ledger_accounts.values_list("id", "kind"))
    income = sum((v for k, v in values.items() if kinds.get(k) == LedgerAccount.Kind.INCOME), ZERO)
    spent = sum((v for k, v in values.items() if kinds.get(k) == LedgerAccount.Kind.EXPENSE), ZERO)
    expected = entity.transactions.filter(status=T.Status.EXPECTED, kind=T.Kind.INCOME).aggregate(n=Sum("amount"))["n"] or ZERO
    return {"month": start.strftime("%B %Y"), "income": str(money(income)), "spent": str(money(spent)),
            "net": str(money(income - spent)), "expected_income": str(money(expected)),
            "expected_out": str(money(expected_out(entity, today)))}


# --- history -------------------------------------------

IN_KINDS = {"income", "contribution", "loan_received", "opening_balance"}

# Plain words for what happened, shown to everyone (under-18s see only these, never the summary).
HISTORY_WORDS = {
    "transaction_recorded": "Recorded", "transaction_reverse": "Reversed", "transaction_settle": "Marked as happened",
    "transaction_dispute": "Disputed", "transaction_resolve": "Dispute resolved", "transaction_cancel": "Cancelled",
    "transaction_confirmed": "Confirmed", "transaction_refused": "Not confirmed",
    "expected_edited": "Changed", "expected_cancelled": "Cancelled", "expected_arrived": "Arrived",
    "request_made": "Asked for", "request_approved": "Approved", "request_rejected": "Turned down",
    "request_account_changed": "Account changed", "request_released": "Released", "request_not_released": "Not released",
    "request_cancelled": "Cancelled", "request_acknowledged": "Early release acknowledged", "request_concern": "Concern raised",
    "payment_prepared": "Prepared", "payment_approved": "Approved", "payment_rejected": "Rejected", "payment_initiate": "Sent",
    "payment_settle": "Paid", "payment_fail": "Failed", "payment_cancel": "Cancelled",
    "claim_submitted": "Claimed", "claim_approved": "Approved", "claim_rejected": "Rejected", "claim_cancel": "Cancelled",
    "claim_dispute": "Disputed", "contribution_received": "Contribution paid",
    "loan_recorded": "Loan recorded", "loan_repay": "Repayment recorded", "loan_write_off": "Written off",
    "loan_disburse": "Paid out", "loan_receive": "Received", "repayment_reported": "Repayment reported",
    "repayment_confirmed": "Repayment confirmed", "repayment_declined": "Repayment not confirmed",
    "regular_paid": "Paid", "regular_not_paid": "Not paid", "regular_acknowledged": "Acknowledged",
    "regular_concern": "Concern raised",
}


def _linked_ids(tx) -> set[str]:
    """The transaction and whatever it came from (a request, payment, loan, contribution or expected entry)."""
    ids = {str(tx.id)}
    if tx.source_id:
        ids.add(str(tx.source_id))
    if tx.source_type == "payment":
        pay = PaymentRequest.objects.filter(id=tx.source_id).first()
        if pay is not None and pay.source_id:
            ids.add(str(pay.source_id))  # the claim or loan behind the payment
        if pay is not None and pay.is_loan:
            ln = Loan.objects.filter(request=pay).first()
            if ln is not None:
                ids.update(_loan_ids(ln))
    elif tx.source_type == "loan":
        ln = Loan.objects.filter(id=tx.source_id).first()
        if ln is not None:
            ids.update(_loan_ids(ln))
    return ids


def _loan_ids(ln) -> set[str]:
    ids = {str(ln.id)} | {str(i) for i in ln.repayment_reports.values_list("id", flat=True)}
    if ln.request_id:
        ids.add(str(ln.request_id))
    return ids


def record_history(*, entity, object_ids, child: bool) -> list[dict]:
    """Who did what, when and why, oldest first, from the fund's finance log."""
    from apps.surfaces.console import name_of

    rows = []
    for e in FinanceEvent.objects.filter(entity=entity, object_id__in=list(object_ids)).select_related("actor__person").order_by("created_at"):
        rows.append({"at": e.created_at, "by": name_of(e.actor) if e.actor_id else None, "action": e.action,
                     "label": HISTORY_WORDS.get(e.action) or e.action.replace("_", " ").capitalize(),
                     # The summary carries amounts and names: never for under-18s.
                     "summary": None if child else e.summary})
    return rows


def tx_history(*, account, tx) -> list[dict]:
    access = access_of(account, tx.entity)
    if not access.view:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    return record_history(entity=tx.entity, object_ids=_linked_ids(tx), child=access.minor)


def request_history(*, account, req) -> list[dict]:
    access = access_of(account, req.entity)
    mine = req.requester_id == account.id
    # The same rule as the request list: other people's requests only for viewers, approvers and keepers, never under-18s.
    if not mine and not (access.view and not access.minor):
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    ids = {str(req.id)}
    if req.transaction_id:
        ids.add(str(req.transaction_id))
    ln = Loan.objects.filter(request=req).first()
    if ln is not None:
        ids.update(_loan_ids(ln))
    return record_history(entity=req.entity, object_ids=ids, child=access.minor)


def direction_q(direction: str, entity=None) -> Q:
    """'in', 'out' or 'move' as a database filter, read the way tx_direction reads it: a debit on
    the account's own ledger line is money in; without a journal (expected money), the kind decides."""
    from django.db.models import Exists, OuterRef

    from .models import JournalLine

    own = JournalLine.objects.filter(entry=OuterRef("journal"), ledger_account=OuterRef("account__ledger_account"))
    has_line, debit = Exists(own), Exists(own.filter(debit__gt=0))
    if direction == "move":
        return Q(kind=T.Kind.TRANSFER)
    if direction == "in":
        return ~Q(kind=T.Kind.TRANSFER) & ((has_line & debit) | (~has_line & Q(kind__in=IN_KINDS)))
    if direction == "out":
        return ~Q(kind=T.Kind.TRANSFER) & ((has_line & ~debit) | (~has_line & ~Q(kind__in=IN_KINDS)))
    raise ValidationPlatformError("Choose money in, money out or moves.")


def person_q(account, family_group) -> Q:
    """Transactions that concern this person: recorded by them, paid to them, or paid by them."""
    person = account.person
    pays = [str(i) for i in PaymentRequest.objects.filter(entity__family_group=family_group, entity__is_archived=False).filter(
        Q(payee_person=person) | Q(requester=account)).values_list("id", flat=True)]
    dues = [str(i) for i in ContributionDue.objects.filter(contributor=person, plan__entity__family_group=family_group, plan__entity__is_archived=False, plan__deleted_at__isnull=True).values_list("id", flat=True)]
    loans = [str(i) for i in Loan.objects.filter(counterparty_person=person, entity__family_group=family_group, entity__is_archived=False).values_list("id", flat=True)]
    return (Q(created_by=account) | periods.deal_shares_q(person) | Q(source_type="payment", source_id__in=pays) | Q(source_type="contribution_due", source_id__in=dues)
            | Q(source_type="loan", source_id__in=loans))


def my_history(*, account, family_group, offset=0, limit=30) -> list[dict]:
    """Your money history: money paid to you and money you paid, across every fund (newest first)."""
    qs, row = my_history_query(account=account, family_group=family_group)
    return [row(t) for t in qs[offset:offset + limit]]


def deal_names(ids) -> dict:
    from .marks import deal_model

    model = deal_model()
    return {str(i): name for i, name in model.objects.filter(id__in=ids).values_list("id", "name")} if model is not None and ids else {}


def my_history_query(*, account, family_group):
    """The rows of your money history (a stable order), and how to show one: for paging."""
    _member(account, family_group)
    person = account.person
    pays = [str(i) for i in PaymentRequest.objects.filter(entity__family_group=family_group, entity__is_archived=False).filter(
        Q(payee_person=person) | Q(requester=account, kind=PaymentRequest.Kind.MEMBER_REQUEST)).values_list("id", flat=True)]
    dues = [str(i) for i in ContributionDue.objects.filter(contributor=person, plan__entity__family_group=family_group, plan__entity__is_archived=False, plan__deleted_at__isnull=True).values_list("id", flat=True)]
    loans = [str(i) for i in Loan.objects.filter(counterparty_person=person, entity__family_group=family_group, entity__is_archived=False).values_list("id", flat=True)]
    qs = Transaction.objects.filter(entity__family_group=family_group, entity__is_archived=False).filter(
        Q(source_type="payment", source_id__in=pays) | Q(source_type="contribution_due", source_id__in=dues)
        | Q(source_type="loan", source_id__in=loans) | periods.deal_shares_q(person)).exclude(status=T.Status.EXPECTED).select_related("entity").order_by("-date", "-created_at")
    from .private_names import scrub

    child = is_child(account)
    deal_ids = {t for t in qs.filter(source_type="deal").values_list("source_id", flat=True)}
    deals = deal_names(deal_ids)
    borrowed = {str(i) for i in Loan.objects.filter(id__in=loans, direction=Loan.Direction.BORROWED).values_list("id", flat=True)}

    def row(t):
        # From your side: money paid to you is in; contributions and repayments you made are out.
        # When the fund borrowed from you it's the other way round: your lending is out, its repayments in.
        if t.source_type == "loan" and t.source_id in borrowed:
            yours = "out" if t.kind == T.Kind.LOAN_RECEIVED else "in"
        elif t.source_type in ("payment", "deal") or t.kind == T.Kind.LOAN_DISBURSEMENT:
            yours = "in"
        else:
            yours = "out"
        # Someone's private book is never named to the person it paid.
        closed = t.entity.is_personal and not access_of(account, t.entity).summary
        fund = (deals.get(t.source_id, "A deal") if t.source_type == "deal" else "A private book") if closed else t.entity.name
        return {"id": str(t.id), "reference": t.reference, "date": str(t.date), "direction": yours,
                "amount": None if child else str(t.amount), "currency": t.currency, "fund": fund,
                "fund_id": "" if closed else str(t.entity_id), "kind_label": t.get_kind_display(), "status": t.status,
                "description": scrub(t.description, account, family_group)}

    return qs.order_by("-date", "-created_at", "-reference"), row
