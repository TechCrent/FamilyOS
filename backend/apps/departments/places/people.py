"""Who is who in a request: the console, adults, owners, and who answers a deletion.

One person, one voice: the console and the family member who holds it are one person (`same_human`), so nobody gives
two answers, or answers their own request, by switching accounts."""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.platform.authz.authority import is_minor
from apps.platform.authz.services import has_active_membership

ALONE_DAYS = 7


def console_account():
    from apps.platform.identity.models import UserAccount

    return UserAccount.objects.filter(is_console_holder=True, is_active=True).order_by("created_at").first()


def same(a, b) -> bool:
    from apps.surfaces.console import same_human

    return same_human(a, b)


def human_id(account):
    from apps.surfaces.console import human_of

    h = human_of(account)
    return h.id if h is not None else None


def who(account) -> str:
    from apps.surfaces.console import name_of

    return (name_of(account) if account is not None else None) or getattr(account, "username", None) or "Someone"


def is_console(account) -> bool:
    from apps.surfaces.console import is_console_office

    return is_console_office(account)


def is_console_human(account) -> bool:
    """The console, or the family member who holds it: one person."""
    console = console_account()
    return bool(account is not None and console is not None and same(account, console))


def adult_ok(account, family_group) -> bool:
    """An active adult member with a family account. Never the console, a child, or someone outside the family."""
    person = getattr(account, "person", None)
    return bool(account is not None and account.is_active and getattr(account, "realm", "family") == "family"
                and not getattr(account, "is_console_holder", False) and person is not None
                and not person.is_deceased and not is_minor(person)
                and has_active_membership(person=person, family_group=family_group))


def is_member(account, family_group) -> bool:
    person = getattr(account, "person", None)
    return bool(account is not None and account.is_active and getattr(account, "realm", "family") == "family"
                and person is not None and has_active_membership(person=person, family_group=family_group))


def is_owner(actor, kind, record, family_group) -> bool:
    """The private owner, or a guardian of the child who owns it. Never the console."""
    from apps.departments.finance.services import is_guardian_of

    owner = kind.owner_person(record)
    person = getattr(actor, "person", None)
    if owner is None or person is None or is_console(actor):
        return False
    return owner.id == person.id or (is_minor(owner) and is_guardian_of(actor, owner, family_group))


def adults_of(family_group) -> list:
    from apps.platform.authz.audience import family_accounts

    return sorted((a for a in family_accounts(family_group) if adult_ok(a, family_group)), key=lambda a: who(a).lower())


@dataclass
class Plan:
    """Who answers a deletion (or a change to private), and whether it goes ahead by itself."""

    adults: list = field(default_factory=list)  # one of these is picked by the asker
    console: object = None  # must answer too (None: not needed)
    alone: str | None = None  # "after_7_days": nobody to ask
    approvers: list = field(default_factory=list)  # filled once an adult is chosen


def delete_plan(asker, family_group, *, chosen=None) -> Plan:
    """The console AND one other adult. Asked by the console or its holder: one other adult. No separate adult: the console
    alone. Only one adult and no console to ask: it goes ahead after 7 days."""
    console = console_account()
    console_asks = console is not None and same(asker, console)
    adults = [a for a in adults_of(family_group)
              if not same(a, asker) and not (console is not None and same(a, console))]
    plan = Plan(adults=adults)
    if console is not None and not console_asks:
        plan.console = console
    picked = next((a for a in adults if chosen is not None and a.id == chosen.id), None)
    if plan.console is not None:
        plan.approvers = [picked, plan.console] if picked is not None else ([] if adults else [plan.console])
        plan.approvers = [a for a in plan.approvers if a is not None]
    elif adults:
        plan.approvers = [picked] if picked is not None else []
    else:
        plan.alone = "after_7_days"
    return plan


def current_delete_approvers(pr) -> list:
    """Who should answer a deletion now: the console as before, and the adult first asked, or another if they left."""
    asker = pr.requester
    if asker is None:
        return []
    plan = delete_plan(asker, pr.family_group)
    first = (pr.details or {}).get("adult_id")
    adult = next((a for a in plan.adults if str(a.id) == str(first)), None) or (plan.adults[0] if plan.adults else None)
    out = []
    if adult is not None:
        out.append(adult)
    if plan.console is not None:
        out.append(plan.console)
    return out
