"""A household repair, from the report to "fixed" or "not fixed".

Who hears about a new report: people with the repairs power, else the household's coordinators, else the household's
administrators and the console. When the repair is passed on to the property's maintenance, the property record holds
it; this module only reads its progress (it is never copied), keeps the person who reported it, tells them when it is
done and lets them say it was not."""

from __future__ import annotations

from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import HouseholdEvent, HouseholdRequest

DONE = ("completed", "verified")


def _live(household, accounts) -> list:
    fg = household.family_group
    return [a for a in accounts if has_active_membership(person=a.person, family_group=fg)]


def audience(household, reporter) -> list:
    """The people to tell about a new report, in order of who should answer it."""
    from apps.surfaces.console import same_human

    from .handoff import organisers
    from .operations import _coordinators, _with_power

    for found in (_live(household, _with_power(household, "report_maintenance")), _live(household, _coordinators(household)),
                  organisers(household)):
        found = [a for a in found if not same_human(a, reporter)]
        if found:
            return found
    return []


def _property_repair(prop, *, reporter, passed_on_by, category, description, priority, component=None):
    """Open the property's maintenance request for this repair without opening the property to the person passing it on.
    The reporter stays the reporter."""
    from apps.departments.properties import services as ps

    made = getattr(ps, "report_maintenance_for_household", None)
    if made is not None:
        return made(reporter=reporter, passed_on_by=passed_on_by, prop=prop, category=category, description=description, priority=priority,
                    component=component)
    # Until properties offers that, do the same steps as report_maintenance, without its "can see the property" check.
    from django.db import transaction

    from apps.departments.properties.models import MaintenanceRequest

    if category not in MaintenanceRequest.Category.values:
        raise ValidationPlatformError("Choose the category.")
    with transaction.atomic():
        r = MaintenanceRequest.objects.create(property=prop, component=component, reference=ps._mref(prop), category=category, description=description.strip(),
                                              priority=priority, reported_by=reporter, currency=prop.currency)
        ps._hist(r, reporter, "reported", "passed on from a household")
        r.save(update_fields=["history"])
    ps._event(prop, reporter, "maintenance_reported", f"{r.reference} {r.get_category_display()}", audit=False)
    ps._notify([a for a in ps._with_action(prop, "maintenance") if a.id != reporter.id], prop,
               f"Maintenance reported on {prop.name}: {r.get_category_display()}", obj=prop,
               priority="high" if priority in ("emergency", "urgent") else "normal")
    return r


def pass_on(*, account, household, request: HouseholdRequest, category="general") -> HouseholdRequest:
    link = household.properties.filter(ended_on__isnull=True).order_by("-is_primary").select_related("property").first()
    if link is None:
        raise ValidationPlatformError("Link the household to its property first.")
    reporter = request.reported_by or account
    pr = _property_repair(
        link.property, reporter=reporter, passed_on_by=account, category=category,
        description=f"From household {household.name}: {request.description}" + (f" ({request.location})" if request.location else ""),
        priority={"emergency": "emergency", "urgent": "urgent", "low": "low"}.get(request.urgency, "normal"), component=link.component)
    request.property_request_id, request.status = pr.id, HouseholdRequest.Status.ESCALATED
    request.coordinator = request.coordinator or account
    request.save()
    return request


def maintenance_of(request: HouseholdRequest):
    if not request.property_request_id:
        return None
    from apps.departments.properties.models import MaintenanceRequest

    return MaintenanceRequest.objects.filter(id=request.property_request_id).first()


def _not_fixed_count(request) -> int:
    return HouseholdEvent.objects.filter(household_id=request.household_id, action="request_not_fixed",
                                         detail__request=str(request.id)).count()


def progress(request: HouseholdRequest) -> dict:
    """What the property record says about a passed-on repair (read, never copied): a label, and a state of
    "open", "done", "not_fixed" or "cancelled"."""
    pr = maintenance_of(request)
    if pr is None:
        return {"label": None, "state": None}
    state = "done" if pr.status in DONE else "cancelled" if pr.status in ("cancelled", "rejected") else "open"
    if state == "done":
        last = HouseholdEvent.objects.filter(household_id=request.household_id, action="request_not_fixed",
                                             detail__request=str(request.id)).order_by("-created_at").first()
        if last is not None and last.created_at >= pr.updated_at:
            state = "not_fixed"
    return {"label": pr.get_status_display(), "state": state}


def shown_status(request: HouseholdRequest) -> str:
    """The status to show: a passed-on repair follows the property record, so it doesn't stay "escalated" for ever."""
    p = progress(request)["state"]
    if request.status == HouseholdRequest.Status.ESCALATED and p in ("done",):
        return HouseholdRequest.Status.RESOLVED
    if request.status == HouseholdRequest.Status.ESCALATED and p == "cancelled":
        return HouseholdRequest.Status.CANCELLED
    return request.status


def can_say_not_fixed(request: HouseholdRequest, account) -> bool:
    from apps.surfaces.console import same_human

    return (progress(request)["state"] == "done" and request.reported_by_id is not None
            and same_human(request.reported_by, account))


def maintenance_closed(maintenance) -> int:
    """The property record of a repair finished (or was closed): tell whoever reported it, once for each time. Called by
    property maintenance when it completes or verifies a request, and by the daily job as a safety net."""
    from .operations import _notify_detail

    told = 0
    for req in HouseholdRequest.objects.filter(property_request_id=maintenance.id).select_related("household", "reported_by"):
        state = "done" if maintenance.status in DONE else "cancelled" if maintenance.status in ("cancelled", "rejected") else None
        if state is None or req.reported_by is None:
            continue
        key = f"{state}:{_not_fixed_count(req)}"
        if HouseholdEvent.objects.filter(household=req.household, action="request_reporter_told", detail__key=f"{req.id}:{key}").exists():
            continue
        HouseholdEvent.objects.create(household=req.household, actor=None, action="request_reporter_told", detail={"key": f"{req.id}:{key}"})
        if state == "done":
            title, body = f"Your repair report was dealt with: {req.location or req.description[:60]}", \
                "If it is not fixed, open it and say so."
        else:
            title, body = f"Your repair report was closed: {req.location or req.description[:60]}", "It was not carried out."
        _notify_detail([req.reported_by], req.household, title, body, source=req.household)
        told += 1
    return told


def say_not_fixed(*, account, household, request: HouseholdRequest, note="") -> HouseholdRequest:
    """The person who reported it says it is not fixed: the people looking after it, and the household coordinators, are told."""
    from .handoff import organisers
    from .operations import _notify_detail

    if not can_say_not_fixed(request, account):
        raise PermissionDeniedError("Only the person who reported it can say it is not fixed, and only after it was marked done.")
    pr = maintenance_of(request)
    note = (note or "").strip()
    from apps.departments.properties import services as ps

    reopen = getattr(ps, "reporter_not_fixed", None)
    people = list(organisers(household))
    if reopen is not None:
        reopen(account=account, request=pr, note=note)
    else:
        people += [a for a in ps._with_action(pr.property, "maintenance")]
    HouseholdEvent.objects.create(household=household, actor=account, action="request_not_fixed",
                                  detail={"request": str(request.id), "note": note[:500]})
    _notify_detail([a for a in people if a.id != account.id], household, f"Not fixed: {request.location or request.description[:60]}",
                   note or "The person who reported it says it is still not fixed.", source=household)
    return request


def repairs_daily() -> dict:
    """Safety net: tell reporters about passed-on repairs that finished or closed without the property side saying so."""
    told = 0
    for req in HouseholdRequest.objects.filter(status=HouseholdRequest.Status.ESCALATED, property_request_id__isnull=False):
        pr = maintenance_of(req)
        if pr is not None:
            told += maintenance_closed(pr)
    return {"repair_reporters_told": told}
