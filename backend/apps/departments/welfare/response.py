"""D15 Stage 2: assistance, emergencies and emergency contacts.

Assistance (§8-9):
  - anyone who can manage a case may request assistance on it; an approver
    who isn't the requester decides (rule 3, §9.1);
  - the emergency route lets the case owner or an officer approve at once on
    an emergency case, with a reason - and it must be reviewed afterwards by
    an approver who didn't use it (§9.2);
  - money is requested from a D07 fund and moves only through D07's
    maker-checker; the assistance shows "paid" only once D07 settles it
    (rules 4, 15). The payment description carries the case reference, never
    the welfare details;
  - goods and services go prepared -> dispatched -> delivered -> confirmed, and
    the approver isn't the one who confirms receipt (§8.2, §9.1).

Emergencies (§10-12, §21):
  - anyone in the family can report, with as little detail as they have;
  - the app always says to call emergency services first (§10.4);
  - designated responders (d15.emergency.respond) and welfare officers are
    alerted urgently (past quiet hours) with no details in the alert;
    unacknowledged alerts escalate to welfare administrators;
  - reporting, alerting, acknowledging and resolving are separate steps;
    resolving needs a written confirmation (rules 6, 7, 18);
  - who sees an incident: reporter, the people affected, responders and
    coordinator, emergency responders and welfare officers;
  - emergency contacts are each person's own; responders see a person's
    contacts only while an incident affecting them is open.
"""

from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.home import home_currency
from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    Assistance,
    CaseEvent,
    EmergencyContact,
    Incident,
    IncidentResponder,
    IncidentUpdate,
    WelfareCase,
)
from .services import PERM_ADMIN, PERM_APPROVE, PERM_OFFICER, Ctx, access

PERM_RESPOND = "d15.emergency.respond"
A = Assistance.Status
I = Incident.Status
OPEN_INCIDENT = {I.REPORTED, I.ACKNOWLEDGED, I.RESPONDING, I.STABILISED, I.RECOVERY}
CASE_OK_FOR_ASSISTANCE = {WelfareCase.Status.APPROVED, WelfareCase.Status.ASSISTANCE_IN_PROGRESS, WelfareCase.Status.AWAITING_FOLLOW_UP}
ESCALATE_AFTER = {"critical": 10, "high": 30, "elevated": 120, "normal": 24 * 60}
EXTERNAL = ["in_app", "email", "push"]


def emergency_services_notice() -> str:
    return getattr(settings, "EMERGENCY_SERVICES_TEXT",
                   "In danger? Call 112 first (police 191, fire 192, ambulance 193). "
                   "Reporting here doesn't alert them or guarantee a response.")


def _perm(account, family_group, code) -> bool:
    return has_active_membership(person=account.person, family_group=family_group) and has_permission(
        account=account, family_group=family_group, permission_code=code)


def _holders(family_group, *codes) -> list:
    from apps.platform.authz.models import RoleAssignment

    found = {ra.account for ra in RoleAssignment.objects.filter(family_group=family_group, role__permissions__code__in=codes)
             .select_related("account")}
    return [a for a in found if any(has_permission(account=a, family_group=family_group, permission_code=c) for c in codes)]


def _notify(accounts, family_group, title, *, urgent=False, preview="Welfare update", obj=None, ack=False):
    from apps.platform.notifications.services import create_notification

    for a in {x.id: x for x in accounts if x is not None}.values():
        create_notification(recipient=a, department="D15", family_group=family_group, title=title[:255], locked_preview=preview,
                            priority="urgent" if urgent else "high", channels=EXTERNAL, requires_acknowledgement=ack,
                            source_object_type=type(obj).__name__ if obj else "", source_object_id=str(obj.id) if obj else "")


# --- assistance -------------------------------------------------------------------------------


def _log_assistance(a: Assistance, actor, action, note=""):
    a.history = [*a.history, {"at": timezone.now().isoformat(), "by": getattr(actor, "username", None), "action": action, "note": note}]
    CaseEvent.objects.create(case=a.case, actor=actor, action=f"assistance_{action}", reason=note[:1000])
    record_audit(department="D15", action=f"assistance.{action}", summary=f"Assistance {action} on {a.case.reference}", actor=actor,
                 family_group=a.case.family_group, object_type="Assistance", object_id=str(a.id))


def request_assistance(*, account, case, kind, description, amount=None, currency="", emergency_reason="") -> Assistance:
    ctx = Ctx(account, case.family_group)
    acc = access(ctx, case)
    if not acc.manage:
        raise PermissionDeniedError("Only the case owner, officers or people managing the case can request assistance.")
    if kind not in Assistance.Kind.values:
        raise ValidationPlatformError("Financial, goods, or a service.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe the assistance.")
    emergency = bool((emergency_reason or "").strip())
    if case.status not in CASE_OK_FOR_ASSISTANCE and not (emergency and case.urgency == WelfareCase.Urgency.EMERGENCY):
        raise ValidationPlatformError("Assistance follows an approved case. On an emergency case, give the emergency reason to use the fast route.")
    value = None
    if kind == Assistance.Kind.FINANCIAL:
        try:
            value = Decimal(str(amount)).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError) as exc:
            raise ValidationPlatformError("Give the amount.") from exc
        if value <= 0:
            raise ValidationPlatformError("The amount must be more than zero.")
        currency = (currency or home_currency()).upper()[:3]
    a = Assistance.objects.create(case=case, kind=kind, description=description.strip()[:500], amount=value, currency=currency if value else "",
                                  requested_by=account, emergency_route=emergency, emergency_reason=(emergency_reason or "").strip())
    _log_assistance(a, account, "requested", "emergency route" if emergency else "")
    a.save(update_fields=["history"])
    if emergency:
        # §9.2: approve at once, recorded, and flagged for review by someone else.
        a.status, a.approved_by, a.decision_reason = A.APPROVED, account, f"Emergency route: {a.emergency_reason}"
        _log_assistance(a, account, "approved", a.decision_reason)
        a.save()
        _notify(_holders(case.family_group, PERM_APPROVE), case.family_group, f"Emergency assistance needs review: {case.reference}", obj=case)
    else:
        _notify(_holders(case.family_group, PERM_APPROVE), case.family_group, f"Assistance awaiting approval: {case.reference}", obj=case)
    return a


def decide_assistance(*, account, assistance: Assistance, approve: bool, reason="") -> Assistance:
    case = assistance.case
    if not _perm(account, case.family_group, PERM_APPROVE):
        raise PermissionDeniedError("Only welfare approvers decide assistance.")
    if assistance.requested_by_id == account.id:
        raise PermissionDeniedError("Someone other than the requester must decide (§9.1).")
    if case.beneficiary_person_id and case.beneficiary_person_id == account.person_id:
        raise PermissionDeniedError("You can't approve assistance for yourself.")
    if assistance.status != A.REQUESTED:
        raise ValidationPlatformError("This assistance has already been decided.")
    if not access(Ctx(account, case.family_group), case).at_least("full"):
        raise PermissionDeniedError("A confidential case's approver must be added to the case first.")
    if not approve and not (reason or "").strip():
        raise ValidationPlatformError("Give the reason for declining.")
    assistance.status = A.APPROVED if approve else A.DECLINED
    assistance.approved_by, assistance.decision_reason = account, (reason or "").strip()
    _log_assistance(assistance, account, "approved" if approve else "declined", reason or "")
    assistance.save()
    if approve and case.status == WelfareCase.Status.APPROVED:
        case.status = WelfareCase.Status.ASSISTANCE_IN_PROGRESS
        case.save(update_fields=["status", "updated_at"])
    return assistance


def review_emergency(*, account, assistance: Assistance, note: str) -> Assistance:
    """Retrospective review of the emergency route by an approver who didn't use it."""
    if not _perm(account, assistance.case.family_group, PERM_APPROVE):
        raise PermissionDeniedError("Only welfare approvers review emergency decisions.")
    if not assistance.emergency_route or assistance.reviewed_by_id:
        raise ValidationPlatformError("There's nothing to review here.")
    if account.id in (assistance.requested_by_id, assistance.approved_by_id):
        raise PermissionDeniedError("Someone who didn't use the emergency route must review it.")
    if not (note or "").strip():
        raise ValidationPlatformError("Record the review's conclusion.")
    assistance.reviewed_by, assistance.review_note = account, note.strip()
    _log_assistance(assistance, account, "emergency_reviewed", note)
    assistance.save()
    return assistance


def request_payment(*, account, assistance: Assistance, entity_id, from_account_id) -> Assistance:
    """Ask a D07 fund to pay. The fund's own rules (manage access, maker-checker)
    apply; nothing here can move money."""
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialEntity

    if assistance.kind != Assistance.Kind.FINANCIAL or assistance.status != A.APPROVED:
        raise ValidationPlatformError("Only approved financial assistance can be paid.")
    entity = FinancialEntity.objects.filter(id=entity_id, family_group=assistance.case.family_group).first()
    if entity is None:
        raise ValidationPlatformError("Choose a family fund.")
    category = entity.ledger_accounts.filter(name="Welfare and assistance given").first()
    beneficiary = assistance.case.beneficiary_person
    payment = fin.prepare_payment(
        actor=account, entity=entity, kind="assistance", amount=assistance.amount, from_account_id=from_account_id,
        payee=str(beneficiary) if beneficiary else "Welfare beneficiary", payee_person=beneficiary,
        # The case reference only - never the welfare details (§21.2).
        description=f"Welfare assistance {assistance.case.reference}", category_id=category.id if category else None,
        source_type="welfare_assistance", source_id=str(assistance.id),
    )
    assistance.payment_id, assistance.status = payment.id, A.PAYMENT_REQUESTED
    _log_assistance(assistance, account, "payment_requested", f"Finance {payment.reference}")
    assistance.save()
    return assistance


def sync_payment(assistance: Assistance) -> Assistance:
    """'Paid' only when Finance says the payment settled (rule 4)."""
    if assistance.status != A.PAYMENT_REQUESTED or not assistance.payment_id:
        return assistance
    from apps.departments.finance.models import PaymentRequest

    payment = PaymentRequest.objects.filter(id=assistance.payment_id).first()
    if payment is None:
        return assistance
    if payment.status == PaymentRequest.Status.SETTLED:
        assistance.status = A.PAID
        _log_assistance(assistance, None, "paid", f"Finance {payment.reference} settled")
        assistance.save()
    elif payment.status in (PaymentRequest.Status.REJECTED, PaymentRequest.Status.CANCELLED):
        assistance.status = A.APPROVED  # back to approved: pay another way, or cancel
        assistance.payment_id = None
        _log_assistance(assistance, None, "payment_stopped", f"Finance {payment.reference} {payment.status}")
        assistance.save()
    return assistance


NEXT_DELIVERY = {A.APPROVED: A.PREPARED, A.PREPARED: A.DISPATCHED, A.DISPATCHED: A.DELIVERED, A.DELIVERED: A.CONFIRMED}


def advance_delivery(*, account, assistance: Assistance, note="") -> Assistance:
    case = assistance.case
    acc = access(Ctx(account, case.family_group), case)
    if assistance.kind == Assistance.Kind.FINANCIAL:
        raise ValidationPlatformError("Financial assistance is tracked through Finance.")
    nxt = NEXT_DELIVERY.get(assistance.status)
    if nxt is None:
        raise ValidationPlatformError("Nothing further to record.")
    is_beneficiary = case.beneficiary_person_id and case.beneficiary_person_id == account.person_id
    if nxt == A.CONFIRMED:
        # Receipt is confirmed by the beneficiary, or by someone other than the approver (§9.1).
        if not (is_beneficiary or acc.manage):
            raise PermissionDeniedError("The beneficiary or the case team confirms receipt.")
        if not is_beneficiary and account.id == assistance.approved_by_id:
            raise PermissionDeniedError("The person who approved it can't also confirm it was received.")
        assistance.confirmed_by = account
    else:
        if not acc.manage:
            raise PermissionDeniedError("Only the case team records progress.")
        if nxt == A.DELIVERED:
            assistance.delivered_by = account
    assistance.status = nxt
    _log_assistance(assistance, account, nxt, note)
    assistance.save()
    return assistance


def cancel_assistance(*, account, assistance: Assistance, reason: str) -> Assistance:
    acc = access(Ctx(account, assistance.case.family_group), assistance.case)
    if not acc.manage:
        raise PermissionDeniedError("Only the case team can cancel assistance.")
    if assistance.status in (A.PAID, A.DELIVERED, A.CONFIRMED, A.CANCELLED, A.PAYMENT_REQUESTED):
        raise ValidationPlatformError("This can't be cancelled here (if a payment is pending, cancel it in Finance).")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    assistance.status = A.CANCELLED
    _log_assistance(assistance, account, "cancelled", reason)
    assistance.save()
    return assistance


# --- emergencies ----------------------------------------------------------------------------------


def _reference(family_group) -> str:
    year = timezone.localdate().year
    prefix = f"INC-{year}-"
    last = (Incident.objects.filter(family_group=family_group, reference__startswith=prefix)
            .order_by("-reference").values_list("reference", flat=True).first())
    return f"{prefix}{int(last.rsplit('-', 1)[1]) + 1 if last else 1:04d}"


def responders_of(family_group) -> list:
    return _holders(family_group, PERM_RESPOND, PERM_OFFICER)


def console_reads(account, incident) -> bool:
    """The console lists every emergency, so it may open each one, read-only."""
    from apps.surfaces.console import manages_family

    return manages_family(account, incident.family_group)


def can_see_incident(account, incident) -> bool:
    fg = incident.family_group
    if not has_active_membership(person=account.person, family_group=fg):
        return False
    if account.id in (incident.reporter_id, incident.coordinator_id):
        return True
    if incident.affected.filter(id=account.person_id).exists() or incident.responders.filter(account=account).exists():
        return True
    return _perm(account, fg, PERM_RESPOND) or _perm(account, fg, PERM_OFFICER)


def can_coordinate(account, incident) -> bool:
    return account.id == incident.coordinator_id or _perm(account, incident.family_group, PERM_RESPOND) or \
        _perm(account, incident.family_group, PERM_OFFICER)


def _update(incident, actor, text, kind="update"):
    IncidentUpdate.objects.create(incident=incident, author=actor, text=text[:5000], kind=kind)
    record_audit(department="D15", action=f"incident.{kind}", summary=f"{incident.reference}: {'status changed' if kind == 'status' else 'update added'}", actor=actor,
                 family_group=incident.family_group, object_type="Incident", object_id=str(incident.id))


def report_incident(*, account, family_group, kind, priority="high", description="", location="", immediate_danger=False,
                    action_taken="", help_needed="", affected=()) -> Incident:
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    if kind not in Incident.Kind.values or priority not in Incident.Priority.values:
        raise ValidationPlatformError("Choose what happened and how urgent it is.")
    for person in affected:
        if not has_active_membership(person=person, family_group=family_group):
            raise ValidationPlatformError("The people affected must be family members.")
    with transaction.atomic():
        inc = Incident.objects.create(family_group=family_group, reference=_reference(family_group), kind=kind, priority=priority,
                                      description=description or "", location=location or "", immediate_danger=bool(immediate_danger),
                                      action_taken=action_taken or "", help_needed=help_needed or "", reporter=account)
        inc.affected.set(list(affected))
        _update(inc, account, f"Reported ({inc.get_priority_display().lower()})", "status")
    # Alerts carry no details on the lock screen (§21.2); they're urgent and pass quiet hours.
    urgent = priority in ("critical", "high")
    _notify([a for a in responders_of(family_group) if a.id != account.id], family_group, f"EMERGENCY {inc.reference}: {inc.get_kind_display()}, please respond",
            urgent=urgent, preview="Emergency alert", obj=inc, ack=True)
    _alert_contacts(inc, account)
    return inc


def _alert_contacts(incident, actor):
    """Tell each affected person's contacts who may receive information. A
    contact without an account gets a minimal email."""
    from apps.platform.notifications.channels import ChannelError, send_email
    from apps.platform.notifications.email_design import Mail

    for person in incident.affected.all():
        for c in EmergencyContact.objects.filter(person=person, may_receive_information=True):
            if c.account_id and c.account_id != actor.id:
                _notify([c.account], incident.family_group, f"Emergency involving {person}: {incident.get_kind_display()}",
                        urgent=incident.priority in ("critical", "high"), preview="Emergency alert", obj=incident)
            elif c.email:
                try:
                    send_email(c.email, "FamilyOS: emergency notice", mail=Mail(
                        heading=f"Emergency involving {person}", tone="emergency", preheader="An emergency was reported.",
                        paragraphs=[f"You're listed as an emergency contact for {person}.",
                                    f"An emergency ({incident.get_kind_display().lower()}) was reported at "
                                    f"{incident.created_at:%d %b %Y %H:%M}. The family's responders may contact you."],
                        after=[emergency_services_notice()]))
                except ChannelError:
                    pass


def acknowledge(*, account, incident) -> Incident:
    if not can_coordinate(account, incident) and not incident.responders.filter(account=account).exists():
        raise PermissionDeniedError("Only responders acknowledge incidents.")
    if incident.acknowledged_at:
        return incident
    incident.acknowledged_by, incident.acknowledged_at = account, timezone.now()
    if incident.status == I.REPORTED:
        incident.status = I.ACKNOWLEDGED
    if incident.coordinator_id is None:
        incident.coordinator = account  # the first to acknowledge coordinates until someone else is named
    incident.save()
    _update(incident, account, f"Acknowledged by {account.username}", "status")
    _notify([incident.reporter], incident.family_group, f"{incident.reference} acknowledged by {account.username}", obj=incident)
    return incident


STATUS_ORDER = [I.ACKNOWLEDGED, I.RESPONDING, I.STABILISED, I.RECOVERY]


def set_status(*, account, incident, status: str, note="") -> Incident:
    if not can_coordinate(account, incident):
        raise PermissionDeniedError("Only the coordinator or responders update the status.")
    if status not in STATUS_ORDER:
        raise ValidationPlatformError("Use resolve to resolve an incident.")
    if incident.status not in OPEN_INCIDENT:
        raise ValidationPlatformError("This incident is no longer open.")
    incident.status = status
    incident.save(update_fields=["status", "updated_at"])
    _update(incident, account, f"Status: {incident.get_status_display()}" + (f", {note}" if note else ""), "status")
    return incident


def add_update(*, account, incident, text: str) -> IncidentUpdate:
    if not can_see_incident(account, incident):
        raise PermissionDeniedError("Not found.")
    if not (text or "").strip():
        raise ValidationPlatformError("Write the update.")
    _update(incident, account, text.strip())
    return incident.updates.order_by("-created_at").first()


def assign_responder(*, account, incident, responder, role: str, create_task=True) -> IncidentResponder:
    if not can_coordinate(account, incident):
        raise PermissionDeniedError("Only the coordinator or responders assign people.")
    if not has_active_membership(person=responder.person, family_group=incident.family_group):
        raise ValidationPlatformError("Responders must be family members.")
    if not (role or "").strip():
        raise ValidationPlatformError("Say what they should do.")
    r, _ = IncidentResponder.objects.update_or_create(incident=incident, account=responder,
                                                      defaults={"role": role.strip()[:255], "added_by": account})
    if create_task and not r.task_id:
        from apps.departments.tasks.services import create_task as make_task

        task = make_task(account=account, family_group=incident.family_group, title=f"{incident.reference}: {role.strip()}"[:255],
                         assignee=responder, priority="critical" if incident.priority == "critical" else "high",
                         due_date=timezone.localdate(), originating_department="D15", source_object_type="Incident",
                         source_object_id=str(incident.id))
        r.task_id = task.id
        r.save(update_fields=["task_id", "updated_at"])
    if incident.status in (I.REPORTED, I.ACKNOWLEDGED):
        incident.status = I.RESPONDING
        incident.save(update_fields=["status", "updated_at"])
    _update(incident, account, f"{responder.username} assigned: {role}", "assignment")
    _notify([responder], incident.family_group, f"{incident.reference}: you're asked to help, {role}", urgent=True,
            preview="Emergency alert", obj=incident)
    return r


def set_coordinator(*, account, incident, coordinator) -> Incident:
    if not can_coordinate(account, incident):
        raise PermissionDeniedError("Only the coordinator or responders hand over coordination.")
    if not has_active_membership(person=coordinator.person, family_group=incident.family_group):
        raise ValidationPlatformError("The coordinator must be a family member.")
    incident.coordinator = coordinator
    incident.save(update_fields=["coordinator", "updated_at"])
    _update(incident, account, f"Coordination handed to {coordinator.username}", "assignment")
    return incident


def resolve(*, account, incident, confirmation: str) -> Incident:
    if not can_coordinate(account, incident):
        raise PermissionDeniedError("Only the coordinator or responders resolve an incident.")
    if incident.status not in OPEN_INCIDENT:
        raise ValidationPlatformError("This incident is no longer open.")
    if len((confirmation or "").strip()) < 10:
        raise ValidationPlatformError("Write how it was resolved and who confirmed it, an alert being seen isn't a resolution.")
    incident.status, incident.resolution, incident.resolved_by = I.RESOLVED, confirmation.strip(), account
    incident.save()
    _update(incident, account, f"Resolved: {confirmation.strip()}", "status")
    _notify([incident.reporter] + [r.account for r in incident.responders.all()], incident.family_group,
            f"{incident.reference} resolved", obj=incident)
    return incident


def close_or_reopen(*, account, incident, action: str, reason: str) -> Incident:
    if not can_coordinate(account, incident):
        raise PermissionDeniedError("Only the coordinator or responders do this.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    if action == "close":
        if incident.status != I.RESOLVED:
            raise ValidationPlatformError("Resolve it before closing.")
        incident.status = I.CLOSED
    elif action == "reopen":
        if incident.status not in (I.RESOLVED, I.CLOSED):
            raise ValidationPlatformError("It's still open.")
        incident.status = I.RESPONDING
    else:
        raise ValidationPlatformError("Unknown action.")
    incident.save(update_fields=["status", "updated_at"])
    _update(incident, account, f"{action.title()}d: {reason}", "status")
    return incident


def open_case_from(*, account, incident, category_id) -> WelfareCase:
    """Turn an incident into a welfare case for longer-term support."""
    from .services import create_case

    if not can_coordinate(account, incident):
        raise PermissionDeniedError("Only the coordinator or responders do this.")
    if incident.case_id:
        raise ValidationPlatformError("A case already exists for this incident.")
    affected = list(incident.affected.all())
    case = create_case(account=account, family_group=incident.family_group, category_id=category_id,
                       summary=f"Follow-up to {incident.reference}: {incident.get_kind_display()}", details=incident.description,
                       urgency="emergency" if incident.priority == "critical" else "urgent",
                       beneficiary_person=affected[0] if affected else None,
                       reporting_basis=f"Raised from emergency {incident.reference}")
    incident.case = case
    incident.save(update_fields=["case", "updated_at"])
    _update(incident, account, f"Welfare case {case.reference} opened", "update")
    return case


def escalate_unacknowledged(now=None) -> int:
    """Every few minutes: incidents nobody has acknowledged in time go to
    welfare administrators and every responder again, once (§21.1)."""
    now = now or timezone.now()
    n = 0
    for inc in Incident.objects.filter(status=I.REPORTED, acknowledged_at__isnull=True, escalated_at__isnull=True):
        limit = ESCALATE_AFTER.get(inc.priority)
        if limit is None or inc.created_at > now - datetime.timedelta(minutes=limit):
            continue
        inc.escalated_at = now
        inc.save(update_fields=["escalated_at", "updated_at"])
        _update(inc, None, f"Escalated: not acknowledged within {limit} minutes", "escalation")
        _notify(_holders(inc.family_group, PERM_ADMIN) + responders_of(inc.family_group), inc.family_group,
                f"UNANSWERED EMERGENCY {inc.reference}, nobody has acknowledged it", urgent=True, preview="Emergency alert", obj=inc, ack=True)
        n += 1
    return n


def visible_incidents(*, account, family_group):
    if not has_active_membership(person=account.person, family_group=family_group):
        return []
    qs = Incident.objects.filter(family_group=family_group).select_related("reporter", "coordinator", "acknowledged_by", "case")
    from apps.surfaces.console import manages_family

    # The administrator view sees every emergency, so someone can coordinate.
    if manages_family(account, family_group) or _perm(account, family_group, PERM_RESPOND) or _perm(account, family_group, PERM_OFFICER):
        return list(qs.prefetch_related("affected"))
    mine = Q(reporter=account) | Q(coordinator=account) | Q(affected=account.person) | Q(responders__account=account)
    return list(qs.filter(mine).distinct().prefetch_related("affected"))


# --- emergency contacts -------------------------------------------------------------------------


CONTACT_FIELDS = ("name", "relationship", "phone", "email", "purpose", "may_receive_information", "may_make_decisions",
                  "legal_representative_reference", "consent_given", "last_checked", "notes")


def save_contact(*, account, data: dict, contact=None) -> EmergencyContact:
    """Your own contacts only."""
    from apps.platform.identity.models import UserAccount

    if contact is not None and contact.person_id != account.person_id:
        raise PermissionDeniedError("You can only change your own emergency contacts.")
    if data.get("purpose") and data["purpose"] not in EmergencyContact.Purpose.values:
        raise ValidationPlatformError("Unknown purpose.")
    contact = contact or EmergencyContact(person=account.person)
    for f in CONTACT_FIELDS:
        if f in data:
            v = data[f]
            if f in ("may_receive_information", "may_make_decisions", "consent_given"):
                v = v is True or str(v).lower() in ("1", "true", "yes", "on")
            elif f == "last_checked":
                v = v or None
            else:
                v = (v or "").strip() if isinstance(v, str) or v is None else v
            setattr(contact, f, v)
    if "username" in data:
        contact.account = None
        if data["username"]:
            linked = UserAccount.objects.filter(username=data["username"]).first()
            if linked is None:
                raise ValidationPlatformError("No such user.")
            if linked.person_id == account.person_id:
                raise ValidationPlatformError("You can't be your own emergency contact.")
            contact.account = linked
    if not contact.name:
        raise ValidationPlatformError("Give the contact's name.")
    if not (contact.phone or contact.email or contact.account_id):
        raise ValidationPlatformError("Give a phone number, an email, or their username.")
    contact.full_clean(exclude=["person", "account"])
    contact.save()
    return contact


def contacts_visible_to(*, account, person, family_group) -> list[EmergencyContact]:
    """Your own; or, for a responder, those of someone affected by an incident
    that is still open (§12, rule 14)."""
    if person.id == account.person_id:
        return list(EmergencyContact.objects.filter(person=person))
    open_for_them = Incident.objects.filter(family_group=family_group, affected=person, status__in=list(OPEN_INCIDENT))
    allowed = any(can_coordinate(account, i) or i.responders.filter(account=account).exists() for i in open_for_them)
    if not allowed:
        raise PermissionDeniedError("Someone's emergency contacts are visible only to responders during an open incident.")
    record_audit(department="D15", action="emergency_contacts.viewed", summary=f"{account.username} viewed {person}'s emergency contacts",
                 actor=account, family_group=family_group, object_type="Person", object_id=str(person.id))
    return list(EmergencyContact.objects.filter(person=person))

