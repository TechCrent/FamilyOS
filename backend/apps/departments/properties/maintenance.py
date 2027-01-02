"""Repairs from report to done, schedules, and what runs every day."""

from __future__ import annotations

import datetime

from apps.departments.businesses import reviewing
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text
from apps.platform.identity.models import UserAccount
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from . import privacy as pv
from .models import MaintenanceRequest, MaintenanceSchedule, Property, Tenancy
from .access import M, SPLIT_WINDOW_DAYS, _date, _event, _hist, _money, _notify, _owners, _with_action, actions_for, actions_on, decides_alone, is_caretaker, require
from .records import remind_insurance
from .registration import _component
from .tenancy import _add_months, generate_charges


# --- maintenance (§8) ------------------------------------------------------------------------------


def _mref(prop) -> str:
    last = prop.maintenance.order_by("-reference").values_list("reference", flat=True).first()
    return f"MR-{int(last.split('-')[1]) + 1 if last else 1:04d}"


def report_maintenance(*, account, prop, category, description, priority="normal", component_id=None, estimated_cost=None,
                       schedule=None) -> MaintenanceRequest:
    """Anyone who can see the property may report a problem."""
    acts = actions_on(account, prop, component_id)
    if "basic" not in acts:
        raise PermissionDeniedError("Property not found.")
    only_parts = "parts" in acts and "view" not in acts
    if only_parts and component_id and "view" not in actions_on(account, prop, component_id):
        raise PermissionDeniedError("Property not found.")  # a part they were not given
    if pv.is_private(prop) and only_parts and not component_id:
        from . import operating

        if not operating.operates_whole(account, prop):
            raise PermissionDeniedError("Choose the part of the property it is in.")
    if category not in MaintenanceRequest.Category.values or priority not in MaintenanceRequest.Priority.values:
        raise ValidationPlatformError("Choose the category and priority.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe the problem.")
    with transaction.atomic():
        r = MaintenanceRequest.objects.create(property=prop, component=_component(prop, component_id), reference=_mref(prop),
                                              category=category, description=description.strip(), priority=priority, reported_by=account,
                                              currency=prop.currency, schedule=schedule,
                                              estimated_cost=_money(estimated_cost, "estimate") if estimated_cost not in (None, "") else None)
        _hist(r, account, "reported")
        r.save(update_fields=["history"])
    _event(prop, account, "maintenance_reported", f"{r.reference} {r.get_category_display()}", audit=False)
    _notify([a for a in _with_action(prop, "maintenance", r.component_id) if a.id != account.id], prop,
            f"Maintenance reported on {prop.name}: {r.get_category_display()}", obj=prop,
            priority="high" if priority in ("emergency", "urgent") else "normal")
    return r


def report_maintenance_for_household(*, reporter, passed_on_by, prop, category, description, priority="normal", component=None) -> MaintenanceRequest:
    """A repair passed on from a household. The caller has already checked the household's live link to this property, so
    the reporter and whoever passed it on need no access to the property itself. The reporter stays the reporter."""
    if category not in MaintenanceRequest.Category.values or priority not in MaintenanceRequest.Priority.values:
        raise ValidationPlatformError("Choose the category and priority.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe the problem.")
    with transaction.atomic():
        r = MaintenanceRequest.objects.create(property=prop, component=component, reference=_mref(prop), category=category, description=description.strip(),
                                              priority=priority, reported_by=reporter, currency=prop.currency)
        _hist(r, passed_on_by or reporter, "reported", "passed on from a household")
        r.save(update_fields=["history"])
    _event(prop, passed_on_by or reporter, "maintenance_reported", f"{r.reference} {r.get_category_display()}", audit=False)
    _notify([a for a in _with_action(prop, "maintenance", getattr(component, "id", None)) if a.id != reporter.id], prop,
            f"Maintenance reported on {prop.name}: {r.get_category_display()}", obj=prop,
            priority="high" if priority in ("emergency", "urgent") else "normal")
    return r


def reporter_not_fixed(*, account, request: MaintenanceRequest, note: str) -> MaintenanceRequest:
    """The person who reported a repair says it isn't fixed: it goes back to in progress and its maintenance people are told."""
    return progress_maintenance(account=account, request=request, action="not_fixed", note=note)


def plan_maintenance(*, account, request: MaintenanceRequest, estimated_cost, manager=None, contractor_name="", contractor_account=None):
    """A manager prices the work and sends it for approval."""
    prop = request.property
    require(account, prop, "maintenance", request.component_id)
    if request.status not in (M.REPORTED, M.AWAITING_APPROVAL, M.REJECTED):
        raise ValidationPlatformError("This request is past planning.")
    request.estimated_cost = _money(estimated_cost, "estimate", allow_zero=True)
    request.manager = manager or request.manager or account
    request.contractor_name = contractor_name or request.contractor_name
    if contractor_account is not None:
        request.contractor_account = contractor_account
    request.status = M.AWAITING_APPROVAL
    _hist(request, account, "planned", f"estimate {money_text(request.currency, request.estimated_cost)}")
    request.save()
    needs_owner = _needs_owner(request, request.estimated_cost)
    approvers = _owners(prop) if needs_owner else _with_action(prop, "maintenance", request.component_id)
    _notify([a for a in approvers if a.id != account.id], prop, f"Maintenance {request.reference} on {prop.name} awaiting approval", obj=prop)
    return request


def _window_total(request, cost) -> Decimal:
    """Same property and category over the last 30 days, approved at
    manager level: catches one job split into small ones (§8.4)."""
    since = timezone.now() - datetime.timedelta(days=SPLIT_WINDOW_DAYS)
    others = request.property.maintenance.filter(category=request.category, created_at__gte=since, approval_level="manager",
                                                 status__in=[M.APPROVED, M.IN_PROGRESS, M.COMPLETED, M.VERIFIED]).exclude(id=request.id)
    return (others.aggregate(s=Sum("approved_cost"))["s"] or Decimal(0)) + cost


def _needs_owner(request, cost) -> bool:
    limit = request.property.maintenance_limit
    return cost > limit or _window_total(request, cost) > limit


def within_approval(account, request, cost, acts) -> bool:
    """Would the cost be inside this person's limit? The same rule approve_maintenance enforces."""
    if "owner" in acts or is_caretaker(account, request.property):
        return True
    operator = _operator_agreement(account, request, acts)
    if operator is not None:
        from . import operating

        return operating.fits(request, cost, operator)
    return not _needs_owner(request, cost)


def _operator_agreement(account, request, acts):
    """The agreement someone approves under when that is all they hold for this repair: no owner's authority, not a caretaker, and no
    maintenance right over the whole property of their own. Then the agreement's repair limit counts, not the property's."""
    from . import operating

    if "owner" in acts or is_caretaker(account, request.property) or "maintenance" in actions_for(account, request.property):
        return None
    return operating.agreement_for(account, request.property, request.component_id)


def _held(request) -> None:
    """Approvals for one property take turns, so two at once can't both fit under the same limit. Reads the repair again."""
    Property.objects.select_for_update().get(pk=request.property_id)
    request.refresh_from_db(from_queryset=MaintenanceRequest.objects.select_for_update())


@transaction.atomic
def approve_maintenance(*, account, request: MaintenanceRequest, approve=True, approved_cost=None, note="") -> MaintenanceRequest:
    _held(request)
    prop = request.property
    acts = require(account, prop, "basic", request.component_id)
    if request.status != M.AWAITING_APPROVAL:
        raise ValidationPlatformError("This request isn't waiting for approval." if request.status == M.REPORTED
                                      else "Already decided.")
    if request.contractor_account_id and reviewing.is_party(account, accounts=[request.contractor_account]):
        raise PermissionDeniedError("A contractor can't approve their own work.")
    # A second person approves the cost, the owner's authority included. The one
    # exception is someone who owns the property outright: it's their own money and there may be nobody else.
    own_property = decides_alone(account, prop)
    own_item = reviewing.is_party(account, accounts=[request.reported_by, request.manager])
    if own_item and not own_property:
        raise PermissionDeniedError("Someone other than the requester or the manager pricing it must approve it.")
    alone_note = f" ({own_property})" if own_property and own_item else ""
    if not approve:
        if not (({"maintenance", "owner"} & acts) or _operator_agreement(account, request, acts)) or not (note or "").strip():
            raise ValidationPlatformError("Give the reason for rejecting.")
        request.status = M.REJECTED
        _hist(request, account, "rejected", (note or "") + alone_note)
        request.save()
        _notify([request.reported_by, request.manager], prop, f"Maintenance {request.reference} rejected", obj=prop)
        return request
    cost = _money(approved_cost if approved_cost not in (None, "") else request.estimated_cost, "approved cost", allow_zero=True)
    operator = _operator_agreement(account, request, acts)
    if operator is not None:  # all they hold here is a business's agreement: its own repair limit counts, not the property's
        from . import operating

        if not operating.fits(request, cost, operator):
            raise PermissionDeniedError(operating.over_limit_sentence(request, cost, operator))
        level = "operator"
    elif _needs_owner(request, cost):
        if "owner" not in acts and not is_caretaker(account, prop):
            combined = _window_total(request, cost)
            why = (f"over the manager limit of {money_text(prop.currency, prop.maintenance_limit)}" if cost > prop.maintenance_limit
                   else f"with similar work in the last {SPLIT_WINDOW_DAYS} days it totals {money_text(prop.currency, combined)}, over the manager limit")
            raise PermissionDeniedError(f"This is {why}; it needs the owner's authority.")
        level = "owner" if "owner" in acts else "caretaker"
    else:
        if not ({"maintenance", "owner"} & acts):
            raise PermissionDeniedError("Only maintenance managers or the owner's authority approve work.")
        level = "owner" if "owner" in acts else "manager"
    request.status, request.approved_cost, request.approved_by, request.approval_level = M.APPROVED, cost, account, level
    _hist(request, account, "approved", f"{money_text(request.currency, cost)} ({level}){alone_note}")
    request.save()
    _make_task(account, request)
    _notify([request.reported_by, request.manager], prop, f"Maintenance {request.reference} approved", obj=prop)
    _notify([request.contractor_account], prop, f"New job for you: {request.reference} {request.get_category_display()} at {prop.name}",
            obj=request)
    return request


def _make_task(account, request):
    who = request.contractor_account or request.manager
    if who is None or request.task_id:
        return
    from apps.departments.tasks.models import TaskCategory
    from apps.departments.tasks.services import create_task

    # Filed under Maintenance, so the Tasks filter finds it.
    category = TaskCategory.objects.filter(family_group=None, code="maintenance").first()
    task = create_task(account=account, family_group=request.property.family_group, category_id=category.id if category else None,
                       title=f"{request.reference} {request.get_category_display()} at {request.property.name}"[:255],
                       description=request.description, assignee=who, priority="high" if request.priority in ("emergency", "urgent") else "normal",
                       originating_department="D05", source_object_type="MaintenanceRequest", source_object_id=str(request.id))
    request.task_id = task.id
    request.save(update_fields=["task_id", "updated_at"])


@transaction.atomic
def emergency_start(*, account, request: MaintenanceRequest, reason: str, cost_limit) -> MaintenanceRequest:
    """§8.4: emergency repairs go ahead now and are reviewed afterwards."""
    _held(request)
    prop = request.property
    require(account, prop, "maintenance", request.component_id)
    if request.priority != MaintenanceRequest.Priority.EMERGENCY:
        raise ValidationPlatformError("Only emergency-priority work can skip approval.")
    if request.status not in (M.REPORTED, M.AWAITING_APPROVAL):
        raise ValidationPlatformError("This request is past approval.")
    reason = str(reason or "")
    if not reason.strip():
        raise ValidationPlatformError("Say why it can't wait.")
    cap = _money(cost_limit, "spending cap", allow_zero=True)
    operator = _operator_agreement(account, request, actions_for(account, prop))
    if operator is not None:  # a business that runs the part has its own limit, in an emergency too
        from . import operating

        if not operating.fits(request, cap, operator):
            raise PermissionDeniedError(operating.over_limit_sentence(request, cap, operator))
    request.status, request.approved_by, request.approval_level = M.APPROVED, account, "emergency"
    request.approved_cost = cap
    request.manager = request.manager or account
    _hist(request, account, "emergency_start", reason)
    request.save()
    _make_task(account, request)
    _notify([a for a in _owners(prop) if a.id != account.id], prop, f"Emergency repair started on {prop.name}, please review",
            obj=prop, priority="high")
    return request


def review_emergency(*, account, request: MaintenanceRequest, note: str) -> MaintenanceRequest:
    require(account, request.property, "owner")
    if request.approval_level != "emergency" or request.emergency_reviewed_by_id:
        raise ValidationPlatformError("Nothing to review.")
    if request.approved_by_id == account.id:
        raise PermissionDeniedError("Someone other than the person who started it reviews it.")
    if not (note or "").strip():
        raise ValidationPlatformError("Record the review's conclusion.")
    request.emergency_reviewed_by, request.emergency_review_note = account, note.strip()
    _hist(request, account, "emergency_reviewed", note)
    request.save()
    return request


def _cost_when_done(request, actual_cost):
    """What it cost. Once that is in Finance (or waiting there) it stays, so the repair and the books always agree."""
    from apps.departments.finance.area_money_records import _live

    if not (request.finance_transaction_id and _live([request.finance_transaction_id], waiting=True)):
        return _money(actual_cost, "actual cost", allow_zero=True)
    if actual_cost in (None, "") or _money(actual_cost, "actual cost", allow_zero=True) == request.actual_cost:
        return request.actual_cost
    raise ValidationPlatformError("The cost of this repair is already in Finance, so it can't change here. Leave the cost as it was, "
                                  "and report a new repair for anything extra.")


def _tell_reporter(request, prop, account, action) -> None:
    """Whoever reported a repair hears how it ended. Someone who reported it in their household is told there, once, as they may not be
    able to open the property."""
    if action not in ("complete", "verify", "cancel"):
        return
    from apps.departments.households.models import HouseholdRequest
    from apps.departments.households.repairs import maintenance_closed

    maintenance_closed(request)
    if action == "cancel" or request.reported_by is None or request.reported_by_id == account.id \
            or HouseholdRequest.objects.filter(property_request_id=request.id).exists():
        return
    told = (f"Your repair report {request.reference} at {prop.name} is done. If it isn't fixed, say so."
            if action == "complete" else f"Your repair report {request.reference} at {prop.name} was checked and closed.")
    _notify([request.reported_by], prop, told, obj=prop)


def progress_maintenance(*, account, request: MaintenanceRequest, action: str, actual_cost=None, note="") -> MaintenanceRequest:
    prop = request.property
    acts = actions_on(account, prop, request.component_id)
    is_contractor = request.contractor_account_id == account.id
    if action == "start":
        if request.status != M.APPROVED or not ({"maintenance", "owner"} & acts or is_contractor):
            raise ValidationPlatformError("Only approved work can start, by its manager or contractor.")
        request.status = M.IN_PROGRESS
    elif action == "complete":
        if request.status not in (M.APPROVED, M.IN_PROGRESS) or not ({"maintenance", "owner"} & acts or is_contractor):
            raise ValidationPlatformError("Only work under way can be completed, by its manager or contractor.")
        if not (note or "").strip():
            raise ValidationPlatformError("Describe what was done.")
        request.actual_cost = _cost_when_done(request, actual_cost)
        request.completion_note, request.status = note.strip(), M.COMPLETED
    elif action == "verify":
        if request.status != M.COMPLETED:
            raise ValidationPlatformError("Only completed work can be verified.")
        if not ({"maintenance", "owner"} & acts):
            raise PermissionDeniedError("Only maintenance managers or the owner's authority verify work.")
        last_completer = next((h["by"] for h in reversed(request.history) if h["action"] == "complete"), None)
        completer = UserAccount.objects.filter(username=last_completer).first() if last_completer else None
        own_work = is_contractor or reviewing.is_party(account, accounts=[request.contractor_account, completer])
        alone = decides_alone(account, prop)
        if own_work and not alone:
            raise PermissionDeniedError("Someone other than the contractor or the person who marked it complete verifies it.")
        if own_work:
            note = f"{(note or '').strip()} ({alone})".strip()
        over = request.approved_cost is not None and request.actual_cost is not None and request.actual_cost > request.approved_cost * Decimal("1.10")
        if over and "owner" not in acts and not is_caretaker(account, prop):
            raise PermissionDeniedError("It cost more than 10% over what was approved, so the owner's authority must verify it.")
        request.status, request.verified_by = M.VERIFIED, account
    elif action == "not_fixed":
        if request.status not in (M.COMPLETED, M.VERIFIED) or not reviewing.is_party(account, accounts=[request.reported_by]):
            raise ValidationPlatformError("Only the person who reported it can say it isn't fixed, once it is marked done.")
        if not (note or "").strip():
            raise ValidationPlatformError("Say what is still wrong.")
        request.status, request.verified_by = M.IN_PROGRESS, None
    elif action == "cancel":
        if request.status in (M.COMPLETED, M.VERIFIED, M.CANCELLED) or not ({"maintenance", "owner"} & acts or request.reported_by_id == account.id):
            raise ValidationPlatformError("This can't be cancelled.")
        if not (note or "").strip():
            raise ValidationPlatformError("Give a reason.")
        request.status = M.CANCELLED
    else:
        raise ValidationPlatformError("Unknown action.")
    _hist(request, account, action, note)
    over_cap = (action == "complete" and request.approval_level == "emergency" and request.approved_cost is not None
                and request.actual_cost is not None and request.actual_cost > request.approved_cost)
    if over_cap:  # flagged when it's completed, not only at verify
        _hist(request, account, "over_cap",
              f"Cost {money_text(prop.currency, request.actual_cost)}, over the emergency cap of {money_text(prop.currency, request.approved_cost)}")
    request.save()
    if over_cap:
        _notify(_owners(prop), prop, f"Emergency repair {request.reference} went over its cap", obj=request, priority="high")
    _tell_reporter(request, prop, account, action)
    if action == "not_fixed":
        _notify([x for x in [request.manager, request.contractor_account, *_with_action(prop, "maintenance", request.component_id)] if x is not None and x.id != account.id], prop,
                f"{request.reference} at {prop.name} was reported as not fixed.", obj=prop, priority="high")
    if action == "verify" and request.schedule_id:
        s = request.schedule
        s.last_done = timezone.localdate()
        s.next_due = _add_months(s.last_done, s.every_months, s.last_done.day)
        s.overdue_notified_on = None
        s.save()
    _event(prop, account, f"maintenance_{action}", request.reference, audit=action in ("verify", "cancel", "not_fixed"))
    return request


def add_schedule(*, account, prop, name, category, every_months, next_due, responsible=None, component_id=None) -> MaintenanceSchedule:
    require(account, prop, "maintenance", component_id)
    if category not in MaintenanceRequest.Category.values or not (name or "").strip():
        raise ValidationPlatformError("Name it and choose the category.")
    try:
        every = int(every_months)
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("How many months between visits?") from exc
    if not (1 <= every <= 120):
        raise ValidationPlatformError("Between 1 and 120 months.")
    if responsible is not None and not ({"maintenance", "owner"} & actions_on(responsible, prop, component_id)):
        raise ValidationPlatformError("The responsible person needs maintenance access to this property.")
    return MaintenanceSchedule.objects.create(property=prop, component=_component(prop, component_id), name=name.strip(), category=category,
                                              every_months=every, next_due=_date(next_due, "first due date"),
                                              responsible=responsible or account, created_by=account)


def property_daily(today=None) -> dict:
    """Rent charges up to today; overdue preventive maintenance raises a
    request once and tells the responsible person and the owners."""
    today = today or timezone.localdate()
    charges = sum(generate_charges(t, today) for t in Tenancy.objects.filter(status__in=["active", "notice"]))
    overdue = 0
    for s in MaintenanceSchedule.objects.filter(active=True, next_due__lt=today, overdue_notified_on__isnull=True).select_related("property"):
        prop = s.property
        open_req = s.requests.exclude(status__in=[M.VERIFIED, M.CANCELLED, M.REJECTED]).exists()
        if not open_req and s.responsible:
            report_maintenance(account=s.responsible, prop=prop, category=s.category, description=f"Preventive: {s.name} (due {s.next_due})",
                               component_id=s.component_id, schedule=s)
        _notify([s.responsible, *_owners(prop)], prop, f"Overdue preventive maintenance on {prop.name}: {s.name}", priority="high")
        s.overdue_notified_on = today
        s.save(update_fields=["overdue_notified_on", "updated_at"])
        overdue += 1
    reminded = remind_insurance(today)
    from . import operating

    ended = operating.end_expired(today)
    return {"charges": charges, "overdue_schedules": overdue, "insurance_reminders": reminded, "operating_ended": ended}
