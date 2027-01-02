"""Valuation, insurance, utilities and meter readings."""

from __future__ import annotations

import datetime

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.home import home_currency
from apps.platform.common.text import money_text
from decimal import Decimal, InvalidOperation
from django.utils import timezone

from .models import InsurancePolicy, MeterReading, UtilityAccount, Valuation
from .access import _date, _event, _money, _no_credentials, _notify, _ops, _owners, actions_for
from .registration import _component


# --- valuation (§15) ---------------------------------------------------------------------------


def record_valuation(*, account, prop, amount, as_of, basis, valued_by, currency="", component_id=None) -> Valuation:
    """An opinion only. Ownership shares and the owner are left untouched."""
    _ops(account, prop, "finance", "edit")
    if not (basis or "").strip() or not (valued_by or "").strip():
        raise ValidationPlatformError("Say who valued it and on what basis.")
    row = Valuation.objects.create(
        property=prop, component=_component(prop, component_id), amount=_money(amount, "value"),
        currency=(currency or prop.currency or home_currency())[:3], as_of=_date(as_of, "valuation date"),
        basis=basis.strip(), valued_by=valued_by.strip(), recorded_by=account,
    )
    _event(prop, account, "valuation_recorded", f"{money_text(row.currency, row.amount)} as of {row.as_of} (opinion, not a sale)")
    return row


# --- insurance (§16) ---------------------------------------------------------------------------


def record_policy(*, account, prop, provider_name, policy_reference, cover, starts_on, ends_on,
                  premium_reference="") -> InsurancePolicy:
    _ops(account, prop, "finance", "edit")
    if not (provider_name or "").strip() or not (policy_reference or "").strip() or not (cover or "").strip():
        raise ValidationPlatformError("Give the insurer, the policy reference and what it covers.")
    start, end = _date(starts_on, "start date"), _date(ends_on, "end date")
    if end < start:
        raise ValidationPlatformError("The policy can't end before it starts.")
    row = InsurancePolicy.objects.create(
        property=prop, provider_name=provider_name.strip(), policy_reference=policy_reference.strip(),
        cover=cover.strip(), starts_on=start, ends_on=end, premium_reference=(premium_reference or "").strip()[:128],
        recorded_by=account,
    )
    _event(prop, account, "insurance_recorded", row.policy_reference)
    return row


def remind_insurance(today=None) -> int:
    """Tell the owner once when cover ends within 30 days. A reminder is not a renewal."""
    today = today or timezone.localdate()
    horizon = today + datetime.timedelta(days=30)
    sent = 0
    due = InsurancePolicy.objects.filter(
        property__is_archived=False, ends_on__gte=today, ends_on__lte=horizon, last_reminded_on__isnull=True,
    ).select_related("property", "property__owner_person")
    for policy in due:
        owners = [a for a in _owners(policy.property) if a is not None]
        if not owners:
            continue
        _notify(owners, policy.property, f"Insurance on {policy.property.name} ends {policy.ends_on.isoformat()}", obj=policy)
        policy.last_reminded_on = today
        policy.save(update_fields=["last_reminded_on", "updated_at"])
        sent += 1
    return sent


# --- utilities (§18) ---------------------------------------------------------------------------


def add_utility(*, account, prop, kind, account_reference, provider_name, notes="") -> UtilityAccount:
    _ops(account, prop, "finance", "edit")
    if kind not in UtilityAccount.Kind.values:
        raise ValidationPlatformError("Electricity, water, gas, internet or other.")
    if not (account_reference or "").strip() or not (provider_name or "").strip():
        raise ValidationPlatformError("Give the provider and the account reference.")
    _no_credentials(account_reference, provider_name, notes, what="utility notes")
    return UtilityAccount.objects.create(
        property=prop, kind=kind, account_reference=account_reference.strip()[:128],
        provider_name=provider_name.strip(), notes=(notes or "").strip(), recorded_by=account,
    )


def record_reading(*, account, utility: UtilityAccount, read_on, value, unit) -> MeterReading:
    if "basic" not in actions_for(account, utility.property):
        raise PermissionDeniedError("Property not found.")
    _ops(account, utility.property, "finance", "edit")
    if not (unit or "").strip():
        raise ValidationPlatformError("Give the unit.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationPlatformError("Give the meter reading.") from exc
    if amount < 0:
        raise ValidationPlatformError("A meter reading can't be negative.")
    return MeterReading.objects.create(
        utility=utility, read_on=_date(read_on, "reading date"), value=amount, unit=unit.strip()[:32], recorded_by=account,
    )
