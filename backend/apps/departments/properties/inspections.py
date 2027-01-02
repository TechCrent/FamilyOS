"""Inspections and contractors."""

from __future__ import annotations

from apps.departments.businesses import reviewing
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import UserAccount
from django.db.models import Q

from .models import Contractor, ContractorEngagement, Inspection
from .access import _date, _event, _hist, _ops, _uuid, actions_on, visible_properties
from .registration import _component, _not_frozen


# --- inspections (§10) -------------------------------------------------------------------------


def schedule_inspection(*, account, prop, purpose, timing="one_off", scheduled_on=None, component_id=None,
                        contractor_id=None) -> Inspection:
    _ops(account, prop, "inspections", part=component_id)
    if timing not in Inspection.Timing.values:
        raise ValidationPlatformError("An inspection is scheduled or one-off.")
    if not (purpose or "").strip():
        raise ValidationPlatformError("Say what the inspection is for.")
    when = _date(scheduled_on, "inspection date", required=timing == Inspection.Timing.SCHEDULED)
    contractor = None
    if contractor_id:
        contractor = Contractor.objects.filter(id=contractor_id, family_group=prop.family_group).first() if _uuid(contractor_id) else None
        if contractor is None:
            raise ValidationPlatformError("That contractor isn't in this family's register.")
    row = Inspection.objects.create(
        property=prop, component=_component(prop, component_id), timing=timing, purpose=purpose.strip(),
        scheduled_on=when, contractor=contractor, created_by=account, status=Inspection.Status.SCHEDULED,
    )
    _hist(row, account, "scheduled", purpose.strip())
    row.save(update_fields=["history"])
    _event(prop, account, "inspection_scheduled", row.purpose)
    return row


def progress_inspection(*, account, inspection: Inspection, action: str, findings="") -> Inspection:
    prop = inspection.property
    acts = actions_on(account, prop, inspection.component_id)
    if "basic" not in acts:
        raise PermissionDeniedError("Property not found.")
    subject = bool(inspection.contractor_id and inspection.contractor.account_id
                   and reviewing.is_party(account, accounts=[inspection.contractor.account]))
    if action == "complete" and subject:
        raise PermissionDeniedError("The contractor this inspection is about can't complete it.")
    if "owner" not in acts and "inspections" not in acts:
        raise PermissionDeniedError("You don't have access to do this on this property.")
    _not_frozen(prop, "record")
    S = Inspection.Status
    if action == "start":
        if inspection.status != S.SCHEDULED:
            raise ValidationPlatformError("Only a scheduled inspection can start.")
        inspection.status = S.IN_PROGRESS
    elif action == "complete":
        if inspection.status != S.IN_PROGRESS:
            raise ValidationPlatformError("Start the inspection before recording it as complete.")
        text = (findings or inspection.findings or "").strip()
        if not text:
            raise ValidationPlatformError("Record what you found.")
        inspection.findings = text
        inspection.status = S.COMPLETED
        inspection.completed_by = account
    elif action == "cancel":
        if inspection.status not in (S.SCHEDULED, S.IN_PROGRESS):
            raise ValidationPlatformError("This inspection is already finished.")
        if not (findings or "").strip():
            raise ValidationPlatformError("Say why it's cancelled.")
        inspection.status = S.CANCELLED
    else:
        raise ValidationPlatformError("Unknown action.")
    _hist(inspection, account, action, findings or "")
    inspection.save()
    _event(prop, account, f"inspection_{action}", inspection.purpose, audit=action == "complete")
    return inspection


# --- contractors (§9) --------------------------------------------------------------------------


def _manages_work(account, family_group) -> bool:
    for _prop, acts in visible_properties(account=account, family_group=family_group):
        if {"owner", "maintenance", "inspections"} & acts:
            return True
    return False


def register_contractor(*, account, family_group, name, trade, contact_reference="", username="") -> Contractor:
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    if not _manages_work(account, family_group):
        raise PermissionDeniedError("You don't have access to keep the contractor register.")
    if not (name or "").strip() or not (trade or "").strip():
        raise ValidationPlatformError("Give the contractor's name and trade.")
    linked = None
    if username:
        from apps.platform.identity.models import UserAccount

        linked = UserAccount.objects.filter(username=username).first()
        if linked is None or not has_active_membership(person=linked.person, family_group=family_group):
            raise ValidationPlatformError("That user isn't an active member of this family.")
    return Contractor.objects.create(
        family_group=family_group, name=name.strip(), trade=trade.strip(),
        contact_reference=(contact_reference or "").strip()[:64], account=linked, created_by=account,
    )


def set_contractor_status(*, account, contractor: Contractor, status: str) -> Contractor:
    if not _manages_work(account, contractor.family_group):
        raise PermissionDeniedError("You don't have access to keep the contractor register.")
    if status not in Contractor.Status.values:
        raise ValidationPlatformError("Active, suspended or retired.")
    if contractor.account_id and reviewing.is_party(account, accounts=[contractor.account]):
        raise PermissionDeniedError("A contractor can't change their own standing.")
    contractor.status = status
    contractor.save(update_fields=["status", "updated_at"])
    return contractor


def visible_contractors(*, account, family_group):
    """Contractors engaged on a property this person can see, plus ones they registered."""
    visible_ids = [p.id for p, acts in visible_properties(account=account, family_group=family_group) if "view" in acts]
    return Contractor.objects.filter(family_group=family_group).filter(
        Q(engagements__property_id__in=visible_ids) | Q(created_by=account)
    ).distinct().select_related("account")


def engage_contractor(*, account, prop, contractor_id, scope, starts_on, ends_on=None) -> ContractorEngagement:
    _ops(account, prop, "maintenance", "inspections")
    contractor = Contractor.objects.filter(id=contractor_id, family_group=prop.family_group).first() if _uuid(contractor_id) else None
    if contractor is None:
        raise ValidationPlatformError("That contractor isn't in this family's register.")
    if contractor.status != Contractor.Status.ACTIVE:
        raise ValidationPlatformError("Only an active contractor can be engaged.")
    if not (scope or "").strip():
        raise ValidationPlatformError("Say what they're engaged to do.")
    start = _date(starts_on, "start date")
    end = _date(ends_on, "end date", required=False)
    if end and end < start:
        raise ValidationPlatformError("The engagement can't end before it starts.")
    row = ContractorEngagement.objects.create(
        property=prop, contractor=contractor, scope=scope.strip(), starts_on=start, ends_on=end, created_by=account,
    )
    _event(prop, account, "contractor_engaged", f"{contractor.name}: {scope.strip()[:200]}")
    return row
