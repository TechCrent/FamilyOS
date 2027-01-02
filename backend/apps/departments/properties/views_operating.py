"""Operating agreements: a business that runs a property or part of one."""

from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from apps.departments.finance.charges import charged
from . import operating as op
from . import operating_rent as rent
from . import operating_view as ov
from . import services as svc
from .models import Property
from .models_operating import OperatingAgreement
from .views import _get

ACTIONS = ("accept", "decline", "withdraw", "end", "change")


def _mine(request, property_id, operator_id):
    """The family and the agreement, found through its property so the property's family always counts first."""
    family = resolve_family_group(request)
    if svc._uuid(property_id) and Property.objects.filter(id=property_id).exclude(family_group=family).exists():
        raise NotFound("Not found.")
    found = (OperatingAgreement.objects.filter(id=operator_id, property_id=property_id, property__family_group=family).exists()
             if svc._uuid(operator_id) else False)
    if not found:
        raise PermissionDeniedError("Not found.")
    return family


def _fresh(pk):
    return OperatingAgreement.objects.select_related("property", "business", "component", "tenancy").get(pk=pk)


def _one(request, a, code=status.HTTP_200_OK):
    return Response(ov.agreement_dict(_fresh(a.pk), request.user), status=code)


class OperatorsView(APIView):
    """GET: this property's agreements as this person may see them. POST: offer {business_id, component_id?, kind, starts_on, ends_on?,
    repair_limit?, rent_amount?, rent_frequency?, notes?}."""

    def get(self, request, property_id):
        prop, _ = _get(request, property_id, look=True)
        return Response(ov.for_property(request.user, prop))

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        a = op.offer(account=request.user, prop=prop, business_id=d.get("business_id"), component_id=d.get("component_id") or None,
                     kind=d.get("kind") or "", starts_on=d.get("starts_on"), ends_on=d.get("ends_on"), repair_limit=d.get("repair_limit"),
                     rent_amount=d.get("rent_amount"), rent_frequency=d.get("rent_frequency") or "", notes=d.get("notes") or "")
        return _one(request, a, status.HTTP_201_CREATED)


class OperatorActionView(APIView):
    """POST accept | decline {reason} | withdraw | end {reason, ended_on?} | change {repair_limit?, notes?, ends_on?}."""

    def post(self, request, property_id, operator_id, action):
        family, d, me = _mine(request, property_id, operator_id), request.data, request.user
        given = {"account": me, "agreement_id": operator_id, "family_group": family}
        if action == "accept":
            a = op.accept(**given)
        elif action == "decline":
            a = op.decline(**given, reason=d.get("reason") or "")
        elif action == "withdraw":
            a = op.withdraw(**given)
        elif action == "end":
            a = op.end(**given, reason=d.get("reason") or "", ended_on=d.get("ended_on"))
        elif action == "change":
            changes = {k: d[k] for k in ("repair_limit", "notes", "ends_on") if k in d}
            a = op.change(**given, **changes)
        else:
            raise ValidationPlatformError("Unknown action.")
        return _one(request, a)


class RentView(APIView):
    """GET: what the business may pay from. POST pay {amount, paid_on, account_id, charge_id?}."""

    def get(self, request, property_id, operator_id):
        family = _mine(request, property_id, operator_id)
        a = op._load(operator_id, family)
        if not op.runs(request.user, a.business) or a.tenancy_id is None:
            raise PermissionDeniedError("Not found.")
        body = ov.rent_dict(a, op.party(request.user, a)) or {}
        return Response({**body, "accounts": rent.payable_accounts(request.user, a)})

    @charged
    def post(self, request, property_id, operator_id):
        family, d = _mine(request, property_id, operator_id), request.data
        p = rent.pay(account=request.user, agreement_id=operator_id, family_group=family, amount=d.get("amount"), paid_on=d.get("paid_on"),
                     account_id=d.get("account_id"), charge_id=d.get("charge_id") or d.get("charge"))
        a = _fresh(operator_id)
        return Response({"payment": ov.payment_dict(p, op.party(request.user, a)), "agreement": ov.agreement_dict(a, request.user)},
                        status=status.HTTP_201_CREATED)


class RentUndoView(APIView):
    """POST {reason}: the business takes its own rent record back (refused once the owner's side verified it)."""

    def post(self, request, property_id, operator_id, payment_id):
        family = _mine(request, property_id, operator_id)
        p = rent.undo(account=request.user, agreement_id=operator_id, payment_id=payment_id, reason=request.data.get("reason") or "", family_group=family)
        a = _fresh(operator_id)
        return Response({"payment": ov.payment_dict(p, op.party(request.user, a)), "agreement": ov.agreement_dict(a, request.user)})


class OperatedView(APIView):
    """GET ?business_id=: the agreements of the businesses this person manages (the business page)."""

    def get(self, request):
        family = resolve_family_group(request)
        rows = op.operated_for(request.user, family, request.query_params.get("business_id") or None)
        return Response({"agreements": [ov.agreement_dict(a, request.user, with_rent=False) for a in rows]})
