"""Shared approval operations. Departments remain authoritative for rules."""

from __future__ import annotations

import hashlib
import json

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    ApprovalAssignment,
    ApprovalDecision,
    ApprovalDiscussion,
    ApprovalRequest,
)

# Decisions that close or materially change request status without multi-approver
# voting policy (Batch 8 / departmental policy depth still deferred).
_TERMINAL_STATUS = {
    ApprovalDecision.Decision.APPROVE: ApprovalRequest.Status.APPROVED,
    ApprovalDecision.Decision.REJECT: ApprovalRequest.Status.REJECTED,
    ApprovalDecision.Decision.RETURN: ApprovalRequest.Status.RETURNED,
    ApprovalDecision.Decision.CONDITIONAL: ApprovalRequest.Status.CONDITIONALLY_APPROVED,
    ApprovalDecision.Decision.PARTIAL: ApprovalRequest.Status.PARTIALLY_APPROVED,
}

# Statuses in which approvers may decide. A draft has not been submitted and a
# closed request is final (reconciliation defect D-4).
DECIDABLE_STATUSES = {
    ApprovalRequest.Status.SUBMITTED,
    ApprovalRequest.Status.IN_REVIEW,
    ApprovalRequest.Status.CLARIFICATION,
}

# Policy decision models where one approval decides the request. Every other
# model, including unknown values, is evaluated by _evaluate_policy, which falls
# back to unanimous (fail safe). Requests with no policy stay single-approver.
_SINGLE_APPROVER_MODELS = {"single"}
_VOTE_DECISIONS = {
    ApprovalDecision.Decision.APPROVE,
    ApprovalDecision.Decision.CONDITIONAL,
    ApprovalDecision.Decision.PARTIAL,
    ApprovalDecision.Decision.REJECT,
    ApprovalDecision.Decision.ABSTAIN,
}
_APPROVING = {
    ApprovalDecision.Decision.APPROVE,
    ApprovalDecision.Decision.CONDITIONAL,
    ApprovalDecision.Decision.PARTIAL,
}

_REASON_REQUIRED = {
    ApprovalDecision.Decision.REJECT,
    ApprovalDecision.Decision.RETURN,
    ApprovalDecision.Decision.ESCALATE,
}


def _decision_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def assert_not_self_approval(*, request: ApprovalRequest, actor) -> bool:
    """Separation of duties: requesters cannot approve their own requests.

    One exception: the console may decide its own
    request when it is the only one who can, because nobody else is assigned to it.
    Returns True when that exception applied, so the decision says so.
    """
    from apps.surfaces.console import same_human

    if request.requester_id == actor.id or same_human(request.requester, actor):
        if is_sole_console_approver(request=request, actor=actor):
            return True
        raise PermissionDeniedError(
            "Self-approval is prohibited. A requester cannot approve their own request."
        )
    return False


def is_sole_console_approver(*, request: ApprovalRequest, actor) -> bool:
    """The console is assigned and no one else (other than the person behind it) is."""
    from apps.surfaces.console import is_console_office, same_human

    if not is_console_office(actor) or (request.metadata or {}).get("family_vote"):
        return False
    assignees = [
        a.assignee for a in ApprovalAssignment.objects.filter(request=request, is_active=True).select_related("assignee")
    ]
    return any(a.id == actor.id for a in assignees) and all(same_human(a, actor) for a in assignees)


def is_active_assignee(*, request: ApprovalRequest, actor) -> bool:
    return ApprovalAssignment.objects.filter(
        request=request, assignee=actor, is_active=True
    ).exists()


def open_queue_for(*, account, family_group):
    """Requests awaiting a decision from this account, or from someone they're standing in for (A9). Excludes
    drafts and closed requests. Single definition used by the queue, widget and overview."""
    from .depth import waiting_for

    return waiting_for(account, family_group)


def request_audience(request: ApprovalRequest) -> list:
    """Accounts allowed to see activity about this request: the requester and
    its active approvers (the same people `can_view_request` admits)."""
    approvers = [
        a.assignee
        for a in ApprovalAssignment.objects.filter(request=request, is_active=True).select_related(
            "assignee"
        )
    ]
    return [request.requester, *approvers]


def _evaluate_policy(request: ApprovalRequest):
    """Return the status implied by the votes cast since the last submission:
    approved/rejected once decided, otherwise IN_REVIEW. None if no approvers."""
    policy = request.policy
    model = (policy.decision_model or "").strip().lower()
    definition = policy.definition or {}

    assignee_ids = set(
        ApprovalAssignment.objects.filter(request=request, is_active=True).values_list(
            "assignee_id", flat=True
        )
    )
    n = len(assignee_ids)
    if n == 0:
        return None

    since = (request.metadata or {}).get("submitted_at")
    decisions = ApprovalDecision.objects.filter(
        Q(actor_id__in=assignee_ids, on_behalf_of__isnull=True) | Q(on_behalf_of_id__in=assignee_ids),
        request=request,
        decision__in=[d.value for d in _VOTE_DECISIONS],
    )
    if since:
        decisions = decisions.filter(created_at__gte=since)
    latest = {}
    for d in decisions.order_by("created_at"):
        # Each approver counts once: their latest vote, whether they cast it or their stand-in did (A9).
        latest[d.on_behalf_of_id or d.actor_id] = d.decision

    approvals = sum(1 for v in latest.values() if v in _APPROVING)
    rejections = sum(1 for v in latest.values() if v == ApprovalDecision.Decision.REJECT)
    abstentions = sum(1 for v in latest.values() if v == ApprovalDecision.Decision.ABSTAIN)
    pending = n - len(latest)

    if model == "majority":
        approved = approvals > n / 2
        rejected = approvals + pending <= n / 2
    elif model == "quorum":
        try:
            quorum = int(definition.get("quorum", n))
        except (TypeError, ValueError):
            quorum = n
        quorum = max(1, min(quorum, n))
        approved = approvals >= quorum
        rejected = approvals + pending < quorum
    else:
        # unanimous, sequential, parallel, threshold, conditional and unknown
        # models: every approver must approve; abstention does not break it,
        # any rejection does. (Step ordering for "sequential" is not yet
        # enforced, reconciliation report §5 item 4.)
        approved = approvals >= 1 and approvals + abstentions == n
        rejected = rejections > 0

    if rejected:
        return ApprovalRequest.Status.REJECTED
    if approved:
        votes = set(latest.values())
        if ApprovalDecision.Decision.PARTIAL in votes:
            return ApprovalRequest.Status.PARTIALLY_APPROVED
        if ApprovalDecision.Decision.CONDITIONAL in votes:
            return ApprovalRequest.Status.CONDITIONALLY_APPROVED
        return ApprovalRequest.Status.APPROVED
    return ApprovalRequest.Status.IN_REVIEW


def can_view_request(*, request: ApprovalRequest, actor) -> bool:
    from .depth import is_standing_in, is_watcher

    return (request.requester_id == actor.id or is_active_assignee(request=request, actor=actor)
            or is_standing_in(request=request, actor=actor) or is_watcher(request=request, actor=actor))


def submit_request(*, request: ApprovalRequest, actor) -> ApprovalRequest:
    if request.requester_id != actor.id:
        raise PermissionDeniedError("Only the requester may submit this approval request.")
    if request.status not in {
        ApprovalRequest.Status.DRAFT,
        ApprovalRequest.Status.RETURNED,
    }:
        raise ValidationPlatformError("Request cannot be submitted from its current status.")
    # Enter review immediately so the unified queue can surface the request.
    # Multi-step departmental intake policies remain deferred.
    request.status = ApprovalRequest.Status.IN_REVIEW
    # Votes cast before a (re)submission no longer count.
    metadata = dict(request.metadata or {})
    metadata["submitted_at"] = timezone.now().isoformat()
    request.metadata = metadata
    request.save(update_fields=["status", "metadata", "updated_at"])
    if request.source_object_type == "PlaceRequest":  # an older screen sent it again: the request follows
        from apps.departments.places import requests as place_requests

        place_requests.sync_after_submit(request)
    record_audit(
        department=request.department,
        action="approval.submitted",
        summary=f"Approval request submitted: {request.title}",
        actor=actor,
        family_group=request.family_group,
        object_type="ApprovalRequest",
        object_id=str(request.id),
    )
    return request


def withdraw_request(*, request: ApprovalRequest, actor, reason: str = "") -> ApprovalRequest:
    """Requester withdrawal. History is preserved (status change only). Atomic, on the locked row."""
    if request.source_object_type == "HomeAsk" and (request.metadata or {}).get("answer_elsewhere"):
        from apps.departments.households import home_asks  # the ask itself is taken back, and this request with it

        home_asks.withdraw(account=actor, ask_id=request.source_object_id)
        request.refresh_from_db()
        return request
    with transaction.atomic():
        locked = ApprovalRequest.objects.select_for_update().filter(pk=request.pk).first()
        if locked is not None:
            request.status = locked.status
        return _withdraw_request(request=request, actor=actor, reason=reason)


def _withdraw_request(*, request: ApprovalRequest, actor, reason: str = "") -> ApprovalRequest:
    if request.requester_id != actor.id:
        raise PermissionDeniedError("Only the requester may withdraw this approval request.")
    if (request.metadata or {}).get("family_vote") and request.source_object_type in {"DecisionDispute", "AdminEditDispute", "FullLogRequest"}:
        raise ValidationPlatformError("A family vote on a dispute can't be called off.")
    if request.status in {
        ApprovalRequest.Status.APPROVED,
        ApprovalRequest.Status.REJECTED,
        ApprovalRequest.Status.WITHDRAWN,
        ApprovalRequest.Status.CLOSED,
        ApprovalRequest.Status.EXPIRED,
        ApprovalRequest.Status.EMERGENCY_APPROVED,
    }:
        raise ValidationPlatformError("This approval request can no longer be withdrawn.")
    request.status = ApprovalRequest.Status.WITHDRAWN
    metadata = dict(request.metadata or {})
    metadata["withdrawal"] = {
        "reason": (reason or "").strip(),
        "at": timezone.now().isoformat(),
        "by": str(actor.id),
    }
    request.metadata = metadata
    request.save(update_fields=["status", "metadata", "updated_at"])
    record_audit(
        department=request.department,
        action="approval.withdrawn",
        summary=f"Approval request withdrawn: {request.title}",
        actor=actor,
        family_group=request.family_group,
        object_type="ApprovalRequest",
        object_id=str(request.id),
        after=metadata["withdrawal"],
    )
    # Features that put records to a vote hear of it too.
    from . import hooks

    hooks.run(request)
    return request


_ANSWER_WORDS = {"approve": "approve it", "reject": "turn it down", "return": "send it back"}


def _words_for(allowed) -> str:
    words = [_ANSWER_WORDS.get(a, a) for a in allowed]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def record_decision(**kwargs) -> ApprovalDecision:
    """The decision, its chain link, status change and conditions are saved together, or not at all."""
    with transaction.atomic():
        # One decision at a time on a request, so two people deciding at once each see the other's.
        locked = ApprovalRequest.objects.select_for_update().filter(pk=kwargs["request"].pk).first()
        if locked is not None:
            kwargs["request"].status = locked.status
        return _record_decision(**kwargs)


def _record_decision(
    *,
    request: ApprovalRequest,
    actor,
    decision: str,
    reason: str = "",
    conditions: list | None = None,
    approved_components: list | None = None,
    step=None,
    on_behalf_of=None,
) -> ApprovalDecision:
    from . import chain, depth

    sole_approver = assert_not_self_approval(request=request, actor=actor)
    # Your own vote, or (A9) the vote of an approver you're standing in for while they're away.
    voter = depth.acting_for(request=request, actor=actor, on_behalf_of=on_behalf_of)
    stand_in = voter.id != actor.id

    if request.status not in DECIDABLE_STATUSES:
        if request.status == ApprovalRequest.Status.DRAFT:
            raise ValidationPlatformError("This approval request has not been submitted.")
        if request.source_object_type == "PlaceRequest":
            raise ValidationPlatformError("It was sent back. It waits for the person who asked."
                                          if request.status == ApprovalRequest.Status.RETURNED else "Already decided.")
        raise ValidationPlatformError("This approval request is not open for decisions.")

    try:
        decision_value = ApprovalDecision.Decision(decision)
    except ValueError as exc:
        raise ValidationPlatformError("Unsupported approval decision.") from exc
    # A request may allow only some answers (businesses, properties, deals): the rest are refused, wherever they come from.
    if (request.metadata or {}).get("answer_elsewhere"):
        raise ValidationPlatformError("Open the request itself to answer it.")
    allowed = (request.metadata or {}).get("decisions")
    if isinstance(allowed, list) and decision_value.value not in allowed:
        raise ValidationPlatformError("That answer isn't available for this request. You can " + _words_for(allowed) + ".")

    reason = (reason or "").strip()
    if decision_value in _REASON_REQUIRED and not reason:
        raise ValidationPlatformError(
            f"A reason is required for '{decision_value}' decisions."
        )

    if decision_value == ApprovalDecision.Decision.CONDITIONAL and not (conditions or []):
        raise ValidationPlatformError(
            "Conditional approval must identify at least one condition."
        )
    if decision_value == ApprovalDecision.Decision.PARTIAL and not (
        approved_components or []
    ):
        raise ValidationPlatformError(
            "Partial approval must identify the approved components."
        )

    # Inactivity must never silently result in approval, decisions are explicit only.
    payload = {
        "request_id": str(request.id),
        "actor_id": str(actor.id),
        "decision": decision_value.value,
        "reason": reason,
        "conditions": conditions or [],
        "approved_components": approved_components or [],
        "at": timezone.now().isoformat(),
    }
    if sole_approver:
        payload["own_request_sole_approver"] = True  # the §4 exception, kept on the record
    if stand_in:
        payload["on_behalf_of"] = str(voter.id)
    with transaction.atomic():
        decision_row = ApprovalDecision.objects.create(
            request=request,
            step=step,
            actor=actor,
            on_behalf_of=voter if stand_in else None,
            decision=decision_value.value,
            reason=reason,
            conditions=conditions or [],
            approved_components=approved_components or [],
            content_hash=_decision_hash(payload),
        )
        chain.append(decision_row)  # A9: every decision is a link in the family's chain
    if decision_value in _VOTE_DECISIONS:
        depth.clear_stale_conditions(request, voter)  # this vote replaces the approver's earlier one
    if decision_value == ApprovalDecision.Decision.CONDITIONAL:
        depth.add_conditions(request=request, decision=decision_row, conditions=conditions)

    multi_approver = request.policy_id is not None and (
        (request.policy.decision_model or "").strip().lower() not in _SINGLE_APPROVER_MODELS
    )
    new_status = _TERMINAL_STATUS.get(decision_value)
    if multi_approver and decision_value in _VOTE_DECISIONS:
        # The policy decides when enough approvers agree (reconciliation defect D-5).
        new_status = _evaluate_policy(request)
    elif decision_value == ApprovalDecision.Decision.ESCALATE:
        # Escalation routing policy is Batch 9, record the decision only.
        new_status = ApprovalRequest.Status.IN_REVIEW
    elif decision_value == ApprovalDecision.Decision.ABSTAIN:
        new_status = None
    elif decision_value in {
        ApprovalDecision.Decision.DELEGATE,
        ApprovalDecision.Decision.REASSIGN,
    }:
        # Full delegation/reassignment workflows remain deferred; decision is recorded.
        new_status = None

    # A9: an emergency (welfare only) needs one approval now; another approver reviews it within 7 days.
    # Only when there's another approver to review it afterwards; otherwise the normal rules apply.
    emergency = (request.is_emergency and request.department == depth.WELFARE
                 and decision_value == ApprovalDecision.Decision.APPROVE
                 and ApprovalAssignment.objects.filter(request=request, is_active=True)
                 .exclude(assignee_id__in=[voter.id, actor.id, request.requester_id]).exists())
    if emergency:
        new_status = ApprovalRequest.Status.EMERGENCY_APPROVED

    if new_status is not None:
        request.status = new_status
        request.save(update_fields=["status", "updated_at"])
    if emergency:
        depth.after_emergency_approval(request, voter)
    if stand_in:
        depth._notify(voter, request, f"Decided for you: {request.title}",
                      f"{depth._name(actor)} recorded '{decision_value.label}' as your stand-in.")

    record_audit(
        department=request.department,
        action=f"approval.decision.{decision_value.value}",
        summary=f"Approval decision '{decision_value.value}' on {request.title}",
        actor=actor,
        family_group=request.family_group,
        object_type="ApprovalDecision",
        object_id=str(decision_row.id),
        after=payload,
    )
    # Activity feed is distinct from audit; publish a permission-scoped event.
    from apps.platform.activity.services import publish_activity_event

    publish_activity_event(
        family_group=request.family_group,
        department=request.department,
        event_type=f"approval.{decision_value.value}",
        title=f"Approval {decision_value.value}: {request.title}",
        summary=reason or f"Decision recorded by {actor.username}",
        actor=actor,
        source_object_type="ApprovalRequest",
        source_object_id=str(request.id),
        importance="high" if decision_value in _REASON_REQUIRED else "normal",
        status=request.status,
        required_permissions=["d01.approvals.act"],
        create_audit=False,
        # Only people who can open the request see this (reconciliation defect D-1).
        audience=request_audience(request),
    )
    # Features that put records to a vote finish them here.
    from . import hooks

    hooks.run(request)
    return decision_row


def visible_discussions_queryset(*, request: ApprovalRequest, actor):
    """Role-based discussion visibility (spec §10.11)."""
    from .depth import is_standing_in

    qs = ApprovalDiscussion.objects.filter(request=request).select_related("author")
    deciding = is_active_assignee(request=request, actor=actor) or is_standing_in(request=request, actor=actor)
    if request.requester_id == actor.id and not deciding:
        return qs.filter(visibility=ApprovalDiscussion.Visibility.REQUESTER)
    if deciding:
        return qs.filter(
            visibility__in=[
                ApprovalDiscussion.Visibility.REQUESTER,
                ApprovalDiscussion.Visibility.APPROVER,
            ]
        )
    # Observers / others: no discussion access until observation roles are defined.
    return qs.none()


def add_discussion(
    *,
    request: ApprovalRequest,
    actor,
    body: str,
    visibility: str,
) -> ApprovalDiscussion:
    body = (body or "").strip()
    if not body:
        raise ValidationPlatformError("Discussion body is required.")
    try:
        visibility_value = ApprovalDiscussion.Visibility(visibility)
    except ValueError as exc:
        raise ValidationPlatformError("Invalid discussion visibility.") from exc

    is_requester = request.requester_id == actor.id
    is_assignee = is_active_assignee(request=request, actor=actor)
    if not is_requester and not is_assignee:
        raise PermissionDeniedError("Not authorised to discuss this approval request.")

    if visibility_value == ApprovalDiscussion.Visibility.APPROVER and not is_assignee:
        raise PermissionDeniedError(
            "Only assignees may post approver-deliberation messages."
        )
    if visibility_value == ApprovalDiscussion.Visibility.OBSERVER:
        raise ValidationPlatformError(
            "Observer discussion visibility is not enabled until observation roles are defined."
        )
    if visibility_value == ApprovalDiscussion.Visibility.REQUESTER and not (
        is_requester or is_assignee
    ):
        raise PermissionDeniedError("Not authorised for requester-facing discussion.")

    message = ApprovalDiscussion.objects.create(
        request=request,
        author=actor,
        visibility=visibility_value.value,
        body=body,
    )
    if visibility_value == ApprovalDiscussion.Visibility.REQUESTER:
        # Clarification thread may move the request into clarification status.
        if request.status == ApprovalRequest.Status.IN_REVIEW and is_assignee:
            request.status = ApprovalRequest.Status.CLARIFICATION
            request.save(update_fields=["status", "updated_at"])
    record_audit(
        department=request.department,
        action="approval.discussion.added",
        summary=f"Discussion message on {request.title}",
        actor=actor,
        family_group=request.family_group,
        object_type="ApprovalDiscussion",
        object_id=str(message.id),
        after={"visibility": visibility_value.value},
    )
    return message


def serialize_discussion(message: ApprovalDiscussion) -> dict:
    return {
        "id": str(message.id),
        "visibility": message.visibility,
        "body": message.body,
        "author": message.author.username,
        "created_at": message.created_at,
    }
