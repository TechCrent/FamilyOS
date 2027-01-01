"""Who may do what with a payment (maker-checker). The server enforces these checks and sends the same answers to the
screens as `actions`, so a button shows only when the server would accept it."""

from __future__ import annotations

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .keepers import holds, people_of, require_move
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


def already_decided(actor, payment) -> bool:
    return any(_same(a.approver, actor) for a in payment.approvals.all())


def executor_check(actor, payment) -> None:
    """Sending or settling: the keeper of the account it leaves (or whoever has the account while nobody keeps it)."""
    require_move(actor, payment.from_account, "send this")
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
    people = [p for p in people_of(payment.from_account) if not _same(p, actor)]
    s._notify(people, payment.entity, f"Ready to send: {s.money_text(payment.currency, payment.amount)} to {payment.payee}",
              f"Approved. Send it from {payment.from_account.name}.", payment)


def payments_to_send(account, family_group) -> list[dict]:
    """Approved payments this person must send or confirm from an account they keep, across every fund (for "waiting for you")."""
    from .keepers import kept_funds

    funds = kept_funds(account)
    if not funds:
        return []
    rows = PaymentRequest.objects.filter(status__in=(P.APPROVED, P.INITIATED), entity_id__in=funds, entity__family_group=family_group,
                                         entity__is_archived=False).exclude(kind=PaymentRequest.Kind.MEMBER_REQUEST).select_related(
        "entity", "from_account__keeper", "from_account__parent", "prepared_by").prefetch_related("approvals__approver")[:100]
    from .private_names import scrub

    out = []
    for p in rows:
        acts = allowed_actions(account, p)
        if "initiate" in acts or "settle" in acts:
            out.append({"id": str(p.id), "entity_id": str(p.entity_id), "fund": p.entity.name, "reference": p.reference, "status": p.status,
                        "amount": str(p.amount), "currency": p.currency, "payee": scrub(p.payee, account, family_group), "description": scrub(p.description, account, family_group),
                        "from_account": p.from_account.name, "actions": acts})
    return out
