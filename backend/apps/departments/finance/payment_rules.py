"""Who may do what with a payment (maker-checker). The server enforces these checks and sends the same answers to the
screens as `actions`, so a button shows only when the server would accept it."""

from __future__ import annotations

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .keepers import check_out, holds, holds_any, keepers_of, name, payable_from, people_of, place_label, require_move
from .models import PaymentApproval, PaymentRequest

P = PaymentRequest.Status
ALL_ACTIONS = ("approve", "reject", "initiate", "settle", "fail", "cancel")


def _same(a, b) -> bool:
    from apps.surfaces.console import same_human

    return same_human(a, b)


def _services():
    from . import services

    return services


def decide_check(actor, payment) -> None:
    """Approving or rejecting: approve access, never by the person who prepared it (the console and its holder are one person)."""
    s = _services()
    s.require(actor, payment.entity, "approve")
    if _same(payment.prepared_by, actor):
        raise PermissionDeniedError("You prepared this payment, so someone else must approve it.")
    if is_claim(payment) and to_themselves(actor, payment):
        raise PermissionDeniedError("This is your own claim, so someone else must approve it.")


def already_decided(actor, payment) -> bool:
    return any(_same(a.approver, actor) for a in payment.approvals.all())


def is_claim(payment) -> bool:
    """An expense claim's payment in a family fund: any keeper there releases it, from an account they keep."""
    return payment.kind == PaymentRequest.Kind.REIMBURSEMENT and not payment.entity.is_personal


def waits_for_keeper(payment) -> bool:
    return is_claim(payment) and payment.status == P.APPROVED


def _release_check(actor, payment) -> None:
    s = _services()
    a = s.access_of(actor, payment.entity)
    if a.minor or s.is_child(actor) or a.via_emergency or not holds_any(actor, payment.entity):
        raise PermissionDeniedError("Only someone who keeps an account in this fund can release its money." if keepers_of(payment.entity)
                                    else "Nobody keeps an account in this fund yet. Choose a keeper first.")
    if not payable_from(actor, payment.entity, payment.currency):
        raise PermissionDeniedError(f"You don't keep an open {payment.currency} account in this fund.")


def releasing_from(actor, payment, account_id=None):
    """The keeper's own account it comes from: the one they chose, the usual one if it's theirs, or their only one."""
    mine = payable_from(actor, payment.entity, payment.currency)
    if account_id:
        found = next((a for a in mine if str(a.id) == str(account_id)), None)
        if found is None:
            raise PermissionDeniedError(f"Choose one of the {payment.currency} accounts you keep.")
        return found
    usual = next((a for a in mine if a.id == payment.from_account_id), None)
    if usual is None and len(mine) != 1:
        raise ValidationPlatformError("Choose which of your accounts it comes from.")
    return usual or mine[0]


def to_themselves(actor, payment) -> bool:
    return payment.payee_person_id is not None and _services()._is_person(payment.payee_person_id, actor)


def check_not_released(payment) -> None:
    if payment.status == P.SETTLED:
        raise ValidationPlatformError(f"{name(payment.executed_by) if payment.executed_by_id else 'Someone'} already released this.")


def executor_check(actor, payment) -> None:
    """Sending or settling: the keeper of the account it leaves (or whoever has the account while nobody keeps it). An approved claim: any
    keeper of the fund, until one of them sends it. Its approval came with the review, so whoever gave it may release it too."""
    from . import disputes

    if waits_for_keeper(payment):
        _release_check(actor, payment)
        disputes.check_not_on_hold(payment)
        return
    require_move(actor, payment.from_account, "send this")
    check_out(actor, payment.from_account)
    disputes.check_not_on_hold(payment)
    if is_claim(payment):
        return
    if payment.entity.is_personal or not _same(payment.prepared_by, actor):
        return
    # An account has only one keeper, so they may send what they prepared, once someone else has approved it.
    approved = any(a.decision == PaymentApproval.Decision.APPROVED and not _same(a.approver, actor) for a in payment.approvals.all())
    if not (holds(actor, payment.from_account) and approved):
        raise PermissionDeniedError("The person who prepared a payment can't also send it.")


def fail_check(actor, payment) -> None:
    require_move(actor, payment.from_account, "change this")


def cancel_check(actor, payment) -> None:
    s = _services()
    s.require(actor, payment.entity, "manage" if _same(payment.prepared_by, actor) else "approve")
    from . import disputes

    disputes.check_cancel(actor, payment)


_STATES = {
    "approve": (P.PENDING_APPROVAL,), "reject": (P.PENDING_APPROVAL,), "initiate": (P.APPROVED,),
    "settle": (P.APPROVED, P.INITIATED), "fail": (P.INITIATED,), "cancel": (P.PENDING_APPROVAL, P.APPROVED),
}
_CHECKS = {"approve": decide_check, "reject": decide_check, "initiate": executor_check, "settle": executor_check,
           "fail": fail_check, "cancel": cancel_check}


def may(actor, payment, action: str) -> bool:
    if action not in _CHECKS or payment.status not in _STATES[action]:
        return False
    if action in ("approve", "reject") and already_decided(actor, payment):
        return False
    try:
        _CHECKS[action](actor, payment)
    except (PermissionDeniedError, ValidationPlatformError):
        return False
    return True


def allowed_actions(actor, payment) -> list[str]:
    """Every action this person may take on this payment right now."""
    return [a for a in ALL_ACTIONS if may(actor, payment, a)]


def tell_keeper_to_send(payment, actor) -> None:
    """The keeper of the paying account hears that an approved payment is ready for them to send."""
    s = _services()
    if payment.entity.is_personal or payment.status != P.APPROVED:
        return
    if is_claim(payment):
        _tell_keepers_to_release(payment, actor)
        return
    people = [p for p in people_of(payment.from_account) if not _same(p, actor)]
    s._notify(people, payment.entity, f"Ready to send: {s.money_text(payment.currency, payment.amount)} to {payment.payee}",
              f"Approved. Send it from {payment.from_account.name}.", payment)


def _tell_keepers_to_release(payment, actor) -> None:
    """Every keeper of the fund, but whoever just approved it and the claimant, who hears that it was approved."""
    s = _services()
    entity, what = payment.entity, f"{s.money_text(payment.currency, payment.amount)} to {payee_of(payment)}"
    keepers = keepers_of(entity)
    able = [k for k in keepers if not s.is_child(k) and payable_from(k, entity, payment.currency)]
    people = [k for k in able if not _same(k, actor) and not to_themselves(k, payment)]
    s._notify(people, entity, f"Ready to release: {what}", f"{payment.description}\nApproved. Any keeper of {entity.name} can release it.", payment)
    if not able:  # also told to whoever approved it, when no other manager can put it right
        s._notify(s.managers_to_tell(entity, actor) or [actor], entity, f"Nobody can release {what} yet",
                  f"Approved, but nobody keeps an open {payment.currency} account in {entity.name}. Choose a keeper.", payment)


def payee_of(payment) -> str:
    """Who it's for. A claim's payment holds their username, so their name is shown instead."""
    return str(payment.payee_person) if is_claim(payment) and payment.payee_person_id else payment.payee


def release_facts(account, payment) -> dict:
    """What a screen needs to release an approved claim: whether it waits for a keeper, and which of this person's accounts it can come from."""
    if not waits_for_keeper(payment):
        return {"waits_for_keeper": False, "release_from": []}
    can = may(account, payment, "settle")
    return {"waits_for_keeper": True, "to_you": to_themselves(account, payment),
            "release_from": [{"id": str(a.id), "name": place_label(a)} for a in payable_from(account, payment.entity, payment.currency)] if can else []}


def payments_to_send(account, family_group) -> list[dict]:
    """Approved payments this person must send or confirm from an account they keep, across every fund (for "waiting for you")."""
    from .keepers import kept_funds

    funds = kept_funds(account)
    if not funds:
        return []
    rows = PaymentRequest.objects.filter(status__in=(P.APPROVED, P.INITIATED), entity_id__in=funds, entity__family_group=family_group,
                                         entity__is_archived=False).exclude(kind=PaymentRequest.Kind.MEMBER_REQUEST).select_related(
        "entity", "from_account__keeper", "from_account__parent", "prepared_by", "payee_person").prefetch_related("approvals__approver")[:100]
    from .private_names import scrub

    out = []
    for p in rows:
        acts = allowed_actions(account, p)
        if "initiate" in acts or "settle" in acts:
            out.append({"id": str(p.id), "entity_id": str(p.entity_id), "fund": p.entity.name, "reference": p.reference, "status": p.status,
                        "amount": str(p.amount), "currency": p.currency, "payee": scrub(payee_of(p), account, family_group), "description": scrub(p.description, account, family_group),
                        "from_account": p.from_account.name, "actions": acts, **release_facts(account, p)})
    return out
