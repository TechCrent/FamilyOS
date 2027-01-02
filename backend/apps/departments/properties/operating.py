"""A business that runs a property, or part of one, for its owner ("operated by").

The owner's side offers; someone who manages the business accepts. The operator (the people who manage that business) then works
in that part like someone given access to it: rooms, tenants, repairs, inspections. Never the owner's authority, money, papers,
valuations, claims, sharing, or another part. Repairs the operator approves stay under the agreement's repair limit.

Nothing here lets one side see the other's book. A private business's name is shown only to people who may see that business.
Rent is paid from the business's own book (operating_rent.py); showing it is in operating_view.py."""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import part_access as pa
from . import parts
from . import privacy as pv
from . import services as svc
from .models import MaintenanceRequest, Property, Tenancy
from .models_operating import OperatingAgreement

S, K = OperatingAgreement.Status, OperatingAgreement.Kind
LIVE = (S.OFFERED, S.ACTIVE)
# What the people of an operating business get in their part. Never owner, finance, documents, valuations, claims or sharing.
RIGHTS = frozenset({"view", "edit", "tenants", "maintenance", "inspections"})
PRIVATE_NAME = "A private business"
WINDOW_DAYS = svc.SPLIT_WINDOW_DAYS
_KEEP = object()


# --- the business side ---------------------------------------------------------------------------------------------------


def _bs():
    from apps.departments.businesses import services as bs

    return bs


def business_ok(biz) -> bool:
    """A business that can operate something: not deleted, approved, not ended, and not frozen while its owner's affairs are settled."""
    from apps.departments.places import handover

    return bool(biz is not None and not biz.is_archived and biz.review_status == "approved" and biz.status not in _bs().TERMINAL
                and not handover.blocks("business", biz, "edit"))


def _adult(account) -> bool:
    from apps.platform.authz.authority import is_minor

    return account is not None and not is_minor(account.person)


def _text(value) -> str:
    """What someone typed. Anything else (a number, a list) counts as text too, so odd input is never an error of ours."""
    return str(value or "").strip()


def may_answer(account, biz) -> bool:
    """Someone who manages the business: its owner or an administrator (for a private business: its owner, and those they made administrators)."""
    return business_ok(biz) and _adult(account) and "manage" in _bs().actions_for(account, biz)


def runs(account, biz) -> bool:
    """Someone who works for the business as an operator: a manager, or the caretaker of a business whose owner is ill."""
    from apps.departments.places import handover

    if not business_ok(biz) or not _adult(account):
        return False
    return "manage" in _bs().actions_for(account, biz) or handover.hold_of("business", biz, account) == "caretaker"


def managers_of(biz) -> list:
    return _bs()._managers(biz)


def label_for(viewer, biz) -> dict:
    """The business as this person may see it. A private business is named only to those who may see it."""
    private = biz.ownership == "private"
    if private and (viewer is None or "basic" not in _bs().actions_for(viewer, biz)):
        return {"id": None, "name": PRIVATE_NAME, "private": True}
    return {"id": str(biz.id), "name": biz.name, "private": private}


def name_for(viewer, biz) -> str:
    return label_for(viewer, biz)["name"]


def public_name(biz) -> str:
    """For records everyone with the property may read: never a private business's name."""
    return PRIVATE_NAME if biz.ownership == "private" else biz.name


def _place_name(prop) -> str:
    """For the business's own records, which people who don't run the property may read."""
    return "a private property" if pv.is_private(prop) else prop.name


# --- who may do what -----------------------------------------------------------------------------------------------------


def owner_side(account, prop) -> bool:
    return "owner" in svc.actions_for(account, prop)


def same_person(account, biz) -> bool:
    """The same human holds both sides: they manage the business, or are the same person as someone who does."""
    return may_answer(account, biz) or any(_same(account, m) for m in managers_of(biz))


def _same(a, b) -> bool:
    from apps.departments.places import people

    return b is not None and a is not None and people.same(a, b)


def _today() -> datetime.date:
    return timezone.localdate()


def is_running(a, today=None) -> bool:
    today = today or _today()
    return a.status == S.ACTIVE and a.starts_on <= today and (a.ends_on is None or a.ends_on >= today)


def active_on(prop) -> list:
    return [a for a in OperatingAgreement.objects.filter(property=prop, status=S.ACTIVE).select_related("business") if is_running(a)]


def effective_for(account, prop) -> list:
    """The agreements that give this person the rights of an operator now."""
    if account is None or getattr(account, "pk", None) is None:
        return []
    return [a for a in active_on(prop) if runs(account, a.business)]


def covers(prop, a, component_id) -> bool:
    """Does this agreement cover that part (None: the property as a whole)? A whole-property one covers everything."""
    if a.component_id is None:
        return True
    if component_id is None:
        return False
    return str(component_id) in pa.with_inside(pa.children_of(prop), [a.component_id])


def agreement_for(account, prop, component_id):
    return next((a for a in effective_for(account, prop) if covers(prop, a, component_id)), None)


def operates_whole(account, prop) -> bool:
    return any(a.component_id is None for a in effective_for(account, prop))


def rights_of(a) -> set[str]:
    """What the people of the business get in the part it runs."""
    return set(RIGHTS)


@pa.source
def operator_rights(account, prop):
    out: list = []
    for a in effective_for(account, prop):
        if a.component_id:
            out.append((a.component_id, rights_of(a)))
        else:
            out += [(c.id, rights_of(a)) for c in pa.children_of(prop).get(None, [])]
    return out


def people_with(prop, action, part) -> list:
    """Operators who should hear of work in this part (or of work on the whole property when `part` is None)."""
    if action not in RIGHTS:
        return []
    out: list = []
    for a in active_on(prop):
        if (part is None and a.component_id is None) or (part is not None and covers(prop, a, part)):
            if business_ok(a.business) and action in rights_of(a):
                out += [m for m in managers_of(a.business) if _adult(m) and has_active_membership(person=m.person, family_group=prop.family_group)]
    return out


# --- repairs: the operator's own limit -----------------------------------------------------------------------------------


def window_total(request, cost, a) -> Decimal:
    """What operators approved for this kind of repair under this agreement in the last 30 days, plus this one: so one job split into
    small ones can't get under the limit."""
    since = timezone.now() - datetime.timedelta(days=WINDOW_DAYS)
    M = MaintenanceRequest.Status
    rows = request.property.maintenance.filter(approval_level__in=["operator", "emergency"], category=request.category, updated_at__gte=since,
                                               status__in=[M.APPROVED, M.IN_PROGRESS, M.COMPLETED, M.VERIFIED]).exclude(id=request.id)
    if a.component_id is not None:
        rows = rows.filter(component_id__in=pa.with_inside(pa.children_of(request.property), [a.component_id]))
    counted = [r.approved_cost or Decimal(0) for r in rows.select_related("approved_by__person")
               if _approved_since(r, since) and (r.approval_level == "operator" or runs(r.approved_by, a.business))]
    return sum(counted, Decimal(0)) + cost


def _approved_since(request, since) -> bool:
    """By the day it was approved, not the day it was reported: an old report approved today counts today."""
    at = next((h["at"] for h in reversed(request.history) if h.get("action") in ("approved", "emergency_start")), None)
    return at is None or datetime.datetime.fromisoformat(at) >= since

def fits(request, cost, a) -> bool:
    return cost <= a.repair_limit and window_total(request, cost, a) <= a.repair_limit


def over_limit_sentence(request, cost, a) -> str:
    cur = request.property.currency
    if cost > a.repair_limit:
        why = f"over the limit of {money_text(cur, a.repair_limit)} for your business"
    else:
        why = (f"with similar work in the last {WINDOW_DAYS} days it totals {money_text(cur, window_total(request, cost, a))}, "
               f"over the limit of {money_text(cur, a.repair_limit)} for your business")
    return f"This is {why}; the owner's side must approve it."


# --- what holds a part ---------------------------------------------------------------------------------------------------


@parts.holds
def held_by_agreements(prop, ids) -> list:
    rows = OperatingAgreement.objects.filter(property=prop, status__in=LIVE)
    if ids is None:
        return ["A business operates it, or part of it. End that agreement first."] if rows.exists() else []
    if rows.filter(component_id__in=ids).exists():
        return ["A business operates it. End that agreement first."]
    return []


# --- offering and answering ----------------------------------------------------------------------------------------------


def _locked(prop):
    return Property.objects.select_for_update().get(pk=prop.pk)


def _hist(a, side, action, note=""):
    """Said by side ("owner" or "operator"), never by name, so neither side learns who the other's people are."""
    a.history = [*a.history, {"at": timezone.now().isoformat(), "side": side, "action": action, "note": note}]


def _chain(c) -> list:
    out, seen = [], set()
    while c is not None and c.id not in seen:
        out.append(str(c.id))
        seen.add(c.id)
        c = c.parent
    return out


def _overlaps(a, component) -> bool:
    if a.component_id is None or component is None:
        return True
    return str(a.component_id) in _chain(component) or str(component.id) in _chain(a.component)


def _refuse_overlap(prop, component, but=None, statuses=LIVE) -> None:
    rows = OperatingAgreement.objects.filter(property=prop, status__in=statuses).select_related("component__parent")
    if but is not None:
        rows = rows.exclude(pk=but.pk)
    if any(_overlaps(a, component) for a in rows):
        raise ValidationPlatformError("A business already runs, or has been offered, that part or something in or around it. End that first.")


def same_owner(prop, biz) -> bool:
    """Do the property and the business belong to the same owner now?"""
    if prop.ownership == Property.Ownership.BUSINESS:
        return str(prop.business_id) == str(biz.id)
    if prop.ownership == Property.Ownership.INDIVIDUAL:
        return biz.ownership == "private" and prop.owner_person_id is not None and prop.owner_person_id == biz.owner_person_id
    return prop.ownership == Property.Ownership.COLLECTIVE and biz.ownership != "private"


def _terms(kind, repair_limit, rent_amount, rent_frequency):
    limit = svc._money(repair_limit if repair_limit not in (None, "") else 0, "repair limit", allow_zero=True)
    if rent_amount in (None, "") and not rent_frequency:
        return limit, None, ""
    if kind != K.LEASE:
        raise ValidationPlatformError("Only a lease has rent.")
    if rent_amount in (None, "") or rent_frequency not in Tenancy.Frequency.values:
        raise ValidationPlatformError("Give the rent and how often it is due.")
    return limit, svc._money(rent_amount, "rent"), rent_frequency


def _business(account, prop, business_id):
    from apps.departments.businesses.models import Business

    biz = Business.objects.filter(id=business_id, family_group=prop.family_group, is_archived=False).first() if svc._uuid(business_id) else None
    if biz is None or "basic" not in _bs().actions_for(account, biz):
        raise PermissionDeniedError("Business not found.")
    if not business_ok(biz):
        raise ValidationPlatformError("That business can't take it on now.")
    return biz


@transaction.atomic
def offer(*, account, prop, business_id, kind, starts_on, component_id=None, ends_on=None, repair_limit=0, rent_amount=None, rent_frequency="",
          notes="") -> OperatingAgreement:
    svc.require(account, prop, "owner")
    svc._not_frozen(prop, "share")
    prop = _locked(prop)
    biz = _business(account, prop, business_id)
    if kind not in K.values:
        raise ValidationPlatformError("Choose whether it is run by the same owner, leased, or managed for the owner.")
    component = svc._component(prop, component_id)
    start, end = svc._date(starts_on, "start date"), svc._date(ends_on, "end date", required=False)
    if end and end < start:
        raise ValidationPlatformError("The end date can't be before the start.")
    limit, rent, freq = _terms(kind, repair_limit, rent_amount, rent_frequency)
    if kind == K.OWNED and not same_owner(prop, biz):
        raise ValidationPlatformError("They don't have the same owner. Choose a lease or a management agreement.")
    if not managers_of(biz):
        raise ValidationPlatformError("Nobody can answer for that business yet.")
    _refuse_overlap(prop, component)
    a = OperatingAgreement.objects.create(property=prop, component=component, business=biz, kind=kind, starts_on=start, ends_on=end,
                                          repair_limit=limit, rent_amount=rent, rent_frequency=freq, notes=_text(notes),
                                          offered_by=account)
    _hist(a, "owner", "offered")
    a.save(update_fields=["history"])
    svc._event(prop, account, "operator_offered", f"{public_name(biz)}{': ' + component.name if component else ''}")
    if same_person(account, biz):
        return _activate(a, account, "operator", "the same person on both sides")
    _tell_business(a, f"Offer to run {prop.name}" + (f", {component.name}" if component else ""), exclude=account)
    return a


def notify_business(accounts, biz, title):
    """A notice to the business's managers. It opens the Business, where offers are listed and answered: they can't open the property
    before they accept or after it ends."""
    from apps.platform.notifications.services import create_notification

    for who in {x.id: x for x in accounts if x is not None}.values():
        create_notification(recipient=who, department="D06", family_group=biz.family_group, title=title[:255], priority="normal",
                            locked_preview="Business update", source_object_type="Business", source_object_id=str(biz.id))


def _tell_business(a, title, exclude=None):
    notify_business([m for m in managers_of(a.business) if m is not None and not _same(m, exclude)], a.business, title)


def _tell_owner_side(a, make_title, exclude=None):
    """One notice each, naming the business only to those who may see it."""
    from apps.platform.notifications.services import create_notification

    for who in {x.id: x for x in svc._owners(a.property) if x is not None and not _same(x, exclude)}.values():
        create_notification(recipient=who, department="D05", family_group=a.property.family_group, title=make_title(name_for(who, a.business))[:255],
                            priority="normal", locked_preview="Property update", source_object_type="Property", source_object_id=str(a.property_id))


def _activate(a, account, side, note="") -> OperatingAgreement:
    """Both sides are in: it runs. A lease with rent gets its one tenancy, ended with the agreement."""
    prop, biz = a.property, a.business
    if a.kind == K.OWNED and not same_owner(prop, biz):
        raise ValidationPlatformError("They no longer have the same owner. Offer a lease or a management agreement instead.")
    if a.component_id and not prop.components.filter(id=a.component_id, is_archived=False).exists():
        raise ValidationPlatformError("That part is closed.")
    _refuse_overlap(prop, a.component, but=a, statuses=(S.ACTIVE,))
    if a.kind == K.LEASE and a.rent_amount:
        t = Tenancy.objects.create(property=prop, component=a.component, tenant_name=public_name(biz)[:255], rent_amount=a.rent_amount,
                                   currency=prop.currency, frequency=a.rent_frequency, starts_on=a.starts_on, ends_on=a.ends_on,
                                   status=Tenancy.Status.ACTIVE, created_by=account)
        svc._hist(t, account, "started", "operating agreement")
        t.save(update_fields=["history"])
        svc.generate_charges(t)
        a.tenancy = t
    a.status, a.answered_by, a.answered_at = S.ACTIVE, account, timezone.now()
    _hist(a, side, "accepted", note)
    a.save()
    svc._event(prop, account, "operator_started", public_name(biz), unnamed=side == "operator")
    _bs()._event(biz, account, "operating_started", f"Runs {_place_name(prop)}{': ' + a.component.name if a.component_id else ''}")
    place = prop.name + (f", {a.component.name}" if a.component_id else "")
    _tell_owner_side(a, lambda n: f"{n} now runs {place}", exclude=account)
    _tell_business(a, f"Your business now runs {place}", exclude=account)
    return a


def _load(agreement_id, family_group=None) -> OperatingAgreement:
    a = (OperatingAgreement.objects.select_for_update(of=("self",)).select_related("property", "business", "component", "tenancy")
         .filter(id=agreement_id).first() if svc._uuid(agreement_id) else None)
    if a is None or (family_group is not None and a.property.family_group_id != family_group.id) or a.property.is_archived:
        raise PermissionDeniedError("Not found.")
    return a


def party(account, a) -> str:
    """"owner", "operator", "both" or "": which side this person is on."""
    owner, operator = owner_side(account, a.property), runs(account, a.business) or may_answer(account, a.business)
    return "both" if owner and operator else "owner" if owner else "operator" if operator else ""


def side_in_tenancy(account, tenancy) -> str:
    """"" for an ordinary tenancy. For one made by an operating agreement: "operator" for someone who only works for the business,
    else "owner" (the owner's side: it holds the owner's book, which the business never sees)."""
    a = OperatingAgreement.objects.filter(tenancy_id=tenancy.id).select_related("business", "property").first()
    if a is None:
        return ""
    acts = svc.actions_for(account, a.property)
    return "operator" if account is not None and runs(account, a.business) and not ({"owner", "finance"} & acts) else "owner"


@transaction.atomic
def accept(*, account, agreement_id, family_group=None) -> OperatingAgreement:
    a = _load(agreement_id, family_group)
    if not may_answer(account, a.business):
        raise PermissionDeniedError("Not found." if "basic" not in _bs().actions_for(account, a.business)
                                    else "Only the business's owner or administrators can answer this.")
    if a.status != S.OFFERED:
        raise ValidationPlatformError("This is no longer waiting for an answer.")
    svc._not_frozen(a.property, "share")
    _locked(a.property)
    if a.offered_by is None or not owner_side(a.offered_by, a.property):  # it changed hands, or became private, since
        raise ValidationPlatformError("Whoever offered this can no longer decide for the property. Ask for a new offer.")
    if a.ends_on and a.ends_on < _today():
        raise ValidationPlatformError("The end date has passed. Ask for a new offer.")
    return _activate(a, account, "operator")


@transaction.atomic
def decline(*, account, agreement_id, reason, family_group=None) -> OperatingAgreement:
    a = _load(agreement_id, family_group)
    if not may_answer(account, a.business):
        raise PermissionDeniedError("Not found.")
    if a.status != S.OFFERED:
        raise ValidationPlatformError("This is no longer waiting for an answer.")
    reason = _text(reason)
    if not reason:
        raise ValidationPlatformError("Say why.")
    a.status, a.answered_by, a.answered_at = S.DECLINED, account, timezone.now()
    _hist(a, "operator", "declined", reason)
    a.save()
    svc._event(a.property, account, "operator_declined", public_name(a.business), unnamed=True)
    _tell_owner_side(a, lambda n: f"{n} turned down running {a.property.name}: {reason}", exclude=account)
    return a


@transaction.atomic
def withdraw(*, account, agreement_id, family_group=None) -> OperatingAgreement:
    a = _load(agreement_id, family_group)
    if not owner_side(account, a.property):
        raise PermissionDeniedError("Not found.")
    if a.status != S.OFFERED:
        raise ValidationPlatformError("Only an offer that has not been answered can be withdrawn.")
    svc._not_frozen(a.property, "share")
    a.status = S.WITHDRAWN
    _hist(a, "owner", "withdrawn")
    a.save()
    svc._event(a.property, account, "operator_withdrawn", public_name(a.business))
    _tell_business(a, f"The offer to run {a.property.name} was withdrawn", exclude=account)
    return a


def _end_tenancy(a, reason, ended_on, account=None):
    t = a.tenancy
    if t is None or t.status not in (Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE):
        return
    if t.starts_on <= _today():
        svc.generate_charges(t, ended_on)
    t.status, t.move_out_note, t.deposit_returned, t.ends_on = Tenancy.Status.ENDED, reason[:2000], Decimal("0.00"), ended_on
    svc._hist(t, account, "ended", "operating agreement ended")
    t.save()


def _finish(a, account, side, reason, ended_on, action="ended") -> OperatingAgreement:
    a.status, a.ended_by, a.end_reason, a.ends_on = S.ENDED, account, reason, ended_on
    _hist(a, side, action, reason)
    a.save()
    _end_tenancy(a, reason, ended_on, account)
    return a


def _frozen(prop) -> bool:
    from apps.departments.places import handover

    return bool(handover.blocks("property", prop, "share"))


@transaction.atomic
def end(*, account, agreement_id, reason, ended_on=None, family_group=None) -> OperatingAgreement:
    a = _load(agreement_id, family_group)
    who = party(account, a)
    if not who:
        raise PermissionDeniedError("Not found.")
    if a.status != S.ACTIVE:
        raise ValidationPlatformError("Only an agreement that is running can be ended.")
    reason = _text(reason)
    if not reason:
        raise ValidationPlatformError("Say why it ends.")
    by_owner = who in ("owner", "both") and not _frozen(a.property)
    if not by_owner and not may_answer(account, a.business):
        svc._not_frozen(a.property, "share")  # says why the owner's side can't now
        raise PermissionDeniedError("Not found.")
    day = svc._date(ended_on, "end date", required=False) or _today()
    if a.starts_on > _today():  # accepted, but it never began: it ends on the day it would have started
        day = a.starts_on
    elif day > _today() or day < a.starts_on:
        raise ValidationPlatformError("Give a date from the start until today.")
    _finish(a, account, "owner" if by_owner else "operator", reason, day)
    svc._event(a.property, account, "operator_ended", f"{public_name(a.business)}: {reason}", unnamed=not by_owner)
    _bs()._event(a.business, None if by_owner and not same_person(account, a.business) else account, "operating_ended", f"No longer runs {_place_name(a.property)}")
    if by_owner:
        _tell_business(a, f"Your business no longer runs {a.property.name}: {reason}", exclude=account)
    else:
        _tell_owner_side(a, lambda n: f"{n} no longer runs {a.property.name}: {reason}", exclude=account)
    return a


@transaction.atomic
def change(*, account, agreement_id, family_group=None, repair_limit=_KEEP, notes=_KEEP, ends_on=_KEEP) -> OperatingAgreement:
    a = _load(agreement_id, family_group)
    if not owner_side(account, a.property):
        raise PermissionDeniedError("Not found.")
    if a.status != S.ACTIVE:
        raise ValidationPlatformError("Only an agreement that is running can be changed.")
    svc._not_frozen(a.property, "share")
    cur, said = a.property.currency, []
    if repair_limit is not _KEEP:
        new = svc._money(repair_limit, "repair limit", allow_zero=True)
        said.append(f"repair limit {money_text(cur, a.repair_limit)} -> {money_text(cur, new)}")
        a.repair_limit = new
    if notes is not _KEEP:
        a.notes = _text(notes)
        said.append("notes changed")
    if ends_on is not _KEEP:
        end_day = svc._date(ends_on, "end date", required=False)
        if end_day and (end_day < _today() or end_day < a.starts_on):
            raise ValidationPlatformError("The end date can't be in the past or before the start.")
        a.ends_on = end_day
        if a.tenancy_id and a.tenancy.status in (Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE):
            a.tenancy.ends_on = end_day if end_day and end_day > a.tenancy.starts_on else None
            a.tenancy.save(update_fields=["ends_on", "updated_at"])
        said.append(f"ends {end_day or 'never'}")
    if not said:
        raise ValidationPlatformError("Nothing to change.")
    _hist(a, "owner", "changed", "; ".join(said))
    a.save()
    svc._event(a.property, account, "operator_changed", f"{public_name(a.business)}: {'; '.join(said)}")
    _tell_business(a, f"The terms for running {a.property.name} changed: {'; '.join(said)}", exclude=account)
    return a


# --- the daily check -----------------------------------------------------------------------------------------------------


def end_expired(today=None) -> int:
    """Agreements past their end date end, with their lease. Offers that ran out lapse. One for the same owner whose owners now differ
    keeps running, and both sides are told once to agree a lease or management."""
    today = today or _today()
    n = 0
    for a in OperatingAgreement.objects.filter(status=S.ACTIVE, ends_on__lt=today).select_related("property", "business", "component", "tenancy"):
        with transaction.atomic():
            _finish(a, None, "owner", "The end date came.", a.ends_on, action="ended_by_date")
            svc._event(a.property, None, "operator_ended", f"{public_name(a.business)}: the end date came")
            _tell_business(a, f"Your business no longer runs {a.property.name}: the end date came")
            _tell_owner_side(a, lambda x, a=a: f"{x} no longer runs {a.property.name}: the end date came")
            n += 1
    for a in OperatingAgreement.objects.filter(status=S.OFFERED, ends_on__lt=today):
        a.status = S.WITHDRAWN
        _hist(a, "owner", "lapsed", "The end date came.")
        a.save()
        n += 1
    return n + told_owned_changes()


def told_owned_changes() -> int:
    told = 0
    for a in OperatingAgreement.objects.filter(status=S.ACTIVE, kind=K.OWNED).select_related("property", "business"):
        if same_owner(a.property, a.business) or any(h["action"] == "owners_differ" for h in a.history):
            continue
        _hist(a, "owner", "owners_differ", "They no longer have the same owner.")
        a.save(update_fields=["history", "updated_at"])
        title = f"{a.property.name} and the business that runs it no longer have the same owner. Agree a lease or management."
        _tell_business(a, title)
        _tell_owner_side(a, lambda _n, t=title: t)
        told += 1
    return told


def new_owner(prop) -> None:
    """The property changed hands. What was only offered falls away; what runs goes on, and the new owner hears of it."""
    rows = OperatingAgreement.objects.filter(property=prop, status__in=LIVE).select_related("property", "business")
    for a in rows:
        if a.status == S.OFFERED:
            a.status = S.WITHDRAWN
            _hist(a, "owner", "withdrawn", "The property has a new owner.")
            a.save()
            _tell_business(a, f"The offer to run {prop.name} was withdrawn")
        else:
            _tell_owner_side(a, lambda n: f"{n} runs {prop.name}, or part of it. Look at the agreement: you can keep or end it")


# --- looking ---------------------------------------------------------------------------------------------------------------


def listed_for(account, prop) -> list:
    """What this person may see of the property's agreements: all of them for the owner's side; their own business's for operators."""
    rows = OperatingAgreement.objects.filter(property=prop).select_related("business", "component", "tenancy", "property")
    if owner_side(account, prop):
        return list(rows)
    return [a for a in rows if runs(account, a.business) or may_answer(account, a.business)]


def operated_for(account, family_group, business_id=None) -> list:
    """The agreements of the businesses this person manages, for the business page."""
    from apps.departments.businesses.models import Business

    bs = _bs()
    if business_id:
        biz = Business.objects.filter(id=business_id, family_group=family_group).first() if svc._uuid(business_id) else None
        if biz is None or "manage" not in bs.actions_for(account, biz):
            raise PermissionDeniedError("Business not found.")
        mine = [biz]
    else:
        mine = [b for b, acts in bs.visible_businesses(account=account, family_group=family_group) if "manage" in acts and not b.is_archived]
    return list(OperatingAgreement.objects.filter(business__in=mine, property__is_archived=False, property__family_group=family_group)
                .select_related("business", "component", "tenancy", "property"))
