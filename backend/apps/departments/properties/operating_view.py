"""How an operating agreement is shown to one person. What the server says they may do is in `can`: a screen shows a button only
when the server would accept it. Neither side is told anything about the other's book, accounts or records."""

from __future__ import annotations

from . import operating as op
from . import operating_rent as rent
from . import privacy as pv
from . import services as svc
from .models import RentPayment, Tenancy
from .models_operating import OperatingAgreement
from .parts import LABELS

S, K = OperatingAgreement.Status, OperatingAgreement.Kind


def _s(v):
    return str(v) if v is not None else None


def _payer_state(payment) -> str:
    """For the business only: where its own record of the payment stands."""
    from apps.departments.finance.models import Transaction as T

    state = T.objects.filter(id=payment.payer_transaction_id).values_list("status", flat=True).first()
    return "counted" if state in T.POSTED else "waiting" if state == T.Status.AWAITING else "taken_back"


def payment_dict(p, side) -> dict:
    owner, operator = side in ("owner", "both"), side in ("operator", "both")
    d = {"id": str(p.id), "amount": str(p.amount), "paid_on": p.paid_on, "kind": p.kind, "status": p.status, "status_label": p.get_status_display(),
         "note": p.verify_note, "from_the_business": p.payer_transaction_id is not None}
    if owner:
        d["in_finance"] = bool(p.finance_transaction_id)
    if operator and p.payer_transaction_id is not None:
        state = _payer_state(p)
        d.update(my_record=state, can_undo=p.status != RentPayment.Status.VERIFIED and state != "taken_back")
    return d


def rent_dict(a, side) -> dict | None:
    t = a.tenancy
    if t is None:
        return None
    paid_for = {p.reference for p in t.payments.all() if p.reference and p.status != RentPayment.Status.REJECTED}
    charges = [{"id": str(c.id), "due_on": c.due_on, "amount": str(c.amount), "paid_by_a_payment": f"charge {c.due_on.isoformat()}" in paid_for}
               for c in t.charges.filter(waived=False)[:200]]
    return {"tenancy_id": str(t.id), "currency": t.currency, "amount": str(t.rent_amount), "frequency": t.frequency, "status": t.status,
            "statement": svc.statement(t), "charges": charges, "payments": [payment_dict(p, side) for p in t.payments.filter(kind="rent")]}


def can_of(account, a, side) -> dict:
    owner, operator = side in ("owner", "both"), side in ("operator", "both")
    frozen = op._frozen(a.property)
    answer = a.status == S.OFFERED and op.may_answer(account, a.business)
    running = a.status == S.ACTIVE
    pays = (running and a.kind == K.LEASE and a.tenancy_id is not None and a.tenancy.status in (Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE)
            and operator and bool(rent.payable_accounts(account, a)))
    return {"accept": answer, "decline": answer, "withdraw": a.status == S.OFFERED and owner and not frozen,
            "end": running and ((owner and not frozen) or op.may_answer(account, a.business)),
            "change": running and owner and not frozen, "pay_rent": pays}


def agreement_dict(a, account, with_rent=True) -> dict:
    side = op.party(account, a)
    prop, part = a.property, a.component
    # Once it is over, or was never accepted, a private property is unknown again to the business.
    knows = side != "operator" or a.status in op.LIVE or not pv.is_private(prop)
    d = {"id": str(a.id), "status": a.status, "status_label": a.get_status_display(), "kind": a.kind, "kind_label": a.get_kind_display(), "side": side,
         "property": {"id": str(prop.id), "name": prop.name if knows else "A private property"}, "currency": prop.currency,
         "part": {"id": str(part.id), "name": part.name, "type_label": LABELS.get(part.component_type, "Part")} if part is not None else None,
         "business": op.label_for(account, a.business), "starts_on": a.starts_on, "ends_on": a.ends_on, "running_now": op.is_running(a),
         "repair_limit": str(a.repair_limit), "rent_amount": _s(a.rent_amount), "rent_frequency": a.rent_frequency, "notes": a.notes,
         "offered_at": a.created_at, "answered_at": a.answered_at, "end_reason": a.end_reason, "history": a.history,
         "can": can_of(account, a, side)}
    if with_rent:
        d["rent"] = rent_dict(a, side)
    return d


def picker(account, prop) -> dict:
    """What the offer form needs: who may be offered it, and the choices."""
    bs = op._bs()
    rows = [{"id": str(b.id), "name": b.name, "private": b.ownership == "private", "same_owner": op.same_owner(prop, b)}
            for b, _acts in bs.visible_businesses(account=account, family_group=prop.family_group) if op.business_ok(b)]
    return {"businesses": rows, "kinds": [{"value": v, "label": label} for v, label in K.choices],
            "frequencies": [{"value": v, "label": label} for v, label in Tenancy.Frequency.choices]}


def for_property(account, prop) -> dict:
    owner = op.owner_side(account, prop) and not op._frozen(prop)
    body = {"agreements": [agreement_dict(a, account) for a in op.listed_for(account, prop)], "can": {"offer": owner}}
    if owner:
        body.update(picker(account, prop))
    return body

