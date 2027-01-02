"""Household tasks: who may do what.

The right comes from living there, never from family-wide task permissions:
  - organisers (the household's coordinators, household administrators and the console) see, change and check all of them;
  - residents see all of them, make them, give them out and write on them, and change the ones they made;
  - staff and guests see only what they were given, even when they hold a household role: they may give a task back, not pass it on;
  - someone who moved out sees nothing any more. What they had goes back, and finished tasks stay with the household."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db.models import Q

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Task, TaskParticipant

HOUSEHOLD = Task.OwnerType.HOUSEHOLD
ORGANISER, RESIDENT, LIMITED = "organiser", "resident", "limited"
NO_CHECK = "Nobody else in the household could check it."


def is_home(task) -> bool:
    return task.owner_type == HOUSEHOLD


def find(family_group, household_id):
    from apps.departments.households.models import Household

    try:
        return Household.objects.filter(id=household_id, family_group=family_group).first()
    except (ValueError, TypeError, ValidationError):  # not an id at all
        return None


def of(task):
    return find(task.family_group, task.owner_object_id) if is_home(task) else None


def level(account, household) -> str | None:
    """What this person is in the household, for its tasks. None: nothing to do with it (any more)."""
    from apps.departments.households import services as hs
    from apps.departments.households.models import HouseholdMember

    if account is None or household is None:
        return None
    ctx = hs.Ctx(account, household.family_group)
    if not ctx.member:
        return None
    if ctx.admin or _console(account):
        return ORGANISER
    living = household.members.filter(person=account.person, status__in=HouseholdMember.CURRENT).first()
    if living is not None and living.occupancy in HouseholdMember.LIMITED:
        return LIMITED
    roles = list(hs.active_roles(household, account))
    if any(r.role == "coordinator" or "organise_activities" in (r.powers or []) for r in roles):
        return ORGANISER
    if living is not None:
        return RESIDENT
    return LIMITED if roles else None  # helps the household without living there: only what they are given


def _console(account) -> bool:
    from apps.surfaces.console import is_console_office

    return is_console_office(account)


def _same(a, b) -> bool:
    from apps.surfaces.console import same_human

    return a is not None and b is not None and same_human(a, b)


def _adult(account) -> bool:
    from apps.platform.authz.authority import is_minor

    return not is_minor(account.person)


# --- looking and changing -------------------------------------------------------------------------------------------------


def given(task, account) -> bool:
    """They do it, or were added to it."""
    from .services import is_doer

    return is_doer(task, account) or any(p.account_id == account.id and p.response != "declined" for p in task.participants.all())


def may_view(ctx, task) -> bool:
    lvl = ctx.home(task.owner_object_id)
    if lvl is None:
        return False
    if task.status == Task.Status.DRAFT:
        return may_manage(ctx, task)
    return lvl in (ORGANISER, RESIDENT) or given(task, ctx.account)


def may_manage(ctx, task) -> bool:
    lvl = ctx.home(task.owner_object_id)
    # One the household's own lists made (a routine, shopping, cleaning) belongs to nobody in particular.
    return lvl == ORGANISER or (lvl == RESIDENT and task.created_by_id == ctx.account.id and not task.source_object_type)


def may_take(ctx, task) -> bool:
    """A task nobody has yet: whoever lives there can take it."""
    return (is_home(task) and task.assignee_id is None and task.status == Task.Status.AWAITING_ASSIGNMENT
            and ctx.home(task.owner_object_id) in (ORGANISER, RESIDENT) and not _console(ctx.account))


def may_create(ctx, household_id):
    """The household, or a refusal in words."""
    household = find(ctx.family_group, household_id)
    lvl = ctx.home(household_id) if household is not None else None
    if lvl is None:
        raise ValidationPlatformError("Household not found.")
    if lvl == LIMITED:
        raise PermissionDeniedError("Only people who live there can add household tasks.")
    if household.status == "archived":
        raise ValidationPlatformError("This household is closed, so it can't have new tasks.")
    return household


def may_have(account, household) -> bool:
    """Only someone who lives or works there can be given its tasks. Never the console."""
    from apps.departments.households import services as hs
    from apps.departments.households.models import HouseholdMember

    if account is None or household is None or _console(account) or not hs.Ctx(account, household.family_group).member:
        return False
    return (household.members.filter(person=account.person, status__in=HouseholdMember.CURRENT).exists()
            or hs.active_roles(household, account).exists())


def check_people(people, household) -> None:
    for a in people:
        if not may_have(a, household):
            raise ValidationPlatformError("Choose someone who lives or works in this household.")


# --- checking someone's work --------------------------------------------------------------------------------------------------


def _living_accounts(household) -> list:
    from apps.departments.households.models import HouseholdMember
    from apps.platform.identity.models import UserAccount

    people = household.members.filter(status__in=HouseholdMember.CURRENT).exclude(occupancy__in=HouseholdMember.LIMITED).values("person_id")
    return list(UserAccount.objects.filter(person_id__in=people, is_active=True).select_related("person"))


def checkers(task, claimant=None) -> list:
    """Who may check this work: someone chosen for it; failing that another organiser, then another adult who lives there, then the
    console. Never whoever did it, and never a child. Empty: nobody can."""
    from apps.departments.households.handoff import organisers
    from apps.departments.places.people import console_account

    from .services import doers

    household = of(task)
    if household is None:
        return []
    did = [*doers(task), claimant or task.completion_claimed_by]

    def clear(a) -> bool:
        return a is not None and a.is_active and _adult(a) and level(a, household) is not None and not any(_same(a, d) for d in did)

    chosen = [p.account for p in task.participants.select_related("account__person").filter(
        role=TaskParticipant.Role.REVIEWER).exclude(response="declined")]
    console = console_account()
    tiers = (chosen, [a for a in organisers(household) if level(a, household) == ORGANISER and not _console(a)],
             _living_accounts(household), [console] if console is not None else [])
    for tier in tiers:
        able = [a for a in tier if clear(a)]
        if able:
            return able
    return []


def may_check(ctx, task) -> bool:
    if any(a.id == ctx.account.id for a in checkers(task)):
        return True
    # The console looks after every household's tasks, whoever else could answer; the same person never checks their own.
    from .services import doers

    return _console(ctx.account) and not any(_same(ctx.account, a) for a in [*doers(task), task.completion_claimed_by])


# --- the household's tasks as a list ---------------------------------------------------------------------------------------------


def list_filter(ctx) -> Q:
    """Every task of the households where this person sees them all. (What they were given is found like any other task.)"""
    from apps.departments.households.models import Household

    ids = [str(h.id) for h in Household.objects.filter(family_group=ctx.family_group) if ctx.home(h.id, h) in (ORGANISER, RESIDENT)]
    return Q(owner_type=HOUSEHOLD, owner_object_id__in=ids)


def not_theirs(account, family_group) -> Q:
    """The tasks of households this person has nothing to do with any more. Work they did there still carries their name."""
    from .services import _Context, done_by

    ctx = _Context(account, family_group)
    ids = Task.objects.filter(done_by(account), family_group=family_group, owner_type=HOUSEHOLD).values_list("owner_object_id", flat=True)
    return Q(owner_type=HOUSEHOLD, owner_object_id__in=[i for i in set(ids) if ctx.home(i) is None])


def own(ctx, task) -> bool:
    """For a personal calendar: what they do or were added to, not all that goes on at home."""
    return may_view(ctx, task) and given(task, ctx.account)


def for_member(household, member_id):
    """(account or None, person or None) for a household member a task is for. Someone who can't open the family app has no account
    here, so the task goes to an organiser and says who it is for."""
    from apps.departments.households.models import HouseholdMember

    try:
        member = household.members.filter(id=member_id, status__in=HouseholdMember.CURRENT).select_related("person").first()
    except (ValueError, TypeError, ValidationError):
        member = None
    if member is None:
        raise ValidationPlatformError("Choose someone in this household.")
    account = account_of(member.person, household)
    return (account, None) if account is not None else (None, member.person)


def account_of(person, household):
    from apps.platform.identity.models import UserAccount

    return next((a for a in UserAccount.objects.filter(person=person, is_active=True).select_related("person") if may_have(a, household)), None)


def organiser_for(household, account=None):
    """Who keeps a task for someone who can't open the app: whoever makes it if they organise, else the first organiser."""
    from apps.departments.households.handoff import organisers

    able = [a for a in [account, *organisers(household)] if a is not None and level(a, household) == ORGANISER and may_have(a, household)]
    return able[0] if able else (account if account is not None and may_have(account, household) else None)


def tidy(task, actor) -> None:
    """A finished task was opened again: whoever has moved out since is not on it any more."""
    from .services import doers
    from .system import OPEN, take_off

    household = of(task)
    if household is None or task.status not in OPEN:
        return
    on = [*doers(task), *(p.account for p in task.participants.select_related("account__person"))]
    gone = {a.id for a in on if not may_have(a, household)}
    if gone:
        take_off(task, gone, actor, "They left the household.")


def still_there(task, account) -> bool:
    """Whether to tell them anything about this task."""
    return not is_home(task) or level(account, of(task)) is not None


def told_of(task) -> set[str]:
    """The person ids who hear that it changed: whoever lives there, and staff only when it is theirs."""
    household = of(task)
    if household is None:
        return set()
    from .services import doers

    on = {str(a.person_id) for a in doers(task) if still_there(task, a)}
    return on | {str(a.person_id) for a in _living_accounts(household)}


def forget(household, person) -> list[str]:
    """Nobody passes a task on to someone who moved out, now or when it repeats. Whoever keeps it still has it. Returns the titles."""
    from .models import TaskSeries
    from .system import OPEN

    tasks = Task.objects.filter(owner_type=HOUSEHOLD, owner_object_id=str(household.id), for_person=person, status__in=OPEN)
    titles = list(tasks.values_list("title", flat=True))
    tasks.update(for_person=None)
    for series in TaskSeries.objects.filter(family_group=household.family_group, template__for_person_id=str(person.id)):
        if series.template.get("owner_object_id") == str(household.id):
            series.template = {**series.template, "for_person_id": None}
            series.save(update_fields=["template", "updated_at"])
    return titles


def leave(household, accounts, actor, reason) -> list[str]:
    """These accounts belong to someone who moved out: take them off every open household task. Returns the titles nobody
    has now. Work they said is done is still checked."""
    from .system import OPEN, take_off

    ids = {a.id for a in accounts}
    q = Q(assignee_id__in=ids) | Q(id__in=TaskParticipant.objects.filter(account_id__in=ids).values("task_id"))
    left = []
    for task in Task.objects.filter(q, owner_type=HOUSEHOLD, owner_object_id=str(household.id), status__in=OPEN - {Task.Status.UNDER_REVIEW}):
        if take_off(task, ids, actor, reason):
            left.append(task.title)
    return left


def prepare(*, account, family_group, household_id, member_id, people) -> tuple[list, object]:
    """Making a task for a household member, who may not be able to open the app: (who has it, who it is for or None)."""
    from .services import _Context

    household = may_create(_Context(account, family_group), household_id)
    named, person = for_member(household, member_id)
    if named is not None:
        return [named], None
    keeper = organiser_for(household, account)
    people = people or ([keeper] if keeper is not None else [])
    if not people:
        raise ValidationPlatformError("Choose who will pass it on to them.")
    return people, person


def choices(account, family_group) -> list[dict]:
    """The households this person can make tasks for, and who in each can be given one."""
    from apps.departments.households.models import Household, HouseholdMember
    from apps.platform.identity.models import UserAccount

    from .services import _Context

    ctx, out = _Context(account, family_group), []
    for h in Household.objects.filter(family_group=family_group).exclude(status="archived").order_by("name"):
        if ctx.home(h.id, h) not in (ORGANISER, RESIDENT):
            continue
        people, seen = [], set()
        for m in h.members.filter(status__in=HouseholdMember.CURRENT).select_related("person"):
            a = account_of(m.person, h)
            seen.add(m.person_id)
            people.append({"member_id": str(m.id), "username": a.username if a else None, "name": m.person.display_name,
                           "staff": m.occupancy in HouseholdMember.STAFF, "can_open": a is not None})
        helpers = UserAccount.objects.filter(household_roles__household=h, household_roles__revoked_at__isnull=True, is_active=True)
        for a in helpers.exclude(person_id__in=seen).select_related("person").distinct():
            if may_have(a, h):
                people.append({"member_id": None, "username": a.username, "name": a.person.display_name, "staff": False, "can_open": True})
        out.append({"id": str(h.id), "name": h.name, "people": people})
    return out
