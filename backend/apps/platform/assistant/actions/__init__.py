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


@dataclass(frozen=True)
class Field:
    """One detail of a card the person can correct before Confirm (editing.py). `kind`: text, long, number, date, time,
    moment, choice, many (several of the options) or lines (a list, one on each line)."""

    name: str  # the name `prepare` takes it by
    label: str
    value: str | list = ""
    kind: str = "text"
    options: tuple[tuple[str, str], ...] = ()  # (what is sent, how it reads)
    required: bool = False
    reload: bool = False  # choosing another one changes what the fields marked `depends` can be
    depends: bool = False
    extra: bool = False  # not on the card yet: shown under "More details"
    money: bool = False  # a number that is an amount of money: the box shows commas


@dataclass
class Prepared:
    values: dict  # everything Confirm needs, JSON-safe; frozen on the card
    title: str  # the card's heading
    rows: list[tuple[str, str]] = field(default_factory=list)  # (label, value) in plain words
    label: str = ""  # when one action covers many (change.py): what this one is called, and says when it's done
    done: str = ""
    sensitive: bool = False
    missing: list[str] = field(default_factory=list)  # needed details still blank: Confirm waits until they're filled in


class Action:
    code = ""
    kind = "change"  # or "sensitive": Confirm also needs the password (and code, if two-step is on)
    may_have_blanks = False  # prepare takes `blanks`: make the card even with a needed detail missing
    in_session = False  # given the person's session: to look records up on their pages, and to act through them
    phone = False  # done by the FamilyAI app on the phone (stage 3F): offered and confirmed only there
    label = ""  # what the AI tool is called in plain words
    done = ""  # the status line after it runs, e.g. "Task created"

    def prepare(self, *, account, family_group, **inputs) -> Prepared:
        raise NotImplementedError

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        """What the person can correct on the card. `values` are the card's own; `inputs` what it was prepared from. The
        corrected details go through `prepare` again. An action with a `reload` field also takes `chosen`: the new
        choice, to offer what goes with it."""
        return []

    def corrected(self, inputs: dict, values: dict) -> dict:
        """The corrected details as `prepare` takes them."""
        return inputs

    def run(self, *, account, family_group, values) -> dict:
        """Run it as the person. Returns {"type", "id", "label"} of what was made, {"open": {...}, "label"}, or
        {"area", "label"} when several things were made (the app opens that area).
        Department permission checks run again here; their errors are shown as the plain reason it failed."""
        raise NotImplementedError

    # Easy mode (ADR 0005 C64, C84): everything runs without a card. "always" does so whatever was read on the way;
    # "asked" unless words from outside the family's records were read, so a message or web page can't set it off.
    easy = "asked"

    def in_easy_mode(self, prepared: Prepared) -> Prepared:
        """What it says when it runs by itself, if that differs from the card."""
        return prepared

    # An action that goes one step further by itself (sending the message, not only filling it in) names it here:
    # called as `run` is, with `key`, the same for every try of the same card.
    finish = None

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


def when_between(start: datetime.datetime, end: datetime.datetime) -> str:
    """From one moment to another, saying the day once when both are on it."""
    first, last = timezone.localtime(start), timezone.localtime(end)
    return f"{when(start)} to {last:%H:%M}" if first.date() == last.date() else f"{when(start)} to {when(end)}"


def local(value) -> str:
    """A stored moment as an edit box holds it."""
    return f"{timezone.localtime(moment(value, what='time')):%Y-%m-%dT%H:%M}" if value else ""


def later_end(inputs: dict, values: dict) -> dict:
    """The start was moved and the end left alone: the end moves with it."""
    was, end = (local(values[k]) for k in ("starts_at", "ends_at"))
    start = str(inputs.get("starts_at") or "")
    if start and start != was and inputs.get("ends_at") == end:
        try:
            moved = datetime.datetime.fromisoformat(start) + (datetime.datetime.fromisoformat(end) - datetime.datetime.fromisoformat(was))
        except ValueError:
            return inputs  # prepare says what's wrong with it
        return {**inputs, "ends_at": f"{moved:%Y-%m-%dT%H:%M}"}
    return inputs


def options(choices, *, without=()) -> tuple[tuple[str, str], ...]:
    return tuple((str(v), str(label)) for v, label in choices if v not in without)


def members(family_group):
    """Everyone in the family with an account. Never the console."""
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount

    return (UserAccount.objects.filter(is_active=True, is_console_holder=False, person__isnull=False,
                                         person_id__in=FamilyMembership.objects.filter(
                                             family_group=family_group,
                                             status=FamilyMembership.MembershipStatus.ACTIVE).values("person_id"))
            .select_related("person"))


def member_options(account, family_group, *, me: str = "You") -> tuple[tuple[str, str], ...]:
    """The family's members to choose from, the person themselves first (`me`: how they read, or "" to leave them out)."""
    people = sorted(((str(a.id), display(a)) for a in members(family_group) if a.id != account.id), key=lambda x: x[1].lower())
    return (((str(account.id), me),) if me else ()) + tuple(people)


def person(*, account, family_group, name: str):
    """A family member with an account, by name, or by id when chosen from a list. "me" (or nothing) is the person
    asking. Never the console."""
    name = " ".join(str(name or "").split()).lower()
    if name in ("", "me", "myself", "i", str(account.id)):
        return account
    from ..matching import best

    people = members(family_group).prefetch_related("person__name_variations")

    def names(a):
        p = a.person
        return [x for x in [getattr(p, "display_name", ""), p.legal_name, p.preferred_name, a.username,
                            *(v.name for v in p.name_variations.all())] if x]

    found = [a for a in people if str(a.id) == name]
    if not found:  # nicknames, voice spellings, either word order and part of a name all count (matching.py)
        found, _close = best(name, [(a, names(a)) for a in people])
    if not found:
        raise ActionError(f"No family member called {name.title()} was found.")
    if len(found) > 1:
        raise ActionError(f"More than one family member matches {name.title()}: "
                          f"{', '.join(display(a) for a in found[:6])}. Ask which one.")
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
    from .several import AddEvents, MakeChanges
    from .share import ShareDocument
    from .tasks import CreateTask, CreateTasks

    return {a.code: a for a in (CreateTask(), CreateTasks(), AddEvent(), ReportMaintenance(), PrepareMessage(),
                                RecordDuePayment(), ShareDocument(), AddRelationship(), MakeChange(), MakeChanges(), AddEvents(), SetReminder(), *PHONE_ACTIONS,
                                *APP_ACTIONS)}


REGISTRY: dict[str, Action] = {}


def get(code: str) -> Action | None:
    if not REGISTRY:
        REGISTRY.update(_registry())
    return REGISTRY.get(code)
