"""D15 Stage 2 API: assistance, emergencies, emergency contacts."""

import uuid

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

from . import response as svc
from . import services
from .models import Assistance, EmergencyContact, Incident


def _name(person):
    return (person.preferred_name or person.legal_name) if person else None


def _user(username):
    return UserAccount.objects.filter(username=username or "").select_related("person").first()


def serialize_assistance(a: Assistance, account, acc) -> dict:
    approver = svc._perm(account, a.case.family_group, svc.PERM_APPROVE)
    return {
        "id": str(a.id), "kind": a.kind, "description": a.description, "amount": str(a.amount) if a.amount is not None else None,
        "currency": a.currency, "status": a.status, "requested_by": a.requested_by.username,
        "approved_by": a.approved_by.username if a.approved_by_id else None, "decision_reason": a.decision_reason,
        "emergency_route": a.emergency_route, "emergency_reason": a.emergency_reason,
        "reviewed_by": a.reviewed_by.username if a.reviewed_by_id else None, "review_note": a.review_note,
        "payment_id": str(a.payment_id) if a.payment_id else None,
        "delivered_by": a.delivered_by.username if a.delivered_by_id else None,
        "confirmed_by": a.confirmed_by.username if a.confirmed_by_id else None,
        "history": a.history, "created_at": a.created_at,
        "can_decide": approver and a.status == Assistance.Status.REQUESTED and a.requested_by_id != account.id,
        "needs_review": a.emergency_route and not a.reviewed_by_id,
        "can_review": approver and a.emergency_route and not a.reviewed_by_id and account.id not in (a.requested_by_id, a.approved_by_id),
        "can_manage": acc.manage, "is_beneficiary": acc.is_beneficiary,
    }


def _assistance(request, assistance_id):
    family = resolve_family_group(request)
    a = Assistance.objects.select_related("case", "requested_by", "approved_by").filter(id=assistance_id, case__family_group=family).first()
    if a is None:
        raise PermissionDeniedError("Not found.")
    _, acc = services.get_case(account=request.user, case_id=a.case_id, family_group=family, minimum="full")
    return a, acc


class CaseAssistanceView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, acc = services.get_case(account=request.user, case_id=case_id, family_group=family, minimum="full")
        rows = case.assistance.select_related("requested_by", "approved_by", "reviewed_by", "delivered_by", "confirmed_by", "case")
        return Response([serialize_assistance(a, request.user, acc) for a in rows.order_by("-created_at")])

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, acc = services.get_case(account=request.user, case_id=case_id, family_group=family, minimum="full")
        d = request.data
        a = svc.request_assistance(account=request.user, case=case, kind=d.get("kind") or "", description=d.get("description") or "",
                                   amount=d.get("amount"), currency=d.get("currency") or "", emergency_reason=d.get("emergency_reason") or "")
        return Response(serialize_assistance(a, request.user, acc), status=status.HTTP_201_CREATED)


class AssistanceActionView(APIView):
    def post(self, request, assistance_id, action):
        a, acc = _assistance(request, assistance_id)
        d, me = request.data, request.user
        if action == "decide":
            a = svc.decide_assistance(account=me, assistance=a, approve=bool(d.get("approve")), reason=d.get("reason") or "")
        elif action == "review":
            a = svc.review_emergency(account=me, assistance=a, note=d.get("note") or "")
        elif action == "pay":
            a = svc.request_payment(account=me, assistance=a, entity_id=d.get("entity_id"), from_account_id=d.get("from_account_id"))
        elif action == "advance":
            a = svc.advance_delivery(account=me, assistance=a, note=d.get("note") or "")
        elif action == "cancel":
            a = svc.cancel_assistance(account=me, assistance=a, reason=d.get("reason") or "")
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(serialize_assistance(a, me, acc))


# --- incidents --------------------------------------------------------------------------------


def serialize_incident(i: Incident, account, full=True) -> dict:
    coordinate = svc.can_coordinate(account, i)
    data = {
        "id": str(i.id), "reference": i.reference, "kind": i.kind, "priority": i.priority, "status": i.status,
        "immediate_danger": i.immediate_danger, "created_at": i.created_at, "reporter": i.reporter.username,
        "coordinator": i.coordinator.username if i.coordinator_id else None,
        "acknowledged_by": i.acknowledged_by.username if i.acknowledged_by_id else None, "acknowledged_at": i.acknowledged_at,
        "escalated": bool(i.escalated_at), "affected": [{"id": str(p.id), "name": _name(p)} for p in i.affected.all()],
        "case": i.case.reference if i.case_id else None, "case_id": str(i.case_id) if i.case_id else None,
        "can_coordinate": coordinate,
        # Reading isn't joining: the console may open every emergency but posts only on its own.
        "can_update": svc.can_see_incident(account, i),
        "can_acknowledge": not i.acknowledged_at and (coordinate or i.responders.filter(account=account).exists()),
    }
    if full:
        data.update(
            description=i.description, location=i.location, action_taken=i.action_taken, help_needed=i.help_needed,
            resolution=i.resolution, resolved_by=i.resolved_by.username if i.resolved_by_id else None,
            responders=[{"username": r.account.username, "role": r.role, "task_id": str(r.task_id) if r.task_id else None}
                        for r in i.responders.select_related("account")],
            updates=[{"at": u.created_at, "by": u.author.username if u.author_id else "system", "kind": u.kind, "text": u.text}
                     for u in i.updates.select_related("author").order_by("created_at")],
        )
    return data


def _incident(request, incident_id, *, reading=False) -> Incident:
    family = resolve_family_group(request)
    i = Incident.objects.filter(id=incident_id, family_group=family).first()
    if i is None or not (svc.can_see_incident(request.user, i) or (reading and svc.console_reads(request.user, i))):
        raise PermissionDeniedError("Not found.")
    return i


class IncidentListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = svc.visible_incidents(account=request.user, family_group=family)
        return Response({
            "notice": svc.emergency_services_notice(),
            "can_respond": svc._perm(request.user, family, svc.PERM_RESPOND) or svc._perm(request.user, family, svc.PERM_OFFICER),
            "incidents": [serialize_incident(i, request.user, full=False) for i in sorted(rows, key=lambda x: x.created_at, reverse=True)],
        })

    def post(self, request):
        family = resolve_family_group(request)
        d = request.data
        ids = d.get("affected") or []
        try:
            affected = list(Person.objects.filter(id__in=[str(uuid.UUID(str(x))) for x in ids])) if ids else []
        except (ValueError, TypeError) as exc:
            raise ValidationPlatformError("Unknown person.") from exc
        if not isinstance(ids, list) or len(affected) != len(set(ids)):
            raise ValidationPlatformError("Unknown person.")
        i = svc.report_incident(account=request.user, family_group=family, kind=d.get("kind") or "", priority=d.get("priority") or "high",
                                description=d.get("description") or "", location=d.get("location") or "",
                                immediate_danger=bool(d.get("immediate_danger")), action_taken=d.get("action_taken") or "",
                                help_needed=d.get("help_needed") or "", affected=affected)
        return Response(serialize_incident(i, request.user), status=status.HTTP_201_CREATED)


class IncidentDetailView(APIView):
    def get(self, request, incident_id):
        return Response(serialize_incident(_incident(request, incident_id, reading=True), request.user))


class IncidentActionView(APIView):
    def post(self, request, incident_id, action):
        i = _incident(request, incident_id)
        d, me = request.data, request.user
        if action == "acknowledge":
            i = svc.acknowledge(account=me, incident=i)
        elif action == "status":
            i = svc.set_status(account=me, incident=i, status=d.get("status") or "", note=d.get("note") or "")
        elif action == "update":
            svc.add_update(account=me, incident=i, text=d.get("text") or "")
        elif action == "assign":
            who = _user(d.get("username"))
            if who is None:
                raise ValidationPlatformError("No such user.")
            svc.assign_responder(account=me, incident=i, responder=who, role=d.get("role") or "", create_task=d.get("create_task", True) is not False)
        elif action == "coordinator":
            who = _user(d.get("username"))
            if who is None:
                raise ValidationPlatformError("No such user.")
            i = svc.set_coordinator(account=me, incident=i, coordinator=who)
        elif action == "resolve":
            i = svc.resolve(account=me, incident=i, confirmation=d.get("confirmation") or "")
        elif action in ("close", "reopen"):
            i = svc.close_or_reopen(account=me, incident=i, action=action, reason=d.get("reason") or "")
        elif action == "case":
            svc.open_case_from(account=me, incident=i, category_id=d.get("category_id"))
        else:
            raise ValidationPlatformError("Unknown action.")
        i.refresh_from_db()
        return Response(serialize_incident(i, me))


class IncidentContactsView(APIView):
    def get(self, request, incident_id, person_id):
        i = _incident(request, incident_id)
        person = i.affected.filter(id=person_id).first()
        if person is None:
            raise PermissionDeniedError("Not found.")
        rows = svc.contacts_visible_to(account=request.user, person=person, family_group=i.family_group)
        return Response([serialize_contact(c) for c in rows])


# --- contacts -----------------------------------------------------------------------------------


def serialize_contact(c: EmergencyContact) -> dict:
    return {
        "id": str(c.id), "name": c.name, "username": c.account.username if c.account_id else None, "relationship": c.relationship,
        "phone": c.phone, "email": c.email, "purpose": c.purpose, "may_receive_information": c.may_receive_information,
        "may_make_decisions": c.may_make_decisions, "legal_representative_reference": c.legal_representative_reference,
        "consent_given": c.consent_given, "last_checked": c.last_checked, "notes": c.notes,
    }


class MyContactsView(APIView):
    def get(self, request):
        return Response([serialize_contact(c) for c in EmergencyContact.objects.filter(person=request.user.person)])

    def post(self, request):
        c = svc.save_contact(account=request.user, data=dict(request.data))
        return Response(serialize_contact(c), status=status.HTTP_201_CREATED)


class MyContactView(APIView):
    def _get(self, request, contact_id):
        c = EmergencyContact.objects.filter(id=contact_id, person=request.user.person).first()
        if c is None:
            raise PermissionDeniedError("Not found.")
        return c

    def patch(self, request, contact_id):
        c = svc.save_contact(account=request.user, data=dict(request.data), contact=self._get(request, contact_id))
        return Response(serialize_contact(c))

    def delete(self, request, contact_id):
        self._get(request, contact_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
