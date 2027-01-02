"""Asking for a rent payment, and following the answer."""

from __future__ import annotations

from apps.platform.common.exceptions import ValidationPlatformError

from .models import RentCharge
from .access import _event, _ops, _uuid


# --- rent into Finance (§7.4, D07) -------------------------------------------------------------


def request_rent_payment(*, account, charge: RentCharge, entity_id, from_account_id) -> RentCharge:
    """Ask a D07 fund to pay a rent charge. Maker-checker stays in Finance.

    The description is only the property and the due date: no tenant notes.
    This does not mark the charge paid and does not post a second ledger.
    """
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialEntity

    prop = charge.tenancy.property
    _ops(account, prop, "finance")
    if charge.waived:
        raise ValidationPlatformError("This charge was waived.")
    if charge.status == RentCharge.PayStatus.PAID:
        raise ValidationPlatformError("This charge is already paid.")
    if charge.status == RentCharge.PayStatus.PAYMENT_REQUESTED:
        raise ValidationPlatformError("A payment has already been requested for this charge.")
    entity = FinancialEntity.objects.filter(id=entity_id, family_group=prop.family_group, is_archived=False).first() if _uuid(entity_id) else None
    if entity is None:
        raise ValidationPlatformError("Choose a family fund.")
    category = entity.ledger_accounts.filter(name="Housing and rent").first()
    if category is None:
        raise ValidationPlatformError("This fund has no housing and rent category.")
    from .privacy import is_private

    # A fund other people read and approve never learns the name of a private property.
    named = "a private property" if is_private(prop) and not entity.is_personal else prop.name
    description = f"Rent {named} due {charge.due_on.isoformat()}"
    payment = fin.prepare_payment(
        actor=account, entity=entity, kind="other", amount=charge.amount, from_account_id=from_account_id,
        payee=named, description=description, category_id=category.id,
        source_type="property_rent", source_id=str(charge.id),
    )
    charge.payment_id = payment.id
    charge.status = RentCharge.PayStatus.PAYMENT_REQUESTED
    charge.save(update_fields=["payment_id", "status", "updated_at"])
    _event(prop, account, "rent_payment_requested", description)
    return charge


def sync_rent_payment(charge: RentCharge) -> RentCharge:
    """Paid only when Finance says the payment settled. Rejected or cancelled goes back to unpaid."""
    if charge.status != RentCharge.PayStatus.PAYMENT_REQUESTED or not charge.payment_id:
        return charge
    from apps.departments.finance.models import PaymentRequest

    payment = PaymentRequest.objects.filter(id=charge.payment_id).first()
    if payment is None:
        return charge
    if payment.status == PaymentRequest.Status.SETTLED:
        charge.status = RentCharge.PayStatus.PAID
        charge.save(update_fields=["status", "updated_at"])
        _event(charge.tenancy.property, None, "rent_paid", f"Finance {payment.reference} settled")
    elif payment.status in (PaymentRequest.Status.REJECTED, PaymentRequest.Status.CANCELLED):
        charge.status = RentCharge.PayStatus.UNPAID
        charge.payment_id = None
        charge.save(update_fields=["status", "payment_id", "updated_at"])
        _event(charge.tenancy.property, None, "rent_payment_stopped", f"Finance {payment.reference} {payment.status}")
    return charge
