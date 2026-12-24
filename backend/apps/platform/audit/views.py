from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.api.filters import date_param, flag, person_ids
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.common.paging import page_numbers, wants_page
from apps.surfaces.console import actor_label, is_console_office

from . import oversight
from .models import AdminEditDispute, AuditRecord
from .recorder import BACKGROUND_ACTIONS, shown_summary
from .sealing import readable


class AuditListView(APIView):
    """Read the family's log, sealed entry by entry.

    Filters: department, action, person (who did it), admin (the administrator's
    changes only), from/to (dates). Technical operators do not automatically receive
    family audit content.
    """

    def get(self, request):
        family = resolve_family_group(request)
        params = request.query_params
        qs = AuditRecord.objects.filter(family_group=family)
        if params.get("department"):
            qs = qs.filter(department=params["department"])
        if params.get("action"):
            qs = qs.filter(action=params["action"])
        people = person_ids(params)  # who did it
        if people is not None:
            qs = qs.filter(actor_person_id__in=people)
        if flag(params, "admin"):
            qs = qs.filter(actor__is_console_holder=True)
        start, end = date_param(params, "from"), date_param(params, "to")
        if start:
            qs = qs.filter(created_at__date__gte=start)
        if end:
            qs = qs.filter(created_at__date__lte=end)
        member = not is_console_office(request.user)
        if member and not oversight.has_full_log(account=request.user, family_group=family):
            qs = qs.exclude(action__in=BACKGROUND_ACTIONS)
        rows = readable(qs.select_related("actor", "actor__person").order_by("-created_at", "-id")[:2000], account=request.user, family_group=family)
        # Page numbers: the count is what this person may read.
        paging = wants_page(request)
        if paging:
            count = len(rows)
            page, size, pages = page_numbers(request, count)
            rows = rows[(page - 1) * size : page * size]
        else:
            rows = rows[:200]
        disputes: dict[str, list] = {}
        for d in AdminEditDispute.objects.filter(entry_id__in=[r.id for r in rows]):
            disputes.setdefault(str(d.entry_id), []).append(d.status)
        out = (
            [
                {
                    "id": str(r.id),
                    "department": r.department,
                    "action": r.action,
                    "summary": shown_summary(r, detail=not member),
                    "object_type": r.object_type,
                    "object_id": r.object_id,
                    "actor": actor_label(r.actor),
                    "by_admin": oversight.by_console(r),
                    "disputes": disputes.get(str(r.id), []),
                    "can_dispute": member and oversight.by_console(r),
                    "created_at": r.created_at,
                    "content_hash": r.content_hash,
                    "previous_hash": r.previous_hash,
                }
                for r in rows
            ]
        )
        if paging:
            return Response({"results": out, "count": count, "page": page, "pages": pages, "page_size": size})
        return Response(out)


class AuditExportView(APIView):
    """R1 item 10: the console exports the log for a date range as CSV or PDF. Same filters and the same
    readable rows as the log page, so nothing appears that the console can't already read. The export is
    logged and needs a fresh password-and-code check."""

    def get(self, request):
        from apps.platform.audit.services import record_audit
        from apps.platform.authn.policy import require_console_step_up
        from apps.platform.common.exceptions import ValidationPlatformError
        from apps.platform.common.exports import make_file

        if not is_console_office(request.user):
            raise PermissionDeniedError("Only the console exports the family's log.")
        require_console_step_up(request, "export the family's log")
        family = resolve_family_group(request)
        params = request.query_params
        start, end = date_param(params, "from"), date_param(params, "to")
        if not start or not end:
            raise ValidationPlatformError("Choose the dates to export, from and to.")
        if end < start:
            raise ValidationPlatformError("The end date is before the start date.")
        qs = AuditRecord.objects.filter(family_group=family, created_at__date__gte=start, created_at__date__lte=end)
        if params.get("department"):
            qs = qs.filter(department=params["department"])
        people = person_ids(params)
        if people is not None:
            qs = qs.filter(actor_person_id__in=people)
        if flag(params, "admin"):
            qs = qs.filter(actor__is_console_holder=True)
        fmt = params.get("file") or "csv"
        cap = EXPORT_MAX_ROWS if fmt == "csv" else EXPORT_MAX_PDF_ROWS
        raw = list(qs.select_related("actor", "actor__person").order_by("created_at", "id")[:cap + 1])
        cut = len(raw) > cap
        rows = readable(raw[:cap], account=request.user, family_group=family)
        note = f"{len(rows)} entries" + (" (the log goes on past the last one here; choose a shorter stretch for the rest)"
                                         if cut else "")
        out = make_file(title=f"Family log, {start:%d %b %Y} to {end:%d %b %Y}", fmt=fmt, note=note, sections=[
            ("Entries", ["When", "Area", "What happened", "Who", "By the console", "Record", "Seal"],
             [[r.created_at, r.department, shown_summary(r, detail=True), actor_label(r.actor), "Yes" if oversight.by_console(r) else "",
               r.object_type, (r.content_hash or "")[:12]] for r in rows]),
        ])
        record_audit(department="D01", action="audit.exported",
                     summary=f"The family's log exported, {start:%d %b %Y} to {end:%d %b %Y} ({len(rows)} entries, {fmt.upper()})",
                     actor=request.user, family_group=family, object_type="AuditRecord", object_id="")
        return Response(out)


EXPORT_MAX_ROWS = 20000
EXPORT_MAX_PDF_ROWS = 5000


class FullLogStatusView(APIView):
    """Whether the whole log is open to me right now."""

    def get(self, request):
        family = resolve_family_group(request)
        return Response({"open": is_console_office(request.user) or oversight.has_full_log(account=request.user, family_group=family)})


def _entry(family, entry_id):
    entry = AuditRecord.objects.filter(id=entry_id, family_group=family).select_related("actor").first()
    if entry is None:
        raise PermissionDeniedError("Not found.")
    return entry


def _dispute(request, dispute_id):
    family = resolve_family_group(request)
    row = oversight.disputes_for(account=request.user, family_group=family).filter(id=dispute_id).first()
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


class DisputeListView(APIView):
    """Mine, or every dispute for the administrator."""

    def get(self, request):
        family = resolve_family_group(request)
        qs = oversight.disputes_for(account=request.user, family_group=family)
        if request.query_params.get("status"):
            qs = qs.filter(status__in=request.query_params["status"].split(","))
        return Response([oversight.serialize_dispute(d, request.user) for d in qs[:200]])


class DisputeRaiseView(APIView):
    def post(self, request, entry_id):
        family = resolve_family_group(request)
        row = oversight.raise_dispute(account=request.user, family_group=family, entry=_entry(family, entry_id),
                                      reason=request.data.get("reason", ""))
        return Response(oversight.serialize_dispute(row, request.user), status=201)


class DisputeAnswerView(APIView):
    def post(self, request, dispute_id):
        row = oversight.answer_dispute(actor=request.user, dispute=_dispute(request, dispute_id),
                                       decision=request.data.get("decision", ""), reason=request.data.get("reason", ""))
        return Response(oversight.serialize_dispute(row, request.user))


class DisputeVoteView(APIView):
    def post(self, request, dispute_id):
        row = oversight.call_dispute_vote(account=request.user, dispute=_dispute(request, dispute_id))
        return Response(oversight.serialize_dispute(row, request.user))


def _full_log(request, row_id):
    family = resolve_family_group(request)
    row = oversight.full_log_requests_for(account=request.user, family_group=family).filter(id=row_id).first()
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


class FullLogRequestListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = oversight.full_log_requests_for(account=request.user, family_group=family)
        return Response([oversight.serialize_full_log(r, request.user) for r in qs[:200]])

    def post(self, request):
        family = resolve_family_group(request)
        row = oversight.request_full_log(account=request.user, family_group=family, reason=request.data.get("reason", ""))
        return Response(oversight.serialize_full_log(row, request.user), status=201)


class FullLogDecideView(APIView):
    def post(self, request, request_id):
        row = oversight.decide_full_log(actor=request.user, row=_full_log(request, request_id),
                                        decision=request.data.get("decision", ""), answer=request.data.get("answer", ""))
        return Response(oversight.serialize_full_log(row, request.user))


class FullLogVoteView(APIView):
    def post(self, request, request_id):
        row = oversight.call_full_log_vote(account=request.user, row=_full_log(request, request_id))
        return Response(oversight.serialize_full_log(row, request.user))


