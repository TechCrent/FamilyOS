"""Someone added to the tree by one person waits for a second to confirm them.

- Everyone in the family sees them at once, with a green dot, and is told in the app: they can confirm them or
  send a correction. The person added may confirm themselves once they have an account.
- Whoever added them can't also confirm them, from the console or their own account.
- If they were still waiting to join (added by a plain member, or recorded as deceased), confirming lets them in.
  Recording a death still needs an adult.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .life_status import _family_accounts, _human, _is_child, _member_of
from .models import FamilyMembership

MS = FamilyMembership.MembershipStatus


def waiting(fg):
    return FamilyMembership.objects.filter(family_group=fg, is_archived=False, needs_confirmation=True).exclude(
        status=MS.ARCHIVED).select_related("person", "requested_by__person")


def adder_name(membership) -> str:
    by = membership.requested_by
    return "Someone" if by is None else by.person.display_name if by.person_id else by.username


def why_not(account, membership) -> str:
    """Why this account can't confirm this person, or "" if it can."""
    if not membership.needs_confirmation or membership.is_archived or membership.status == MS.ARCHIVED:
        return "This person isn't waiting to be confirmed."
    if not _member_of(account, membership.family_group):
        return "Only family members can confirm this."
    me, adder = _human(account), _human(membership.requested_by) if membership.requested_by_id else None
    if me is None or account.id == membership.requested_by_id or (adder is not None and me.id == adder.id):
        return "Someone other than the person who added them has to confirm it."
    if membership.person.is_deceased and _is_child(me):
        return "An adult in the family has to confirm this."
    return ""


@transaction.atomic
def confirm(*, account, membership) -> FamilyMembership:
    from . import services as s

    membership = FamilyMembership.objects.select_for_update().get(id=membership.id)
    refused = why_not(account, membership)
    if refused:
        raise (PermissionDeniedError if membership.needs_confirmation else ValidationPlatformError)(refused)
    if membership.status == MS.PENDING:
        membership = s.move_membership(account=account, fg=membership.family_group, membership=membership, status=MS.ACTIVE)
    mark_confirmed(account, membership)
    return membership


def mark_confirmed(account, membership) -> None:
    """Take the dot away. Quietly does nothing if this account may not be the second person."""
    from . import services as s

    if why_not(account, membership):
        return
    membership.needs_confirmation, membership.confirmed_by, membership.confirmed_at = False, account, timezone.now()
    membership.save(update_fields=["needs_confirmation", "confirmed_by", "confirmed_at", "updated_at"])
    s._event(membership, account, "confirmed", to_status=membership.status)
    s._audit(account, membership.family_group, "membership.confirmed", f"{membership.person.display_name} confirmed",
             "FamilyMembership", membership.id)
    _stop_asking(membership)


def _stop_asking(membership) -> None:
    """Nobody is still asked about someone already confirmed."""
    from apps.platform.notifications.models import Notification

    Notification.objects.filter(family_group=membership.family_group, source_object_type="Person",
                                source_object_id=str(membership.person_id), metadata__ask="confirm_person",
                                read_at__isnull=True).update(read_at=timezone.now(), status=Notification.Status.READ)


def _notify(account, fg, title, body, person_id=""):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D02", family_group=fg, title=title[:255], body=body,
                        locked_preview="Family records update", source_object_type="Person" if person_id else "FamilyTree",
                        source_object_id=str(person_id or fg.id), tag=Notification.Tag.FAMILY, metadata={"ask": "confirm_person"})


def ask_family(membership, *, skip=()) -> set:
    """Tell everyone. Whoever can confirm this person is asked to; anyone else just hears about it, such as the person
    who added them from the console, on their own phone. Returns the account ids told."""
    from .news import by, tell_family

    told = set()
    name = membership.person.display_name
    for account in _family_accounts(membership.family_group):
        if account.id in skip or why_not(account, membership):
            continue
        _notify(account, membership.family_group, f"{name} was added to the family tree",
                f"Added by {adder_name(membership)}. Open to approve or correct it.", membership.person_id)
        told.add(account.id)
    return told | tell_family(membership.family_group, membership.requested_by, f"{name} was added to the family tree",
                              f"Added by {by(membership.requested_by)}.", source_type="Person",
                              source_id=membership.person_id, preview="Family records update", skip={*skip, *told},
                              # Children aren't told of a death this way: an adult tells them.
                              only_if=(lambda a: not _is_child(a.person)) if membership.person.is_deceased else None)


def ask_family_about_many(fg, added_by, count: int) -> None:
    """An import adds many people at once: one notice, not one each."""
    if not count:
        return
    from .news import by, tell_family

    who, told = by(added_by), set()
    mine = _human(added_by)
    for account in _family_accounts(fg, exclude_person_ids=[mine.id if mine else None]):
        _notify(account, fg, f"{count} {'person was' if count == 1 else 'people were'} added to the family tree",
                f"Added by {who}. Open to approve or correct them.")
        told.add(account.id)
    tell_family(fg, added_by, f"{count} {'person was' if count == 1 else 'people were'} added to the family tree",
                f"Added by {by(added_by)}.", source_type="FamilyTree", source_id=fg.id, preview="Family records update", skip=told)


def welcome(account, fg) -> None:
    """Someone new to the app hears about everyone still waiting, themselves included."""
    count = sum(1 for m in waiting(fg) if not why_not(account, m))
    if count:
        _notify(account, fg, f"{count} {'person' if count == 1 else 'people'} on the family tree to confirm",
                "Open to approve or correct them.")


def payload(account, membership) -> dict:
    return {"membership_id": str(membership.id), "person_id": str(membership.person_id), "name": membership.person.display_name,
            "added_by": adder_name(membership), "is_deceased": membership.person.is_deceased,
            "can_confirm": not why_not(account, membership)}
