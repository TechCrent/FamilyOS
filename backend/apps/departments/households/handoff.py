"""Household work that must not get lost: making a task for it, closing that task when the work is done, and giving
the work back when someone leaves a household or the family. Everything here is done by the system, not by a person
acting for themselves."""

from __future__ import annotations

from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Household, HouseholdMember, HouseholdRole

DIED = "Recorded as having died"  # the reason kept on a membership a death ended, so a corrected death can undo it


def organisers(household) -> list:
    """Who to tell when household work needs a person: coordinators, then household administrators and the console."""
    from apps.platform.authz.audience import accounts_with_permission

    from .operations import _coordinators
    from .services import PERM_ADMIN

    seen, out = set(), []
    for a in [*_coordinators(household), *accounts_with_permission(household.family_group, PERM_ADMIN)]:
        if a.id not in seen:
            seen.add(a.id)
            out.append(a)
    return out


def _tell_organisers(household, title, body="", *, skip=None):
    from .operations import _notify_detail

    _notify_detail([a for a in organisers(household) if skip is None or a.id != skip.id], household, title, body)


def make_task(account, household, assignee, title, description="", due=None, review=False, source=None, for_person=None):
    """The id of a new task for household work, or None. The task is made by `account`; if they can no longer make tasks
    here (they left the family, say), a coordinator makes it. If it can't be made at all, a coordinator is told, so the
    work isn't lost quietly. An archived household makes no tasks."""
    from apps.departments.tasks import homes
    from apps.departments.tasks.services import create_task

    if household.status == Household.Status.ARCHIVED:
        return None
    fg = household.family_group
    who = assignee if assignee is not None and homes.may_have(assignee, household) else None
    makers, seen = [], set()
    for a in [account, who, *organisers(household)]:
        if a is not None and a.id not in seen and has_active_membership(person=a.person, family_group=fg):
            seen.add(a.id)
            makers.append(a)
    for maker in makers:
        try:
            task = create_task(owner_type=homes.HOUSEHOLD, owner_object_id=str(household.id), by_system=True, for_person=for_person, account=maker, family_group=fg, title=title[:255], description=description, assignee=who, due_date=due,
                               requires_verification=review, originating_department="D17",
                               source_object_type=type(source).__name__ if source else "Household",
                               source_object_id=str(source.id) if source else str(household.id))
        except (ValidationPlatformError, PermissionDeniedError):
            continue
        if assignee is not None and who is None:
            _tell_organisers(household, f"Nobody can do this any more: {title}"[:255],
                             f"{household.name}: the person it was for is not in the household now. It is waiting for someone to take it.")
        return task.id
    _tell_organisers(household, f"A household task could not be made: {title}"[:255],
                     f"{household.name}: nobody who can make tasks was found. Please check the household's people and roles.")
    return None


def helper_left(household, helper, actor) -> None:
    """A household role ended. Someone who doesn't live there either has nothing more to do with its tasks."""
    from apps.departments.tasks import homes

    if homes.may_have(helper, household):
        return
    left = homes.leave(household, [helper], actor, "Their household role ended.")
    if left:
        from .operations import _notify_detail

        _notify_detail(organisers(household), household, "Household tasks nobody has now", ", ".join(left)[:500])


def roles_ran_out() -> dict:
    """Daily: a helper's role that had an end date gives its tasks back, like one that was taken away."""
    n = 0
    for role in HouseholdRole.objects.filter(revoked_at__isnull=True, expires_at__lte=timezone.now()).select_related("household", "account__person"):
        helper_left(role.household, role.account, None)
        n += 1
    return {"roles_ran_out": n}


def finish(task_id, actor, note="") -> None:
    """The work is done in the household (bought, cleaned, read): close its task too."""
    from apps.departments.tasks.system import finish_task

    finish_task(task_id, actor, note)


def _accounts_of(person) -> list:
    from apps.platform.identity.models import UserAccount

    return list(UserAccount.objects.filter(person=person))


def end_roles(household, person, reason, actor=None) -> int:
    """End every household role this person holds here. Returns how many ended."""
    now, n = timezone.now(), 0
    for role in HouseholdRole.objects.filter(household=household, account__in=_accounts_of(person), revoked_at__isnull=True):
        role.revoked_at, role.revoke_reason = now, reason[:500]
        role.save(update_fields=["revoked_at", "revoke_reason", "updated_at"])
        n += 1
    return n


def return_work(household, person, actor=None) -> list[str]:
    """Take back what this person was doing for the household: routines, cleaning, readings, shopping, meals and the
    tasks behind them. Returns short descriptions, for the note to the coordinators."""
    from apps.departments.tasks import homes
    from apps.departments.tasks.system import release_task

    from .models import CleaningOccurrence, MealPlan, Responsibility, RoutineOccurrence, ShoppingItem, UtilityAccount

    accounts, said = _accounts_of(person), []
    for r in Responsibility.objects.filter(household=household, for_member__person=person, active=True):
        r.for_member = None  # whoever passed it on keeps it, and is told
        r.save(update_fields=["for_member", "updated_at"])
        said.append(r.name)
    CleaningOccurrence.objects.filter(checklist__household=household, for_member__person=person,
                                      status=CleaningOccurrence.Status.PENDING).update(for_member=None)
    said += [t for t in homes.forget(household, person) if t not in said]
    if not accounts:
        return said
    for r in Responsibility.objects.filter(household=household, assignee__in=accounts):
        for occ in RoutineOccurrence.objects.filter(responsibility=r, status=RoutineOccurrence.Status.OPEN):
            release_task(occ.task_id, actor, "They left the household.")
        r.assignee = None
        r.save(update_fields=["assignee", "updated_at"])
        said.append(r.name)
    for occ in CleaningOccurrence.objects.filter(checklist__household=household, assignee__in=accounts,
                                                 status=CleaningOccurrence.Status.PENDING).select_related("checklist"):
        release_task(occ.task_id, actor, "They left the household.")
        occ.assignee = None
        occ.save(update_fields=["assignee", "updated_at"])
        said.append(occ.checklist.name)
    for u in UtilityAccount.objects.filter(household=household, assignee__in=accounts):
        release_task(u.task_id, actor, "They left the household.")
        u.assignee = None
        u.save(update_fields=["assignee", "updated_at"])
        said.append(f"{u.get_kind_display()} reading")
    for s in ShoppingItem.objects.filter(household=household, shopper__in=accounts, status=ShoppingItem.Status.APPROVED):
        release_task(s.task_id, actor, "They left the household.")
        s.shopper = None
        s.save(update_fields=["shopper", "updated_at"])
        said.append(f"Buy {s.name}")
    said += [t for t in homes.leave(household, accounts, actor, "They left the household.") if t not in said]
    MealPlan.objects.filter(household=household, cook__in=accounts, date__gte=timezone.localdate()).update(cook=None)
    return said


def member_left(household, person, reason, actor=None) -> None:
    """A person is no longer in this household: their roles end, their open work comes back and a coordinator hears."""
    ended = end_roles(household, person, reason, actor)
    work = return_work(household, person, actor)
    if work or ended:
        mine = _accounts_of(person)
        _tell_organisers(household, f"{person.display_name} is no longer in {household.name}"[:255],
                         ("Waiting for someone to take over: " + ", ".join(work[:8]) + ". ") if work else "",
                         skip=mine[0] if mine else None)


def person_left_family(family_group, person, reason="Left the family", actor=None) -> None:
    """The person left the family (or died): end them in every household here and end their household roles."""
    from .services import M

    rows = HouseholdMember.objects.filter(household__family_group=family_group, person=person,
                                          status__in=HouseholdMember.CURRENT | {M.PROPOSED, M.PENDING}).select_related("household")
    done = set()
    for m in rows:
        m.status, m.ended_on, m.end_reason = M.ENDED, timezone.localdate(), reason[:500]
        m.save()
        member_left(m.household, person, reason, actor)
        done.add(m.household_id)
    for role in HouseholdRole.objects.filter(household__family_group=family_group, account__in=_accounts_of(person),
                                             revoked_at__isnull=True).select_related("household"):
        if role.household_id not in done:
            member_left(role.household, person, reason, actor)


def death_corrected(family_group, person, actor=None) -> None:
    """The death was recorded by mistake: they live in their households again. Roles and work aren't given back by themselves;
    the people who arrange things are asked to."""
    for m in HouseholdMember.objects.filter(household__family_group=family_group, person=person, status=HouseholdMember.Status.ENDED,
                                            end_reason=DIED).select_related("household"):
        if HouseholdMember.objects.filter(household=m.household, person=person, status__in=HouseholdMember.CURRENT).exists():
            continue
        m.status, m.ended_on, m.end_reason = HouseholdMember.Status.ACTIVE, None, ""
        m.save(update_fields=["status", "ended_on", "end_reason", "updated_at"])
        _tell_organisers(m.household, f"{person.display_name} is back in {m.household.name}"[:255],
                         "Their death was recorded by mistake. Give back any role or work they had.")
