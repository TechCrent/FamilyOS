"""Reports of a death or incapacity, and their confirmation."""

from django.http import FileResponse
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


class LifeStatusProofView(APIView):
    """POST: the only other adult attaches proof (a file) to a death they reported. GET: the console opens it, to check it."""

    def get(self, request, report_id):
        f = life_status.proof_file(account=request.user, row=_row(request, report_id))
        return FileResponse(f.file.open("rb"), as_attachment=True, filename=f.original_filename, content_type=f.content_type or "application/octet-stream")

    def post(self, request, report_id):
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationPlatformError("Choose the file to attach.")
        row = life_status.attach_proof(account=request.user, row=_row(request, report_id), upload=upload, title=str(request.data.get("title") or ""))
        return Response(life_status.serialize(row, request.user))


class LifeStatusProofCheckView(APIView):
    """POST {accept, proof_id, reason?}: the console accepts the proof, or says what is wrong with it."""

    def post(self, request, report_id):
        d = request.data
        if not isinstance(d, dict) or not isinstance(d.get("accept"), bool):
            raise ValidationPlatformError("Say whether you accept the proof.")
        row = life_status.check_proof(account=request.user, row=_row(request, report_id), accept=d["accept"], seen=d.get("proof_id"),
                                      reason=str(d.get("reason") or ""))
        return Response(life_status.serialize(row, request.user))
