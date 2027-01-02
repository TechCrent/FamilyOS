"""Task changes made by the system on behalf of another department (households, for now): a finished piece of
household work closes its task, and work left behind by someone who has gone returns to the people who arrange it.
These are not user actions, so no one's permission is checked; each change is recorded as made by `actor`."""

from __future__ import annotations

from django.utils import timezone

from . import homes
from .models import Task
from .services import S, _record, _set_doers, doers

# Tasks still being worked on: a finished piece of work in another department closes these.
OPEN = {S.AWAITING_ASSIGNMENT, S.ASSIGNED, S.ACCEPTED, S.IN_PROGRESS, S.ON_HOLD, S.BLOCKED, S.REJECTED, S.UNDER_REVIEW}


def finish_task(task_id, actor, note="") -> bool:
    """The work was done somewhere else (bought, cleaned, read): complete the task. False when there was nothing to close."""
    task = Task.objects.filter(id=task_id).first() if task_id else None
    if task is None or task.status not in OPEN:
        return False
    old, now = task.status, timezone.now()
    if homes.is_home(task) and task.requires_verification and actor is not None:
        if not any(a.id == actor.id for a in homes.checkers(task)) and homes.checkers(task, claimant=actor):
            return _ask_to_check(task, actor, old, now, note)  # ticking it off at home never skips the check
    task.status = S.COMPLETED
    task.completion_claimed_by = task.completion_claimed_by or actor
    task.completion_claimed_at = task.completion_claimed_at or now
    task.completed_by, task.completed_at = actor, now
    task.save()
    _record(task, actor, "approve", {"status": [old, S.COMPLETED]}, note)
    return True


def _ask_to_check(task, actor, old, now, note) -> bool:
    from . import work

    if old == S.UNDER_REVIEW:
        return False
    task.status, task.completion_claimed_by, task.completion_claimed_at = S.UNDER_REVIEW, actor, now
    task.save()
    _record(task, actor, "submit", {"status": [old, S.UNDER_REVIEW]}, note)
    work.notify_reviewers(task, actor)
    return True


def take_off(task, account_ids, actor, reason="") -> bool:
    """These people no longer do this task. It stays for any others; with nobody left it waits for someone. True when nobody is left."""
    people = doers(task)
    task.participants.filter(account_id__in=account_ids).exclude(role="assignee").delete()
    left = [a for a in people if a.id not in account_ids]
    if len(left) == len(people):
        return False
    old = task.status
    task.assignee = left[0] if left else None
    if not left:
        task.assigned_by, task.assigned_at, task.status = None, None, S.AWAITING_ASSIGNMENT
        task.completion_claimed_by, task.completion_claimed_at = None, None
    task.save()
    _set_doers(task, left, actor)
    _record(task, actor, "unassigned", {"assignee": [", ".join(a.username for a in people), ", ".join(a.username for a in left) or None],
                                        "status": [old, task.status]}, reason)
    return not left


def release_task(task_id, actor, reason="") -> Task | None:
    """Take the task back from whoever had it: nobody is assigned and the people who arrange it can give it out again."""
    task = Task.objects.filter(id=task_id).first() if task_id else None
    if task is None or task.status not in OPEN or task.assignee_id is None:
        return None
    old_status, old_people = task.status, ", ".join(a.username for a in doers(task))
    task.assignee, task.assigned_by, task.assigned_at = None, None, None
    task.status = S.AWAITING_ASSIGNMENT
    task.save()
    _set_doers(task, [], actor)
    _record(task, actor, "unassigned", {"assignee": [old_people, None], "status": [old_status, task.status]}, reason)
    return task


def tell_publishers(task, proposer) -> None:
    """A family task was proposed: tell everyone who can publish it. The notice opens the task, where they publish or cancel it."""
    from apps.platform.authz.audience import accounts_with_permission

    from . import work
    from .services import PERM_MANAGE_COLLECTIVE

    who = accounts_with_permission(task.family_group, PERM_MANAGE_COLLECTIVE, exclude=[proposer])
    work._notify(who, task, f"A task is waiting to be published: {task.title}", proposer,
                 body=f"{work.shown_name(proposer)} suggested it. Open it to publish or cancel it.")
