"""The console office as the family affairs manager (ADR 0003, surfaces.md §2 and §4).

The console account is its own non-family person. The office records its
steward: the real family member who holds it. Anything shown to the family
about a console action reads "Family affairs manager (<steward>)".
"""

from __future__ import annotations

ROLE_LABEL = "Family affairs manager"

# What the console may do in a family it manages, without being a member
# (surfaces.md §5). Managing structure and family-shared records only.
# Left out on purpose:
# - family decisions: approvals, handovers, delegations, instruments;
# - welfare;
# - sensitive contact details;
# - verifying people's personal education records.
# Those stay with family members, or need a private-record grant.
CONSOLE_MANAGER_CODES = frozenset({
    "d01.command.use",
    "d02.members.view",
    "d02.members.manage",
    "d02.archive.manage",
    "d02.genealogy.verify",
    "d03.family.manage",
    "d04.contacts.manage",
    "d04.identities.review",
    "d05.properties.view",
    "d05.property.administer",
    "d05.property.verify",
    "d06.business.administer",
    "d06.business.verify",
    "d07.entities.create",
    "d08.calendars.manage_collective",
    "d08.events.publish",
    "d09.tasks.view_collective",
    "d09.tasks.manage_collective",
    "d10.moderation.review",
    "d11.documents.view_collective",
    "d11.documents.manage_collective",
    "d11.records.manage",
    "d13.recovery.assist",
    "d13.applications.block",
    "d14.governance.administer",
    "d16.institutions.manage",
    "d16.programmes.manage",
    "d17.households.administer",
    "d18.directory.administer",
    "d18.catalogue.approve",
    "d18.providers.verify",
    "d19.analytics.administer",
})


def is_console_person(person) -> bool:
    """The person record of the active console account (never a family member)."""
    if person is None:
        return False
    try:
        account = person.account
    except Exception:  # no account for this person
        return False
    return is_console_office(account)


def manages_family(account, family_group) -> bool:
    """The console office manages every family on this installation."""
    return is_console_office(account) and family_group is not None and not getattr(family_group, "is_archived", False)


def is_console_office(account) -> bool:
    """The active console account. It can only ever be used from the console."""
    return bool(account is not None and getattr(account, "is_active", False) and getattr(account, "is_console_holder", False))


def steward_of(account):
    """The family member who holds the office this console account belongs to, or None."""
    if not getattr(account, "is_console_holder", False):
        return None
    from apps.platform.identity.models import ConsoleOffice

    office = ConsoleOffice.objects.select_related("steward").filter(holder=account).first()
    return office.steward if office else None


def actor_label(account) -> str | None:
    """How an actor is named to the family. Console actions name the role and the steward."""
    if account is None:
        return None
    if getattr(account, "is_console_holder", False):
        steward = steward_of(account)
        return f"{ROLE_LABEL} ({steward.display_name})" if steward else ROLE_LABEL
    return account.username


def human_of(account):
    """The real person behind an account: the steward for the console account, else the account's own person."""
    if account is None:
        return None
    steward = steward_of(account)
    return steward if steward is not None else getattr(account, "person", None)


def same_human(first, second) -> bool:
    """True when two accounts are the same real person, including the console account and its steward's family account."""
    if first is None or second is None:
        return False
    if first.id == second.id:
        return True
    a, b = human_of(first), human_of(second)
    return a is not None and b is not None and a.id == b.id


def audit_metadata(account) -> dict:
    """Extra audit fields when the console acts: the role and the person behind it."""
    if not getattr(account, "is_console_holder", False):
        return {}
    steward = steward_of(account)
    return {"acting_as": "family_affairs_manager", "steward_person_id": str(steward.id) if steward else None}


def name_of(account) -> str | None:
    """How a person is named in lists: the console as its role and steward, anyone else by name."""
    if account is None:
        return None
    if getattr(account, "is_console_holder", False):
        return actor_label(account)
    person = getattr(account, "person", None)
    return person.display_name if person is not None else account.username


def name_of_person(person) -> str | None:
    """The same for a Person (e.g. a record's owner), which may be the console's own person."""
    if person is None:
        return None
    if is_console_person(person):
        return actor_label(person.account)
    return person.display_name
