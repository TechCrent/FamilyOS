"""How a property is shown to one person: what they may see of it, by their access (moved out of views.py for
FamilyAI stage 1, unchanged, so the screens and the assistant share one rule)."""

from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError  # noqa: F401
from apps.platform.identity.models import Person, UserAccount  # noqa: F401

from apps.departments.businesses import reviewing

from . import services as svc  # noqa: F401
from .allowed import payment_allowed
from .place_fields import households_of, place_fields
from .side_names import hidden, masked
from .models import (  # noqa: F401
    Contractor,
    Encumbrance,
    Inspection,
    LivestockGroup,
    MaintenanceRequest,
    Occupancy,
    Property,
    PropertyAccessGrant,
    PropertyInterest,
    RentCharge,
    RentPayment,
    Tenancy,
    UtilityAccount,
)

def _s(v):
    return str(v) if v is not None else None


def _user(username):
    return UserAccount.objects.filter(username=username or "").select_related("person").first()


def _person(person_id, family_group=None):
    """A person by id. With a family given, only someone who belongs to that family is accepted."""
    if not person_id:
        return None
    p = Person.objects.filter(id=person_id).first() if svc._uuid(person_id) else None
    if p is None:
        raise ValidationPlatformError("Person not found.")
    if family_group is not None and not svc.has_active_membership(person=p, family_group=family_group):
        raise ValidationPlatformError("Person not found.")
    return p


def _name(person):
    return person.display_name if person else None


def basic(p, acts, account=None) -> dict:
    d = {
        "id": str(p.id), "public_id": p.public_id, "name": p.name, "property_type": p.property_type, "status": p.status,
        "status_label": p.get_status_display(), "ownership": p.ownership, "review_status": p.review_status, "city": p.city,
        "country": p.country, "owner": _name(p.owner_person) if p.ownership == "individual" and "parts" not in acts else None,
        "my_access": sorted(acts),
    }
    if account is not None:
        d.update(place_fields(p, acts, account))
    return d


def maintenance_dict(r, acts, account) -> dict:
    from .allowed import maintenance_allowed

    money = bool({"maintenance", "owner", "finance"} & acts)
    d = {"id": str(r.id), "reference": r.reference, "category": r.category, "category_label": r.get_category_display(),
         "description": r.description, "priority": r.priority, "status": r.status, "status_label": r.get_status_display(),
         "reported_by": r.reported_by.username if r.reported_by_id else None, "created_at": r.created_at,
         "component": r.component.name if r.component_id else None,
         "allowed": maintenance_allowed(account, r, acts), "reported_by_me": bool(r.reported_by_id) and reviewing.is_party(account, accounts=[r.reported_by])}
    if money:
        d.update(manager=r.manager.username if r.manager_id else None, currency=r.currency, estimated_cost=_s(r.estimated_cost),
                 approved_cost=_s(r.approved_cost), actual_cost=_s(r.actual_cost),
                 approved_by=r.approved_by.username if r.approved_by_id else None, approval_level=r.approval_level,
                 contractor=r.contractor_name or (r.contractor_account.username if r.contractor_account_id else ""),
                 completion_note=r.completion_note, verified_by=r.verified_by.username if r.verified_by_id else None,
                 needs_emergency_review=r.approval_level == "emergency" and not r.emergency_reviewed_by_id,
                 emergency_review_note=r.emergency_review_note, task_id=_s(r.task_id), history=r.history)
    return masked(d, hidden(r.property, account))


def _limit_request(p, account):
    from apps.departments.places.requests import brief

    from .upkeep_limit import waiting

    return brief(waiting(p), account)


def detail(p, acts, account) -> dict:
    d = basic(p, acts, account)
    d["households"] = households_of(p, acts, account)
    # Review goes to someone other than the submitter or claimed owner; the submitter resubmits.
    pending = p.review_status in ("pending", "needs_information")
    d["can_review"] = "review" in acts and pending and svc._may_review(account, p)[0]
    d["review_decisions"] = ((["reject"] if p.review_status == "needs_information" else ["approve", "reject", "needs_information"])
                             if d["can_review"] else [])
    d["i_own_it_alone"] = svc.owner_alone(account, p)
    d["decides_alone"] = bool(svc.decides_alone(account, p))  # also a child's guardian, or a caretaker
    d["can_resubmit"] = p.proposed_by_id == account.id and p.review_status == "needs_information"
    d["note"] = "Recording a property or an interest doesn't establish ownership; verification is separate."
    mine = [maintenance_dict(r, acts, account) for r in p.maintenance.select_related("reported_by", "component").filter(reported_by=account)]
    if "view" not in acts:
        d["maintenance"] = mine
        if "verify_interests" in acts:
            d["interests"] = [interest_dict(i) for i in p.interests.filter(verification_status__in=["reported", "under_review"])]
        if "parts" in acts:
            from .part_presenters import part_detail

            d.update(part_detail(p, account))
        return d
    d.update(
        description=p.description, address_line=p.address_line, district=p.district, locality=p.locality, region=p.region,
        latitude=_s(p.latitude), longitude=_s(p.longitude), title_reference=p.title_reference, parcel_reference=p.parcel_reference,
        land_area=_s(p.land_area), area_unit=p.area_unit, acquired_on=p.acquired_on, acquisition_method=p.acquisition_method,
        condition=p.condition, review_note=p.review_note, reviewed_by=p.reviewed_by.username if p.reviewed_by_id else None,
        proposed_by=p.proposed_by.username if p.proposed_by_id else None, currency=p.currency,
        maintenance_limit=str(p.maintenance_limit), limit_request=_limit_request(p, account),
        components=[{"id": str(c.id), "name": c.name, "component_type": c.component_type, "parent": _s(c.parent_id),
                     "reference": c.reference} for c in p.components.filter(is_archived=False)],
        interests=[interest_dict(i) for i in p.interests.filter(is_archived=False).select_related("holder_person", "verified_by", "recorded_by")],
        encumbrances=[{"id": str(e.id), "kind": e.kind, "kind_label": e.get_kind_display(), "holder_name": e.holder_name,
                       "description": e.description, "amount": _s(e.amount), "currency": e.currency, "status": e.status,
                       "recorded_by": e.recorded_by.username if e.recorded_by_id else None, "review_note": e.review_note}
                      for e in p.encumbrances.all()],
        occupancies=[{"id": str(o.id), "category": o.category, "category_label": o.get_category_display(),
                      "occupant": _name(o.occupant_person) or o.occupant_name,
                      "occupant_person_id": str(o.occupant_person_id) if o.occupant_person_id else None, "component_id": str(o.component_id) if o.component_id else None, "starts_on": o.starts_on, "ends_on": o.ends_on,
                      "component": o.component.name if o.component_id else None} for o in p.occupancies.all()],
        events=[masked({"at": e.created_at, "by": e.actor.username if e.actor_id else None, "action": e.action, "from": e.from_status,
                 "to": e.to_status, "note": e.note}, hidden(p, account)) for e in p.events.select_related("actor").order_by("-created_at")[:100]],
        schedules=[{"id": str(s.id), "name": s.name, "category": s.category, "every_months": s.every_months, "next_due": s.next_due,
                    "last_done": s.last_done, "responsible": s.responsible.username if s.responsible_id else None,
                    "overdue": s.active and s.next_due < timezone.localdate()} for s in p.schedules.filter(active=True)],
    )
    if "documents" in acts:
        d["documents"] = [{"id": str(x.id), "document_id": str(x.document_id), "doc_type": x.doc_type, "original_location": x.original_location,
                           "custodian": x.custodian, "expires_on": x.expires_on} for x in p.document_links.all()]
    if {"tenants", "finance"} & acts:
        d["tenancies"] = [tenancy_dict(t, account, acts) for t in p.tenancies.all()]
    if {"maintenance", "owner", "finance"} & acts:
        d["maintenance"] = [maintenance_dict(r, acts, account) for r in p.maintenance.select_related("reported_by", "manager", "component",
                                                                                                    "approved_by", "contractor_account", "verified_by")]
    else:
        d["maintenance"] = mine
    if "owner" in acts:
        d["grants"] = [{"id": str(g.id), "grantee": g.grantee.username, "actions": g.actions, "purpose": g.purpose,
                        "expires_on": g.expires_on, "revoked": bool(g.revoked_at), "revoke_reason": g.revoke_reason,
                        "granted_by": g.granted_by.username if g.granted_by_id else None, "component_ids": g.component_ids}
                       for g in p.grants.select_related("grantee", "granted_by")]
    d.update(_stage2(p, account))
    return d


def interest_dict(i) -> dict:
    return {"id": str(i.id), "interest_type": i.interest_type, "interest_label": i.get_interest_type_display(),
            "holder_name": i.holder_name or _name(i.holder_person) or "", "share_percentage": _s(i.share_percentage),
            "verification_status": i.verification_status, "verified_by": i.verified_by.username if i.verified_by_id else None,
            "verification_basis": i.verification_basis, "recorded_by": i.recorded_by.username if i.recorded_by_id else None,
            "notes": i.notes, "restrictions": i.restrictions}


def tenancy_dict(t, account=None, acts=()) -> dict:
    from . import operating

    # A tenancy made by a business's operating agreement: each side sees only its own book's state, and the other's people are
    # named by their side, not by account.
    side = operating.side_in_tenancy(account, t) if account is not None else ""
    owner = side != "operator"

    def who(p):
        u = p.recorded_by.username if p.recorded_by_id else None
        if not side:
            return u
        if side == "owner":
            return "the operator" if p.payer_transaction_id else u
        return u if p.payer_transaction_id else "the owner's side"

    shown = {"id": str(t.id), "tenant_name": t.tenant_name, "tenant_contact": t.tenant_contact, "rent_amount": str(t.rent_amount),
            "currency": t.currency, "frequency": t.frequency, "deposit_amount": str(t.deposit_amount),
            "deposit_returned": _s(t.deposit_returned), "starts_on": t.starts_on, "ends_on": t.ends_on, "status": t.status,
            "component": t.component.name if t.component_id else None, "statement": svc.statement(t), "operated": bool(side),
            "charges": [{"id": str(c.id), "due_on": c.due_on, "amount": str(c.amount), "waived": c.waived,
                         "status": c.status if owner else "unpaid", "payment_id": _s(c.payment_id) if owner else None}
                        for c in t.charges.all()[:200]],
            "payments": [{"id": str(p.id), "amount": str(p.amount), "paid_on": p.paid_on, "method": p.method, "reference": p.reference,
                          "kind": p.kind, "status": p.status, "recorded_by": who(p),
                          "verified_by": (p.verified_by.username if owner else "the owner's side") if p.verified_by_id else None,
                          "verify_note": p.verify_note, "in_finance": bool(p.finance_transaction_id) and owner,
                          "allowed": payment_allowed(account, p, acts) if account is not None else []}
                         for p in t.payments.select_related("recorded_by", "verified_by")],
            "move_out_note": t.move_out_note, "notice_note": t.notice_note}
    return masked(shown, hidden(t.property, account)) if account is not None else shown


def _user_name(account):
    return account.username if account else None


def inspection_dict(i, account=None) -> dict:
    shown = {
        "id": str(i.id), "timing": i.timing, "purpose": i.purpose, "findings": i.findings, "status": i.status,
        "scheduled_on": i.scheduled_on, "contractor": i.contractor.name if i.contractor_id else None,
        "contractor_id": _s(i.contractor_id), "completed_by": _user_name(i.completed_by),
        "created_by": _user_name(i.created_by), "history": i.history,
    }
    return masked(shown, hidden(i.property, account)) if account is not None else shown


def _stage2(p, account=None) -> dict:
    """Records that follow property visibility: only people who can see the property reach here."""
    out = {
        "inspections": [inspection_dict(i, account) for i in p.inspections.select_related("contractor", "completed_by", "created_by")],
        "engagements": [{
            "id": str(e.id), "contractor_id": str(e.contractor_id), "contractor": e.contractor.name,
            "trade": e.contractor.trade, "status": e.contractor.status, "scope": e.scope,
            "starts_on": e.starts_on, "ends_on": e.ends_on,
            "contact_reference": e.contractor.contact_reference,
        } for e in p.engagements.select_related("contractor")],
        "valuations": [{
            "id": str(v.id), "amount": str(v.amount), "currency": v.currency, "as_of": v.as_of, "basis": v.basis,
            "valued_by": v.valued_by, "recorded_by": _user_name(v.recorded_by),
            "note": "An opinion of value. It does not change ownership.",
        } for v in p.valuations.select_related("recorded_by")],
        "policies": [{
            "id": str(x.id), "provider_name": x.provider_name, "policy_reference": x.policy_reference, "cover": x.cover,
            "starts_on": x.starts_on, "ends_on": x.ends_on, "premium_reference": x.premium_reference,
            "last_reminded_on": x.last_reminded_on,
        } for x in p.policies.all()],
        "utilities": [{
            "id": str(u.id), "kind": u.kind, "account_reference": u.account_reference, "provider_name": u.provider_name,
            "notes": u.notes, "readings": [{
                "id": str(r.id), "read_on": r.read_on, "value": str(r.value), "unit": r.unit,
                "recorded_by": _user_name(r.recorded_by),
            } for r in u.readings.select_related("recorded_by")],
        } for u in p.utilities.all()],
    }
    if p.property_type in svc.FARM_TYPES or p.farm_units.exists() or p.livestock.exists():
        out["farms"] = [{
            "id": str(f.id), "name": f.name, "use": f.use,
        } for f in p.farm_units.all()]
        out["livestock"] = [{
            "id": str(g.id), "species": g.species, "count": g.count, "as_of": g.as_of,
            "farm_unit": g.farm_unit.name if g.farm_unit_id else None,
            "movements": [{
                "id": str(m.id), "kind": m.kind, "quantity": m.quantity, "reason": m.reason, "count_after": m.count_after,
            } for m in g.movements.all()],
        } for g in p.livestock.select_related("farm_unit")]
    return out
