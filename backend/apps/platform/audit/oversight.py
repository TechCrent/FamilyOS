"""Members watching the administrator.

Disputes: a member who disagrees with something the console did flags it. The
console keeps it, with a reason, or undoes it. If the member still disagrees, they
call a family vote, and the outcome stands. Approving the vote means "undo it".
The steward sits out, because the edit is theirs.

The full log: a member asks to read the whole log. The administrator approves,
or, after a refusal or no answer for a day, the member calls a family vote. Either
way the whole log opens to them for 24 hours.

Each step is written to the log and tells the people involved.
"""

from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.utils import timezone

from apps.platform.authz import family_vote
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification
from apps.surfaces.console import actor_label, is_console_office

from .models import AdminEditDispute, AuditRecord, FullLogRequest
from .services import record_audit

log = logging.getLogger(__name__)

FULL_LOG_HOURS = 24
NO_ANSWER_HOURS = 24  # after this long without an answer, the member may call a vote


def _console_accounts():
    from apps.platform.identity.models import UserAccount

    return list(UserAccount.objects.filter(is_active=True, is_console_holder=True))


def _tell(accounts, *, family_group, title, body="", source_type="", source_id="", tag=Notification.Tag.FAMILY):
    for account in accounts:
        if account is None:
            continue
        create_notification(recipient=account, department="D01", family_group=family_group, title=title[:255], body=body,
                            locked_preview="Family oversight", source_object_type=source_type,
                            source_object_id=str(source_id), tag=tag)


def _log(actor, family_group, action, summary, obj, after=None):
    record_audit(department="D01", action=action, summary=summary, actor=actor, family_group=family_group,
                 object_type=type(obj).__name__, object_id=str(obj.id), after=after)


def by_console(entry: AuditRecord) -> bool:
    return bool(entry.actor_id and entry.actor.is_console_holder)


# ---------------------------------------------------------------- disputes

def raise_dispute(*, account, family_group, entry: AuditRecord, reason: str) -> AdminEditDispute:
    from .sealing import readable

    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why you disagree.")
    if is_console_office(account):
        raise PermissionDeniedError("The administrator can't dispute their own changes.")
    if entry.family_group_id != family_group.id or not by_console(entry):
        raise ValidationPlatformError("Only the administrator's changes can be disputed.")
    if not readable([entry], account=account, family_group=family_group):
        raise PermissionDeniedError("You can't see this change.")
    if AdminEditDispute.objects.filter(entry=entry, raised_by=account).exclude(
        status__in=[AdminEditDispute.Status.UNDONE, AdminEditDispute.Status.DISMISSED]
    ).exists():
        raise ValidationPlatformError("You've already disputed this change.")
    row = AdminEditDispute.objects.create(family_group=family_group, entry=entry, raised_by=account, reason=reason)
    _log(account, family_group, "dispute.raised", f"Disputed an administrator change: {entry.summary}", row, {"reason": reason})
    _tell(_console_accounts(), family_group=family_group, title=f"Disputed: {entry.summary}",
          body=f"{actor_label(account)} disagrees: {reason}\nKeep it, with a reason, or undo it.",
          source_type="AdminEditDispute", source_id=row.id)
    return row


def answer_dispute(*, actor, dispute: AdminEditDispute, decision: str, reason: str) -> AdminEditDispute:
    if not is_console_office(actor):
        raise PermissionDeniedError("Only the administrator answers disputes.")
    reason = (reason or "").strip()
    if decision not in {"keep", "undo"}:
        raise ValidationPlatformError("Keep it or undo it.")
    if not reason:
        raise ValidationPlatformError("Give a reason." if decision == "keep" else "Say how it was undone.")
    if decision == "undo":
        if dispute.status not in {AdminEditDispute.Status.OPEN, AdminEditDispute.Status.KEPT, AdminEditDispute.Status.UPHELD}:
            raise ValidationPlatformError("This dispute is closed.")
        dispute.status, dispute.undo_note, dispute.closed_at = AdminEditDispute.Status.UNDONE, reason, timezone.now()
        if not dispute.answered_at:
            dispute.answer, dispute.answered_by, dispute.answered_at = reason, actor, timezone.now()
        dispute.save()
        _log(actor, dispute.family_group, "dispute.undone", f"Undid a disputed change: {dispute.entry.summary}", dispute,
             {"how": reason})
        _tell([dispute.raised_by], family_group=dispute.family_group, title=f"Undone: {dispute.entry.summary}",
              body=reason, source_type="AdminEditDispute", source_id=dispute.id)
        return dispute
    if dispute.status != AdminEditDispute.Status.OPEN:
        raise ValidationPlatformError("This dispute has already been answered.")
    dispute.status, dispute.answer, dispute.answered_by, dispute.answered_at = (
        AdminEditDispute.Status.KEPT, reason, actor, timezone.now())
    dispute.save()
    _log(actor, dispute.family_group, "dispute.kept", f"Kept a disputed change: {dispute.entry.summary}", dispute,
         {"reason": reason})
    _tell([dispute.raised_by], family_group=dispute.family_group, title=f"Kept: {dispute.entry.summary}",
          body=f"{reason}\nIf you still disagree, you can call a family vote.", source_type="AdminEditDispute",
          source_id=dispute.id)
    return dispute


@transaction.atomic
def call_dispute_vote(*, account, dispute: AdminEditDispute) -> AdminEditDispute:
    if dispute.raised_by_id != account.id:
        raise PermissionDeniedError("Only the member who disputed it can call a vote.")
    if dispute.status != AdminEditDispute.Status.KEPT:
        raise ValidationPlatformError("A vote can be called once the administrator has kept the change.")
    approval = family_vote.open_vote(
        family_group=dispute.family_group, department="D01", code="admin_edit_dispute", name="Dispute over an admin edit",
        title=f"Undo the administrator's change? {dispute.entry.summary}",
        summary=f"{actor_label(account)} says: {dispute.reason}\nThe administrator kept it: {dispute.answer}\n"
                "Approve to undo the change, reject to keep it.",
        requester=account, source_type="AdminEditDispute", source_id=dispute.id,
        exclude_person_ids=[account.person_id], exclude_steward=True,
    )
    dispute.status, dispute.approval_request = AdminEditDispute.Status.VOTE, approval
    dispute.save(update_fields=["status", "approval_request", "updated_at"])
    _log(account, dispute.family_group, "dispute.vote_called", f"Called a family vote on: {dispute.entry.summary}", dispute)
    return dispute


@family_vote.on_decided("AdminEditDispute")
def _dispute_decided(approval, result):
    dispute = AdminEditDispute.objects.filter(id=approval.source_object_id, status=AdminEditDispute.Status.VOTE).first()
    if dispute is None:
        return
    upheld = result == family_vote.APPROVED
    dispute.status = AdminEditDispute.Status.UPHELD if upheld else AdminEditDispute.Status.DISMISSED
    if not upheld:
        dispute.closed_at = timezone.now()
    dispute.save()
    record_audit(department="D01", action=f"dispute.vote_{result}", family_group=dispute.family_group,
                 summary=f"Family vote {'upheld' if upheld else 'dismissed'} the dispute: {dispute.entry.summary}",
                 object_type="AdminEditDispute", object_id=str(dispute.id), after=family_vote.summary(approval))
    if upheld:
        _tell(_console_accounts(), family_group=dispute.family_group, title=f"The family voted to undo: {dispute.entry.summary}",
              body="Undo the change, then record how it was undone.", source_type="AdminEditDispute", source_id=dispute.id,
              tag=Notification.Tag.VOTES)
    _tell([dispute.raised_by], family_group=dispute.family_group,
          title=f"Vote {'passed' if upheld else 'did not pass'}: {dispute.entry.summary}",
          source_type="AdminEditDispute", source_id=dispute.id, tag=Notification.Tag.VOTES)


def disputes_for(*, account, family_group):
    qs = AdminEditDispute.objects.filter(family_group=family_group).select_related("entry", "raised_by__person", "approval_request")
    return qs if is_console_office(account) else qs.filter(raised_by=account)


def serialize_dispute(d: AdminEditDispute, account) -> dict:
    from .recorder import shown_summary

    console = is_console_office(account)
    return {
        "id": str(d.id), "status": d.status, "status_label": d.get_status_display(), "reason": d.reason,
        "answer": d.answer, "undo_note": d.undo_note, "created_at": d.created_at, "answered_at": d.answered_at,
        "raised_by": d.raised_by.person.display_name if d.raised_by.person_id else d.raised_by.username,
        "entry": {"id": str(d.entry_id), "summary": shown_summary(d.entry, detail=console), "department": d.entry.department,
                  "created_at": d.entry.created_at, "object_type": d.entry.object_type, "object_id": d.entry.object_id},
        "vote": family_vote.summary(d.approval_request),
        "can_answer": console and d.status in {AdminEditDispute.Status.OPEN, AdminEditDispute.Status.UPHELD},
        "can_call_vote": d.raised_by_id == account.id and d.status == AdminEditDispute.Status.KEPT,
    }


# ---------------------------------------------------------------- the full log

def has_full_log(*, account, family_group) -> bool:
    return FullLogRequest.objects.filter(family_group=family_group, requester=account,
                                         status=FullLogRequest.Status.GRANTED, expires_at__gt=timezone.now()).exists()


def request_full_log(*, account, family_group, reason: str) -> FullLogRequest:
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why you want to see the full log.")
    if is_console_office(account):
        raise ValidationPlatformError("The administrator doesn't need to ask.")
    live = FullLogRequest.objects.filter(family_group=family_group, requester=account).filter(
        status__in=[FullLogRequest.Status.PENDING, FullLogRequest.Status.VOTE, FullLogRequest.Status.REFUSED]
    )
    if live.exclude(status=FullLogRequest.Status.REFUSED).exists() or has_full_log(account=account, family_group=family_group):
        raise ValidationPlatformError("You already have a request open, or the log is already open to you.")
    row = FullLogRequest.objects.create(family_group=family_group, requester=account, reason=reason)
    _log(account, family_group, "full_log.requested", "Asked to see the full family log", row, {"reason": reason})
    _tell(_console_accounts(), family_group=family_group, title=f"{actor_label(account)} asks to see the full log",
          body=reason, source_type="FullLogRequest", source_id=row.id, tag=Notification.Tag.APPROVALS)
    return row


def _grant(row: FullLogRequest, actor, method: str):
    now = timezone.now()
    row.status, row.granted_at, row.expires_at = FullLogRequest.Status.GRANTED, now, now + datetime.timedelta(hours=FULL_LOG_HOURS)
    row.save()
    record_audit(department="D01", action="full_log.granted", actor=actor, family_group=row.family_group,
                 summary=f"The full log opened to {actor_label(row.requester)} for {FULL_LOG_HOURS} hours ({method})",
                 object_type="FullLogRequest", object_id=str(row.id), after={"method": method, "expires_at": row.expires_at.isoformat()})
    _tell([row.requester], family_group=row.family_group, title="The full family log is open to you",
          body=f"Until {row.expires_at:%d %b %Y %H:%M}.", source_type="FullLogRequest", source_id=row.id)


def decide_full_log(*, actor, row: FullLogRequest, decision: str, answer: str = "") -> FullLogRequest:
    if not is_console_office(actor):
        raise PermissionDeniedError("Only the administrator decides this.")
    if row.status != FullLogRequest.Status.PENDING:
        raise ValidationPlatformError("This request has already been decided.")
    if decision not in {"approve", "refuse"}:
        raise ValidationPlatformError("Approve or refuse.")
    row.decided_by, row.decided_at, row.answer = actor, timezone.now(), (answer or "").strip()
    if decision == "approve":
        _grant(row, actor, "administrator")
        return row
    row.status = FullLogRequest.Status.REFUSED
    row.save()
    _log(actor, row.family_group, "full_log.refused", f"Refused {actor_label(row.requester)} the full log", row,
         {"answer": row.answer})
    _tell([row.requester], family_group=row.family_group, title="Your request to see the full log was refused",
          body=f"{row.answer}\nYou can call a family vote.".strip(), source_type="FullLogRequest", source_id=row.id)
    return row


def may_call_full_log_vote(row: FullLogRequest) -> bool:
    if row.status == FullLogRequest.Status.REFUSED:
        return True
    return row.status == FullLogRequest.Status.PENDING and row.created_at <= timezone.now() - datetime.timedelta(hours=NO_ANSWER_HOURS)


@transaction.atomic
def call_full_log_vote(*, account, row: FullLogRequest) -> FullLogRequest:
    if row.requester_id != account.id:
        raise PermissionDeniedError("Only the member who asked can call a vote.")
    if not may_call_full_log_vote(row):
        raise ValidationPlatformError(f"A vote can be called after a refusal, or after {NO_ANSWER_HOURS} hours without an answer.")
    approval = family_vote.open_vote(
        family_group=row.family_group, department="D01", code="full_log_request", name="Request to see the full log",
        title=f"Open the full log to {actor_label(account)} for {FULL_LOG_HOURS} hours?", summary=row.reason,
        requester=account, source_type="FullLogRequest", source_id=row.id, exclude_person_ids=[account.person_id],
        exclude_steward=True,  # the refusal was made in the steward's name
    )
    row.status, row.approval_request = FullLogRequest.Status.VOTE, approval
    row.save(update_fields=["status", "approval_request", "updated_at"])
    _log(account, row.family_group, "full_log.vote_called", "Called a family vote to see the full log", row)
    return row


@family_vote.on_decided("FullLogRequest")
def _full_log_decided(approval, result):
    row = FullLogRequest.objects.filter(id=approval.source_object_id, status=FullLogRequest.Status.VOTE).first()
    if row is None:
        return
    if result == family_vote.APPROVED:
        _grant(row, None, "family vote")
        return
    row.status = FullLogRequest.Status.REJECTED
    row.save(update_fields=["status", "updated_at"])
    record_audit(department="D01", action=f"full_log.vote_{result}", family_group=row.family_group,
                 summary=f"The vote to open the full log to {actor_label(row.requester)} did not pass",
                 object_type="FullLogRequest", object_id=str(row.id), after=family_vote.summary(approval))
    _tell([row.requester], family_group=row.family_group, title="The vote to open the full log did not pass",
          source_type="FullLogRequest", source_id=row.id, tag=Notification.Tag.VOTES)


def full_log_requests_for(*, account, family_group):
    qs = FullLogRequest.objects.filter(family_group=family_group).select_related("requester__person", "approval_request")
    return qs if is_console_office(account) else qs.filter(requester=account)


def serialize_full_log(row: FullLogRequest, account) -> dict:
    return {
        "id": str(row.id), "status": row.status, "status_label": row.get_status_display(), "reason": row.reason,
        "answer": row.answer, "created_at": row.created_at, "decided_at": row.decided_at, "expires_at": row.expires_at,
        "open_now": row.status == FullLogRequest.Status.GRANTED and bool(row.expires_at and row.expires_at > timezone.now()),
        "requester": row.requester.person.display_name if row.requester.person_id else row.requester.username,
        "vote": family_vote.summary(row.approval_request),
        "can_decide": is_console_office(account) and row.status == FullLogRequest.Status.PENDING,
        "can_call_vote": row.requester_id == account.id and may_call_full_log_vote(row),
    }


def expire_votes(*, family_group=None) -> int:
    """Close votes whose deadline passed. Run with the other periodic jobs."""
    from apps.platform.approvals.models import ApprovalRequest

    qs = ApprovalRequest.objects.filter(source_object_type__in=["AdminEditDispute", "FullLogRequest", "DecisionDispute"],
                                        status__in=[ApprovalRequest.Status.IN_REVIEW, ApprovalRequest.Status.CLARIFICATION],
                                        metadata__family_vote=True, deadline_at__lte=timezone.now())
    if family_group is not None:
        qs = qs.filter(family_group=family_group)
    from apps.platform.approvals import hooks

    count = 0
    for approval in qs:
        try:
            hooks.run(approval)
            count += 1
        except Exception:  # noqa: BLE001 - one vote that can't be closed never holds up the others
            log.exception("could not close the vote %s", approval.pk)
    return count
