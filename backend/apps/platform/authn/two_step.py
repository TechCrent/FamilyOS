"""Two-step sign-in is required for every adult member.

- Applies to adult family accounts. Children are exempt; the console account sets up
  its own on the Security page.
- Nobody is locked out without warning: an adult without an authenticator gets a
  deadline (TWO_STEP_GRACE_DAYS from when the rule first reaches them) and is reminded
  every day until then.
- After the deadline, until it's on, they can only set it up or sign out.
- While the rule is on, an adult can't turn it off, only set it up again.
"""

from __future__ import annotations

import datetime

from django.conf import settings
from django.utils import timezone


def required() -> bool:
    return bool(getattr(settings, "TWO_STEP_REQUIRED_FOR_ADULTS", True))


def grace() -> datetime.timedelta:
    return datetime.timedelta(days=int(getattr(settings, "TWO_STEP_GRACE_DAYS", 14)))


def applies(account) -> bool:
    from apps.platform.authz.authority import is_minor

    if not required() or account is None or not account.is_active:
        return False
    if getattr(account, "realm", "family") != "family" or getattr(account, "is_console_holder", False):
        return False
    person = getattr(account, "person", None)
    return person is not None and not person.is_deceased and not is_minor(person)


def is_on(account) -> bool:
    from .services import _confirmed_totp

    return _confirmed_totp(account) is not None


def ensure_deadline(account, *, notify: bool = True):
    """Give an adult without two-step a deadline, once, and tell them. Returns the deadline or None."""
    if not applies(account) or is_on(account):
        return None
    if account.two_step_due_at:
        return account.two_step_due_at
    account.two_step_due_at = timezone.now() + grace()
    account.save(update_fields=["two_step_due_at", "updated_at"])
    if notify:
        remind(account)
    return account.two_step_due_at


def _reminders(account):
    from django.db.models import Q

    from apps.platform.notifications.models import Notification

    # The title is how the ones sent before the marker existed are known.
    return Notification.objects.filter(Q(metadata__two_step=True) | Q(title__startswith="Turn on two-step sign-in"),
                                       recipient=account, source_object_type="UserAccount")


def _clear_reminders(account) -> None:
    from apps.platform.notifications.models import Notification

    _reminders(account).exclude(status=Notification.Status.DISMISSED).update(status=Notification.Status.DISMISSED, updated_at=timezone.now())


def _title(due) -> str:
    if due is None:
        return "Add two-step sign-in"
    left = (timezone.localdate(due) - timezone.localdate()).days
    if due <= timezone.now():
        return "Add two-step sign-in to carry on"
    when = "today" if left < 1 else "by tomorrow" if left == 1 else f"in the next {left} days"
    return f"Add two-step sign-in {when}"


def remind(account, *, by=None) -> None:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    due = account.two_step_due_at
    # Today's takes the place of yesterday's, so they don't pile up.
    _clear_reminders(account)
    create_notification(
        recipient=account, department="D13", tag=Notification.Tag.SECURITY, priority="high", metadata={"two_step": True},
        title=_title(due),
        body=("Every adult in the family signs in with a code from an authenticator app as well as a password. "
              "Set it up from Me, then Security." + (" The family affairs manager sent this reminder." if by else "")),
        locked_preview="Security reminder", source_object_type="UserAccount", source_object_id=str(account.id),
    )


def must_set_up_now(account) -> bool:
    """Past the deadline without two-step. Cheap: one field check for almost everyone."""
    due = getattr(account, "two_step_due_at", None)
    if not due or due > timezone.now():
        return False
    if not applies(account):
        return False
    if is_on(account):
        account.two_step_due_at = None
        account.save(update_fields=["two_step_due_at", "updated_at"])
        return False
    return True


def turned_on(account) -> None:
    _clear_reminders(account)
    if account.two_step_due_at is not None:
        account.two_step_due_at = None
        account.save(update_fields=["two_step_due_at", "updated_at"])


def assign_deadlines() -> int:
    """Every adult member without two-step gets a deadline and a reminder."""
    from apps.platform.identity.models import UserAccount

    count = 0
    for account in UserAccount.objects.filter(is_active=True, realm="family", is_console_holder=False,
                                              two_step_due_at__isnull=True).select_related("person"):
        if ensure_deadline(account):
            count += 1
    return count


def remind_daily() -> int:
    """Once a day until the deadline, and once more when it passes: from then the app opens only to set it up."""
    from apps.platform.identity.models import UserAccount

    now, count = timezone.now(), 0
    for account in UserAccount.objects.filter(is_active=True, realm="family", is_console_holder=False,
                                              two_step_due_at__isnull=False).select_related("person"):
        if not applies(account) or is_on(account):
            continue
        last = _reminders(account).order_by("-created_at").values_list("created_at", flat=True).first()
        if account.two_step_due_at <= now:
            if last and last >= account.two_step_due_at:
                continue
        elif last and timezone.localdate(last) == timezone.localdate():
            continue
        remind(account)
        count += 1
    return count
