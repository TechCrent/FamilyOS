from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import services as svc
from .models import (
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


from .presenters import (  # noqa: F401  (moved out unchanged; the assistant uses them too)
    _name,
    _person,
    _s,
    _stage2,
    _user,
    _user_name,
    basic,
    detail,
    interest_dict,
    maintenance_dict,
    tenancy_dict,
)


def _get(request, property_id, look=False):
    family = resolve_family_group(request)
    if svc._uuid(property_id) and Property.objects.filter(id=property_id).exclude(family_group=family).exists():
        from rest_framework.exceptions import NotFound

        raise NotFound("Not found.")
    load = svc.read_property if look else svc.get_property
    return load(account=request.user, family_group=family, property_id=property_id)


def _detail_response(request, prop, code=status.HTTP_200_OK):
    return Response(detail(prop, svc.actions_for(request.user, prop), request.user), status=code)


def _admin_filters(rows, params):
    """The administrator view's filters. They only narrow."""
    from decimal import Decimal

    from django.db.models import Q

    from apps.platform.common.api.filters import flag, person_ids

    from .models import MaintenanceRequest, Occupancy, PropertyAccessGrant, Tenancy

    ids = [str(p.id) for p, _ in rows]
    people = person_ids(params)
    if people is not None:
        today = timezone.localdate()
        linked = {str(p.id) for p, _ in rows if (p.owner_person_id and str(p.owner_person_id) in people)
                  or (p.proposed_by_id and str(p.proposed_by.person_id) in people)}
        linked |= {str(x) for x in Occupancy.objects.filter(property_id__in=ids, occupant_person_id__in=people)
                   .filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)).values_list("property_id", flat=True)}
        linked |= {str(x) for x in Tenancy.objects.filter(property_id__in=ids, tenant_person_id__in=people,
                                                         status__in=["active", "notice"]).values_list("property_id", flat=True)}
        linked |= {str(x) for x in MaintenanceRequest.objects.filter(property_id__in=ids, manager__person_id__in=people)
                   .values_list("property_id", flat=True)}
        linked |= {str(x) for x in PropertyAccessGrant.objects.filter(property_id__in=ids, grantee__person_id__in=people,
                                                                     revoked_at__isnull=True).values_list("property_id", flat=True)}
        rows = [(p, a) for p, a in rows if str(p.id) in linked]
    for name, attr in (("type", "property_type"), ("ownership", "ownership"), ("review", "review_status")):
        if params.get(name):
            wanted = set(params[name].split(","))
            rows = [(p, a) for p, a in rows if getattr(p, attr) in wanted]
    if flag(params, "open_maintenance"):
        open_ids = {str(x) for x in MaintenanceRequest.objects.filter(property_id__in=ids)
                    .exclude(status__in=["verified", "cancelled", "rejected"]).values_list("property_id", flat=True)}
        rows = [(p, a) for p, a in rows if str(p.id) in open_ids]
    if flag(params, "arrears"):
        owing = {str(t.property_id) for t in Tenancy.objects.filter(property_id__in=ids, status__in=["active", "notice"])
                 if Decimal(svc.statement(t)["arrears"]) > 0}
        rows = [(p, a) for p, a in rows if str(p.id) in owing]
    return rows


class PropertyListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = svc.visible_properties(account=request.user, family_group=family)
        rows = _admin_filters(list(rows), request.query_params)
        return Response([basic(p, a, request.user) for p, a in rows])

    def post(self, request):
        family = resolve_family_group(request)
        d = request.data
        fields = {k: d.get(k) for k in (*svc.DETAIL_FIELDS, "property_type", "ownership", "latitude", "longitude", "land_area", "acquired_on",
                                        "business_id", "ownership_choice")}
        prop = svc.propose_property(account=request.user, family_group=family, name=(d.get("name") or "").strip(),
                                    confirm_duplicate=bool(d.get("confirm_duplicate")), owner_person=_person(d.get("owner_person_id"), family),
                                    **fields)
        body = detail(prop, svc.actions_for(request.user, prop), request.user)
        body["note"] = "Proposal recorded; ownership is not established by submission."
        return Response(body, status=status.HTTP_201_CREATED)


class PropertyDetailView(APIView):
    def get(self, request, property_id):
        prop, acts = _get(request, property_id, look=True)
        return Response(detail(prop, acts, request.user))

    def patch(self, request, property_id):
        prop, _ = _get(request, property_id)
        svc.update_property(account=request.user, prop=prop, changes=dict(request.data))
        return _detail_response(request, prop)


class PropertyActionView(APIView):
    """review | resubmit | status | component | grant | revoke | encumbrance | document | occupancy"""

    def post(self, request, property_id, action):
        prop, _ = _get(request, property_id)
        d, me = request.data, request.user
        if action == "review":
            svc.review_registration(account=me, prop=prop, decision=d.get("decision") or "", note=d.get("note") or "")
        elif action == "resubmit":
            svc.resubmit(account=me, prop=prop, note=d.get("note") or "")
        elif action == "moved_out":
            from .place_fields import moved_out

            moved_out(account=me, prop=prop, acts=svc.actions_for(me, prop), household_id=d.get("household_id"), ended_on=d.get("ended_on"))
        elif action == "status":
            svc.set_status(account=me, prop=prop, status=d.get("status") or "", note=d.get("note") or "")
        elif action == "component":
            svc.add_component(account=me, prop=prop, name=d.get("name"), component_type=d.get("component_type") or "",
                              parent_id=d.get("parent_id"), reference=d.get("reference") or "")
        elif action == "grant":
            who = _user(d.get("username"))
            if who is None:
                raise ValidationPlatformError("No such user.")
            svc.grant_access(account=me, prop=prop, grantee=who, actions=d.get("actions") or [], purpose=d.get("purpose") or "",
                             expires_on=d.get("expires_on"), component_ids=d.get("component_ids") or [])
        elif action == "revoke":
            g = PropertyAccessGrant.objects.filter(id=d.get("grant_id"), property=prop).first() if svc._uuid(d.get("grant_id")) else None
            if g is None:
                raise ValidationPlatformError("Grant not found.")
            svc.revoke_access(account=me, prop=prop, grant=g, reason=d.get("reason") or "")
        elif action == "encumbrance":
            svc.record_encumbrance(account=me, prop=prop, kind=d.get("kind") or "", description=d.get("description") or "",
                                   holder_name=d.get("holder_name") or "", amount=d.get("amount"), currency=d.get("currency") or "")
        elif action == "document":
            svc.link_document(account=me, prop=prop, document_id=d.get("document_id"), doc_type=d.get("doc_type") or "",
                              original_location=d.get("original_location") or "", custodian=d.get("custodian") or "",
                              expires_on=d.get("expires_on"))
        elif action == "occupancy":
            svc.add_occupancy(account=me, prop=prop, category=d.get("category") or "", starts_on=d.get("starts_on"),
                              occupant_person=_person(d.get("occupant_person_id"), prop.family_group), occupant_name=d.get("occupant_name") or "",
                              component_id=d.get("component_id"))
        elif action == "schedule":
            svc.add_schedule(account=me, prop=prop, name=d.get("name"), category=d.get("category") or "", every_months=d.get("every_months"),
                             next_due=d.get("next_due"), responsible=_user(d.get("responsible")) if d.get("responsible") else None)
        else:
            raise ValidationPlatformError("Unknown action.")
        prop.refresh_from_db()
        return _detail_response(request, prop)


class PropertyInterestCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        interest = svc.record_interest(account=request.user, prop=prop, interest_type=d.get("interest_type") or "",
                                       holder_person=_person(d.get("holder_person_id"), prop.family_group), holder_name=d.get("holder_name") or "",
                                       share_percentage=d.get("share_percentage"), notes=d.get("notes") or "",
                                       evidence_document_id=d.get("evidence_document_id") or None, source=d.get("source") or "")
        return Response({"id": str(interest.id), "verification_status": interest.verification_status,
                         "note": "Interest reported; verification required before ownership is established."},
                        status=status.HTTP_201_CREATED)


class ItemActionView(APIView):
    """Actions on things that belong to a property, found through it so the
    property's access rules always apply first."""

    def post(self, request, property_id, kind, item_id, action):
        prop, _ = _get(request, property_id)
        d, me = request.data, request.user
        model = {"interests": PropertyInterest, "encumbrances": Encumbrance, "occupancies": Occupancy, "tenancies": Tenancy,
                 "maintenance": MaintenanceRequest, "inspections": Inspection, "utilities": UtilityAccount,
                 "livestock": LivestockGroup}.get(kind)
        if kind in ("payments", "charges"):
            model = RentPayment if kind == "payments" else RentCharge
            obj = model.objects.filter(id=item_id, tenancy__property=prop).first()
        else:
            obj = model.objects.filter(id=item_id, property=prop).first() if model else None
        if obj is None:
            raise PermissionDeniedError("Not found.")
        if kind == "interests" and action == "verify":
            svc.verify_interest(account=me, interest=obj, decision=d.get("decision") or "", basis=d.get("basis") or "")
        elif kind == "encumbrances" and action == "review":
            svc.review_encumbrance(account=me, encumbrance=obj, status=d.get("status") or "", note=d.get("note") or "")
        elif kind == "occupancies" and action == "end":
            svc.end_occupancy(account=me, occupancy=obj, ends_on=d.get("ends_on"), handover_notes=d.get("note") or "")
        elif kind == "tenancies" and action in ("activate", "notice", "end"):
            svc.change_tenancy(account=me, tenancy=obj, action=action, note=d.get("note") or "", deposit_returned=d.get("deposit_returned"))
        elif kind == "tenancies" and action == "payment":
            svc.record_payment(account=me, tenancy=obj, amount=d.get("amount"), paid_on=d.get("paid_on"), method=d.get("method") or "",
                               reference=d.get("reference") or "", kind=d.get("kind") or "rent")
        elif kind == "payments" and action == "verify":
            svc.verify_payment(account=me, payment=obj, accept=bool(d.get("accept")), note=d.get("note") or "")
        elif kind == "charges" and action == "waive":
            svc.waive_charge(account=me, charge=obj, reason=d.get("reason") or "")
        elif kind == "charges" and action == "request_payment":
            svc.request_rent_payment(account=me, charge=obj, entity_id=d.get("entity_id"), from_account_id=d.get("from_account_id"))
        elif kind == "inspections" and action in ("start", "complete", "cancel"):
            svc.progress_inspection(account=me, inspection=obj, action=action, findings=d.get("findings") or "")
        elif kind == "utilities" and action == "reading":
            svc.record_reading(account=me, utility=obj, read_on=d.get("read_on"), value=d.get("value"), unit=d.get("unit") or "")
        elif kind == "livestock" and action == "move":
            svc.record_movement(account=me, group=obj, kind=d.get("kind") or "", quantity=d.get("quantity"), reason=d.get("reason") or "")
        elif kind == "maintenance" and action == "plan":
            svc.plan_maintenance(account=me, request=obj, estimated_cost=d.get("estimated_cost"), contractor_name=d.get("contractor_name") or "",
                                 contractor_account=_user(d.get("contractor_username")) if d.get("contractor_username") else None)
        elif kind == "maintenance" and action in ("approve", "reject"):
            svc.approve_maintenance(account=me, request=obj, approve=action == "approve", approved_cost=d.get("approved_cost"),
                                    note=d.get("note") or "")
        elif kind == "maintenance" and action == "emergency":
            svc.emergency_start(account=me, request=obj, reason=d.get("reason") or "", cost_limit=d.get("cost_limit"))
        elif kind == "maintenance" and action == "review":
            svc.review_emergency(account=me, request=obj, note=d.get("note") or "")
        elif kind == "maintenance" and action in ("start", "complete", "verify", "cancel", "not_fixed"):
            svc.progress_maintenance(account=me, request=obj, action=action, actual_cost=d.get("actual_cost"), note=d.get("note") or "")
        else:
            raise ValidationPlatformError("Unknown action.")
        prop.refresh_from_db()
        return _detail_response(request, prop)


class TenancyCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.create_tenancy(account=request.user, prop=prop, tenant_name=d.get("tenant_name"), rent_amount=d.get("rent_amount"),
                           frequency=d.get("frequency") or "", starts_on=d.get("starts_on"), ends_on=d.get("ends_on"),
                           deposit_amount=d.get("deposit_amount") or 0, tenant_contact=d.get("tenant_contact") or "",
                           component_id=d.get("component_id"), lease_document_id=d.get("lease_document_id") or None)
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class MaintenanceCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.report_maintenance(account=request.user, prop=prop, category=d.get("category") or "", description=d.get("description") or "",
                               priority=d.get("priority") or "normal", component_id=d.get("component_id"),
                               estimated_cost=d.get("estimated_cost"))
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class ContractorListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = svc.visible_contractors(account=request.user, family_group=family)
        return Response([{
            "id": str(c.id), "name": c.name, "trade": c.trade, "status": c.status,
            "contact_reference": c.contact_reference, "account": c.account.username if c.account_id else None,
        } for c in rows])

    def post(self, request):
        family = resolve_family_group(request)
        d = request.data
        row = svc.register_contractor(account=request.user, family_group=family, name=d.get("name") or "", trade=d.get("trade") or "",
                                      contact_reference=d.get("contact_reference") or "", username=d.get("username") or "")
        return Response({"id": str(row.id), "name": row.name, "trade": row.trade, "status": row.status}, status=status.HTTP_201_CREATED)


class ContractorStatusView(APIView):
    def post(self, request, contractor_id, action):
        family = resolve_family_group(request)
        row = Contractor.objects.filter(id=contractor_id, family_group=family).first() if svc._uuid(contractor_id) else None
        if row is None:
            from rest_framework.exceptions import NotFound

            other = Contractor.objects.filter(id=contractor_id).exclude(family_group=family).exists() if svc._uuid(contractor_id) else False
            if other:
                raise NotFound("Not found.")
            raise PermissionDeniedError("Not found.")
        if action not in ("active", "suspended", "retired"):
            raise ValidationPlatformError("Unknown action.")
        svc.set_contractor_status(account=request.user, contractor=row, status=action)
        return Response({"id": str(row.id), "status": row.status})


class InspectionCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.schedule_inspection(account=request.user, prop=prop, purpose=d.get("purpose") or "", timing=d.get("timing") or "one_off",
                                scheduled_on=d.get("scheduled_on"), component_id=d.get("component_id"),
                                contractor_id=d.get("contractor_id") or None)
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class EngagementCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.engage_contractor(account=request.user, prop=prop, contractor_id=d.get("contractor_id"), scope=d.get("scope") or "",
                              starts_on=d.get("starts_on"), ends_on=d.get("ends_on"))
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class ValuationCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.record_valuation(account=request.user, prop=prop, amount=d.get("amount"), as_of=d.get("as_of"), basis=d.get("basis") or "",
                             valued_by=d.get("valued_by") or "", currency=d.get("currency") or "", component_id=d.get("component_id"))
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class InsuranceCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.record_policy(account=request.user, prop=prop, provider_name=d.get("provider_name") or "",
                          policy_reference=d.get("policy_reference") or "", cover=d.get("cover") or "",
                          starts_on=d.get("starts_on"), ends_on=d.get("ends_on"),
                          premium_reference=d.get("premium_reference") or "")
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class UtilityCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.add_utility(account=request.user, prop=prop, kind=d.get("kind") or "", account_reference=d.get("account_reference") or "",
                        provider_name=d.get("provider_name") or "", notes=d.get("notes") or "")
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class FarmCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.add_farm_unit(account=request.user, prop=prop, name=d.get("name") or "", use=d.get("use") or "")
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class LivestockCreateView(APIView):
    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        svc.add_livestock(account=request.user, prop=prop, species=d.get("species") or "", count=d.get("count"), as_of=d.get("as_of"),
                          farm_unit_id=d.get("farm_unit_id") or None)
        return _detail_response(request, prop, status.HTTP_201_CREATED)


class JobListView(APIView):
    """The repairs assigned to me as a contractor: only those jobs, nothing about the rest of the property."""

    def get(self, request):
        from . import jobs

        family = resolve_family_group(request)
        return Response([jobs.job_dict(j) for j in jobs.my_jobs(account=request.user, family_group=family)])


class JobDetailView(APIView):
    def get(self, request, request_id):
        from . import jobs

        family = resolve_family_group(request)
        return Response(jobs.job_dict(jobs.get_job(account=request.user, family_group=family, request_id=request_id)))

    def post(self, request, request_id, action=""):
        from . import jobs

        family = resolve_family_group(request)
        d = request.data
        job = jobs.progress_job(account=request.user, family_group=family, request_id=request_id, action=action,
                                note=d.get("note") or "", actual_cost=d.get("actual_cost"))
        return Response(jobs.job_dict(job))
