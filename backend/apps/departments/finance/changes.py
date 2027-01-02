"""Deleting and correcting books, each with another adult's approval.

Why the approvals engine: a request here is an ordinary approval request (platform/approvals), so it shows in the
approvals pages of the phone and the console, keeps the decision history and its tamper-proof chain, and every
approver can decide it there. Its rules are not weakened: the requester never approves (self-approval is refused by
the engine, and the console and its steward count as one person), and each approver counts once. What the engine
can't know is added here: an approval only counts when every approver said exactly "approve" (an abstention or a
conditional answer doesn't), and again when it is carried out every approver must still be an active adult member.

Who approves
  - Delete: the console AND one other adult. When the console's own person asks, the console is the asker and one
    other adult approves, so one person never finishes it alone.
  - Correct: one other adult (the console may be that adult if it can see the book).
  - A family book: someone who already approves its money, else another adult with access. A private book: an adult
    the owner picks, who sees only its name and the reason. Never under 18, never from outside the family.

A delete hides the record (archived, or `deleted_at`) and is restorable for 30 days by the requester or the console.
After that (changes_clean.py) a never-used record is erased; one with real records stays hidden and keeps them.
"""

from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.approvals import hooks
from apps.platform.approvals.models import (
    ApprovalAssignment,
    ApprovalDecision,
    ApprovalPolicy,
    ApprovalRequest,
)
from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import is_minor
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import changes_checks as chk
from . import keepers, ledger
from . import services as fin
from .models import FinancialAccount, FinancialEntity, Investment, LedgerAccount
from .models_changes import FinanceChange

log = logging.getLogger(__name__)
S = FinanceChange.Status
AS = ApprovalRequest.Status
RESTORE_DAYS = 30
ASK_VALID_DAYS = 14
ANSWERED_DAYS = 7  # how long an answered request stays in the list
APPROVED_LIKE = {AS.APPROVED, AS.CONDITIONALLY_APPROVED, AS.PARTIALLY_APPROVED, AS.EMERGENCY_APPROVED}


# --- who is who -------------------------------------------------------------------------------------------------------


def console_account():
    from apps.platform.identity.models import UserAccount

    return UserAccount.objects.filter(is_console_holder=True, is_active=True).order_by("created_at").first()


def _same(a, b) -> bool:
    from apps.surfaces.console import same_human

    return same_human(a, b)


def _who(account) -> str:
    from apps.surfaces.console import name_of

    return name_of(account) or getattr(account, "username", "Someone")


def adult_ok(account, family_group) -> bool:
    """An active adult member of this family, with a family app account. Never the console, never a child, never anyone
    outside the family."""
    person = getattr(account, "person", None)
    return bool(account is not None and account.is_active and getattr(account, "realm", "family") == "family"
                and not getattr(account, "is_console_holder", False) and person is not None
                and not person.is_deceased and not is_minor(person)
                and has_active_membership(person=person, family_group=family_group))


def _asked_by_console(actor) -> bool:
    """The console, or the family member who holds it, is asking: the console's own yes is the asking."""
    console = console_account()
    return console is not None and _same(actor, console)


def candidates(actor, entity, kind: str) -> dict:
    """Who can be asked. `adults` are the people the requester may pick; `console` says whether the console must
    (delete) or may (correct) also approve."""
    family = entity.family_group
    pool = []
    if entity.is_personal:
        from apps.platform.identity.models import UserAccount

        pool = [a for a in UserAccount.objects.filter(is_active=True, realm="family", is_console_holder=False)
                .select_related("person")]
    else:
        pool = list(fin.approvers(entity))
        if not pool:
            pool = [g.account for g in fin.active_grants(entity).select_related("account__person")] + keepers.keepers_of(entity) \
                   + fin.family_approvers(family)
    console = console_account()
    own = console is not None and _same(actor, console)
    seen, adults = set(), []
    for a in pool:
        if a.id in seen or a.id == actor.id or _same(a, actor) or not adult_ok(a, family):
            continue
        if kind == "delete" and console is not None and not own and _same(a, console):
            continue  # the person who holds the console can't give both approvals
        seen.add(a.id)
        adults.append(a)
    sees = console is not None and fin.access_of(console, entity).view and not entity.is_personal
    return {"adults": adults,
            "console_must": kind == "delete" and console is not None and not own,
            "console_may": kind == "correct" and sees and not own,
            "console": console}


def _pick(actor, entity, kind: str, approver_id) -> list:
    """The approvers for this request, or a plain reason there are none."""
    c = candidates(actor, entity, kind)
    picked = None
    if approver_id:
        console = c["console"]
        if console is not None and str(approver_id) == str(console.id):
            if kind == "delete":
                raise ValidationPlatformError("The console approves a delete anyway. Choose an adult.")
            if not c["console_may"]:
                raise ValidationPlatformError("The console can't see this book. Choose an adult.")
            return [console]
        picked = next((a for a in c["adults"] if str(a.id) == str(approver_id)), None)
        if picked is None:
            raise ValidationPlatformError("That person can't approve this. Choose an adult family member who has access, other than you.")
    if picked is None:
        if not c["adults"]:
            raise ValidationPlatformError("No other adult has access to this book. Give someone access first.")
        raise ValidationPlatformError("Choose the adult who will approve it with the console." if kind == "delete" else "Choose who will approve it.")
    out = [picked]
    if c["console_must"]:
        out.append(c["console"])
    return out


# --- asking ---------------------------------------------------------------------------------------------------------


def may_ask(actor, entity, target_type: str, obj) -> None:
    a = fin.access_of(actor, entity)
    from apps.departments.places import handover

    stop = handover.book_blocks(entity, "delete" if target_type != "transaction" else "edit")
    if stop:
        raise ValidationPlatformError(stop)
    if not getattr(actor, "is_active", True) or fin.is_circle(actor):
        raise PermissionDeniedError("Not allowed.")
    if fin.is_child(actor) and not a.guardian:
        raise PermissionDeniedError("Someone under 18 can't do this. A parent or guardian asks for them.")
    if not a.summary or a.via_emergency or a.minor:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    if entity.is_personal:
        if not (a.owner or a.guardian):
            raise PermissionDeniedError("Only the owner, or whoever looks after their money, can do this.")
    elif not a.manage and not (target_type in ("transaction", "opening_balance", "debt_repayment") and obj.account_id and obj.account.is_kept
                               and keepers.may_move(actor, obj.account)):
        # Whoever keeps an account asks to correct its records, managing the book or not: nobody else may. An adult still approves.
        raise PermissionDeniedError("You need manage access to ask for this.")
    if target_type == "account" and obj.is_kept and not keepers.may_move(actor, obj):
        # They can see the account, so they are told who can ask (a refusal would only read "no access").
        raise ValidationPlatformError(f"{keepers.name(obj.keeper)} keeps this account, so they ask." if obj.keeper_id else
                                      f"{keepers.answers_for(obj) or 'Whoever records it'} has to ask: they record this account for {keepers.holder(obj)}.")


def _label(target_type: str) -> str:
    return chk.LABELS.get(target_type, "record")


def ask(*, actor, family_group, kind: str, target_type: str, target_id, reason: str, approver_id=None, changes=None) -> FinanceChange:
    from . import changes_correct as cor

    fin._member(actor, family_group)
    if kind not in ("delete", "correct"):
        raise ValidationPlatformError("Ask to delete or to correct.")
    if kind == "delete" and target_type not in chk.DELETABLE or kind == "correct" and target_type not in cor.CORRECTABLE:
        raise ValidationPlatformError("That can't be asked for here.")
    found = chk.find(family_group, target_type, target_id)
    if found is None:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    obj, entity = found
    may_ask(actor, entity, target_type, obj)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValidationPlatformError("Say why, in a few words.")
    if FinanceChange.objects.filter(family_group=family_group, target_type=target_type, target_id=obj.id, status=S.WAITING).exists():
        raise ValidationPlatformError("There is already a request about this, waiting for an answer.")
    before = after = {}
    impact = {}
    if kind == "delete":
        blocks = chk.blockers(target_type, obj)
        if blocks:
            raise ValidationPlatformError("It can't go yet. " + " ".join(blocks))
        impact = chk.impact(target_type, obj)
    else:
        before, after = cor.plan(actor, target_type, obj, entity, changes or {})
    if entity.is_personal:  # private money: the owner (or a child's guardian) does it alone, at once; approver_id from old phones is ignored
        from . import changes_private

        return changes_private.act(actor=actor, family_group=family_group, kind=kind, target_type=target_type, obj=obj, entity=entity,
                                   reason=reason, before=before, after=after, impact=impact)
    approvers = _pick(actor, entity, kind, approver_id)
    name = chk.name_of(target_type, obj)
    with transaction.atomic():
        change = FinanceChange.objects.create(
            family_group=family_group, kind=kind, target_type=target_type, target_id=obj.id, target_name=name, entity_ref=entity.id,
            requester=actor, reason=reason, private_book=entity.is_personal, fingerprint=chk.fingerprint(target_type, obj),
            impact=impact, before=before, after=after)
        change.approval = _open_approval(change, actor, approvers, name)
        change.save(update_fields=["approval", "updated_at"])
        fin._event(entity, actor, f"{kind}_asked", f"Asked to {kind} the {_label(target_type)} {name}", obj if kind == "delete" else None)
    return change


def _title(change, name=None) -> str:
    name = name or change.target_name
    if change.target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.title(change, name)
    if change.kind == "delete":
        return f"Delete {name}"[:200]
    return f"Correct {name}"[:200]


def _open_approval(change, actor, approvers, name) -> ApprovalRequest:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    policy, _ = ApprovalPolicy.objects.get_or_create(
        family_group=change.family_group, department="D07", code="finance_change", version=1,
        defaults={"name": "Delete or correct books", "decision_model": "unanimous"})
    title = _title(change, name)
    what = "delete" if change.kind == "delete" else "correct a figure of"
    short = f"{_who(actor)} asks to {what} the {_label(change.target_type)} '{name}'.\nReason: {change.reason}"
    if change.target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        short = fdc.sentence(change, _who(actor), name)
    summary = short + _details(change)
    req = ApprovalRequest.objects.create(
        family_group=change.family_group, department="D07", policy=policy, policy_version=1, title=title, summary=summary,
        requester=actor, status=AS.IN_REVIEW, source_object_type="FinanceChange", source_object_id=str(change.id),
        # No stand-ins: only the people named decide, themselves.
        metadata={"submitted_at": timezone.now().isoformat(), "no_stand_in": True})
    for a in approvers:
        ApprovalAssignment.objects.create(request=req, assignee=a, assigned_by=actor, reason="Approves a change to the books")
        create_notification(recipient=a, department="D07", family_group=change.family_group, title=title, body=short,
                            locked_preview="An approval is waiting", source_object_type="ApprovalRequest",
                            source_object_id=str(req.id), tag=Notification.Tag.APPROVALS)
    _tell_managers(change, actor, approvers, title, short)
    record_audit(department="D07", action=f"finance.change_{change.kind}_asked", summary=title, actor=actor,
                 family_group=change.family_group, object_type="FinanceChange", object_id=str(change.id))
    return req


def _tell_managers(change, actor, approvers, title, short) -> None:
    """The book's other managers hear that a change waits for someone else. Opening it shows the book: the request itself is only
    for those who decide it."""
    book = None if change.private_book else FinancialEntity.objects.filter(id=change.entity_ref).first()
    if book is not None:
        fin.tell_managers(approvers, book, title, short, book, actor)


def _details(change) -> str:
    """What the request would do, in plain words, for the approval's own text (older phones show only that). A deletion of a
    private book names nothing but the book and the reason. A correction shows that one record's old and new figures to its
    approver, and nothing else of the book."""
    from . import changes_correct as cor

    if change.kind == "delete":
        return "" if change.private_book or not change.impact else "\nWhat goes: " + chk.describe(change.target_type, change.impact)
    lines = [f"{r['label']}: {r['before']} -> {r['after']}" for r in cor.rows(change)]
    return ("\n" + "\n".join(lines)) if lines else ""


def _tell(accounts, change, title, body="", preview="Finance update") -> None:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    seen = set()
    for a in accounts:
        if a is None or a.id in seen or not a.is_active:
            continue
        seen.add(a.id)
        create_notification(recipient=a, department="D07", family_group=change.family_group, title=title[:255], body=body,
                            locked_preview=preview, source_object_type="ApprovalRequest" if change.approval_id else "FinanceChange",
                            source_object_id=str(change.approval_id or change.id), tag=Notification.Tag.APPROVALS)


def _assignees(change) -> list:
    if not change.approval_id:
        return []
    return [a.assignee for a in ApprovalAssignment.objects.filter(request_id=change.approval_id, is_active=True).select_related("assignee__person")]


# --- the answer -------------------------------------------------------------------------------------------------------


def _votes(approval, assignees) -> dict:
    """Each approver's latest vote since it was opened, by account id. Only their own vote counts."""
    ids = {a.id for a in assignees}
    since = (approval.metadata or {}).get("submitted_at")
    qs = ApprovalDecision.objects.filter(request=approval, actor_id__in=ids, on_behalf_of__isnull=True)
    if since:
        qs = qs.filter(created_at__gte=since)
    latest = {}
    for d in qs.order_by("created_at", "id"):
        if d.decision in ("approve", "reject", "abstain", "conditional", "partial"):
            latest[d.actor_id] = d.decision
    return latest


@transaction.atomic
def on_decision(approval: ApprovalRequest) -> None:
    """Called after every decision on one of these requests, wherever it was made."""
    change = FinanceChange.objects.select_for_update().filter(id=approval.source_object_id).first()
    if change is None or change.status != S.WAITING or change.approval_id != approval.id:
        return
    assignees = _assignees(change)
    votes = _votes(approval, assignees)
    if change.private_book and approval.status != AS.WITHDRAWN:  # private money is changed by its owner alone: an answer that comes now is not carried out
        from .changes_private import CLOSED_WORDS

        return _finish(change, S.LAPSED, CLOSED_WORDS)
    if approval.status == AS.WITHDRAWN:
        return _finish(change, S.WITHDRAWN, "Withdrawn by the person who asked.")
    if approval.status == AS.REJECTED or any(v == "reject" for v in votes.values()):
        return _finish(change, S.REJECTED, "Not approved.")
    if approval.status in (AS.RETURNED, AS.WITHDRAWN, AS.CLOSED, AS.EXPIRED):
        return _finish(change, S.REJECTED, "Sent back without an approval.")
    if not assignees or not all(votes.get(a.id) == "approve" for a in assignees):
        if approval.status in APPROVED_LIKE:  # an abstention or a conditional answer isn't a yes
            approval.status = AS.IN_REVIEW
            approval.save(update_fields=["status", "updated_at"])
        return
    problem = _unsound(change, assignees)
    if problem:
        return _finish(change, S.LAPSED, problem)
    try:
        with transaction.atomic():  # a failure undoes only the carrying out; the answer stays on record
            _carry_out(change, assignees)
    except (ValidationPlatformError, PermissionDeniedError) as exc:
        return _finish(change, S.LAPSED, str(exc.detail if hasattr(exc, "detail") else exc))
    except Exception:  # a bug must not lose the approvals, nor leave the books half changed
        log.exception("carrying out finance change %s failed", change.id)
        return _finish(change, S.FAILED, "Something went wrong, and nothing was changed.")


hooks.register("FinanceChange", on_decision)


def _unsound(change, assignees) -> str:
    """Anything about who is deciding that is no longer right."""
    requester = change.requester
    if requester is None or not requester.is_active or not has_active_membership(person=requester.person, family_group=change.family_group):
        return "The person who asked is no longer an active member."
    humans = set()
    entity = FinancialEntity.all_objects.filter(id=change.entity_ref).first() if change.entity_ref else None
    allowed = {a.id for a in candidates(requester, entity, change.kind)["adults"]} if entity is not None else set()
    for a in assignees:
        if getattr(a, "is_console_holder", False):
            if not a.is_active:
                return "The console is no longer available."
        elif not adult_ok(a, change.family_group):
            return "An approver is no longer an active adult member of the family."
        if _same(a, requester):
            return "The person who asked can't also approve."
        from apps.surfaces.console import human_of

        h = human_of(a)
        if h is None or h.id in humans:
            return "Two approvals must come from two different people."
        humans.add(h.id)
        if not getattr(a, "is_console_holder", False) and a.id not in allowed:
            return "An approver may no longer approve for this book."
    return ""


def _finish(change, status, note) -> None:
    now = timezone.now()
    change.status, change.note, change.closed_at = status, note, now
    change.save(update_fields=["status", "note", "closed_at", "updated_at"])
    req = change.approval
    if req is not None and status in (S.LAPSED, S.FAILED, S.WITHDRAWN) and req.status in (AS.IN_REVIEW, AS.SUBMITTED, AS.CLARIFICATION, *APPROVED_LIKE):
        req.status = AS.WITHDRAWN if status == S.WITHDRAWN else AS.CLOSED
        req.save(update_fields=["status", "updated_at"])
    words = {S.REJECTED: "was not approved", S.LAPSED: "can't go ahead", S.FAILED: "could not be carried out", S.WITHDRAWN: "was withdrawn"}[status]
    record_audit(department="D07", action=f"finance.change_{status}", summary=f"{_title(change)} {words}: {note}"[:255], actor=None,
                 family_group=change.family_group, object_type="FinanceChange", object_id=str(change.id))
    if status == S.WITHDRAWN:
        _tell([a for a in _assignees(change)], change, f"Withdrawn: {_title(change)}", "It no longer needs your answer.")
        return
    _tell([change.requester], change, f"{_title(change)} {words}", note if status != S.REJECTED else "")


def _carry_out(change, assignees) -> None:
    from . import changes_correct as cor
    from . import family_debt_changes as fdc

    requester = change.requester
    found = chk.find(change.family_group, change.target_type, change.target_id)
    if found is None:
        raise ValidationPlatformError("It was changed or removed after it was asked.")
    obj, entity = found
    FinancialEntity.all_objects.select_for_update().filter(pk=entity.pk).first()  # the book, last in the lock order: no money lands while it is checked
    may_ask(requester, entity, change.target_type, obj)
    if chk.fingerprint(change.target_type, obj) != change.fingerprint:
        raise ValidationPlatformError("It changed after it was asked. Ask again if you still want it.")
    human = next((a for a in assignees if not getattr(a, "is_console_holder", False)), assignees[0] if assignees else None)
    if change.kind == "delete":
        blocks = chk.blockers(change.target_type, obj)
        if blocks:
            raise ValidationPlatformError("It can't go yet. " + " ".join(blocks))
        _hide(change, obj, entity, requester)
        change.status = S.DONE
        change.restorable_until = timezone.now() + datetime.timedelta(days=RESTORE_DAYS)
        words = f"Deleted: {change.target_name}"
        extra = f"You, or the console, can restore it for {RESTORE_DAYS} days."
    else:
        change.result = cor.apply(change, requester, obj, entity, human)
        change.status = S.DONE
        words, extra = f"Corrected: {change.target_name}", ""
        if fdc.owns(change.target_type):
            words, extra = fdc.done_words(change)
    change.applied_at = change.closed_at = timezone.now()
    change.save()
    fin._event(entity, requester, f"{change.kind}_done", f"{change.kind.title()}: {_label(change.target_type)} {change.target_name}", None)
    record_audit(department="D07", action=f"finance.change_{change.kind}_done", summary=words[:255], actor=requester,
                 family_group=change.family_group, object_type="FinanceChange", object_id=str(change.id))
    _tell([requester, *assignees], change, words, extra)


# --- deleting: hide, restore ------------------------------------------------------------------------------------------


def _archive(row, reason: str, now):
    row.is_archived, row.archived_at, row.archive_reason = True, now, reason[:500]
    row.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])


def _unarchive(row):
    row.is_archived, row.archived_at, row.archive_reason = False, None, ""
    row.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])


def _hide(change, obj, entity, actor) -> None:
    from . import changes_money as money

    now, why = timezone.now(), f"Deleted: {change.reason}"
    cascaded: dict = {}
    t = change.target_type
    if t == "book":
        cascaded["accounts"] = [str(a.id) for a in FinancialAccount.objects.filter(entity=obj)]
        for a in FinancialAccount.objects.filter(entity=obj):
            _archive(a, why, now)
        _archive(obj, why, now)
    elif t == "account":
        parts = [obj, *keepers.places_of(obj)]
        cascaded["accounts"] = [str(a.id) for a in parts]
        cascaded["ledger"] = [str(a.ledger_account_id) for a in parts if a.ledger_account_id]
        for a in parts:
            _archive(a, why, now)
        LedgerAccount.objects.filter(id__in=cascaded["ledger"]).update(is_archived=True, archived_at=now, archive_reason="Deleted with its account")
    elif t == "investment":
        if obj.status == Investment.Status.ACTIVE and obj.capital > 0 and chk.live_money_records(obj):  # a mistaken entry: the money goes back where it came from
            cascaded["money_returned"] = money.take_back(obj, actor, change.reason)
        obj.deleted_at = now
        obj.save(update_fields=["deleted_at", "updated_at"])
    elif t == "budget":
        obj.deleted_at = now
        obj.save(update_fields=["deleted_at", "updated_at"])
    elif t == "plan":
        cascaded["was_active"] = obj.is_active
        obj.deleted_at, obj.is_active = now, False
        obj.save(update_fields=["deleted_at", "is_active", "updated_at"])
    change.cascaded = cascaded


def may_restore(actor, change) -> bool:
    from apps.surfaces.console import is_console_office

    if change.private_book:  # the owner or guardian only, never the console
        from . import changes_private

        return changes_private.may_restore(actor, change)
    return actor is not None and (change.requester_id == actor.id or is_console_office(actor))


@transaction.atomic
def restore(*, actor, family_group, change_id) -> FinanceChange:
    from . import changes_money as money

    change = FinanceChange.objects.select_for_update().filter(id=change_id, family_group=family_group, kind="delete").first()
    if change is None or not may_restore(actor, change):
        raise PermissionDeniedError("Not found, or you can't restore it.")
    if change.status != S.DONE or change.restorable_until is None or change.restorable_until < timezone.now():
        raise ValidationPlatformError("It can't be restored any more.")
    found = chk.find_deleted(family_group, change.target_type, change.target_id)
    if found is None:
        raise ValidationPlatformError("It can't be restored any more.")
    obj, entity = found
    t = change.target_type
    if t != "book" and entity.is_archived:
        raise ValidationPlatformError(f"Restore the book {entity.name} first.")
    if t == "account" and getattr(obj, "parent_id", None) and FinancialAccount.all_objects.filter(pk=obj.parent_id, is_archived=True).exists():
        raise ValidationPlatformError(f"Restore {obj.parent.name} first: this is one of its places.")
    if t == "book":
        _unarchive(obj)
        for a in FinancialAccount.all_objects.filter(id__in=change.cascaded.get("accounts", [])):
            _unarchive(a)
    elif t == "account":
        for a in FinancialAccount.all_objects.filter(id__in=change.cascaded.get("accounts", [])):
            _unarchive(a)
        LedgerAccount.objects.filter(id__in=change.cascaded.get("ledger", [])).update(is_archived=False, archived_at=None, archive_reason="")
    elif t == "investment":
        if change.cascaded.get("money_returned"):
            money.put_back(obj, change.requester or actor, change.cascaded["money_returned"])
        obj.deleted_at = None
        obj.save(update_fields=["deleted_at", "updated_at"])
    else:
        obj.deleted_at = None
        if t == "plan":
            obj.is_active = bool(change.cascaded.get("was_active", True))
        obj.save()
    now = timezone.now()
    change.status, change.restored_at, change.restored_by, change.closed_at = S.RESTORED, now, actor, now
    change.save()
    fin._event(entity, actor, "restored", f"Restored a private {_label(t)}" if change.private_book else f"Restored the {_label(t)} {change.target_name}", None)
    record_audit(department="D07", action="finance.change_restored",
                 summary=("A private item was restored" if change.private_book else f"Restored {change.target_name}")[:255], actor=actor,
                 family_group=family_group, object_type="FinanceChange", object_id=str(change.id))
    from apps.surfaces.console import is_console_office

    others = [change.requester] if change.requester_id != actor.id else []
    others += [console_account()] if not is_console_office(actor) and not change.private_book else []
    _tell(others, change, f"Restored: {change.target_name}", f"{_who(actor)} restored it.")
    return change


@transaction.atomic
def withdraw(*, actor, family_group, change_id) -> FinanceChange:
    from apps.platform.approvals.services import withdraw_request

    # One lock order everywhere: the approval, then the change, then the book.
    approval_id = FinanceChange.objects.filter(id=change_id, family_group=family_group).values_list("approval_id", flat=True).first()
    if approval_id:
        ApprovalRequest.objects.select_for_update().filter(pk=approval_id).first()
    change = FinanceChange.objects.select_for_update().filter(id=change_id, family_group=family_group).first()
    if change is None or change.requester_id != actor.id:
        raise PermissionDeniedError("Only the person who asked can withdraw it.")
    if change.status != S.WAITING:
        raise ValidationPlatformError("It has been answered already.")
    if change.approval_id:
        withdraw_request(request=change.approval, actor=actor, reason="Withdrawn by the person who asked")  # tells on_decision
    change.refresh_from_db()
    if change.status == S.WAITING:  # no request behind it: close it here
        _finish(change, S.WITHDRAWN, "Withdrawn by the person who asked.")
    return change


def decide(*, actor, family_group, change_id, decision: str, reason: str = "") -> FinanceChange:
    """Approve or turn down, from the finance screens. The same as deciding it in the approvals pages."""
    from apps.platform.approvals.services import record_decision

    change = FinanceChange.objects.filter(id=change_id, family_group=family_group).select_related("approval").first()
    if change is None or change.approval is None or actor.id not in {a.id for a in _assignees(change)}:
        raise PermissionDeniedError("Not found, or it isn't yours to answer.")
    if decision not in ("approve", "reject"):
        raise ValidationPlatformError("Approve it or turn it down.")
    record_decision(request=change.approval, actor=actor, decision=decision, reason=reason)
    change.refresh_from_db()
    return change


# --- reading ----------------------------------------------------------------------------------------------------------


def _first(person_account) -> str:
    return _who(person_account)


def waiting_for(change) -> list[str]:
    votes = _votes(change.approval, _assignees(change)) if change.approval_id else {}
    names = []
    for a in _assignees(change):
        if votes.get(a.id) == "approve":
            continue
        names.append("the console" if getattr(a, "is_console_holder", False) else _first(a))
    return names


def can_see_figures(change, viewer, entity) -> bool:
    if change.requester_id == viewer.id:
        return True
    if change.kind == "correct":
        return viewer.id in {a.id for a in _assignees(change)}
    if change.private_book or entity is None:
        return False
    a = fin.access_of(viewer, entity)
    return a.view and not a.minor


def visible_to(change, viewer) -> bool:
    return change.requester_id == viewer.id or viewer.id in {a.id for a in _assignees(change)}


def change_dict(change: FinanceChange, viewer) -> dict:
    from . import changes_correct as cor
    from . import family_debt_changes as fdc

    entity = FinancialEntity.all_objects.filter(id=change.entity_ref).first() if change.entity_ref else None
    figures = can_see_figures(change, viewer, entity)
    waiting = waiting_for(change) if change.status == S.WAITING else []
    label = {S.WAITING: "Waiting for " + " and ".join(waiting) if waiting else "Waiting", S.DONE: "Deleted" if change.kind == "delete" else ("Done" if fdc.owns(change.target_type) else "Corrected"),
             S.RESTORED: "Restored", S.ERASED: "Erased", S.KEPT: "Deleted", S.REJECTED: "Not approved", S.WITHDRAWN: "Withdrawn",
             S.LAPSED: "Can't go ahead", S.FAILED: "Could not be carried out"}[change.status]
    days = None
    if change.status == S.DONE and change.kind == "delete" and change.restorable_until:
        days = max((change.restorable_until - timezone.now()).days + 1, 0)
    approvers = {a.id for a in _assignees(change)}
    own = fdc.owns(change.target_type)
    return {
        "id": str(change.id), "kind": change.kind, "kind_label": fdc.kind_label(change) if own else ("Delete" if change.kind == "delete" else "Correct"),
        "target_type": change.target_type, "target_label": _label(change.target_type), "target_id": str(change.target_id),
        "name": change.target_name, "book_id": str(change.entity_ref) if change.entity_ref else None, "private_book": change.private_book,
        "reason": change.reason, "status": change.status, "status_label": label, "waiting_for": waiting, "note": change.note,
        "asked_by": _who(change.requester) if change.requester else None, "created_at": change.created_at, "closed_at": change.closed_at,
        "approval_request_id": str(change.approval_id) if change.approval_id else None,
        "restorable_until": change.restorable_until, "days_left": days,
        "impact": chk.describe(change.target_type, change.impact) if figures and change.kind == "delete" else None,
        "rows": cor.rows(change) if figures and change.kind == "correct" else [],
        "you": {"asked": change.requester_id == viewer.id, "approve": change.status == S.WAITING and viewer.id in approvers,
                "withdraw": change.status == S.WAITING and change.requester_id == viewer.id,
                "restore": change.status == S.DONE and change.kind == "delete" and may_restore(viewer, change)
                and bool(change.restorable_until and change.restorable_until > timezone.now())},
    }


def detail_for_approval(req, viewer):
    change = FinanceChange.objects.filter(id=req.source_object_id, approval=req).select_related("requester__person", "approval").first()
    return change_dict(change, viewer) if change is not None and visible_to(change, viewer) else None


def mine(viewer, family_group, *, scope: str = "open", entity=None) -> list[FinanceChange]:
    """open: waiting and just answered, for the people who asked or answer. deleted: what can still be restored."""
    qs = FinanceChange.objects.filter(family_group=family_group).select_related("requester__person", "approval")
    who = Q(requester=viewer) | Q(approval__assignments__assignee=viewer, approval__assignments__is_active=True)
    if scope == "deleted":
        from apps.surfaces.console import is_console_office

        # Whoever asked can restore it, and so can the console.
        from . import changes_private

        qs = qs.filter(kind="delete", status=S.DONE, restorable_until__gt=timezone.now())
        qs = qs.filter(Q(private_book=True) | Q(requester=viewer)) if not is_console_office(viewer) else qs
        if entity is not None:
            qs = qs.filter(entity_ref=entity)
        return changes_private.visible_deleted(viewer, qs.order_by("-created_at")[:100])
    else:
        qs = qs.filter(who).exclude(status__in=[S.RESTORED, S.ERASED, S.KEPT])
        qs = qs.exclude(closed_at__lt=timezone.now() - datetime.timedelta(days=ANSWERED_DAYS))
        qs = qs.exclude(status=S.DONE, kind="delete")  # listed once, under "Recently deleted"
    if entity is not None:
        qs = qs.filter(entity_ref=entity)
    return list(qs.distinct().order_by("-created_at")[:100])


def find_change(viewer, family_group, change_id) -> FinanceChange:
    change = FinanceChange.objects.filter(id=change_id, family_group=family_group).select_related("approval", "requester__person").first()
    if change is None or not visible_to(change, viewer):
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    return change


def preview(actor, family_group, kind, target_type, target_id) -> dict:
    """Before asking: what would go, what must be settled first, and who can be asked. For the requester only."""
    from . import changes_correct as cor

    fin._member(actor, family_group)
    found = chk.find(family_group, target_type, target_id)
    if found is None:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    obj, entity = found
    may_ask(actor, entity, target_type, obj)
    if entity.is_personal:
        from . import changes_private

        out = {"notice": changes_private.preview_words(kind), "name": chk.name_of(target_type, obj), "label": _label(target_type), "private_book": True,
               "alone": True, "approvers": [], "console_approves": False, "console_can_approve": False, "console": None}
        if kind == "delete":
            out["blockers"] = chk.blockers(target_type, obj)
            out["impact"] = chk.describe(target_type, chk.impact(target_type, obj))
        else:
            out["fields"] = cor.fields_of(target_type, obj)
        return out
    c = candidates(actor, entity, kind)
    out = {"notice": ("They will see this record's old and new figures, nothing else in the book." if kind == "correct" and entity.is_personal
                      else "They will see only the name and your reason." if entity.is_personal else None),
           "name": chk.name_of(target_type, obj), "label": _label(target_type), "private_book": entity.is_personal,
           "approvers": [{"id": str(a.id), "name": _who(a)} for a in c["adults"]],
           "console_approves": bool(c["console_must"]), "console_can_approve": bool(c["console_may"]),
           "console": {"id": str(c["console"].id), "name": _who(c["console"])} if c["console"] is not None and (c["console_must"] or c["console_may"]) else None}
    if kind == "delete":
        out["blockers"] = chk.blockers(target_type, obj)
        out["impact"] = chk.describe(target_type, chk.impact(target_type, obj))
    else:
        out["fields"] = cor.fields_of(target_type, obj)
    return out
