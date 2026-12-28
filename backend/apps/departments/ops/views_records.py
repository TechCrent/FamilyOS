"""D20 phases 2–4 HTTP API. Staff operators, technical records, no family content."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.exceptions import ValidationPlatformError

from . import jobs
from .deployment import deployment_info
from .models import BackupRun, ChangeRecord, JobRun, PrivilegedAccessRequest, Release, TechnicalIncident
from .records import (
    act_on_change,
    act_on_incident,
    act_on_privileged_access,
    act_on_release,
    backup_list_payload,
    backup_payload,
    change_payload,
    create_release,
    incident_payload,
    integrity_payload,
    job_payload,
    migration_report,
    privileged_payload,
    propose_change,
    record_backup,
    report_incident,
    request_privileged_access,
    restore_test_backup,
    release_payload,
    run_integrity_check,
    verify_backup,
)
from .views import IsTechnicalOperator


def _body(request) -> dict:
    data = request.data
    if not data:
        return {}
    if not isinstance(data, dict):
        raise ValidationPlatformError("Expected a JSON object.")
    return dict(data)


def _missing(message: str):
    return Response({"error": {"code": "not_found", "message": message}}, status=status.HTTP_404_NOT_FOUND)


class ReleaseListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        rows = Release.objects.select_related("recorded_by")[:200]
        return Response([release_payload(row) for row in rows])

    def post(self, request):
        release = create_release(account=request.user, data=_body(request))
        return Response(release_payload(release), status=status.HTTP_201_CREATED)


class ReleaseActionView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request, release_id):
        release = Release.objects.filter(id=release_id).first()
        if release is None:
            return _missing("Release not found.")
        release = act_on_release(account=request.user, release=release, data=_body(request))
        return Response(release_payload(release))


class MigrationListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        return Response(migration_report())


class IntegrityCheckView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request):
        row = run_integrity_check(account=request.user, data=_body(request))
        return Response(integrity_payload(row), status=status.HTTP_201_CREATED)


class RecordsSummaryView(APIView):
    """What the Records tab opens on: every job in one line each, the database's state and the version running."""

    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        report = migration_report()
        return Response({
            "jobs": jobs.summary(),
            "database": {"applied": report["applied_count"], "waiting": report["unapplied"]},
            "deployment": deployment_info(),
        })


class JobListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        rows = JobRun.objects.all()
        if request.query_params.get("task"):
            rows = rows.filter(task_name=request.query_params["task"])
        return Response([job_payload(row) for row in rows[:100]])

    def post(self, request):
        return Response(
            {
                "error": {
                    "code": "method_not_allowed",
                    "message": "Jobs are not retried from operations. Replaying a task could repeat a business operation.",
                    "details": {},
                }
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )


class BackupListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        return Response(backup_list_payload())

    def post(self, request):
        backup = record_backup(account=request.user, data=_body(request))
        return Response(backup_payload(backup), status=status.HTTP_201_CREATED)


class BackupVerifyView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request, backup_id):
        backup = BackupRun.objects.filter(id=backup_id).first()
        if backup is None:
            return _missing("Backup not found.")
        backup = verify_backup(account=request.user, backup=backup, data=_body(request))
        return Response(backup_payload(backup))


class BackupRestoreTestView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request, backup_id):
        backup = BackupRun.objects.filter(id=backup_id).first()
        if backup is None:
            return _missing("Backup not found.")
        backup = restore_test_backup(account=request.user, backup=backup, data=_body(request))
        return Response(backup_payload(backup))


class IncidentListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        rows = TechnicalIncident.objects.select_related("reported_by", "resolved_by", "reviewed_by")[:200]
        return Response([incident_payload(row) for row in rows])

    def post(self, request):
        incident = report_incident(account=request.user, data=_body(request))
        return Response(incident_payload(incident), status=status.HTTP_201_CREATED)


class IncidentActionView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request, incident_id):
        incident = TechnicalIncident.objects.filter(id=incident_id).first()
        if incident is None:
            return _missing("Incident not found.")
        incident = act_on_incident(account=request.user, incident=incident, data=_body(request))
        return Response(incident_payload(incident))


class ChangeListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        rows = ChangeRecord.objects.select_related("requested_by", "approved_by")[:200]
        return Response([change_payload(row) for row in rows])

    def post(self, request):
        change = propose_change(account=request.user, data=_body(request))
        return Response(change_payload(change), status=status.HTTP_201_CREATED)


class ChangeActionView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request, change_id):
        change = ChangeRecord.objects.filter(id=change_id).first()
        if change is None:
            return _missing("Change not found.")
        change = act_on_change(account=request.user, change=change, data=_body(request))
        return Response(change_payload(change))


def _privileged_error(exc: ValidationPlatformError):
    return Response(
        {
            "error": {"code": exc.code, "message": exc.message, "details": exc.details},
            "data_access": False,
        },
        status=exc.status_code,
    )


class PrivilegedAccessListView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        rows = PrivilegedAccessRequest.objects.select_related("requested_by", "decided_by")[:200]
        return Response({"data_access": False, "results": [privileged_payload(row) for row in rows]})

    def post(self, request):
        try:
            row = request_privileged_access(account=request.user, data=_body(request))
        except ValidationPlatformError as exc:
            return _privileged_error(exc)
        return Response(privileged_payload(row), status=status.HTTP_201_CREATED)


class PrivilegedAccessActionView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request, request_id):
        row = PrivilegedAccessRequest.objects.filter(id=request_id).first()
        if row is None:
            return Response(
                {"error": {"code": "not_found", "message": "Request not found."}, "data_access": False},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            row = act_on_privileged_access(account=request.user, row=row, data=_body(request))
        except ValidationPlatformError as exc:
            return _privileged_error(exc)
        return Response(privileged_payload(row))
