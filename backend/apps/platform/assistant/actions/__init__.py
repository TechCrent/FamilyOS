"""Actions the assistant may prepare (FamilyAI stage 2; ADR 0004). An action never runs from the AI: the AI only
prepares a card with frozen values, and the department's own service function runs, as the person, when they tap
Confirm (pending.py). Each action defines its class, its card wording, and how it runs.

Adding an action: subclass Action in this package, then add it to REGISTRY."""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError


class ActionError(ValidationPlatformError):
    """A plain reason the card can't be made, for the AI to pass on (e.g. "Several people are called Ama")."""


@dataclass
class Prepared:
    values: dict  # everything Confirm needs, JSON-safe; frozen on the card
    title: str  # the card's heading
    rows: list[tuple[str, str]] = field(default_factory=list)  # (label, value) in plain words
    label: str = ""  # when one action covers many (change.py): what this one is called, and says when it's done
    done: str = ""
    sensitive: bool = False


class Action:
    code = ""
    kind = "change"  # or "sensitive": Confirm also needs the password (and code, if two-step is on)
    in_session = False  # given the person's session: to look records up on their pages, and to act through them
    phone = False  # done by the FamilyAI app on the phone (stage 3F): offered and confirmed only there
    label = ""  # what the AI tool is called in plain words
    done = ""  # the status line after it runs, e.g. "Task created"

    def prepare(self, *, account, family_group, **inputs) -> Prepared:
        raise NotImplementedError

    def run(self, *, account, family_group, values) -> dict:
        """Run it as the person. Returns {"type", "id", "label"} of what was made, {"open": {...}, "label"}, or
        {"area", "label"} when several things were made (the app opens that area).
        Department permission checks run again here; their errors are shown as the plain reason it failed."""
        raise NotImplementedError

    # Easy mode (ADR 0005 C64, C84): everything runs without a card. "always" does so whatever was read on the way;
    # "asked" unless words from outside the family's records were read, so a message or web page can't set it off.
    easy = "asked"

    def undo(self, *, account, family_group, result) -> None:
        """Take back what `run` made, with the department's own cancel, as the person."""
        raise ActionError("This can't be undone here.")

    def needs_approval(self, *, account, family_group, values) -> bool:
        """True if the department would send this change for approval: Confirm then files the request instead."""
        return False

    def request_approval(self, *, account, family_group, values):
        """File and submit the department's approval request; returns the ApprovalRequest."""
        raise NotImplementedError


# --- shared checks -----------------------------------------------------------------------------------------------

def text(value, *, what: str, limit: int, required: bool = True) -> str:
    value = " ".join(str(value or "").split()) if limit <= 300 else str(value or "").strip()
    if required and not value:
        raise ActionError(f"Say what the {what} should be.")
    if len(value) > limit:
        raise ActionError(f"Keep the {what} under {limit} characters.")
    return value


def date(value, *, what: str, allow_past: bool = False) -> datetime.date | None:
    if not value:
        return None
    try:
        d = datetime.date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ActionError(f"The {what} must be a date like 2026-12-24.") from exc
    if not allow_past and d < timezone.localdate():
        raise ActionError(f"The {what} is in the past.")
    return d


def moment(value, *, what: str) -> datetime.datetime:
    try:
        d = datetime.datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise ActionError(f"The {what} must be a date and time like 2026-12-24T15:00.") from exc
    if timezone.is_naive(d):
        d = timezone.make_aware(d, timezone.get_current_timezone())
    return d


def when(d: datetime.datetime) -> str:
    return f"{timezone.localtime(d):%a %d %b %Y, %H:%M}"


def person(*, account, family_group, name: str):
    """A family member with an account, by name. "me" (or nothing) is the person asking. Never the console."""
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount

    name = " ".join(str(name or "").split()).lower()
    if name in ("", "me", "myself", "i"):
        return account
    people = (UserAccount.objects.filter(is_active=True, is_console_holder=False, person__isnull=False,
                                         person_id__in=FamilyMembership.objects.filter(
                                             family_group=family_group,
                                             status=FamilyMembership.MembershipStatus.ACTIVE).values("person_id"))
              .select_related("person"))
    words = name.split()

    def names(a):
        p = a.person
        return " ".join(filter(None, [getattr(p, "display_name", ""), p.legal_name, a.username])).lower()

    found = [a for a in people if all(w in names(a) for w in words)]
    if not found:
        raise ActionError(f"No family member called {name.title()} was found.")
    if len(found) > 1:
        raise ActionError(f"More than one family member matches {name.title()}. Ask which one.")
    return found[0]


def display(account) -> str:
    p = getattr(account, "person", None)
    return (getattr(p, "display_name", "") or getattr(p, "legal_name", "") or account.username) if p else account.username


def _registry() -> dict:
    from .calendar import AddEvent
    from .change import MakeChange
    from .maintenance import ReportMaintenance
    from .message import PrepareMessage
    from .payment import RecordDuePayment
    from .phone import APP_ACTIONS, PHONE_ACTIONS
    from .relationship import AddRelationship
    from .reminder import SetReminder
    from .share import ShareDocument
    from .tasks import CreateTask, CreateTasks

    return {a.code: a for a in (CreateTask(), CreateTasks(), AddEvent(), ReportMaintenance(), PrepareMessage(),
                                RecordDuePayment(), ShareDocument(), AddRelationship(), MakeChange(), SetReminder(), *PHONE_ACTIONS,
                                *APP_ACTIONS)}


REGISTRY: dict[str, Action] = {}


def get(code: str) -> Action | None:
    if not REGISTRY:
        REGISTRY.update(_registry())
    return REGISTRY.get(code)
