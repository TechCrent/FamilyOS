"""What may be done to a task from each state, and doing it."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import homes
from .models import Task
from .services import (
    ASSIGNABLE, CANCELLABLE, OPEN_FOR_EDIT, S, _Context, _activity, _concerns, _is_manager, _notify_assignee, _record,
    _set_doers, doers, is_doer,
)

# ---- lifecycle ---------------------------------------------------------------------

# action: (allowed from, who: "assignee" | "manager" | "assignee_or_manager", reason required)
ACTIONS = {
    "propose": ({S.DRAFT}, "manager", False),
    "publish": ({S.DRAFT, S.PROPOSED}, "owner_manager", False),
    "accept": ({S.ASSIGNED}, "assignee", False),
    "decline": ({S.ASSIGNED}, "assignee", True),
    "start": ({S.ASSIGNED, S.ACCEPTED, S.ON_HOLD, S.BLOCKED, S.REJECTED}, "assignee", False),
    "hold": ({S.ACCEPTED, S.IN_PROGRESS, S.BLOCKED}, "assignee_or_manager", False),
    "block": ({S.ACCEPTED, S.IN_PROGRESS, S.ON_HOLD}, "assignee_or_manager", True),
    "submit": ({S.ACCEPTED, S.IN_PROGRESS}, "assignee", False),
    "approve": ({S.UNDER_REVIEW}, "owner_manager", False),
    "reject": ({S.UNDER_REVIEW}, "owner_manager", True),
    "verify": ({S.COMPLETED}, "owner_manager", False),
    "reopen": ({S.COMPLETED, S.VERIFIED}, "owner_manager", True),
    "cancel": (CANCELLABLE, "manager", None),
    "archive": ({S.COMPLETED, S.VERIFIED, S.CANCELLED}, "owner_manager", False),
    "restore": ({S.ARCHIVED}, "owner_manager", False),
}


# Someone given household work may give it back at any time before it is done.
GIVE_BACK = {S.ASSIGNED, S.ACCEPTED, S.IN_PROGRESS, S.ON_HOLD, S.BLOCKED, S.REJECTED}
CHECKING = ("approve", "reject", "verify")


def _from(task, action) -> set:
    return GIVE_BACK if action == "decline" and homes.is_home(task) else ACTIONS[action][0]


def _may(ctx: _Context, task: Task, action: str) -> bool:
    """Whether this person holds the power for an action, whatever the task's status."""
    who = ACTIONS[action][1]
    account = ctx.account
    if homes.is_home(task) and (ctx.home(task.owner_object_id) is None or action in CHECKING):
        return ctx.home(task.owner_object_id) is not None and homes.may_check(ctx, task)
    is_assignee = is_doer(task, account)
    if who == "assignee":
        ok = is_assignee
    elif who == "owner_manager":
        ok = _is_manager(ctx, task, include_proposer=False)
    elif who == "manager":
        ok = _is_manager(ctx, task)
    else:
        ok = is_assignee or _is_manager(ctx, task, include_proposer=False)
    if not ok and action in ("approve", "reject"):
        from .work import designated

        ok = designated(task, account, "reviewer")
    if not ok and action == "verify":
        from .work import designated

        ok = designated(task, account, "verifier")
    return ok


def allowed_actions(*, account, task) -> dict:
    """What this person may do to the task now: the apps show exactly these, the server still decides."""
    ctx = _Context(account, task.family_group)
    out = {}
    for action in ACTIONS:
        ok = task.status in _from(task, action) and _may(ctx, task, action)
        if ok and action in ("approve", "reject", "verify") and task.completion_claimed_by_id == account.id:
            ok = False  # never review or verify your own claim
        if ok and action == "verify" and task.completed_by_id == account.id and task.requires_verification:
            ok = False  # nor verify what you approved
        out[action] = ok
    manager = _is_manager(ctx, task, include_proposer=False)
    out["edit"] = _is_manager(ctx, task) and task.status in OPEN_FOR_EDIT
    out["assign"] = manager and task.status in ASSIGNABLE and task.status not in {S.DRAFT, S.PROPOSED}
    out["structure"] = manager  # people, subtasks, dependencies, repeat (work._require_manager)
    out["comment"] = _concerns(ctx, task)
    out["take"] = homes.may_take(ctx, task)
    out["handover"] = is_doer(task, account) and not (homes.is_home(task) and ctx.home(task.owner_object_id) == homes.LIMITED) and task.status not in {S.COMPLETED, S.VERIFIED, S.CANCELLED, S.ARCHIVED}
    return out


@transaction.atomic
def _act(account, task, action: str, reason: str) -> str:
    """Check and make the change; the new status. The task is read again and held first, so when two people it is for
    answer at once, the second is checked against what the first did."""
    task.refresh_from_db(from_queryset=Task.objects.select_for_update())
    _allowed, who, needs_reason = ACTIONS[action]
    allowed_from = _from(task, action)
    ctx = _Context(account, task.family_group)
    if not _may(ctx, task, action):
        raise PermissionDeniedError("You are not allowed to do that to this task.")
    if task.status not in allowed_from:
        raise ValidationPlatformError(f"You can't {action} a task that is {task.get_status_display().lower()}.")
    if action in ("start", "submit", "approve"):
        from .work import check_can_progress

        task._acting_account = account  # blocker messages respect what this person may see
        check_can_progress(task, action)
    if needs_reason is None:  # cancelling: a reason unless it never got going
        needs_reason = task.status not in {S.DRAFT, S.PROPOSED}
    if needs_reason and not reason:
        raise ValidationPlatformError(f"Give a reason to {action} this task.")

    now = timezone.now()
    old = task.status
    extra = {}
    if action == "propose":
        new = S.PROPOSED
    elif action == "publish":
        new = S.AWAITING_ASSIGNMENT if task.assignee_id is None else S.ASSIGNED
    elif action == "accept":
        new = S.ACCEPTED
    elif action == "decline":
        # Back to whoever arranges it, with the explanation (§6.2).
        extra = {"declined_by": account.username}
        left = [a for a in doers(task) if a.id != account.id]
        if left:  # it's still for the others
            new = task.status
            task.assignee = left[0]
        else:
            new = S.AWAITING_ASSIGNMENT
            task.assignee = None
            task.assigned_at = None
    elif action == "start":
        new = S.IN_PROGRESS
    elif action == "hold":
        new = S.ON_HOLD
    elif action == "block":
        new = S.BLOCKED
    elif action == "submit":
        task.completion_claimed_by, task.completion_claimed_at = account, now
        checked = task.requires_verification
        if checked and homes.is_home(task) and not homes.checkers(task, claimant=account):
            checked, reason = False, " ".join(x for x in (reason, homes.NO_CHECK) if x)
        if checked:
            new = S.UNDER_REVIEW
        else:
            new = S.COMPLETED
            task.completed_by, task.completed_at = account, now
    elif action in {"approve", "reject", "verify"}:
        # Separation of duties (§15.3): never review or verify your own claim.
        if task.completion_claimed_by_id == account.id:
            raise PermissionDeniedError("You can't review or verify your own completion claim.")
        if action == "approve":
            new = S.COMPLETED
            task.completed_by, task.completed_at = account, now
        elif action == "reject":
            new = S.REJECTED
            if homes.is_home(task) and not any(homes.may_have(a, homes.of(task)) for a in doers(task)):
                new, task.assignee, task.assigned_at = S.AWAITING_ASSIGNMENT, None, None  # whoever did it has moved out
        else:
            if task.completed_by_id == account.id and task.requires_verification:
                raise PermissionDeniedError("Verification must be independent of the reviewer.")
            new = S.VERIFIED
            task.verified_by, task.verified_at = account, now
    elif action == "reopen":
        # The earlier completion stays in the history (§4.3, §24 rule 6).
        extra = {
            "previous_completion": {
                "claimed_by": getattr(task.completion_claimed_by, "username", None),
                "completed_by": getattr(task.completed_by, "username", None),
                "verified_by": getattr(task.verified_by, "username", None),
            }
        }
        new = S.IN_PROGRESS if task.assignee_id else S.AWAITING_ASSIGNMENT
        task.completion_claimed_by = task.completed_by = task.verified_by = None
        task.completion_claimed_at = task.completed_at = task.verified_at = None
    elif action == "cancel":
        new = S.CANCELLED
    elif action == "archive":
        task.status_before_archive = old
        new = S.ARCHIVED
    else:  # restore
        new = task.status_before_archive or S.COMPLETED
        task.status_before_archive = ""

    task.status = new
    task.save()
    if action == "decline":
        _set_doers(task, left, account)
    _record(task, account, action, {"status": [old, new], **extra}, reason)
    return new


def perform_action(*, account, task, action: str, reason: str = "") -> Task:
    if action not in ACTIONS:
        raise ValidationPlatformError(f"Unknown action '{action}'.")
    reason = (reason or "").strip()
    new = _act(account, task, action, reason)
    if action in {"publish", "submit", "approve", "verify", "cancel", "reopen"}:
        _activity(task, account, {"publish": "published", "submit": "submitted", "approve": "completed",
                                  "verify": "verified", "cancel": "cancelled", "reopen": "reopened"}[action])
    if action == "publish":
        _notify_assignee(task, account)
    if action in {"reopen", "restore"} and homes.is_home(task):
        homes.tidy(task, account)
    if action == "propose":
        from .system import tell_publishers

        tell_publishers(task, account)
    from . import work

    if action == "decline":
        work._notify(work.accountable_accounts(task) + [task.assigned_by], task,
                     f"{account.username} declined the task: {task.title}", account, reason)
    elif action == "submit" and new == S.UNDER_REVIEW:
        work.notify_reviewers(task, account)
    elif action == "block" and task.block_resolver_id:
        work._notify([task.block_resolver], task, f"A task is blocked and needs you: {task.title}", account, reason)
    if action == "submit" and new == S.COMPLETED:
        others = [a for a in doers(task) if a.id != account.id]
        if others:
            work._notify(others, task, f"Done by {work.shown_name(account)}: {task.title}", account)
    if new == S.COMPLETED:
        work.on_completed(task, account)
    return task
