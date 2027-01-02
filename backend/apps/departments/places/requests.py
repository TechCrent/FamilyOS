"""Requests about businesses and properties: asking, answering, sending back, withdrawing, lapsing.

The answer itself is an ordinary approval request (platform/approvals), so it shows in "Needs you" on the phone, the web and
the console, keeps its decision history and tamper-proof chain, and old phones can open and answer it. What the approvals
engine can't know is added here:

- only the answers in the approval's `metadata["decisions"]` are accepted (the engine refuses the rest);
- an approval counts only when `PlaceRequest.approval_id` is that approval: anyone can create an approval request that names
  any record, and it does nothing here;
- one person, one voice: the console and the family member who holds it never count as two;
- an approval is checked again when it would be carried out: the asker and approvers still fit, and the record is as it was.

The kinds (businesses and properties) say how each answer is carried out with `@handles(kind, target_type)` and who
may answer with `@approvers_for(kind, target_type)`. A delete is carried out here for every kind (lifecycle.py)."""

from __future__ import annotations

import datetime
import logging
import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.platform.approvals import hooks
from apps.platform.approvals.depth import APPROVED_STATUSES
from apps.platform.approvals.models import ApprovalAssignment, ApprovalDecision, ApprovalPolicy, ApprovalRequest
from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import people, registry
from .models import PlaceRequest

log = logging.getLogger(__name__)
S = PlaceRequest.Status
AS = ApprovalRequest.Status
OPEN = (S.WAITING, S.SENT_BACK)
OUTCOMES = ("approve", "reject", "send_back", "withdraw", "lapse")
ANSWERS = ("approve", "reject", "return")  # the approvals engine's words; "return" is our "send_back"
LAPSE_DAYS = 14
STATUS_LABEL = {
    S.WAITING: "Waiting for an answer", S.SENT_BACK: "Sent back for more information", S.DONE: "Done", S.REJECTED: "Turned down",
    S.WITHDRAWN: "Withdrawn", S.LAPSED: "No longer possible", S.FAILED: "Could not be carried out", S.RESTORED: "Restored",
    S.ERASED: "Erased", S.KEPT: "Kept hidden",
}

_HANDLERS: dict[tuple[str, str], object] = {}
_APPROVERS: dict[tuple[str, str], object] = {}


def handles(kind: str, target_type: str = "*"):
    """Register fn(request, outcome, decided_by, note) that carries an answer out. outcome: approve | reject | send_back |
    withdraw | lapse. For "approve" it must do the work (or raise); the others only let the record know."""

    def decorator(fn):
        _HANDLERS[(kind, target_type)] = fn
        return fn

    return decorator


def approvers_for(kind: str, target_type: str = "*"):
    """Register fn(request) -> accounts that may answer it now. Used to replace approvers who left and to check an approver
    still may answer. `request` can be an unsaved PlaceRequest (kind, target_type, target_id, family_group, requester)."""

    def decorator(fn):
        _APPROVERS[(kind, target_type)] = fn
        return fn

    return decorator


def _lookup(table, kind, target_type):
    return table.get((kind, target_type)) or table.get((kind, "*"))


def handler_for(kind, target_type):
    return _lookup(_HANDLERS, kind, target_type)


def current_approvers(pr) -> list | None:
    """Who may answer now, or None when this kind doesn't say (then the people first asked stay)."""
    fn = _lookup(_APPROVERS, pr.kind, pr.target_type)
    if fn is not None:
        return _one_per_person([a for a in fn(pr) if a is not None and a.is_active])
    if pr.kind in ("delete", "to_private"):
        return people.current_delete_approvers(pr)
    return None


def _one_per_person(accounts) -> list:
    from apps.departments.businesses.reviewing import one_per_person

    return one_per_person(accounts)


# --- asking ---------------------------------------------------------------------------------------------------------


def _department(target_type: str) -> str:
    return "D05" if str(target_type).startswith("property") else "D06"


def _with_console(accounts, private, need) -> list:
    """The person holding the console may answer a family request from the console as well as from their phone, so both
    show it. It is still one person: one notice (_tell) and one vote. Never for a private one, which the console isn't told of."""
    if private or need != "any":
        return list(accounts)
    from apps.platform.identity.models import UserAccount

    asked = {a.id for a in accounts}
    consoles = [c for c in UserAccount.objects.filter(is_console_holder=True, is_active=True).select_related("person")
                if c.id not in asked and any(people.same(c, a) for a in accounts)]
    return [*accounts, *consoles]


def _pick_approvers(actor, approvers, need) -> list:
    seen, out = set(), []
    for a in approvers or []:
        if a is None or not a.is_active or a.id in seen or people.same(a, actor):
            continue  # nobody answers their own request
        seen.add(a.id)
        out.append(a)
    if not out:
        raise ValidationPlatformError("There is no one who can answer this yet, so it can't be asked.")
    humans = [people.human_id(a) or a.id for a in out]
    if need == "all":
        if len(set(humans)) != len(humans):
            raise ValidationPlatformError("Two answers must come from two different people.")
        return out
    return _one_per_person(out)


def _tell(accounts, pr, title, body="", preview="Update") -> None:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    for a in _one_per_person(a for a in accounts if a is not None and a.is_active):
        create_notification(recipient=a, department=_department(pr.target_type), family_group=pr.family_group, title=title[:255],
                            body=body, locked_preview=preview, source_object_type="ApprovalRequest" if pr.approval_id else "PlaceRequest",
                            source_object_id=str(pr.approval_id or pr.id), tag=Notification.Tag.APPROVALS)


def _audit(pr, action, summary, actor=None) -> None:
    if pr.private:  # whoever reads the whole log never learns what a private one is called
        summary = f"A request about something private: {action.replace('_', ' ')}"
    record_audit(department=_department(pr.target_type), action=f"places.request_{action}", summary=summary[:255], actor=actor,
                 family_group=pr.family_group, object_type="PlaceRequest", object_id=str(pr.id))


def title_of(pr) -> str:
    return pr.approval.title if pr.approval_id else f"{pr.get_kind_display()}: {pr.target_name}"[:255]


def open_request(*, actor, family_group, kind, target_type, record_id, name, approvers, title, summary, reason="", private=False,
                 details=None, decisions=("approve", "reject"), need="any", fingerprint="") -> PlaceRequest:
    """Ask. `approvers` are accounts; need "any": one answer decides; "all": each must approve."""
    if kind not in PlaceRequest.Kind.values:
        raise ValidationPlatformError("That can't be asked for here.")
    if need not in ("any", "all"):
        raise ValidationPlatformError("That can't be asked for here.")
    decisions = [d for d in ANSWERS if d in set(decisions or ())]
    if "approve" not in decisions or "reject" not in decisions:
        raise ValidationPlatformError("A request must allow at least approving and turning down.")
    chosen = _pick_approvers(actor, approvers, need)
    with transaction.atomic():
        try:
            with transaction.atomic():
                pr = PlaceRequest.objects.create(
                    family_group=family_group, kind=kind, target_type=target_type, target_id=record_id, target_name=name[:255],
                    private=bool(private), requester=actor, reason=reason or "", fingerprint=fingerprint or "", details=details or {})
        except IntegrityError as exc:
            raise ValidationPlatformError("There is already a request about this, waiting for an answer.") from exc
        pr.approval = _open_approval(pr, actor, chosen, title, summary, decisions, need)
        pr.save(update_fields=["approval", "updated_at"])
        _tell(chosen, pr, title, summary, "An approval is waiting")
        _audit(pr, "asked", title, actor)
    return pr


def _open_approval(pr, actor, approvers, title, summary, decisions, need) -> ApprovalRequest:
    department = _department(pr.target_type)
    policy = None
    if need == "all":
        policy, _ = ApprovalPolicy.objects.get_or_create(
            family_group=pr.family_group, department=department, code="place_request_all", version=1,
            defaults={"name": "Every named person must approve", "decision_model": "unanimous"})
    req = ApprovalRequest.objects.create(
        family_group=pr.family_group, department=department, policy=policy, policy_version=1, title=title[:255], summary=summary,
        requester=actor, status=AS.IN_REVIEW, source_object_type="PlaceRequest", source_object_id=str(pr.id),
        # No stand-ins: only the people named answer, themselves. Only these answers are accepted, wherever they come from.
        metadata={"submitted_at": timezone.now().isoformat(), "no_stand_in": True, "decisions": decisions, "need": need,
                  "private": bool(pr.private)})
    for a in _with_console(approvers, pr.private, need):
        ApprovalAssignment.objects.create(request=req, assignee=a, assigned_by=actor, reason="Answers a request about a business or property")
    return req


def do_now(*, actor, family_group, kind, target_type, record_id, name, reason="", fingerprint="", private=False) -> PlaceRequest:
    """Nobody has to answer: carried out straight away, and kept as a finished request."""
    with transaction.atomic():
        pr = PlaceRequest.objects.create(
            family_group=family_group, kind=kind, target_type=target_type, target_id=record_id, target_name=name[:255], private=bool(private),
            requester=actor, reason=reason or "", fingerprint=fingerprint or "")
        _call(pr, "approve", actor, "")
        pr.status, pr.closed_at = S.DONE, timezone.now()
        pr.save(update_fields=["status", "closed_at", "updated_at"])
        _audit(pr, "done", f"{pr.get_kind_display()}: {name}", actor)
    return pr


def _place_of(pr):
    """(kind name, record) of the business, property... this is about; a claim or a change of shares belongs to its place."""
    if pr.target_type in ("business_interest", "business_change"):
        from apps.departments.businesses.models import BusinessOwnershipInterest, OwnershipChange

        row = (BusinessOwnershipInterest if pr.target_type == "business_interest" else OwnershipChange).objects.filter(id=pr.target_id).select_related("business").first()
        return "business", row.business if row else None
    if pr.target_type == "property_interest":
        from apps.departments.properties.models import PropertyInterest

        row = PropertyInterest.objects.filter(id=pr.target_id).select_related("property").first()
        return "property", row.property if row else None
    if pr.target_type == "property_upkeep":  # the property's upkeep limit
        kind = registry.kinds().get("property")
        return "property", kind.find(pr.family_group, pr.target_id) if kind is not None else None
    if pr.target_type in ("property_cost", "property_build"):  # a building cost or limit belongs to its property
        from apps.departments.properties.models_building import BuildCost, BuildProject

        if pr.target_type == "property_cost":
            row = BuildCost.objects.filter(id=pr.target_id).select_related("stage__project__property").first()
            return "property", row.stage.project.property if row else None
        row = BuildProject.objects.filter(id=pr.target_id).select_related("property").first()
        return "property", row.property if row else None
    kind = registry.kinds().get(pr.target_type)
    return pr.target_type, kind.find(pr.family_group, pr.target_id) if kind is not None else None


def on_hold(pr) -> str:
    """Why it can't be carried out while its owner's affairs are being settled, or ""."""
    from . import handover

    name, record = _place_of(pr)
    return (handover.blocks(name, record, pr.kind) or "") if record is not None else ""


def open_alone(*, actor, family_group, kind, target_type, record_id, name, reason="", details=None, fingerprint="", private=False,
               days=people.ALONE_DAYS) -> PlaceRequest:
    """Only one adult in the family: no answer is needed. It goes ahead after `days` days unless it is called off."""
    try:
        with transaction.atomic():
            pr = PlaceRequest.objects.create(
                family_group=family_group, kind=kind, target_type=target_type, target_id=record_id, target_name=name[:255], private=bool(private),
                requester=actor, reason=reason or "", fingerprint=fingerprint or "", details=details or {},
                goes_ahead_at=timezone.now() + datetime.timedelta(days=days))
    except IntegrityError as exc:
        raise ValidationPlatformError("There is already a request about this, waiting for an answer.") from exc
    _tell([actor], pr, f"{pr.get_kind_display()}: {name}", f"Nobody else needs to answer. It goes ahead on {pr.goes_ahead_at:%d %b %Y} unless you call it off.",
          "Waiting")
    _audit(pr, "asked", f"{pr.get_kind_display()}: {name} (goes ahead after {days} days)", actor)
    return pr


# --- the answer -------------------------------------------------------------------------------------------------------


def _assignees(approval) -> list:
    return [a.assignee for a in ApprovalAssignment.objects.filter(request=approval, is_active=True).select_related("assignee__person")]


def _votes(approval, assignees) -> dict:
    """Each approver's latest answer since it was last asked, by account id. Only their own answer counts."""
    ids = {a.id for a in assignees}
    qs = ApprovalDecision.objects.filter(request=approval, actor_id__in=ids, on_behalf_of__isnull=True, decision__in=ANSWERS)
    since = (approval.metadata or {}).get("submitted_at")
    if since:
        qs = qs.filter(created_at__gte=since)
    latest = {}
    for d in qs.order_by("created_at", "id"):
        latest[d.actor_id] = d.decision
    return latest


def _row(approval):
    try:
        pr_id = uuid.UUID(str(approval.source_object_id))
    except (ValueError, TypeError):
        return None
    # An approval counts only when the request itself holds its id: anyone can create an approval that names any record.
    return PlaceRequest.objects.select_for_update(of=("self",)).filter(id=pr_id, approval_id=approval.id).select_related("family_group", "requester__person").first()


def _set_approval(approval, status) -> None:
    if approval is not None and approval.status != status:
        approval.status = status
        approval.save(update_fields=["status", "updated_at"])


def _reason_of(approval, decision) -> str:
    d = ApprovalDecision.objects.filter(request=approval, decision=decision).order_by("-created_at").first()
    return d.reason if d is not None else ""


@transaction.atomic
def on_decision(approval: ApprovalRequest) -> None:
    """Called after every decision on an approval request about a place, wherever it was made."""
    pr = _row(approval)
    if pr is None or pr.status not in OPEN:
        return
    if approval.status == AS.WITHDRAWN:
        return _finish(pr, S.WITHDRAWN, "withdraw", "Withdrawn by the person who asked.")
    if approval.status in (AS.CLOSED, AS.EXPIRED):
        return _finish(pr, S.LAPSED, "lapse", "It is no longer possible.")
    if pr.status == S.SENT_BACK:
        return  # waits for the person who asked
    assignees = _assignees(approval)
    votes = _votes(approval, assignees)
    if approval.status == AS.REJECTED or "reject" in votes.values():
        return _finish(pr, S.REJECTED, "reject", _reason_of(approval, "reject") or "Not approved.")
    if approval.status == AS.RETURNED or "return" in votes.values():
        return _send_back(pr, approval)
    approving = _approving(pr, approval, assignees, votes)
    if approving is None:
        if approval.status in APPROVED_STATUSES:  # an answer from someone who may no longer answer doesn't count
            _set_approval(approval, AS.IN_REVIEW)
        return
    problem = _unsound(pr, approving)
    if problem:
        return _finish(pr, S.LAPSED, "lapse", problem)
    _carry_out(pr, approval)


hooks.register("PlaceRequest", on_decision)


def _approving(pr, approval, assignees, votes):
    """The approvers whose yes decides it, or None when it isn't decided yet."""
    need = (approval.metadata or {}).get("need", "any")
    current = current_approvers(pr)
    allowed = {a.id for a in assignees} if current is None else {a.id for a in _with_console(current, pr.private, need)}
    yes = [a for a in assignees if votes.get(a.id) == "approve" and a.id in allowed]
    if need == "any":
        return yes or None
    needed = assignees if current is None else current
    return yes if needed and all(votes.get(a.id) == "approve" for a in needed) and len(yes) == len(needed) else None


def _unsound(pr, voters) -> str:
    """Anything about who is answering, or what is answered, that is no longer right."""
    from apps.platform.authz.services import has_active_membership

    asker = pr.requester
    if asker is None or not asker.is_active or not has_active_membership(person=asker.person, family_group=pr.family_group):
        return "The person who asked is no longer an active member."
    humans = set()
    for a in voters:
        if people.same(a, asker):
            return "The person who asked can't also answer."
        h = people.human_id(a) or a.id
        if h in humans:
            return "Two answers must come from two different people."
        humans.add(h)
    return on_hold(pr) or changed_since_asked(pr)


def changed_since_asked(pr) -> str:
    """"" when the record is as it was when asked (or can't be compared), else a plain sentence."""
    kind = registry.kinds().get(pr.target_type)
    if kind is None or not pr.fingerprint:
        return ""
    record = kind.find(pr.family_group, pr.target_id)
    if record is None:
        return "It was changed or removed after it was asked."
    # A registration may be corrected while it waits: whoever answers looks at it as it is now.
    if pr.kind != "register" and kind.fingerprint(record) != pr.fingerprint:
        return "It changed after it was asked. Ask again if you still want it."
    return ""


def _decider(approval):
    d = ApprovalDecision.objects.filter(request=approval, decision="approve").select_related("actor").order_by("-created_at").first()
    return d.actor if d is not None else None


def _call(pr, outcome, decided_by, note):
    fn = handler_for(pr.kind, pr.target_type)
    if fn is None:
        if outcome == "approve":
            raise ValidationPlatformError("That can't be carried out here.")
        return
    fn(pr, outcome, decided_by, note)


def _carry_out(pr, approval) -> None:
    decided_by = _decider(approval)
    try:
        with transaction.atomic():  # a failure undoes only the carrying out; the answer stays on record
            _call(pr, "approve", decided_by, "")
    except (ValidationPlatformError, PermissionDeniedError) as exc:
        return _finish(pr, S.LAPSED, "lapse", str(getattr(exc, "detail", exc)))
    except Exception:  # a bug must not lose the answer, nor leave things half changed
        log.exception("carrying out place request %s failed", pr.id)
        return _finish(pr, S.FAILED, "lapse", "Something went wrong, and nothing was changed.", call=False)
    pr.refresh_from_db()
    now = timezone.now()
    if pr.status in OPEN:
        pr.status = S.DONE
    pr.closed_at = pr.closed_at or now
    pr.goes_ahead_at = None
    pr.save()
    _set_approval(approval, AS.APPROVED)
    _audit(pr, "done", f"{title_of(pr)} was approved", decided_by)
    _tell([pr.requester], pr, f"Approved: {title_of(pr)}", _after_words(pr), "Request answered")


def _after_words(pr) -> str:
    if pr.kind == "delete" and pr.restorable_until:
        return f"It is deleted. You, or the console, can bring it back until {pr.restorable_until:%d %b %Y}."
    return ""


def _send_back(pr, approval) -> None:
    note = _reason_of(approval, "return") or "More information is needed."
    pr.status, pr.note = S.SENT_BACK, note
    pr.save(update_fields=["status", "note", "updated_at"])
    _safe_call(pr, "send_back", None, note)
    _audit(pr, "sent_back", f"{title_of(pr)} was sent back")
    _tell([pr.requester], pr, f"Sent back: {title_of(pr)}", note + "\nChange what is needed, then send it again.", "Request answered")


def _safe_call(pr, outcome, decided_by, note) -> None:
    try:
        with transaction.atomic():
            _call(pr, outcome, decided_by, note)
    except Exception:
        log.exception("place request %s: handling %s failed", pr.id, outcome)


def _finish(pr, status, outcome, note, call=True) -> None:
    """Close it without carrying anything out (turned down, withdrawn, no longer possible, failed)."""
    now = timezone.now()
    pr.status, pr.note, pr.closed_at, pr.goes_ahead_at = status, note, now, None
    pr.save(update_fields=["status", "note", "closed_at", "goes_ahead_at", "updated_at"])
    approval = pr.approval
    if approval is not None and approval.status in (AS.IN_REVIEW, AS.SUBMITTED, AS.CLARIFICATION, AS.RETURNED, *APPROVED_STATUSES):
        _set_approval(approval, {S.REJECTED: AS.REJECTED, S.WITHDRAWN: AS.WITHDRAWN}.get(status, AS.CLOSED))
    if call:
        _safe_call(pr, outcome, None, note)
    _audit(pr, status, f"{title_of(pr)}: {STATUS_LABEL[status].lower()}")
    if status == S.WITHDRAWN:
        _tell(_assignees(approval) if approval is not None else [], pr, f"Withdrawn: {title_of(pr)}", "It no longer needs your answer.")
        return
    words = {S.REJECTED: "was not approved", S.LAPSED: "can't go ahead", S.FAILED: "could not be carried out"}[status]
    _tell([pr.requester], pr, f"{title_of(pr)} {words}", note if status != S.REJECTED else (note if note != "Not approved." else ""), "Request answered")


def finish(pr, status, outcome, note) -> None:
    """For the daily jobs: close a request that is still open."""
    _finish(pr, status, outcome, note)


# --- asking again, calling off, answering from older screens ---------------------------------------------------------


def _locked(request_id, family_group):
    pr = PlaceRequest.objects.filter(id=request_id, family_group=family_group).select_related("approval").first()
    if pr is None:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    if pr.approval_id:
        ApprovalRequest.objects.select_for_update().filter(pk=pr.approval_id).first()  # one lock order: the approval, then the request
    return PlaceRequest.objects.select_for_update(of=("self",)).select_related("approval", "requester__person", "family_group").get(pk=pr.pk)


def _is_asker(pr, actor) -> bool:
    return pr.requester_id == actor.id or (pr.requester is not None and people.same(pr.requester, actor))


@transaction.atomic
def withdraw(*, request: PlaceRequest, actor) -> PlaceRequest:
    from apps.platform.approvals.services import withdraw_request

    pr = _locked(request.id, request.family_group)
    if not _is_asker(pr, actor):
        raise PermissionDeniedError("Only the person who asked can call it off.")
    if pr.status not in OPEN:
        raise ValidationPlatformError("Already decided.")
    if pr.approval_id and pr.approval.status not in (AS.WITHDRAWN, AS.CLOSED):
        withdraw_request(request=pr.approval, actor=pr.requester, reason="Withdrawn by the person who asked")  # tells on_decision
        pr.refresh_from_db()
    if pr.status in OPEN:  # no approval behind it, or it was already returned
        _finish(pr, S.WITHDRAWN, "withdraw", "Withdrawn by the person who asked.")
    return pr


@transaction.atomic
def resubmit(*, request: PlaceRequest, actor, note: str) -> PlaceRequest:
    """After "send_back": the same approval is reopened and the approvers are asked again."""
    from apps.platform.approvals.services import add_discussion, submit_request

    pr = _locked(request.id, request.family_group)
    if not _is_asker(pr, actor):
        raise PermissionDeniedError("Only the person who asked can send it again.")
    if pr.status != S.SENT_BACK or pr.approval is None:
        raise ValidationPlatformError("It isn't waiting to be sent again.")
    note = (note or "").strip()
    if len(note) < 3:
        raise ValidationPlatformError("Say what you changed, in a few words.")
    kind = registry.kinds().get(pr.target_type)
    if kind is not None:
        record = kind.find(pr.family_group, pr.target_id)
        if record is None:
            raise ValidationPlatformError("It was changed or removed after it was asked.")
        pr.fingerprint = kind.fingerprint(record)  # what is asked about now, after the changes
    current = current_approvers(pr)
    if current is not None and not current:
        raise ValidationPlatformError("There is no one who can answer this yet, so it can't be sent again.")
    pr.status, pr.note = S.WAITING, ""
    pr.save(update_fields=["status", "note", "fingerprint", "updated_at"])
    approval = pr.approval
    if current is not None:
        _sync_assignees(pr, approval, current, tell=False)
    submit_request(request=approval, actor=pr.requester)  # votes before this no longer count
    add_discussion(request=approval, actor=pr.requester, body=note, visibility="requester")
    _tell(_assignees(approval), pr, f"Sent again: {approval.title}", note, "An approval is waiting")
    _audit(pr, "resubmitted", f"{approval.title} was sent again", actor)
    return pr


@transaction.atomic
def sync_after_submit(approval) -> None:
    """The old screens can send a returned approval again through the approvals engine; the request follows."""
    pr = _row(approval)
    if pr is not None and pr.status == S.SENT_BACK and approval.status in (AS.IN_REVIEW, AS.SUBMITTED):
        pr.status, pr.note = S.WAITING, ""
        pr.save(update_fields=["status", "note", "updated_at"])


def decide(*, request: PlaceRequest, actor, decision: str, note: str = "") -> PlaceRequest:
    """For the old review endpoints: approve, reject or send_back, through the approvals engine."""
    from apps.platform.approvals.services import record_decision

    if decision not in ("approve", "reject", "send_back"):
        raise ValidationPlatformError("Approve it, turn it down or send it back.")
    pr = PlaceRequest.objects.select_related("approval", "requester").filter(pk=request.pk).first()
    if pr is None or pr.approval is None or actor.id not in {a.id for a in _assignees(pr.approval)}:
        raise PermissionDeniedError("Not found, or it isn't yours to answer.")
    if pr.status == S.SENT_BACK:
        raise ValidationPlatformError("It was sent back. It waits for the person who asked.")
    if pr.status not in OPEN:
        raise ValidationPlatformError("Already decided.")
    note = (note or "").strip()
    if decision != "approve" and not note:
        raise ValidationPlatformError("Say why, in a few words.")
    record_decision(request=pr.approval, actor=actor, decision="return" if decision == "send_back" else decision, reason=note)
    pr.refresh_from_db()
    return pr


# --- keeping the approvers right --------------------------------------------------------------------------------------


def _sync_assignees(pr, approval, current, *, tell=True) -> tuple[list, list]:
    """Ask the people who should answer now; stop asking those who can't. Returns (added, removed)."""
    have = {a.assignee_id: a for a in ApprovalAssignment.objects.filter(request=approval, is_active=True).select_related("assignee")}
    want = {a.id: a for a in _with_console(current, pr.private, (approval.metadata or {}).get("need", "any"))}
    removed = [have[i].assignee for i in have if i not in want]
    added = [want[i] for i in want if i not in have]
    for i in have:
        if i not in want:
            have[i].is_active = False
            have[i].save(update_fields=["is_active", "updated_at"])
    for a in added:
        ApprovalAssignment.objects.create(request=approval, assignee=a, assigned_by=pr.requester, reason="Takes over answering a request")
    if tell:
        _tell(added, pr, approval.title, approval.summary, "An approval is waiting")
        _tell(removed, pr, f"No longer needs your answer: {approval.title}", "Someone else answers it now.")
    return added, removed


@transaction.atomic
def reassign(request: PlaceRequest) -> bool:
    """An approver who left, died or lost the right is replaced. Nobody left to ask: the person who asked is told, once."""
    pr = _locked(request.id, request.family_group)
    approval = pr.approval
    if pr.status != S.WAITING or approval is None:
        return False
    current = current_approvers(pr)
    if current is None:
        return False
    added, removed = _sync_assignees(pr, approval, current)
    changed = bool(added or removed)
    if not current and not (pr.details or {}).get("nobody_told"):
        pr.details = {**(pr.details or {}), "nobody_told": True}
        pr.save(update_fields=["details", "updated_at"])
        _tell([pr.requester], pr, f"Nobody is left to answer: {approval.title}",
              "The people who could answer are no longer able to. It stays open for now and closes by itself if nobody can answer.")
        changed = True
    elif current and (pr.details or {}).get("nobody_told"):
        pr.details = {k: v for k, v in (pr.details or {}).items() if k != "nobody_told"}
        pr.save(update_fields=["details", "updated_at"])
    if changed and current:
        on_decision(approval)  # the people who remain may already have answered
    return changed


# --- reading ----------------------------------------------------------------------------------------------------------


def open_for(target_type, record_id, kind=None):
    qs = PlaceRequest.objects.filter(target_type=target_type, target_id=record_id, status__in=OPEN)
    if kind:
        qs = qs.filter(kind=kind)
    return qs.select_related("approval", "requester__person").order_by("-created_at").first()


def may_answer(pr, account) -> list:
    """What this account may answer right now."""
    approval = pr.approval
    if approval is None or pr.status != S.WAITING or approval.status not in (AS.SUBMITTED, AS.IN_REVIEW, AS.CLARIFICATION):
        return []
    if account.id not in {a.id for a in _assignees(approval)} or (pr.requester is not None and people.same(pr.requester, account)):
        return []
    return list((approval.metadata or {}).get("decisions") or ["approve", "reject"])


def may_see(pr, account) -> bool:
    if account is None:
        return False
    if _is_asker(pr, account):
        return True
    if pr.approval_id and ApprovalAssignment.objects.filter(request_id=pr.approval_id, assignee=account).exists():
        return True
    if pr.private:
        kind = registry.kinds().get(pr.target_type)
        record = kind.find(pr.family_group, pr.target_id, deleted=True) if kind is not None else None
        return bool(record is not None and people.is_owner(account, kind, record, pr.family_group))
    return people.is_console(account)


def is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def record_of(pr, account) -> dict | None:
    """{"type","id","label","name"} of the record this is about, only if this account may open it."""
    from apps.platform.authz.record_visibility import can_view_record

    kind = registry.kinds().get(pr.target_type)
    if kind is None or not can_view_record(account=account, family_group=pr.family_group, object_type=kind.source_type, object_id=pr.target_id):
        return None
    record = kind.find(pr.family_group, pr.target_id)
    if record is None:
        return None
    return {"type": kind.name, "id": str(pr.target_id), "label": kind.label, "name": str(getattr(record, "name", None) or pr.target_name)}


def waiting_for(pr) -> list[str]:
    if pr.approval is None:
        return []
    votes = _votes(pr.approval, _assignees(pr.approval))
    return ["the console" if getattr(a, "is_console_holder", False) else people.who(a)
            for a in _one_per_person(_assignees(pr.approval)) if votes.get(a.id) != "approve"]


def status_label(pr) -> str:
    if pr.status == S.WAITING:
        if pr.goes_ahead_at and pr.approval is None:
            return f"Goes ahead on {pr.goes_ahead_at:%d %b %Y} unless you call it off"
        names = waiting_for(pr)
        return "Waiting for " + " and ".join(names) if names else STATUS_LABEL[S.WAITING]
    return STATUS_LABEL[pr.status]


def brief(request: PlaceRequest, account) -> dict | None:
    """What a screen needs to show a request to this account, or None when they may not see it."""
    if request is None or not may_see(request, account):
        return None
    asked = _is_asker(request, account)
    return {
        "id": str(request.id), "kind": request.kind, "status": request.status, "status_label": status_label(request) if not (yours := may_answer(request, account)) else "Waiting for you",
        "note": request.note, "approval_id": str(request.approval_id) if request.approval_id else None, "by_me": asked,
        "can_withdraw": asked and request.status in OPEN,
        "can_resubmit": asked and request.status == S.SENT_BACK,
        "decisions": yours,
        "name": request.target_name, "target_type": request.target_type, "target_id": str(request.target_id),
        "goes_ahead_at": request.goes_ahead_at, "restorable_until": request.restorable_until,
    }
