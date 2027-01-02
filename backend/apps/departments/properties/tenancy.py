"""Papers, who lives there, tenancies, rent due and rent paid."""

from __future__ import annotations

import calendar
import datetime

from apps.departments.businesses import reviewing
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text
from decimal import Decimal
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .models import Occupancy, PropertyDocumentLink, RentCharge, RentPayment, Tenancy
from .models_operating import OperatingAgreement
from .access import _date, _event, _hist, _money, _notify, _uuid, _with_action, decides_alone, require
from .registration import _component


# --- documents (§6) -------------------------------------------------------------------------------


def link_document(*, account, prop, document_id, doc_type, component_id=None, original_location="", custodian="", expires_on=None):
    require(account, prop, "documents")
    if not (doc_type or "").strip():
        raise ValidationPlatformError("Say what kind of document it is.")
    if not _uuid(document_id) or not can_view_record(account=account, family_group=prop.family_group, object_type="Document",
                                                     object_id=document_id):
        raise ValidationPlatformError("Document not found.")
    if prop.document_links.filter(document_id=document_id).exists():
        raise ValidationPlatformError("That document is already linked.")
    link = PropertyDocumentLink.objects.create(property=prop, component=_component(prop, component_id), document_id=document_id,
                                               doc_type=doc_type.strip(), original_location=original_location or "",
                                               custodian=custodian or "", expires_on=_date(expires_on, required=False), added_by=account)
    # Also in D11's shared links (the property's Documents section), but only if this person uploaded
    # the document or may change it: a link opens it to the property's viewers.
    from apps.departments.documents.links import link_if_allowed

    from .documents_links import kind_for

    link_if_allowed(account=account, family_group=prop.family_group, record_type="Property", record_id=str(prop.id),
                    document_id=document_id, kind=kind_for(doc_type))
    _event(prop, account, "document_linked", doc_type)
    return link


# --- occupancy and tenancy (§7) ------------------------------------------------------------------


def add_occupancy(*, account, prop, category, starts_on, occupant_person=None, occupant_name="", component_id=None,
                  access_arrangements="") -> Occupancy:
    require(account, prop, "tenants", component_id)
    if category not in Occupancy.Category.values:
        raise ValidationPlatformError("Choose the kind of occupancy.")
    if occupant_person is None and not (occupant_name or "").strip():
        raise ValidationPlatformError("Say who occupies it.")
    if occupant_person is not None:
        if not has_active_membership(person=occupant_person, family_group=prop.family_group):
            raise ValidationPlatformError("Person not found.")
        today = timezone.localdate()
        same_place = Occupancy.objects.filter(property=prop, occupant_person=occupant_person, component_id=component_id or None)
        if same_place.filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)).exists():
            raise ValidationPlatformError(f"{occupant_person.display_name} is already an occupant here.")
    start = _date(starts_on, "start date")
    o = Occupancy.objects.create(property=prop, component=_component(prop, component_id), category=category,
                                 starts_on=start, occupant_person=occupant_person,
                                 occupant_name=(occupant_name or "").strip(), authorised_by=account,
                                 access_arrangements=access_arrangements or "")
    _event(prop, account, "occupancy_added", o.get_category_display())
    return o


def end_occupancy(*, account, occupancy, ends_on=None, handover_notes="") -> Occupancy:
    require(account, occupancy.property, "tenants", occupancy.component_id)
    if occupancy.ends_on:
        raise ValidationPlatformError("Already ended.")
    occupancy.ends_on = _date(ends_on, required=False) or timezone.localdate()
    occupancy.handover_notes = handover_notes or ""
    occupancy.save()
    _event(occupancy.property, account, "occupancy_ended", handover_notes)
    return occupancy


def create_tenancy(*, account, prop, tenant_name, rent_amount, frequency, starts_on, ends_on=None, deposit_amount=0, currency="",
                   component_id=None, tenant_contact="", tenant_person=None, lease_document_id=None) -> Tenancy:
    require(account, prop, "tenants", component_id)
    if not (tenant_name or "").strip():
        raise ValidationPlatformError("Name the tenant.")
    if frequency not in Tenancy.Frequency.values:
        raise ValidationPlatformError("Choose how often rent is due.")
    start, end = _date(starts_on, "start date"), _date(ends_on, "end date", required=False)
    if end and end <= start:
        raise ValidationPlatformError("The end date must be after the start.")
    if frequency == Tenancy.Frequency.UPFRONT and not end:
        raise ValidationPlatformError("An upfront tenancy needs an end date.")
    if lease_document_id and not can_view_record(account=account, family_group=prop.family_group, object_type="Document",
                                                 object_id=lease_document_id):
        raise ValidationPlatformError("Lease document not found.")
    t = Tenancy.objects.create(property=prop, component=_component(prop, component_id), tenant_name=tenant_name.strip(),
                               tenant_contact=tenant_contact or "", tenant_person=tenant_person, rent_amount=_money(rent_amount, "rent"),
                               currency=(currency or prop.currency).upper()[:3], frequency=frequency,
                               deposit_amount=_money(deposit_amount or 0, "deposit", allow_zero=True), starts_on=start, ends_on=end,
                               lease_document_id=lease_document_id or None, created_by=account)
    _hist(t, account, "drafted")
    t.save(update_fields=["history"])
    if lease_document_id:
        from apps.departments.documents.links import link_if_allowed

        link_if_allowed(account=account, family_group=prop.family_group, record_type="Property", record_id=str(prop.id),
                        document_id=lease_document_id, kind="lease")
    _event(prop, account, "tenancy_drafted", t.tenant_name)
    return t


def _add_months(d: datetime.date, months: int, day: int) -> datetime.date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return datetime.date(year, month, min(day, calendar.monthrange(year, month)[1]))


def due_dates(t: Tenancy, until: datetime.date) -> list[datetime.date]:
    end = min(until, t.ends_on - datetime.timedelta(days=1)) if t.ends_on else until
    if t.frequency == Tenancy.Frequency.UPFRONT:
        return [t.starts_on] if t.starts_on <= until else []
    out, n = [], 0
    step = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "annual": 12}.get(t.frequency)
    while n < 1000:
        d = t.starts_on + datetime.timedelta(weeks=n) if t.frequency == Tenancy.Frequency.WEEKLY else _add_months(t.starts_on, step * n, t.starts_on.day)
        if d > end:
            break
        out.append(d)
        n += 1
    return out


def generate_charges(t: Tenancy, until=None) -> int:
    if t.status not in (Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE):
        return 0
    until = until or timezone.localdate()
    have = set(t.charges.values_list("due_on", flat=True))
    new = [RentCharge(tenancy=t, due_on=d, amount=t.rent_amount) for d in due_dates(t, until) if d not in have]
    RentCharge.objects.bulk_create(new, ignore_conflicts=True)
    return len(new)


def change_tenancy(*, account, tenancy: Tenancy, action: str, note="", deposit_returned=None) -> Tenancy:
    prop = tenancy.property
    require(account, prop, "tenants", tenancy.component_id)
    T = Tenancy.Status
    if action in ("notice", "end") and OperatingAgreement.objects.filter(tenancy=tenancy, status="active").exists():
        raise ValidationPlatformError("This tenancy belongs to a business's operating agreement. End the agreement instead.")
    if action == "activate":
        if tenancy.status != T.DRAFT:
            raise ValidationPlatformError("Only a draft tenancy can start.")
        tenancy.status = T.ACTIVE
    elif action == "notice":
        if tenancy.status != T.ACTIVE or not (note or "").strip():
            raise ValidationPlatformError("Record the notice given on an active tenancy.")
        tenancy.status, tenancy.notice_note = T.NOTICE, note.strip()
    elif action == "end":
        if tenancy.status not in (T.ACTIVE, T.NOTICE):
            raise ValidationPlatformError("Only a running tenancy can end.")
        if not (note or "").strip():
            raise ValidationPlatformError("Record the move-out inspection and handover.")
        returned = _money(deposit_returned if deposit_returned not in (None, "") else 0, "deposit returned", allow_zero=True)
        if returned > tenancy.deposit_amount:
            raise ValidationPlatformError("More than the deposit can't be returned.")
        if returned < tenancy.deposit_amount and len(note.strip()) < 10:
            raise ValidationPlatformError("Explain the deductions from the deposit.")
        generate_charges(tenancy)
        tenancy.status, tenancy.move_out_note, tenancy.deposit_returned = T.ENDED, note.strip(), returned
        tenancy.deposit_deductions_note = note.strip() if returned < tenancy.deposit_amount else ""
        tenancy.ends_on = tenancy.ends_on if tenancy.ends_on and tenancy.ends_on <= timezone.localdate() else timezone.localdate()
    else:
        raise ValidationPlatformError("Unknown action.")
    _hist(tenancy, account, action, note)
    tenancy.save()
    if action == "activate":
        generate_charges(tenancy)
    _event(prop, account, f"tenancy_{action}", tenancy.tenant_name)
    return tenancy


def statement(t: Tenancy, today=None) -> dict:
    today = today or timezone.localdate()
    due = t.charges.filter(due_on__lte=today, waived=False).exclude(
        status=RentCharge.PayStatus.PAID).aggregate(s=Sum("amount"))["s"] or Decimal(0)
    paid = t.payments.filter(status="verified", kind="rent").aggregate(s=Sum("amount"))["s"] or Decimal(0)
    pending = t.payments.filter(status="recorded", kind="rent").aggregate(s=Sum("amount"))["s"] or Decimal(0)
    deposit_paid = t.payments.filter(status="verified", kind="deposit").aggregate(s=Sum("amount"))["s"] or Decimal(0)
    def f(x):
        return f"{x:.2f}"

    return {"due_to_date": f(due), "paid_verified": f(paid), "awaiting_verification": f(pending),
            "arrears": f(max(due - paid, Decimal(0))), "credit": f(max(paid - due, Decimal(0))), "deposit_held": f(deposit_paid)}


def record_payment(*, account, tenancy: Tenancy, amount, paid_on, method="", reference="", kind="rent") -> RentPayment:
    """A record of money received elsewhere (§7.4). D07 stays the ledger."""
    acts = require(account, tenancy.property, "basic", tenancy.component_id)
    if not ({"tenants", "finance"} & acts):
        raise PermissionDeniedError("Only people managing tenants or the property's finances record payments.")
    if not ({"finance", "owner"} & acts) and OperatingAgreement.objects.filter(tenancy=tenancy, status="active").exists():
        raise PermissionDeniedError("The business pays this rent from its own book. Use Pay rent on the agreement.")
    if kind not in ("rent", "deposit"):
        raise ValidationPlatformError("Rent or deposit.")
    if tenancy.status == Tenancy.Status.DRAFT:
        raise ValidationPlatformError("Start the tenancy first.")
    paid_on = _date(paid_on, "payment date")
    if paid_on > timezone.localdate():
        raise ValidationPlatformError("The payment date is in the future.")
    if reference and tenancy.payments.filter(reference__iexact=reference.strip()).exclude(status="rejected").exists():
        raise ValidationPlatformError("A payment with this reference is already recorded.")
    p = RentPayment.objects.create(tenancy=tenancy, amount=_money(amount), paid_on=paid_on, method=method or "", reference=(reference or "").strip(),
                                   kind=kind, recorded_by=account)
    _event(tenancy.property, account, "payment_recorded", f"{money_text(tenancy.currency, p.amount)} {kind}", audit=True)
    others = [a for a in _with_action(tenancy.property, "finance") if a.id != account.id]
    _notify(others, tenancy.property, f"Rent payment to verify on {tenancy.property.name}", obj=tenancy.property)
    return p


def verify_payment(*, account, payment: RentPayment, accept: bool, note="") -> RentPayment:
    from . import operating_rent

    prop = payment.tenancy.property
    acts = require(account, prop, "basic")
    if not ({"finance", "owner"} & acts):
        raise PermissionDeniedError("Only people with the property's finance access verify payments.")
    with transaction.atomic():
        # Read again under a lock, so the business taking its record back at the same moment can't be verified as well.
        fresh = RentPayment.objects.select_for_update(of=("self",)).get(pk=payment.pk)
        payment.status, payment.finance_transaction_id, payment.payer_transaction_id = fresh.status, fresh.finance_transaction_id, fresh.payer_transaction_id
        if payment.status != RentPayment.Status.RECORDED:
            raise ValidationPlatformError("Already decided.")
        alone = decides_alone(account, prop) if payment.recorded_by_id == account.id else ""
        if reviewing.is_party(account, accounts=[payment.recorded_by]) and not alone:
            raise PermissionDeniedError("Someone other than the person who recorded it must verify it.")
        if payment.finance_transaction_id:  # never in Finance before it is verified; refuse if it somehow is
            raise ValidationPlatformError("This is already in Finance. Undo that record first.")
        if not accept and not (note or "").strip():
            raise ValidationPlatformError("Say why it's rejected.")
        problem = operating_rent.payer_problem(payment) if accept else ""
        if problem:
            raise ValidationPlatformError(problem)
        payment.status = RentPayment.Status.VERIFIED if accept else RentPayment.Status.REJECTED
        payment.verified_by, payment.verify_note = account, ((note or "").strip() + (f" ({alone})" if alone else "")).strip()
        payment.save()
        _event(prop, account, "payment_verified" if accept else "payment_rejected", payment.verify_note)
        operating_rent.tell_operator_of_answer(payment, account)
    return payment


def waive_charge(*, account, charge: RentCharge, reason: str) -> RentCharge:
    require(account, charge.tenancy.property, "owner")
    if charge.status != RentCharge.PayStatus.UNPAID:
        raise ValidationPlatformError("This charge is already with Finance or has been paid.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    charge.waived, charge.waive_reason = True, reason.strip()
    charge.save()
    _event(charge.tenancy.property, account, "charge_waived", f"{charge.due_on}: {reason}")
    return charge
