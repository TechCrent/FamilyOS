"""Recording a death or an incapacity.

- Never one person's word. Someone reports it; it takes effect once a second family
  member (a different person) confirms it, or once a family vote passes. The person
  it is about sits the vote out.
- A mistake is corrected the same way. The person themselves can correct it at once
  (signing in and saying "I'm alive" or "I'm well again" is proof enough).
- Long-dead ancestors added to the tree are genealogy, not this: they wait for review,
  and a second person (never the one who added them) approves them as deceased.

When the person is the console's steward, a confirmed death or incapacity ends their
time in office, and the next successor in line is told (§10).
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz import family_vote
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification

from .models import FamilyLifeEvent, FamilyMembership
from .models_life_status import LifeStatusReport

R = LifeStatusReport
MS = FamilyMembership.MembershipStatus
CORRECTS = {R.Kind.ALIVE: R.Kind.DECEASED, R.Kind.RECOVERED: R.Kind.INCAPACITATED}


def is_recorded_incapacitated(person) -> bool:
    latest = R.objects.filter(person=person, status=R.Status.CONFIRMED, kind__in=[R.Kind.INCAPACITATED, R.Kind.RECOVERED]).order_by("-confirmed_at").first()
    return bool(latest and latest.kind == R.Kind.INCAPACITATED)


def is_unavailable(person) -> bool:
    """Recorded as deceased or incapacitated."""
    return bool(person is not None and (person.is_deceased or is_recorded_incapacitated(person)))


def _member_of(account, family_group) -> bool:
    from apps.platform.authz.services import has_active_membership
    from apps.surfaces.console import manages_family

    return manages_family(account, family_group) or has_active_membership(person=account.person, family_group=family_group)


def _human(account):
    from apps.surfaces.console import human_of

    return human_of(account)


def _is_child(person) -> bool:
    from apps.platform.authz.authority import is_minor

    return person is not None and is_minor(person)


def _family_accounts(family_group, *, exclude_person_ids=(), adults_only=False):
    from apps.platform.identity.models import UserAccount

    excluded = {str(p) for p in exclude_person_ids if p}
    people = FamilyMembership.objects.filter(family_group=family_group, status=MS.ACTIVE).values_list("person_id", flat=True)
    return [a for a in UserAccount.objects.filter(person_id__in=people, is_active=True, realm="family", is_console_holder=False)
                .select_related("person")
            if str(a.person_id) not in excluded and not (adults_only and _is_child(a.person))]


def _log(actor, row, action, summary, after=None):
    record_audit(department="D02", action=f"life_status.{action}", summary=summary, actor=actor, family_group=row.family_group,
                 object_type="LifeStatusReport", object_id=str(row.id), after=after)


def _tell(accounts, row, title, body=""):
    for a in accounts:
        create_notification(recipient=a, department="D02", family_group=row.family_group, title=title[:255], body=body,
                            locked_preview="Family records update", source_object_type="LifeStatusReport",
                            source_object_id=str(row.id), tag=Notification.Tag.FAMILY)


def _current_state(person, kind) -> bool:
    """Whether the thing a report would record (or correct) is already so."""
    if kind == R.Kind.DECEASED:
        return person.is_deceased
    if kind == R.Kind.INCAPACITATED:
        return is_recorded_incapacitated(person)
    if kind == R.Kind.ALIVE:
        return not person.is_deceased
    return not is_recorded_incapacitated(person)


@transaction.atomic
def report(*, account, family_group, person, kind: str, details: str, occurred_on=None) -> LifeStatusReport:
    if kind not in R.Kind.values:
        raise ValidationPlatformError("Report a death, an incapacity, or a correction.")
    if not FamilyMembership.objects.filter(family_group=family_group, person=person).exclude(status=MS.ARCHIVED).exists():
        raise ValidationPlatformError("The person has to be in this family.")
    details = (details or "").strip()
    yourself = _human(account) is not None and _human(account).id == person.id
    # Someone wrongly recorded as deceased is no longer an active member, but can always correct it themselves.
    if not _member_of(account, family_group) and not (yourself and kind in (R.Kind.ALIVE, R.Kind.RECOVERED)):
        raise PermissionDeniedError("Only family members can report this.")
    if yourself and kind in (R.Kind.DECEASED, R.Kind.INCAPACITATED):
        raise ValidationPlatformError("You can't report this about yourself.")
    if _current_state(person, kind):
        raise ValidationPlatformError("That is already what the family's records say.")
    if not details and not yourself:
        raise ValidationPlatformError("Say what happened and how you know.")
    if R.objects.filter(person=person, kind=kind, status__in=[R.Status.PENDING, R.Status.VOTE]).exists():
        raise ValidationPlatformError("Someone has already reported this. Confirm their report instead.")
    row = R.objects.create(family_group=family_group, person=person, kind=kind, details=details or "Corrected by the person themselves.",
                           occurred_on=occurred_on, reported_by=account)
    _log(account, row, "reported", f"Reported: {person.display_name} {row.get_kind_display().lower()}", {"details": row.details})
    if yourself:  # "I'm alive" / "I'm well again", from the person themselves
        _apply(row, account, "self")
        return row
    # Children aren't asked to be the second person, as they sit family votes out.
    _tell(_family_accounts(family_group, exclude_person_ids=[person.id, _human(account).id if _human(account) else None],
                           adults_only=True), row,
          f"Can you confirm? {person.display_name} {row.get_kind_display().lower()}",
          f"Reported by {account.person.display_name if account.person_id else account.username}: {row.details}\n"
          "It takes effect only when a second person confirms it, or a family vote passes.")
    return row


@transaction.atomic
def confirm(*, account, row: LifeStatusReport) -> LifeStatusReport:
    row = R.objects.select_for_update().get(id=row.id)
    if row.status != R.Status.PENDING:
        raise ValidationPlatformError("This report isn't waiting for confirmation.")
    if not _member_of(account, row.family_group):
        raise PermissionDeniedError("Only family members can confirm this.")
    me, reporter = _human(account), _human(row.reported_by)
    if me is None or (reporter is not None and me.id == reporter.id):
        raise PermissionDeniedError("A different person has to confirm it.")
    if me.id == row.person_id:
        raise PermissionDeniedError("You can't confirm this about yourself.")
    if _is_child(me):
        raise PermissionDeniedError("An adult in the family has to confirm this.")
    _apply(row, account, "second_person")
    return row


@transaction.atomic
def call_vote(*, account, row: LifeStatusReport) -> LifeStatusReport:
    if row.status != R.Status.PENDING:
        raise ValidationPlatformError("This report can't be put to a vote.")
    if not _member_of(account, row.family_group) or (_human(account) and _human(account).id == row.person_id):
        raise PermissionDeniedError("Only other family members can call this vote.")
    approval = family_vote.open_vote(
        family_group=row.family_group, department="D02", code="life_status", name="Confirming a death or incapacity",
        title=f"{row.person.display_name} {row.get_kind_display().lower()}?", summary=row.details, requester=account,
        source_type="LifeStatusReport", source_id=row.id, exclude_person_ids=[row.person_id],
    )
    row.status, row.approval_request = R.Status.VOTE, approval
    row.save(update_fields=["status", "approval_request", "updated_at"])
    _log(account, row, "vote_called", f"Family vote called: {row.person.display_name} {row.get_kind_display().lower()}")
    return row


def withdraw(*, account, row: LifeStatusReport) -> LifeStatusReport:
    if row.reported_by_id != account.id or row.status != R.Status.PENDING:
        raise PermissionDeniedError("Only the person who reported it can withdraw it, before it's confirmed.")
    row.status = R.Status.WITHDRAWN
    row.save(update_fields=["status", "updated_at"])
    _log(account, row, "withdrawn", f"Withdrew the report about {row.person.display_name}")
    return row


@family_vote.on_decided("LifeStatusReport")
def _vote_decided(approval, result):
    row = R.objects.filter(id=approval.source_object_id, status=R.Status.VOTE).first()
    if row is None:
        return
    if result == family_vote.APPROVED:
        _apply(row, None, "family_vote")
        return
    row.status = R.Status.REJECTED
    row.save(update_fields=["status", "updated_at"])
    _log(None, row, f"vote_{result}", f"Not confirmed by the family: {row.person.display_name} {row.get_kind_display().lower()}")


def _apply(row: LifeStatusReport, actor, method: str) -> None:
    person = row.person
    now = timezone.now()
    if row.kind == R.Kind.DECEASED:
        person.is_deceased = True
        if row.occurred_on:
            person.date_of_death = row.occurred_on
        person.save()
        memberships = FamilyMembership.objects.filter(person=person).exclude(status__in=[MS.ARCHIVED, MS.DECEASED])
        families = [m.family_group for m in memberships.select_related("family_group")]
        memberships.update(status=MS.DECEASED)
        from apps.departments.households.handoff import DIED, person_left_family

        for fg in families:  # their household roles and work go to someone else
            person_left_family(fg, person, DIED, actor)
        if not FamilyLifeEvent.objects.filter(family_group=row.family_group, person=person, event_type="death", is_archived=False).exists():
            FamilyLifeEvent.objects.create(family_group=row.family_group, person=person, event_type="death",
                                           title=f"Death of {person.display_name}", occurred_on=person.date_of_death,
                                           recorded_by=row.reported_by)
    elif row.kind == R.Kind.ALIVE:
        person.is_deceased = False
        person.date_of_death = None
        person.save()
        memberships = FamilyMembership.objects.filter(person=person, status=MS.DECEASED)
        families = [m.family_group for m in memberships.select_related("family_group")]
        memberships.update(status=MS.ACTIVE)
        from apps.departments.households.handoff import death_corrected

        for fg in families:
            death_corrected(fg, person, actor)
        FamilyLifeEvent.objects.filter(family_group=row.family_group, person=person, event_type="death", is_archived=False).update(is_archived=True)
        # Sessions opened while the record stood had no family; give it back.
        from apps.platform.authn.models import AuthSession

        # Only for someone in this one family: a person in several picks their own.
        if FamilyMembership.objects.filter(person=person, status=MS.ACTIVE, is_archived=False).count() == 1:
            AuthSession.objects.filter(account__person=person, is_active=True, family_group__isnull=True,
                                       account__realm="family").update(family_group=row.family_group)
    row.status, row.method, row.confirmed_at = R.Status.CONFIRMED, method, now
    row.confirmed_by = actor
    row.save()
    _log(actor, row, "confirmed", f"Confirmed ({method.replace('_', ' ')}): {person.display_name} {row.get_kind_display().lower()}")
    _tell(_family_accounts(row.family_group, exclude_person_ids=[person.id]), row,
          f"Recorded: {person.display_name} {row.get_kind_display().lower()}")
    from apps.platform.authn.services import on_life_status_changed

    on_life_status_changed(person)
    # Vaults pass to their successors, or a correction stops that.
    from apps.departments.vault.succession import on_life_status_confirmed

    on_life_status_confirmed(row)
    # Private businesses and properties freeze and pass on, or a correction gives them back (places/handover.py).
    from apps.departments.places.handover import on_life_status

    on_life_status(row, actor)


def visible_reports(*, account, family_group):
    if not _member_of(account, family_group):
        return R.objects.none()
    return R.objects.filter(family_group=family_group).select_related("person", "reported_by__person", "approval_request")


def serialize(row: LifeStatusReport, account) -> dict:
    me, reporter = _human(account), _human(row.reported_by)
    other = me is not None and (reporter is None or me.id != reporter.id) and me.id != row.person_id and not _is_child(me)
    return {
        "id": str(row.id), "kind": row.kind, "kind_label": row.get_kind_display(), "status": row.status,
        "status_label": row.get_status_display(), "person_id": str(row.person_id), "person": row.person.display_name,
        "details": row.details, "occurred_on": row.occurred_on, "created_at": row.created_at, "confirmed_at": row.confirmed_at,
        "method": row.method,
        "reported_by": row.reported_by.person.display_name if row.reported_by.person_id else row.reported_by.username,
        "vote": family_vote.summary(row.approval_request),
        "can_confirm": row.status == R.Status.PENDING and other,
        "can_call_vote": row.status == R.Status.PENDING and me is not None and me.id != row.person_id,
        "can_withdraw": row.status == R.Status.PENDING and row.reported_by_id == account.id,
    }
