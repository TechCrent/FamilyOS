"""Approval Centre depth.

- Inbox views: Waiting for me, Sent by me, Approved, Rejected, Expired. Drafts never wait on anyone.
- Deadlines escalate (Batch 9), then expire. Nothing is ever approved by time passing.
- Handing your approvals to someone while you're away, for a set time. History reads "decided by X for Y".
- Any change to what was asked (amount, purpose, terms) cancels the approvals given so far.
- Watchers see a request and its decisions, read only.
- A conditional approval reads "Approved, conditions open" until each condition is ticked off with proof.
- Emergency approvals are for welfare only, and each is reviewed by another approver within 7 days.
"""

from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    ApprovalAssignment,
    ApprovalCondition,
    ApprovalDecision,
    ApprovalDelegation,
    ApprovalRequest,
    ApprovalWatcher,
)

S = ApprovalRequest.Status
WELFARE = "D15"
EMERGENCY_REVIEW_DAYS = 7
MAX_DELEGATION_DAYS = 90

APPROVED_STATUSES = {S.APPROVED, S.CONDITIONALLY_APPROVED, S.PARTIALLY_APPROVED, S.EMERGENCY_APPROVED}
OPEN_STATUSES = {S.SUBMITTED, S.IN_REVIEW, S.CLARIFICATION}

STATUS_LABEL = {
    S.DRAFT: "Draft", S.SUBMITTED: "Waiting", S.IN_REVIEW: "Waiting", S.CLARIFICATION: "Question asked",
    S.CONDITIONALLY_APPROVED: "Approved, conditions open", S.PARTIALLY_APPROVED: "Partly approved",
    S.APPROVED: "Approved", S.REJECTED: "Rejected", S.RETURNED: "Returned for changes", S.WITHDRAWN: "Withdrawn",
    S.EXPIRED: "Expired", S.EMERGENCY_APPROVED: "Emergency approval", S.CLOSED: "Closed",
}

VIEWS = ("waiting", "sent", "approved", "rejected", "expired")


# Requests about someone's private home, business or property: only the asker and those asked ever see them.
PRIVATE_SOURCES = ("PlaceRequest", "HomeAsk")


def _notify(recipient, req, title, body="", preview="Approval update"):
    from apps.platform.notifications.services import create_notification

    if recipient is None or not getattr(recipient, "is_active", True):
        return
    create_notification(recipient=recipient, department=req.department or "D01", family_group=req.family_group,
                        title=title, body=body, locked_preview=preview, source_object_type="ApprovalRequest",
                        source_object_id=str(req.id))


def _audit(req, actor, action, summary, after=None):
    record_audit(department=req.department, action=action, summary=summary, actor=actor,
                 family_group=req.family_group, object_type="ApprovalRequest", object_id=str(req.id), after=after)


def _name(account) -> str:
    from apps.surfaces.console import name_of

    return name_of(account) or getattr(account, "username", "someone")


# --- delegation ----------------------------------------------------------------------------------------------


def delegators_for(account, family_group, at=None) -> list:
    """People whose approvals this account may decide right now, as their stand-in."""
    at = at or timezone.now()
    rows = ApprovalDelegation.objects.filter(delegate=account, family_group=family_group, ended_at__isnull=True,
                                             starts_at__lte=at, ends_at__gt=at).select_related("delegator")
    return [r.delegator for r in rows]


def own_lifecycle(request) -> bool:
    """Family votes and private-access requests count their own votes and finish themselves: no stand-ins,
    and the general expiry rule leaves them alone."""
    meta = request.metadata or {}
    return bool(meta.get("family_vote") or meta.get("private_access_id") or meta.get("no_stand_in")
                or request.source_object_type == "PrivateAccessRequest")


def _voted_as(request, actor) -> set:
    """Whose votes this person has cast on the request since it was last submitted: their own, or as a stand-in."""
    since = (request.metadata or {}).get("submitted_at")
    qs = ApprovalDecision.objects.filter(request=request, actor=actor)
    if since:
        qs = qs.filter(created_at__gte=since)
    return {d.on_behalf_of_id or d.actor_id for d in qs.only("actor_id", "on_behalf_of_id")}


def acting_for(*, request, actor, on_behalf_of=None):
    """Whose vote the actor casts: their own if they're an approver, or (when asked to) an away approver's.
    Returns the approver account, or raises. A stand-in who is an approver on this request too can't also vote
    for someone else on it, so every vote is still a different person."""
    assignee_ids = set(ApprovalAssignment.objects.filter(request=request, is_active=True)
                       .values_list("assignee_id", flat=True))
    if not on_behalf_of or str(on_behalf_of) == str(actor.id):
        if actor.id not in assignee_ids:
            raise PermissionDeniedError("You are not an active assignee for this approval request.")
        if _voted_as(request, actor) - {actor.id}:
            raise PermissionDeniedError("You've already decided this request as someone's stand-in.")
        return actor
    if own_lifecycle(request):
        raise PermissionDeniedError("Family votes and private-access decisions can't be made by a stand-in.")
    if actor.id in assignee_ids:
        raise PermissionDeniedError("You're an approver on this request yourself, so you can't also decide it for someone else.")
    from apps.platform.authz.authority import is_minor

    if actor.person_id and is_minor(actor.person):  # an arrangement made before the rule doesn't count either
        raise PermissionDeniedError("Someone under 18 can't decide as a stand-in.")
    for person in delegators_for(actor, request.family_group):
        if str(person.id) == str(on_behalf_of) and person.id in assignee_ids:
            from apps.surfaces.console import same_human

            if person.id == request.requester_id or same_human(person, request.requester) \
                    or same_human(actor, request.requester):
                raise PermissionDeniedError("Nobody decides their own request.")
            if _voted_as(request, actor) - {person.id}:
                # One person, one vote: a stand-in for two approvers decides for only one of them.
                raise PermissionDeniedError("You've already decided this request for someone else.")
            return person
    raise PermissionDeniedError("You aren't standing in for that approver right now.")


def create_delegation(*, account, family_group, delegate_username: str, ends_at, starts_at=None, reason: str = ""):
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import UserAccount

    delegate = UserAccount.objects.filter(username=(delegate_username or "").strip(), is_active=True).first()
    if delegate is None or not delegate.person_id or not has_active_membership(person=delegate.person, family_group=family_group):
        raise ValidationPlatformError("Choose a family member to stand in for you.")
    if delegate.id == account.id:
        raise ValidationPlatformError("Choose someone other than yourself.")
    from apps.platform.authz.authority import is_minor

    if is_minor(delegate.person):  # No under-18 stand-ins
        raise ValidationPlatformError("Someone under 18 can't stand in for you.")
    now = timezone.now()
    starts_at = _when(starts_at) if starts_at else now
    ends_at = _when(ends_at)
    if ends_at is None or starts_at is None:
        raise ValidationPlatformError("Give the dates the stand-in covers.")
    if ends_at <= max(starts_at, now):
        raise ValidationPlatformError("The end must be after the start, and in the future.")
    if ends_at - starts_at > datetime.timedelta(days=MAX_DELEGATION_DAYS):
        raise ValidationPlatformError(f"A stand-in can cover at most {MAX_DELEGATION_DAYS} days at a time.")
    overlapping = ApprovalDelegation.objects.filter(delegator=account, family_group=family_group, ended_at__isnull=True,
                                                    starts_at__lt=ends_at, ends_at__gt=starts_at)
    if overlapping.exists():
        raise ValidationPlatformError("You already have a stand-in for some of that time. End it first.")
    d = ApprovalDelegation.objects.create(family_group=family_group, delegator=account, delegate=delegate,
                                          starts_at=starts_at, ends_at=ends_at, reason=(reason or "").strip()[:255])
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=delegate, department="D01", family_group=family_group,
                        title=f"You're standing in for {_name(account)} on approvals",
                        body=f"Until {timezone.localtime(ends_at).strftime('%d %b %Y').lstrip('0')}. Their requests "
                             "show in Waiting for me, marked with their name.",
                        locked_preview="Approvals", source_object_type="ApprovalDelegation", source_object_id=str(d.id))
    record_audit(department="D01", action="approval.delegation.created",
                 summary=f"{_name(account)} handed approvals to {_name(delegate)}", actor=account,
                 family_group=family_group, object_type="ApprovalDelegation", object_id=str(d.id),
                 after={"delegate": str(delegate.id), "starts_at": starts_at.isoformat(), "ends_at": ends_at.isoformat()})
    return d


def end_delegation(*, account, delegation_id):
    d = ApprovalDelegation.objects.filter(id=delegation_id).filter(Q(delegator=account) | Q(delegate=account)).first()
    if d is None:
        raise PermissionDeniedError("Not found.")
    if d.ended_at is None:
        d.ended_at = timezone.now()
        d.save(update_fields=["ended_at", "updated_at"])
        record_audit(department="D01", action="approval.delegation.ended", summary="Approval stand-in ended",
                     actor=account, family_group=d.family_group, object_type="ApprovalDelegation", object_id=str(d.id))
    return d


def list_delegations(*, account, family_group) -> dict:
    now = timezone.now()

    def row(d, who):
        return {"id": str(d.id), "person": _name(who), "username": who.username, "starts_at": d.starts_at,
                "ends_at": d.ends_at, "reason": d.reason, "active": d.is_active(now),
                "upcoming": d.ended_at is None and d.starts_at > now}

    live = Q(ended_at__isnull=True, ends_at__gt=now)
    given = ApprovalDelegation.objects.filter(live, delegator=account, family_group=family_group).select_related("delegate")
    held = ApprovalDelegation.objects.filter(live, delegate=account, family_group=family_group).select_related("delegator")
    return {"given": [row(d, d.delegate) for d in given], "held": [row(d, d.delegator) for d in held]}


def _when(value):
    from django.utils.dateparse import parse_date, parse_datetime

    if isinstance(value, datetime.datetime):
        return value if timezone.is_aware(value) else timezone.make_aware(value)
    text = str(value or "").strip()
    dt = parse_datetime(text)
    if dt:
        return dt if timezone.is_aware(dt) else timezone.make_aware(dt)
    day = parse_date(text)
    if day:  # a date means the end of that day
        return timezone.make_aware(datetime.datetime.combine(day, datetime.time(23, 59)))
    return None


# --- who sees what ---------------------------------------------------------------------------------------------


def can_read_evidence(*, request, actor) -> bool:
    """Evidence files are for the person who asked and those deciding (or standing in), not watchers."""
    return (request.requester_id == actor.id
            or ApprovalAssignment.objects.filter(request=request, assignee=actor, is_active=True).exists()
            or is_standing_in(request=request, actor=actor))


def is_watcher(*, request, actor) -> bool:
    return ApprovalWatcher.objects.filter(request=request, account=actor).exists()


def is_standing_in(*, request, actor) -> bool:
    if (request.metadata or {}).get("no_stand_in"):  # only the people named, themselves
        return False
    ids = [p.id for p in delegators_for(actor, request.family_group)]
    return bool(ids) and ApprovalAssignment.objects.filter(request=request, is_active=True, assignee_id__in=ids).exists()


def add_watcher(*, request, actor, username: str):
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import UserAccount

    if request.requester_id != actor.id:
        raise PermissionDeniedError("Only the person who asked can add watchers.")
    person = UserAccount.objects.filter(username=(username or "").strip(), is_active=True).first()
    if person is None or not person.person_id or not has_active_membership(person=person.person, family_group=request.family_group):
        raise ValidationPlatformError("Choose a family member.")
    if person.id == actor.id:
        raise ValidationPlatformError("You already see your own request.")
    if request.source_object_type and request.source_object_id:
        from apps.platform.authz.record_visibility import can_view_record

        if not can_view_record(account=person, family_group=request.family_group,
                               object_type=request.source_object_type, object_id=request.source_object_id):
            raise ValidationPlatformError("They can't see what this request is about, so they can't watch it.")
    w, made = ApprovalWatcher.objects.get_or_create(request=request, account=person, defaults={"added_by": actor})
    if made:
        _notify(person, request, f"You can follow: {request.title}", "You see its decisions. You don't decide it.")
        _audit(request, actor, "approval.watcher.added", f"Watcher added to {request.title}", {"watcher": str(person.id)})
    return w


def remove_watcher(*, request, actor, username: str) -> None:
    from apps.platform.identity.models import UserAccount

    qs = ApprovalWatcher.objects.filter(request=request, account__in=UserAccount.objects.filter(username=username))
    if request.requester_id != actor.id and not qs.filter(account=actor).exists():
        raise PermissionDeniedError("Only the person who asked, or the watcher, can remove a watcher.")
    qs.delete()


def watchers_of(request) -> list[dict]:
    return [{"username": w.account.username, "name": _name(w.account)}
            for w in ApprovalWatcher.objects.filter(request=request).select_related("account")]


# --- inbox ----------------------------------------------------------------------------------------------------


def _involved_ids(account, family_group):
    mine = Q(requester=account) | Q(assignments__assignee=account) | Q(watchers__account=account) \
        | Q(decisions__actor=account) | Q(decisions__on_behalf_of=account)
    return ApprovalRequest.objects.filter(mine, family_group=family_group, is_archived=False).values("id")


def waiting_for(account, family_group):
    """Requests waiting on this person's decision, or on someone they're standing in for. Never drafts."""
    from .services import DECIDABLE_STATUSES

    away = [p.id for p in delegators_for(account, family_group)]
    assigned = ApprovalAssignment.objects.filter(
        Q(assignee=account) | Q(assignee_id__in=away), is_active=True, request__family_group=family_group,
    ).values_list("request_id", flat=True)
    open_rows = ApprovalRequest.objects.filter(id__in=assigned, is_archived=False, status__in=DECIDABLE_STATUSES).values_list("id", "metadata")
    only_them = {rid for rid, meta in open_rows if (meta or {}).get("no_stand_in")}  # never shown to a stand-in
    shared = [rid for rid, _ in open_rows if rid not in only_them]
    return ApprovalRequest.objects.filter(id__in=[*_still_to_vote(account, away, shared), *_still_to_vote(account, [], list(only_them))])


def _still_to_vote(account, away: list, request_ids: list) -> list:
    """The requests where this person, or someone they stand in for, hasn't voted since the last submission. Once
    they've voted it waits for the others, not for them."""
    from .models import ApprovalDecision
    from .services import _VOTE_DECISIONS

    if not request_ids:
        return []
    people = {account.id, *away}
    needed: dict = {}  # request id -> the people of `people` assigned to it
    for rid, who in ApprovalAssignment.objects.filter(request_id__in=request_ids, assignee_id__in=people,
                                                      is_active=True).values_list("request_id", "assignee_id"):
        needed.setdefault(rid, set()).add(who)
    since = {r.id: (r.metadata or {}).get("submitted_at") for r in ApprovalRequest.objects.filter(id__in=request_ids)
             .only("id", "metadata")}
    voted: dict = {}
    for d in ApprovalDecision.objects.filter(request_id__in=request_ids, decision__in=[v.value for v in _VOTE_DECISIONS]) \
            .filter(Q(actor_id__in=people, on_behalf_of__isnull=True) | Q(on_behalf_of_id__in=people)) \
            .values("request_id", "actor_id", "on_behalf_of_id", "created_at"):
        start = since.get(d["request_id"])
        if start and d["created_at"] < datetime.datetime.fromisoformat(start):
            continue  # cast before the request was submitted again: it no longer counts
        voted.setdefault(d["request_id"], set()).add(d["on_behalf_of_id"] or d["actor_id"])
    return [rid for rid, who in needed.items() if who - voted.get(rid, set())]


def inbox(*, account, family_group, view: str) -> list[dict]:
    if view not in VIEWS:
        raise ValidationPlatformError("Unknown view.")
    if view == "waiting":
        qs = waiting_for(account, family_group)
    elif view == "sent":
        qs = ApprovalRequest.objects.filter(requester=account, family_group=family_group, is_archived=False)
    else:
        statuses = {"approved": APPROVED_STATUSES, "rejected": {S.REJECTED}, "expired": {S.EXPIRED}}[view]
        qs = ApprovalRequest.objects.filter(id__in=_involved_ids(account, family_group), status__in=statuses)
    rows = list(qs.select_related("requester").order_by("-updated_at")[:200])
    return present_rows(account, family_group, rows)


def present_rows(account, family_group, rows) -> list[dict]:
    away = {p.id: p for p in delegators_for(account, family_group)}
    ids = [r.id for r in rows]
    mine = set(ApprovalAssignment.objects.filter(request_id__in=ids, assignee=account, is_active=True)
               .values_list("request_id", flat=True))
    stand_in: dict = {}
    for a in ApprovalAssignment.objects.filter(request_id__in=ids, assignee_id__in=list(away), is_active=True):
        stand_in.setdefault(a.request_id, _name(away[a.assignee_id]))
    watching = set(ApprovalWatcher.objects.filter(request_id__in=ids, account=account).values_list("request_id", flat=True))
    open_conditions: dict = {}
    pending = [r.id for r in rows if r.status in CONDITION_STATUSES]
    for c in ApprovalCondition.objects.filter(request_id__in=pending, met_at__isnull=True):
        open_conditions[c.request_id] = open_conditions.get(c.request_id, 0) + 1
    out = []
    for r in rows:
        role = ("asked" if r.requester_id == account.id else "decide" if r.id in mine
                else "standing_in" if r.id in stand_in else "watching" if r.id in watching else "involved")
        out.append({
            "id": str(r.id), "title": r.title, "department": r.department, "status": r.status,
            "status_label": STATUS_LABEL.get(r.status, r.status), "requester": r.requester.username,
            "created_at": r.created_at, "updated_at": r.updated_at, "deadline_at": r.deadline_at,
            "is_emergency": r.is_emergency, "role": role, "for": stand_in.get(r.id),
            "conditions_open": open_conditions.get(r.id, 0),
            "review_due": bool(r.status == S.EMERGENCY_APPROVED and not r.reviewed_at),
        })
    return out


# --- changes after approvals -----------------------------------------------------------------------------------

REVISABLE = OPEN_STATUSES | {S.CONDITIONALLY_APPROVED, S.PARTIALLY_APPROVED, S.APPROVED, S.RETURNED}


def reset_approvals(*, request, actor, changed: list[str], before: dict, after: dict) -> list:
    """What was asked has changed, so every approval given so far is cancelled and the approvers decide again.
    Departments call this when their own record behind a request changes. Returns who had approved."""
    from .services import _APPROVING

    since = (request.metadata or {}).get("submitted_at")
    approving = ApprovalDecision.objects.filter(request=request, decision__in=[d.value for d in _APPROVING])
    if since:
        approving = approving.filter(created_at__gte=since)
    voters = {}
    for d in approving.select_related("actor", "on_behalf_of"):
        who = d.on_behalf_of or d.actor
        voters[who.id] = who
    now = timezone.now()
    meta = dict(request.metadata or {})
    meta["submitted_at"] = now.isoformat()  # votes cast before this no longer count
    revisions = list(meta.get("revisions", []))
    revisions.append({"at": now.isoformat(), "by": str(actor.id), "changed": changed, "before": before,
                      "after": after, "approvals_cancelled": [str(i) for i in voters]})
    meta["revisions"] = revisions
    request.metadata = meta
    request.request_version = (request.request_version or 1) + 1
    request.status = S.IN_REVIEW
    request.save(update_fields=["metadata", "request_version", "status", "updated_at"])
    ApprovalCondition.objects.filter(request=request, met_at__isnull=True).delete()  # set on the old version
    _audit(request, actor, "approval.changed_after_approval" if voters else "approval.changed",
           f"Request changed ({', '.join(changed)}): {request.title}",
           {"changed": changed, "before": before, "after": after, "approvals_cancelled": [str(i) for i in voters]})
    for a in ApprovalAssignment.objects.filter(request=request, is_active=True).select_related("assignee"):
        if a.assignee_id != request.requester_id:
            _notify(a.assignee, request, f"Changed, please decide again: {request.title}",
                    f"{', '.join(changed).capitalize()} changed." + (" Earlier approvals no longer count." if voters else ""))
    return list(voters.values())


def revise_request(*, request, actor, data: dict) -> ApprovalRequest:
    """The person who asked changes what they asked for. Requests that belong to a department's record are
    changed there, which resets approvals the same way."""
    if request.requester_id != actor.id:
        raise PermissionDeniedError("Only the person who asked can change the request.")
    if request.status not in REVISABLE:
        raise ValidationPlatformError("This request can't be changed now.")
    if request.source_object_type:
        raise ValidationPlatformError("Change it where it was made; the approvals reset there.")
    meta = dict(request.metadata or {})
    before, after, changed = {}, {}, []
    if "summary" in data:
        text = str(data.get("summary") or "").strip()
        if text != request.summary:
            before["purpose"], after["purpose"] = request.summary, text
            request.summary = text
            changed.append("purpose")
    if "amount" in data:
        raw = str(data.get("amount") or "").strip()
        try:
            amount = str(Decimal(raw).quantize(Decimal("0.01"))) if raw else ""
            if raw and Decimal(raw) < 0:
                raise InvalidOperation
        except InvalidOperation:
            raise ValidationPlatformError("The amount must be a number.")
        if amount != (meta.get("amount") or ""):
            before["amount"], after["amount"] = meta.get("amount") or "", amount
            meta["amount"] = amount
            changed.append("amount")
    if "terms" in data:
        terms = str(data.get("terms") or "").strip()[:2000]
        if terms != (meta.get("terms") or ""):
            before["terms"], after["terms"] = meta.get("terms") or "", terms
            meta["terms"] = terms
            changed.append("terms")
    if not changed:
        raise ValidationPlatformError("Nothing changed.")
    request.metadata = meta
    request.save(update_fields=["summary", "metadata", "updated_at"])
    if request.status != S.RETURNED:
        reset_approvals(request=request, actor=actor, changed=changed, before=before, after=after)
    else:
        _audit(request, actor, "approval.changed", f"Request changed: {request.title}",
               {"changed": changed, "before": before, "after": after})
    return request


# --- conditions -----------------------------------------------------------------------------------------------


def add_conditions(*, request, decision, conditions) -> None:
    for c in conditions or []:
        text = (c.get("text") if isinstance(c, dict) else str(c or "")).strip()[:500]
        if text:
            ApprovalCondition.objects.create(request=request, decision=decision, text=text)


CONDITION_STATUSES = {S.CONDITIONALLY_APPROVED, S.PARTIALLY_APPROVED}


def clear_stale_conditions(request, voter) -> None:
    """A new vote replaces the approver's earlier one, and with it any conditions that vote set."""
    ApprovalCondition.objects.filter(request=request, met_at__isnull=True).filter(
        Q(decision__on_behalf_of=voter) | Q(decision__actor=voter, decision__on_behalf_of__isnull=True)).delete()


def conditions_of(request) -> list[dict]:
    if request.status not in CONDITION_STATUSES:
        # Only the conditions already met stay on record once the request has moved on.
        return [c for c in _conditions(request) if c["met"]]
    return _conditions(request)


def _conditions(request) -> list[dict]:
    return [{"id": str(c.id), "text": c.text, "met": c.met_at is not None, "met_at": c.met_at,
             "met_by": _name(c.met_by) if c.met_by else None, "proof_note": c.proof_note,
             "proof_document_id": c.proof_document_id or None}
            for c in ApprovalCondition.objects.filter(request=request).select_related("met_by")]


def meet_condition(*, request, actor, condition_id, proof_note: str = "", document_id: str = ""):
    """The person who asked ticks a condition off, with proof: a note, a document they can see, or both."""
    from apps.platform.authz.record_visibility import can_view_record

    if request.requester_id != actor.id:
        raise PermissionDeniedError("Only the person who asked ticks off its conditions.")
    if request.status not in CONDITION_STATUSES:
        raise ValidationPlatformError("This request has no open conditions.")
    note, document_id = (proof_note or "").strip(), (document_id or "").strip()
    if not note and not document_id:
        raise ValidationPlatformError("Add proof: a note, a document, or both.")
    if document_id and not can_view_record(account=actor, family_group=request.family_group,
                                           object_type="Document", object_id=document_id):
        raise ValidationPlatformError("Choose a document you can see.")
    with transaction.atomic():
        c = ApprovalCondition.objects.select_for_update().filter(id=condition_id, request=request).first()
        if c is None:
            raise PermissionDeniedError("Not found.")
        if c.met_at:
            raise ValidationPlatformError("Already ticked off.")
        c.met_at, c.met_by, c.proof_note, c.proof_document_id = timezone.now(), actor, note[:2000], document_id
        c.save()
        _audit(request, actor, "approval.condition.met", f"Condition met: {c.text}",
               {"condition": str(c.id), "document": document_id or None})
        if (request.status == S.CONDITIONALLY_APPROVED
                and not ApprovalCondition.objects.filter(request=request, met_at__isnull=True).exists()):
            request.status = S.APPROVED
            request.save(update_fields=["status", "updated_at"])
            _audit(request, actor, "approval.conditions.all_met", f"All conditions met: {request.title}")
            for a in ApprovalAssignment.objects.filter(request=request, is_active=True).select_related("assignee"):
                _notify(a.assignee, request, f"Conditions met: {request.title}", "Every condition has been ticked off.")
    return c


# --- emergencies ----------------------------------------------------------------------------------------------


def check_emergency_allowed(*, department: str, is_emergency: bool, justification: str) -> None:
    if not is_emergency:
        return
    if department != WELFARE:
        raise ValidationPlatformError("Emergency approvals are only for welfare.")
    if not (justification or "").strip():
        raise ValidationPlatformError("Emergency approvals require a justification.")


def after_emergency_approval(request, decided_by) -> None:
    request.review_due_at = timezone.now() + datetime.timedelta(days=EMERGENCY_REVIEW_DAYS)
    request.save(update_fields=["review_due_at", "updated_at"])
    for a in ApprovalAssignment.objects.filter(request=request, is_active=True).select_related("assignee"):
        if a.assignee_id not in (decided_by.id, request.requester_id):
            _notify(a.assignee, request, f"Review an emergency approval: {request.title}",
                    f"{_name(decided_by)} approved it as an emergency. Another approver reviews it within 7 days.",
                    "Emergency review")


def review_emergency(*, request, actor, outcome: str, note: str = "") -> ApprovalRequest:
    if request.status != S.EMERGENCY_APPROVED:
        raise ValidationPlatformError("Only emergency approvals are reviewed.")
    if request.reviewed_at:
        raise ValidationPlatformError("Already reviewed.")
    if outcome not in ("confirmed", "concern"):
        raise ValidationPlatformError("Confirm it, or raise a concern.")
    note = (note or "").strip()
    if outcome == "concern" and not note:
        raise ValidationPlatformError("Say what the concern is.")
    decided = set(ApprovalDecision.objects.filter(request=request, decision=ApprovalDecision.Decision.APPROVE)
                  .values_list("actor_id", flat=True))
    decided |= set(ApprovalDecision.objects.filter(request=request, decision=ApprovalDecision.Decision.APPROVE,
                                                   on_behalf_of__isnull=False).values_list("on_behalf_of_id", flat=True))
    if actor.id == request.requester_id or actor.id in decided:
        raise PermissionDeniedError("Another approver reviews it: not whoever asked or approved it.")
    if not ApprovalAssignment.objects.filter(request=request, assignee=actor, is_active=True).exists():
        raise PermissionDeniedError("Only the request's approvers review it.")
    request.reviewed_by, request.reviewed_at = actor, timezone.now()
    request.review_outcome, request.review_note = outcome, note[:2000]
    request.requires_retrospective_review = False
    request.save(update_fields=["reviewed_by", "reviewed_at", "review_outcome", "review_note",
                                "requires_retrospective_review", "updated_at"])
    _audit(request, actor, f"approval.emergency_review.{outcome}", f"Emergency approval reviewed: {request.title}",
           {"outcome": outcome, "note": note})
    _notify(request.requester, request, f"Emergency approval reviewed: {request.title}",
            "Confirmed." if outcome == "confirmed" else f"A concern was raised: {note}")
    if outcome == "concern":
        from apps.platform.identity.models import UserAccount

        for console in UserAccount.objects.filter(is_console_holder=True, is_active=True):
            _notify(console, request, f"Concern about an emergency approval: {request.title}", note, "Emergency review")
    return request


def overdue_emergency_reviews(now=None) -> int:
    """Daily: emergency approvals not reviewed within 7 days are flagged to the console, once."""
    from apps.platform.identity.models import UserAccount

    now = now or timezone.now()
    told = 0
    for req in ApprovalRequest.objects.filter(status=S.EMERGENCY_APPROVED, reviewed_at__isnull=True,
                                              review_due_at__lte=now):
        meta = dict(req.metadata or {})
        if meta.get("review_overdue_told"):
            continue
        for console in UserAccount.objects.filter(is_console_holder=True, is_active=True):
            _notify(console, req, f"Emergency approval not reviewed: {req.title}",
                    "No other approver has reviewed it in 7 days.", "Emergency review")
            told += 1
        meta["review_overdue_told"] = now.isoformat()
        req.metadata = meta
        req.save(update_fields=["metadata", "updated_at"])
    return told


# --- deadlines ------------------------------------------------------------------------------------------------


def expire_overdue(now=None) -> int:
    """Hourly: an undecided request past its deadline expires. It is never approved by time passing."""
    now = now or timezone.now()
    done = 0
    ids = list(ApprovalRequest.objects.filter(status__in=OPEN_STATUSES - {S.CLARIFICATION}, deadline_at__lte=now,
                                              is_archived=False)
               .values_list("id", flat=True))
    for rid in ids:
        with transaction.atomic():
            req = ApprovalRequest.objects.select_for_update().filter(id=rid, status__in=OPEN_STATUSES - {S.CLARIFICATION}).first()
            if req is None or own_lifecycle(req):
                continue  # votes and private access close themselves when their time is up
            req.status = S.EXPIRED
            req.save(update_fields=["status", "updated_at"])
            _audit(req, None, "approval.expired", f"Expired undecided: {req.title}",
                   {"deadline_at": req.deadline_at.isoformat()})
            _notify(req.requester, req, f"Expired without a decision: {req.title}",
                    "Its deadline passed. Nothing was approved. You can ask again.")
            done += 1
    return done


# --- export ---------------------------------------------------------------------------------------------------


def _area(req) -> str:
    return req.get_department_display().split(", ", 1)[-1]


def shown_titles(account, family_group, rows) -> set:
    """Request ids whose titles this account may see: no record behind it (a plain family decision), or a
    record they may open. Others read "A request in <area>"."""
    from apps.platform.authz.record_visibility import is_registered, visible_record_ids

    by_type: dict[str, list[str]] = {}
    for r in rows:
        if r.source_object_type and r.source_object_id and is_registered(r.source_object_type):
            by_type.setdefault(r.source_object_type, []).append(r.source_object_id)
    visible = set()
    for object_type, ids in by_type.items():
        for i in visible_record_ids(account=account, family_group=family_group, object_type=object_type, object_ids=ids):
            visible.add((object_type, i))
    return {r.id for r in rows
            if not (r.source_object_type and r.source_object_id) or (r.source_object_type, r.source_object_id) in visible}


def export(*, account, family_group, scope: str, fmt: str) -> dict:
    from apps.platform.common.exports import make_file
    from apps.surfaces.console import manages_family

    from .models import DecisionChainHead

    if scope == "all":
        if not manages_family(account, family_group):
            raise PermissionDeniedError("Only the console exports every request.")
        reqs = list(ApprovalRequest.objects.filter(family_group=family_group, is_archived=False)
                    .exclude(status=S.DRAFT).select_related("requester").order_by("created_at"))
        # Requests about someone's private business or property are theirs and their answerers' alone.
        reqs = [r for r in reqs if not ((r.metadata or {}).get("private") and r.source_object_type in PRIVATE_SOURCES
                                        and r.requester_id != account.id
                                        and not ApprovalAssignment.objects.filter(request=r, assignee=account).exists())]
        shown = shown_titles(account, family_group, reqs)
        title = lambda r: r.title if r.id in shown else f"A request in {_area(r)}"  # noqa: E731
        decisions = (ApprovalDecision.objects.filter(request__in=reqs).select_related("actor", "on_behalf_of", "request")
                     .order_by("created_at"))
        head = DecisionChainHead.objects.filter(family_group=family_group).first()
        note = ("Approval records passed their last check." if head and not head.broken_at_seq
                else "Approval records have not passed their check." if head else "")
        return make_file(title="All approval requests", fmt=fmt, note=note, sections=[
            ("Requests", ["Asked", "Request", "Area", "Status", "Asked by", "Deadline", "Version"],
             [[r.created_at, title(r), _area(r), STATUS_LABEL.get(r.status, r.status), _name(r.requester),
               r.deadline_at, r.request_version] for r in reqs]),
            ("Decisions", ["When", "Request", "Decision", "By", "For", "Reason", "Record no."],
             [[d.created_at, title(d.request), d.get_decision_display(), _name(d.actor),
               _name(d.on_behalf_of) if d.on_behalf_of_id else "", d.reason if d.request_id in shown else "",
               d.chain_seq] for d in decisions]),
        ])
    if scope != "mine":
        raise ValidationPlatformError("Unknown export.")
    asked = ApprovalRequest.objects.filter(requester=account, family_group=family_group, is_archived=False).order_by("created_at")
    made = (ApprovalDecision.objects.filter(actor=account, request__family_group=family_group)
            .select_related("request", "on_behalf_of").order_by("created_at"))
    for_me = (ApprovalDecision.objects.filter(on_behalf_of=account, request__family_group=family_group)
              .select_related("request", "actor").order_by("created_at"))
    made, for_me = list(made), list(for_me)
    seen = shown_titles(account, family_group, list({d.request for d in made + for_me}))

    def t(req):
        return req.title if req.id in seen or req.requester_id == account.id else f"A request in {_area(req)}"

    def why(d):
        return d.reason if d.request_id in seen or d.request.requester_id == account.id else ""
    return make_file(title="My approvals", fmt=fmt, sections=[
        ("Requests you made", ["Asked", "Request", "Area", "Status", "Deadline", "Version"],
         [[r.created_at, r.title, _area(r), STATUS_LABEL.get(r.status, r.status), r.deadline_at, r.request_version]
          for r in asked]),
        ("Decisions you made", ["When", "Request", "Decision", "For", "Reason"],
         [[d.created_at, t(d.request), d.get_decision_display(), _name(d.on_behalf_of) if d.on_behalf_of_id else "",
           why(d)] for d in made]),
        ("Decided for you by a stand-in", ["When", "Request", "Decision", "By", "Reason"],
         [[d.created_at, t(d.request), d.get_decision_display(), _name(d.actor), why(d)] for d in for_me]),
    ])
