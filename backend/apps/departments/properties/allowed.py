"""What this person may do next with a repair or a rent payment, worked out with the same rules the server enforces,
so a screen shows a button only when the server would accept it (additive: the screens that don't read it are unaffected)."""

from decimal import Decimal

from apps.departments.businesses import reviewing
from apps.platform.identity.models import UserAccount

from . import services as svc
from .models import MaintenanceRequest, RentPayment

M = MaintenanceRequest.Status


def maintenance_allowed(account, r, acts) -> list[str]:
    prop = r.property
    managers = bool({"maintenance", "owner"} & acts)
    alone = bool(svc.decides_alone(account, prop))
    full = "owner" in acts or svc.is_caretaker(account, prop)
    mine = r.contractor_account_id == account.id
    out: list[str] = []
    if "maintenance" in acts and r.status in (M.REPORTED, M.AWAITING_APPROVAL, M.REJECTED):
        out.append("plan")
    if r.status == M.AWAITING_APPROVAL and managers:
        own = reviewing.is_party(account, accounts=[r.reported_by, r.manager])
        contractor = bool(r.contractor_account_id) and reviewing.is_party(account, accounts=[r.contractor_account])
        cost = r.estimated_cost if r.estimated_cost is not None else Decimal(0)
        if not contractor and (not own or alone) and (full or svc.within_approval(account, r, cost, acts)):
            out += ["approve", "reject"]
    if r.status == M.APPROVED and (managers or mine):
        out.append("start")
    if r.status in (M.APPROVED, M.IN_PROGRESS) and (managers or mine):
        out.append("complete")
    if r.status == M.COMPLETED and managers and not mine:
        by = next((h["by"] for h in reversed(r.history) if h["action"] == "complete"), None)
        completer = UserAccount.objects.filter(username=by).first() if by else None
        own_work = reviewing.is_party(account, accounts=[r.contractor_account, completer])
        over = r.approved_cost is not None and r.actual_cost is not None and r.actual_cost > r.approved_cost * Decimal("1.10")
        if (not own_work or alone) and (full or not over):
            out.append("verify")
    if r.status in (M.COMPLETED, M.VERIFIED) and reviewing.is_party(account, accounts=[r.reported_by]):
        out.append("not_fixed")
    if r.status not in (M.COMPLETED, M.VERIFIED, M.CANCELLED) and (managers or r.reported_by_id == account.id):
        out.append("cancel")
    return out


def payment_allowed(account, payment, acts) -> list[str]:
    """Accept or reject a rent payment: someone else than who recorded it, or the owner of a private property alone."""
    if payment.status != RentPayment.Status.RECORDED or payment.finance_transaction_id or not ({"finance", "owner"} & acts):
        return []
    alone = payment.recorded_by_id == account.id and bool(svc.decides_alone(account, payment.tenancy.property))
    if reviewing.is_party(account, accounts=[payment.recorded_by]) and not alone:
        return []
    return ["accept", "reject"]
