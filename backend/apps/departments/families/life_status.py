"""Recording a death or an incapacity.

- Never one person's word. Someone reports it; it takes effect once a second family
  member (a different person) confirms it, or once a family vote passes. The person
  it is about sits the vote out.
- A mistake is corrected the same way. The person themselves can correct it at once
  (signing in and saying "I'm alive" or "I'm well again" is proof enough).
- Long-dead ancestors added to the tree are genealogy, not this: they wait for review,
  and a second person (never the one who added them) approves them as deceased.

- When the only other adult reports a death, nobody is left to confirm it. They may confirm it themselves after 72 hours, with proof the
  console has accepted, and only if the person's own account hasn't been used since. The person is told at once.

When the person is the console's steward, a confirmed death or incapacity ends their
time in office, and the next successor in line is told (§10).
"""

from __future__ import annotations

import datetime

from django.db import transaction
from django.db.models import Q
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
SOLE_ADULT_WAIT = datetime.timedelta(hours=72)  # when the only other adult reported a death, they confirm it after this long
LEFT_LATELY = datetime.timedelta(days=30)  # an adult taken out of the family this recently still counts as someone who could confirm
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
    if yourself and kind == R.Kind.ALIVE and not person.is_deceased:
        stopped = _stop_wrong_report(account, family_group, person)
        if stopped is not None:
            return stopped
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
    if is_sole_adult_case(row):
        row.alone_from_start = True
        row.save(update_fields=["alone_from_start", "updated_at"])
        _tell_console(row, f"Nobody else can confirm: {person.display_name} {row.get_kind_display().lower()}",
                      "The person who reported it is the only other adult. They can confirm it after 72 hours, with proof attached.")
        # Nobody else stands between a mistake and a locked account, so the person themselves is told.
        _tell(_accounts_of(person), row, "Someone reported that you have died",
              "If this is wrong, open your page in the family tree and press I'm alive. Using the app also stops it.")
    return row


def _stop_wrong_report(account, family_group, person) -> LifeStatusReport | None:
    """Reported dead by mistake, and signed in: the person's own word ends the report at once. Nothing was recorded, so nothing is undone."""
    waiting = list(R.objects.select_for_update().filter(person=person, kind=R.Kind.DECEASED, status__in=[R.Status.PENDING, R.Status.VOTE]))
    if not waiting:
        return None
    for old in waiting:
        old.status = R.Status.WITHDRAWN
        old.save(update_fields=["status", "updated_at"])
    row = R.objects.create(family_group=family_group, person=person, kind=R.Kind.ALIVE, details="Corrected by the person themselves.",
                           reported_by=account, status=R.Status.CONFIRMED, method="self", confirmed_by=account, confirmed_at=timezone.now())
    _log(account, row, "stopped", f"{person.display_name} stopped a mistaken report")
    _tell([a for a in {o.reported_by_id: o.reported_by for o in waiting}.values() if a.id != account.id], row,
          f"{person.display_name} says they are alive", "Your report was stopped.")
    return row


# --- the only other adult --------------------------------------------------------------------------------


def is_sole_adult_case(row) -> bool:
    """A death reported when nobody else could confirm it: no other adult with an account in any of the person's families, besides the
    reporter and the person reported (people counted once, so the console and its steward are one). Someone suspended, whose account is
    switched off, or who was taken out of the family lately still counts: nobody can make themselves the only one left."""
    if row.kind != R.Kind.DECEASED:
        return False
    reporter = _human(row.reported_by)
    return not (_other_adults(row) - {reporter.id if reporter else None})


def _other_adults(row) -> set:
    from apps.platform.identity.models import Person, UserAccount

    families = {row.family_group_id, *FamilyMembership.objects.filter(person_id=row.person_id).values_list("family_group_id", flat=True)}
    lately = Q(status__in=[MS.INACTIVE, MS.ARCHIVED], updated_at__gt=timezone.now() - LEFT_LATELY)
    members = FamilyMembership.objects.filter(Q(status__in=[MS.ACTIVE, MS.SUSPENDED]) | lately, family_group_id__in=families)
    with_account = UserAccount.objects.filter(realm="family", is_console_holder=False).values("person_id")
    people = Person.objects.filter(id__in=members.values("person_id"), is_deceased=False).filter(id__in=with_account).exclude(id=row.person_id)
    return {p.id for p in people if not _is_child(p)}


def _accounts_of(person) -> list:
    from apps.platform.identity.models import UserAccount

    return list(UserAccount.objects.filter(person=person, is_active=True, realm="family"))


def _used_since(row) -> bool:
    """The person reported has used their own account since, or the console they hold: they are alive, whatever the report says."""
    from apps.platform.authn.models import AuthSession
    from apps.platform.identity.models import ConsoleOffice

    theirs = Q(account__person_id=row.person_id) | Q(account__in=ConsoleOffice.objects.filter(steward_id=row.person_id).values("holder"))
    return AuthSession.objects.filter(theirs, last_activity_at__gt=row.created_at).exists()


def alone_after(row):
    return row.created_at + SOLE_ADULT_WAIT


def _may_confirm_alone(account, row) -> bool:
    me, reporter = _human(account), _human(row.reported_by)
    return bool(me is not None and reporter is not None and me.id == reporter.id and row.status == R.Status.PENDING
                and row.alone_from_start and is_sole_adult_case(row) and not _is_child(me))


def proof_needs_check(row) -> bool:
    """The console checks the proof, unless nobody else could: there is no console, or whoever holds it is the person reported or the one
    who reported it. Then the wait, the proof and the notice to the person are what is left, or a death could never be recorded."""
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import steward_of

    reporter = _human(row.reported_by)
    sides = {row.person_id, reporter.id if reporter else None}
    consoles = UserAccount.objects.filter(is_console_holder=True, is_active=True)
    return any((steward := steward_of(a)) is None or steward.id not in sides for a in consoles)


def proof_id(row) -> str | None:
    """The very file, so a new version of the same document is another proof."""
    from apps.departments.documents.models import Document

    found = Document.objects.filter(id=row.proof_document_id).values_list("file_id", flat=True).first() if row.proof_document_id else None
    return str(found) if found else None


def may_check_proof(account, row) -> bool:
    from apps.surfaces.console import is_console_office

    return bool(is_console_office(account) and row.status == R.Status.PENDING and row.proof_document_id
                and is_sole_adult_case(row) and proof_needs_check(row))


@transaction.atomic
def proof_file(*, account, row: LifeStatusReport):
    """The proof itself, for the console alone. It opens no other document of the person who sent it."""
    from apps.departments.documents.models import Document

    if not may_check_proof(account, row):
        raise PermissionDeniedError("Not found.")
    doc = Document.objects.select_related("file").filter(id=row.proof_document_id, family_group=row.family_group).first()
    if doc is None or doc.file is None:
        raise ValidationPlatformError("The proof is no longer there. Ask for it to be attached again.")
    _log(account, row, "proof_opened", f"Proof opened for {row.person.display_name}")
    return doc.file


@transaction.atomic
def check_proof(*, account, row: LifeStatusReport, accept: bool, seen="", reason="") -> LifeStatusReport:
    """The console accepts the proof, or says what is wrong with it. `seen`: the file that was looked at, as it may be replaced meanwhile."""
    row = R.objects.select_for_update().get(id=row.id)
    if not may_check_proof(account, row):
        raise PermissionDeniedError("There is no proof here for you to check.")
    if proof_id(row) is None or proof_id(row) != str(seen or ""):
        raise ValidationPlatformError("The proof was replaced. Open the new one first.")
    if _accepted(row):
        raise ValidationPlatformError("This proof was already accepted.")
    reason = (reason or "").strip()
    if not accept and not reason:
        raise ValidationPlatformError("Say what is wrong with the proof.")
    row.proof_accepted_at, row.proof_accepted_file = (timezone.now(), proof_id(row)) if accept else (None, None)
    row.proof_refusal, row.proof_checked_by = "" if accept else reason[:500], account
    row.save(update_fields=["proof_accepted_at", "proof_accepted_file", "proof_refusal", "proof_checked_by", "updated_at"])
    _log(account, row, "proof_accepted" if accept else "proof_refused",
         f"Proof {'accepted' if accept else 'not accepted'} for {row.person.display_name}", None if accept else {"reason": reason})
    _tell([row.reported_by], row, f"The proof was {'accepted' if accept else 'not accepted'}: {row.person.display_name}",
          f"You can confirm it from {timezone.localtime(alone_after(row)):%d %b %Y, %H:%M}." if accept else f"{reason}\nAttach another one.")
    return row


def _accepted(row) -> bool:
    """Accepted, and still the same file: a document given a new version afterwards is another proof."""
    return bool(row.proof_accepted_at and row.proof_accepted_file and str(row.proof_accepted_file) == proof_id(row))


@transaction.atomic
def attach_proof(*, account, row: LifeStatusReport, upload, title="") -> LifeStatusReport:
    """The only other adult attaches proof (a death certificate, a letter) before confirming alone."""
    from apps.departments.documents.models import Document
    from apps.departments.documents.services import upload_document

    row = R.objects.select_for_update().get(id=row.id)
    if row.reported_by_id != account.id or not _may_confirm_alone(account, row):
        raise PermissionDeniedError("Only the person who reported it, when nobody else could confirm it, adds proof.")
    doc = upload_document(account=account, family_group=row.family_group, upload=upload, owner_type=Document.OwnerType.PERSONAL,
                          owner_person=account.person, title=(title or f"Proof: {row.person.display_name} {row.get_kind_display().lower()}")[:255],
                          classification=Document.Classification.RESTRICTED, allow_duplicate=True)
    row.proof_document_id, row.proof_accepted_at, row.proof_accepted_file, row.proof_checked_by, row.proof_refusal = doc.id, None, None, None, ""
    row.save(update_fields=["proof_document_id", "proof_accepted_at", "proof_accepted_file", "proof_checked_by", "proof_refusal", "updated_at"])
    _log(account, row, "proof_attached", f"Proof attached for {row.person.display_name}")
    if proof_needs_check(row):
        _tell_console(row, f"Check the proof: {row.person.display_name}", "Nobody else can confirm this death. Open the proof and accept it, or say what is wrong.")
    return row


def _tell_console(row, title, body=""):
    from apps.platform.identity.models import UserAccount

    _tell(UserAccount.objects.filter(is_console_holder=True, is_active=True), row, title, body)


def _confirm_alone(account, row) -> LifeStatusReport:
    if timezone.now() < alone_after(row):
        raise ValidationPlatformError("You are the only other adult, so you can confirm this after 72 hours. It can be confirmed from "
                                      f"{timezone.localtime(alone_after(row)):%d %b %Y, %H:%M}.")
    if _used_since(row):
        raise ValidationPlatformError(f"{row.person.display_name}'s account has been used since you reported this, so you can't confirm it "
                                      "alone. Withdraw the report if it was a mistake.")
    if proof_id(row) is None:
        raise ValidationPlatformError("Attach a document as proof first, such as a death certificate.")
    if proof_needs_check(row) and not _accepted(row):
        raise ValidationPlatformError("The console has to accept the proof first.")
    accepted = _accepted(row)
    row.proof_accepted_file = proof_id(row)  # the very file it was confirmed with
    _apply(row, account, "sole_adult")
    _tell_console(row, f"Death confirmed by the only other adult: {row.person.display_name}",
                  f"No one else could confirm it. They waited 72 hours{', and the proof was accepted' if accepted else ' and attached proof'}.")
    return row


@transaction.atomic
def confirm(*, account, row: LifeStatusReport) -> LifeStatusReport:
    row = R.objects.select_for_update().get(id=row.id)
    if row.status != R.Status.PENDING:
        raise ValidationPlatformError("This report isn't waiting for confirmation.")
    if not _member_of(account, row.family_group):
        raise PermissionDeniedError("Only family members can confirm this.")
    if _may_confirm_alone(account, row):
        return _confirm_alone(account, row)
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
    if is_sole_adult_case(row):  # nobody would be left to vote, or only the person who reported it
        raise ValidationPlatformError("There is nobody else to vote. " + (
            "It can be confirmed after 72 hours, with proof." if row.alone_from_start else AGAIN))
    approval = family_vote.open_vote(
        family_group=row.family_group, department="D02", code="life_status", name="Confirming a death or incapacity",
        title=f"{row.person.display_name} {row.get_kind_display().lower()}?", summary=row.details, requester=account,
        source_type="LifeStatusReport", source_id=row.id, exclude_person_ids=[row.person_id],
    )
    row.status, row.approval_request = R.Status.VOTE, approval
    row.save(update_fields=["status", "approval_request", "updated_at"])
    _log(account, row, "vote_called", f"Family vote called: {row.person.display_name} {row.get_kind_display().lower()}")
    return row


@transaction.atomic
def withdraw(*, account, row: LifeStatusReport) -> LifeStatusReport:
    row = R.objects.select_for_update().get(id=row.id)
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
    rows = R.objects.filter(family_group=family_group).select_related("person", "reported_by__person", "approval_request")
    if _member_of(account, family_group):
        return rows
    me = _human(account)
    return rows.filter(person=me) if me is not None else rows.none()  # anyone may see, and stop, a report about themselves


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
        "can_call_vote": row.status == R.Status.PENDING and me is not None and me.id != row.person_id and not is_sole_adult_case(row),
        "can_withdraw": row.status == R.Status.PENDING and row.reported_by_id == account.id,
        **_alone(row, account),
    }


AGAIN = "Withdraw the report and make it again, to confirm it yourself after 72 hours."


def _alone(row, account) -> dict:
    """What the only other adult may do alone, and what the console still has to look at; the server decides, the screen shows it."""
    if not _may_confirm_alone(account, row):
        checks = may_check_proof(account, row) and not _accepted(row) and not row.proof_refusal
        again = row.status == R.Status.PENDING and row.reported_by_id == account.id and not row.alone_from_start and is_sole_adult_case(row)
        return {"sole_adult": False, "report_again": again, "can_check_proof": checks, "proof_id": proof_id(row) if checks else None}
    waits = proof_needs_check(row) and not _accepted(row)
    attached, ready = proof_id(row) is not None, timezone.now() >= alone_after(row)
    return {"sole_adult": True, "confirm_alone_after": alone_after(row), "proof_attached": attached, "proof_needs_check": proof_needs_check(row),
            "proof_waits": attached and waits and not row.proof_refusal, "proof_refusal": row.proof_refusal,
            "can_confirm_alone": ready and attached and not waits and not _used_since(row)}
