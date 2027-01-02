import datetime

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.platform.approvals.models import (
    ApprovalAssignment,
    ApprovalDecision,
    ApprovalPolicy,
    ApprovalRequest,
)
from apps.platform.approvals.services import record_decision
from apps.platform.audit.models import AuditRecord
from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, UserAccount
from apps.surfaces.console import is_console_office

from .authority import is_minor
from .models import EmergencyAccessGrant, PrivateAccessRequest

PRIVATE_RESOURCE_TYPES = {
    "task": ("D09", "Task"),
    "event": ("D08", "Event"),
    "calendar": ("D08", "Calendar"),
    "conversation": ("D10", "Conversation"),
    "document": ("D11", "Document"),
    "welfarecase": ("D15", "WelfareCase"),
    "enrolment": ("D16", "Enrolment"),
    "financialentity": ("D07", "FinancialEntity"),
    # Private properties and contacts. Never the vault.
    "property": ("D05", "Property"),
    "business": ("D06", "Business"),
    "deal": ("D06", "Deal"),
    "contactrecord": ("D04", "ContactRecord"),
}

PERMISSION_RESOURCE_TYPES = {
    "D09:tasks": "Task",
    "D08:events": "Event",
    "D08:calendars": "Calendar",
    "D10:messages": "Conversation",
    "D10:conversations": "Conversation",
    "D11:documents": "Document",
    "D15:welfare": "WelfareCase",
    "D15:safeguarding": "WelfareCase",
    "D16:records": "Enrolment",
    "D07:finance": "FinancialEntity",
}


def resource_scope(object_type):
    return PRIVATE_RESOURCE_TYPES.get((object_type or "").strip().lower())


def permission_scope(permission_code):
    parts = (permission_code or "").lower().split(".")
    if len(parts) < 3:
        return None
    department = parts[0].upper()
    resource_type = PERMISSION_RESOURCE_TYPES.get(f"{department}:{parts[1]}")
    if resource_type is None:
        return None
    action = "view" if parts[2] == "view" else "edit"
    return department, resource_type, action


def _settings():
    return settings.PRIVATE_ACCESS_VOTE_SETTINGS


def _grant_queryset(
    *,
    account,
    family_group,
    object_type,
    object_id=None,
    action="view",
    include_record_grants=False,
):
    scope = resource_scope(object_type)
    if scope is None or account is None or not account.is_active:
        return PrivateAccessRequest.objects.none()
    department, resource_type = scope
    now = timezone.now()
    qs = PrivateAccessRequest.objects.filter(
        family_group=family_group,
        requester=account,
        status=PrivateAccessRequest.Status.APPROVED,
        department=department,
        resource_type=resource_type,
        grant__revoked_at__isnull=True,
        grant__starts_at__lte=now,
        grant__expires_at__gt=now,
    ).select_related("grant", "subject")
    if action != "view":
        # Rule 3: access to private records is read-only. No grant allows editing.
        return PrivateAccessRequest.objects.none()
    if include_record_grants:
        if object_id:
            qs = qs.filter(Q(resource_id="") | Q(resource_id=str(object_id)))
    else:
        qs = qs.filter(resource_id="")
    return qs


def active_grants(*, account, family_group, object_type, action="view"):
    return _grant_queryset(
        account=account,
        family_group=family_group,
        object_type=object_type,
        action=action,
    )


def has_private_record_access(*, account, family_group, object_type, action="view"):
    return active_grants(
        account=account,
        family_group=family_group,
        object_type=object_type,
        action=action,
    ).exists()


def _covered(rows, ids) -> set[str]:
    """The ids a set of approved requests opens: only ever the requested member's own records.

    One record asked for: that record. "Share some": the records the member ticked. A whole
    area (by consent or by vote): the member's records in that area, nobody else's.
    """
    from .private_records import owned_ids

    wanted = {str(i) for i in ids}
    out = set()
    for row in rows:
        if row.resource_id:
            candidates = {row.resource_id} & wanted
        elif row.chosen_ids:
            # Fixed when the grant was made: records added later never join an open grant.
            candidates = {str(i) for i in row.chosen_ids} & wanted
        else:
            candidates = wanted  # a grant made before ids were fixed: still limited to the member below
        if candidates:
            out |= owned_ids(row.resource_type, row.subject, row.family_group, candidates)
    return out


def granting_subjects(*, account, family_group, object_type, object_id) -> list:
    """The members whose approved requests open this record to the console (to show it only as
    they see it, e.g. a conversation from when they joined)."""
    rows = list(_grant_queryset(account=account, family_group=family_group, object_type=object_type, include_record_grants=True))
    return [row.subject for row in rows if _covered([row], [str(object_id)])]


def granted_object_ids(*, account, family_group, object_type, object_ids, action="view"):
    ids = [str(i) for i in object_ids]
    if not ids:
        return set()
    rows = list(
        _grant_queryset(
            account=account,
            family_group=family_group,
            object_type=object_type,
            action=action,
            include_record_grants=True,
        )
    )
    if not rows:
        return set()
    return _covered(rows, ids)


def opened_for(*, account, family_group, object_type, object_id) -> bool:
    """Does an approved request open this one record to the console now? Looking at it is written in the request's log."""
    if not getattr(account, "is_console_holder", False) or not object_id:
        return False
    if not granted_object_ids(account=account, family_group=family_group, object_type=object_type, object_ids=[object_id]):
        return False
    record_private_access_use(account=account, family_group=family_group, object_type=object_type, object_ids=[object_id])
    return True


def record_private_access_use(*, account, family_group, object_type, object_ids, action="view"):
    ids = {str(i) for i in object_ids}
    rows = list(
        _grant_queryset(
            account=account,
            family_group=family_group,
            object_type=object_type,
            action=action,
            include_record_grants=True,
        )
    )
    # Each request's own log shows only the records it opened (its member's).
    for row in rows:
        used = _covered([row], ids)
        if not used:
            continue
        # One entry per look: a page that loads a list and a record in the same moment
        # used to log two. The same person reading the same records under the same request within a minute
        # is the same look.
        recent = AuditRecord.objects.filter(
            family_group=family_group, object_type="PrivateAccessRequest", object_id=str(row.id), actor=account,
            action=f"private_access.{action}", created_at__gte=timezone.now() - datetime.timedelta(minutes=1),
        ).values_list("after", flat=True)
        if any(sorted(used) == (r or {}).get("object_ids") for r in recent):
            continue
        record_audit(
            department="D13",
            action=f"private_access.{action}",
            summary=f"Private record {action}: {object_type}",
            actor=account,
            family_group=family_group,
            object_type="PrivateAccessRequest",
            object_id=str(row.id),
            after={"resource_type": object_type, "object_ids": sorted(used)},
        )


def _account_for(person):
    return UserAccount.objects.filter(person=person, is_active=True, realm="family").first()


def _stewards() -> set:
    return {str(x) for x in ConsoleOffice.objects.filter(steward__isnull=False).values_list("steward_id", flat=True)}


def answerer_ids(row) -> set[str]:
    """Who answers a request about the member.

    Adults answer for themselves. For a child, their parents answer. The steward
    never answers, because they would be approving the console's own access.
    """
    subject = row.subject
    if not is_minor(subject):
        return {str(subject.id)} - _stewards()
    from apps.departments.families.genealogy import parents_of

    parents = {p["person"]["id"] for p in parents_of(family_group=row.family_group, person_id=subject.id)}
    return parents - _stewards()


def speaks_for(row, actor) -> bool:
    return actor is not None and str(actor.person_id) in answerer_ids(row)


def _answerer_accounts(row):
    return list(UserAccount.objects.filter(person_id__in=answerer_ids(row), is_active=True, realm="family"))


def _subject_unavailable(person):
    if person.is_deceased:
        return True
    return (
        person.incapacity_notes.filter(
            kind__in=["prolonged", "legally_established"]
        ).exists()
        if hasattr(person, "incapacity_notes")
        else False
    )


def _audit(row, actor, action, after=None):
    audit = record_audit(
        department="D13",
        action=f"private_access.{action}",
        summary=f"Private access {action}: {row.resource_type}",
        actor=actor,
        family_group=row.family_group,
        object_type="PrivateAccessRequest",
        object_id=str(row.id),
        after=after or {},
    )
    row.audit_record = audit
    row.save(update_fields=["audit_record", "updated_at"])


def _notify(recipient, title, body, family_group, priority=None):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    if recipient is None:
        return
    create_notification(
        recipient=recipient,
        department="D13",
        title=title,
        body=body,
        family_group=family_group,
        priority=priority or Notification.Priority.NORMAL,
        source_object_type="PrivateAccessRequest",
        locked_preview="Private access update",
    )


def _eligible_voters(row):
    from apps.departments.families.models import FamilyMembership
    from apps.departments.governance.models import IncapacityNote

    steward_ids = set(
        ConsoleOffice.objects.filter(steward__isnull=False).values_list("steward_id", flat=True)
    )
    stewarded = set(
        ConsoleOffice.objects.filter(steward__isnull=False).values_list("steward_id", flat=True)
    )
    eligible = []
    candidates = UserAccount.objects.filter(
        is_active=True,
        realm="family",
        is_console_holder=False,
        person__family_memberships__family_group_id=row.family_group_id,
        person__family_memberships__status=FamilyMembership.MembershipStatus.ACTIVE,
        person__family_memberships__is_archived=False,
    ).select_related("person").distinct()
    for account in candidates:
        if account.person_id == row.subject_id or str(account.person_id) in answerer_ids(row):
            continue
        if account.person_id in steward_ids or account.person_id in stewarded:
            continue
        if is_minor(account.person):
            continue
        if IncapacityNote.objects.filter(
            person=account.person, kind__in=["prolonged", "legally_established"]
        ).exists():
            continue
        eligible.append(account)
    return eligible


def _grant_hours():
    return int(_settings()["grant_hours"])


def _create_grant(row, actor, level, method, notify=None):
    now = timezone.now()
    if not row.resource_id and not row.chosen_ids:
        # "All of theirs" means what they have now: fix the list, so a record added (or a chat
        # they're added to) during the grant never joins it. "-" stands for "nothing at all".
        from .private_records import shareable

        # The person deciding (the member, a parent, or the family vote) shares only what they may.
        found = shareable(row.resource_type, row.subject, row.family_group, actor if method == "member_consent" else None)
        ids = sorted(str(i) for i in found[0].values_list("id", flat=True)) if found else []
        row.chosen_ids = ids or ["-"]
        row.shared_all = True
        row.save(update_fields=["chosen_ids", "shared_all", "updated_at"])
    grant = EmergencyAccessGrant.objects.create(
        family_group=row.family_group,
        requested_by=row.requester,
        department=row.department,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        justification=row.reason,
        verification_method=f"{method}:{level}",
        starts_at=now,
        expires_at=now + datetime.timedelta(hours=_grant_hours()),
    )
    grant.audit_record = record_audit(
        department="D13",
        action="emergency_access.granted",
        summary=f"Private access granted to {row.resource_type} by {actor.username}",
        actor=actor,
        family_group=row.family_group,
        object_type="EmergencyAccessGrant",
        object_id=str(grant.id),
        after={
            "department": row.department,
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "justification": row.reason,
            "verification_method": grant.verification_method,
            "expires_at": grant.expires_at.isoformat(),
        },
    )
    grant.save(update_fields=["audit_record", "updated_at"])
    row.grant = grant
    row.status = PrivateAccessRequest.Status.APPROVED
    row.access_level = level
    row.decided_at = now
    row.decided_by = actor
    row.save(
        update_fields=["grant", "status", "access_level", "decided_at", "decided_by", "updated_at"]
    )
    for recipient in notify or []:
        _notify(
            recipient,
            "Private access granted",
            f"Access to {row.resource_type} is open until {grant.expires_at:%d %b %Y %H:%M}.",
            row.family_group,
        )
    return grant


def create_request(*, actor, family_group, subject, resource_type, resource_id, reason, access_level, is_emergency=False):
    if not is_console_office(actor):
        raise PermissionDeniedError("Only the console office can request private access.")
    scope = resource_scope(resource_type)
    if scope is None:
        raise ValidationPlatformError("Private access cannot be requested for this area.")
    if subject is None or not (reason or "").strip():
        raise ValidationPlatformError("subject and reason are required.")
    if str(subject.id) in _stewards():
        # The console can't be used to reach the steward's own private records (§4).
        raise PermissionDeniedError("The console can't ask for the steward's own private records.")
    if access_level != PrivateAccessRequest.AccessLevel.VIEW:
        raise ValidationPlatformError("Private access is read-only: access_level must be view.")
    from apps.platform.authz.services import has_active_membership

    from apps.departments.families.models import FamilyMembership

    died_a_member = subject.is_deceased and FamilyMembership.objects.filter(
        person=subject, family_group=family_group, status=FamilyMembership.MembershipStatus.DECEASED
    ).exists()
    if not (has_active_membership(person=subject, family_group=family_group) or died_a_member):
        raise ValidationPlatformError("The record owner must belong to this family.")
    from .private_records import owned_ids

    record = (resource_id or "").strip()
    if record and not owned_ids(scope[1], subject, family_group, [record]):
        raise ValidationPlatformError("Ask for an area; the member chooses which records to share.")
    config = _settings()
    answer_hours = config.get("emergency_answer_hours", 12) if is_emergency else config.get("answer_hours", 72)
    row = PrivateAccessRequest.objects.create(
        family_group=family_group,
        requester=actor,
        subject=subject,
        department=scope[0],
        resource_type=scope[1],
        resource_id=(resource_id or "").strip(),
        reason=reason.strip(),
        access_level=access_level,
        is_emergency=bool(is_emergency),
        # The member answers by then; after it the console may put it to a family vote.
        deadline_at=timezone.now() + datetime.timedelta(hours=int(answer_hours)),
    )
    _audit(row, actor, "requested", {"access_level": access_level, "reason": row.reason})
    if subject.is_deceased:
        # Nobody can answer for someone who has died: straight to a family vote (§5).
        _audit(row, actor, "deceased_straight_to_vote")
        return open_vote(row=row, actor=actor)
    child = is_minor(subject)
    for account in _answerer_accounts(row):
        _notify(
            account,
            "Console access request" + (f" about {subject.display_name}" if child else ""),
            f"The family affairs manager has asked to {access_level} "
            + (f"a {row.resource_type} of {subject.display_name}, your child. You answer for them. " if child else f"a {row.resource_type}. ")
            + f"Reason: {row.reason}",
            family_group,
        )
    return row


def member_records(*, row, actor, q=""):
    """The member's own records in the requested area, for ticking which to share (newest first)."""
    from .private_records import shareable

    if not speaks_for(row, actor):
        raise PermissionDeniedError("Only the member, or a parent for a child, can see this list.")
    found = shareable(row.resource_type, row.subject, row.family_group, actor)
    if found is None:
        return [], None
    qs, title_field, date_field = found
    if q:
        qs = qs.filter(**{f"{title_field}__icontains": q})
    if row.resource_id:
        qs = qs.filter(id=row.resource_id)
    return qs.order_by(f"-{date_field}", "-id"), (title_field, date_field)


def decide_consent(*, row, actor, decision, chosen=None, reason=""):
    """The member's answer: "view" shares everything asked for (the one record, or all of theirs
    in the area), "some" shares only the records ticked, "refuse" says no (with a reason)."""
    if row.kind != PrivateAccessRequest.Kind.CONSENT or row.status != PrivateAccessRequest.Status.PENDING:
        raise ValidationPlatformError("This request is not awaiting the member.")
    if not speaks_for(row, actor):
        raise PermissionDeniedError("Only the member, or a parent for a child, can answer this request.")
    if decision == "refuse":
        row.status = PrivateAccessRequest.Status.REJECTED
        row.decided_at = timezone.now()
        row.decided_by = actor
        row.refusal_reason = (reason or "").strip()[:2000]
        row.save(update_fields=["status", "decided_at", "decided_by", "refusal_reason", "updated_at"])
        _audit(row, actor, "refused", {"reason": row.refusal_reason})
        _notify(row.requester, "Private access refused", f"Access to {row.resource_type} was refused."
                + (f" Reason: {row.refusal_reason}" if row.refusal_reason else ""), row.family_group)
        return row
    if decision == "some":
        from .private_records import shareable

        picked = [str(i) for i in (chosen or [])]
        if not picked:
            raise ValidationPlatformError("Tick at least one record to share, or refuse.")
        found = shareable(row.resource_type, row.subject, row.family_group, actor)
        mine = {str(i) for i in found[0].filter(id__in=picked).values_list("id", flat=True)} if found else set()
        if mine != set(picked):
            raise ValidationPlatformError("You can only share your own records from this area.")
        row.chosen_ids = sorted(mine)
        row.save(update_fields=["chosen_ids", "updated_at"])
        decision = PrivateAccessRequest.AccessLevel.VIEW
    elif decision != PrivateAccessRequest.AccessLevel.VIEW:
        raise ValidationPlatformError("decision must be refuse, view or some. Private access is read-only.")
    _create_grant(
        row,
        actor,
        decision,
        "member_consent",
        notify=[row.requester, *_answerer_accounts(row)],
    )
    _audit(row, actor, "consented", {"access_level": decision, "answered_for_child": actor.person_id != row.subject_id,
                                     "shared": len(row.chosen_ids) if row.chosen_ids else "all asked for"})
    return row


def can_open_vote(row, actor) -> bool:
    """A family vote may decide when the member refused, didn't answer in time, or can't answer. Never before the member has had their chance."""
    if actor is None or not is_console_office(actor) or row.requester_id != actor.id or row.kind != PrivateAccessRequest.Kind.CONSENT:
        return False
    now = timezone.now()
    if row.status == PrivateAccessRequest.Status.REJECTED:
        # Within 14 days of the refusal: an old "no" isn't reopened months later.
        recent = row.decided_at is not None and now - row.decided_at <= datetime.timedelta(days=REFUSAL_VOTE_DAYS)
        return recent and bool(row.decided_by_id) and str(getattr(row.decided_by, "person_id", "")) in answerer_ids(row)
    if row.status == PrivateAccessRequest.Status.PENDING:
        deadline = row.deadline_at or (row.created_at + datetime.timedelta(hours=int(_settings().get("answer_hours", 72))))
        return deadline <= now or _subject_unavailable(row.subject)
    return False


REFUSAL_VOTE_DAYS = 14


def add_objection(*, row, actor, objection):
    if not speaks_for(row, actor):
        raise PermissionDeniedError("Only the member, or a parent for a child, can object.")
    if row.kind != PrivateAccessRequest.Kind.VOTE or row.status != PrivateAccessRequest.Status.VOTE:
        raise ValidationPlatformError("There is no open vote on this request.")
    row.objection = (objection or "").strip()
    row.save(update_fields=["objection", "updated_at"])
    _audit(row, actor, "objection", {"objection": row.objection})
    for voter in ApprovalAssignment.objects.filter(
        request_id=row.approval_request_id, is_active=True
    ):
        _notify(
            voter.assignee,
            "Objection to private access vote",
            f"The member objected: {row.objection or 'No reason given'}",
            row.family_group,
        )
    return row


def open_vote(*, row, actor):
    if not is_console_office(actor) or row.requester_id != actor.id:
        raise PermissionDeniedError("Only the requester can open a family vote.")
    if not can_open_vote(row, actor):
        raise ValidationPlatformError(
            "A vote can be opened once the member has refused, or hasn't answered by "
            + (f"{row.deadline_at:%d %b %Y %H:%M}." if row.deadline_at else "the deadline.")
        )
    # A vote decides the whole area, view only: voters can't see the records to choose among them.
    row.chosen_ids = []
    # Parents answering for a child sit the vote out too: it is about their answer.
    voters = _eligible_voters(row)
    config = _settings()
    hours = config["emergency_window_hours"] if row.is_emergency else config["window_hours"]
    deadline = timezone.now() + datetime.timedelta(hours=int(hours))
    policy, _ = ApprovalPolicy.objects.get_or_create(
        family_group=row.family_group,
        department="D13",
        code="private_record_vote",
        version=1,
        defaults={
            "name": "Private record access vote",
            "decision_model": "majority",
            "definition": {
                "min_approvals": int(config["min_approvals"]),
                "majority": config["majority"],
            },
        },
    )
    approval = ApprovalRequest.objects.create(
        family_group=row.family_group,
        department="D13",
        policy=policy,
        policy_version=1,
        title=f"Private access to {row.resource_type}",
        summary=row.reason,
        requester=row.requester,
        status=ApprovalRequest.Status.IN_REVIEW,
        source_object_type="PrivateAccessRequest",
        source_object_id=str(row.id),
        deadline_at=deadline,
        is_emergency=row.is_emergency,
        emergency_justification=row.reason if row.is_emergency else "",
        requires_retrospective_review=True,
        metadata={"submitted_at": timezone.now().isoformat(), "private_access_id": str(row.id)},
    )
    for voter in voters:
        ApprovalAssignment.objects.create(
            request=approval,
            assignee=voter,
            assigned_by=actor,
            reason="Active adult family member with a family app account",
        )
    row.kind = PrivateAccessRequest.Kind.VOTE
    row.status = PrivateAccessRequest.Status.VOTE
    row.access_level = PrivateAccessRequest.AccessLevel.VIEW
    row.deadline_at = deadline
    row.approval_request_id = approval.id
    row.save(
        update_fields=["kind", "status", "access_level", "deadline_at", "approval_request_id", "chosen_ids", "updated_at"]
    )
    _audit(row, actor, "vote_opened", {"eligible_voters": len(voters)})
    for answerer in _answerer_accounts(row):
        _notify(
            answerer,
            "Family vote on your private record" if answerer.person_id == row.subject_id
            else f"Family vote on {row.subject.display_name}'s private record",
            f"A vote is open until {deadline:%d %b %Y %H:%M} about console access to a {row.resource_type}.",
            row.family_group,
        )
    for voter in voters:
        _notify(
            voter,
            "Private access vote",
            f"Vote on console access to a {row.resource_type}. Reason: {row.reason}"
            + (f" The member refused: {row.refusal_reason}" if row.refusal_reason else ""),
            row.family_group,
        )
    return row


def _vote_counts(row):
    approval = ApprovalRequest.objects.get(id=row.approval_request_id)
    voter_ids = set(
        ApprovalAssignment.objects.filter(request=approval, is_active=True).values_list(
            "assignee_id", flat=True
        )
    )
    decisions = ApprovalDecision.objects.filter(request=approval, actor_id__in=voter_ids)
    submitted_at = (approval.metadata or {}).get("submitted_at")
    if submitted_at:
        decisions = decisions.filter(created_at__gte=submitted_at)
    latest = {}
    for decision in decisions.order_by("created_at"):
        latest[decision.actor_id] = decision.decision
    approvals = sum(
        1 for value in latest.values() if value in {"approve", "conditional", "partial"}
    )
    rejections = sum(1 for value in latest.values() if value == "reject")
    total = len(voter_ids)
    return total, approvals, rejections, total - len(latest)


def _finish_vote(row, outcome):
    config = _settings()
    actor = UserAccount.objects.filter(id=row.decided_by_id).first() if row.decided_by_id else row.requester
    if outcome == "approved":
        _create_grant(row, actor, PrivateAccessRequest.AccessLevel.VIEW, "family_vote", notify=[row.requester, *_answerer_accounts(row)])
        _audit(row, actor, "vote_passed")
    else:
        row.status = (
            PrivateAccessRequest.Status.EXPIRED
            if outcome == "expired"
            else PrivateAccessRequest.Status.REJECTED
        )
        row.decided_at = timezone.now()
        row.save(update_fields=["status", "decided_at", "updated_at"])
        _audit(row, actor, f"vote_{outcome}")
        body = (f"The vote on {row.resource_type} reached its deadline without passing." if outcome == "expired"
                else f"The vote on {row.resource_type} did not pass.")
        _notify(row.requester, "Private access vote closed", body, row.family_group)
    return row


def cast_vote(*, row, actor, decision, reason=""):
    if row.kind != PrivateAccessRequest.Kind.VOTE or row.status != PrivateAccessRequest.Status.VOTE:
        raise ValidationPlatformError("There is no open vote on this request.")
    if row.deadline_at and row.deadline_at <= timezone.now():
        return _finish_vote(row, "expired")
    approval = ApprovalRequest.objects.get(id=row.approval_request_id)
    if not ApprovalAssignment.objects.filter(request=approval, assignee=actor, is_active=True).exists():
        raise PermissionDeniedError("You are not eligible to vote on this request.")
    row.decided_by = actor
    row.save(update_fields=["decided_by", "updated_at"])
    record_decision(
        request=approval,
        actor=actor,
        decision=decision,
        reason=reason,
    )
    total, approvals, rejections, pending = _vote_counts(row)
    config = _settings()
    min_approvals = int(config["min_approvals"])
    majority = float(config["majority"])
    if approvals >= min_approvals and approvals > total * majority:
        return _finish_vote(row, "approved")
    if approvals + pending < min_approvals or approvals + pending <= total * majority:
        return _finish_vote(row, "rejected")
    return row


def revoke(*, row, actor):
    if row.status != PrivateAccessRequest.Status.APPROVED or row.grant is None:
        raise ValidationPlatformError("This access is not active.")
    if not speaks_for(row, actor):
        raise PermissionDeniedError("Only the member, or a parent for a child, can revoke this access.")
    now = timezone.now()
    row.grant.revoked_at = now
    row.grant.revoked_by = actor
    row.grant.save(update_fields=["revoked_at", "revoked_by", "updated_at"])
    row.status = PrivateAccessRequest.Status.REVOKED
    row.decided_at = now
    row.decided_by = actor
    row.save(update_fields=["status", "decided_at", "decided_by", "updated_at"])
    _audit(row, actor, "revoked")
    _notify(row.requester, "Private access revoked", f"Access to {row.resource_type} was revoked.", row.family_group)
    return row


def can_vote(*, row, actor):
    return bool(
        row.kind == PrivateAccessRequest.Kind.VOTE
        and row.status == PrivateAccessRequest.Status.VOTE
        and row.approval_request_id is not None
        and ApprovalAssignment.objects.filter(
            request_id=row.approval_request_id, assignee=actor, is_active=True
        ).exists()
    )


def _actor_label(account):
    from apps.surfaces.console import actor_label

    return actor_label(account)


def serialize(row, actor=None):
    # This request's own grant, never another request's (review finding).
    grant = row.grant if row.grant_id and row.grant.revoked_at is None and row.grant.expires_at > timezone.now() else None
    return {
        "id": str(row.id),
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "department": row.department,
        "reason": row.reason,
        "kind": row.kind,
        "status": row.status,
        "access_level": row.access_level,
        "is_emergency": row.is_emergency,
        "objection": row.objection,
        "refusal_reason": row.refusal_reason,
        "shared_count": len([i for i in row.chosen_ids if i != "-"]) if row.chosen_ids else None,
        "shared_all": row.shared_all,
        "deadline_at": row.deadline_at,
        "can_open_vote": can_open_vote(row, actor),
        "decided_at": row.decided_at,
        "subject_person_id": str(row.subject_id),
        "subject": row.subject.display_name,
        "requester": row.requester.username,
        # How the family sees the asker (the console's role, not "admin"), how long a share lasts, and
        # whether the objection is this person's own.
        "requester_label": _actor_label(row.requester),
        "grant_hours": _grant_hours(),
        "objection_is_mine": bool(actor is not None and speaks_for(row, actor)),
        "expires_at": grant.expires_at if grant else None,
        "can_answer": bool(
            actor is not None
            and speaks_for(row, actor)
            and row.kind == PrivateAccessRequest.Kind.CONSENT
            and row.status == PrivateAccessRequest.Status.PENDING
        ),
        "can_object": bool(
            actor is not None
            and speaks_for(row, actor)
            and row.kind == PrivateAccessRequest.Kind.VOTE
            and row.status == PrivateAccessRequest.Status.VOTE
        ),
        "can_revoke": bool(
            actor is not None
            and speaks_for(row, actor)
            and row.status == PrivateAccessRequest.Status.APPROVED
        ),
        "can_vote": can_vote(row=row, actor=actor) if actor is not None else False,
        "created_at": row.created_at,
    }


def visible_for(*, account, family_group):
    from apps.surfaces.console import manages_family

    qs = PrivateAccessRequest.objects.filter(family_group=family_group).select_related(
        "subject", "requester", "grant"
    )
    if manages_family(account, family_group):
        return qs
    assigned = ApprovalAssignment.objects.filter(assignee=account, is_active=True).values_list(
        "request_id", flat=True
    )
    from apps.departments.families.genealogy import children_of

    children = [c["person"]["id"] for c in children_of(family_group=family_group, person_id=account.person_id)]
    return qs.filter(Q(subject=account.person) | Q(subject_id__in=children) | Q(approval_request_id__in=assigned))


def request_activity(*, row):
    return AuditRecord.objects.filter(
        family_group=row.family_group,
        object_type="PrivateAccessRequest",
        object_id=str(row.id),
    ).order_by("-created_at")


def expire_open_requests(*, family_group=None):
    now = timezone.now()
    qs = PrivateAccessRequest.objects.filter(
        status=PrivateAccessRequest.Status.VOTE, deadline_at__lte=now
    )
    if family_group is not None:
        qs = qs.filter(family_group=family_group)
    expired = 0
    for row in qs:
        _finish_vote(row, "expired")
        expired += 1
    return expired
