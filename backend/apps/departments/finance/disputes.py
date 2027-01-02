"""Disputing a decision one approver made alone.

One yes or no is enough for a money request, a payment or an expense claim. The other approvers see what was decided, and one who thinks
it was wrong disputes it, with a reason. The console keeps the decision or changes it: the one time the console may approve money.

- Who disputes: someone who could have decided it, but didn't, and whose money it isn't. Never in a private book.
- When the person behind the console asked, decided, is paid or disputes, the console can't answer: the family votes.
- While a dispute is open, an approved payment that hasn't gone out waits.
- Money already sent stays where it is. The dispute is recorded, and it has to be put right by hand.
- A dispute is about one decision. If the matter is decided again meanwhile, it lapses.
- A changed decision is final: no single approver can turn it round again.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.db.models import Case, When
from django.utils import timezone

from apps.platform.authz import family_vote
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.request_cache import remembered
from apps.platform.common.text import money_text

from . import keepers, ledger, payment_rules
from . import services as fin
from .models import DecisionDispute, ExpenseClaim, FinanceEvent, FinancialEntity, PaymentApproval, PaymentRequest
from .private_names import scrub

S = DecisionDispute.Status
P = PaymentRequest.Status
C = ExpenseClaim.Status
K = PaymentRequest.Kind
PAYMENT, CLAIM = DecisionDispute.Source.PAYMENT, DecisionDispute.Source.CLAIM
APPROVED, REJECTED = "approved", "rejected"
WINDOW_DAYS = 30
LIVE = (S.OPEN, S.VOTE)
CLAIM_EVENTS = {"claim_approve": APPROVED, "claim_partial": APPROVED, "claim_reject": REJECTED}
# Their own record already let go of the rejected payment and may have been paid another way since.
LET_GO = ("welfare_assistance", "property_rent")
FINAL = "A dispute settled this, so it can't be decided again."
WAITS = "Another approver disputed this decision. It waits until that's answered."


@dataclass(frozen=True)
class Decision:
    key: str
    verdict: str
    by: object
    reason: str
    at: datetime.datetime
    paid: bool  # the money has gone out, or been sent


# --- what was decided -----------------------------------------------------------------------------


def _payment_decision(pay) -> Decision | None:
    if pay.kind in (K.REIMBURSEMENT, K.LOAN_DISBURSEMENT):
        return None  # decided on their own claim or loan
    paid = pay.status in (P.INITIATED, P.SETTLED, P.RELEASED, P.ACKNOWLEDGED)
    if not paid and pay.status not in (P.APPROVED, P.REJECTED):
        return None
    if pay.status == P.RELEASED and pay.released_early:
        return None  # nobody has decided it yet: an approver acknowledges it or raises a concern
    verdict = REJECTED if pay.status == P.REJECTED else APPROVED
    last = next((a for a in reversed(list(pay.approvals.all())) if a.decision == verdict), None)
    if last is None:
        return None
    reason = "" if last.reason == fin.ACK_REASON else last.reason
    return Decision(str(last.id), verdict, last.approver, reason, last.created_at, paid)


def _claim_events(entity) -> dict:
    """The last decision on each claim of a book, from its history."""
    def load():
        rows = FinanceEvent.objects.filter(entity=entity, object_type="ExpenseClaim", action__in=CLAIM_EVENTS).order_by("created_at")
        return {e.object_id: e for e in rows}
    return remembered(("claim_decisions", entity.pk), load)


def _claim_decision(claim) -> Decision | None:
    if claim.status not in (C.REJECTED, C.AWAITING_PAYMENT, C.REIMBURSED) or claim.reviewed_by_id is None:
        return None
    event = _claim_events(claim.entity).get(str(claim.id))
    verdict = REJECTED if claim.status == C.REJECTED else APPROVED
    if event is None or CLAIM_EVENTS[event.action] != verdict:
        return None
    paid = claim.status == C.REIMBURSED or bool(claim.payment_id and claim.payment.status in (P.INITIATED, P.SETTLED))
    return Decision(str(event.id), verdict, claim.reviewed_by, claim.decision_reason, event.created_at, paid)


def _kind_of(obj) -> str:
    return CLAIM if isinstance(obj, ExpenseClaim) else PAYMENT


def decision_of(obj) -> Decision | None:
    return _claim_decision(obj) if _kind_of(obj) == CLAIM else _payment_decision(obj)


def _asked_by(obj):
    return obj.claimant if _kind_of(obj) == CLAIM else (obj.requester or obj.prepared_by)


def _is_theirs(account, obj) -> bool:
    """They asked for it, or it's paid to them."""
    paid_to = obj.claimant.person_id if _kind_of(obj) == CLAIM else obj.payee_person_id
    return fin._same(_asked_by(obj), account) or bool(paid_to and fin._is_person(paid_to, account))


# --- who may dispute --------------------------------------------------------------------------------


def _all_of(entity) -> dict:
    """Every dispute of a book by what it's about, newest first."""
    def load():
        out: dict = {}
        for d in DecisionDispute.objects.filter(entity=entity).select_related("raised_by__person", "decided_by__person", "answered_by__person",
                                                                              "approval_request"):
            out.setdefault(str(d.source_id), []).append(d)
        return out
    return remembered(("decision_disputes", entity.pk), load)


def _refusal(account, obj, decision) -> str | None:
    """Why this person can't dispute it, or None when they can."""
    entity = obj.entity
    access = fin.access_of(account, entity)
    if entity.is_personal or not access.approve or access.minor:
        return "Only the other approvers can dispute a decision."
    if decision is None:
        return "There's no decision here to dispute."
    if fin._same(decision.by, account):
        return "You made this decision."
    if _is_theirs(account, obj):
        return "Someone else has to dispute this: it's your own."
    if entity.is_archived or entity.status != FinancialEntity.Status.ACTIVE:
        return f"{entity.name} is closed."
    if decision.at < timezone.now() - datetime.timedelta(days=WINDOW_DAYS):
        return f"A decision can be disputed for {WINDOW_DAYS} days."
    if decision.verdict == REJECTED and (getattr(obj, "source_type", "") in LET_GO or getattr(obj, "accrual_journal_id", None)):
        return "This can't be approved again. It has to be asked for again."
    if decision.verdict == REJECTED and _asked_again(obj, same_thing=True):
        return "It was asked for again since, so that one counts."
    for d in _all_of(entity).get(str(obj.id), []):
        if d.status == S.CHANGED:
            return "This was already disputed, and the decision was changed."
        if d.decision_key == decision.key and d.status in (*LIVE, S.KEPT):
            return "This decision was already disputed."
    return None


def _asked_again(obj, *, same_thing: bool) -> bool:
    """The same person asked for the same amount later, and that one is open or paid: approving this one too could pay it twice."""
    if _kind_of(obj) == CLAIM:
        rows = ExpenseClaim.objects.filter(claimant=obj.claimant).exclude(status__in=(C.REJECTED, C.CANCELLED))
        same = {"spent_on": obj.spent_on}
    else:
        rows = PaymentRequest.objects.filter(kind=obj.kind, payee__iexact=obj.payee, requester=obj.requester).exclude(
            status__in=(P.REJECTED, P.CANCELLED, P.NOT_RELEASED))
        same = {"description__iexact": obj.description}
    rows = rows.filter(entity=obj.entity, amount=obj.amount, currency=obj.currency, created_at__gt=obj.created_at)
    return rows.filter(**(same if same_thing else {})).exists()


def changed(source_type: str, obj) -> DecisionDispute | None:
    """The dispute that changed the decision on this, if one did."""
    return next((d for d in _all_of(obj.entity).get(str(obj.id), []) if d.source_type == source_type and d.status == S.CHANGED), None)


def check_review(claim, decision: str) -> None:
    """After a dispute changed it, a claim is only finished off: approved when the family said yes and an account is still to be chosen,
    or rejected when the payment they agreed to was called off."""
    d = changed(CLAIM, claim)
    if d is None:
        return
    left = "reject" if claim.accrual_journal_id else "approve"
    if d.verdict == APPROVED or decision != left:
        raise ValidationPlatformError(FINAL if d.verdict == APPROVED or left == "reject" else "The family voted to approve it. Choose the account that pays.")


def check_cancel(actor, pay) -> None:
    """A payment approved by a dispute isn't cancelled by an approver: only by whoever prepared it."""
    about, kind = pay, PAYMENT
    if pay.kind == K.REIMBURSEMENT:
        about, kind = ExpenseClaim.objects.select_related("entity").filter(payment=pay).first(), CLAIM
    if about is not None and not fin._same(pay.prepared_by, actor) and changed(kind, about) is not None:
        raise PermissionDeniedError(FINAL)


def _console_accounts() -> list:
    from apps.platform.identity.models import UserAccount

    return list(UserAccount.objects.filter(is_active=True, is_console_holder=True))


def _console_is_part(obj, decided_by, raised_by) -> bool:
    """The console, or the person behind it, asked, decided, is paid or disputes. With no console, the family votes too."""
    consoles = _console_accounts()
    return not consoles or any(_is_theirs(c, obj) or fin._same(c, decided_by) or fin._same(c, raised_by) for c in consoles)


# --- raising, taking back -----------------------------------------------------------------------------


def _locked(source_type: str, source_id):
    if source_type == CLAIM:
        # Its payment first, as sending it does, so the two can't wait for each other and neither misses the other.
        PaymentRequest.objects.select_for_update(of=("self",)).filter(claim__id=source_id).order_by().first()
        return ExpenseClaim.objects.select_for_update(of=("self",)).select_related("entity", "claimant", "payment").get(pk=source_id)
    return PaymentRequest.objects.select_for_update(of=("self",)).select_related("entity", "requester", "prepared_by", "from_account").get(pk=source_id)


def _label(obj) -> str:
    """"PAY-123: GHS 200.00 to Ama", for the people who can see the book."""
    if _kind_of(obj) == CLAIM:
        return f"claim {obj.reference}, {money_text(obj.currency, obj.amount)}"
    return f"{obj.reference}, {money_text(obj.currency, obj.amount)} for {obj.payee}"


def _say(actor, obj, action: str, summary: str) -> None:
    fin._event(obj.entity, actor, f"decision_{action}", f"{obj.reference}: {summary}", obj)


def _concerned(obj, dispute, *exclude) -> list:
    """Everyone with a part in it: who asked, who decided, who disputed, the other approvers, and who would pay it out."""
    pay = obj.payment if _kind_of(obj) == CLAIM else obj
    pays = keepers.keepers_of(obj.entity) if pay is not None and payment_rules.is_claim(pay) else keepers.people_of(pay.from_account) if pay is not None else []
    people = [_asked_by(obj), dispute.decided_by, dispute.raised_by, *fin.approvers(obj.entity), *pays]
    found = {p.id: p for p in people if p is not None and p.is_active}.values()
    return [p for p in found if not any(fin._same(p, x) for x in exclude if x is not None)]


def _tell(dispute, obj, actor, title: str, body: str, plain: str) -> None:
    """The people concerned. Someone under 18, or in Family Circle, hears only that it's looked at again or changed."""
    from apps.platform.authz.authority import is_minor

    people = _concerned(obj, dispute, actor)
    little = [p for p in people if fin.is_circle(p) or (p.person_id and is_minor(p.person))]
    fin._notify([p for p in people if p not in little], obj.entity, title, body, obj)
    fin._notify(little, obj.entity, plain, "", obj)


def raise_dispute(*, actor, obj, reason: str) -> DecisionDispute:
    reason = (reason or "").strip()
    with transaction.atomic():
        obj = _locked(_kind_of(obj), obj.pk)
        decision = decision_of(obj)
        no = _refusal(actor, obj, decision)
        if no:
            raise (ValidationPlatformError if fin.access_of(actor, obj.entity).approve else PermissionDeniedError)(no)
        if not reason:
            raise ValidationPlatformError("Say why you think it was wrong.")
        # One still open is about an earlier decision: this one is a new matter.
        for old in DecisionDispute.objects.select_for_update().filter(source_type=_kind_of(obj), source_id=obj.id, status__in=LIVE):
            _lapse(old)
        dispute = DecisionDispute.objects.create(entity=obj.entity, source_type=_kind_of(obj), source_id=obj.id, decision_key=decision.key,
                                                 verdict=decision.verdict, decided_by=decision.by, raised_by=actor, reason=reason)
        _say(actor, obj, "disputed", f"{fin.name_of_keeper(actor)} disputed the decision: {reason}")
        votes = _console_is_part(obj, decision.by, actor)
        if votes:
            _open_vote(dispute, obj)
    title = f"Disputed: {_label(obj)}"
    if not votes:
        fin._notify(_console_accounts(), obj.entity, title, f"{fin.name_of_keeper(actor)} disagrees: {reason}", dispute)
    _tell(dispute, obj, actor, title, f"{fin.name_of_keeper(actor)} disagrees with the decision: {reason}\n"
          f"{'The family votes on it.' if votes else 'The console decides.'}", f"{obj.reference} is being looked at again")
    return dispute


def withdraw(*, actor, dispute) -> DecisionDispute:
    with transaction.atomic():
        obj = _locked(dispute.source_type, dispute.source_id)
        dispute = DecisionDispute.objects.select_for_update(of=("self",)).get(pk=dispute.pk)
        if dispute.raised_by_id != actor.id:
            raise PermissionDeniedError("Only the person who disputed it can take it back.")
        if dispute.status != S.OPEN:
            raise ValidationPlatformError("It can't be taken back now.")
        _close(dispute, S.WITHDRAWN)
        _say(actor, obj, "dispute_withdrawn", f"{fin.name_of_keeper(actor)} took the dispute back")
    _tell(dispute, obj, actor, f"Dispute taken back: {_label(obj)}", "The decision stands.", f"The decision on {obj.reference} stands")
    return dispute


def _close(dispute, status, *, by=None, answer="") -> None:
    dispute.status, dispute.closed_at = status, timezone.now()
    if by is not None or answer:
        dispute.answered_by, dispute.answer = by, answer
    dispute.save()


def _lapse(dispute) -> None:
    from apps.platform.approvals.models import ApprovalRequest as A

    vote = dispute.approval_request_id
    if vote:  # once this is saved: a vote being cast holds these rows the other way round
        transaction.on_commit(lambda: A.objects.filter(pk=vote, status__in=(A.Status.IN_REVIEW, A.Status.CLARIFICATION)).update(status=A.Status.WITHDRAWN))
    _close(dispute, S.LAPSED)


# --- the family vote -----------------------------------------------------------------------------------


def _public(text: str, voters, family_group) -> str:
    """`text` as every voter may read it: a private place none of them all can see isn't named to any of them."""
    for voter in voters:
        text = scrub(text, voter, family_group)
    return text


def _open_vote(dispute, obj) -> None:
    family = obj.entity.family_group
    paid_to = obj.claimant.person_id if _kind_of(obj) == CLAIM else obj.payee_person_id
    out = [getattr(_asked_by(obj), "person_id", None), paid_to]
    console = next(iter(_console_accounts()), None)
    asks = console or dispute.raised_by
    if console is None:  # whoever disputed it asks, and so doesn't vote: then whoever decided it doesn't either
        out.append(getattr(dispute.decided_by, "person_id", None))
    voters = [v for v in family_vote.eligible_voters(family, exclude_person_ids=out, exclude_steward=True) if v.id != asks.id]
    if len(voters) < int(settings.PRIVATE_ACCESS_VOTE_SETTINGS["min_approvals"]):
        raise ValidationPlatformError("The console can't decide this one, and there aren't enough adults to vote on it.")
    other = REJECTED if dispute.verdict == APPROVED else APPROVED
    lines = [f"It was {dispute.verdict} by {fin.name_of_keeper(dispute.decided_by)}. {fin.name_of_keeper(dispute.raised_by)} disagrees."]
    if not obj.entity.restricted:
        lines = [f"{money_text(obj.currency, obj.amount)} from {obj.entity.name}: {obj.description}", *lines, f"Why: {dispute.reason}"]
    if dispute.verdict == REJECTED and _asked_again(obj, same_thing=False):
        lines.append("The same amount was asked for again since.")
    lines.append(f"Approve to change it to {other}, reject to keep it.")
    dispute.approval_request = family_vote.open_vote(
        family_group=family, department="D07", code="decision_dispute", name="Dispute over a money decision",
        title=f"Change the decision on {obj.reference} to {other}?", summary=_public("\n".join(lines), voters, family), requester=asks,
        source_type="DecisionDispute", source_id=dispute.id, exclude_person_ids=out, exclude_steward=True)
    dispute.status = S.VOTE
    dispute.save(update_fields=["approval_request", "status", "updated_at"])


@family_vote.on_decided("DecisionDispute")
def _family_decided(approval, result):
    with transaction.atomic():
        found = DecisionDispute.objects.filter(approval_request=approval, status=S.VOTE).first()  # by the vote itself: its text can be made up
        if found is None:
            return
        obj = _locked(found.source_type, found.source_id)
        dispute = DecisionDispute.objects.select_for_update(of=("self",)).get(pk=found.pk)
        if dispute.status != S.VOTE:
            return
        if not _still_about(dispute, obj) or dispute.raised_by_id is None:
            return _close(dispute, S.LAPSED)
        if result == family_vote.APPROVED:
            _change(dispute, obj, actor=dispute.raised_by, reason="The family voted to change the decision.", by_vote=True)
        else:
            _keep(dispute, obj, None, "The family voted to keep it." if result == family_vote.REJECTED else "The vote ended without enough votes.")


# --- the console's answer -------------------------------------------------------------------------------


def _still_about(dispute, obj) -> bool:
    now = decision_of(obj)
    return now is not None and now.key == dispute.decision_key


def answer(*, actor, dispute, decision: str, reason="") -> DecisionDispute:
    """keep | change | vote. Only the console, and never about something it or its holder is part of."""
    from apps.surfaces.console import is_console_office

    if not is_console_office(actor):
        raise PermissionDeniedError("Only the console answers disputes.")
    reason = (reason or "").strip()
    if decision not in ("keep", "change", "vote"):
        raise ValidationPlatformError("Keep it, change it or ask the family.")
    if decision != "vote" and not reason:
        raise ValidationPlatformError("Give a reason.")
    with transaction.atomic():
        obj = _locked(dispute.source_type, dispute.source_id)
        dispute = DecisionDispute.objects.select_for_update(of=("self",)).get(pk=dispute.pk)
        if dispute.status != S.OPEN:
            raise ValidationPlatformError("This dispute is already closed.")
        stale = not _still_about(dispute, obj)
        if stale:
            _lapse(dispute)
        elif decision == "vote":
            _open_vote(dispute, obj)
            _say(actor, obj, "dispute_vote", "the console asked the family to vote on the dispute")
        elif _console_is_part(obj, dispute.decided_by, dispute.raised_by):
            raise PermissionDeniedError("You're part of this one, so the family has to vote on it.")
        elif decision == "keep":
            _keep(dispute, obj, actor, reason)
        else:
            _change(dispute, obj, actor=actor, reason=reason)
    if stale:
        raise ValidationPlatformError("This was decided again since, so there's nothing left to answer.")
    return dispute


def _tell_result(dispute, obj, actor, title: str, body: str) -> None:
    plain = f"The decision on {obj.reference} {'stands' if dispute.status == S.KEPT else 'was changed'}"
    transaction.on_commit(lambda: _tell(dispute, obj, actor, title, body, plain))


def _keep(dispute, obj, actor, reason: str) -> None:
    _close(dispute, S.KEPT, by=actor, answer=reason)
    _say(actor, obj, "kept", f"still {dispute.verdict} after a dispute: {reason}")
    _tell_result(dispute, obj, actor, f"Still {dispute.verdict}: {_label(obj)}", reason)


def _change(dispute, obj, *, actor, reason: str, by_vote=False) -> None:
    """The other way round. `actor` stands behind the new decision: the console, or after a vote whoever disputed the old one."""
    if dispute.verdict == REJECTED and _asked_again(obj, same_thing=True):
        if not by_vote:
            raise ValidationPlatformError("It was asked for again since. Approving this one too would pay it twice.")
        return _keep(dispute, obj, None, "It was asked for again since, so that one counts.")
    if decision_of(obj).paid:
        words = "it had already been paid, so it has to be put right by hand"
    elif dispute.verdict == APPROVED:
        (_stop_claim if dispute.source_type == CLAIM else _stop_payment)(obj, actor, reason)
        words = "now rejected"
    elif dispute.source_type == CLAIM:
        words = _approve_claim(obj, actor, reason, by_vote)
    else:
        try:
            with transaction.atomic():
                _approve_payment(obj, actor, reason)
        except ValidationPlatformError:
            if not by_vote:
                raise
            return _keep(dispute, obj, None, "The family voted to approve it, but the account it came from is closed or frozen. It has to be asked for again.")
        words = "now approved"
    _close(dispute, S.CHANGED, by=None if by_vote else actor, answer=reason)
    _say(None if by_vote else actor, obj, "changed", f"decision changed after a dispute, {words}: {reason}")
    _tell_result(dispute, obj, None if by_vote else actor, f"Decision changed: {_label(obj)}", f"{words[0].upper()}{words[1:]}. {reason}")


def _record(pay, actor, decision, reason) -> None:
    PaymentApproval.objects.update_or_create(payment=pay, approver=actor, defaults={"decision": decision, "reason": reason})


def _approve_payment(pay, actor, reason) -> None:
    fin._account(pay.entity, pay.from_account_id, "account to pay from", multi=True)  # still open
    _record(pay, actor, PaymentApproval.Decision.APPROVED, reason)
    pay.status, pay.status_reason = P.APPROVED, reason
    pay.save(update_fields=["status", "status_reason", "updated_at"])
    if pay.kind != K.MEMBER_REQUEST:
        transaction.on_commit(lambda: payment_rules.tell_keeper_to_send(pay, actor))


def _stop_payment(pay, actor, reason) -> None:
    _record(pay, actor, PaymentApproval.Decision.REJECTED, reason)
    pay.status, pay.status_reason = P.REJECTED, reason
    pay.save(update_fields=["status", "status_reason", "updated_at"])
    fin._release_source(pay, rejected=True, reason=reason)


def _stop_claim(claim, actor, reason) -> None:
    """Approved but not paid: its payment stops, and what was booked as owed is taken back."""
    if claim.payment_id:
        pay = _locked(PAYMENT, claim.payment_id)
        _record(pay, actor, PaymentApproval.Decision.REJECTED, reason)
        pay.status, pay.status_reason = P.REJECTED, reason
        pay.save(update_fields=["status", "status_reason", "updated_at"])
    if claim.accrual_journal_id:
        ledger.reverse(claim.accrual_journal, actor=actor, reason=f"Claim {claim.reference} rejected")
    claim.status, claim.decision_reason, claim.reviewed_by = C.REJECTED, reason, actor
    claim.accrual_journal = claim.approved_amount = None  # taken back above, so it can be approved again if it's ever reviewed again
    claim.save()


def _approve_claim(claim, actor, reason, by_vote) -> str:
    """Approved: any keeper of the fund releases it."""
    claim.status = C.DISPUTED
    claim.save(update_fields=["status", "updated_at"])
    try:
        with transaction.atomic():
            fin.book_review(actor=actor, claim=claim, decision="approve", reason=reason, tell=False)
    except ValidationPlatformError:
        if not by_vote:
            raise
        claim.decision_reason = reason  # the fund has no open account in its currency: the approvers finish it once it has
        claim.save(update_fields=["decision_reason", "updated_at"])
        return "it goes back to the approvers, because the fund has no account to pay it from"
    return "now approved"


# --- while it's open --------------------------------------------------------------------------------------


def on_hold(pay) -> bool:
    """An approved payment that hasn't gone out waits while its approval is disputed."""
    if pay.status != P.APPROVED or pay.entity.is_personal:
        return False
    about = pay
    if pay.kind == K.REIMBURSEMENT:
        about = ExpenseClaim.objects.select_related("entity", "payment", "reviewed_by").filter(payment=pay).first()
    live = [d for d in _all_of(pay.entity).get(str(about.id), []) if d.status in LIVE] if about is not None else []
    return bool(live) and any(_still_about(d, about) for d in live)


def check_not_on_hold(pay) -> None:
    if on_hold(pay):
        raise ValidationPlatformError(WAITS)


# --- what's shown ---------------------------------------------------------------------------------------------


def shown(obj, account) -> dict | None:
    """What this person sees of the decision and its dispute, on the money itself. None when there's neither."""
    if account is None or obj.entity.is_personal or fin.is_circle(account) or fin.access_of(account, obj.entity).minor:
        return None
    decision = decision_of(obj)
    rows = _all_of(obj.entity).get(str(obj.id), [])
    now = next((d for d in rows if d.status == S.CHANGED or (decision and d.decision_key == decision.key and d.status in (*LIVE, S.KEPT))), None)
    if decision is None and now is None:
        return None
    family = obj.entity.family_group
    return {
        "can": _refusal(account, obj, decision) is None,
        "verdict": decision.verdict if decision else None, "by": fin.name_of_keeper(decision.by) if decision and decision.by else None,
        "reason": scrub(decision.reason, account, family) if decision else "",
        "current": now and {"id": str(now.id), "status": now.status, "status_label": now.get_status_display(),
                            "by": fin.name_of_keeper(now.raised_by) if now.raised_by_id else None, "reason": scrub(now.reason, account, family),
                            "answer": scrub(now.answer, account, family), "closed_at": now.closed_at, "can_withdraw": now.status == S.OPEN and now.raised_by_id == account.id},
    }


def disputes_for(account, family_group) -> list:
    """The console sees them all; anyone else, the ones they raised in books they still approve for."""
    from apps.surfaces.console import is_console_office

    console = is_console_office(account)
    rows = DecisionDispute.objects.filter(entity__family_group=family_group).select_related(
        "entity", "raised_by__person", "decided_by__person", "answered_by__person", "approval_request")
    # Those still waiting come first, so none drops off the end.
    rows = (rows if console else rows.filter(raised_by=account)).order_by(Case(When(status__in=LIVE, then=0), default=1), "-created_at")[:200]
    return [d for d in rows if console or fin.access_of(account, d.entity).approve]


def may_act_on(account, dispute) -> bool:
    from apps.surfaces.console import is_console_office

    return is_console_office(account) or dispute.raised_by_id == account.id


def rows_for(account, family_group) -> list[dict]:
    disputes = disputes_for(account, family_group)
    ids = {kind: [d.source_id for d in disputes if d.source_type == kind] for kind in (PAYMENT, CLAIM)}
    found = {p.id: p for p in PaymentRequest.objects.filter(id__in=ids[PAYMENT]).select_related(
        "entity", "requester__person", "prepared_by__person", "from_account").prefetch_related("approvals__approver__person")}
    found |= {c.id: c for c in ExpenseClaim.objects.filter(id__in=ids[CLAIM]).select_related("entity", "claimant__person", "reviewed_by", "payment")}
    return [dispute_dict(d, found[d.source_id], account) for d in disputes if d.source_id in found]


def dispute_dict(d, obj, account) -> dict:
    from apps.surfaces.console import is_console_office

    family, entity = obj.entity.family_group, obj.entity
    current = decision_of(obj)
    waiting = d.status == S.OPEN and is_console_office(account) and _still_about(d, obj)
    part = waiting and _console_is_part(obj, d.decided_by, d.raised_by)
    status = S.LAPSED if d.status in LIVE and not _still_about(d, obj) else S(d.status)  # decided again, or called off, since
    out = {
        "id": str(d.id), "status": status.value, "status_label": status.label, "source_type": d.source_type, "source_id": str(obj.id),
        "book": {"id": str(entity.id), "name": entity.name}, "reference": obj.reference, "amount": str(obj.amount), "currency": obj.currency,
        "description": scrub(obj.description, account, family), "asked_by": fin.name_of_keeper(_asked_by(obj)),
        "verdict": d.verdict, "decided_by": fin.name_of_keeper(d.decided_by) if d.decided_by_id else None,
        "decision_reason": scrub(current.reason, account, family) if current and current.key == d.decision_key else "",
        "raised_by": fin.name_of_keeper(d.raised_by) if d.raised_by_id else None, "reason": scrub(d.reason, account, family),
        "created_at": d.created_at, "answer": scrub(d.answer, account, family), "paid": bool(current and current.paid),
        "asked_again": waiting and d.verdict == REJECTED and _asked_again(obj, same_thing=False),
        "vote": family_vote.summary(d.approval_request), "can_answer": waiting and not part, "can_ask_family": waiting,
        "can_withdraw": d.status == S.OPEN and d.raised_by_id == account.id,
    }
    return out
