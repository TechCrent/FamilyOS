"""Reports of a death or incapacity, and their confirmation."""

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person

from . import life_status
from . import services as s


def _row(request, report_id):
    family = resolve_family_group(request)
    row = life_status.visible_reports(account=request.user, family_group=family).filter(id=report_id).first()
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


class LifeStatusListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = life_status.visible_reports(account=request.user, family_group=family)
        if request.query_params.get("status"):
            qs = qs.filter(status__in=request.query_params["status"].split(","))
        if request.query_params.get("person"):
            qs = qs.filter(person_id=request.query_params["person"])
        return Response([life_status.serialize(r, request.user) for r in qs[:200]])

    def post(self, request):
        family = resolve_family_group(request)
        person = Person.objects.filter(id=request.data.get("person_id") or None).first()
        if person is None:
            raise ValidationPlatformError("Choose the person.")
        row = life_status.report(account=request.user, family_group=family, person=person, kind=request.data.get("kind", ""),
                                 details=request.data.get("details", ""),
                                 occurred_on=s._date(request.data.get("occurred_on"), "Date"))
        return Response(life_status.serialize(row, request.user), status=201)


class LifeStatusConfirmView(APIView):
    def post(self, request, report_id):
        return Response(life_status.serialize(life_status.confirm(account=request.user, row=_row(request, report_id)), request.user))


class LifeStatusVoteView(APIView):
    def post(self, request, report_id):
        return Response(life_status.serialize(life_status.call_vote(account=request.user, row=_row(request, report_id)), request.user))


class LifeStatusWithdrawView(APIView):
    def post(self, request, report_id):
        return Response(life_status.serialize(life_status.withdraw(account=request.user, row=_row(request, report_id)), request.user))
