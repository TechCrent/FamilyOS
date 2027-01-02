"""Family votes.

One way to put a question to the family, used by disputes over admin edits and by
requests to see the full log. Private-access votes keep their own flow in
private_access.py, with the same voters and thresholds.

- Voters: active adult family members with a family app account, who aren't
  recorded as incapacitated. The console account never votes.
- The steward votes as a member, except where a vote would give the console access
  (the caller passes exclude_steward=True).
- Anyone sits out a vote about their own records (the caller passes their people).
- Passing: more than half of the voters approve, with at least the minimum number of
  approvals. A vote ends early once its result can't change, and lapses at its deadline.

A vote is an approval request with one assignment per voter, so it shows in each
voter's approvals queue. Deciding it there or through the feature's own endpoint counts
the same, because the approvals engine hands every decision back here.
"""

from __future__ import annotations

import datetime

from django.conf import settings
from django.utils import timezone

from apps.platform.approvals import hooks
from apps.platform.approvals.models import ApprovalAssignment, ApprovalDecision, ApprovalPolicy, ApprovalRequest

APPROVING = {"approve", "conditional", "partial"}

STEWARD_SITS_OUT = "You run the console, so you don't vote on this one."

APPROVED, REJECTED, EXPIRED = "approved", "rejected", "expired"


def _settings():
    return settings.PRIVATE_ACCESS_VOTE_SETTINGS


def eligible_voters(family_group, *, exclude_person_ids=(), exclude_steward=False) -> list:
    from apps.departments.families.models import FamilyMembership
    from apps.departments.governance.models import IncapacityNote
    from apps.platform.identity.models import ConsoleOffice, UserAccount

    from apps.departments.families.life_status import is_recorded_incapacitated

    from .authority import is_minor

    excluded = {str(p) for p in exclude_person_ids if p}
    if exclude_steward:
        excluded |= {str(s) for s in ConsoleOffice.objects.filter(steward__isnull=False).values_list("steward_id", flat=True)}
    candidates = UserAccount.objects.filter(
        is_active=True,
        realm="family",
        is_console_holder=False,
        person__family_memberships__family_group=family_group,
        person__family_memberships__status=FamilyMembership.MembershipStatus.ACTIVE,
        person__family_memberships__is_archived=False,
    ).select_related("person").distinct()
    out = []
    for account in candidates:
        if str(account.person_id) in excluded or is_minor(account.person):
            continue
        if IncapacityNote.objects.filter(person=account.person, kind__in=["prolonged", "legally_established"]).exists():
            continue
        if is_recorded_incapacitated(account.person):
            continue
        out.append(account)
    return out


def open_vote(*, family_group, department: str, code: str, name: str, title: str, summary: str, requester,
              source_type: str, source_id: str, exclude_person_ids=(), exclude_steward=False, hours=None) -> ApprovalRequest:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    config = _settings()
    deadline = timezone.now() + datetime.timedelta(hours=int(hours or config["window_hours"]))
    policy, _ = ApprovalPolicy.objects.get_or_create(
        family_group=family_group, department=department, code=code, version=1,
        defaults={"name": name, "decision_model": "majority",
                  "definition": {"min_approvals": int(config["min_approvals"]), "majority": config["majority"]}},
    )
    approval = ApprovalRequest.objects.create(
        family_group=family_group, department=department, policy=policy, policy_version=1, title=title[:255],
        summary=summary, requester=requester, status=ApprovalRequest.Status.IN_REVIEW,
        source_object_type=source_type, source_object_id=str(source_id), deadline_at=deadline,
        metadata={"submitted_at": timezone.now().isoformat(), "family_vote": True},
    )
    voters = [v for v in eligible_voters(family_group, exclude_person_ids=exclude_person_ids, exclude_steward=exclude_steward)
              if v.id != requester.id]
    for voter in voters:
        ApprovalAssignment.objects.create(request=approval, assignee=voter, assigned_by=requester,
                                          reason="Active adult family member with a family app account")
        create_notification(recipient=voter, department=department, family_group=family_group,
                            title=f"Family vote: {title}"[:255], body=f"{summary}\nVoting closes {deadline:%d %b %Y %H:%M}.",
                            locked_preview="A family vote is open", source_object_type="ApprovalRequest",
                            source_object_id=str(approval.id), tag=Notification.Tag.VOTES)
    if exclude_steward:
        # Whoever runs the console sits this one out: they are told why, or it looks as if they were missed.
        told = {v.id for v in voters} | {requester.id}
        for steward in eligible_voters(family_group, exclude_person_ids=exclude_person_ids):
            if steward.id not in told:
                create_notification(recipient=steward, department=department, family_group=family_group,
                                    title=f"Family vote: {title}"[:255], body=f"{STEWARD_SITS_OUT}\nVoting closes {deadline:%d %b %Y %H:%M}.",
                                    locked_preview="A family vote is open", tag=Notification.Tag.VOTES, metadata={"opens_nothing": True})
    return approval


def tally(approval: ApprovalRequest) -> tuple[int, int, int, int]:
    """(voters, approvals, rejections, not yet voted). Each voter counts once: their latest vote."""
    voter_ids = set(ApprovalAssignment.objects.filter(request=approval, is_active=True).values_list("assignee_id", flat=True))
    decisions = ApprovalDecision.objects.filter(request=approval, actor_id__in=voter_ids)
    since = (approval.metadata or {}).get("submitted_at")
    if since:
        decisions = decisions.filter(created_at__gte=since)
    latest = {}
    for d in decisions.order_by("created_at"):
        latest[d.actor_id] = d.decision
    approvals = sum(1 for v in latest.values() if v in APPROVING)
    rejections = sum(1 for v in latest.values() if v == "reject")
    return len(voter_ids), approvals, rejections, len(voter_ids) - len(latest)


def outcome(approval: ApprovalRequest) -> str | None:
    """The result once it can't change, else None. Past the deadline, a vote that hasn't passed lapses."""
    config = _settings()
    total, approvals, _, pending = tally(approval)
    need, majority = int(config["min_approvals"]), float(config["majority"])
    if approvals >= need and approvals > total * majority:
        return APPROVED
    if approvals + pending < need or approvals + pending <= total * majority:
        return REJECTED
    if approval.deadline_at and approval.deadline_at <= timezone.now():
        return EXPIRED
    return None


def settle(approval: ApprovalRequest) -> str | None:
    """Close the vote if its result is known, and fix the request's status to match."""
    if approval.status in (ApprovalRequest.Status.WITHDRAWN, ApprovalRequest.Status.CLOSED):
        return None  # called off: a late hook must not bring it back to life
    result = outcome(approval)
    if result is None:
        if approval.status != ApprovalRequest.Status.IN_REVIEW:
            approval.status = ApprovalRequest.Status.IN_REVIEW
            approval.save(update_fields=["status", "updated_at"])
        return None
    status = {APPROVED: ApprovalRequest.Status.APPROVED, REJECTED: ApprovalRequest.Status.REJECTED,
              EXPIRED: ApprovalRequest.Status.EXPIRED}[result]
    if approval.status != status:
        approval.status = status
        approval.save(update_fields=["status", "updated_at"])
    return result


def cast(*, approval: ApprovalRequest, actor, decision: str, reason: str = "") -> str | None:
    """Vote. The approvals engine checks the voter is assigned and hands the result to the feature."""
    from apps.platform.approvals.services import record_decision

    if decision not in {"approve", "reject", "abstain"}:
        from apps.platform.common.exceptions import ValidationPlatformError

        raise ValidationPlatformError("Vote approve, reject or abstain.")
    record_decision(request=approval, actor=actor, decision=decision, reason=reason)
    approval.refresh_from_db()
    return outcome(approval)


def summary(approval: ApprovalRequest | None) -> dict | None:
    if approval is None:
        return None
    total, approvals, rejections, pending = tally(approval)
    return {"approval_request_id": str(approval.id), "status": approval.status,
            "deadline_at": approval.deadline_at.isoformat() if approval.deadline_at else None,
            "voters": total, "approvals": approvals, "rejections": rejections, "not_voted": pending}


def on_decided(source_type: str):
    """Register what happens when a vote about `source_type` is decided: fn(approval, result)."""
    def wrap(fn):
        def handler(approval):
            result = settle(approval)
            if result is not None:
                fn(approval, result)
        hooks.register(source_type, handler)
        return fn
    return wrap
