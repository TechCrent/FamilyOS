"""A contractor's own jobs. A contractor with an account opens, starts and completes the repair they are assigned,
without any access to the property: they see that job, the property's name and address, and nothing else."""

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import services as svc
from .models import MaintenanceRequest

M = MaintenanceRequest.Status
VISIBLE = (M.APPROVED, M.IN_PROGRESS, M.COMPLETED, M.VERIFIED)


def my_jobs(*, account, family_group):
    return (MaintenanceRequest.objects.filter(contractor_account=account, property__family_group=family_group,
                                              property__is_archived=False, status__in=VISIBLE)
            .select_related("property").order_by("-created_at"))


def get_job(*, account, family_group, request_id) -> MaintenanceRequest:
    job = my_jobs(account=account, family_group=family_group).filter(id=request_id).first() if svc._uuid(request_id) else None
    if job is None:
        raise PermissionDeniedError("Job not found.")
    return job


def job_dict(job) -> dict:
    p = job.property
    where = ", ".join(x for x in (p.address_line, p.locality, p.city) if x)
    allowed = []
    if job.status == M.APPROVED:
        allowed.append("start")
    if job.status in (M.APPROVED, M.IN_PROGRESS):
        allowed.append("complete")
    return {"id": str(job.id), "reference": job.reference, "category": job.category, "category_label": job.get_category_display(),
            "description": job.description, "priority": job.priority, "status": job.status, "status_label": job.get_status_display(),
            "property": {"name": p.name, "address": where}, "completion_note": job.completion_note, "allowed": allowed,
            "created_at": job.created_at}


def progress_job(*, account, family_group, request_id, action, note="", actual_cost=None) -> MaintenanceRequest:
    if action not in ("start", "complete"):
        raise ValidationPlatformError("Start or complete the job.")
    job = get_job(account=account, family_group=family_group, request_id=request_id)
    return svc.progress_maintenance(account=account, request=job, action=action, actual_cost=actual_cost, note=note)
