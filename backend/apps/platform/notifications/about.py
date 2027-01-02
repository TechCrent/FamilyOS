"""What a notice is about: whether its reader may still see it, what opening it opens, and whose picture it has.

A record with a page of its own has a visibility rule in its department (authz.record_visibility). Many notices are about
something smaller, such as a contribution, a repair or someone's own briefing. Without a rule those were hidden from the
very person they were sent to, and opened the wrong page. Their rules are here, for notices only:
search and activity still treat these kinds as unseen. A kind in neither place stays hidden."""

from __future__ import annotations

import logging
from collections.abc import Callable

from django.apps import apps

from apps.platform.authz.record_visibility import can_view_record, is_registered, valid_uuids, visible_record_ids
from apps.platform.authz.services import has_active_membership

log = logging.getLogger(__name__)


def _is(*fields: str) -> Callable:
    """The reader is the account named in one of these."""
    return lambda account, o: account.id in [getattr(o, f, None) for f in fields]


def _fund(o):
    """The fund a claim, loan, payment or contribution belongs to."""
    for path in (("entity",), ("plan", "entity"), ("due", "plan", "entity"), ("loan", "entity")):
        found = o
        for name in path:
            found = getattr(found, name, None)
        if found is not None:
            return found
    return None


def _money(account, o) -> bool:
    from apps.departments.finance.services import user_can_view_entity

    due, loan = getattr(o, "due", None) or o, getattr(o, "loan", None) or o
    if account.id in [getattr(o, f, None) for f in ("claimant_id", "requester_id", "prepared_by_id", "reported_by_id", "account_id")]:
        return True
    if account.person_id and account.person_id in (getattr(due, "contributor_id", None), getattr(loan, "counterparty_person_id", None),
                                                   getattr(o, "payee_person_id", None)):
        return True
    fund = _fund(o)
    return fund is not None and user_can_view_entity(account=account, entity=fund)


def _family_debt(account, o) -> bool:
    """Money the family borrowed: whoever may see the book's records, and never its lender for being the lender."""
    from apps.departments.finance.family_debt import may_see

    return may_see(account, o.entity)


def _submission(account, o) -> bool:
    """Money sent to be recorded: the person who sent it, and whoever could confirm it. Nobody else, and never the book for the sender."""
    from apps.departments.finance.submissions import _is_sender, may_answer

    return _is_sender(account, o) or may_answer(account, o)


def _person_debt(account, o) -> bool:
    """A debt between two people: those two and nobody else."""
    from apps.departments.finance.debts import can_see

    return can_see(account, o)


def _property(account, o) -> bool:
    if account.id in (getattr(o, "reported_by_id", None), getattr(o, "contractor_account_id", None)):
        return True
    return can_view_record(account=account, family_group=o.property.family_group, object_type="Property", object_id=str(o.property_id))


def _governance(check: Callable) -> Callable:
    def may(account, o) -> bool:
        from apps.departments.governance import proceedings, services

        body = getattr(o, "body", None) or getattr(o, "office", None)
        group = body.family_group if body is not None else o.family_group  # a whole-family meeting has no body
        return check(proceedings, services, services.Ctx(account, group), o)
    return may


def _directory(name: str) -> Callable:
    def may(account, o) -> bool:
        from apps.departments.directory import services

        return getattr(services, name)(services.Ctx(account, o.family_group), o)
    return may


def _project(account, o) -> bool:
    from apps.departments.tasks.work import can_see_project

    return can_see_project(account, o)


def _board(account, o) -> bool:
    return o.owner_id == account.id or o.shares.filter(account=account).exists()


def _archive_item(account, o) -> bool:
    from apps.departments.families.services import visible_items

    return visible_items(account, o.family_group).filter(pk=o.pk).exists()


def _incident(account, o) -> bool:
    from apps.departments.welfare.response import can_see_incident

    return can_see_incident(account, o)


def _report_reviewer(account, o) -> bool:
    from apps.departments.messaging.features import reviewers

    return account.id in {a.id for a in reviewers(o.message.conversation)}


def _workflow(account, o) -> bool:
    return account.id == o.created_by_id or str(account.id) in ((o.metadata or {}).get("participants") or [])


def _console(account, o) -> bool:
    return bool(getattr(account, "is_console_holder", False))


def _asked(*fields: str) -> Callable:
    """Who asked, whose it is, the console, and whoever votes on it."""
    def may(account, o) -> bool:
        from apps.platform.approvals.models import ApprovalRequest

        if _is(*fields)(account, o) or _console(account, o) or (account.person_id and getattr(o, "subject_id", None) == account.person_id):
            return True
        votes = ApprovalRequest.objects.filter(source_object_type=type(o).__name__, source_object_id=str(o.pk)).values_list("id", flat=True)
        return any(can_view_record(account=account, family_group=o.family_group, object_type="ApprovalRequest", object_id=str(v)) for v in votes)
    return may


# kind: (model, fn(account, record)). Only ever for the person the notice was sent to.
def _handover(account, h) -> bool:
    from apps.departments.places.handover import concerns

    return concerns(account, h)


RULES: dict[str, tuple[str, Callable]] = {
    "Handover": ("places.Handover", _handover),
    "PlaceSuccessor": ("places.PlaceSuccessor", lambda a, o: a.person_id in (o.owner_id, o.person_id)),
    "AssistantBriefing": ("assistant.AssistantBriefing", _is("account_id")),
    "AssistantReminder": ("assistant.AssistantReminder", _is("account_id")),
    "AssistantJob": ("assistant.AssistantJob", _is("account_id")),
    "AuthSession": ("authn.AuthSession", _is("account_id")),
    "UserAccount": ("identity.UserAccount", _is("id")),
    "RegisteredDevice": ("authn.RegisteredDevice", lambda a, o: o.account_id == a.id or _console(a, o)),
    "CircleProfile": ("circle.CircleProfile", _is("account_id")),
    "ApprovalDelegation": ("approvals.ApprovalDelegation", _is("delegator_id", "delegate_id")),
    "DecisionChainHead": ("approvals.DecisionChainHead", _console),
    "WorkflowInstance": ("workflows.WorkflowInstance", _workflow),
    "ReportDefinition": ("analytics.ReportDefinition", _is("owner_id")),
    "LifeStatusReport": ("families.LifeStatusReport", lambda a, o: True),  # every member is told and may answer
    "MessageReport": ("messaging.MessageReport", _report_reviewer),
    "PrivateAccessRequest": ("authz.PrivateAccessRequest", _asked("requester_id")),
    "AdminEditDispute": ("audit.AdminEditDispute", _asked("raised_by_id")),
    "FullLogRequest": ("audit.FullLogRequest", _asked("requester_id")),
    "Dashboard": ("dashboards.Dashboard", _board),
    "CircleRequest": ("circle.CircleRequest", lambda a, o: o.requested_by_id == a.id or _console(a, o)),
    "ArchiveItem": ("families.ArchiveItem", _archive_item),
    "Project": ("tasks.Project", _project),
    "Incident": ("welfare.Incident", _incident),
    "DirectoryRequest": ("directory.DirectoryRequest", _directory("can_see_request")),
    "Subscription": ("directory.Subscription", _directory("can_see_subscription")),
    "Proposal": ("governance.Proposal", _governance(lambda p, s, ctx, o: s.can_see_body(ctx, o.body))),
    "Meeting": ("governance.Meeting", _governance(lambda p, s, ctx, o: p.can_see_meeting(ctx, o))),
    "Election": ("governance.Election", _governance(lambda p, s, ctx, o: p.can_see_office(ctx, o.office))),
    **{name: (f"finance.{name}", _money) for name in (
        "ContributionDue", "ContributionPlan", "DuePaymentNotice", "ExpenseClaim", "FinancialAccessGrant", "Loan", "PaymentDue",
        "PaymentRequest", "RegularPayment", "RepaymentReport", "Transaction")},
    "MoneySubmission": ("finance.MoneySubmission", _submission),
    "DecisionDispute": ("finance.DecisionDispute", _console),  # everyone else hears about the payment or claim itself
    "FamilyDebt": ("finance.Loan", _family_debt),  # a notice kind of its own: a family debt has its own page, a lent loan doesn't
    "PersonDebt": ("finance.PersonDebt", _person_debt),
    **{name: (f"properties.{name}", _property) for name in ("InsurancePolicy", "MaintenanceRequest")},
}


def _records(kind: str, ids, family_group) -> list:
    model = apps.get_model(RULES[kind][0])
    rows = model.objects.filter(pk__in=valid_uuids(ids))
    if family_group is not None and "family_group" in {f.name for f in model._meta.get_fields()}:
        rows = rows.filter(family_group=family_group)
    return list(rows)


def visible_ids(*, account, family_group, kind: str, ids) -> set[str]:
    """Which of these records the notice's own reader may still be told about."""
    if is_registered(kind):
        return {str(i) for i in visible_record_ids(account=account, family_group=family_group, object_type=kind, object_ids=ids)}
    if kind not in RULES or not (_in_circle(account, kind) or has_active_membership(person=account.person, family_group=family_group)):
        return set()
    may, out = RULES[kind][1], set()
    for o in _records(kind, ids, family_group):
        try:
            if may(account, o):
                out.add(str(o.pk))
        except Exception:  # noqa: BLE001 - a rule that fails hides the notice, never the whole list
            log.exception("could not tell who may see a %s", kind)
    return out


def _in_circle(account, kind: str) -> bool:
    """Family Circle's people aren't family members: only their own account's notices, and money they're party to."""
    return getattr(account, "realm", "family") == "outside" and (
        kind in ("CircleProfile", "AuthSession", "UserAccount", "RegisteredDevice") or RULES[kind][1] is _money)


def opens(kind: str, object_id: str, *, account, family_group) -> dict | None:
    """The record a page opens for something smaller: the fund of a contribution, the property of a repair. None when
    there isn't one, or this person can't open it."""
    parent = RULES.get(kind, ("", None))[1]
    if parent not in (_money, _property) or family_group is None:
        return None
    o = next(iter(_records(kind, [object_id], family_group)), None)
    if o is None:
        return None
    found, name = (_fund(o), "FinancialEntity") if parent is _money else (o.property, "Property")
    if found is None or not can_view_record(account=account, family_group=family_group, object_type=name, object_id=str(found.pk)):
        return None
    return {"type": name, "id": str(found.pk)}


def opened_by(notification, shown: dict, *, account) -> dict | None:
    """What a tap opens besides the notice's own record: what that belongs to, or the record its sender named. Only
    ever something this person can open."""
    if shown["restricted"]:
        return None
    if shown["source_object_id"]:
        found = opens(shown["source_object_type"], shown["source_object_id"], account=account, family_group=notification.family_group)
        if found:
            return found
    named = (shown["metadata"] or {}).get("opens")
    if not isinstance(named, dict) or notification.family_group is None:
        return None
    kind, object_id = str(named.get("type") or ""), str(named.get("id") or "")
    seen = visible_ids(account=account, family_group=notification.family_group, kind=kind, ids=[object_id])
    return {"type": kind, "id": object_id} if object_id in seen else None


def look(notification) -> str:
    """Whose picture it has: the briefing, a reminder, an answer, two-step sign-in, a change the family office made, or
    its department's ("")."""
    own = {"AssistantBriefing": "briefing", "AssistantReminder": "reminder", "AssistantJob": "answer", "AppUpdate": "update"}
    if notification.source_object_type in own:
        return own[notification.source_object_type]
    about = notification.metadata or {}
    return "two_step" if about.get("two_step") else "office" if about.get("console_change") else ""
