"""Approvals that wait too long.

Plain rules, never a judgement about anyone:
- 48 hours undecided: the approvers who haven't decided are told it's still waiting for them.
- 24 hours after that: the family manager (the console office) is told, with who it's waiting on.
At most these two steps, and nobody is told twice. A request with its own deadline that has passed is
left to the expiry rule (A9). Nothing is ever approved or refused by this.
"""

import datetime

from django.utils import timezone

from .models import ApprovalDecision, ApprovalRequest

FIRST = datetime.timedelta(hours=48)
SECOND = datetime.timedelta(hours=72)
WAITING = (ApprovalRequest.Status.SUBMITTED, ApprovalRequest.Status.IN_REVIEW)


def _waiting_on(req) -> list:
    decided = set(ApprovalDecision.objects.filter(request=req, on_behalf_of__isnull=True).values_list("actor_id", flat=True))
    decided |= set(ApprovalDecision.objects.filter(request=req, on_behalf_of__isnull=False).values_list("on_behalf_of_id", flat=True))
    people = [a.assignee for a in req.assignments.filter(is_active=True).select_related("assignee")]
    return [p for p in people if p and p.is_active and p.id not in decided and p.id != req.requester_id]


def escalate_waiting(now=None) -> int:
    sent = 0
    now = now or timezone.now()
    ids = list(ApprovalRequest.objects.filter(status__in=WAITING, is_archived=False, created_at__lte=now - FIRST)
               .values_list("id", flat=True))
    for rid in ids:
        sent += _escalate_one(rid, now)
    return sent


def _escalate_one(rid, now) -> int:
    """One request, locked while it's handled, so overlapping runs never tell anyone twice. Its notices
    and the record of who was told are saved together, or not at all."""
    from django.db import transaction

    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import name_of

    with transaction.atomic():
        req = ApprovalRequest.objects.select_for_update().filter(id=rid, status__in=WAITING).first()
        if req is None or (req.deadline_at and req.deadline_at <= now):
            return 0
        meta = dict(req.metadata or {})
        told = set(meta.get("escalation_told", []))
        steps = list(meta.get("escalation_steps", []))
        waiting = _waiting_on(req)
        if not waiting:
            return 0
        if 1 not in steps:
            step, recipients = 1, waiting
            title, body = f"Still waiting for your decision: {req.title}", "Asked 2 days ago."
        elif 2 not in steps and req.created_at <= now - SECOND and now >= _at(meta.get("escalation_step1_at")) + STEP_GAP:
            step = 2
            # Something private is never told to the console, not even its name: the people asked are reminded once, above.
            recipients = [] if meta.get("private") else list(UserAccount.objects.filter(is_console_holder=True, is_active=True))
            title = f"No decision after 3 days: {req.title}"
            body = "Waiting on " + ", ".join(name_of(p) for p in waiting) + "."
        else:
            return 0
        sent = 0
        for person in recipients:
            if str(person.id) in told or person.id == req.requester_id:
                continue  # never back to someone already asked
            create_notification(recipient=person, department=req.department or "D01", family_group=req.family_group,
                                title=title, body=body, locked_preview="Approval waiting", dedupe=True,
                                source_object_type="ApprovalRequest", source_object_id=str(req.id))
            told.add(str(person.id))
            sent += 1
        steps.append(step)
        meta.update(escalation_told=sorted(told), escalation_steps=steps)
        if step == 1:
            meta["escalation_step1_at"] = now.isoformat()
        req.metadata = meta
        req.save(update_fields=["metadata", "updated_at"])
        return sent


STEP_GAP = datetime.timedelta(hours=24)


def _at(value):
    """When step 1 went out; long ago if it's missing, so an old request isn't held up."""
    from django.utils.dateparse import parse_datetime

    return parse_datetime(value) if value else timezone.now() - datetime.timedelta(days=365)
